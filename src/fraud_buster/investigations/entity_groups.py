"""Conservative related-NPI holdout groups from retained ownership records."""
from collections import defaultdict
from hashlib import sha256
import os
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

import networkx as nx
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field, ValidationError

from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.curation.common import npi
from fraud_buster.investigations.contracts import Closed, Count, Reference, validate_manifest
from fraud_buster.investigations.io import config, load_json
from fraud_buster.storage.artifacts import ArtifactManifest, verify_artifact
from fraud_buster.storage.mounts import artifact_path


_MAX_DOCUMENT_BYTES = 2 * 1024**2
RELATED_BASIS = 'documented_ownership_or_control'
NPI_BASIS = 'billing_npi_related_groups_unqualified'
_ARTIFACT_VERSION = 2
_RULE = 'trusted_curator_attests_official_origin_and_relationship'
_CURATOR_KEY_ENV = 'FRAUD_BUSTER_REFERENCE_CURATOR_PUBLIC_KEY'
_NOTICE = re.compile(r'/(?:opa|usao-[a-z0-9-]+)/pr/[a-z0-9-]+/?\Z')
_ENFORCEMENT = re.compile(r'/fraud/enforcement/[a-z0-9-]+/?\Z')


class OwnershipRecord(Closed):
    npi_a: str
    npi_b: str
    relationship: Literal['common_ownership', 'common_control']
    status: Literal['documented', 'disputed']
    match_basis: Literal['exact_npi']
    program: Literal['Medicaid']
    roles: Annotated[list[Literal['billing', 'servicing', 'prescribing']], Field(min_length=1, max_length=3)]
    service_scope: Literal['all_billing']
    start: str
    end: str | None
    release_date: str
    retrieved_at: str
    document: ArtifactManifest
    quote: Annotated[str, Field(min_length=1, max_length=1024)]
    span_start: Count
    span_end: Count
    curator_signature: Annotated[str, Field(pattern=r'^[0-9a-f]{128}$')]


def ownership_attestation_payload(row, source_url, known_at):
    """Body an operator's trusted curator signs as canonical JSON using Ed25519.

    The signature attests official origin at the exact URL and the curator's
    interpretation of the relationship and scope in the quoted source bytes.
    Artifact storage locations can change without changing the attested bytes.
    """
    document = row['document']
    claims = {key: value for key, value in row.items() if key not in ('document', 'curator_signature')}
    return dict(version=1, purpose='official_ownership_curator_attestation',
                source_url=source_url, source_known_at=known_at,
                document=dict(sha256=document['sha256'], bytes=document['bytes']), claims=claims)


def _trusted_curator_key():
    key = os.environ.get(_CURATOR_KEY_ENV)
    if not key:
        return None
    try:
        public_key = load_pem_public_key(key.encode())
    except (ValueError, UnsupportedAlgorithm):
        return None
    return public_key if isinstance(public_key, Ed25519PublicKey) else None


def _publisher(url):
    try:
        parsed = urlsplit(url or '')
        if (parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None
                or parsed.port not in (None, 443) or parsed.query or parsed.fragment):
            return None
        if parsed.hostname in ('www.justice.gov', 'justice.gov') and _NOTICE.fullmatch(parsed.path):
            return 'US Department of Justice'
        if parsed.hostname in ('oig.hhs.gov', 'www.oig.hhs.gov') and _ENFORCEMENT.fullmatch(parsed.path):
            return 'HHS Office of Inspector General'
    except ValueError:
        pass
    return None


def _document_quote(document, start, end, quote, artifact_root):
    if (document['root'] != artifact_root or not 0 <= start < end <= document['bytes'] <= _MAX_DOCUMENT_BYTES
            or end - start != len(quote) or not verify_artifact(document)):
        return False
    with artifact_path(document).open('rb') as stream:
        contents = stream.read(_MAX_DOCUMENT_BYTES + 1)
    return (len(contents) == document['bytes'] and sha256(contents).hexdigest() == document['sha256']
            and contents[start:end] == quote)


def _qualify_ownership(value, spec, source, cfg, artifact_root, curator):
    publisher = _publisher(spec['source_url'])
    if curator is None or not publisher or spec['known_at'] > cfg['as_of']:
        return None
    try:
        row = OwnershipRecord.model_validate(value).model_dump(mode='json')
        dates = ('start', 'release_date', 'retrieved_at') + (('end',) if row['end'] is not None else ())
        for key in dates:
            Reference.iso(row[key])
        left, right = row['npi_a'], row['npi_b']
        if (left == right or npi(left) != (left, 'structurally_valid') or npi(right) != (right, 'structurally_valid')
                or 'billing' not in row['roles'] or len(set(row['roles'])) != len(row['roles'])
                or not row['start'] <= row['release_date'] <= row['retrieved_at'] <= spec['known_at']
                or row['start'][:7] > cfg['end_month']
                or row['end'] is not None and (row['end'] <= row['start'] or row['end'] <= cfg['start_month'] + '-01')
                or not row['quote'].strip()):
            return None
        payload = ownership_attestation_payload(row, spec['source_url'], spec['known_at'])
        curator.verify(bytes.fromhex(row['curator_signature']), canonical_json(payload))
        # The verified local digest and excerpt establish byte custody.
        if not _document_quote(row['document'], row['span_start'], row['span_end'], row['quote'].encode(), artifact_root):
            return None
    except (InvalidSignature, ValidationError, ValueError, OSError):
        return None
    fact = row | dict(publisher=publisher, source_url=spec['source_url'], source_sha256=source['sha256'],
                      known_at=spec['known_at'], qualification_rule=_RULE, attestation_payload=payload)
    return fact | {'fact_id': canonical_id('ownership_evidence', fact | {'document': row['document']['sha256']})}


