import hashlib,json
from pathlib import Path
from fraud_scout.investigations.io import load_json
from fraud_scout.investigations.protocol import freeze_protocol


def prepared(e,records,kind='exclusion',known_at='2010-01-01'):
    file=Path(e['settings']['reference_root'])/'facts.json';file.write_text(json.dumps(records))
    cfg=e['protocol']['payload']['config'].copy()
    cfg['references']=cfg['references']+[{'kind':kind,'filename':file.name,'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'known_at':known_at}]
    return freeze_protocol(cfg,e['settings'])


def fact(**kw):
    return dict(npi='1234567893',program='Medicaid',roles=['billing','servicing'],start='2018-01-01',end='2018-07-01',
                source_url='https://oig.hhs.gov/exclusions/',match_basis='exact_npi',waiver=False)|kw


def test_exclusion_history_does_not_become_blanket_medicaid_ban(investigation_env):
    from fraud_scout.investigations.references import qualify_references,interval_context
    e=investigation_env;p=prepared(e,[fact(),fact(program='Medicare',start='2026-01-01',end=None)])
    refs=qualify_references(p,e['settings']);facts=load_json(refs['payload']['interval_facts'][0])
    assert interval_context(facts,'1234567893','billing','2018-06','2019-01-01')['status']=='known_overlap'
    assert interval_context(facts,'1234567893','billing','2018-07','2019-01-01')['status']=='unknown'
    assert interval_context(facts,'1234567893','prescribing','2018-06','2019-01-01')['status']=='unknown'
    assert interval_context(facts,'1000000004','billing','2018-06','2019-01-01')['status']=='unknown'


def test_reference_join_conserves_source_rows(investigation_env):
    from fraud_scout.investigations.references import qualify_references,reconcile_rows
    e=investigation_env;refs=qualify_references(prepared(e,[fact(),fact()]),e['settings'])
    facts=load_json(refs['payload']['interval_facts'][0])
    rows=[{'billing_npi':'1234567893','service_month':'2018-06'},{'billing_npi':'1234567893','service_month':'2018-07'}]
    result=reconcile_rows(rows,facts,'billing','2019-01-01')
    assert len(result)==2 and result[0]['context']['status']=='known_overlap'


def test_case_without_verified_identity_is_not_a_positive_label(investigation_env):
    from fraud_scout.investigations.references import qualify_references
    e=investigation_env;p=prepared(e,[{'id':'case1','npi':'1234567893','disposition':'convicted','identity_basis':'similar_name'},
                                     {'id':'case2','npi':'1234567893','disposition':'charged','identity_basis':'exact_npi'}],kind='case')
    refs=qualify_references(p,e['settings']);cases=load_json(refs['payload']['case_benchmark'][0])
    assert all(not c['eligible'] for c in cases)
    assert 'benchmark_insufficient_support' in refs['reasons']


def test_known_at_blocks_historical_leakage(investigation_env):
    from fraud_scout.investigations.references import qualify_references,interval_context
    e=investigation_env;refs=qualify_references(prepared(e,[fact()],known_at='2026-01-01'),e['settings'])
    facts=load_json(refs['payload']['interval_facts'][0])
    assert interval_context(facts,'1234567893','billing','2018-06','2019-01-01')['status']=='unknown'
    assert interval_context(facts,'1234567893','billing','2018-06','2026-10-20')['status']=='known_overlap'


def test_waivers_boundaries_bad_identities_and_changed_files_are_explicit(investigation_env):
    from fraud_scout.investigations.references import qualify_references,interval_context
    e=investigation_env;p=prepared(e,[fact(start='2018-06-15'),fact(npi='bad'),fact(npi='1000000004',waiver=True)])
    refs=qualify_references(p,e['settings']);facts=load_json(refs['payload']['interval_facts'][0])
    assert interval_context(facts,'1234567893','billing','2018-06','2019-01-01')['status']=='boundary_ambiguous'
    assert interval_context(facts,'1000000004','billing','2018-06','2019-01-01')['status']=='unknown'
    (Path(e['settings']['reference_root'])/'facts.json').write_text('changed')
    assert qualify_references(p,e['settings'])['state']=='failed'


def test_official_oig_csv_is_pinned_and_missing_identifiers_are_counted(investigation_env):
    from fraud_scout.investigations.references import qualify_references
    e=investigation_env;path=Path(e['settings']['reference_root'])/'oig.csv'
    path.write_text('NPI,EXCLDATE,REINDATE,WAIVERDATE,BUSNAME,EXCLTYPE\n1234567893,20170101,,,Test Entity,1128a1\n,20170101,,,Unknown,1128a1\n')
    cfg=e['protocol']['payload']['config'].copy();cfg['references']=[{'kind':'exclusion','filename':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'known_at':'2026-10-20','source_url':'https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv'}]
    refs=qualify_references(freeze_protocol(cfg,e['settings']),e['settings'])
    facts=load_json(refs['payload']['interval_facts'][0])
    assert facts[0]['authoritative'] and facts[0]['start']=='2017-01-01'
    assert refs['coverage']['reference_unknown_rows']==1
    assert 'historical_exclusion_coverage_incomplete' in refs['reasons']


def test_case_split_is_global_across_reference_files(investigation_env):
    from fraud_scout.investigations.references import qualify_references
    from fraud_scout.investigations.io import store
    from fraud_scout.curation.common import npi
    from fraud_scout.contracts.identity import canonical_id
    e=investigation_env;s=e['settings'];cfg=e['protocol']['payload']['config'].copy()
    identities=[str(i) for i in range(1000000000,1000000200) if npi(str(i))[1]=='structurally_valid'][:12]
    ordered=sorted(identities,key=lambda v:canonical_id('benchmark_split',dict(npi=v,seed=cfg['seed'])))
    target=ordered[-1]
    path=Path(s['build_root'])/'fictional-judgment.txt';path.write_text('Fictional synthetic convictions: '+' '.join(identities))
    doc=store(path,s['artifact_root'])
    def record(identity,tag):return dict(id=tag,npi=identity,identity_basis='exact_npi',disposition='convicted',document=doc,
        conduct_start='2018-01-01',conduct_end='2018-12-31',program='Medicaid',roles=['billing'],hcpcs_codes=['A0001'])
    specs=[]
    for name,records in [('case-one.json',[record(target,'single')]),('case-all.json',[record(v,v) for v in identities])]:
        p=Path(s['reference_root'])/name;p.write_text(json.dumps(records))
        specs.append(dict(kind='case',filename=name,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),known_at='2019-01-01'))
    cfg['references']=cfg['references']+specs
    result=qualify_references(freeze_protocol(cfg,s),s)
    cases=[r for a in result['payload']['case_benchmark'] for r in load_json(a)]
    assert len({r['split'] for r in cases if r['npi']==target})==1
    assert len({r['npi'] for r in cases if r['eligible'] and r['split']=='test'})>=5
    assert 'benchmark_insufficient_support' not in result['reasons']


def test_future_case_cannot_change_present_frozen_split(investigation_env):
    from fraud_scout.investigations.references import qualify_references
    from fraud_scout.investigations.io import store
    from fraud_scout.curation.common import npi
    from fraud_scout.contracts.identity import canonical_id
    e=investigation_env;s=e['settings'];cfg=e['protocol']['payload']['config'].copy()
    ids=[str(i) for i in range(1000000000,1000000200) if npi(str(i))[1]=='structurally_valid'][:12]
    ids=sorted(ids,key=lambda n:canonical_id('benchmark_split',dict(npi=n,seed=cfg['seed'])))
    doc=Path(s['build_root'])/'future-fiction.txt';doc.write_text('Fictional judgments '+' '.join(ids));artifact=store(doc,s['artifact_root'])
    def record(n):return dict(id=n,npi=n,identity_basis='exact_npi',disposition='convicted',document=artifact,program='Medicaid',roles=['billing'],hcpcs_codes=['A0001'],conduct_start='2018-01-01',conduct_end='2018-12-31')
    def spec(name,records,known):
        path=Path(s['reference_root'])/name;path.write_text(json.dumps(records))
        return dict(kind='case',filename=name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),known_at=known)
    cfg['references']=cfg['references']+[spec('known.json',[record(n) for n in ids[1:7]],'2019-01-01')]
    before=qualify_references(freeze_protocol(cfg,s),s)
    cfg['references']=cfg['references']+[spec('future.json',[record(ids[0])],'2099-01-01')]
    after=qualify_references(freeze_protocol(cfg,s),s)
    def cases(m):return [r for a in m['payload']['case_benchmark'] for r in load_json(a)]
    assert {r['npi']:r['split'] for r in cases(before)}=={r['npi']:r['split'] for r in cases(after) if r['npi']!=ids[0]}
    future=next(r for r in cases(after) if r['npi']==ids[0])
    assert not future['eligible'] and 'case_not_known_at_cutoff' in future['reasons']
