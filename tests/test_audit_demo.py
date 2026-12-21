from __future__ import annotations

import json
import sqlite3
import subprocess
import sys

import pytest

from evogen.demo.microworld.audit import audit_demo
from evogen.demo.microworld.cycle import MicroworldEvolutionCycle


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "demo"
    MicroworldEvolutionCycle.prepare(root, clean=True).run()
    return root


def test_audit_cli_checks_raw_evidence_read_only(workspace):
    command = [sys.executable, "-m", "evogen.demo.microworld.audit", "-w", str(workspace)]
    before = {p: p.stat().st_mtime_ns for p in workspace.rglob("*")}
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "baseline": {"trials": 7, "steps": 8, "successes": 2, "blocked": 5},
        "candidate": {"trials": 7, "steps": 23, "successes": 7, "blocked": 0},
    }
    assert {p: p.stat().st_mtime_ns for p in workspace.rglob("*")} == before
    trace = next((workspace / "traces/evaluation/candidate").glob("*.jsonl"))
    trace.write_bytes(trace.read_bytes().splitlines(keepends=True)[0])
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 1
    assert "Trace digest mismatch" in result.stderr


@pytest.mark.parametrize("change", ["missing", "both", "duplicate", "summary", "mix", "outcome"])
def test_summary_alone_cannot_certify_trials(workspace, change):
    path = workspace / "cycle-result.json"
    data = json.loads(path.read_bytes())
    experiment = data["experiment"]
    rows = experiment["candidate_results"]
    if change in {"missing", "both"}:
        rows.pop()
        if change == "both":
            experiment["baseline_results"].pop()
    elif change == "duplicate":
        rows[0] = rows[1]
    elif change == "summary":
        experiment["candidate_metrics"]["average_steps"] = 0.1
    elif change == "mix":
        rows[0]["run_id"] = experiment["baseline_results"][0]["run_id"]
    else:
        rows[0]["success"] = False
    path.write_text(json.dumps(data))
    with pytest.raises(
        ValueError, match="cover the suite|metrics disagree|Reused run|trial disagree"
    ):
        audit_demo(workspace)


def test_missing_lineage(workspace):
    with sqlite3.connect(workspace / "evogen.sqlite3") as db:
        db.execute("DELETE FROM lineage")
    try:
        with pytest.raises(RuntimeError, match="pending journal"):
            audit_demo(workspace)
    finally:
        db.close()
    with pytest.raises(ValueError, match="lineage"):
        audit_demo(workspace)


@pytest.mark.parametrize("table", ["decisions", "experiments", "generations", "events"])
def test_dangling_ledger_references(workspace, table):
    db = sqlite3.connect(workspace / "evogen.sqlite3")
    try:
        with db:
            db.execute(f"DELETE FROM {table}")
    finally:
        db.close()
    with pytest.raises((KeyError, ValueError)):
        audit_demo(workspace)


def test_archived_workspace_needs_no_plugin_loading(workspace):
    plugins = workspace / "subjects/microworld/genesis/plugins"
    plugins.rmdir()
    audit_demo(workspace)
    assert not plugins.exists()
    plugins.mkdir()
    (plugins / "unexpected.py").write_text("raise AssertionError('loaded workspace code')")
    audit_demo(workspace)