def build_entity_groups(sources, cfg, artifact_root):
    """Freeze known, documented links across the study window for retrospective leakage checks."""
    curator = _trusted_curator_key()
    evidence = {}
    input_records = rejected_records = 0
    for spec, source in sources:
        if source['root'] != artifact_root or source['sha256'] != spec['sha256']:
            raise ValueError('Organization reference is not the pinned retained source')
        rows = load_json(source)
        if not isinstance(rows, list):
            rows = [rows]
        for row in rows:
            input_records += 1
            fact = _qualify_ownership(row, spec, source, cfg, artifact_root, curator)
            if fact is None:
                rejected_records += 1
            else:
                evidence[fact['fact_id']] = fact

    network = nx.Graph()
    disputes = defaultdict(set)
    for fact_id, fact in sorted(evidence.items()):
        a, b = fact['npi_a'], fact['npi_b']
        if fact['status'] == 'disputed':
            disputes[a].add(b)
            disputes[b].add(a)
        else:
            if not network.has_edge(a, b):
                network.add_edge(a, b, fact_ids=[])
            network[a][b]['fact_ids'].append(fact_id)
    groups = []
    conflicted_components = 0
    for members in nx.connected_components(network):
        if any(disputes.get(member, set()) & members for member in members):
            conflicted_components += 1
            continue
        ordered = sorted(members)
        groups.append(dict(group_id=canonical_id('documented_ownership_group', {'members': ordered}),
                           members=ordered, evidence_ids=sorted(f for _, _, edge in network.subgraph(members).edges(data=True)
                                                               for f in edge['fact_ids'])))
    return dict(version=_ARTIFACT_VERSION, scope='retrospective_study_window_grouping',
                curator_key_fingerprint=sha256(curator.public_bytes_raw()).hexdigest() if evidence else None,
                status='partially_qualified' if groups else 'unqualified', groups=sorted(groups, key=lambda g: g['group_id']),
                evidence=[evidence[key] for key in sorted(evidence)], input_records=input_records,
                rejected_records=rejected_records, conflicted_components=conflicted_components)


def member_groups(artifact):
    return {npi: group['group_id'] for group in artifact['groups'] for npi in group['members']}


def _same_study(old_protocol, cfg):
    old = config(old_protocol)
    return {k: v for k, v in old.items() if k != 'transform_commit'} == {
        k: v for k, v in cfg.items() if k != 'transform_commit'}


def _feature_references(features, protocol, cfg, artifact_root):
    if not features['artifacts'] or features['artifacts'][0]['root'] != artifact_root:
        raise ValueError('Organization holdout requires retained feature lineage')
    lineage_artifact = features['artifacts'][0]
    lineage = load_json(lineage_artifact)
    if not isinstance(lineage, dict) or set(lineage) != {'qualified', 'references', 'protocol'}:
        raise ValueError('Organization holdout requires retained feature lineage')
    old_protocol = validate_manifest(lineage['protocol'])
    refs = validate_manifest(lineage['references'])
    qualified = validate_manifest(lineage['qualified'])
    parents = {refs['manifest_id'], qualified['manifest_id']}
    if (refs['stage'] != 'references' or qualified['stage'] != 'qualified'
            or any(m['state'] != 'complete' or m['config_hash'] != old_protocol['config_hash'] for m in (refs, qualified))
            or refs['input_ids'] != [old_protocol['manifest_id']] or not _same_study(old_protocol, cfg)):
        raise ValueError('Organization holdout reference lineage differs from frozen inputs')
    if old_protocol == protocol and set(features['input_ids']) == parents:
        return refs

    # Feature adoption retains the original reference proof and requires identical inputs and policies.
    if len(features['artifacts']) > 1 and features['artifacts'][-1]['root'] == artifact_root:
        adoption = load_json(features['artifacts'][-1])
        if (isinstance(adoption, dict) and set(adoption) == {'original_protocol', 'features', 'qualified', 'references'}
                and adoption['original_protocol'] == old_protocol and adoption['qualified'] == qualified
                and adoption['references'] == refs):
            original = validate_manifest(adoption['features'])
            ids = set(features['input_ids'])
            if (original['stage'] == 'features' and original['state'] == 'complete'
                    and original['config_hash'] == old_protocol['config_hash'] and set(original['input_ids']) == parents
                    and original['payload'] == features['payload'] and original['artifacts'][0] == lineage_artifact
                    and len(ids) == 4 and {protocol['manifest_id'], original['manifest_id']} <= ids):
                return refs
    raise ValueError('Organization holdout feature predecessors differ from retained references')


def feature_grouping(features, protocol, cfg, artifact_root):
    specs = [spec for spec in cfg['references'] if spec['kind'] == 'organization']
    if not specs:
        return None, {}, None
    refs = _feature_references(features, protocol, cfg, artifact_root)
    retained = {artifact['sha256']: artifact for artifact in refs['artifacts']}
    outputs = refs['payload']['identity_facts']
    if not outputs or outputs[-1]['root'] != artifact_root or outputs[-1] not in refs['artifacts']:
        raise ValueError('Organization holdout requires a retained group artifact')
    output = outputs[-1]
    if not all(spec['sha256'] in retained for spec in specs):
        raise ValueError('Organization holdout requires pinned source artifacts')
    expected = build_entity_groups([(spec, retained[spec['sha256']]) for spec in specs], cfg, artifact_root)
    if load_json(output) != expected:
        raise ValueError('Organization holdout group artifact differs from verified sources')
    return output['sha256'], member_groups(expected), expected['curator_key_fingerprint']
