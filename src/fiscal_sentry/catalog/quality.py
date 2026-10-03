"""Immutable source assessments and capability decisions, separate from leads."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact


def record_quality_results(connection, snapshot_id: str, ledger: dict[str,object],
                           decision: dict[str,object], artifact_root: Path) -> dict[str,object]:
    """Persist trusted worker output after publishing its complete issue artifact.

    Caller transactions retain rollback ownership. A catalog failure may leave
    an orphan complete artifact for the later reconciler, never partial rows.
    """
    validated=validate_ledger(ledger)
    if not isinstance(snapshot_id,str) or not re.fullmatch(r'[0-9a-f]{64}',snapshot_id):
        raise ValueError('A pinned snapshot identity is required')
    if not isinstance(decision,dict) or decision.get('contract_version')!=1 or decision.get('kind')!='capability_result':
        raise ValueError('A versioned capability decision is required')
    payload={key:value for key,value in decision.items() if key!='decision_id'}
    if decision.get('decision_id')!=canonical_id('capability_result',payload):
        raise ValueError('Capability decision identity does not match its body')
    if decision.get('ledger_id')!=validated['ledger_id'] or decision.get('scope_hash')!=validated['scope_hash']:
        raise ValueError('Capability decision is not based on this quality population')
    encoded=canonical_json(validated)
    with tempfile.TemporaryDirectory(prefix='.quality-',dir=artifact_root) as folder:
        staged=Path(folder)/'source-quality.json'
        staged.write_bytes(encoded)
        artifact=commit_artifact(staged,artifact_root,hashlib.sha256(encoded).hexdigest())
    artifact_id=canonical_id('artifact',{'content_hash':artifact['sha256']})
    # Locator arrays and duplicate groups live in the artifact, never JSONB.
    summary={key:value for key,value in validated.items() if key not in ('row_sets','flag_row_sets','duplicate_groups')}
    summary['duplicate_group_count']=len(validated['duplicate_groups'])
    summary['source_issue_artifact']=artifact
    stored_decision=json.loads(canonical_json(decision))
    quality_ids=[]
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("""INSERT INTO artifact(artifact_id,content_hash,uri,bytes,format,completion_state)
            VALUES (%s,%s,%s,%s,'source_quality_json','complete') ON CONFLICT DO NOTHING""",
            (artifact_id,artifact['sha256'],artifact['uri'],artifact['bytes']))
        cursor.execute('SELECT * FROM artifact WHERE artifact_id=%s FOR SHARE',(artifact_id,))
        existing=cursor.fetchone()
        if existing is None or existing['content_hash']!=artifact['sha256'] or existing['bytes']!=artifact['bytes'] or existing['completion_state']!='complete':
            raise IntegrityFailure('Existing quality artifact does not match its complete content')
        for revision in validated['scope']['revision_ids']:
            cursor.execute("""INSERT INTO quality_result(snapshot_id,revision_id,check_version,scope_hash,result,metrics,rowset_uri,assessment_id,artifact_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (snapshot_id,revision,validated['policy_version'],validated['scope_hash'],validated['result'],Jsonb(summary),artifact['uri'],validated['ledger_id'],artifact_id))
            cursor.execute('SELECT quality_id,assessment_id FROM quality_result WHERE scope_hash=%s AND check_version=%s AND revision_id=%s',
                (validated['scope_hash'],validated['policy_version'],revision))
            existing=cursor.fetchone()
            if existing is None or existing['assessment_id']!=validated['ledger_id']:
                raise IntegrityFailure('Quality key conflicts with a different immutable assessment')
            quality_ids.append(existing['quality_id'])
        cursor.execute("""INSERT INTO capability_result(snapshot_id,cohort_hash,capability,status,policy_hash,reasons,decision_id,payload)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (snapshot_id,decision['cohort_hash'],decision['capability'],decision['status'],decision['policy_hash'],Jsonb(decision['reasons']),decision['decision_id'],Jsonb(stored_decision)))
        cursor.execute('SELECT capability_id,decision_id,payload FROM capability_result WHERE snapshot_id=%s AND cohort_hash=%s AND capability=%s AND policy_hash=%s',
            (snapshot_id,decision['cohort_hash'],decision['capability'],decision['policy_hash']))
        existing=cursor.fetchone()
        if existing is None or existing['decision_id']!=decision['decision_id'] or existing['payload']!=stored_decision:
            raise IntegrityFailure('Capability key conflicts with a different immutable decision')
        capability_id=existing['capability_id']
    return {'contract_version':1,'quality_ids':quality_ids,'capability_id':capability_id,'source_issue_artifact':artifact}


def read_quality_issues(connection, quality_id: int) -> dict[str,object]:
    """Return a verified artifact reference; legacy/missing evidence is unavailable."""
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT metrics FROM quality_result WHERE quality_id=%s AND assessment_id IS NOT NULL',(quality_id,))
        row=cursor.fetchone()
    artifact=None if row is None else row['metrics'].get('source_issue_artifact')
    if artifact is None or not verify_artifact(artifact):
        return {'kind':'source_quality','status':'unavailable'}
    return {'kind':'source_quality','status':'available','artifact':artifact,'metrics':row['metrics']}
