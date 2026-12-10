"""Restartable external-data campaigns; processing success is not discovery success."""
import fcntl,json,os,time
from pathlib import Path
from fraud_scout.contracts.identity import canonical_json,canonical_id
from fraud_scout.investigations.execution import verify_execution
from fraud_scout.investigations.contracts import Settings,validate_manifest,make_manifest
from fraud_scout.investigations.protocol import freeze_protocol
from fraud_scout.investigations.io import require_inputs,store_json,load_json
from fraud_scout.investigations.curation import qualify_population,_verified
from fraud_scout.investigations.references import qualify_references
from fraud_scout.investigations.features import build_investigation_features
from fraud_scout.investigations.model_runner import fit_score_population_supervised as fit_score_population
from fraud_scout.investigations.similarity import cluster_similarity
from fraud_scout.investigations.communities import discover_communities
from fraud_scout.investigations.assessment import assess_clusters
from fraud_scout.investigations.evaluation import evaluate_campaign
from fraud_scout.investigations.evidence import package_clusters


PARENTS=dict(qualified=[],references=[],features=['qualified','references'],scores=['features'],similarity=['scores','features'],
    communities=['features','scores','references'],assessments=['communities','similarity','features','references'],
    evaluation=['features','scores','assessments','references'],packages=['assessments','evaluation','qualified','references','features','scores','similarity','communities'])


def require_predecessors(value,by,protocol):
    name=value['stage'];expected={by[k]['manifest_id'] for k in PARENTS[name]}
    if name in ('qualified','references'):expected={protocol['manifest_id']}
    if not expected<=set(value['input_ids']):raise ValueError('Checkpoint predecessor identity differs')


def checkpoint(path,value):
    temporary=path.with_suffix('.tmp');temporary.write_bytes(canonical_json(value));temporary.replace(path)


def finish_campaign(stages,protocol,settings,elapsed):
    by={m['stage']:m for m in stages};clusters=[load_json(a) for a in by['assessments']['payload']['clusters']]
    credible=sum(c['status']=='credible_cluster' for c in clusters)
    findings=dict(identification_goal_achieved=credible>0,credible_clusters=credible,assessed_communities=len(clusters),population=by['qualified']['coverage'],
        score_coverage=by['scores']['coverage'],feature_coverage=by['features']['coverage'],model_promotion=[load_json(a) for a in by['evaluation']['payload']['promotion']],
        data_requests=['Independent authenticated member reviews','Verified exact-NPI public-case benchmark with conduct intervals','Qualified clinical service-family mapping','Historical exclusion, reinstatement and waiver coverage'],
        interpretation='potential_concerns_only_no_automatic_referral',elapsed_seconds=elapsed)
    evidence=[store_json(m,settings) for m in stages];report=store_json(findings,settings)
    coverage=by['qualified']['coverage'].copy();coverage['metrics']=coverage['metrics']|dict(campaign_elapsed_seconds=elapsed)
    return make_manifest('campaign',protocol,dict(stage_manifests=evidence,findings=[report]),coverage,inputs=[m['manifest_id'] for m in stages],
        artifacts=evidence+[report],reasons=[] if credible else ['identification_goal_unmet'])


def run_investigation(config,settings,resume_run_id=None,reviews=None):
    verify_execution(config)
    Settings.model_validate(settings);protocol=freeze_protocol(config,settings);root=Path(settings['build_root']);run_id=protocol['manifest_id'];started=time.monotonic();protocol_id=run_id
    if reviews:run_id=canonical_id('campaign_review_run',dict(protocol_id=protocol_id,review_hash=canonical_id('review_input',reviews)))
    # A campaign ID is the protocol identity; an accepted campaign manifest also resolves to it on resume.
    prior_path=root/f'campaign-{run_id}.json'
    if resume_run_id and resume_run_id!=run_id:
        if not prior_path.exists() or validate_manifest(json.loads(prior_path.read_bytes()))['manifest_id']!=resume_run_id:
            return make_manifest('campaign',protocol,None,state='blocked',reasons=['resume_protocol_mismatch'])
    deadline=started+Settings.model_validate(settings).timeout_seconds
    lock=os.open(root/'investigation-campaign.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return make_manifest('campaign',protocol,None,state='blocked',reasons=['another_campaign_is_active'])
        active='qualified'
        _verified(config,settings)
        if prior_path.exists():
            prior=validate_manifest(json.loads(prior_path.read_bytes()));require_inputs(protocol,prior)
            retained=[load_json(a) for a in prior['payload']['stage_manifests']];require_inputs(protocol,*retained)
            parents={}
            for value in retained:require_predecessors(value,parents,protocol);parents[value['stage']]=value
            return prior
        checkpoint(root/f'protocol-{protocol_id}.json',protocol);stages=[];by={}
        def execute(name,fn):
            stage_key=run_id if name in ('assessments','evaluation','packages') else protocol_id
            path=root/f'{name}-{stage_key}.json'
            if path.exists():
                value=validate_manifest(json.loads(path.read_bytes()));require_inputs(protocol,value)
            else:
                value=fn()
                if value['state']=='complete':checkpoint(path,value)
            if value['state']=='complete':require_predecessors(value,by,protocol)
            stages.append(value);by[name]=value
            return value
        specifications=[('qualified',lambda:qualify_population(protocol,settings)),('references',lambda:qualify_references(protocol,settings)),
            ('features',lambda:build_investigation_features(by['qualified'],by['references'],protocol,settings)),
            ('scores',lambda:fit_score_population(by['features'],protocol,settings,deadline=deadline)),
            ('similarity',lambda:cluster_similarity(by['scores'],by['features'],protocol,settings)),
            ('communities',lambda:discover_communities(by['features'],by['scores'],by['references'],protocol,settings)),
            ('assessments',lambda:assess_clusters(by['communities'],by['similarity'],by['features'],by['references'],(reviews or {}).get('communities'),protocol,settings)),
            ('evaluation',lambda:evaluate_campaign(by['features'],by['scores'],by['assessments'],by['references'],(reviews or {}).get('evaluation'),protocol,settings)),
            ('packages',lambda:package_clusters(by['assessments'],by['evaluation'],[by[k] for k in ('qualified','references','features','scores','similarity','communities')],protocol,settings))]
        for name,fn in specifications:
            active=name
            value=execute(name,fn)
            if value['state']!='complete':
                return make_manifest('campaign',protocol,None,value['coverage'],state=value['state'],inputs=[m['manifest_id'] for m in stages],reasons=[name+'_'+value['state']]+value['reasons'])
        result=finish_campaign(stages,protocol,settings,time.monotonic()-started);checkpoint(prior_path,result);return result
    except (ValueError,OSError):
        return make_manifest('campaign',protocol,None,state='failed',reasons=[active+'_failed' if not prior_path.exists() else 'checkpoint_integrity_failure'])
    finally:os.close(lock)
