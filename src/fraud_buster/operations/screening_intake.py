"""Trusted local screening intake into native, unreviewed provider cases.

Reports supply assertions and selection order. Only explicit operator paths,
scopes and expected hashes authorize reads; native admission verifies the entire
original publisher source again for every dossier. No HTTP intake is exposed.
"""
from bisect import bisect_right
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import UUID, uuid4

import duckdb
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.api.auth import principal
from fraud_buster.cases.provider_cases import register_provider_dossier, create_provider_case
from fraud_buster.cases.service import authorize
from fraud_buster.contracts.errors import FraudBusterError, IntegrityFailure, IdempotencyConflict
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.detection.registry import validate_rule
from fraud_buster.evidence.provider import build_provider_dossier, verify_provider_dossier
from fraud_buster.runtime.config import validate_settings

VERSION = 1
EXPECTED_COUNT = 24
MAX_JSON_BYTES = 8 * 1024**2
MAX_REPORT_BYTES = 100 * 1024**2
MAX_LOCATORS = 1_000_000
_REQUIRED_INPUTS = {'verified-screen.json', 'source-integrity.json', 'initial_candidates.json',
                    'relative_growth.sql', 'high_volume_growth.sql', 'source-cells.parquet', 'verify_screen.py'}
_CONFIG_KEYS = {'contract_version', 'settings', 'database_url_file', 'schema', 'provider_source_roots',
                'operator_subject', 'report_dir', 'input_sha256', 'source', 'source_commit',
                'feature_manifest_id', 'rule_hash', 'config_hash', 'cohort', 'expected_count', 'data_scopes'}
_LIMITATIONS = ['National service-month activity does not identify payer state, adjudication or payment date.',
                'Released claim lines are not distinct claims, patients, visits, hours or units.',
                'Prior-year seasonality is informational and outside this nine-month dossier.',
                'Screening selection is not a finding of fraud or improper payment.',
                'No qualified model, peer context or independent human review is supplied by intake.']
_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError, FraudBusterError, psycopg.Error, duckdb.Error, pa.ArrowException)


def _hash(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024**2):result.update(chunk)
    return result.hexdigest()


def _hex(value, length=64):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{'+str(length)+'}', value):
        raise ValueError('Invalid pinned identity')
    return value


def _path(value, *, directory=False):
    if not isinstance(value, str):raise ValueError('Operator paths must be strings')
    path = Path(value)
    if not path.is_absolute() or path.is_symlink() or path.resolve() != path:
        raise ValueError('Operator paths must be absolute and canonical without symlinks')
    if not (path.is_dir() if directory else path.is_file()):raise ValueError('Required local input is unavailable')
    return path


