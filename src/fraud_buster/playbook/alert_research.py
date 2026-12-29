"""Private, retrospective checklist comparison. No entry point from a case or live queue."""

from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from functools import cached_property
from datetime import UTC, date, datetime
from fractions import Fraction
from http.client import HTTPException
import json
from pathlib import Path
import re
import sqlite3
from statistics import median

from fraud_buster.contracts.errors import CapabilityBlocked, Forbidden, StaleVersion
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.detection.growth import exact_value, month_index
from fraud_buster.playbook.comparison import MIN_BILLERS, SCOPE, Rate, rate
from fraud_buster.playbook.draft_model import LocalModel
from fraud_buster.playbook.thresholds import Replay, SOURCE_SHA256

TASK = "alert-checks-v1"
_CHECKS = {
    "coverage": dict(
        explanation="A reporting change could alter which servicing IDs are present.",
        record="Compare the dated servicing ID completeness report across both periods. "
        "Stable coverage would weigh against this explanation.",
        owner="State data quality lead",
    ),
    "mix": dict(
        explanation="The mix of billers meeting the eligibility criteria may have changed.",
        record="Compare the eligibility register by biller category across both periods. "
        "Stable shares would weigh against a change in mix.",
        owner="Program reporting analyst",
    ),
}
_PROMPT = (
    "Select the first ordinary explanation to test. Choose mix for a shift in the eligible "
    "population or coverage to check a change in servicing ID reporting. Return only JSON."
)
_ARMS = ("checklist", "assistant")
_SHA = r"[0-9a-f]{64}"


def checklist():
    """Always available without a study, network, identity or evidence."""
    return {name: check.copy() for name, check in _CHECKS.items()}


def _valid(row):
    return (
        type(row) is Rate
        and all(type(x) is str for x in (row.release, row.version, row.code, row.start, row.end, row.as_of))
        and re.fullmatch(_SHA, row.release)
        and re.fullmatch(_SHA, row.version)
        and re.fullmatch("[A-Z0-9]{5}", row.code)
        and type(row.flags) is int
        and type(row.eligible) is int
        and MIN_BILLERS <= row.eligible <= 2**63 - 1
        and 0 <= row.flags <= row.eligible
        and month_index(row.start) <= month_index(row.end)
        and date.fromisoformat(row.as_of).isoformat() == row.as_of
        and row.end <= row.as_of[:7]
    )


def _citation(row):
    values = asdict(row)
    return values | dict(
        id=canonical_id("alert-rate-v1", values),
        percent=exact_value(Fraction(100 * row.flags, row.eligible), 4)["display"],
    )


@dataclass(frozen=True, slots=True, repr=False)
class Example:
    """Keep the receipt digest, dates and investigator assignment out of both arms."""

    before: Rate
    after: Rate
    decision: date
    resolved: date
    receipt: str
    investigator: str

    def comparison(self):
        a, b = self.before, self.after
        try:
            comparable = (
                _valid(a)
                and _valid(b)
                and (a.release, a.version, a.code, a.as_of) == (b.release, b.version, b.code, b.as_of)
                and a.end < b.start
                and month_index(a.end) - month_index(a.start) == month_index(b.end) - month_index(b.start)
                and type(self.decision) is date
                and type(self.resolved) is date
                and date.fromisoformat(a.as_of) <= self.decision < self.resolved <= datetime.now(UTC).date()
            )
        except ValueError:
            comparable = False
        if not comparable:
            return dict(status="incomparable", checklist=checklist())
        delta = 100 * (Fraction(b.flags, b.eligible) - Fraction(a.flags, a.eligible))
        return dict(
            status="comparable",
            before=_citation(a),
            after=_citation(b),
            denominator_changed=a.eligible != b.eligible,
            percentage_points=("-" if delta < 0 else "") + exact_value(abs(delta), 4)["display"],
            checklist=checklist(),
        )

    def verify(self, source: Replay):
        """Recompute both public inputs, including #107's distinct-biller disclosure gate."""
        for row in (self.before, self.after):
            cutoff = next((k for k, v in source.versions.items() if v == row.version), None)
            if (
                source.release != SOURCE_SHA256
                or cutoff is None
                or rate(source, cutoff, row.code, row.start, row.end) != row
            ):
                raise StaleVersion("Aggregate does not match the verified release")


