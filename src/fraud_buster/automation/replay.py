"""Rebuild just the selected R001 window from verified publisher bytes, without an archived campaign."""
import hashlib
import duckdb
from fraud_buster.deep_dive import source, replay_receipt
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.investigations.curation import _valid_npi


def select(path,rule):
    query=f"""
    WITH observed AS (
        SELECT trim(BILLING_PROVIDER_NPI_NUM) AS biller, CLAIM_FROM_MONTH AS m,
          nullif(trim(SERVICING_PROVIDER_NPI_NUM),'') AS servicer, TOTAL_CLAIM_LINES AS n
        FROM read_parquet(?) WHERE HCPCS_CODE='97530' AND CLAIM_FROM_MONTH BETWEEN '2022-05' AND '2023-02'
    ), monthly AS (
        SELECT biller,m,sum(n) AS lines,sum(IF({_valid_npi("servicer")},n,0)) AS usable
        FROM observed GROUP BY biller,m
    )
    SELECT biller,list(m ORDER BY m),list(lines ORDER BY m) FROM monthly
    WHERE {_valid_npi("biller")} GROUP BY biller
    HAVING count(*) FILTER(WHERE m>='2022-06')=9 AND
           bool_and(IF(m<'2022-12',lines=usable,usable=0)) FILTER(WHERE m>='2022-06')
    """
    with duckdb.connect(config={'threads':3,'memory_limit':'1GB'}) as db:
        candidates=db.execute(query,[str(path)]).fetchall()
    matches=[]
    for biller,months,values in candidates:
        counts=dict(zip(months,values,strict=True))
        def triggered(end):
            return source.evaluate_growth(counts,end,rule)['outcome']=='completed_with_signals'
        if triggered('2023-02') and not triggered('2023-01'):
            counts.pop('2022-05',None)
            matches.append((biller,counts))
    if len(matches)!=1:
        raise IntegrityFailure('Ambiguous or absent first window')
    return matches[0]


def rebuild(raw_root,artifacts):
    path=raw_root/'medicaid-provider-spending.parquet'
    with path.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=source.PUBLISHER:
            raise IntegrityFailure('Unexpected publisher revision')
    rule=resolve_rule('R001',dict(implementation_commit='5a353389480dcbac663d5dadcb2ab954c8cf9466'))
    biller,counts=select(path,rule)
    source._check_screen(counts,rule)
    bundle=source._build(source._source(raw_root,source.PUBLISHER,path.stat().st_size),biller,rule,counts,
        dict(contract=source.CONTRACT,classification='historical',release=source.RELEASE),artifacts)
    return bundle,replay_receipt._receipt(bundle,source.exhibit(bundle))


def prepare_episode(conn,case,actor,comparison,settings):
    from fraud_buster.automation.preparation import prepare
    from fraud_buster.deep_dive.code_history import load_history
    from fraud_buster.deep_dive.related_codes import discover
    from fraud_buster.cases.service import get_case
    case=get_case(conn,case['case_id'],actor)
    pin=case['provider_refs'][0]
    bundle=pin['bundle']
    history=load_history(bundle)
    codes=[source.CODE]+[pair['companion'] for pair in discover(history,bundle['rule'])]
    facts=[dict(npi=pin['subject']['npi'],code=code,month=m['month'],count=m['released_lines'])
           for code in codes for m in history['codes'][code][:9]]
    data=prepare(conn,case['case_id'],actor,dict(as_of='2026-10-20',release=source.RELEASE,
         codes=codes,comparison=comparison,observations=facts,custodians=settings.get('custodians',{})))
    with conn.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM automation_packet WHERE case_id=%s',(case['case_id'],))
        total=cursor.fetchone()[0]
    return dict(classification=data['packet']['classification'],status=case['state'],
                effective_packets=total,codes=codes,requests_sent=sum(r['status']=='sent' for r in data['requests']),
                drafts=len(data['requests']),facts=len(data['packet']['facts']),gaps=len(data['packet']['gaps']),
                quality=data['quality']['status'],cited_draft=bool(data['brief']),
                checks=data['hypotheses']['metrics'],payment_status=data['payments']['status'])


def run(conn,actor,raw_root,private_root):
    from time import monotonic
    from fraud_buster.api.auth import principal
    from fraud_buster.cases.provider_cases import register_provider_dossier,create_provider_case
    from fraud_buster.cases.service import review_role
    person=principal(actor)
    review_role(person)
    person.require_scope(source.SCOPE)
    start=monotonic()
    settings=dict(artifact_root=private_root,provider_source_roots=[raw_root])
    bundle,comparison=rebuild(raw_root,private_root)
    register_provider_dossier(conn,actor,bundle,settings)
    for _ in range(2):
        case=create_provider_case(conn,actor,'exception-'+bundle['dossier_id'],
            dict(dossier_id=bundle['dossier_id'],title='Historical Medicaid review'))
        receipt=prepare_episode(conn,case,actor,comparison,settings)
    return receipt|dict(comparison=comparison,elapsed_seconds=round(monotonic()-start,2),
                        publisher_sha256=source.PUBLISHER,deliveries=2)
