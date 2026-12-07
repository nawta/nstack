# Roadmap

Each item is sized for an issue. "Done in this MVP" means the repository contains implementation and tests; it does not claim benchmark gains.

## Phase 1: routing and policy

| Title | Description | Acceptance criteria | Dependencies | Status |
| --- | --- | --- | --- | --- |
| Registry and pinned upstreams | Record host entry points and side effects. | Registry validation and upstream path test pass. | None | done in this MVP |
| Classifier and router | Select one workflow and owner per step. | Routing tests cover task types and profiles. | Registry | done in this MVP |
| Policy gates | Check conflicts, lineage and approvals. | Policy tests pass; gates state their advisory limit. | Router | done in this MVP |

## Phase 2: state and host integration

| Title | Description | Acceptance criteria | Dependencies | Status |
| --- | --- | --- | --- | --- |
| Durable task state | Store events, checkpoints and resumable status. | Concurrent append and resume tests pass. | Phase 1 | done in this MVP |
| Host adapters and installer | Render skills for Claude Code and Codex. | Install, doctor and uninstall round trip passes. | Registry | done in this MVP |
| GBrain memory contract | Recall and approve writes. | Secret scan and approval tests pass. | State | done in this MVP |

## Phase 3: research and local coordination

| Title | Description | Acceptance criteria | Dependencies | Status |
| --- | --- | --- | --- | --- |
| RStack trial ledger | Freeze evaluator, record trials and gate test use. | Mutation, discarded trial and confirmation tests pass. | State | done in this MVP |
| Reproducibility record | Capture environment and config differences. | Temp Git repo test passes. | RStack | done in this MVP |
| Parallel helpers and retro | Compute waves, manage worktrees and locks, draft retro diffs. | Synthetic and temp repo tests pass. | State and policy | done in this MVP |

## Phase 4: validation and expanded review

| Title | Description | Acceptance criteria | Dependencies | Status |
| --- | --- | --- | --- | --- |
| Controlled benchmark study | Run repeated, randomized conditions with seeded warm and cold GBrain sources. | Matched model and budget records with results. | Benchmark harness | planned |
| Statistical review | Analyze uncertainty and multiplicity without changing the frozen metric. | Tests on known synthetic datasets. | RStack | planned |
| Novelty and paper review | Check primary sources and research claims. | Review artifacts cite verifiable sources. | RStack | planned |

## Phase 5: remote execution

| Title | Description | Acceptance criteria | Dependencies | Status |
| --- | --- | --- | --- | --- |
| SSH executor | Dispatch a step with state and artifact transfer. | Integration test against an isolated remote host. | Parallel helpers | planned |
| Slurm executor | Submit and monitor budgeted research jobs. | Job lifecycle and cancellation tests on Slurm. | RStack and SSH executor | planned |
