"""Build an unsent two-code brief. Only typed aggregates cross into the leadership view."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.deep_dive import paired_review

Count = Annotated[int, Field(ge=0)]
Code = Annotated[str, Field(pattern=r"^[A-Z0-9]{5}$")]


class PublicFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CodeResult(PublicFields):
    code: Code
    lines: Count
    missing: Count
    identifiers: Literal["unresolved", "mapping_restored"]
    volume: Literal[
        "unresolved", "review_discrepancy", "split_documented", "expansion_documented"
    ]


class Leadership(PublicFields):
    release: Literal["2026-02-09"] | None
    period: Literal["2022-12 through 2023-02"]
    results: list[CodeResult] = Field(min_length=2, max_length=2)
    other_complete: Count
    full_coverage: Count
    incomplete: Count
    eligible: Count | None
    both_growth: Count | None
    provider: Literal["unavailable", "context", "conflict"]
    network: Literal["incomplete", "unverified"]
    conflicting_sources: bool
    next_step: Literal["Review both codes with the custodian. No request sent."] = (
        "Review both codes with the custodian. No request sent."
    )
    interpretation: Literal[
        "Exploratory comparison. Volume and ID quality need separate evidence."
    ] = "Exploratory comparison. Volume and ID quality need separate evidence."


def redact(brief):
    result = []
    for series, finding in zip(brief["series"], brief["review"]["codes"], strict=True):
        if series["code"] != finding["code"]:
            raise ValueError("Mismatched result")
        months = series["months"][6:9]
        result.append(
            CodeResult(
                code=series["code"],
                lines=sum(row["released_lines"] for row in months),
                missing=sum(row["missing_id_lines"] for row in months),
                identifiers=finding["identifiers"],
                volume=finding["volume"],
            )
        )
    groups = brief["comparison"]
    controls, peers = groups["controls"], groups["peers"]
    return Leadership(
        release=brief["release"],
        period=f"{brief['onset']} through {groups['end_month']}",
        results=result,
        other_complete=controls["complete"],
        full_coverage=controls["full_surge"],
        incomplete=controls["incomplete_codes"],
        eligible=None if peers["suppressed"] else peers["both_complete"],
        both_growth=None if peers["suppressed"] else peers["both_growth"],
        provider=brief["provider"]["status"],
        network=brief["network"]["status"],
        conflicting_sources=brief["conflicting_sources"],
    )


def assemble(pair, provider, refs, state, proof):
    series = pair["series"]
    codes = [s["code"] for s in series]
    onset = proof["first_affected_month"]
    for ref in refs:
        audit = ref.payload.get("paired_review")
        if audit and audit.get("onset", onset) != onset:
            raise ValueError("Audit does not cover the selected onset")
    review = paired_review.review(codes, refs, proof["classification"])
    window = [row for s in series for row in s["months"][6:9]]
    unknown = sum(r["missing_id_lines"] + r["invalid_lines"] for r in window)
    dates = sorted({s["recovery"] for s in series if s["recovery"]})
    requests = state["requests"]
    return dict(
        classification=proof["classification"],
        release=proof["release"],
        onset=onset,
        recoveries=dates,
        series=series,
        comparison=pair["comparison"],
        provider=provider,
        review=review,
        evidence=state["related"],
        conflicting_sources=any(r["conflict"] for r in requests)
        or provider["status"] == "conflict",
        network=dict(
            status="incomplete" if unknown else "unverified",
            unusable=unknown,
            lines=sum(row["released_lines"] for row in window),
            limitation="A missing servicing ID cannot identify an edge. No verified affiliation or complete network is established for this case.",
        ),
        questions=[
            "Where did servicing IDs first disappear and what changed when coverage improved?",
            "Which services and units remain supported after final payer decisions?",
        ],
        request=dict(
            delivery="Unsent draft",
            program="Medicaid",
            state=None,
            codes=codes,
            first_month=series[0]["months"][0]["month"],
            last_month=series[0]["months"][-1]["month"],
            tasks=[
                {
                    k: r[k]
                    for k in (
                        "question_id",
                        "status",
                        "owner",
                        "due_date",
                        "custodian",
                        "payer",
                        "conflict",
                    )
                }
                for r in requests
            ],
            records=[
                "Identify the responsible state, payer and custodian. Confirm authority and the secure return channel.",
                "For both codes, compare original field mappings, submission layouts, conversion logs, rejections, publication filters and dated correction logs around the loss and recovery.",
                "Reconcile adjudicated lines, replacements, reversals and denials by payer, service date and processing date. Include modifiers, units, dated payment rules and authorization records.",
                "Check enrollment, staffing, schedules and clinical support. Distinguish service expansion, code substitution and split lines from repeat payments.",
            ],
        ),
    )