def _json(path, budget=MAX_JSON_BYTES):
    path = _path(str(path))
    if path.stat().st_size > budget:raise ValueError('JSON input exceeds its bounded budget')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:raise ValueError('Duplicate JSON key')
            result[key] = value
        return result
    return json.loads(path.read_bytes(), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON number')))


def _operator_scopes(config, primary):
    """Bound explicit operator authority; reports never extend permissions."""
    scopes=config.get('data_scopes', [primary])
    if not isinstance(scopes,list) or not 1 <= len(scopes) <= 3:
        raise ValueError('Operator data scopes require one to three explicit scopes')
    fields=('dataset','program','provider_role','cohort')
    allowed={('hcpcs','Medicaid','billing'), ('enrollment','Medicaid','provider'), ('revoked','Medicare','provider')}
    seen=set()
    for scope in scopes:
        if not isinstance(scope,dict) or set(scope)!=set(fields) or any(type(scope[key]) is not str for key in fields):
            raise ValueError('Operator scope fields must be exact string values')
        identity=tuple(scope[key] for key in fields[:3])
        if identity not in allowed or scope['cohort']!=config['cohort'] or identity in seen:
            raise ValueError('Operator scope is unknown, duplicated or outside the configured cohort')
        seen.add(identity)
    if primary not in scopes:raise ValueError('The primary screening scope is required')
    return [dict(scope) for scope in scopes]


def load_intake_config(config_path):
    """Validate trusted operator JSON; never read paths declared by reports."""
    config = _json(config_path)
    if not isinstance(config, dict) or set(config)-_CONFIG_KEYS or _CONFIG_KEYS-{'schema','data_scopes'}-set(config):
        raise ValueError('Invalid operator configuration fields')
    if type(config['contract_version']) is not int or config['contract_version'] != VERSION or type(config['expected_count']) is not int or config['expected_count'] != EXPECTED_COUNT:
        raise ValueError('This bounded intake requires exactly 24 declared records')
    for key in ('operator_subject', 'cohort'):
        if not isinstance(config[key], str) or not config[key].strip() or config[key].strip() != config[key] or len(config[key]) > 256:
            raise ValueError('Invalid operator subject or cohort')
    schema = config.get('schema')
    if schema is not None and (not isinstance(schema, str) or not re.fullmatch('[a-z_][a-z0-9_]{0,62}', schema)):
        raise ValueError('Invalid isolated schema')
    for key in ('feature_manifest_id', 'rule_hash', 'config_hash'):_hex(config[key])
    _hex(config['source_commit'], 40)
    env = config['settings']
    if not isinstance(env, dict) or 'DATABASE_URL' in env:raise ValueError('Database credentials require a separate local file')
    secret = _path(config['database_url_file'])
    if secret.stat().st_size > 16*1024 or secret.stat().st_mode & 0o077:raise ValueError('Database credential file must be private and bounded')
    for key in ('HHS_DATA_ROOT', 'FRAUD_BUSTER_BUILD_ROOT', 'FRAUD_BUSTER_ARTIFACT_ROOT'):
        _path(env.get(key), directory=True)
    settings = validate_settings(env | {'DATABASE_URL': secret.read_text().strip()})
    for key in ('raw_root', 'build_root', 'artifact_root'):_path(str(settings[key]), directory=True)
    roots = config['provider_source_roots']
    if not isinstance(roots, list) or not 1 <= len(roots) <= 16 or len(set(roots)) != len(roots):raise ValueError('Explicit source read roots are required')
    roots = [_path(p, directory=True) for p in roots]
    report_dir = _path(config['report_dir'], directory=True)
    inputs = config['input_sha256']
    if not isinstance(inputs, dict) or not _REQUIRED_INPUTS <= inputs.keys() or len(inputs) > 32:raise ValueError('Pinned report inventory is incomplete')
    for name, digest in inputs.items():
        if not isinstance(name, str) or Path(name).name != name or name in {'.', '..'}:raise ValueError('Invalid pinned report name')
        _hex(digest)
    source = config['source']
    if not isinstance(source, dict) or set(source) != {'path', 'sha256', 'bytes', 'revision_id', 'population_rows'}:raise ValueError('Invalid operator source descriptor')
    raw = _path(source['path'])
    if raw.parent not in roots:raise ValueError('Source is outside the configured direct read roots')
    _hex(source['sha256']);_hex(source['revision_id'])
    for key in ('bytes', 'population_rows'):
        if type(source[key]) is not int or source[key] <= 0:raise ValueError('Invalid original source bounds')
    revision = canonical_id('dataset_revision', dict(dataset_id='medicaid-provider-spending', artifact_hash=source['sha256']))
    if source['revision_id'] != revision:raise IntegrityFailure('Source revision differs from the expected source digest')
    scope = dict(dataset='hcpcs', program='Medicaid', provider_role='billing', cohort=config['cohort'], revision_ids=[revision])
    settings['provider_source_roots'] = [str(p) for p in roots]
    if schema is not None:settings['schema'] = schema
    primary={k:scope[k] for k in ('dataset','program','provider_role','cohort')}
    actor = dict(sub=config['operator_subject'], roles=['analyst'], data_scopes=_operator_scopes(config,primary))
    return config | dict(settings=settings, report_dir=report_dir, actor=actor, scope=scope,
                         native_source=dict(root=str(raw.parent), uri=raw.as_uri(), sha256=source['sha256'],
                                            bytes=source['bytes'], dataset_id='medicaid-provider-spending', revision_id=revision))


def _record(candidate, config):
    # Preserve the declared position even when a selected record is malformed.
    # Validation belongs to its own outcome, after the complete bounded list is pinned.
    candidate = candidate if isinstance(candidate, dict) else {}
    return dict(source_revision_id=config['source']['revision_id'], role='billing', program='Medicaid',
                npi=candidate.get('billing_npi'), code=candidate.get('hcpcs'),
                start_month=candidate.get('window_start'), end_month=candidate.get('service_month'),
                rule_hash=config['rule_hash'], config_hash=config['config_hash'])


def _validate_record(record):
    provider, status = npi(record['npi'])
    if status != 'structurally_valid' or provider != record['npi'] or not isinstance(record['code'], str) or not re.fullmatch('[A-Z0-9]{5}', record['code']):
        raise ValueError('Invalid selected provider/code')
    if record['start_month'] != month_name(month_index(record['end_month'])-8):
        raise ValueError('Selected window is not nine consecutive months')


def _record_id(record):return canonical_id('screening_record_v1', record)


def _prepare(config):
    folder = config['report_dir']
    for name, expected in config['input_sha256'].items():
        path = _path(str(folder/name))
        if path.stat().st_size > MAX_REPORT_BYTES or _hash(path) != expected:raise IntegrityFailure('Pinned screening input differs')
    verified = _json(folder/'verified-screen.json');integrity = _json(folder/'source-integrity.json');initial = _json(folder/'initial_candidates.json')
    source = config['source'];raw = Path(source['path'])
    if raw.stat().st_size != source['bytes'] or _hash(raw) != source['sha256']:raise IntegrityFailure('Original publisher source differs')
    if integrity.get('verified') is not True or integrity.get('sha256') != source['sha256'] or integrity.get('bytes') != source['bytes']:
        raise IntegrityFailure('Screening source metadata differs')
    if verified.get('source_parquet_sha256') != source['sha256'] or verified.get('source_commit') != config['source_commit']:
        raise IntegrityFailure('Screening source provenance differs')
    if verified.get('feature_manifest_id') != config['feature_manifest_id'] or initial.get('feature_manifest_id') != config['feature_manifest_id']:
        raise IntegrityFailure('Screening feature identity differs')
    rule = validate_rule(verified['rule'])
    if rule['rule_hash'] != config['rule_hash'] or rule['config_hash'] != config['config_hash'] or rule['implementation_commit'] != config['source_commit']:
        raise IntegrityFailure('Screening rule identity differs')
    evaluations = verified['evaluations']
    if type(verified.get('evaluation_count')) is not int or type(verified.get('reconciled_count')) is not int or verified['evaluation_count'] != EXPECTED_COUNT or verified['reconciled_count'] != EXPECTED_COUNT or not isinstance(evaluations, list) or len(evaluations) != EXPECTED_COUNT:
        raise ValueError('Screening enumeration is incomplete')
    rankings = initial['rankings']
    if set(rankings) != {'relative_growth', 'high_volume_growth'} or any(not isinstance(rankings[k], list) or len(rankings[k]) != 12 for k in rankings):
        raise ValueError('Screening rankings are incomplete')
    candidates = rankings['relative_growth'] + rankings['high_volume_growth']
    if [item['candidate'] for item in evaluations] != candidates:raise IntegrityFailure('Screening order or ranking membership differs')
    records = [_record(item['candidate'], config) for item in evaluations]
    ids = [_record_id(r) for r in records]
    if len(set(ids)) != EXPECTED_COUNT:raise ValueError('Duplicate screening record identity')
    selected = [dict(record_id=identity, record=record, membership=dict(selector='relative_growth' if index < 12 else 'high_volume_growth', rank=index%12+1))
                for index, (identity, record) in enumerate(zip(ids, records))]
    basis = dict(contract_version=VERSION, source_revision_id=source['revision_id'], source_sha256=source['sha256'],
                 source_commit=config['source_commit'], feature_manifest_id=config['feature_manifest_id'],
                 rule_hash=config['rule_hash'], config_hash=config['config_hash'], cohort=config['cohort'],
                 selector_sha256={name:config['input_sha256'][name] for name in ('relative_growth.sql','high_volume_growth.sql')}, records=selected)
    with pq.ParquetFile(raw) as parquet:
        offsets=[];total=0
        for index in range(parquet.num_row_groups):offsets.append(total);total+=parquet.metadata.row_group(index).num_rows
    if total != source['population_rows']:raise IntegrityFailure('Original publisher population differs')
    cells_path = folder/'source-cells.parquet'
    if pq.read_metadata(cells_path).num_rows > MAX_LOCATORS:raise ValueError('Extraction exceeds the locator budget')
    cells = pq.read_table(cells_path, columns=['billing_npi','hcpcs','service_month','physical_ordinal']).to_pylist()
    return dict(rule=rule, evaluations=evaluations, selection_basis=basis, selection_id=canonical_id('screening_selection_v1', basis), cells=cells, offsets=offsets, total=total)


def _locators(prepared, record):
    result=[]
    for row in prepared['cells']:
        if row['billing_npi'] != record['npi'] or row['hcpcs'] != record['code'] or not record['start_month'] <= row['service_month'] <= record['end_month']:continue
        ordinal = row['physical_ordinal']
        if type(ordinal) is not int or not 0 <= ordinal < prepared['total']:raise IntegrityFailure('Original row ordinal is outside the source')
        group = bisect_right(prepared['offsets'], ordinal)-1;within=ordinal-prepared['offsets'][group]
        result.append(dict(source_revision_id=record['source_revision_id'], row_group=group, row_in_group=within, physical_ordinal=ordinal,
                           source_row_id=canonical_id('source_row', dict(revision_id=record['source_revision_id'], row_group=group, row_in_group=within))))
    if not 1 <= len(result) <= MAX_LOCATORS:raise IntegrityFailure('Original window locators are unavailable')
    return result


def _calculation(value):
    """All-history prior-year observations are informational, not R001 inputs."""
    result=deepcopy(value);result['trigger'].pop('seasonality', None)
    return result


def _bundle(config, prepared, index):
    item=prepared['evaluations'][index];selected=prepared['selection_basis']['records'][index];record=selected['record'];evaluation=item['evaluation']
    _validate_record(record)
    if item.get('source_reconciled') is not True:raise IntegrityFailure('Selected record was not reconciled')
    names=[month_name(i) for i in range(month_index(record['end_month'])-8, month_index(record['end_month'])+1)]
    if evaluation['baseline_months'] != names[:6] or evaluation['scoring_months'] != names[6:] or len(evaluation['baseline_counts']) != 6 or len(evaluation['scoring_counts']) != 3:
        raise IntegrityFailure('Reported calculation window differs')
    counts=dict(zip(names, evaluation['baseline_counts']+evaluation['scoring_counts']))
    bundle=build_provider_dossier(source=config['native_source'], locators=_locators(prepared, record),
        subject=dict(npi=record['npi'], role='billing', program='Medicaid', code=record['code']), scope=config['scope'],
        end_month=record['end_month'], monthly_counts=counts, rule=prepared['rule'],
        hypothesis='Persistent released-line growth requires independent investigation',
        coverage=dict(contract='screening_intake_v1', selection_id=prepared['selection_id'], record_id=selected['record_id'],
                      record_identity=record, membership=selected['membership'], selection_basis=prepared['selection_basis'],
                      source_population_rows=prepared['total'], scope='complete original provider/code/nine-month window'),
        limitations=_LIMITATIONS, artifact_root=config['settings']['artifact_root'])
    if _calculation(bundle['calculation']) != _calculation(evaluation):raise IntegrityFailure('Reported R001 calculation differs from original cells')
    return bundle


def _write_receipt(path, receipt):
    path=Path(path);parent=_path(str(path.parent), directory=True)
    if path.is_symlink() or (path.exists() and not path.is_file()) or parent/path.name != path:raise ValueError('Invalid private receipt destination')
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.intake-',dir=parent,delete=False) as stream:
            temporary=Path(stream.name);os.fchmod(stream.fileno(),0o600);stream.write(canonical_json(receipt));stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
        descriptor=os.open(parent,os.O_RDONLY)
        try:os.fsync(descriptor)
        finally:os.close(descriptor)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


def _implementation_commit():
    try:
        result=subprocess.run(['git','rev-parse','HEAD'],cwd=Path(__file__).resolve().parents[3],capture_output=True,text=True,timeout=5,check=True)
        return _hex(result.stdout.strip(),40)
    except (OSError,ValueError,subprocess.SubprocessError):return None


def _worktree_dirty():
    """Report base-HEAD divergence including untracked files, or unknown."""
    try:
        result=subprocess.run(['git','status','--porcelain=v1','--untracked-files=normal'],
                              cwd=Path(__file__).resolve().parents[3],capture_output=True,
                              text=True,timeout=5,check=True)
        return bool(result.stdout)
    except (OSError,subprocess.SubprocessError):return None


def _error(exc):return getattr(exc,'code','invalid_input')


def _connection_factory(settings):
    def acquire():
        connection=psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True)
        try:
            if settings.get('schema'):connection.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(settings['schema'])))
        except BaseException:
            connection.close();raise
        return connection
    return acquire


