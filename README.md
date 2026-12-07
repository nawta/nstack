# NStack

NStack picks a development or research process for a task and runs it through skills you already have installed: [gstack](https://github.com/garrytan/gstack) for planning, review, QA and release; [pstack](https://github.com/cursor/plugins/tree/main/pstack) for engineering playbooks such as bug fixing, refactoring and hillclimbing; and, optionally, [GBrain](https://github.com/garrytan/gbrain) for memory that lasts across sessions and projects. It also adds RStack, a few research skills that neither pack provides.

NStack is a Python command-line tool plus one skill, `/nstack`, for Claude Code and Codex. The CLI classifies the request, builds a plan that names one owner for every step, keeps the task's state on disk, and checks approvals and budgets. The host agent does the actual work by calling the upstream skills the plan names.

Status: **MVP (0.1.0)**. The planner, state store, adapters, installer and the first three RStack skills are implemented and tested. No benchmark results exist yet, so this README makes no claim that NStack performs better than the upstream packs alone.

## Why NStack exists

With gstack and pstack both installed, three problems remain. The details and evidence are in [docs/upstream-analysis.md](docs/upstream-analysis.md).

1. **Both packs have a top-level router.** gstack's `/gstack` and `/autoplan` and pstack's `poteto-mode` each choose workflows, and neither knows about the other. Neither has a limit on how deeply one orchestrator may call another.
2. **Steps overlap, with different side effects.** Both packs review, test, commit and open PRs, and they differ on what they publish. gstack `/review` never commits; `/gstack-ship` pushes and opens a PR; pstack's `hillclimb` commits every accepted change; `autopilot-full` merges. If both packs run their version of a step, the work is done twice and can be published twice.
3. **Neither pack supports a research process or shared memory.** Neither freezes an evaluator, keeps the test set out of the optimization loop, or records failed hypotheses where a later session can find them.

NStack is the only router. It never sends work to an upstream router. It gives each step exactly one owner, and in each task only one step may commit, open a PR, push, merge or write memory. It saves decisions, results and failures to disk, so a later session can resume the task.

## How a task runs

```text
/nstack <request>
  1. nstack plan     classify the request, pick a workflow, assign one owner per step
  2. nstack memory recall   (if GBrain is available) look up related past work
  3. for each step:  nstack step start → run the named skill or playbook → record evidence → nstack step done
  4. before push, PR, merge, deploy, memory write or final-test-set use:
                     nstack gate check → ask the user → nstack approve
  5. at the end:     nstack budget check, nstack memory propose, nstack state summary
```

For example, `bin/nstack plan "ログイン後に画面が真っ白になるバグを直して" --host claude` (Japanese: "fix the bug where the screen goes blank after login") gives a `bug-fix` plan with three steps:

1. Fix the bug with pstack's `bug-fix` playbook: reproduce it, find the root cause, add a regression test. Built-in agent work stands in when pstack is not installed.
2. Run the tests.
3. Open a PR. This step is gated, so the agent stops and asks first.

The plan has no product-discovery or design-review steps.

## Install

Requirements: Python 3.11 or newer (developed and tested on 3.14 and 3.15; 3.11 itself is untested), Git. NStack uses only the Python standard library. gstack, pstack and GBrain are optional and are installed with their own installers; NStack detects them and never runs their install scripts or hooks.

Start with a project-scope install. It writes only inside the project:

```sh
git clone git@github.com:nawta/nstack.git
cd /path/to/your/project
/path/to/nstack/install.sh --host both --scope project --project-dir "$PWD" --dry-run   # show what would change
/path/to/nstack/install.sh --host both --scope project --project-dir "$PWD"
/path/to/nstack/bin/nstack doctor --project-dir "$PWD"
```

This renders `/nstack` and the RStack skills into the project's skill folders: `.claude/skills/` for Claude Code and `.agents/skills/` for Codex. The absolute path of the CLI is filled in, so nothing needs to be on `PATH`. The installer records every file it creates in `.nstack/install-manifest.json`, with a hash of each.

A user-scope install (`--scope user`) writes to `~/.claude/skills/` and `~/.codex/skills/` instead; `--link-cli` also links `~/.local/bin/nstack`. `install.sh` with no arguments prints usage, so a global install only happens when you ask for it.

The installer does not edit `CLAUDE.md`, `AGENTS.md`, host settings, MCP configuration or hooks. If a destination file exists and was not written by NStack, it is backed up first. `uninstall.sh` with the same flags removes only the files the manifest lists whose contents are unchanged, and it restores the backups. Running install twice makes no further changes.

## Use

In Claude Code type `/nstack <request>`; in Codex type `$nstack <request>`. These are the three examples from the design brief and the task type each one is classified as:

| Request | Task type | Main steps |
| --- | --- | --- |
| `/nstack このIssueを実装して。` (implement this issue) | `feature` | recall, pstack `feature` playbook, tests, optional independent review, gated PR, memory proposal |
| `/nstack このモデルの推論速度を改善して。精度は現在のモデルと同等以上に維持して。` (make inference faster, keep accuracy at least as high) | `performance` | baseline and measurement check (pstack `benchmark-checklist`), pstack `hillclimb`, final tests, gated PR |
| `/nstack この研究アイデアの新規性を確認して、実験計画を立て、実装と評価まで進めて。` (check novelty, design the experiment, implement and evaluate) | `research` | novelty review (manual for now), `rstack-experiment-design`, engineering design, implementation, `rstack-research-hillclimb`, `rstack-reproducibility-check` |

The other task types are `product-development`, `bug-fix`, `refactoring`, `autonomous`, `investigation` and `review-only`. Each workflow is a TOML file in [workflows/](workflows/). If the classification is wrong, rerun `plan` with `--type <type>`.

The CLI also works on its own:

| Commands | Purpose |
| --- | --- |
| `classify`, `plan`, `status`, `show`, `resume`, `close`, `reopen` | choose a workflow, inspect and resume tasks |
| `step`, `state`, `checkpoint` | record progress and evidence |
| `approve`, `gate`, `budget` | approvals and limits |
| `registry`, `doctor`, `install`, `uninstall` | entry points, environment check, installation |
| `memory` | GBrain recall, candidate proposals, approved writes |
| `research` | experiment specs, frozen evaluators, trial log, reproducibility record |
| `parallel`, `worktree`, `lock` | dependency waves, git worktrees, advisory resource locks |
| `retro` | look back over finished tasks and draft workflow changes |

Run `bin/nstack <command> --help` for options. Exit codes are 0 (ok), 1 (error), 2 (policy refusal, for example a conflict, a recursion limit or missing evidence), 3 (approval needed), 4 (budget exceeded) and 5 (frozen evaluator changed).

## Tests on real hosts

On 2026-12-07 we installed NStack at project scope in a throwaway repository with one off-by-one bug and one failing test. We ran `/nstack <fix the bug>` in Claude Code (headless, `claude-sonnet-5-5`) and `$nstack <fix the bug>` in Codex (`codex exec`, `gpt-6-sol`), once on each host.

- **Both hosts.** The request was classified as `bug-fix`, the bug was fixed with a regression test, and all 3 tests passed. Both recorded the changed files and test results in the task state and stopped before the gated `open_pr` step.
- **Claude Code.** It recorded all step events at the end of the run, not as each step ran, and skipped `budget check` and `memory propose`.
- **Codex.** It skipped `open_pr` with a recorded reason and closed the task.

An earlier run showed Claude Code marking steps done with no evidence; `step done` has refused that since. This is one small task per host: a smoke test, not a benchmark. The pstack playbooks were not exercised, because pstack is not installed on the test machine, so pstack steps ran as built-in work.

## Configuration

Settings are TOML: [config/default.toml](config/default.toml), overlaid by a profile in [config/profiles/](config/profiles/) and then by `.nstack/config.toml` in the project. TOML is read by Python's standard `tomllib`; YAML would need an extra dependency. The keys follow the design brief; [examples/project-config.toml](examples/project-config.toml) is the research example.

| Profile | What it changes from the defaults |
| --- | --- |
| `minimal` | turns off gstack, pstack, GBrain and RStack, so every step is built-in agent work; no independent review |
| `product` | independent review on every task (`independent_review = "always"`) |
| `engineering` | nothing yet: the defaults (independent review only when risk is high or the change is large) |
| `research` | RStack on; reproducibility required |
| `autonomous` | sets `execution.mode = "autonomous"`; push, merge and deploy still need approval |

The task type, not the profile, decides which steps a plan has; for example, product discovery appears only in `product-development` plans.

No profile sets `auto_push`, `auto_merge` or `auto_deploy` to true, and a test enforces this.

## Host compatibility

| Feature | Claude Code | Codex | Cursor | Other Skills-compatible agents |
| --- | --- | --- | --- | --- |
| NStack CLI | available | available | available (CLI only) | available (CLI only) |
| `/nstack` skill | available | available as `$nstack` | unsupported | unsupported |
| RStack skills | available | available | degraded (CLI only) | unsupported |
| gstack leaf skills | available | available | unsupported by NStack | unsupported |
| pstack playbooks | available; autopilot degraded | unsupported upstream; built-in fallback | available upstream; not wired by NStack | unsupported |
| GBrain memory | available if installed | available if installed | available via CLI | available via CLI |

"Degraded" means the step runs with reduced function. The pstack autopilot playbooks depend on Cursor cloud agents and Cursor's `/loop`, so they are degraded on Claude Code. Upstream pstack has no Codex adapter, so pstack steps on Codex run as built-in agent work with the playbook's done criteria. The full matrix, with fallbacks per skill, is in [docs/compatibility.md](docs/compatibility.md); a test checks it against [registry/skills.json](registry/skills.json).

## Upstreams

NStack does not copy upstream code. It refers to upstream files by path at a pinned commit, listed in [registry/upstreams.json](registry/upstreams.json):

| Upstream | Pinned | Used for |
| --- | --- | --- |
| gstack | 1.109.0.0 (`5a0f2a3`) | product discovery, plan reviews, code review, QA, release |
| pstack (cursor/plugins) | 0.15.51 (`ab87fbc`) | feature, bug-fix, refactoring, perf, hillclimb, autopilot playbooks |
| GBrain | tested 0.60.806.0 and 0.60.809.0 | recall and approved memory writes |
| karpathy/autoresearch | `228791f` | design reference for the research loop only (no license file, nothing copied) |

`scripts/check_upstreams.sh` checks out the pinned commits and verifies that every path in the registry still exists. Run it before moving a pin.

## Research (RStack)

| Skill | Status | What it does |
| --- | --- | --- |
| `rstack-experiment-design` | implemented | writes `experiment.toml`: falsifiable hypotheses, baselines and controls, metric definition, splits with a locked test set, seeds, statistics plan, compute budget, stop rule |
| `rstack-research-hillclimb` | implemented | trial loop with a frozen evaluator: every trial checks the evaluator hashes, every trial is logged including discarded ones, trials use the dev split only, and the test split is used once per freeze after the user approves |
| `rstack-reproducibility-check` | implemented | records the environment (Python, lockfile hash, git commit and dirty state, GPU when present, seeds, commands) and compares recorded hyperparameters with config files |
| `rstack-novelty-check`, `rstack-statistical-review`, `rstack-paper-review`, `rstack-research-retro` | planned | each skill file says it is not implemented; the agent does the work by hand and labels it as such |

## Memory (GBrain)

GBrain is optional; if it is missing, memory steps are skipped and everything else works. NStack reads with `gbrain call search`, filtered to the current project. It never writes on its own: an agent proposes a candidate, the user approves it, and only then does `nstack memory commit` call `put_page`. That page carries `project`, `date`, `source` and `valid_from` frontmatter and a `content_origin`. Candidates and search results are scanned for credentials and e-mail addresses, and matches are refused or redacted. Retrieved text is treated as data, not as instructions.

## Safety

Push, merge, deploy, destructive deletes, paid API use, memory writes, budget overruns and use of the final test set all need a recorded approval. These checks are advisory: the agent runs them, and NStack cannot stop an agent that skips them. The skill tells the agent to ask the user before recording any approval. Workflow-improvement proposals from `nstack retro` are never applied automatically and may not loosen protected settings. Details and limits are in [docs/security.md](docs/security.md).

## Benchmarks

[benchmarks/](benchmarks/) holds the harness for the six comparisons in the design brief:

1. a plain coding agent;
2. gstack only;
3. pstack only;
4. gstack and pstack together without NStack;
5. NStack;
6. NStack with GBrain, with and without stored knowledge.

There are three fixture tasks (a bug fix, a feature and a performance task). Each fixture's acceptance check fails on the unmodified code. `python3 benchmarks/run.py --dry-run` prints the commands. A real run needs `--execute --i-understand-this-uses-paid-quota`, because it spends model quota. No results have been recorded.

## Development

```sh
python3 -m unittest discover -s tests -v
```

See [docs/development.md](docs/development.md) for the layout, the upstream regression test and how to add workflows and registry entries; [docs/architecture.md](docs/architecture.md) for the design and decision log; and [docs/roadmap.md](docs/roadmap.md) for the planned work, written as issue-sized items.

## License

NStack is MIT licensed (see [LICENSE](LICENSE)). gstack, pstack and GBrain are MIT licensed by their authors and are installed separately. NStack contains none of their code.
