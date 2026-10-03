"""Catch destructive repairs, invented values and incomplete publication."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fiscal_sentry.curation.normalize import normalize_cell
from fiscal_sentry.curation.writer import write_typed_facts

POLICY = {'version': 'synthetic-v1', 'sentinel_dates': ['9999-12-31']}
REVISION = 'a'*64


def spending(**changes):
    return {'billing_npi': '1234567893', 'prescribing_npi': ' ', 'servicing_npi': '1234567893',
            'ndc': '1234-567-89', 'hcpcs': ' A0001 ', 'service_month': '2024-02',
            'source_amount': 1.005, 'released_lines': 11, 'beneficiaries': 4} | changes


def test_normalization_preserves_raw_and_unknown():
    row = spending(source_amount=float('inf'), billing_npi=' ', service_month='2024-13')
    cell = normalize_cell('ndc', row, POLICY)
    assert cell['ndc_raw'] == row['ndc']
    assert cell['ndc'] == '1234-567-89'
    assert cell['product_status'] == 'unvalidated'
    assert cell['amount_decimal'] is None
    assert cell['billing_npi'] is None
    assert cell['billing_npi_status'] == 'missing'
    assert cell['service_month'] is None
    assert cell['source_amount_raw'] == float('inf')
    assert set(cell['flags']) >= {'source_amount:nonfinite', 'service_month:malformed'}


@pytest.mark.parametrize('raw, normalized, status', [
    (None, None, 'missing'), ('  ', None, 'missing'), ('0000000000', '0000000000', 'placeholder'),
    ('123', '123', 'malformed'), (1234567893, None, 'malformed'),
    ('１２３４５６７８９３', '１２３４５６７８９３', 'malformed'),
    ('1234567890', '1234567890', 'check_digit_failed'),
    (' 1234567893 ', '1234567893', 'structurally_valid'),
])
def test_npi_categories_do_not_repair(raw, normalized, status):
    cell = normalize_cell('hcpcs', spending(billing_npi=raw), POLICY)
    assert (cell['billing_npi'], cell['billing_npi_status']) == (normalized, status)
    assert cell['billing_npi_raw'] == raw
    assert cell['billing_npi_registry_status'] == 'unresolved'


@pytest.mark.parametrize('amount, expected, status', [
    (1.005, Decimal('1.01'), 'valid'), (-1.005, Decimal('-1.01'), 'valid'),
    (2.675, Decimal('2.68'), 'valid'), (0, Decimal('0.00'), 'valid'),
    (None, None, 'missing'), ('garbled', None, 'malformed'), (True, None, 'malformed'),
    (float('nan'), None, 'nonfinite'), (float('-inf'), None, 'nonfinite'),
    (1e36, None, 'overflow'), (Decimal('999999999999999999999999999999999999.995'), None, 'overflow'),
])
def test_amount_rounding_and_unknowns(amount, expected, status):
    cell = normalize_cell('hcpcs', spending(source_amount=amount), POLICY)
    assert cell['amount_decimal'] == expected
    assert cell['amount_status'] == status
    assert cell['metric_class'] == 'source_diagnostic'
    if expected is not None and expected < 0:
        assert 'source_amount:negative_adjustment' in cell['flags']


@pytest.mark.parametrize('dataset', ['hcpcs', 'ndc'])
def test_negative_subcent_adjustments_keep_their_flag(dataset):
    cell = normalize_cell(dataset, spending(source_amount=-0.004), POLICY)
    assert cell['amount_decimal'] == Decimal('-0.00')
    assert cell['source_amount_raw'] == -0.004
    assert cell['amount_rounding_difference'] == '-0.004'
    assert 'source_amount:negative_adjustment' in cell['flags']


def test_month_and_counts_preserve_invalid_originals():
    cell = normalize_cell('hcpcs', spending(service_month='2024-2', released_lines=-5, beneficiaries=None), POLICY)
    assert cell['service_month_raw'] == '2024-2'
    assert cell['service_month'] is None
    assert cell['released_lines_raw'] == -5
    assert cell['released_lines'] is None
    assert cell['beneficiaries'] is None
    valid = normalize_cell('hcpcs', spending(), POLICY)
    assert valid['service_month'] == date(2024,2,1)
    assert valid['hcpcs_raw'] == ' A0001 '
    assert valid['hcpcs'] == 'A0001'
    assert valid['amount_rounding_difference'] == '-0.005'


@pytest.mark.parametrize('value', [1.5, True, 2**63, '11'])
def test_invalid_count_never_becomes_zero(value):
    cell = normalize_cell('ndc', spending(released_lines=value), POLICY)
    assert cell['released_lines'] is None
    assert cell['released_lines_status'] == 'invalid'


def enrollment(**changes):
    return {'npi': '1234567893', 'state': ' XX ', 'status_code': 'fictional',
            'raw_start': date(2024,1,1), 'raw_end': date(2024,2,29)} | changes


def test_enrollment_interpretation_requires_explicit_policy():
    unsupported = normalize_cell('enrollment', enrollment(), POLICY)
    assert unsupported['interval_status'] == 'unsupported'
    assert unsupported['start'] is None
    supported = normalize_cell('enrollment', enrollment(), POLICY | {'end_mode': 'inclusive'})
    assert (supported['start'], supported['end_exclusive'], supported['interval_status']) == (date(2024,1,1),date(2024,3,1),'interpreted')
    assert supported['raw_end'] == date(2024,2,29)
    assert supported['state'] == 'XX'
    assert supported['original']['status_code'] == 'fictional'


@pytest.mark.parametrize('changes, policy_changes, status', [
    ({'raw_end': None}, {}, 'missing'),
    ({'raw_end': None}, {'absent_end_open': True}, 'open_ended'),
    ({'raw_end': date(9999,12,31)}, {}, 'sentinel'),
    ({'raw_start': 'bad'}, {}, 'malformed'),
    ({'raw_end': date(2023,1,1)}, {}, 'reversed'),
    ({'raw_end': date(9999,12,31)}, {'sentinel_dates': []}, 'overflow'),
])
def test_uninterpretable_dates_remain_unknown(changes, policy_changes, status):
    policy = POLICY | {'end_mode': 'inclusive'} | policy_changes
    cell = normalize_cell('enrollment', enrollment(**changes), policy)
    assert cell['interval_status'] == status
    assert cell['end_exclusive'] is None


def test_program_action_retains_dates_without_inventing_history():
    row = {'npi': ' ', 'enrollment_id': ' fictional ', 'raw_effective_date': date(2024,3,1),
           'raw_bar_expiration': date(9999,12,31), 'source_revision_id': REVISION}
    cell = normalize_cell('revoked', row, POLICY)
    assert cell['program'] == 'Medicare'
    assert cell['effective_date'] == date(2024,3,1)
    assert cell['bar_expiration'] is None
    assert cell['history_completeness'] == 'unknown'
    assert cell['original'] == row
    assert cell['source_revision_id'] == REVISION


def test_repeated_execution():
    row = spending()
    before = deepcopy(row)
    first = normalize_cell('ndc', row, POLICY)
    assert first == normalize_cell('ndc', row, POLICY)
    first['original']['ndc'] = 'changed by caller'
    assert row == before


def test_changed_input_version():
    a = normalize_cell('ndc', spending(), POLICY)
    b = normalize_cell('ndc', spending(), POLICY | {'version': 'synthetic-v2'})
    assert a['policy_hash'] != b['policy_hash']
    assert b['normalization_version'] == 'synthetic-v2'


@pytest.mark.parametrize('dataset, row, policy', [
    ('unknown', {}, POLICY), ('ndc', {}, POLICY), ('ndc', spending(), {}),
    ('ndc', spending(), POLICY | {'extra': True}),
    ('ndc', spending(), POLICY | {'sentinel_dates': ['not-date']}),
])
def test_structural_contracts_are_rejected(dataset, row, policy):
    with pytest.raises(ValueError):
        normalize_cell(dataset, row, policy)


def source_file(tmp_path, dataset='ndc', *, empty=False):
    adapter = json.loads(Path(f'config/adapters/{dataset}.v1.json').read_text())
    logical = spending() if dataset in ('hcpcs','ndc') else (enrollment() if dataset == 'enrollment' else {
        'npi': '1234567893', 'enrollment_id': 'fictional', 'raw_effective_date': date(2024,1,1),
        'raw_bar_expiration': None})
    logical['source_amount'] = float('-inf')
    types = {'string': pa.string(), 'int64': pa.int64(), 'double': pa.float64(), 'date32[day]': pa.date32()}
    columns = {name: pa.array([] if empty else [logical.get(column['logical'])]*2, type=types[column['type']])
               for name, column in adapter['required_columns'].items()}
    path = tmp_path/f'{dataset}.parquet'
    pq.write_table(pa.table(columns), path, row_group_size=1)
    root = tmp_path/'artifacts'; root.mkdir(exist_ok=True)
    return path, adapter, root


@pytest.mark.parametrize('dataset', ['hcpcs','ndc','enrollment','revoked'])
def test_typed_parquet_conserves_rows_and_raw_fields(tmp_path, dataset):
    path, adapter, root = source_file(tmp_path, dataset)
    raw = path.read_bytes()
    result = write_typed_facts(path, REVISION, dataset, adapter, POLICY, root)
    output = Path(unquote(urlsplit(result['artifact']['uri']).path))
    table = pq.read_table(output)
    assert result['rows'] == table.num_rows == 2
    assert len(set(table['source_row_id'].to_pylist())) == 2
    assert table['source_revision_id'].to_pylist() == [REVISION]*2
    assert table['program'].to_pylist() == [adapter['program']]*2
    for name in adapter['required_columns']:
        assert table.schema.field(name).type == pq.read_schema(path).field(name).type
    if dataset in ('hcpcs','ndc'):
        assert table.schema.field('amount_decimal').type == pa.decimal128(38,2)
        assert table['amount_decimal'].to_pylist() == [None,None]
        assert table['TOTAL_PAID'].to_pylist() == [float('-inf')]*2
    assert path.read_bytes() == raw
    repeated = write_typed_facts(path, REVISION, dataset, adapter, POLICY, root)
    assert repeated == result
    changed = write_typed_facts(path, REVISION, dataset, adapter, POLICY | {'version': 'synthetic-v2'}, root)
    assert changed['artifact']['sha256'] != result['artifact']['sha256']
    assert output.exists()


def test_empty_typed_parquet_has_declared_schema(tmp_path):
    path, adapter, root = source_file(tmp_path, empty=True)
    result = write_typed_facts(path, REVISION, 'ndc', adapter, POLICY, root)
    output = Path(unquote(urlsplit(result['artifact']['uri']).path))
    assert pq.read_table(output).num_rows == result['rows'] == 0
    assert pq.read_schema(output).field('amount_decimal').type == pa.decimal128(38,2)


def test_reviewed_additive_column_is_preserved(tmp_path):
    path, adapter, root = source_file(tmp_path)
    table = pq.read_table(path).append_column('REVIEWED_NOTE', pa.array(['fictional','fictional']))
    pq.write_table(table, path, row_group_size=1)
    adapter['allowed_additive_columns'] = {'REVIEWED_NOTE': 'string'}
    result = write_typed_facts(path, REVISION, 'ndc', adapter, POLICY, root)
    output = Path(unquote(urlsplit(result['artifact']['uri']).path))
    assert pq.read_table(output)['REVIEWED_NOTE'].to_pylist() == ['fictional','fictional']


def test_partial_failure_is_visible(tmp_path):
    path, adapter, root = source_file(tmp_path)
    table = pq.read_table(path).drop(['CLAIM_FROM_MONTH'])
    pq.write_table(table, path)
    with pytest.raises(ValueError):
        write_typed_facts(path, REVISION, 'ndc', adapter, POLICY, root)
    assert not list(root.rglob('objects'))
    assert not list(root.glob('.curation-*'))


def test_interrupted_writer_publishes_no_partial_artifact(tmp_path, monkeypatch):
    path, adapter, root = source_file(tmp_path)
    real_writer = pq.ParquetWriter

    class InterruptedWriter:
        def __init__(self, *args, **kwargs):
            self.writer = real_writer(*args, **kwargs)
            self.calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.writer.close()

        def write_batch(self, batch):
            self.calls += 1
            if self.calls == 2:
                raise OSError('simulated storage interruption')
            self.writer.write_batch(batch)

    monkeypatch.setattr('fiscal_sentry.curation.writer.pq.ParquetWriter', InterruptedWriter)
    with pytest.raises(OSError):
        write_typed_facts(path, REVISION, 'ndc', adapter, POLICY, root)
    assert not list(root.rglob('objects'))
    assert not list(root.glob('.curation-*'))