def run_screening_intake(config_path, receipt_path, *, connection_factory=None, on_record_committed=None):
    """Process a fixed ordered selection; each registration+case commits together.

    A crash after commit is recovered by native case idempotency, independently
    of receipt progress. The optional callback is an injected crash-test seam.
    """
    receipt=dict(contract_version=VERSION, importer='screening_intake_v1', implementation_commit=_implementation_commit(),
                 worktree_dirty=_worktree_dirty(), importer_source_sha256=_hash(Path(__file__).resolve()),
                 run_id=str(uuid4()), started_at=datetime.now(timezone.utc).isoformat(), state='running',
                 expected_count=EXPECTED_COUNT, attempted_count=0, counts=dict(accepted=0,duplicate=0,failed=0), records=[])
    try:
        config=load_intake_config(config_path)
        receipt.update(operator_subject=config['operator_subject'], input_sha256=config['input_sha256'])
        if Path(receipt_path).exists():
            prior=_json(receipt_path)
            if prior.get('operator_subject') is not None and prior['operator_subject'] != config['operator_subject']:raise IdempotencyConflict('Receipt belongs to a different importer principal')
        prepared=_prepare(config)
        receipt.update(selection_id=prepared['selection_id'], selection_basis=prepared['selection_basis'])
    except _ERRORS as exc:
        receipt.update(state='failed',error_code=_error(exc),error_stage='preflight')
        _write_receipt(receipt_path,receipt);return receipt
    _write_receipt(receipt_path,receipt)
    factory=connection_factory or _connection_factory(config['settings'])
    for index, selected in enumerate(prepared['selection_basis']['records']):
        outcome=dict(index=index, **selected)
        stage='native_build'
        try:
            bundle=_bundle(config,prepared,index)
            outcome.update(dossier_id=bundle['dossier_id'], bundle_id=bundle['bundle_id'])
            key='provider-intake:'+bundle['dossier_id'];body=dict(dossier_id=bundle['dossier_id'],title=f"Screening review: {bundle['subject']['npi']} / {bundle['subject']['code']} / {bundle['window']['end_month']}",unassigned=True)
            with factory() as connection, connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
                intake_lock=canonical_id('screening_intake_dossier',dict(dossier_id=bundle['dossier_id']))
                cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(intake_lock[:15],16),))
                lock=canonical_id('case_key',dict(principal=config['operator_subject'],key=key))
                cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(lock[:15],16),))
                cursor.execute('SELECT case_id,body_hash FROM review_case WHERE principal_id=%s AND idempotency_key=%s',(config['operator_subject'],key));prior=cursor.fetchone()
                if prior and prior['body_hash'] != canonical_id('provider_case_creation',body):raise IdempotencyConflict('Existing intake case body differs')
                # A changed subject must not make a second case for this intake.
                cursor.execute('SELECT principal_id FROM review_case WHERE idempotency_key=%s AND principal_id<>%s LIMIT 1',(key,config['operator_subject']))
                if cursor.fetchone():raise IdempotencyConflict('Dossier intake belongs to a different operator')
                stage='registration';registration=register_provider_dossier(connection,config['actor'],bundle,config['settings'])
                stage='case_creation';case=create_provider_case(connection,config['actor'],key,body)
                outcome.update(case_id=case['case_id'], registration_status=registration['status'], outcome='duplicate' if prior else 'accepted')
            if on_record_committed:on_record_committed(outcome)
        except _ERRORS as exc:
            outcome.update(outcome='failed',error_code=_error(exc),error_stage=stage)
        receipt['records'].append(outcome);receipt['attempted_count']+=1;receipt['counts'][outcome['outcome']]+=1
        _write_receipt(receipt_path,receipt)
    receipt['state']='complete' if receipt['counts']['failed']==0 else 'failed'
    receipt['completed_at']=datetime.now(timezone.utc).isoformat()
    _write_receipt(receipt_path,receipt)
    return receipt


