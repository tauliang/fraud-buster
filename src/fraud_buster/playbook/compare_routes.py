"""Operator opt-in. Authentication and scope checks precede even cache access."""

import os
from pathlib import Path
from threading import Lock

from fastapi import Request, Response

from fraud_buster.contracts.errors import CapabilityBlocked, Forbidden
from fraud_buster.playbook.comparison import SCOPE, load_reports, report


def register_comparison(routes, app, auth, answer):
    root = os.environ.get("FRAUD_BUSTER_THRESHOLD_ROOT")
    lock = Lock()
    archive = app.state.services.get("threshold_comparison")

    @routes.get("/threshold-comparison")
    def comparison(
        request: Request,
        response: Response,
        cutoff: int,
        code: str = "",
        start: str = "",
        end: str = "",
        coverage: str = "",
        category: str = "",
        page: int | None = None,
    ):
        nonlocal archive
        actor = auth(request)
        actor.require_action("read")
        actor.require_scope(SCOPE)
        if any(s.cohort == "independent-threshold-review" for s in actor.data_scopes):
            raise Forbidden("Independent study reviewers cannot inspect selection")
        if cutoff not in (5, 6, 8):
            raise ValueError("Invalid cutoff")
        with lock:
            if archive is None:
                if not root:
                    raise CapabilityBlocked("Operator replay is disabled")
                archive = load_reports(Path(root))
        source, changes = archive
        response.headers["Cache-Control"] = "private, no-store"
        return answer(
            request,
            report(
                source,
                cutoff,
                changes[cutoff],
                code=code,
                start=start,
                end=end,
                coverage=coverage,
                category=category,
                page=page,
            ),
        )
