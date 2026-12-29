"""Pinned source examples for the browser coverage and records-request workflow."""

from collections import Counter
from hashlib import sha256
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.cases.provider_cases import register_provider_dossier
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.evidence.provider import build_provider_dossier


def attribution_dossiers(env, base, actor):
    codes = {
        "loss": "A0002",
        "persistent": "A0003",
        "mixed": "A0004",
        "empty": "A0005",
        "missing": "A0006",
        "legacy": "A0007",
    }
    rows = []
    valid = "1999999984"
    for scenario, code in codes.items():
        for month in range(1, 11 if scenario == "loss" else 10):
            if scenario == "missing" and month == 3:
                continue
            count = 40 if month <= 6 else 200
            cells = [(valid, count)]
            if scenario == "persistent" or (scenario == "loss" and month > 6):
                cells = [(None, count)]
            elif scenario == "mixed" and month == 4:
                cells = [(valid, 20), (None, 20)]
            elif scenario == "empty" and month == 1:
                cells = [(None, 0)]
            for npi, lines in cells:
                rows.append(dict(
                    BILLING_PROVIDER_NPI_NUM=base["subject"]["npi"],
                    SERVICING_PROVIDER_NPI_NUM=npi, HCPCS_CODE=code,
                    CLAIM_FROM_MONTH=f"2018-{month:02}", TOTAL_CLAIM_LINES=lines,
                    TOTAL_PATIENTS=min(lines, 12),
                ))

    path = Path(base["source"]["root"]) / "attribution.parquet"
    pq.write_table(pa.Table.from_pylist(rows), path, row_group_size=3)
    digest = sha256(path.read_bytes()).hexdigest()
    revision = canonical_id("dataset_revision", dict(
        dataset_id=base["source"]["dataset_id"], artifact_hash=digest,
    ))
    source = base["source"] | dict(uri=path.as_uri(), sha256=digest,
                                   bytes=path.stat().st_size, revision_id=revision)
    scope = base["scope"] | dict(revision_ids=[revision])
    ids = {}
    for scenario, code in codes.items():
        counts, locators = Counter(), []
        for ordinal, row in enumerate(rows):
            month = row["CLAIM_FROM_MONTH"]
            if row["HCPCS_CODE"] != code or month > base["end_month"]:
                continue
            counts[month] += row["TOTAL_CLAIM_LINES"]
            group, within = divmod(ordinal, 3)
            address = dict(revision_id=revision, row_group=group, row_in_group=within)
            locators.append(dict(
                source_revision_id=revision, physical_ordinal=ordinal,
                row_group=group, row_in_group=within,
                source_row_id=canonical_id("source_row", address),
            ))
        inputs = base | dict(
            source=source, scope=scope, subject=base["subject"] | dict(code=code),
            monthly_counts=dict(counts), locators=locators,
        )
        bundle = build_provider_dossier(**inputs, include_exhibits=scenario != "legacy")
        register_provider_dossier(
            env["db"], actor | dict(data_scopes=[scope]), bundle, env["settings"]
        )
        ids[scenario] = bundle["dossier_id"]
    return ids
