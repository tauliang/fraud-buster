"""Synthetic 97530 dossier with no access to campaign or publisher files."""

import hashlib
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.cases.provider_cases import (
    create_provider_case,
    register_provider_dossier,
)
from fraud_buster.curation.common import npi
from fraud_buster.deep_dive import source
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.detection.registry import resolve_rule


def identifier(i):
    stem = str(100000000 + i)
    return next(
        stem + str(d)
        for d in range(10)
        if npi(stem + str(d))[1] == "structurally_valid"
    )


def write_source(raw_root, *, related=False):
    rows = []
    counts = {}
    for i, cells in enumerate(
        [[74], [83], [50, 59], [50], [48], [40, 50, 57], [569], [1065], [805]]
    ):
        month = month_name(month_index("2022-06") + i)
        counts[month] = sum(cells)
        for j, lines in enumerate(cells):
            rows.append(
                dict(
                    BILLING_PROVIDER_NPI_NUM=identifier(0),
                    SERVICING_PROVIDER_NPI_NUM=identifier(j + 1) if i < 6 else None,
                    HCPCS_CODE="97530",
                    CLAIM_FROM_MONTH=month,
                    TOTAL_CLAIM_LINES=lines,
                    TOTAL_PATIENTS=12,
                )
            )
    if related:
        for i, lines in enumerate(
            [212, 144, 147, 61, 65, 156, 748, 1268, 908, 966, 927, 963, 717, 621, 772]
        ):
            month = month_name(month_index("2022-06") + i)

            def cell(code, count, known):
                return rows[0] | dict(
                    HCPCS_CODE=code,
                    CLAIM_FROM_MONTH=month,
                    TOTAL_CLAIM_LINES=count,
                    SERVICING_PROVIDER_NPI_NUM=identifier(8) if known else None,
                )

            known = lines if i < 6 else {6: 48, 14: 72}.get(i, 0)
            if known:
                rows.append(cell("97110", known, True))
            if known != lines:
                rows.append(cell("97110", lines - known, False))
            if i >= 9:
                rows.append(cell("97530", [868, 779, 820, 622, 477, 559][i - 9], False))
            if i == 14:
                rows.append(cell("97530", 62, True))
            rows.append(cell("A0001", 30, True))
    path = raw_root / "medicaid-provider-spending.parquet"
    buffer = pa.BufferOutputStream()
    pq.write_table(pa.Table.from_pylist(rows), buffer, row_group_size=4)
    data = buffer.getvalue().to_pybytes()
    if path.exists():
        if path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError("Synthetic source needs an isolated temporary directory")
    else:
        with path.open("xb") as handle:
            handle.write(data)
    return source._source(
        raw_root, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size
    ), counts


def seed_episode(connection, actor, settings, *, related=False):
    raw_root = Path(settings["provider_source_roots"][0])
    pinned, counts = write_source(raw_root, related=related)
    bundle = source._build(
        pinned,
        identifier(0),
        resolve_rule("R001", dict(implementation_commit="a" * 40)),
        counts,
        dict(contract=source.CONTRACT, classification="synthetic"),
        settings["artifact_root"],
    )
    register_provider_dossier(connection, actor, bundle, settings)
    if related:
        from fraud_buster.deep_dive.comparison import publish

        publish(connection, actor, settings, bundle)
    return create_provider_case(
        connection,
        actor,
        "synthetic-97530",
        dict(dossier_id=bundle["dossier_id"], title="Synthetic 97530 review"),
    )
