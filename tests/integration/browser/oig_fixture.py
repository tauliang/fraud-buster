"""One masked synthetic episode, scoped away from all other browser fixtures."""

from fraud_buster.oig import packet, release, requests


def seed(e):
    scopes = packet.grants("browser")
    worker = dict(
        sub="operator", roles=["analyst", "administrator"], data_scopes=scopes
    )
    row = dict(
        month="2023-03",
        ordinal=0,
        sha256="b" * 64,
        code="A0000",
        reasons=["Full series"],
    )
    draft = requests.draft("O40", [row], ["Check service history"])
    monthly = [
        dict(
            month="2023-03",
            period="after",
            visibility="visible",
            lines=50,
            rows=1,
            zero_totals=0,
            preliminary=False,
        )
    ]
    body = dict(
        tag="O40",
        roles=["billing"],
        listing="2020-03-01",
        question=packet.question({}),
        views={k: dict(rows=1, lines=50) for k in packet.VIEWS},
        filters=packet.VIEWS,
        positive=1,
        zero=0,
        preliminary=0,
        preliminary_from="2024-01",
        as_of="2026-01-01",
        sources={},
        gaps=["Check authorization"],
        checks={},
        payment="unknown",
        policy="test",
        screen={},
        evidence=dict(
            continuity=dict(monthly=monthly),
            requests=dict(draft=draft, selected=1, locators=[row]),
        ),
    )
    episode = dict(
        tag="O40",
        subject_key="a" * 64,
        start=body["listing"],
        roles=body["roles"],
        codes=[row["code"]],
        months=[row["month"]],
        evidence_refs=[release.identity(body)],
    )
    packet.publish(
        e["db"],
        worker,
        dict(cohort="browser", classification="synthetic"),
        "f" * 64,
        {"O40": dict(episode=episode, packet=body)},
    )
    return dict(analyst=e["token"](data_scopes=scopes))
