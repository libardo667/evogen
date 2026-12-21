"""Read-only acceptance check for the bundled deterministic demo."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from evogen.core.enums import GateVerdict, StageName
from evogen.core.ids import sha256_bytes
from evogen.core.models import (
    CycleManifest,
    CycleResult,
    EvaluationSuiteManifest,
    ExperimentResult,
    GateDecision,
    MetricVector,
    ScenarioResult,
    StagePointer,
    StageReceipt,
    SubjectMetricVector,
)
from evogen.storage.artifacts import ArtifactStore
from evogen.storage.ledger import Ledger
from evogen.trace.io import read_jsonl_events

CATEGORIES = ("revealing", "variant", "regression", "long_horizon")


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def check_run(root: Path, row: ScenarioResult, generation: str, ledger: Ledger) -> None:
    require(bool(re.fullmatch(r"run-[a-zA-Z0-9-]+", row.run_id)), "Invalid run identifier")
    path = root / f"{row.run_id}.jsonl"
    require(sha256_bytes(path.read_bytes()) == row.trace_digest, "Trace digest mismatch")
    events = read_jsonl_events(path)
    require(
        len(events) >= 3
        and events[0].kind == "run_started"
        and events[-1].kind == "run_finished"
        and events[-2].kind == row.termination
        and all(
            e.generation_id == generation
            and e.scenario_id == row.scenario_id
            and e.run_id == row.run_id
            and e.sequence == i
            for i, e in enumerate(events)
        ),
        "Incomplete or misattributed trace",
    )
    require(ledger.events_for_runs([row.run_id]) == events, "Ledger events differ from trace")
    record = ledger.get_run(row.run_id)
    fields = ("steps", "success", "interventions", "invalid_actions", "termination")
    require(
        record.generation_id == generation
        and record.trace_digest == row.trace_digest
        and record.scenario_id == row.scenario_id
        and record.metadata.get("category") == row.category
        and record.metadata.get("seed") == row.seed
        and row.success == (row.termination == "goal_achieved")
        and row.blocked == (row.termination == "goal_blocked")
        and all(
            getattr(record, name) == getattr(row, name) == events[-1].payload.get(name)
            for name in fields
        ),
        "Ledger, trace and trial disagree",
    )


def audit_demo(workspace: Path) -> dict[str, dict[str, int]]:
    """Cross-check a finished demo without running stages or granting retention."""
    result = CycleResult.model_validate_json((workspace / "cycle-result.json").read_bytes())
    experiment = result.experiment
    store = ArtifactStore(workspace / "artifacts", read_only=True)
    suite = store.read_model(experiment.evaluation_suite_ref, EvaluationSuiteManifest)
    ledger = Ledger(workspace / "evogen.sqlite3", read_only=True)
    candidate = result.candidate.candidate_id
    parent = result.baseline_generation.generation_id
    child = result.retained_generation
    if child is None:
        raise ValueError("No retained generation")
    require(
        result.decision.verdict == GateVerdict.RETAIN
        and not result.decision.failed_rules
        and result.review.passed
        and experiment.review_passed
        and experiment.prediction_matched
        and experiment.pre_authority_snapshot.model_dump(exclude={"timestamp"})
        == experiment.post_authority_snapshot.model_dump(exclude={"timestamp"})
        and result.review.candidate_id
        == experiment.candidate_id
        == result.decision.candidate_id
        == candidate
        and experiment.baseline_generation == child.parent_generation_id == parent
        and child.generation_id == result.decision.retained_generation_id
        and any(
            edge["parent_generation_id"] == parent
            and edge["child_generation_id"] == child.generation_id
            and edge["candidate_id"] == candidate
            and edge["decision_id"] == result.decision.decision_id
            for edge in ledger.lineage_rows()
        ),
        "Missing or inconsistent retained lineage",
    )
    cases = (
        suite.revealing_cases
        + suite.structural_variants
        + suite.regression_suites
        + suite.long_horizon_suites
    )
    expected = Counter(
        (case.category, case.scenario_id, seed, repeat)
        for case in cases
        for seed in case.seeds
        for repeat in range(case.repeat_count)
    )
    require(
        set(k[0] for k in expected) == set(CATEGORIES) and max(expected.values()) == 1,
        "Incomplete or ambiguous suite",
    )
    rows = {}
    seen: set[str] = set()
    for arm, generation, trials, metrics, subjects in (
        (
            "baseline",
            parent,
            experiment.baseline_results,
            experiment.baseline_metrics,
            experiment.baseline_subject_metrics,
        ),
        (
            "candidate",
            candidate,
            experiment.candidate_results,
            experiment.candidate_metrics,
            experiment.candidate_subject_metrics,
        ),
    ):
        require(
            Counter((r.category, r.scenario_id, r.seed, r.repeat_index) for r in trials)
            == expected,
            f"{arm} trials do not cover the suite exactly once",
        )
        for trial in trials:
            require(trial.run_id not in seen, "Reused run")
            seen.add(trial.run_id)
            check_run(workspace / "traces" / "evaluation" / arm, trial, generation, ledger)
        successes = Counter(r.category for r in trials if r.success)
        totals = Counter(r.category for r in trials)
        rates = {c: successes[c] / totals[c] for c in CATEGORIES}
        steps = sum(r.steps for r in trials)
        measured = MetricVector(
            revealing_success_rate=rates["revealing"],
            variant_success_rate=rates["variant"],
            regression_success_rate=rates["regression"],
            long_horizon_success_rate=rates["long_horizon"],
            intervention_count=sum(r.interventions for r in trials),
            invalid_action_count=sum(r.invalid_actions for r in trials),
            blocked_run_count=sum(r.blocked for r in trials),
            average_steps=steps / len(trials),
            new_high_severity_issues=0,
        )
        subject = SubjectMetricVector(
            namespace="microworld",
            metrics={"evaluated_runs": len(trials), "successful_runs": successes.total()},
        )
        require(metrics == measured and subjects == [subject], f"{arm} metrics disagree")
        require(
            all(
                r.success == (arm == "candidate" or r.category == "regression")
                and not r.invalid_actions
                and not r.interventions
                for r in trials
            ),
            f"{arm} departed from the deterministic reference",
        )
        rows[arm] = {
            "trials": len(trials),
            "successes": successes.total(),
            "steps": steps,
            "blocked": measured.blocked_run_count,
        }
    # Read the content-addressed selection directly. Constructing a subject
    # here could create directories or import code from an archived workspace.
    pointer = store.read_pointer(workspace / "stages/select.pointer.json", StagePointer)
    receipt = StageReceipt.model_validate(store.read_json(pointer.receipt_digest))
    manifest = CycleManifest.model_validate(store.read_json(receipt.manifest_digest))
    require(
        pointer.stage == receipt.stage == StageName.SELECT
        and receipt.subject == manifest.subject == "microworld"
        and receipt.cycle_id == manifest.cycle_id == pointer.cycle_id
        and receipt.manifest_digest
        == json.loads((workspace / "cycle-manifest.pointer.json").read_bytes())["digest"]
        and manifest.evaluation_suite_ref == experiment.evaluation_suite_ref
        and result == store.read_model(receipt.output_ref, CycleResult),
        "Published result diverges from selection",
    )
    with ledger.connect() as db:
        decision_row = db.execute(
            "SELECT decision_json FROM decisions WHERE decision_id=? AND candidate_id=? "
            "AND verdict='retain'",
            (result.decision.decision_id, candidate),
        ).fetchone()
        experiment_row = db.execute(
            "SELECT result_json FROM experiments WHERE experiment_id=? AND candidate_id=?",
            (experiment.experiment_id, candidate),
        ).fetchone()
    require(
        decision_row is not None
        and experiment_row is not None
        and GateDecision.model_validate_json(decision_row[0]) == result.decision
        and ExperimentResult.model_validate_json(experiment_row[0]) == experiment
        and ledger.get_generation(child.generation_id) == child
        and ledger.get_generation(parent) == result.baseline_generation
        and ledger.get_candidate(candidate) == result.candidate,
        "Missing or inconsistent retained records",
    )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", "-w", type=Path, default=Path(".evogen-demo"))
    args = parser.parse_args()
    try:
        metrics = audit_demo(args.workspace)
    except (OSError, KeyError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Demo evidence check failed: {exc}\n")
    print(json.dumps(metrics, sort_keys=True))


if __name__ == "__main__":
    main()
