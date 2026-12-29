"""Explicit Playwright-only fixture server. Never imported by the production app."""
from pathlib import Path
from uuid import uuid4
import uvicorn
from fastapi import Request
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import get_case
from fraud_buster.cases.export_worker import run_export
from fraud_buster.jobs.query_worker import run_query
from fraud_buster.catalog.publication import publish_snapshot
from fraud_buster.features.monthly import artifact_path


def neutral_control(e, chain):
    """Admit a known, unflagged nine-month fixture through the actual case intake."""
    from fraud_buster.contracts.identity import canonical_id
    from fraud_buster.detection.registry import resolve_rule
    from fraud_buster.playbook.review_packets import admit_observation

    env = chain[0]
    cfg = env['protocol']['payload']['config']
    raw = cfg['sources'][0]
    root = env['settings']['raw_root']
    e['settings']['provider_source_roots'].append(root)
    dataset = 'medicaid-provider-spending'
    revision = canonical_id('dataset_revision', dict(dataset_id=dataset, artifact_hash=raw['sha256']))
    source = dict(root=root, uri=(Path(root)/raw['filename']).as_uri(), sha256=raw['sha256'],
                  bytes=raw['bytes'], dataset_id=dataset, revision_id=revision)
    scope = dict(dataset='hcpcs', program='Medicaid', provider_role='billing',
                 cohort='fictional', revision_ids=[revision])
    actor = dict(sub='fictional-analyst', roles=['analyst'], data_scopes=[scope])
    row = dict(billing_npi='1000000004', hcpcs='A0001', service_month='2018-09',
               flagged=False, minimum_scoring_lines=20, baseline_twice=40)
    study = dict(source=source, scope=scope, synthetic=True, observations={'sample': row},
                 rule=resolve_rule('R001', dict(implementation_commit=cfg['transform_commit'])))
    study['sample_id'] = canonical_id('review_comparison_v1', study)
    return admit_observation(e['db'], actor, study, 'sample', e['settings'])['case_id']


