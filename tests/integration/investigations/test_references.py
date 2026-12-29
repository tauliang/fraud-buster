import hashlib,json
from pathlib import Path
import pytest
from fraud_buster.investigations.io import load_json
from fraud_buster.investigations.protocol import freeze_protocol


def prepared(e,records,kind='exclusion',known_at='2010-01-01'):
    file=Path(e['settings']['reference_root'])/'facts.json';file.write_text(json.dumps(records))
    cfg=e['protocol']['payload']['config'].copy()
    cfg['references']=cfg['references']+[{'kind':kind,'filename':file.name,'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'known_at':known_at}]
    return freeze_protocol(cfg,e['settings'])


def fact(**kw):
    return dict(npi='1234567893',program='Medicaid',roles=['billing','servicing'],start='2018-01-01',end='2018-07-01',
                source_url='https://oig.hhs.gov/exclusions/',match_basis='exact_npi',waiver=False)|kw


def test_exclusion_history_does_not_become_blanket_medicaid_ban(investigation_env):
    from fraud_buster.investigations.references import qualify_references,interval_context
    e=investigation_env;p=prepared(e,[fact(),fact(program='Medicare',start='2026-01-01',end=None)])
    refs=qualify_references(p,e['settings']);facts=load_json(refs['payload']['interval_facts'][0])
    assert interval_context(facts,'1234567893','billing','2018-06','2019-01-01')['status']=='known_overlap'
    assert interval_context(facts,'1234567893','billing','2018-07','2019-01-01')['status']=='unknown'
    assert interval_context(facts,'1234567893','prescribing','2018-06','2019-01-01')['status']=='unknown'
    assert interval_context(facts,'1000000004','billing','2018-06','2019-01-01')['status']=='unknown'


def test_reference_join_conserves_source_rows(investigation_env):
    from fraud_buster.investigations.references import qualify_references,reconcile_rows
    e=investigation_env;refs=qualify_references(prepared(e,[fact(),fact()]),e['settings'])
    facts=load_json(refs['payload']['interval_facts'][0])
    rows=[{'billing_npi':'1234567893','service_month':'2018-06'},{'billing_npi':'1234567893','service_month':'2018-07'}]
    result=reconcile_rows(rows,facts,'billing','2019-01-01')
    assert len(result)==2 and result[0]['context']['status']=='known_overlap'


def test_case_without_verified_identity_is_not_a_positive_label(investigation_env):
    from fraud_buster.investigations.references import qualify_references
    e=investigation_env;p=prepared(e,[{'id':'case1','npi':'1234567893','disposition':'convicted','identity_basis':'similar_name'},
                                     {'id':'case2','npi':'1234567893','disposition':'charged','identity_basis':'exact_npi'}],kind='case')
    refs=qualify_references(p,e['settings']);cases=load_json(refs['payload']['case_benchmark'][0])
    assert all(not c['eligible'] for c in cases)
    assert 'benchmark_insufficient_support' in refs['reasons']


def test_known_at_blocks_historical_leakage(investigation_env):
    from fraud_buster.investigations.references import qualify_references,interval_context
    e=investigation_env;refs=qualify_references(prepared(e,[fact()],known_at='2026-01-01'),e['settings'])
    facts=load_json(refs['payload']['interval_facts'][0])
    assert interval_context(facts,'1234567893','billing','2018-06','2019-01-01')['status']=='unknown'
    assert interval_context(facts,'1234567893','billing','2018-06','2026-10-20')['status']=='known_overlap'


def test_waivers_boundaries_bad_identities_and_changed_files_are_explicit(investigation_env):
    from fraud_buster.investigations.references import qualify_references,interval_context
    e=investigation_env;p=prepared(e,[fact(start='2018-06-15'),fact(npi='bad'),fact(npi='1000000004',waiver=True)])
    refs=qualify_references(p,e['settings']);facts=load_json(refs['payload']['interval_facts'][0])
    assert interval_context(facts,'1234567893','billing','2018-06','2019-01-01')['status']=='boundary_ambiguous'
    assert interval_context(facts,'1000000004','billing','2018-06','2019-01-01')['status']=='unknown'
    (Path(e['settings']['reference_root'])/'facts.json').write_text('changed')
    assert qualify_references(p,e['settings'])['state']=='failed'


def test_official_oig_csv_is_pinned_and_missing_identifiers_are_counted(investigation_env):
    from fraud_buster.investigations.references import qualify_references
    e=investigation_env;path=Path(e['settings']['reference_root'])/'oig.csv'
    path.write_text('NPI,EXCLDATE,REINDATE,WAIVERDATE,BUSNAME,EXCLTYPE\n1234567893,20170101,,,Test Entity,1128a1\n,20170101,,,Unknown,1128a1\n')
    cfg=e['protocol']['payload']['config'].copy();cfg['references']=[{'kind':'exclusion','filename':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'known_at':'2026-10-20','source_url':'https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv'}]
    refs=qualify_references(freeze_protocol(cfg,e['settings']),e['settings'])
    facts=load_json(refs['payload']['interval_facts'][0])
    assert facts[0]['authoritative'] and facts[0]['start']=='2017-01-01'
    assert refs['coverage']['reference_unknown_rows']==1
    assert 'historical_exclusion_coverage_incomplete' in refs['reasons']


def test_case_split_is_global_across_reference_files(investigation_env):
    from fraud_buster.investigations.references import qualify_references
    from fraud_buster.investigations.io import store
    from fraud_buster.curation.common import npi
    from fraud_buster.contracts.identity import canonical_id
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
    from fraud_buster.investigations.references import qualify_references
    from fraud_buster.investigations.io import store
    from fraud_buster.curation.common import npi
    from fraud_buster.contracts.identity import canonical_id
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


def install_synthetic_curator(e, monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    e['synthetic_curator'] = curator = Ed25519PrivateKey.generate()
    monkeypatch.setenv('FRAUD_BUSTER_REFERENCE_CURATOR_PUBLIC_KEY', curator.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())


def organization_record(e, left, right, *, relationship='common_ownership', status='documented', **patch):
    from fraud_buster.investigations.io import store

    label = relationship.replace('_', ' ')
    if status == 'disputed':
        quote = f'The {label} of NPI {left} and NPI {right} is disputed.'
    else:
        quote = f'NPI {left} and NPI {right} were under {label}.'
    quote = patch.pop('quote', quote)
    document = Path(e['settings']['build_root']) / 'fictional-organization-evidence.txt'
    prefix = b'Fictional test evidence only.\n'
    document.write_bytes(prefix + quote.encode('utf-8') + b'\n')
    return dict(npi_a=left, npi_b=right, relationship=relationship, status=status, match_basis='exact_npi',
                start='2018-01-01', end=None, release_date='2019-01-01', retrieved_at='2019-02-01',
                program='Medicaid', roles=['billing'], service_scope='all_billing',
                document=store(document, e['settings']['artifact_root']), quote=quote,
                span_start=len(prefix), span_end=len(prefix) + len(quote.encode('utf-8'))) | patch


def organization_spec(e, records, *, known_at='2019-03-01', name='organizations.json', sign=True,
                      source_url='https://www.justice.gov/opa/pr/synthetic-organization-fixture'):
    from fraud_buster.contracts.identity import canonical_json
    from fraud_buster.investigations.entity_groups import ownership_attestation_payload

    if sign:
        curator = e['synthetic_curator']
        records = [
            r | {'curator_signature': curator.sign(canonical_json(ownership_attestation_payload(r, source_url, known_at))).hex()}
            if 'document' in r else r for r in records
        ]
    path = Path(e['settings']['reference_root']) / name
    path.write_text(json.dumps(records))
    return dict(kind='organization', filename=name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                known_at=known_at, source_url=source_url)


def test_documented_related_npis_stay_together_in_global_benchmark(investigation_env, monkeypatch):
    from fraud_buster.contracts.identity import canonical_id
    from fraud_buster.curation.common import npi
    from fraud_buster.investigations.io import store
    from fraud_buster.investigations.references import qualify_references

    e = investigation_env
    install_synthetic_curator(e, monkeypatch)
    settings = e['settings']
    cfg = e['protocol']['payload']['config']
    ids = [str(i) for i in range(1000000000, 1000000200) if npi(str(i))[1] == 'structurally_valid'][:12]
    ids = sorted(ids, key=lambda n: canonical_id('benchmark_split', dict(npi=n, seed=cfg['seed'])))
    a, b = ids[0], ids[-1]
    doc = Path(settings['build_root']) / 'fictional-benchmark.txt'
    doc.write_text('Fictional synthetic convictions: ' + ' '.join(ids))
    artifact = store(doc, settings['artifact_root'])
    for index, subset in enumerate((ids[:-1], [b])):
        cases = [dict(id=n, npi=n, identity_basis='exact_npi', disposition='convicted', document=artifact,
                      conduct_start='2018-01-01', conduct_end='2018-12-31', program='Medicaid',
                      roles=['billing'], hcpcs_codes=['A0001']) for n in subset]
        path = Path(settings['reference_root']) / f'case-{index}.json'
        path.write_text(json.dumps(cases))
        cfg = cfg | {'references': cfg['references'] + [dict(
            kind='case', filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            known_at='2019-01-01')]}

    def roster(reference_config):
        result = qualify_references(freeze_protocol(reference_config, settings), settings)
        return {r['npi']: r for p in result['payload']['case_benchmark'] for r in load_json(p)}

    before = roster(cfg)
    assert {before[a]['split'], before[b]['split']} == {'test', 'development'}

    organization = organization_spec(e, [organization_record(e, a, b)])
    after = roster(cfg | {'references': [organization, *cfg['references']]})

    assert after[a]['split'] == after[b]['split']
    assert after[a]['identity_group'] == after[b]['identity_group']
    assert after[a]['identity_group_basis'] == 'documented_ownership_or_control'
    assert after[ids[1]]['identity_group_basis'] == 'billing_npi_related_groups_unqualified'


def test_only_supported_dated_ownership_evidence_forms_groups(investigation_env, monkeypatch):
    from fraud_buster.investigations.references import qualify_references

    e = investigation_env
    install_synthetic_curator(e, monkeypatch)
    a, b = '1234567893', '1000000004'
    record = organization_record(e, a, b)
    cfg = e['protocol']['payload']['config']

    def read(records, **patch):
        spec = organization_spec(e, records, **patch)
        protocol = freeze_protocol(cfg | {'references': cfg['references'] + [spec]}, e['settings'])
        result = qualify_references(protocol, e['settings'])
        assert result['state'] == 'complete'
        return load_json(result['payload']['identity_facts'][-1])

    qualified = read([record])
    assert qualified['status'] == 'partially_qualified'
    assert qualified['groups'][0]['members'] == sorted([a, b])
    assert qualified['evidence'][0]['document']['sha256'] == record['document']['sha256']
    assert read([dict(npi_a=a, npi_b=b, name='same', address='same')])['groups'] == []
    assert read([record | {'roles': ['servicing']}])['groups'] == []
    assert read([record | {'span_start': 0}])['groups'] == []
    assert read([record], known_at='2099-01-01')['groups'] == []
    assert read([record | {'end': '2017-01-01', 'start': '2016-01-01'}])['groups'] == []
    assert read([record], source_url='https://example.org/fake-official-document')['groups'] == []
    assert read([record], sign=False)['groups'] == []
    disputed = read([record, organization_record(e, a, b, status='disputed')])
    assert disputed['groups'] == []
    assert disputed['status'] == 'unqualified'


def test_scoring_requires_group_artifact_to_match_pinned_reference_evidence(investigation_env, monkeypatch):
    from fraud_buster.investigations.contracts import make_manifest
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.entity_groups import feature_grouping
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.io import store_json
    from fraud_buster.investigations.references import qualify_references
    e = investigation_env
    install_synthetic_curator(e, monkeypatch)
    settings = e['settings']
    before = e['protocol']['payload']['config']
    spec = organization_spec(e, [organization_record(e, '1234567893', '1000000004')])
    protocol = freeze_protocol(before | {'references': [*before['references'], spec]}, settings)
    cfg = protocol['payload']['config']
    qualified = qualify_population(protocol, settings)
    refs = qualify_references(protocol, settings)
    output = refs['payload']['identity_facts'][-1]
    forged = store_json(load_json(output) | {'groups': []}, settings)
    refs = make_manifest('references', protocol, refs['payload'] | {'identity_facts': [forged]},
                         inputs=refs['input_ids'], artifacts=[forged if a == output else a for a in refs['artifacts']])
    features = build_investigation_features(qualified, refs, protocol, settings)

    with pytest.raises(ValueError, match='group artifact differs'):
        feature_grouping(features, protocol, cfg, settings['artifact_root'])


@pytest.mark.parametrize('group_producer', ['unchanged', 'changed', 'missing'])
def test_adopted_features_resolve_original_pinned_grouping(investigation_env, monkeypatch, group_producer):
    import subprocess

    from fraud_buster.investigations.contracts import make_manifest
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.entity_groups import feature_grouping
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.protocol import adopt_features, adopt_population
    from fraud_buster.investigations.references import qualify_references

    e = investigation_env
    install_synthetic_curator(e, monkeypatch)
    settings = e['settings']
    base = e['protocol']['payload']['config']
    source = organization_spec(e, [organization_record(e, '1234567893', '1000000004')])
    config = base | {'references': [*base['references'], source]}
    old = freeze_protocol(config, settings)
    new = freeze_protocol(config | {'transform_commit': 'c'*40}, settings)
    qualified = qualify_population(old, settings)
    refs = qualify_references(old, settings)
    features = build_investigation_features(qualified, refs, old, settings)
    real = subprocess.check_output

    def unchanged(arguments, **kwargs):
        if arguments[:2] == ['git', 'show']:
            if arguments[2].endswith('/entity_groups.py'):
                if group_producer == 'missing':
                    raise subprocess.CalledProcessError(128, arguments)
                if group_producer == 'changed':
                    return b'older organization grouping semantics'
            return Path(arguments[2].partition(':')[2]).read_bytes()
        return real(arguments, **kwargs)

    monkeypatch.setattr(subprocess, 'check_output', unchanged)
    current = dict(current_qualified=adopt_population(qualified, old, new, settings),
                   current_references=qualify_references(new, settings))
    if group_producer != 'unchanged':
        with pytest.raises(ValueError, match='Feature producer changed; rebuild required'):
            adopt_features(features, qualified, refs, old, new, settings, **current)
        return

    adopted = adopt_features(features, qualified, refs, old, new, settings, **current)
    old_grouping = feature_grouping(features, old, old['payload']['config'], settings['artifact_root'])
    assert feature_grouping(adopted, new, new['payload']['config'], settings['artifact_root']) == old_grouping
    assert len(set(old_grouping[1].values())) == 1
    missing_predecessors = make_manifest('features', old, features['payload'], artifacts=features['artifacts'])
    with pytest.raises(ValueError, match='Original feature predecessors differ'):
        adopt_features(missing_predecessors, qualified, refs, old, new, settings, **current)
