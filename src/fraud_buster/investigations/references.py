"""Pinned reference interpretation with exact roles, dates and unknown history."""
import calendar,csv,json
from datetime import date,datetime
from pathlib import Path
from urllib.parse import urlsplit
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.ingestion.contracts import open_raw
from fraud_buster.investigations.contracts import Settings,make_manifest
from fraud_buster.investigations.io import config,store,store_json,digest,load_json
from fraud_buster.investigations.benchmarks import qualify_cases,split_cases
from fraud_buster.investigations.entity_groups import build_entity_groups,member_groups

HOSTS={'oig.hhs.gov','www.oig.hhs.gov','download.cms.gov','npiregistry.cms.hhs.gov','www.cms.gov','cms.gov',
       'www.justice.gov','justice.gov','opendata.hhs.gov'}


def official(url):
    try:
        u=urlsplit(url or '')
        return u.scheme=='https' and u.hostname in HOSTS and not u.username and not u.password and u.port in (443,None)
    except ValueError:return False


def _date(value):
    if not value:return None
    try:return datetime.strptime(value,'%Y%m%d').date().isoformat() if len(value)==8 else date.fromisoformat(value).isoformat()
    except (ValueError,TypeError):return None


def _waiver_indicated(row):
    """Only explicit no-date values without a waiver state clear the LEIE hold."""
    # DictReader supplies None for truncated columns. Older files may omit WVRSTATE.
    if row.get('WAIVERDATE') is None or row.get('WVRSTATE', '') is None:
        return True
    date_value = row['WAIVERDATE'].strip()
    state = row.get('WVRSTATE', '').strip()
    # Keep unfamiliar values out of automated matches until they are reviewed.
    return date_value not in ('', '0', '00000000') or bool(state)


def _csv_facts(path):
    with path.open(newline='',encoding='utf-8-sig') as stream:
        reader=csv.DictReader(stream)
        if not {'NPI','EXCLDATE'}<=set(reader.fieldnames or []):raise ValueError('Unsupported exclusion CSV schema')
        for r in reader:
            yield {'npi':r['NPI'].strip(),'program':'Medicaid','roles':['billing','servicing','prescribing'],
                   'start':_date(r['EXCLDATE']),'end':_date(r.get('REINDATE')),
                   'waiver':_waiver_indicated(r),'name':r.get('BUSNAME') or ' '.join([r.get('FIRSTNAME',''),r.get('LASTNAME','')]),
                   'history_coverage':'current_active_snapshot','exclusion_type':r.get('EXCLTYPE')}


def qualify_references(protocol,settings):
    cfg=config(protocol);s=Settings.model_validate(settings);root=Path(s.reference_root or s.raw_root)
    output=dict(identity_facts=[],interval_facts=[],case_benchmark=[],family_mapping=[])
    reasons=[];retained=[];input_rows=0;unknown=0;case_rows=[];organization_sources=[]
    try:
        for spec in cfg['references']:
            with open_raw(root,spec['filename']) as (stream,path):
                import hashlib
                if hashlib.file_digest(stream,'sha256').hexdigest()!=spec['sha256']:raise ValueError('Reference integrity differs')
            source=store(path,s.artifact_root);retained.append(source)
            if spec['kind']=='organization':
                organization_sources.append((spec,source))
                continue
            if spec['kind']=='exclusion' and path.suffix.lower()=='.csv':records=list(_csv_facts(path))
            else:
                if path.stat().st_size>64*1024**2:raise ValueError('Reference JSON exceeds budget')
                records=json.loads(path.read_bytes())
            kind=spec['kind'];known_at=spec['known_at']
            if kind=='family':
                if not isinstance(records,dict) or records.get('status')!='qualified':reasons.append('clinical_family_unqualified');unknown+=1;records=[]
                else:records=records.get('families',[])
                rows=[]
                for r in records:
                    if not {'code','family','start','end'}<=r.keys():raise ValueError('Incomplete family reference')
                    rows.append(r|{'known_at':known_at,'source':source})
                output['family_mapping'].append(store_json(rows,settings))
            elif kind=='case':
                case_rows.extend(qualify_cases(records,known_at,cfg['seed'],assign_split=False,as_of=cfg['as_of']))
            else:
                rows=[]
                for r in records:
                    input_rows+=1;identity,status=npi(r.get('npi'))
                    if status!='structurally_valid':unknown+=1;continue
                    start=_date(r.get('start'));end=_date(r.get('end'))
                    if kind=='exclusion' and (not start or end and end<=start):unknown+=1;continue
                    value=r|{'npi':identity,'known_at':known_at,'start':start,'end':end,'source':source,
                             'authoritative':official(spec.get('source_url')),'source_url':spec.get('source_url') or r.get('source_url'),
                             'match_basis':r.get('match_basis','exact_npi'),'kind':kind}
                    value['fact_id']=canonical_id('reference_fact',value);rows.append(value)
                field='interval_facts' if kind=='exclusion' else 'identity_facts'
                output[field].append(store_json(rows,settings))
                if kind=='exclusion':reasons.append('historical_exclusion_coverage_incomplete')
        related = {}
        organization_metrics = {}
        if organization_sources:
            groups = build_entity_groups(organization_sources,cfg,s.artifact_root)
            related = member_groups(groups)
            output['identity_facts'].append(store_json(groups,settings))
            documents = {row['document']['sha256']:row['document'] for row in groups['evidence']}
            retained.extend(documents[k] for k in sorted(documents))
            input_rows += groups['input_records']
            unknown += groups['rejected_records']
            organization_metrics = dict(documented_organization_groups=len(groups['groups']),
                                        documented_organization_npis=len(related),
                                        unresolved_organization_components=groups['conflicted_components'])
            if not related:reasons.append('related_organization_groups_unqualified')
        if case_rows:
            case_rows=split_cases(case_rows,cfg['seed'],related_groups=related)
            output['case_benchmark'].append(store_json(case_rows,settings))
        if len({r['identity_group'] for r in case_rows if r['eligible'] and r['split']=='test'})<5:
            reasons.append('benchmark_insufficient_support')
        coverage={'input_rows':input_rows,'reference_unknown_rows':unknown,'scope':'available_pinned_public_references'}
        if organization_metrics:coverage['metrics']=organization_metrics
        return make_manifest('references',protocol,output,coverage,inputs=[protocol['manifest_id']],reasons=sorted(set(reasons)),
                             artifacts=retained+[a for rows in output.values() for a in rows])
    except (ValueError,OSError,TypeError,KeyError):
        return make_manifest('references',protocol,None,state='failed',reasons=['reference_integrity_or_schema_failure'])


def interval_context(facts,identity,role,month,as_of):
    first=date.fromisoformat(month+'-01');last=date(first.year,first.month,calendar.monthrange(first.year,first.month)[1])
    matches=[];boundary=[]
    for f in facts:
        if f['npi']!=identity or f.get('program')!='Medicaid' or role not in f.get('roles',[]) or f['known_at']>as_of or f.get('waiver'):continue
        start=date.fromisoformat(f['start']);end=date.fromisoformat(f['end']) if f.get('end') else date.max
        if end<=first or start>last:continue
        (matches if start<=first and end>last else boundary).append(f['fact_id'])
    return {'status':'known_overlap' if matches else 'boundary_ambiguous' if boundary else 'unknown',
            'fact_ids':sorted(set(matches or boundary)),'interpretation':'activity_context_not_confirmed_payment_or_fraud'}


def reconcile_rows(rows,facts,role,as_of):
    return [r|{'context':interval_context(facts,r[role+'_npi'],role,r['service_month'],as_of)} for r in rows]
