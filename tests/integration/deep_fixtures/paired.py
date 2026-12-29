"""Two isolated exercises. These fabricated records are never historical evidence."""

from fraud_buster.deep_dive.source import SCOPE
from tests.integration.deep_fixtures.payments import event, line
from tests.integration.deep_fixtures.registry import reference

BASE = dict(program="synthetic-program", payer="synthetic-plan")
PAIR = ["97530", "97110"]


def trace(code, month, lines, usable):
    path = {}
    for day, stage in enumerate(("submission", "conversion", "publication", "replay"), 1):
        keep = (
            lines if stage == "submission" or stage == "replay" and month != "2023-08" else usable
        )
        path[stage] = dict(
            record=f"private-{code}-{month}-{stage}",
            processed_on=f"2023-10-0{day}",
            population=f"protected-{code}-{month}",
            lines=lines,
            usable=keep,
            missing=lines - keep,
            invalid=0,
            unmatched=0,
            withheld=0,
        )
    return dict(**BASE, month=month, code=code, stages=path)


def policy(code, **changes):
    return (
        dict(
            **BASE,
            month="2022-12",
            code=code,
            version="v1",
            effective_start="2022-01-01",
            end_exclusive="2023-01-01",
            complete=True,
            linkage_approved=True,
            authorization_complete=True,
        )
        | changes
    )


def root(number, code):
    row = line(number) | BASE | dict(code=code, encounter_key="protected-encounter")
    row["events"] = [e | dict(code=code) for e in row["events"]]
    return row


def paired_reference(case_id, scenario="mapping"):
    """One registry record per exercise in a separately seeded synthetic case."""
    payload = dict(
        contract_version=2,
        classification="synthetic",
        source_version="v1",
        codes=PAIR.copy(),
        as_of="2024-01-01",
        handoffs=[],
        policies=[],
        lines=[],
    )
    if scenario == "mapping":
        for code, counts in zip(
            PAIR,
            [
                [(569, 0), (1065, 0), (805, 0), (477, 0), (621, 62)],
                [(748, 48), (1268, 0), (908, 0), (621, 0), (772, 72)],
            ],
            strict=True,
        ):
            for (lines, usable), month in zip(
                counts, ["2022-12", "2023-01", "2023-02", "2023-07", "2023-08"], strict=True
            ):
                payload["handoffs"].append(trace(code, month, lines, usable))
    elif scenario == "discrepancy":
        payload["policies"] = [policy(code) for code in PAIR]
        combined = root(1, "97530")
        corrected = root(2, "97110")
        corrected["events"] = [e | dict(code="97530") for e in corrected["events"]]
        corrected["events"].append(
            event(3, "replaced", 8000, 4, decided_on="2023-04-01") | dict(code="97110")
        )
        payload["lines"] = [combined, corrected, root(3, "97110")]
    else:
        raise ValueError("Unknown simulation")
    return reference(
        case_id,
        SCOPE,
        source_type="audit",
        question_id="volume",
        finding_id="paired",
        source_record="private-paired",
        version="v1",
        available_at="2026-01-01T00:00:00Z",
        payload={"paired_review": payload},
    )
