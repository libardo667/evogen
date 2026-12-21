# EvoGen

EvoGen tests whether a proposed tool helps an agent across several tasks.<br>
For engineers deciding which capabilities to keep after an agent fails.<br>
With [uv](https://docs.astral.sh/uv/), run `uv run --frozen evogen demo --workspace .evogen-demo`.

When an agent fails repeatedly, would a new tool help? EvoGen traces the
failure, proposes a capability and tests an isolated implementation against
the original agent. A candidate has to work beyond the example that inspired
it. The evaluation includes variants, regressions and longer tasks.

## What changed when the agent gained a tool?

This scripted demonstration tests the selection process. A fixed reference
implementation stands in for an LLM writing the tool. The baseline succeeds
on two of seven trials. The
candidate succeeds on all seven, including the two regression cases. Total
steps rise from 8 to 23 because blocked runs previously stopped early.
These are deterministic examples, not estimates of general model quality.

```bash
uv run --frozen evogen demo --workspace .evogen-demo
uv run --frozen python -m evogen.demo.microworld.audit --workspace .evogen-demo
```

The second command reads a finished, idle workspace. It checks both arms
against the declared suite, hashes each trace, compares terminal events to
the ledger and result, recomputes aggregate metrics and checks retained
lineage against the recorded selection. Missing trials, truncated traces,
stale summaries and pending SQLite writes make the check exit nonzero.
It never grants retention. A consistently fabricated workspace could still
pass. The [project cockpit](docs/cockpit/index.html) explains the wider design.

## What exists in this repository

This is a runnable alpha, not only a scaffold. It includes:

- strict Pydantic contracts for generations, trajectories, capabilities, issues,
  specifications, candidates, experiments, and lineage decisions;
- append-only JSONL trajectories with explicit observation, affordance, binding,
  dispatch, receipt, and later-outcome events;
- a content-addressed artifact store and SQLite ledger;
- a conservative reference diagnostician that fails closed into probe work when
  the evidence is insufficient;
- environment investigation and capability specification boundaries;
- isolated Python capability candidates and adversarial static review;
- deterministic retention gates that require issue closure, structural variants,
  regression preservation, long-horizon success, and matched predictions;
- JSON-over-stdio interfaces for substituting real coding-agent roles;
- a Git worktree adapter for real subject repositories;
- strict consumption of trajectory envelopes exported by Kenshi Agent Environment (KAE); and
- a complete deterministic microworld proof.

## Run the proof

```bash
uv run --frozen --extra dev python scripts/verify.py
```

This single command installs the locked development environment, runs Ruff and
strict mypy, checks the committed schemas, runs the full test suite, reproduces
the deterministic microworld retention result in a disposable workspace, and
checks the diff for whitespace errors.

The demonstration starts with an intentionally impoverished agent. The world
supports inspecting opaque containers, but the baseline agent body exposes only
movement and acquisition of already-visible items.

The complete cycle then:

1. runs the baseline through three independent hidden-container scenarios;
2. records normalized causal trajectories;
3. diagnoses an absent `reveal_contents` effect rather than an execution error;
4. inspects the actual environment operation surface;
5. writes an evidence-backed `inspect_container` capability specification;
6. uses the [demo builder](src/evogen/demo/microworld/builder.py) to write the fixed Python plugin in an isolated workspace;
7. compiles and reviews the candidate for revealing-case shortcuts;
8. reruns baseline and candidate on one revealing case, three structural
   variants, two regressions, and one longer chain;
9. applies deterministic retention rules; and
10. records the retained generation and lineage.

Expected result:

```text
Revealing success      0% -> 100%
Variant success        0% -> 100%
Regression success   100% -> 100%
Long-horizon success   0% -> 100%
Verdict: retain
```

The workspace contains:

```text
.evogen-demo/
  artifacts/              content-addressed immutable objects
  candidates/             generated candidate source
  traces/                 raw normalized JSONL trajectories
  subjects/               baseline subject configuration
  evogen.sqlite3          generations, runs, issues, experiments, lineage
  cycle-result.json       complete typed result
  report.md               human-readable evidence report
```

## How it was built

I’m Levi Banks. I designed the split between the agent doing the work and
the evaluator deciding whether a tool helped. I set the evidence standard.
Coding agents wrote most of the implementation. I used Codex to check the
demo’s reported scores against the traces and database. The
[integration checkpoint](docs/INTEGRATION_CHECKPOINT.md) records independent
agent reviews and the objections they raised. The [project rules](AGENTS.md)
keep candidate authors out of the acceptance decision. Run
`uv run --frozen --extra dev python scripts/verify.py` to repeat the checks.

## The two planes

```text
runtime plane

world -> observation -> affordances -> decision -> binding -> execution
      -> later causal evidence -> continuity -> next observation
```

```text
evolution plane

trajectories -> diagnosis -> investigation/probe -> capability specification
             -> isolated implementation -> review/evaluation
             -> retain | revise | reject -> next generation
```

The executor does not rewrite itself casually during a run. Candidate changes
are produced outside the runtime plane, evaluated against the unchanged parent,
and promoted only through lineage gates.

## What the reference demo does not prove

The offline demo uses deterministic role implementations so the orchestration,
evidence contracts, code-generation boundary, and retention logic can be tested
without API credentials. It does **not** prove that a general model can yet infer
arbitrary missing capabilities from arbitrary environments.

For open-ended use, replace one or more reference roles with
`JsonStdioRoleBackend`, or implement the protocols in `evogen.adapters`. The
external process receives one typed role packet and must return one typed JSON
result. Candidate deployment authority remains separate from agent authorship.

## Integrating a subject

Inspect installed subjects without loading them, or run the subject-neutral
API 1.1 conformance kit in disposable scratch storage. An explicit doctor
workspace must be a brand-new path; existing paths, symlinks, repositories,
and protected locations are refused:

```bash
evogen subject list
evogen subject doctor microworld
evogen subject doctor microworld --json
```

The doctor checks authority manifests, deterministic capabilities, trajectory
and scenario isolation, candidate workspace safety, evaluation symmetry, and
direct retained-generation materialization. Subject doctor output is
additional evidence only and cannot certify generic checks.

A practical first integration uses observer mode:

1. have the subject export exact normalized trajectory events from its own typed authorities;
2. publish a generation and capability manifest;
3. expose scenario execution through `SubjectRunner`;
4. expose environment/source investigation through `EnvironmentInvestigator`;
5. create candidates through a project-specific builder or Git worktree; and
6. evaluate them through `ExperimentEvaluator`.

See [docs/contracts.md](docs/contracts.md) and
[docs/kenshi-integration.md](docs/kenshi-integration.md).

## Project status

The codebase completes one honest deterministic end-to-end prototype and
supplies extension boundaries for external roles. It does not yet prove a real
game integration or model-generated diagnosis. Its local cycle is resumable at
completed persisted stage boundaries, with typed receipts and content-addressed
outputs; arbitrary instruction-level crash recovery is not claimed.

For a human-readable view of what is closed, what is next, what can run, and
which claims remain withheld, open the offline
[project evidence cockpit](docs/cockpit/index.html). It is deterministically
rebuilt from the checked-in plan, checkpoint, and reviewed capability narrative:

```bash
python scripts/build_project_cockpit.py
python scripts/build_project_cockpit.py --check
```

The current repository authority and next unstarted bounded goal are recorded
in [docs/INTEGRATION_CHECKPOINT.md](docs/INTEGRATION_CHECKPOINT.md).
The cross-repository delegation and evidence handoff protocol is recorded in
[docs/SEQUENCED_SUBAGENT_EXECUTION_PLAN.md](docs/SEQUENCED_SUBAGENT_EXECUTION_PLAN.md).
