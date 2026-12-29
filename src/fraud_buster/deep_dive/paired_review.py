"""Review approved paired-code audit editions. Only masked projections may leave this module."""

from collections import Counter, defaultdict
from datetime import date
import re
from typing import Annotated, Literal

from pydantic import Field

from fraud_buster.cases.records import Strict
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.deep_dive import handoffs, payments
from fraud_buster.deep_dive.registry import Handle, Reference
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.playbook.followup import reconcile

_CODE = r"^[A-Z0-9]{5}$"
Code = Annotated[str, Field(pattern=_CODE)]
Version = Annotated[str, Field(pattern=r"^v[1-9][0-9]{0,5}$")]


class _Trace(Strict):
    program: Handle
    payer: Handle
    month: str
    code: Code
    stages: handoffs._Path

    @property
    def key(self):
        return self.program, self.payer, self.month, self.code


class _Policy(Strict):
    program: Handle
    payer: Handle
    code: Code
    month: str
    version: Version | None
    effective_start: payments.Day
    end_exclusive: payments.Day
    complete: bool
    linkage_approved: bool
    authorization_complete: bool

    @property
    def key(self):
        return self.program, self.payer, self.month, self.code

    def covers(self, day):
        return (
            self.complete
            and self.linkage_approved
            and self.authorization_complete
            and bool(self.version)
            and self.effective_start <= day < self.end_exclusive
        )


class _Event(payments.Event):
    code: Code


class _Line(payments.Line):
    # The final edition names the current code. Prior codes remain on the event chain.
    code: Code
    events: list[_Event] = Field(min_length=1)
    expansion_basis: Handle | None = None
    split_basis: Handle | None = None


class _Batch(Strict):
    contract_version: int = Field(ge=2, le=2)
    source_version: Version
    classification: Literal["synthetic", "historical"]
    codes: list[Code] = Field(min_length=2, max_length=2)
    as_of: payments.Day
    onset: str = "2022-12"
    handoffs: list[_Trace]
    policies: list[_Policy]
    lines: list[_Line]


def _trace(row, cutoff):
    """Only compare adjacent stages on an aligned population with ordered logs."""
    month_index(row.month)
    steps = (*handoffs.STAGES, "replay")
    path = row.stages
    logged = {}
    last = row.month + "-01"
    for name in steps:
        stage = getattr(path, name)
        logged[name] = stage.processed_on if stage else None
        if logged[name]:
            if (
                not last <= logged[name] <= cutoff
                or date.fromisoformat(logged[name]).isoformat() != logged[name]
            ):
                raise ValueError("Invalid handoff chronology")
            last = logged[name]

    publication, replay = path.publication, path.replay

    def comparable(stage):
        return bool(
            stage
            and stage.processed_on
            and not stage.unmatched
            and not stage.withheld
            and publication
            and (publication.population, publication.lines) == (stage.population, stage.lines)
        )

    complete = all(comparable(getattr(path, s)) for s in handoffs.STAGES)
    loss = handoffs._loss(row.month, row, path) if complete else None
    aligned = complete and comparable(replay)
    return dict(
        month=row.month,
        processed_on=logged,
        aligned=complete,
        submission_usable=path.submission.usable if path.submission else None,
        conversion_usable=path.conversion.usable if path.conversion else None,
        publication_lines=publication.lines if publication else None,
        publication_usable=publication.usable if publication else None,
        stage=loss["stage"] if loss else None,
        affected=loss["lost"] if loss else 0 if complete else None,
        replay_usable=replay.usable if aligned else None,
        restored_ids=replay.usable - publication.usable if aligned else None,
        line_change=replay.lines - publication.lines if aligned else None,
        recovery="unknown",
    )


def _trace_summary(rows, onset):
    indexed = {}
    for row in rows:
        group = (row["program"], row["payer"])
        idx = month_index(row["month"])
        prior = indexed.get((*group, idx - 1))
        if (
            prior
            and prior["aligned"]
            and row["aligned"]
            and prior["publication_lines"]
            and row["publication_lines"]
        ):
            usable, total = row["publication_usable"], row["publication_lines"]
            if usable * prior["publication_lines"] > prior["publication_usable"] * total:
                row["recovery"] = "full" if usable == total else "partial"
            else:
                row["recovery"] = "no_increase"
        indexed[*group, idx] = row
    first = min(
        (r for r in rows if r["stage"]),
        default=None,
        key=lambda r: (r["month"], handoffs.STAGES.index(r["stage"])),
    )
    summary = dict(
        first_change={k: first[k] for k in ("month", "stage", "affected")} if first else None,
        identifiers="unresolved",
        restored_ids=None,
        line_change=None,
        handoffs=rows,
    )
    window = [month_name(month_index(onset) + i) for i in range(3)]
    observed = [r for r in rows if r["month"] in window]
    groups = {(r["program"], r["payer"]) for r in rows}
    if (
        groups
        and len(observed) == 3 * len(groups)
        and all(r["restored_ids"] is not None for r in observed)
    ):
        summary.update(
            restored_ids=sum(r["restored_ids"] for r in observed),
            line_change=sum(r["line_change"] for r in observed),
        )
        if summary["restored_ids"] > 0 and all(
            r["replay_usable"] == r["publication_lines"] == r["submission_usable"] for r in observed
        ):
            summary["identifiers"] = "mapping_restored"
    return summary