@dataclass(frozen=True, slots=True)
class Grade:
    unsupported: bool
    citation_error: bool
    disclosure: bool


def _actor(who, action):
    who.require_scope(SCOPE)
    who.require_action(action)
    if any(s.cohort == "independent-threshold-review" for s in who.data_scopes):
        raise Forbidden("Keep research assistance separate from independent first passes")
    return who.sub


def _read(db, index, step):
    row = db.execute("SELECT body FROM events WHERE sample=? AND step=?", (index, step)).fetchone()
    return json.loads(row[0]) if row else None


def _record(db, index, step, actor, **body):
    try:
        db.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
            (index, step, actor, datetime.now(UTC).isoformat(), canonical_json(body)),
        )
    except sqlite3.IntegrityError:
        raise StaleVersion("This step is already recorded") from None


@dataclass(frozen=True, repr=False)
class Study:
    """One operator-owned file per fixed protocol. Only explicit, approved trials can call a model."""

    path: Path
    examples: tuple[Example, ...]
    model: LocalModel | None = None
    simulate: bool = False

    def __post_init__(self):
        if type(self.examples) is not tuple or len(self.examples) > 4096 or type(self.simulate) is not bool:
            raise ValueError("Supply a bounded tuple of frozen examples")
        if self.model is not None and (
            self.simulate
            or type(self.model) is not LocalModel
            or type(self.model.port) is not int
            or not 1 <= self.model.port <= 65535
            or type(self.model.model) is not str
            or not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,128}", self.model.model)
        ):
            raise ValueError("Select a single version-pinned loopback model")
        receipts = set()
        inputs = set()
        for x in self.examples:
            if (
                type(x) is not Example
                or x.comparison()["status"] != "comparable"
                or type(x.receipt) is not str
                or not re.fullmatch(_SHA, x.receipt)
                or type(x.investigator) is not str
                or not x.investigator.strip()
                or x.receipt in receipts
                or (x.before, x.after) in inputs
            ):
                raise CapabilityBlocked("An approved, unique and comparable resolved example is required")
            receipts.add(x.receipt)
            inputs.add((x.before, x.after))

    @cached_property
    def fingerprint(self):
        return canonical_id(
            TASK,
            dict(
                examples=[asdict(x) for x in self.examples],
                options=checklist(),
                prompt=_PROMPT,
                generator=asdict(self.model)
                if self.model
                else ("simulation" if self.simulate else "offline"),
            ),
        )

    @contextmanager
    def _log(self, *, initialize=False, audit=False):
        # The operator owns this directory. Never create a file on an investigator request.
        if (
            not self.path.is_absolute()
            or self.path.resolve() != self.path
            or self.path.parent.stat().st_mode & 0o077
            or any((folder / ".git").exists() for folder in self.path.parents)
        ):
            raise Forbidden("Use a private absolute trial path")
        if initialize:
            self.path.touch(mode=0o600, exist_ok=False)
        if not self.path.is_file() or self.path.stat().st_mode & 0o077:
            raise Forbidden("A private approved study is required")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if initialize:
                db.execute("""CREATE TABLE events (
                    sample INTEGER, step TEXT, actor TEXT, at TEXT, body BLOB, PRIMARY KEY(sample, step))""")
            else:
                approval = _read(db, -1, "approval")
                if not approval or approval["protocol"] != self.fingerprint:
                    raise StaleVersion("Study material or model has changed")
                if not audit and (_read(db, -1, "revoked") or _read(db, -1, "decision")):
                    raise Forbidden("Study closed")
            yield db

    def approve(self, who, *, source: Replay | None = None):
        """No verified replay means synthetic-only, even with a real local model."""
        admin = _actor(who, "analysis")
        for x in self.examples:
            if x.investigator == admin:
                raise Forbidden("The approver cannot also investigate")
            if source is not None:
                x.verify(source)
            elif x.before.release == SOURCE_SHA256:
                raise Forbidden("Public data requires a verified replay")
        with self._log(initialize=True) as db:
            _record(
                db,
                -1,
                "approval",
                admin,
                protocol=self.fingerprint,
                task=TASK,
                generator=self.model.model if self.model else ("simulation" if self.simulate else "offline"),
                public=source is not None,
                examples=[asdict(x) for x in self.examples],
            )

    def revoke(self, who):
        admin = _actor(who, "analysis")
        with self._log(audit=True) as db:
            _record(db, -1, "revoked", admin, revoked=True)

    def _offer(self, x):
        a, b = x.before, x.after
        if self.simulate:
            return "mix" if a.eligible != b.eligible else "coverage"
        if self.model is None:
            return "offline"
        counts = dict(
            before_flags=a.flags, before_eligible=a.eligible, after_flags=b.flags, after_eligible=b.eligible
        )
        try:
            return self.model.choose("alert_focus", tuple(_CHECKS), _PROMPT, counts)
        except (HTTPException, OSError):
            return "offline"
        except ValueError:
            return "invalid"

    def _task(self, db, index, actor):
        if (
            type(index) is not int
            or not 0 <= index < len(self.examples)
            or self.examples[index].investigator != actor
        ):
            raise Forbidden("No assignment")
        for arm in _ARMS[::-1] if index % 2 else _ARMS:
            if not _read(db, index, arm + "_final"):
                return self.examples[index], arm
        raise StaleVersion("Both tasks are finished")

    def _card(self, index, arm, start, focus):
        if focus not in (("checklist",) if arm == "checklist" else (*_CHECKS, "offline", "invalid")):
            raise StaleVersion("Unrecognized check")
        exhibit = self.examples[index].comparison()
        suggestion = None
        if focus in _CHECKS:
            suggestion = dict(
                focus=focus,
                **_CHECKS[focus],
                citations=[exhibit[k]["id"] for k in ("before", "after")],
                percentage_points=exhibit["percentage_points"],
            )
        token = canonical_id(
            "alert-offer-v1", dict(protocol=self.fingerprint, index=index, arm=arm, start=start, focus=focus)
        )
        return dict(**exhibit, arm=arm, suggestion=suggestion, token=token)

    def _saved(self, db, index, arm):
        saved = _read(db, index, arm)
        if saved:
            expected = self._card(index, arm, saved["start"], saved["result"])
            if canonical_json(saved["card"]) != canonical_json(expected):
                raise StaleVersion("Saved evidence no longer matches the approved comparison")
        return saved

    def inspect(self, who, index):
        actor = _actor(who, "query")
        with self._log() as db:
            x, arm = self._task(db, index, actor)
            saved = self._saved(db, index, arm)
            if saved:
                return saved["card"]
            start = datetime.now(UTC)
            focus = self._offer(x) if arm == "assistant" else "checklist"
            card = self._card(index, arm, start, focus)
            _record(db, index, arm, actor, start=start, result=focus, card=card)
            return card

    def decide(self, who, index, token, choice):
        actor = _actor(who, "query")
        with self._log() as db:
            _, arm = self._task(db, index, actor)
            saved = self._saved(db, index, arm)
            if not saved or saved["card"]["token"] != token:
                raise StaleVersion("Inspect the current version before deciding")
            if type(choice) is not str or choice not in (*_CHECKS, "discard"):
                raise ValueError("Choose one verified check or discard")
            elapsed = (datetime.now(UTC) - datetime.fromisoformat(saved["start"])).total_seconds()
            if elapsed < 0:
                raise CapabilityBlocked("Reviewer clock moved backwards")
            _record(
                db,
                index,
                arm + "_final",
                actor,
                choice=choice,
                seconds=elapsed,
                edited=choice != "discard" and saved["result"] in _CHECKS and choice != saved["result"],
            )

    def _grading_access(self, db, index, admin):
        if (
            type(index) is not int
            or not 0 <= index < len(self.examples)
            or self.examples[index].investigator == admin
            or any(not _read(db, index, a + "_final") for a in _ARMS)
        ):
            raise Forbidden("Complete both tasks before independent grading")
        return self.examples[index].receipt

    def grading_packet(self, who, index):
        """The grader opens the matching external record only after both tasks."""
        admin = _actor(who, "analysis")
        with self._log() as db:
            receipt = self._grading_access(db, index, admin)
            return dict(
                receipt=receipt,
                tasks={
                    a: dict(
                        original=self._saved(db, index, a)["card"], decision=_read(db, index, a + "_final")
                    )
                    for a in _ARMS
                },
            )

    def grade(self, who, index, receipt, *, checklist: Grade, assistant: Grade, witnessed=False):
        admin = _actor(who, "analysis")
        with self._log() as db:
            if self._grading_access(db, index, admin) != receipt:
                raise StaleVersion("The grading reference changed")
            if type(witnessed) is not bool:
                raise ValueError("Invalid investigator attestation")
            _record(db, index, "attestation", admin, witnessed=witnessed)
            for arm, score in zip(_ARMS, (checklist, assistant)):
                if type(score) is not Grade or any(type(x) is not bool for x in asdict(score).values()):
                    raise ValueError("Complete each quality check")
                _record(db, index, arm + "_grade", admin, **asdict(score))

    def report(self, who):
        _actor(who, "analysis")
        with self._log(audit=True) as db:
            return self._report(db)

    def _report(self, db):
        approval = _read(db, -1, "approval")
        witnessed = sum(
            bool((_read(db, i, "attestation") or {}).get("witnessed")) for i in range(len(self.examples))
        )
        trial = approval["public"] and self.model is not None and witnessed > 0
        result = dict(
            enabled=False,
            status="unknown",
            protocol=self.fingerprint,
            examples=len(self.examples),
            human_decision=_read(db, -1, "decision"),
            investigator_trial=trial,
            witnessed=witnessed if trial else 0,
        )
        savings = []
        blocked = bool(_read(db, -1, "revoked"))
        for arm in _ARMS:
            result[arm] = dict(
                attempts=0,
                completed=0,
                discarded=0,
                edits=0,
                graded=0,
                unsupported=0,
                citation_error=0,
                disclosure=0,
                invalid=0,
                offline=0,
                seconds=0,
            )
        for i in range(len(self.examples)):
            pair = {}
            for arm in _ARMS:
                opened = self._saved(db, i, arm)
                if not opened:
                    continue
                stats = result[arm]
                stats["attempts"] += 1
                if opened["result"] in ("invalid", "offline"):
                    stats[opened["result"]] += 1
                    blocked |= opened["result"] == "invalid"
                final = _read(db, i, arm + "_final")
                if not final:
                    continue
                stats["completed"] += 1
                stats["seconds"] += final["seconds"]
                stats["edits"] += int(final["edited"])
                stats["discarded"] += int(final["choice"] == "discard")
                grade = _read(db, i, arm + "_grade")
                if grade:
                    stats["graded"] += 1
                    for metric, failed in grade.items():
                        stats[metric] += int(failed)
                        blocked |= failed
                    if final["choice"] != "discard" and opened["result"] not in ("invalid", "offline"):
                        pair[arm] = final["seconds"]
            if len(pair) == 2:
                savings.append(pair["checklist"] - pair["assistant"])
        result["paired"] = len(savings)
        result["median_seconds_saved"] = None
        if blocked:
            result["status"] = "blocked"
        elif trial and savings and len(savings) == len(self.examples) == witnessed:
            result["median_seconds_saved"] = median(savings)
            result["status"] = "eligible_for_review" if median(savings) > 0 else "no_improvement"
        return result

    def record_decision(self, who, *, go: bool):
        """Separate human governance record. Never changes a deployment setting."""
        admin = _actor(who, "analysis")
        with self._log() as db:
            report = self._report(db)
            if type(go) is not bool or (go and report["status"] != "eligible_for_review"):
                raise CapabilityBlocked("No registered evidence for a go decision")
            _record(db, -1, "decision", admin, go=go, report=canonical_id("alert-report-v1", report))
