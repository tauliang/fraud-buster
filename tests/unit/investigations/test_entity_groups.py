from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from fraud_buster.contracts.identity import canonical_json
from fraud_buster.investigations.entity_groups import build_entity_groups, member_groups
from fraud_buster.investigations.io import store, store_json
from fraud_buster.storage.mounts import artifact_path


A, B, C = '1234567893', '1000000004', '1999999984'
STUDY = dict(start_month='2018-01', end_month='2024-12', as_of='2026-10-20')
DOJ = 'https://www.justice.gov/opa/pr/fictional-fixture'
OIG = 'https://oig.hhs.gov/fraud/enforcement/fictional-fixture'
CURATOR_PUBLIC_KEY = 'FRAUD_BUSTER_REFERENCE_CURATOR_PUBLIC_KEY'


def signed_record(row, key, url=DOJ, known_at='2019-02-01'):
    document = row['document']
    claims = {k: v for k, v in row.items() if k not in ('document', 'curator_signature')}
    payload = dict(version=1, purpose='official_ownership_curator_attestation', source_url=url, source_known_at=known_at,
                   document=dict(sha256=document['sha256'], bytes=document['bytes']), claims=claims)
    return row | {'curator_signature': key.sign(canonical_json(payload)).hex()}


@pytest.fixture
def organization_inputs(tmp_path, monkeypatch):
    settings = {name: str(tmp_path / name) for name in ('build_root', 'artifact_root')}
    for directory in settings.values():
        Path(directory).mkdir()
    synthetic_curator = Ed25519PrivateKey.generate()
    monkeypatch.setenv(CURATOR_PUBLIC_KEY, synthetic_curator.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())

    def record(left, right, *, quote=None, surrounding=(b'', b'\n'), **fields):
        quote = quote or f'NPI {left} and NPI {right} are under common control.'
        document = Path(settings['build_root']) / 'fictional.txt'
        start = len(surrounding[0])
        document.write_bytes(surrounding[0] + quote.encode() + surrounding[1])
        return dict(npi_a=left, npi_b=right, relationship='common_control', status='documented',
                    match_basis='exact_npi', program='Medicaid', roles=['billing'], service_scope='all_billing',
                    start='2018-01-01', end=None, release_date='2019-01-01', retrieved_at='2019-01-02',
                    document=store(document, settings['artifact_root']), quote=quote,
                    span_start=start, span_end=start + len(quote.encode())) | fields

    def source(rows, *, url=DOJ, sign=True, **fields):
        known_at = fields.get('known_at', '2019-02-01')
        if sign and isinstance(rows, list):
            rows = [signed_record(row, synthetic_curator, url, known_at) for row in rows]
        artifact = store_json(rows, settings)
        spec = dict(source_url=url, known_at='2019-02-01', sha256=artifact['sha256']) | fields
        return spec, artifact

    return record, source, settings['artifact_root']


def test_documented_transitive_groups_keep_provenance_and_exclude_conflicted_components(organization_inputs):
    record, source, root = organization_inputs
    first = record(A, B)
    second = record(C, B, quote=f'NPI {B} and NPI {C} were under common control.')
    duplicate_link = record(B, A, release_date='2019-01-02')
    original = build_entity_groups([source([first, second, duplicate_link], url=OIG)], STUDY, root)
    reordered = build_entity_groups([source([second, first])], STUDY, root)
    assert member_groups(original) == member_groups(reordered)
    assert original['groups'][0]['members'] == sorted([A, B, C])
    assert len(original['groups'][0]['evidence_ids']) == 3
    assert {fact['publisher'] for fact in original['evidence']} == {'HHS Office of Inspector General'}
    disputed = record(A, C, quote=f'The common control of NPI {C} and NPI {A} is disputed.', status='disputed')
    with_dispute = build_entity_groups([source([first, second]), source([disputed])], STUDY, root)
    assert with_dispute['groups'] == []
    assert with_dispute['conflicted_components'] == 1


@pytest.mark.parametrize('url', [
    'http://www.justice.gov/opa/pr/fixture',
    'https://www.justice.gov:bad/opa/pr/fixture',
    'https://www.justice.gov/search/fixture',
])
def test_scope_rejects_unsupported_authority_locations(organization_inputs, url):
    record, source, root = organization_inputs
    result = build_entity_groups([source([record(A, B)], url=url)], STUDY, root)
    assert result['rejected_records'] == 1
    assert result['groups'] == []