def _decisions(batch, policies):
    """Deduplicate roots before grouping by final code. A replacement carries the new balance."""
    roots = {}
    scopes = defaultdict(set)
    ids = {}
    if len({line.biller_key for line in batch.lines}) > 1:
        raise ValueError("Only one biller per review")
    for line in batch.lines:
        if (
            ids.setdefault(line.line_id, line.local_key) != line.local_key
            or roots.setdefault(line.local_key, line) != line
        ):
            raise ValueError("Conflicting payer line versions")
        if line.cross_payer_match:
            scopes[line.cross_payer_match].add(line.local_key[:2])
    result = defaultdict(list)
    for line in roots.values():
        if len(set(line.modifiers)) != len(line.modifiers):
            raise ValueError("Repeated modifier")
        chain = {}
        for event in line.events:
            if (
                event.code not in batch.codes
                or not line.service_date <= event.decided_on <= batch.as_of
                or chain.setdefault(event.event_id, event) != event
            ):
                raise ValueError("Incompatible event, code or date")
        events = sorted(chain.values(), key=lambda e: (e.sequence, e.event_id))
        line = line.model_copy(update={"events": events})
        if events[-1].code != line.code or any(
            a.code != b.code and b.kind not in ("replaced", "corrected")
            for a, b in zip(events, events[1:])
        ):
            raise ValueError("Code change must follow an adjudicated replacement or correction")
        key = (*line.scope, line.code)
        # Never compare units or expose prices when even one edition lacks its dated rule.
        needed = {(*line.scope, e.code) for e in events}
        covered = all(k in policies and policies[k].covers(line.service_date) for k in needed)
        if not covered or not line.clinician_key or line.servicing_role != "rendering":
            reason = "incomplete_support"
        elif line.cross_payer_match and len(scopes[line.cross_payer_match]) > 1:
            reason = "ambiguous_linkage"
        else:
            reason = None
        policy = policies.get(key)
        coverage = payments.Coverage(
            program=line.program,
            payer=line.payer,
            month=line.scope[2],
            complete=bool(covered),
            policy_version=policy.version if policy else None,
        )
        result[key].append(payments._decide(line, coverage, reason))
    return result


def _ledger(rows, policy):
    states = Counter(row.status for row in rows)
    paid = [r for r in rows if r.status == "paid"]
    supported = bool(rows) and all(row.net is not None for row in rows)
    summary = dict(
        rule_version=policy.version if policy else None,
        roots=len(rows),
        last_decision=max((d.line.events[-1].decided_on for d in rows), default=None),
        substitutions=sum(r.line.events[0].code != r.line.code for r in rows),
        paid=len(paid),
        denied=states["denied"],
        voided=states["voided"],
        reversed=states["reversed"],
        unresolved=states["unresolved"] + states["unmatched"] + int(not rows),
        possible_duplicates=None,
        split_lines=None,
        expansion_units=None,
        covered_units=None,
        net_paid_cents=None,
    )
    if not supported:
        return summary
    groups = defaultdict(list)
    paid_units = {d.line.line_id: d.units for d in paid}
    for d in paid:
        line = d.line
        key = (
            line.patient_key,
            line.service_date,
            line.clinician_key,
            tuple(sorted(line.modifiers)),
            line.units,
        )
        groups[key].append(line)
    splits = duplicates = expansion = 0
    for lines in groups.values():
        if len(lines) == 1:
            if lines[0].expansion_basis:
                expansion += paid_units[lines[0].line_id]
            continue
        encounters = defaultdict(list)
        for line in lines:
            encounters[line.encounter_key].append(line)
        # Missing encounter linkage cannot rule out a repeat.
        for candidates in [lines] if None in encounters else encounters.values():
            if len(candidates) < 2:
                continue
            first = candidates[0]
            if (
                first.encounter_key
                and first.split_basis
                and all(
                    (row.claim_key, row.split_basis, row.encounter_key)
                    == (first.claim_key, first.split_basis, first.encounter_key)
                    for row in candidates
                )
            ):
                splits += len(candidates)
            else:
                duplicates += 1
    return summary | dict(
        possible_duplicates=duplicates,
        split_lines=splits,
        expansion_units=expansion,
        covered_units=sum(d.units for d in paid),
        net_paid_cents=sum(d.net for d in rows),
    )