def test_browser_server(api_env,tmp_path,investigation_chain,provider_input):
    e=api_env;app=e['app']
    # These are synthetic source cells and attestation fixtures, never live people.
    from fraud_buster.evidence.provider import build_provider_dossier
    from fraud_buster.cases.provider_cases import register_provider_dossier
    from independent_fixture import authority_settings
    native_input=provider_input|dict(artifact_root=e['settings']['artifact_root'])
    e['settings'].update(authority_settings(e['settings'],tmp_path/'synthetic-review-authority.json'))
    e['settings']['provider_source_roots']=[provider_input['source']['root']]
    native_bundle=build_provider_dossier(**native_input,include_exhibits=True)
    from fraud_buster.playbook.drafts import Trial
    e['services']['draft_trial'] = Trial({native_bundle['bundle_id']: 'synthetic'})
    native_actor=dict(sub='fictional-analyst',roles=['analyst'],data_scopes=[provider_input['scope']])
    register_provider_dossier(e['db'],native_actor,native_bundle,e['settings'])
    from tests.integration.browser.attribution_fixture import attribution_dossiers
    attribution = attribution_dossiers(e, native_input, native_actor)
    from test_status_context import reference,publish
    status_exhibit=publish(e,tmp_path,reference(e,tmp_path,effective='2018-09-15'))
    publish(e,tmp_path,reference(e,tmp_path,effective='2026-01-01'))
    full_scopes=[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')},
      {'dataset':'revoked','program':'Medicare','provider_role':'provider','cohort':'fictional'}]
    import runpy
    graph=runpy.run_path('tests/integration/queries/test_neighborhood.py')['graph_fixture'](e['db'],tmp_path/'graph',105)
    graph_scopes=[scope.model_dump() for scope in graph['actor'].data_scopes]
    from tests.integration.linkage.test_review import sample
    from fraud_buster.linkage.review import register_link_proposal
    link_root=tmp_path/'links';link_root.mkdir()
    proposal,_,operator,_,_=sample(link_root,e['scope'])
    register_link_proposal(e['db'],operator,proposal)
    from investigation_fixture import cluster_setup
    cluster_snapshot,cluster_actor=cluster_setup(e['db'],investigation_chain)
    observation_case=neutral_control(e,investigation_chain)
    from deep_fixtures.demo import seed_demo
    from fraud_buster.deep_dive.source import SCOPE
    deep_case = seed_demo(e, tmp_path)
    from fraud_buster.automation.replay import prepare_episode
    prepare_episode(e['db'],deep_case,dict(sub='fictional-analyst',roles=['analyst'],data_scopes=[SCOPE]),
                    None,e['settings'])

    @app.get('/__test__/oig')
    def oig_bootstrap():
        from oig_fixture import seed
        return seed(e)

    @app.get('/__test__/deep')
    def deep_bootstrap():
        reviewers = {name: e['token'](sub=name, roles=['reviewer'], data_scopes=[SCOPE])
                     for name in ('r1', 'r2', 'r3')}
        return dict(case_id=deep_case['case_id'], classification='synthetic',
                    analyst=e['token'](data_scopes=[SCOPE]), **reviewers)

    config=uvicorn.Config(app,host='127.0.0.1',port=8081,log_level='warning')
    server=uvicorn.Server(config)

    @app.get('/__test__/bootstrap')
    def bootstrap():
        return {'cluster_snapshot':cluster_snapshot,'cluster_analyst':e['token'](data_scopes=cluster_actor['data_scopes']),'cluster_reviewer':e['token'](sub='fictional-reviewer',roles=['reviewer'],data_scopes=cluster_actor['data_scopes']),'link_proposal_id':proposal['proposal_id'],'graph_analyst':e['token'](data_scopes=graph_scopes),'graph_snapshot':graph['manifest']['snapshot_id'],'status_analyst':e['token'](data_scopes=full_scopes),'status_exhibit':status_exhibit['exhibit_id'],'analyst':e['token'](),'reviewer':e['token'](sub='fictional-reviewer',roles=['reviewer']),
                'snapshot':e['publication']['snapshot_id'],'new_snapshot':e['clean']['snapshot_id'],
                'attribution':attribution,'restricted':e['token'](data_scopes=[full_scopes[1]]),
                'native_dossier':native_bundle['dossier_id'],'observation_case':observation_case,
                'native_reviewers':{name:e['token'](sub=name,roles=['reviewer']) for name in ('r1','r2','r3')}}

    @app.post('/__test__/followup/{case_id}/{round_id}')
    def followup(case_id: str, round_id: str, request: Request):
        """Simulate an operator publishing an independent record after disclosure."""
        import json
        actor = app.state.auth(request).model_dump()
        case = get_case(request.state.connection, case_id, actor)
        assert case['independent_review']['round_id'] == round_id
        finding = dict(classification='synthetic', authority='payer', finding_id='remittance-11',
                       case_id=case_id, round_id=round_id, question_id='case', version='1',
                       source_record='payer-ledger-7', effective_start='2018-01-01', effective_end='2018-12-31',
                       available_at='2019-02-01T00:00:00Z', scope=full_scopes[0], outcome='explained')
        path = tmp_path / 'followup.json'
        path.write_text(json.dumps(dict(contract_version=1, findings=[finding])))
        e['settings']['followup_file'] = path
        return {'published': True}

    @app.post('/__test__/compete/{case_id}')
    def compete(case_id:str,request:Request):
        actor=app.state.auth(request).model_dump();connection=request.state.connection
        case=get_case(connection,case_id,actor)
        return apply_command(connection,case_id,actor,{'command_id':str(uuid4()),'type':'add_note',
            'expected_version':case['version'],'reason':'Competing session review',
            'evidence_refs':[], 'parameters':{'note':'Another session saved an observation'}})

    @app.post('/__test__/activate')
    def activate(request:Request):
        current=request.state.connection.execute("SELECT generation FROM snapshot_channel WHERE channel_name='pilot'").fetchone()[0]
        return publish_snapshot(request.state.connection,e['clean'],'pilot',current)

    @app.post('/__test__/restore')
    def restore(request:Request):
        current=request.state.connection.execute("SELECT generation FROM snapshot_channel WHERE channel_name='pilot'").fetchone()[0]
        return publish_snapshot(request.state.connection,e['publication'],'pilot',current)

    @app.post('/__test__/build')
    def build(request:Request):
        connection=request.state.connection;actor=app.state.auth(request).model_dump()
        exports=connection.execute("SELECT job_id FROM export_job WHERE state='queued'").fetchall()
        for row in exports:run_export(connection,str(row[0]),Path(e['settings']['artifact_root']))
        jobs=connection.execute("SELECT request_id FROM analysis_request WHERE endpoint='query' AND status='queued' AND principal_id=%s",(actor['sub'],)).fetchall()
        for row in jobs:run_query(connection,str(row[0]),actor,e['settings'])
        return {'exports':len(exports),'queries':len(jobs)}

    originals={}
    @app.post('/__test__/evidence/{mode}')
    def evidence(mode:str):
        if mode not in {'tamper','restore'}: raise ValueError('Invalid fixture operation')
        paths={artifact_path(item['artifact']) for bundle in e['publication']['bundles'] for item in bundle['files'] if item['path']=='lineage/contributing-rows.parquet'}
        for path in paths:
            if mode=='tamper':
                originals.setdefault(path,path.read_bytes());path.unlink();path.write_bytes(b'tampered synthetic exhibit')
            elif path in originals:
                path.unlink();path.write_bytes(originals[path]);path.chmod(0o444)
        return {'evidence':mode}

    @app.post('/__test__/shutdown')
    def shutdown():
        server.should_exit=True
        return {'stopped':True}

    try: server.run()
    finally:
        for path,content in originals.items():
            path.unlink(missing_ok=True);path.write_bytes(content);path.chmod(0o444)