def test_bad_chronology_unsupported_record_shape_and_wrong_quote_offsets_stay_unknown(organization_inputs):
    record, source, root = organization_inputs
    baseline = record(A, B)
    partial = record(A, B, surrounding=(b'Exact excerpt follows: ', b'\n'))
    partial = partial | {'span_start': 0, 'span_end': len(partial['quote'].encode())}
    bad_records = [
        baseline | {'retrieved_at':'2018-12-31'},
        baseline | {'release_date':'2019-02-30'},
        baseline | {'start':'2028-01-01','release_date':'2028-01-02','retrieved_at':'2028-01-03'},
        baseline | {'npi_b':A},
        partial,
    ]
    result = build_entity_groups([source(bad_records), source({'qualified': True})], STUDY, root)
    assert result['rejected_records'] == len(bad_records) + 1
    assert result['groups'] == []


def test_copied_or_corrupt_documents_and_unpinned_sources_cannot_group_npis(organization_inputs):
    record, source, root = organization_inputs
    baseline = record(A, B)
    other_root = Path(root).with_name('untrusted')
    other_root.mkdir()
    wrong_artifact = store(artifact_path(baseline['document']), str(other_root))
    copied = baseline | {'document': wrong_artifact}
    with pytest.raises(ValueError, match='not the pinned retained source'):
        build_entity_groups([source([baseline], sha256='0'*64)], STUDY, root)

    path = artifact_path(baseline['document'])
    path.chmod(0o600)
    path.write_bytes(b'Corrupt document')
    result = build_entity_groups([source([baseline, copied])], STUDY, root)
    assert result['rejected_records'] == 2
    assert result['groups'] == []


def test_official_looking_unsigned_local_text_has_no_qualified_origin(organization_inputs, monkeypatch):
    record, source, root = organization_inputs
    monkeypatch.delenv(CURATOR_PUBLIC_KEY, raising=False)
    unsigned = record(A, B)
    result = build_entity_groups([source([unsigned], sign=False)], STUDY, root)
    assert result['groups'] == []
    assert result['status'] == 'unqualified'
    assert result['rejected_records'] == 1


def test_trusted_curator_attests_non_template_source_and_exact_claims(organization_inputs, monkeypatch):
    from hashlib import sha256

    record, source, root = organization_inputs
    curator = Ed25519PrivateKey.generate()
    public_key = curator.public_key()
    monkeypatch.setenv(CURATOR_PUBLIC_KEY, public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())
    statement = ('Fictional curator fixture: schedule 4 documents two billing providers sharing a controlling party; '
                 'the registration appendix establishes their NPIs.')
    row = signed_record(record(A, B, quote=statement, surrounding=(b'Extract: ', b' [appendix follows]')), curator)
    qualified = build_entity_groups([source([row], sign=False)], STUDY, root)
    fingerprint = sha256(public_key.public_bytes_raw()).hexdigest()
    assert qualified['curator_key_fingerprint'] == fingerprint
    assert qualified['groups'][0]['members'] == sorted([A, B])
    evidence = qualified['evidence'][0]
    assert evidence['attestation_payload']['source_url'] == DOJ
    assert evidence['attestation_payload']['claims']['quote'] == statement
    assert evidence['curator_signature'] == row['curator_signature']

    replacement = record(A, B, quote=statement, surrounding=(b'Changed retained bytes.\n', b'\n'))
    substitutions = [
        row | {'npi_b': C},
        row | {'roles': ['billing', 'servicing']},
        row | {'start': '2019-01-01'},
        row | {'status': 'disputed'},
        row | {'document': replacement['document'], 'span_start': replacement['span_start'],
               'span_end': replacement['span_end']},
        row | {'span_start': row['span_start'] + 1},
        row | {'curator_signature': '0'*128},
        {k: v for k, v in row.items() if k != 'curator_signature'},
        signed_record(record(A, B, quote=statement), Ed25519PrivateKey.generate()),
        row | {'public_key': public_key.public_bytes_raw().hex()},
    ]
    for spec in (source(substitutions, sign=False), source([row], url=OIG, sign=False),
                 source([row], known_at='2019-03-01', sign=False)):
        result = build_entity_groups([spec], STUDY, root)
        assert result['groups'] == []
        assert not result['evidence']
    monkeypatch.setenv(CURATOR_PUBLIC_KEY, 'invalid key material')
    assert build_entity_groups([source([row], sign=False)], STUDY, root)['groups'] == []
    monkeypatch.delenv(CURATOR_PUBLIC_KEY)
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PUBLIC_KEY', public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())
    assert build_entity_groups([source([row], sign=False)], STUDY, root)['groups'] == []
