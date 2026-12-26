# Roadmap

The phases follow the NStack design brief. Each row is sized to become one GitHub issue. "Done" means the repository has the implementation and tests for it as of 0.1.0 (2026-12-07) or the unreleased changes in `CHANGELOG.md`. "Partial" says what is missing. "Planned" means nothing is implemented yet.

| Phase | Done | Partial | Planned |
| --- | --- | --- | --- |
| 1. Upstream investigation | 5 | 0 | 0 |
| 2. MVP | 11 | 0 | 0 |
| 3. Memory and autonomous development | 4 | 4 | 1 |
| 4. Research factory | 4 | 0 | 3 |
| 5. Evaluation and continuous improvement | 2 | 1 | 4 |

## Phase 1: Upstream investigation

| Issue | Acceptance criteria | Status |
| --- | --- | --- |
| Inventory gstack skills, packs, hooks, installer and hosts | `docs/upstream-analysis.md` §2 with file evidence at the pinned commit | done |
| Inventory pstack skills, poteto-mode playbooks and host adapters | §3, including the absence of a Codex adapter | done |
| Inventory GBrain tools, page model, concurrency, access control and paid features | §4, checked against the live 0.60.806.0 server | done |
| Overlap matrix and one owner per responsibility | §6 and `registry/capabilities.json` | done |
| License review | §8; nothing copied from autoresearch (no license file) | done |

## Phase 2: MVP

| Issue | Acceptance criteria | Status |
| --- | --- | --- |
| Skill and capability registry pinned to upstream commits | `registry validate` passes; upstream path test passes at pinned commits | done |
| Task classifier (English and Japanese) | classifier tests for the nine task types | done |
| Workflow router with fallback | every workflow × profile × host × availability combination builds without conflicts | done |
| Conflict detection and recursion guard | tests for duplicate publishers, depth limit and concurrent child reservation | done |
| gstack adapter | host invocation strings; orchestrators refused | done |
| pstack adapter | playbook file paths on Claude Code; built-in fallback on Codex | done |
| `/nstack` skill for Claude Code and Codex | rendered by the installer; real-host smoke test on both hosts | done |
| Feature, bug-fix and product-development workflows | plan tests; bug fix has no discovery or design steps | done |
| Installer and uninstaller | dry run, idempotent reinstall, backups, rollback, hash-checked uninstall | done |
| `doctor` | reports installs, pins, GBrain reachability, degraded capabilities | done |
| Documentation | README, architecture, compatibility, security, development | done |

## Phase 3: Memory and autonomous development

| Issue | Acceptance criteria | Status |
| --- | --- | --- |
| GBrain adapter: recall, propose, approve, commit, forget | tests with a fake `gbrain`; live probe on 0.60.806.0 | done |
| Shared task state, events and checkpoints | concurrent-write and resume tests | done |
| Performance workflow with pstack hillclimb | plan tests | done |
| Autonomous workflow with pstack autopilot-stack | plan tests; never merges without approval | done |
| Budget tracking | wall-clock and experiment counts measured; others recorded | partial: GPU sampling from `nvidia-smi` and host token or cost reporting are missing |
| Parallel execution | waves, worktrees and locks exist as helpers | partial: no scheduler that launches parallel agents |
| Memory deduplication across pages | near-duplicate detection before commit | partial: only an exact-slug check |
| Live run of pstack playbooks through NStack | a real task with pstack installed on Claude Code | partial: tested only with fake pstack installs; pstack is not installed on the test machines |
| SSH and Slurm executors | dispatch a step remotely with state and artifact transfer; job submission, monitoring, cancellation | planned |

## Phase 4: Research factory

| Issue | Acceptance criteria | Status |
| --- | --- | --- |
| `rstack-experiment-design` | `experiment.toml` template, validation, freeze | done |
| `rstack-research-hillclimb` | frozen evaluator, logged trials, dev-only trials, one approved test run per freeze | done |
| `rstack-reproducibility-check` | environment record and hyperparameter comparison; unknown when nothing was checked | done |
| `rstack-statistical-review` | effect sizes, confidence intervals, multiple-comparison correction and seed variance on synthetic data with known answers | planned |
| `rstack-novelty-check` | closest prior work found from primary sources; every citation checked | planned |
| Paper review in the research workflow | `paper_review` uses the paper-writing review when it is installed and built-in review otherwise; replaces the planned `rstack-paper-review` | done |
| `rstack-research-retro` | memory candidates for confirmed and failed hypotheses | planned |

## Phase 5: Evaluation and continuous improvement

| Issue | Acceptance criteria | Status |
| --- | --- | --- |
| Benchmark harness and fixtures | six conditions; fixture acceptance checks fail on unmodified code | done |
| Workflow retro and proposals | proposals written, never applied; protected keys enforced | done |
| Benchmark study | repeated, randomized runs with the same model, task, starting commit and budget; cold and warm GBrain | planned (needs approval for paid quota) |
| Cost-aware routing | choose cheaper owners when recorded costs justify it | planned |
| Cross-project knowledge transfer | recall across projects with explicit opt-in | partial: `where` filter per project only |
| CI | test suite and upstream check on each push | planned |
| Workflow versioning | tag workflow and config sets so a run records which version it used | planned |
