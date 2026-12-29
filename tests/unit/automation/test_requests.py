"""Targeted, reusable drafts. No automatic outreach or adjudication."""
from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from fraud_buster.api import request_routes
from fraud_buster.automation import hypotheses, packet, requests
from fraud_buster.contracts.errors import IntegrityFailure, Forbidden, StaleVersion, IdempotencyConflict
from fraud_buster.deep_dive import registry
from tests.unit.automation.test_packet import case, context, paired, CASE_ID

DIRECTORY = {q: dict(custodian='approved-unit', access_basis='Restricted review', days=12)
             for q in ('identifiers','volume')}


def build(ctx=None):
    ctx = ctx or context()
    evidence = packet.build(case(), ctx)
    return evidence, hypotheses.evaluate(evidence), ctx | dict(case=case(), custodians=DIRECTORY)


def test_overlap_keeps_each_question_and_uses_the_registry_only_for_protected_drafts():
    proof, result, ctx = build(paired())
    result['checks'].append(deepcopy(result['checks'][-1]))
    drafts = requests.prepare(proof, result, ctx | dict(restricted_requests=registry.draft_requests('sam')))
    assert len(drafts) == 1 and drafts[0]['question'] == 'volume'
    assert drafts[0]['channel'] == 'restricted' and drafts[0]['status'] == 'draft'
    assert drafts[0]['codes'] == ['97110','97530'] and drafts[0]['due_date'] == '2026-04-13'
    assert 'adjudicated' in drafts[0]['records'] and 'clinical' in drafts[0]['records']
    assert requests.metrics(drafts)['target_pct'] == 95
    assert requests.metrics(drafts)['usable'] == 1
    proof, result, ctx = build(context() | dict(codes=['97530','97110']))
    drafts = requests.prepare(proof, result, ctx | dict(restricted_requests=[]))
    assert len(drafts) == 2 and 'conversion' in drafts[0]['records']
    assert all(len(d['check_ids']) == len(set(d['check_ids'])) for d in drafts)


def test_reuse_native_request_and_analyst_edits_without_status_regression():
    args = build()
    proof, result, ctx = args
    drafts = requests.prepare(*args)
    assert drafts == requests.prepare(*args)
    params = requests.ordinary_fields(drafts[1])
    assert 'clinical' not in params['records'] and 'protected' not in params['records']
    edited = params | dict(request_id='existing', owner='editor', records='Selected fields',
                           status='unavailable')
    ctx['case']['evidence_requests'] = [edited]
    draft = requests.prepare(*args)[1]
    assert draft['records'] == 'Selected fields' and draft['owner'] == 'editor'
    assert draft['status'] == 'unavailable' and draft['native_id'] == 'existing'
    assert requests.metrics([draft])['corrections'] == 1
    edited['status'] = 'resolved'
    assert requests.prepare(*args)[1]['status'] == 'resolved'
    edited['status'] = 'received'
    assert 'unverified_response' in requests.prepare(*args)[1]['exceptions']


def test_missing_directory_and_unassigned_owner_block_save_without_guessing():
    proof, result, ctx = build()
    drafts = requests.prepare(proof, result, dict(case=case() | dict(assignee='')))
    assert all(not d['usable'] and not d['custodian'] and not d['owner'] for d in drafts)
    assert requests.metrics(drafts)['missing_fields'] >= 4
    with pytest.raises(IntegrityFailure):
        requests.prepare(proof, result | dict(packet_id='invalid'), ctx)
    with pytest.raises(IntegrityFailure):
        requests.prepare(proof, result | dict(checks=[result['checks'][0] | dict(evidence_refs=['bad'])]), ctx)


def test_restricted_receipt_requires_authority_no_conflict_and_scope():
    proof, result, ctx = build(paired('discrepancy'))
    ref = ctx['paired_records'][0]
    key = ref.edition().evidence_id
    receipt = ref.edition().model_dump() | dict(evidence_id=key,received_at=ref.available_at)
    tracked = registry.draft_requests('sam')
    tracked[1].update(history=[receipt], status='received', access_basis='Restricted review')
    ctx.update(restricted_requests=tracked)
    draft = requests.prepare(proof, result, ctx)[1]
    assert draft['status'] == 'received' and not draft['exceptions']
    tracked[1]['conflict'] = True
    assert 'conflicting_response' in requests.prepare(proof, result, ctx)[1]['exceptions']
    tracked[1]['conflict'] = False
    receipt['version'] = 'other'
    with pytest.raises(IntegrityFailure):
        requests.prepare(proof, result, ctx)


def test_save_uses_authorized_current_draft_only(monkeypatch):
    args = build()
    record = case() | dict(state='in_review')
    draft = requests.prepare(*args)[0]
    latest = dict(version=1,requests=[draft])
    monkeypatch.setattr(request_routes, 'get_case', lambda *a,**kw:record)
    monkeypatch.setattr(request_routes, '_latest', lambda *a:latest)
    apply = MagicMock(return_value=dict(version=2))
    monkeypatch.setattr(request_routes,'apply_command',apply)
    params = (MagicMock(),CASE_ID,context()['actor'],{},draft['request_id'])
    assert request_routes.save(*params)['version'] == 2
    assert apply.call_args.args[3]['type'] == 'create_evidence_request'
    draft.update(channel='restricted')
    op = MagicMock(return_value=dict(version=2))
    monkeypatch.setattr(request_routes,'operate',op)
    request_routes.save(*params)
    assert op.call_args.args[-1].parameters['status'] == 'draft'
    draft.update(status='requested')
    with pytest.raises(IdempotencyConflict):
        request_routes.save(*params)
    latest['version'] = 2
    with pytest.raises(StaleVersion):
        request_routes.save(*params)
    record.update(assignee='other')
    with pytest.raises(Forbidden):
        request_routes.save(*params)
