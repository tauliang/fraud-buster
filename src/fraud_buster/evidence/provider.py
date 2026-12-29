"""Immutable standalone dossiers reproduced from original publisher Parquet cells.

Source roots are operator trust configuration, never authorization from a body.
Coordinates are derived from the original file's row-group metadata, before any
provider filtering. No signal, graph or model identity is synthesized.
"""
from bisect import bisect_right
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit,unquote

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id,canonical_json
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import evaluate_growth,month_index,month_name
from fraud_buster.detection.registry import validate_rule
from fraud_buster.storage.artifacts import commit_artifact,verify_artifact
from fraud_buster.storage.mounts import artifact_path,resolve_root

_COLUMNS=dict(billing_npi='BILLING_PROVIDER_NPI_NUM',servicing_npi='SERVICING_PROVIDER_NPI_NUM',hcpcs='HCPCS_CODE',service_month='CLAIM_FROM_MONTH',released_lines='TOTAL_CLAIM_LINES')
_KEYS={'contract_version','origin','review_status','subject','scope','required_scopes','window','hypothesis','source','rule','calculation','coverage','limitations','model_context','peer_context','row_map','rows'}
_MODEL=dict(status='unsupported',reason='No qualified model supplied')
_PEER=dict(status='unavailable',reason='No qualified peer context supplied')
_LOCATORS=('source_revision_id','row_group','row_in_group','physical_ordinal','source_row_id')


def source_path(source):
    """Resolve a pinned read-only source, with the same operator mounts as CAS."""
    root=Path(source['root']);uri=urlsplit(source['uri']);path=Path(unquote(uri.path))
    if not root.is_absolute() or uri.scheme!='file' or uri.netloc or uri.query or uri.fragment or path.parent!=root or path.as_uri()!=source['uri']:
        raise ValueError('Original source must be a direct child of its pinned root')
    physical=resolve_root(root)
    if physical.is_symlink() or not physical.is_dir() or physical.resolve()!=physical:
        raise ValueError('Original source root must be a canonical directory')
    target=physical/path.name
    if target.is_symlink() or not target.is_file():raise ValueError('Original source must be a regular nonsymlink file')
    return target


def _source(source,full=True):
    if set(source)-{'root','uri','sha256','bytes','dataset_id','revision_id','columns'} or not re.fullmatch('[0-9a-f]{64}',source['sha256']) or type(source['bytes']) is not int or source['bytes']<0:
        raise ValueError('Invalid pinned original source')
    expected=canonical_id('dataset_revision',dict(dataset_id=source['dataset_id'],artifact_hash=source['sha256']))
    if source['revision_id']!=expected:raise IntegrityFailure('Original source revision differs from its digest')
    path=source_path(source)
    if path.stat().st_size!=source['bytes']:raise IntegrityFailure('Original source size differs')
    if full:
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            while chunk:=stream.read(1024**2):digest.update(chunk)
        if digest.hexdigest()!=source['sha256']:raise IntegrityFailure('Original source digest differs')
    return path


