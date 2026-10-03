"""Bounded immutable R002 exhibits replayed from complete pinned publisher files.

Only trusted pipeline configuration supplies adapters and reviewed policies.
Content hashes establish reproducibility, not reviewer authority.
"""
import hashlib,json
from pathlib import Path
from tempfile import TemporaryDirectory
import pyarrow.parquet as pq
import pyarrow as pa
from pydantic import Field
from fiscal_sentry.api.catalog import load_json
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.curation.reader import LOCATORS,read_located_batches
from fiscal_sentry.curation.normalize import SOURCES
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.ingestion.contracts import Adapter
from fiscal_sentry.quality.contracts import Hash,Scope
from fiscal_sentry.references.adapters import Strict,interpret_reference,resolve_policy
from fiscal_sentry.references.temporal import Subject,match_month
from fiscal_sentry.detection.status import evaluate_status
from fiscal_sentry.storage.artifacts import ArtifactManifest,commit_artifact,verify_artifact


class Source(Strict):
    revision_id: Hash
    artifact: ArtifactManifest
    adapter: Adapter
    metadata: dict[str,object]


class Envelope(Strict):
    contract_version: int=Field(ge=1,le=1)
    exhibit_id: Hash
    snapshot_id: Hash
    artifact: ArtifactManifest


def replay(snapshot_id,subject,month,sources,policy,rule):
    # Validate all identities even for empty files/populations.
    from pydantic import TypeAdapter
    TypeAdapter(Hash).validate_python(snapshot_id)
    person=Subject.model_validate(subject);mapping,policy_hash=resolve_policy(policy)
    if person.dataset!='hcpcs' or person.role!='billing':raise ValueError('R002 pilot requires HCPCS billing activity')
    if not isinstance(sources,list) or not 1<=len(sources)<=8:raise ValueError('One to eight complete reference sources are required')
    resolved=[Source.model_validate(source) for source in sources]
    resolved.sort(key=lambda item:item.revision_id)
    if len({s.revision_id for s in resolved})!=len(resolved):raise ValueError('Reference revisions must be distinct')
    if sum(s.artifact.bytes for s in resolved)>100*1024**2:raise IntegrityFailure('Reference inputs exceed the complete pilot byte budget')
    refs=[];scopes=[]
    for source in resolved:
        adapter=source.adapter;artifact=source.artifact.model_dump();kind=adapter.key
        if kind not in {'enrollment','revoked'} or adapter.program!=('Medicare' if kind=='revoked' else 'Medicaid') or adapter.dataset_id!=('medicare-revoked-providers-and-suppliers' if kind=='revoked' else 'medicaid-provider-enrollment-segments'):
            raise ValueError('Reference adapter scope differs')
        if source.metadata.get('cohort')!=person.cohort or mapping.fixture_only and person.cohort!='fictional':
            raise ValueError('Reference and activity cohorts must agree')
        # Metadata remains qualified and dated even if the original file is empty.
        from fiscal_sentry.curation.common import calendar_date,NormalizationPolicy
        for key in ('observed','release','extract'):
            _,status=calendar_date(source.metadata.get(key),NormalizationPolicy(version='reference-metadata-v1'))
            if status not in {'valid','missing'} or key=='observed' and status!='valid':raise ValueError('Explicit reference observation date required')
        if adapter.pinned_artifact_sha256!=artifact['sha256'] or source.revision_id!=canonical_id('dataset_revision',{'dataset_id':adapter.dataset_id,'artifact_hash':artifact['sha256']}):
            raise ValueError('Reference revision does not match its source artifact')
        if not verify_artifact(artifact):raise IntegrityFailure('Pinned reference source unavailable')
        path=artifact_path(artifact)
        try:
            with pq.ParquetFile(path) as parquet:
                schema=parquet.schema_arrow;rows=parquet.metadata.num_rows
            if rows+len(refs)>mapping.max_reference_rows:raise IntegrityFailure('Reference population exceeds the complete pilot row budget')
            names=adapter.required_columns
            if not SOURCES[kind].REQUIRED<={column.logical for column in names.values()} or len({c.logical for c in names.values()})!=len(names):
                raise ValueError('Reference logical mappings are incomplete or repeated')
            if len(set(schema.names))!=len(schema.names) or set(schema.names)&set(LOCATORS.names):raise ValueError('Invalid publisher columns')
            if set(schema.names)-names.keys()-adapter.allowed_additive_columns.keys():raise ValueError('Unreviewed publisher columns')
            for name,column in names.items():
                if name not in schema.names or str(schema.field(name).type)!=column.type:raise ValueError('Publisher schema differs from reviewed adapter')
            for name,kind_type in adapter.allowed_additive_columns.items():
                if name in schema.names and str(schema.field(name).type)!=kind_type:raise ValueError('Publisher additive schema differs')
            count=0
            for batch in read_located_batches(path,source.revision_id):
                for raw in batch.to_pylist():
                    logical={column.logical:raw[name] for name,column in names.items()}
                    logical.update({key:raw[key] for key in LOCATORS.names})
                    refs.append(interpret_reference('action' if kind=='revoked' else 'enrollment',logical,source.metadata,policy));count+=1
            if count!=rows:raise IntegrityFailure('Reference row conservation failed')
        except (OSError,pa.ArrowException):
            raise IntegrityFailure('Pinned reference cannot be read') from None
        scopes.append(Scope.model_validate({'dataset':kind,'program':adapter.program,'provider_role':'provider','cohort':person.cohort,'revision_ids':[source.revision_id]}).model_dump())
    match=match_month(person.model_dump(),month,refs,policy)
    return {'contract_version':1,'snapshot_id':snapshot_id,'subject':person.model_dump(),'month':month,
            'sources':[s.model_dump() for s in resolved],'policy':mapping.model_dump(),'rule':rule,
            'reference_scopes':scopes,'match':match,'evaluation':evaluate_status(match,rule),
            'case_attachment_status':'supplemental_context_only'}


def build_exhibit(snapshot_id,subject,month,sources,policy,rule,artifact_root):
    payload=replay(snapshot_id,subject,month,sources,policy,rule)
    identity=canonical_id('status_exhibit',payload);data=canonical_json(payload|{'exhibit_id':identity})
    if len(data)>100*1024**2:raise IntegrityFailure('Exhibit exceeds complete pilot budget')
    with TemporaryDirectory(prefix='.status-',dir=artifact_root) as folder:
        staged=Path(folder)/'exhibit.json';staged.write_bytes(data)
        artifact=commit_artifact(staged,artifact_root,hashlib.sha256(data).hexdigest())
    return Envelope(contract_version=1,exhibit_id=identity,snapshot_id=snapshot_id,artifact=artifact).model_dump()


def verify_exhibit(envelope):
    model=Envelope.model_validate(envelope);payload=load_json(model.artifact.model_dump())
    try:
        computed=replay(payload['snapshot_id'],payload['subject'],payload['month'],payload['sources'],payload['policy'],payload['rule'])
        identity=canonical_id('status_exhibit',computed)
        if payload!=computed|{'exhibit_id':identity} or identity!=model.exhibit_id or computed['snapshot_id']!=model.snapshot_id:
            raise ValueError('Exhibit identity or replay differs')
    except (KeyError,ValueError,TypeError):raise IntegrityFailure('Pinned status exhibit replay differs') from None
    return payload
