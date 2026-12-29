"""Fabricated conversion logs and supporting counts for a synthetic case."""


def handoff_payload(corrected=False):
    months = {}
    peer = {}
    for index, count in enumerate([74, 83, 109, 50, 48, 147, 569, 1065, 805]):
        month = f'2022-{index + 6:02}' if index < 7 else f'2023-{index - 6:02}'
        peer[month] = dict(lines=20, usable=20 if index < 6 else 0)
        stages = months[month] = {}
        for step, stage in enumerate(('submission', 'conversion', 'publication', 'replay')):
            if stage == 'replay' and not corrected:
                continue
            lost = count if index >= 6 and stage in ('conversion', 'publication') else 0
            stages[stage] = dict(
                record=f'{stage}-{month}',
                processed_on=f'2023-03-{step + 1:02}',
                population=f'set-{month}',
                lines=count,
                usable=count - lost,
                missing=lost,
                invalid=0,
                unmatched=0,
                withheld=0,
            )
    source = dict(program='program-A', payer='payer-A', system='converter-A')
    return dict(
        classification='synthetic',
        contract_version=1,
        source_record='handoff',
        source_version='v2' if corrected else 'v1',
        mapping_version='layout-1',
        replay_version='layout-2' if corrected else None,
        target='protected-subject',
        contributors=[source | dict(months=months)],
        peers=[
            source | dict(biller='protected-peer-1', months=peer),
            source | dict(biller='protected-peer-2', months={'2023-02': peer['2023-02']}),
        ],
    )