def _original_rows(source,subject,window):
    path=_source(source);columns=source.get('columns',_COLUMNS)
    if columns!=_COLUMNS:raise ValueError('R001 requires canonical original HCPCS column semantics')
    with pq.ParquetFile(path) as parquet:
        if not set(columns.values())<=set(parquet.schema_arrow.names):raise ValueError('Original source mapping is unavailable')
        offsets=[];total=0
        for group in range(parquet.num_row_groups):
            offsets.append(total);total+=parquet.metadata.row_group(group).num_rows
    def quoted(value):return '"'+value.replace('"','""')+'"'
    projection=','.join(f'{quoted(value)} AS {quoted(key)}' for key,value in columns.items())
    with duckdb.connect(config={'threads':2,'memory_limit':'256MB','autoinstall_known_extensions':False,'autoload_known_extensions':False}) as reader:
        rows=reader.execute(f'''SELECT {projection},file_row_number AS physical_ordinal FROM read_parquet(?,file_row_number=true)
            WHERE CAST({quoted(columns['billing_npi'])} AS VARCHAR)=? AND {quoted(columns['hcpcs'])}=?
            AND substr(CAST({quoted(columns['service_month'])} AS VARCHAR),1,7)>=? AND substr(CAST({quoted(columns['service_month'])} AS VARCHAR),1,7)<=? ORDER BY file_row_number''',
            [str(path),subject['npi'],subject['code'],window['start_month'],window['end_month']]).to_arrow_table().to_pylist()
    seen=set();result=[]
    for row in rows:
        ordinal=row['physical_ordinal'];group=bisect_right(offsets,ordinal)-1;within=ordinal-offsets[group]
        month=str(row['service_month'])[:7];month_index(month)
        grain=(str(row['billing_npi']),str(row['servicing_npi']),row['hcpcs'],month)
        if grain in seen:raise IntegrityFailure('Duplicate original source grain')
        seen.add(grain);count=row['released_lines']
        if type(count) is not int or count<0:raise IntegrityFailure('Original released count is unavailable or invalid')
        row.update(billing_npi=str(row['billing_npi']),servicing_npi=None if row['servicing_npi'] is None else str(row['servicing_npi']),service_month=month,
            source_revision_id=source['revision_id'],row_group=group,row_in_group=within,
            source_row_id=canonical_id('source_row',dict(revision_id=source['revision_id'],row_group=group,row_in_group=within)))
        result.append(row)
    return result


def _validate(subject,scope,source,end_month,rule,hypothesis):
    if set(subject)!={'npi','role','program','code'} or npi(subject['npi'])[1]!='structurally_valid' or not subject['code'] or subject['role']!='billing':raise ValueError('R001 requires a billing provider/code subject')
    if source['dataset_id']!='medicaid-provider-spending' or scope['dataset']!='hcpcs' or subject['program']!='Medicaid' or scope['program']!=subject['program'] or scope['provider_role']!=subject['role'] or scope['revision_ids']!=[source['revision_id']] or not scope['cohort']:raise IntegrityFailure('Dossier source and subject scope differ')
    if not isinstance(hypothesis,str) or not hypothesis.strip() or len(hypothesis)>10000:raise ValueError('Hypothesis is required')
    validate_rule(rule)
    if rule['rule_id']!='R001' or rule['dataset']!=scope['dataset']:raise ValueError('Standalone source calculation requires R001')
    return dict(start_month=month_name(month_index(end_month)-8),end_month=end_month)


def _exhibits(source, subject, window, rule, *, version=2):
    from fraud_buster.playbook.exhibits import peers, timeline
    # The source was verified by the anchor read. Keep 2024 out of primary episodes.
    end = window['end_month']
    history = _original_rows(source, subject, dict(start_month='2018-01', end_month='2024-12'))
    return dict(episode=timeline(history, subject, rule, end, version=version),
                peer_context=peers(source_path(source), subject, window, source['revision_id']))


