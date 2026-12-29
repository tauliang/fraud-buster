"""Qualify our locked Parquet -> dbt/DuckDB boundary inside a Dagster asset."""
import json
from pathlib import Path
import shutil
import subprocess

import duckdb
from dagster import asset, materialize
import pyarrow as pa
import pyarrow.parquet as pq


def test_locked_stack_materializes_exact_parquet_aggregate(tmp_path):
    project = tmp_path / "qualification"
    (project / "models").mkdir(parents=True)
    parquet = project / "input.parquet"
    pq.write_table(pa.table({"subject": ["fixture", "fixture"], "lines": [12, 18]}), parquet)
    (project / "dbt_project.yml").write_text("name: qualification\nversion: '1.0'\nconfig-version: 2\nprofile: qualification\nmodel-paths: [models]\n")
    (project / "profiles.yml").write_text("qualification:\n  target: test\n  outputs:\n    test:\n      type: duckdb\n      path: qualification.duckdb\n      threads: 1\n")
    (project / "models" / "counts.sql").write_text("{{ config(materialized='table') }} select subject, sum(lines)::bigint as lines from read_parquet('input.parquet') group by subject")
    dbt = shutil.which("dbt")
    assert dbt is not None, "The locked dbt-duckdb environment must supply dbt"

    @asset
    def qualification():
        run = subprocess.run([dbt, "run", "--project-dir", str(project), "--profiles-dir", str(project)],
                             cwd=project, text=True, capture_output=True, timeout=120)
        assert run.returncode == 0, run.stdout + run.stderr
        result = json.loads((project / "target" / "run_results.json").read_text())
        assert result["results"][0]["status"] == "success"
        with duckdb.connect(str(project / "qualification.duckdb"), read_only=True) as connection:
            assert connection.execute("select subject, lines from counts").fetchall() == [("fixture", 30)]

    assert materialize([qualification]).success
