"""Publish closed, row-conserving typed Parquet through immutable storage."""
import hashlib
from pathlib import Path
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.curation.common import NormalizationPolicy
from fiscal_sentry.curation.normalize import SOURCES, normalize_cell
from fiscal_sentry.curation.reader import LOCATORS, read_located_batches
from fiscal_sentry.ingestion.contracts import Adapter
from fiscal_sentry.storage.artifacts import commit_artifact


def normalized_schema(dataset):
    fields = [('dataset', pa.string()), ('program', pa.string()), ('normalization_version', pa.string()),
              ('policy_hash', pa.string()), ('flags', pa.list_(pa.string()))]
    npi_fields = ['billing_npi', ('servicing_npi' if dataset == 'hcpcs' else 'prescribing_npi')] if dataset in ('hcpcs','ndc') else ['npi']
    for name in npi_fields:
        fields.extend((name+suffix, pa.string()) for suffix in ('', '_raw', '_status', '_registry_status'))
    if dataset in ('hcpcs','ndc'):
        for name, kind in [('service_month', pa.date32()), ('released_lines', pa.int64()), ('beneficiaries', pa.int64())]:
            fields.extend([(name,kind), (name+'_raw', pa.string() if name == 'service_month' else pa.int64()), (name+'_status',pa.string())])
        fields.extend([('source_amount_raw',pa.float64()), ('amount_decimal',pa.decimal128(38,2)),
                       ('amount_status',pa.string()), ('amount_rounding_difference',pa.string()),
                       ('metric_class',pa.string()), ('currency_assumption',pa.string())])
        code = 'hcpcs' if dataset == 'hcpcs' else 'ndc'
        fields.extend((code+suffix,pa.string()) for suffix in ('','_raw','_status'))
        if dataset == 'ndc':
            fields.append(('product_status',pa.string()))
    elif dataset == 'enrollment':
        fields.extend((name,pa.date32()) for name in ('raw_start','raw_end','start','end_exclusive'))
        fields.extend((name,pa.string()) for name in ('state','state_status','start_status','end_status','interval_status'))
    else:
        fields.extend((name,pa.date32()) for name in ('raw_effective_date','raw_bar_expiration','effective_date','bar_expiration'))
        fields.extend((name,pa.string()) for name in ('enrollment_id','enrollment_id_status','effective_date_status','bar_expiration_status','history_completeness'))
    return pa.schema(fields)


def write_typed_facts(path: Path, revision_id: str, dataset: str, adapter: dict[str, object],
                      policy: dict[str, object], artifact_root: Path, *, batch_size: int = 65536) -> dict[str, object]:
    """Caller owns a verified read-only input. Failed builds publish no artifact.

    Original publisher columns retain their Arrow types, including nonfinite
    binary amounts. New fields use declared types even for entirely null/empty
    populations. This creates no catalog activation or monetary qualification.
    """
    model = Adapter.model_validate(adapter)
    if dataset not in SOURCES or model.key != dataset or model.program != ('Medicare' if dataset == 'revoked' else 'Medicaid'):
        raise ValueError('Adapter dataset/program does not match the source')
    # Validate policy even when the source has no rows.
    resolved_policy = NormalizationPolicy.model_validate(policy).model_dump()
    source = pq.ParquetFile(path)
    raw_schema, expected_rows = source.schema_arrow, source.metadata.num_rows
    source.close()
    mappings = model.required_columns
    if not SOURCES[dataset].REQUIRED <= {column.logical for column in mappings.values()}:
        raise ValueError('Required logical mappings are missing')
    if len({column.logical for column in mappings.values()}) != len(mappings):
        raise ValueError('Logical mappings must be distinct')
    for name, column in (mappings | model.allowed_additive_columns).items():
        if name in raw_schema.names:
            expected_type = column.type if name in mappings else column
            if str(raw_schema.field(name).type) != expected_type:
                raise ValueError('Source column type does not match the reviewed adapter')
        elif name in mappings:
            raise ValueError('Required publisher column is missing')
    extra = set(raw_schema.names) - mappings.keys() - model.allowed_additive_columns.keys()
    normalized = normalized_schema(dataset)
    if extra or len(set(raw_schema.names)) != len(raw_schema.names) or set(raw_schema.names) & (set(normalized.names) | set(LOCATORS.names)):
        raise ValueError('Unreviewed or colliding publisher columns')
    fingerprint = canonical_id('typed_facts', {'revision_id': revision_id, 'dataset': dataset,
        'adapter': model.model_dump(), 'policy': resolved_policy, 'transform_version': '1',
        'batch_size': batch_size, 'pyarrow_version': pa.__version__})
    metadata = dict(raw_schema.metadata or {}) | {b'curation_contract': canonical_json({
        'contract_version': 1, 'fingerprint': fingerprint, 'revision_id': revision_id,
        'adapter': model.model_dump(), 'policy': resolved_policy, 'transform_version': '1'})}
    output_schema = pa.schema(list(raw_schema) + list(LOCATORS) + list(normalized), metadata=metadata)
    rows = 0
    # Scratch and artifact publication share a trusted explicit root. Tempfile
    # cleanup runs on both structural and I/O failures.
    with tempfile.TemporaryDirectory(prefix='.curation-', dir=artifact_root) as folder:
        staged = Path(folder)/'facts.parquet'
        with pq.ParquetWriter(staged, output_schema, compression='zstd') as writer:
            for batch in read_located_batches(path, revision_id, batch_size=batch_size):
                cells = []
                for original in batch.to_pylist():
                    logical = {column.logical: original[name] for name, column in mappings.items()}
                    cells.append(normalize_cell(dataset, logical, resolved_policy))
                values = [pa.array([cell[name] for cell in cells], type=field.type)
                          for name, field in zip(normalized.names, normalized)]
                writer.write_batch(pa.RecordBatch.from_arrays(list(batch.columns)+values, schema=output_schema))
                rows += batch.num_rows
        if rows != expected_rows or pq.read_metadata(staged).num_rows != rows:
            raise ValueError('Typed output failed row conservation')
        digest = hashlib.sha256()
        with staged.open('rb') as stream:
            while chunk := stream.read(1024**2):
                digest.update(chunk)
        artifact = commit_artifact(staged, artifact_root, digest.hexdigest())
    return {'contract_version': 1, 'state': 'complete', 'fingerprint': fingerprint,
            'rows': rows, 'source_revision_id': revision_id, 'artifact': artifact}
