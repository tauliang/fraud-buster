import pytest
from fraud_buster.oig import drafts, packet, requests, release
from fraud_buster.contracts.errors import Forbidden, StaleVersion
from test_packet import bundle, operator
from test_origin import command
from fraud_buster.cases.service import get_case


def test_slot(db, bundle):
    ctx, results = bundle
    item = results["O40"]
    draft = requests.draft(
        "O40", [dict(month="2022-10", sha256="e" * 64, ordinal=1)], ["Check"]
    )
    item["packet"]["evidence"]["requests"] = dict(draft=draft)
    item["episode"]["evidence_refs"] = [release.identity(item["packet"])]
    op = operator()

    def deliver():
        return packet.publish(db, op, dict(cohort="test"), ctx["run_id"], results)[0][
            "case_id"
        ]

    cid = deliver()
    options = dict(oig_routes={"approved": dict(custodian="groupA")})

    def edit(v, route="approved"):
        return drafts.revise(db, op, cid, v, route, options)

    with pytest.raises(Forbidden):
        edit(1)
    command(db, get_case(db, cid, op), "claim", actor=op)
    with pytest.raises(ValueError):
        edit(2, "unknown")
    assert edit(2)["version"] == 3
    with pytest.raises(StaleVersion):
        edit(2)
    assert deliver() == cid and edit(3)["version"] == 3
    assert db.execute("select count(*) from oig_draft").fetchone() == (1,)
    result = drafts.current(db, op, cid)
    assert result["custodian"] == "groupA" and not result["sent"]
    assert "custodian" not in result["gaps"]
    corrupt = item["packet"]
    corrupt.update(policy="bad")
    with pytest.raises(Exception, match="digest"):
        deliver()
