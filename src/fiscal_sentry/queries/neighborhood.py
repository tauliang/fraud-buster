"""SQL-first neighborhoods: scope authorization precedes bounded graph reads."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from typing import Literal
from pydantic import Field,StrictInt,model_validator,TypeAdapter
from fiscal_sentry.references.adapters import Strict
from fiscal_sentry.quality.contracts import Hash,Text
from fiscal_sentry.curation.common import npi
from fiscal_sentry.api.read_routes import months
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.features.relationship_publication import read_relationships
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.contracts.errors import IntegrityFailure

_binding=ContextVar('relationship_catalog',default=None)


@contextmanager
def neighborhood_context(catalog,actor):
    token=_binding.set((catalog,actor))
    try:yield
    finally:_binding.reset(token)


class Subject(Strict):
    npi: Text
    role: Literal['billing','prescribing']
    raw_ndc: Text=Field(max_length=64)
    start_month: Text
    end_month: Text

    @model_validator(mode='after')
    def usable(self):
        if npi(self.npi)!=(self.npi,'structurally_valid'):raise ValueError('Graph subject must have a structurally usable NPI')
        months(self.start_month,self.end_month)
        return self


class Limits(Strict):
    nodes: StrictInt=Field(ge=1,le=100)
    edges: StrictInt=Field(ge=1,le=500)


def select_neighborhood(snapshot_id:str,subject:dict[str,object],limits:dict[str,int])->dict[str,object]:
    TypeAdapter(Hash).validate_python(snapshot_id)
    person=Subject.model_validate(subject);bounds=Limits.model_validate(limits)
    binding=_binding.get()
    if binding is None:raise RuntimeError('A request-scoped authorized catalog binding is required')
    catalog,actor=binding;manifest=read_relationships(catalog,snapshot_id,actor)
    output=manifest['outputs'][0];path=str(artifact_path(output))
    anchor='prescribing_npi' if person.role=='prescribing' else 'billing_npi'
    opposite='billing_npi' if person.role=='prescribing' else 'prescribing_npi'
    # Only enum-derived column names enter SQL. All external values are parameters.
    filtered=f"SELECT * FROM read_parquet(?) WHERE {anchor}=? AND raw_ndc=? AND month>=? AND month<=?"
    params=[path,person.npi,person.raw_ndc,person.start_month,person.end_month]
    count_sql=f"WITH scoped AS ({filtered}) SELECT count(*)::BIGINT AS total_edges,count(DISTINCT {opposite})::BIGINT AS counterparties FROM scoped"
    select_sql=f'''WITH scoped AS ({filtered}), partners AS (
        SELECT {opposite} AS npi,sum(released_lines) AS priority FROM scoped GROUP BY {opposite}
        ORDER BY priority DESC,npi LIMIT ?)
        SELECT * FROM scoped WHERE {opposite} IN (SELECT npi FROM partners)
        ORDER BY released_lines DESC,month,edge_id LIMIT ?'''
    from fiscal_sentry.jobs.query_worker import _execute,limits as query_limits,Capacity
    budget=query_limits(catalog.query_settings)
    def execute(statement,values,folder):
        try:
            result,_,_,truncated=_execute(statement,values,budget,folder)
            if truncated:raise Capacity('Graph response exceeds the configured query bounds')
            with result.open('rb') as source:return [json.loads(line) for line in source]
        except TimeoutError:raise Capacity('Graph query exceeded its execution deadline') from None
        except __import__('duckdb').Error:raise IntegrityFailure('Pinned graph query failed') from None
    with TemporaryDirectory(prefix='neighborhood-') as folder:
        total=execute(count_sql,params,Path(folder))[0]
        records=execute(select_sql,params+[bounds.nodes-1,bounds.edges],Path(folder))
    def node(role,identity):
        return {'node_id':canonical_id('relationship_node',{'program':'Medicaid','role':role,'npi':identity}),'npi':identity,'role':role,'label':role+' · '+identity}
    root=node(person.role,person.npi);nodes={root['node_id']:root};edges=[]
    for record in records:
        left=node('prescribing',record['prescribing_npi']);right=node('billing',record['billing_npi'])
        nodes[left['node_id']]=left;nodes[right['node_id']]=right
        edges.append(record|{'source':left['node_id'],'target':right['node_id'],'meaning':'observed role co-occurrence'})
    coverage_source=manifest['coverage'] if person.role=='prescribing' else manifest['billing_coverage']
    coverage=[row for row in coverage_source if row[anchor]==person.npi and row['raw_ndc']==person.raw_ndc and person.start_month<=row['month']<=person.end_month]
    hidden_edges=total['total_edges']-len(edges);hidden_nodes=total['counterparties']-(len(nodes)-1)
    return {'contract_version':1,'snapshot_id':snapshot_id,'scope':manifest['scope'],'subject':person.model_dump(),
      'nodes':[root]+[nodes[key] for key in sorted(nodes) if key!=root['node_id']], 'edges':edges,
      'hidden_nodes':hidden_nodes,'hidden_edges':hidden_edges,'truncated':hidden_edges>0 or hidden_nodes>0,
      'disconnected':total['total_edges']==0,'limits':bounds.model_dump(),'coverage':coverage,'concentration_scope':'known_subset',
      'source_observed':manifest['source_observed'],'reference_observed':manifest['reference_observed'],
      'primary_exclusions':manifest['primary_exclusions'],'unassigned_role_lines':manifest['unassigned_role_lines'],
      'status':'exploratory','limitations':manifest['limitations'],'edge_meaning':'observed role co-occurrence'}