def _volume_summary(ledger):
    result = dict(ledger=ledger, volume="unresolved", possible_duplicates=None, net_paid_cents=None)
    if ledger and all(row["net_paid_cents"] is not None for row in ledger):
        result.update(
            possible_duplicates=sum(row["possible_duplicates"] for row in ledger),
            net_paid_cents=sum(row["net_paid_cents"] for row in ledger),
        )
        if result["possible_duplicates"]:
            result["volume"] = "review_discrepancy"
        elif any(row["split_lines"] for row in ledger):
            result["volume"] = "split_documented"
        elif any(row["expansion_units"] for row in ledger):
            result["volume"] = "expansion_documented"
    return result


def _summaries(codes, batch):
    traces, ledgers = defaultdict(list), defaultdict(list)
    if batch:
        for rule in batch.policies:
            month_index(rule.month)
            if rule.effective_start >= rule.end_exclusive:
                raise ValueError("Invalid policy dates")
        paths = {row.key: row for row in batch.handoffs}
        policies = {row.key: row for row in batch.policies}
        if len(paths) != len(batch.handoffs) or len(policies) != len(batch.policies):
            raise ValueError("Repeated payer-month and code")
        if any(key[3] not in codes for key in [*paths, *policies]):
            raise ValueError("Unexpected code in evidence")
        decisions = _decisions(batch, policies)
        programs, payers = {}, {}

        def group(key):
            program, payer, month, code = key
            return dict(
                program=programs.setdefault(program, f"Program {len(programs) + 1}"),
                payer=payers.setdefault((program, payer), f"Payer {len(payers) + 1}"),
                month=month,
            )

        for key, path in sorted(paths.items()):
            traces[key[3]].append(group(key) | _trace(path, batch.as_of))
        # A missing contributor must not turn a partial ledger into a complete total.
        for key, policy in policies.items():
            if not (
                policy.complete
                and policy.linkage_approved
                and policy.authorization_complete
                and policy.version
            ):
                decisions.setdefault(key, [])
        for key, rows in sorted(decisions.items()):
            ledgers[key[3]].append(group(key) | _ledger(rows, policies.get(key)))
    return [
        dict(
            code=c,
            **_trace_summary(traces[c], batch.onset if batch else "2022-12"),
            **_volume_summary(ledgers[c]),
        )
        for c in codes
    ]


def review(codes, records, classification):
    """Read received, scope-checked Reference objects for one case in receipt order."""
    if (
        classification not in {"historical", "synthetic"}
        or not isinstance(codes, list)
        or len(codes) != 2
        or not all(isinstance(c, str) and re.fullmatch(_CODE, c) for c in codes)
        or codes[0] == codes[1]
    ):
        raise ValueError("Provide the two linked codes and their classification")
    history = []
    versions = []
    batch = None
    for ref in records:
        if (
            not isinstance(ref, Reference)
            or ref.classification != classification
            or history
            and ref.case_id != history[0]["finding"].case_id
        ):
            raise Forbidden("Evidence classification or case differs")
        if "paired_review" not in ref.payload:
            continue
        if ref.source_type != "audit" or ref.question_id != "volume":
            raise Forbidden("Require a scoped paired volume audit")
        edition = ref.edition()
        if not reconcile(history, edition):
            continue
        if history and ref.finding_id != history[0]["finding"].finding_id:
            raise ValueError("Consolidate payer sources in one paired edition")
        previous = batch
        batch = payments.validate(_Batch, ref.payload["paired_review"])
        if (
            batch.classification != classification
            or batch.source_version != ref.version
            or set(batch.codes) != set(codes)
            or batch.as_of > ref.available_at[:10]
            or previous
            and (batch.as_of < previous.as_of or batch.onset != previous.onset)
        ):
            raise ValueError("Incompatible paired evidence edition")
        history.append(dict(finding=edition))
        versions.append(
            dict(
                version=ref.version,
                available_on=ref.available_at[:10],
                as_of=batch.as_of,
                current=False,
            )
        )
    if versions:
        versions[-1]["current"] = True
    return dict(
        classification=classification,
        status="review" if batch else "unavailable",
        versions=versions,
        codes=_summaries(codes, batch),
        limitations=[
            "Request aligned payer logs for the loss and recovery before attributing either change.",
            "Consider a mapping change, legitimate service expansion, claim splitting or code substitution.",
            "Net payments describe decisions on the supplied roots only. Verify encounter records, authorizations and later corrections.",
        ],
    )