def build_provider_dossier(*,source,locators,subject,scope,end_month,monthly_counts,rule,hypothesis,coverage,limitations,artifact_root,include_exhibits=False):
    """Verify complete provider/code/window cells and freeze a native dossier.

    Explicit locators and asserted monthly counts must match independent original
    source calculations. They are checks, never calculation inputs.
    """
    source=deepcopy(source);subject=deepcopy(subject);scope=deepcopy(scope)
    window=_validate(subject,scope,source,end_month,rule,hypothesis)
    rows=_original_rows(source,subject,window)
    actual=[{k:r[k] for k in _LOCATORS} for r in rows]
    if not rows or len({canonical_json(x) for x in locators})!=len(locators) or sorted(locators,key=lambda x:x['physical_ordinal'])!=actual:
        raise IntegrityFailure('Submitted locators differ from the complete original provider window')
    counts={}
    for row in rows:counts[row['service_month']]=counts.get(row['service_month'],0)+row['released_lines']
    if monthly_counts!=counts or any(type(n) is not int for n in monthly_counts.values()):raise IntegrityFailure('Submitted counts differ from original source cells')
    calculation=evaluate_growth(counts,end_month,rule)
    root=Path(artifact_root)
    with TemporaryDirectory(prefix='.provider-',dir=root) as folder:
        staged=Path(folder)/'rows.parquet';pq.write_table(pa.Table.from_pylist(rows),staged,compression='zstd')
        row_map=commit_artifact(staged,root,hashlib.sha256(staged.read_bytes()).hexdigest())
        payload=dict(contract_version=1,origin='standalone_provider',review_status='unreviewed',subject=subject,scope=scope,required_scopes=[scope],window=window,hypothesis=hypothesis,
            source=source,rule=rule,calculation=calculation,coverage=deepcopy(coverage),limitations=list(limitations),model_context=_MODEL,
            peer_context=_PEER,row_map=row_map,rows=len(rows))
        if include_exhibits:
            payload.update(contract_version=2, **_exhibits(source, subject, window, rule))
        encoded=canonical_json(payload);staged=Path(folder)/'manifest.json';staged.write_bytes(encoded)
        manifest=commit_artifact(staged,root,hashlib.sha256(encoded).hexdigest())
    return json.loads(canonical_json(payload|dict(bundle_id=canonical_id('provider_bundle',payload),dossier_id=canonical_id('provider_dossier',payload),manifest_artifact=manifest)))


def verify_provider_dossier(bundle,*,full=True):
    """Full verification at admission/material export; bounded pinned read checks."""
    try:
        if not isinstance(bundle, dict):return False
        if bundle.get('origin') == 'review_observation':
            from fraud_buster.playbook.review_packets import verify_review_packet
            return verify_review_packet(bundle, full=full)
        version = bundle['contract_version']
        keys = _KEYS | {'episode'} if version == 2 else _KEYS
        if set(bundle)!=keys|{'bundle_id','dossier_id','manifest_artifact'}:return False
        payload={k:bundle[k] for k in keys}
        if bundle['model_context']!=_MODEL or (version==1 and bundle['peer_context']!=_PEER):return False
        if type(version) is not int or version not in (1,2) or bundle['origin']!='standalone_provider' or bundle['review_status']!='unreviewed':return False
        if bundle['bundle_id']!=canonical_id('provider_bundle',payload) or bundle['dossier_id']!=canonical_id('provider_dossier',payload):return False
        if not all(verify_artifact(bundle[k]) for k in ('manifest_artifact','row_map')):return False
        if artifact_path(bundle['manifest_artifact']).read_bytes()!=canonical_json(payload):return False
        window=_validate(bundle['subject'],bundle['scope'],bundle['source'],bundle['window']['end_month'],bundle['rule'],bundle['hypothesis'])
        if window!=bundle['window'] or bundle['required_scopes']!=[bundle['scope']]:return False
        if type(bundle['rows']) is not int or not 1<=bundle['rows']<=1000000 or bundle['row_map']['bytes']>100*1024**2 or bundle['manifest_artifact']['bytes']>1024**2:return False
        if pq.read_metadata(artifact_path(bundle['row_map'])).num_rows!=bundle['rows']:return False
        if full:
            frozen=pq.read_table(artifact_path(bundle['row_map'])).to_pylist()
            original=_original_rows(bundle['source'],bundle['subject'],window)
            if original!=frozen:return False
            if version == 2:
                exhibits = _exhibits(bundle['source'], bundle['subject'], window, bundle['rule'],
                                     version=bundle['episode']['version'])
                if any(canonical_json(bundle[k]) != canonical_json(v) for k, v in exhibits.items()):
                    return False
            counts={}
            for row in original:counts[row['service_month']]=counts.get(row['service_month'],0)+row['released_lines']
            if evaluate_growth(counts,window['end_month'],bundle['rule'])!=bundle['calculation']:return False
        return True
    except (ValueError,TypeError,KeyError,OSError,IntegrityFailure,duckdb.Error,pa.ArrowException):return False