def _verify_intake_receipt(connection, receipt_path, actor, settings):
    """Check all ordered native outcomes and current pins using bounded CAS reads.

    Historical unreviewed/unassigned creation is checked separately from current
    workflow state, so legitimate investigation work never resets demo health.
    The reader's identity may differ from the fixed importer principal.
    """
    receipt=_json(receipt_path);person=principal(actor);person.require_action('read')
    if receipt.get('contract_version') != VERSION or receipt.get('importer') != 'screening_intake_v1' or receipt.get('state') != 'complete' or receipt.get('expected_count') != EXPECTED_COUNT or receipt.get('attempted_count') != EXPECTED_COUNT:
        raise IntegrityFailure('Intake receipt is incomplete')
    inputs=receipt['input_sha256']
    if not isinstance(inputs,dict) or not _REQUIRED_INPUTS<=inputs.keys() or len(inputs)>32:raise IntegrityFailure('Intake input inventory is incomplete')
    for name,digest in inputs.items():
        if not isinstance(name,str) or Path(name).name!=name or name in {'.','..'}:raise IntegrityFailure('Intake input inventory differs')
        _hex(digest)
    basis=receipt['selection_basis'];selected=basis['records'];records=receipt['records']
    if basis['selector_sha256']!={name:inputs[name] for name in ('relative_growth.sql','high_volume_growth.sql')}:raise IntegrityFailure('Intake selector provenance differs')
    if len(selected)!=EXPECTED_COUNT or len(records)!=EXPECTED_COUNT or receipt['selection_id']!=canonical_id('screening_selection_v1',basis):raise IntegrityFailure('Intake selection differs')
    counts=dict(accepted=0,duplicate=0,failed=0);seen=set();cases=set();operator=receipt['operator_subject']
    if not isinstance(operator,str) or not operator.strip():raise IntegrityFailure('Intake operator is unavailable')
    roots={str(Path(root)) for root in settings.get('provider_source_roots',[])}
    for index,(entry,selection) in enumerate(zip(records,selected)):
        identity=_record_id(selection['record'])
        if entry.get('index')!=index or selection['record_id']!=identity or any(entry.get(k)!=selection[k] for k in ('record_id','record','membership')) or identity in seen or entry.get('outcome') not in {'accepted','duplicate'} or entry.get('registration_status') not in {'registered','already_registered'}:
            raise IntegrityFailure('Intake record accounting differs')
        if selection['membership'] != dict(selector='relative_growth' if index<12 else 'high_volume_growth',rank=index%12+1):raise IntegrityFailure('Intake ranking order differs')
        seen.add(identity);counts[entry['outcome']]+=1;UUID(entry['case_id'])
        if entry['case_id'] in cases:raise IntegrityFailure('Intake case identity repeats')
        cases.add(entry['case_id']);key='provider-intake:'+_hex(entry['dossier_id'])
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('SELECT principal_id,idempotency_key,body_hash,payload,original_response FROM review_case WHERE case_id=%s',(entry['case_id'],));row=cursor.fetchone()
            cursor.execute('SELECT bundle_id,payload FROM provider_dossier WHERE dossier_id=%s',(entry['dossier_id'],));dossier=cursor.fetchone()
            cursor.execute('SELECT pinned FROM case_provider_pin WHERE case_id=%s AND dossier_id=%s',(entry['case_id'],entry['dossier_id']));pin=cursor.fetchone()
            cursor.execute("SELECT actor,type,before_version,after_version,result FROM review_event WHERE case_id=%s AND sequence=1",(entry['case_id'],));creation=cursor.fetchone()
        if not row or not dossier or not pin or not creation:raise IntegrityFailure('Intake case or native origin is unavailable')
        case=row['payload'];bundle=dossier['payload'];authorize(person,case)
        if row['principal_id']!=operator or row['idempotency_key']!=key or case['case_id']!=entry['case_id'] or row['original_response']!=creation['result'] or creation['actor']!=operator or creation['type']!='create' or creation['before_version']!=0 or creation['after_version']!=1:
            raise IntegrityFailure('Intake creation identity differs')
        initial=creation['result']
        if initial['version']!=1 or initial['state']!='open' or initial['assignee']!='' or initial['notes'] or initial.get('provider_assessments') or initial.get('independent_reviews'):
            raise IntegrityFailure('Intake was not created unreviewed and unassigned')
        body=dict(dossier_id=entry['dossier_id'],title=initial['title'],unassigned=True)
        if row['body_hash']!=canonical_id('provider_case_creation',body):raise IntegrityFailure('Intake creation body differs')
        if dossier['bundle_id']!=entry['bundle_id'] or bundle['bundle_id']!=entry['bundle_id'] or bundle['dossier_id']!=entry['dossier_id'] or pin['pinned'].get('bundle')!=bundle:
            raise IntegrityFailure('Intake dossier identity differs')
        for projection in (initial,case):
            refs=[ref for ref in projection.get('provider_refs',[]) if ref.get('dossier_id')==entry['dossier_id']]
            if len(refs)!=1 or refs[0]!=pin['pinned']:raise IntegrityFailure('Intake original pin differs')
        coverage=bundle['coverage'];record=selection['record']
        expected_subject=dict(npi=record['npi'],role=record['role'],program=record['program'],code=record['code'])
        if coverage.get('contract')!='screening_intake_v1' or coverage.get('selection_id')!=receipt['selection_id'] or coverage.get('record_id')!=identity or coverage.get('selection_basis')!=basis or coverage.get('record_identity')!=record or coverage.get('membership')!=selection['membership'] or bundle['subject']!=expected_subject or bundle['window']!=dict(start_month=record['start_month'],end_month=record['end_month']):
            raise IntegrityFailure('Intake semantic origin differs')
        if bundle['source']['revision_id']!=basis['source_revision_id'] or bundle['source']['sha256']!=basis['source_sha256'] or record['source_revision_id']!=basis['source_revision_id'] or bundle['rule']['rule_hash']!=basis['rule_hash'] or bundle['rule']['config_hash']!=basis['config_hash'] or bundle['scope']['cohort']!=basis['cohort']:
            raise IntegrityFailure('Intake pinned source or rule differs')
        if bundle['source']['root'] not in roots or any(bundle[name]['root']!=str(Path(settings['artifact_root'])) for name in ('row_map','manifest_artifact')):
            raise IntegrityFailure('Intake storage is outside configured roots')
        for scope in bundle['required_scopes']:person.require_scope(scope)
        if not verify_provider_dossier(bundle,full=False):raise IntegrityFailure('Intake bounded native artifacts are unavailable')
    if counts!=receipt['counts'] or sum(counts.values())!=EXPECTED_COUNT:raise IntegrityFailure('Intake counts do not conserve all records')
    return dict(state='ready',selection_id=receipt['selection_id'],expected_count=EXPECTED_COUNT,counts=counts,case_count=len(cases),record_ids=[r['record_id'] for r in records])


def verify_intake_receipt(connection, receipt_path, actor, settings):
    """Return bounded readiness metadata or a safe explicit domain failure."""
    try:return _verify_intake_receipt(connection, receipt_path, actor, settings)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError, pa.ArrowException, duckdb.Error):
        raise IntegrityFailure('Intake receipt or pinned native evidence is unavailable') from None


def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(prog='fraud-buster import-screen');parser.add_argument('--config',type=Path,required=True);parser.add_argument('--receipt',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        result=run_screening_intake(args.config,args.receipt)
        output={k:result[k] for k in ('state','expected_count','attempted_count','counts')}
        if result.get('selection_id'):output['selection_id']=result['selection_id']
        if result.get('error_code'):output['error_code']=result['error_code']
    except _ERRORS as exc:output=dict(state='failed',error_code=_error(exc))
    print(canonical_json(output).decode())
    return 0 if output['state']=='complete' else 2
