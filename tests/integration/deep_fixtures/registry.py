"""Fictional operator references for an isolated synthetic case only."""


def reference(case_id, scope, **overrides):
    kind = overrides.get('source_type', 'handoff')
    return (
        dict(
            case_id=case_id,
            classification='synthetic',
            question_id='identifiers' if kind == 'handoff' else 'volume',
            source_type=kind,
            finding_id=kind,
            source_record=kind,
            version='v1',
            effective_start='2022-06-01',
            effective_end='2023-02-28',
            available_at='2026-01-01T00:00:00Z'
            if kind in ('claims', 'growth', 'notes')
            else '2023-05-01T00:00:00Z',
            custodian='synthetic-custodian',
            scope={k: scope[k] for k in ('dataset', 'program', 'cohort', 'provider_role')},
            payload={},
        )
        | overrides
    )
