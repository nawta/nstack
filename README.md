# NStack

NStack picks a development or research process for a task and runs it through skills you already have installed: [gstack](https://github.com/garrytan/gstack) for planning, review, QA and release; [pstack](https://github.com/cursor/plugins/tree/main/pstack) for engineering playbooks such as bug fixing, refactoring and hillclimbing; and, optionally, [GBrain](https://github.com/garrytan/gbrain) for memory that lasts across sessions and projects. For papers it routes to WStack, a set of four separately installed writing skills. It also adds RStack, a few research skills that none of these packs provide.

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

Requirements: Python 3.11 or newer (tests pass on 3.11, 3.14 and 3.15), Git. NStack uses only the Python standard library. gstack, pstack, GBrain and the writing skills are optional and are installed with their own installers; NStack detects them and never runs their install scripts or hooks.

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

The other task types are `product-development`, `bug-fix`, `refactoring`, `autonomous`, `investigation` and `review-only`, plus the five writing types under [Paper writing](#paper-writing-wstack). Each workflow is a TOML file in [workflows/](workflows/). If the classification is wrong, rerun `plan` with `--type <type>`.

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
| `minimal` | turns off gstack, pstack, GBrain, RStack and WStack, so every step is built-in agent work; no independent review |
| `product` | independent review on every task (`independent_review = "always"`) |
| `engineering` | nothing yet: the defaults (independent review only when risk is high or the change is large) |
| `research` | RStack on; reproducibility required |
| `autonomous` | sets `execution.mode = "autonomous"`; push, merge and deploy still need approval |

The task type, not the profile, decides which steps a plan has; for example, product discovery appears only in `product-development` plans.

To turn off one provider, add its table to `.nstack/config.toml`, for example `[providers.wstack]` with `enabled = false`. Its steps then go to another provider or to the built-in agent.

No profile sets `auto_push`, `auto_merge` or `auto_deploy` to true, and a test enforces this.

## Host compatibility

| Feature | Claude Code | Codex | Cursor | Other Skills-compatible agents |
| --- | --- | --- | --- | --- |
| NStack CLI | available | available | available (CLI only) | available (CLI only) |
| `/nstack` skill | available | available as `$nstack` | unsupported | unsupported |
| RStack skills | available | available | degraded (CLI only) | unsupported |
| gstack leaf skills | available | available | unsupported by NStack | unsupported |
| pstack playbooks | available; autopilot degraded | unsupported upstream; built-in fallback | available upstream; not wired by NStack | unsupported |
| paper-writing (WStack) | available | available | unsupported upstream; built-in fallback | unsupported |
| yomiyasu (WStack) | available | available | degraded: listed by its upstream and untested there; plans through the CLI only | unsupported |
| humanizer (WStack) | available | available | available upstream; plans through the CLI only | unsupported |
| humanizer_academic (WStack) | available | unsupported upstream; another writing skill or built-in fallback | unsupported upstream; another writing skill or built-in fallback | unsupported |
| GBrain memory | available if installed | available if installed | available via CLI | available via CLI |

"Degraded" means the step runs with reduced function. The pstack autopilot playbooks depend on Cursor cloud agents and Cursor's `/loop`, so they are degraded on Claude Code. Upstream pstack has no Codex adapter, so pstack steps on Codex run as built-in agent work with the playbook's done criteria. The full matrix, with fallbacks per skill, is in [docs/compatibility.md](docs/compatibility.md); a test checks it against [registry/skills.json](registry/skills.json).

## Upstreams

NStack does not copy upstream code. It refers to upstream files by path at a pinned commit, listed in [registry/upstreams.json](registry/upstreams.json):

| Upstream | Pinned | Used for |
| --- | --- | --- |
| gstack | 1.109.0.0 (`5a0f2a3`) | product discovery, plan reviews, code review, QA, release |
| pstack (cursor/plugins) | 0.15.51 (`ab87fbc`) | feature, bug-fix, refactoring, perf, hillclimb, autopilot playbooks |
| GBrain | tested 0.60.806.0 and 0.60.809.0 | recall and approved memory writes |
| [paper-writing](https://github.com/nawta/paper-writing-skill) | `de7e5d3` | paper drafting, figures, review, revision and paper checks (no license file, nothing copied) |
| [yomiyasu](https://github.com/nanaism/yomiyasu) | 3.6.1 (`c39bffb`) | Japanese prose polishing |
| [humanizer](https://github.com/blader/humanizer) | 5.0.2 (`772ddef`) | English prose polishing |
| [humanizer_academic](https://github.com/matsuikentaro1/humanizer_academic) | 3.2.0 (`f912c18`) | English prose polishing for papers |
| karpathy/autoresearch | `228791f` | design reference for the research loop only (no license file, nothing copied) |

`scripts/check_upstreams.sh` checks out the pinned commits and verifies that every path in the registry still exists. Run it before moving a pin.

## Research (RStack)

| Skill | Status | What it does |
| --- | --- | --- |
| `rstack-experiment-design` | implemented | writes `experiment.toml`: falsifiable hypotheses, baselines and controls, metric definition, splits with a locked test set, seeds, statistics plan, compute budget, stop rule |
| `rstack-research-hillclimb` | implemented | trial loop with a frozen evaluator: every trial checks the evaluator hashes, every trial is logged including discarded ones, trials use the dev split only, and the test split is used once per freeze after the user approves |
| `rstack-reproducibility-check` | implemented | records the environment (Python, lockfile hash, git commit and dirty state, GPU when present, seeds, commands) and compares recorded hyperparameters with config files |
| `rstack-novelty-check`, `rstack-statistical-review`, `rstack-research-retro` | planned | each skill file says it is not implemented; the agent does the work by hand and labels it as such |

A research request that mentions a paper also gets a `paper_review` step. The paper-writing review owns it when that skill is installed, and built-in review owns it otherwise.

## Paper writing (WStack)

WStack is the name for four writing skills that NStack can route to: paper-writing, yomiyasu, humanizer and humanizer_academic. NStack does not install, copy or run them. The host agent calls the skill or script that a step names.

| Example request | Task type | Steps |
| --- | --- | --- |
| `/nstack この論文のイントロを推敲して` (revise the introduction of this paper) | `paper-draft` | field rubric, claim-to-evidence table, draft, LaTeX preflight |
| `/nstack Design the teaser figure for my CHI paper` | `paper-figures` | field rubric, figure design, figure audit |
| `/nstack review my CHI draft before submission` | `paper-review` | field rubric, claim-to-evidence table, LaTeX preflight, layout comparison with award papers, figure audit, prioritized review |
| `/nstack 査読コメントに対応して論文を修正して` (answer the reviews and revise the paper) | `paper-revision` | concern table, manuscript changes, LaTeX preflight, reply |
| `/nstack Polish the English in my paper` | `prose-polish` | one polishing step |

A `paper-draft` plan also has the figure audit and the layout comparison, unless every part that the request names is a section or a paragraph and it mentions no figure. "Write the abstract and the introduction of my paper" names two sections, so it gets neither.

**What a plan may edit.** A step edits files only when a clause of the request asks for a change. A question or a check gets a report, as in "Are the tables in my paper readable?". A request for ideas gets a proposal, as in "Suggest a shorter title for my paper". The `design` and `revise` steps are in a plan only when the request asks to change a figure or the manuscript. Drafting or checking a reply to reviewers has only the concern table and the reply. A request that asks only for the concerns has no reply step.

If the request rules out edits, as in "Do not edit the paper" or "ファイルは変更しないで", or wants the text in the reply, as in "print it here", the steps that would edit report the proposed text. A limit such as "do not change the numbers" keeps the edit, and every step quotes the limit. When NStack cannot tell a ban from a limit, it treats the clause as a ban.

NStack reads requests with word lists and grammar rules, not with a model, and it can miss an unusual wording. The skill therefore tells the host agent to compare the plan with your request and to run `nstack plan` again with `--no-edit`, `--without <skill>` or `--type <type>` when they disagree. The first two flags only add restrictions.

The `side_effects` list of a step covers edits of your files and text sent to a paid model. It does not list what a skill does outside your files. The paper-writing modes can fetch public writing guides and keep them in `~/.cache/paper-writing`, also in a plan that edits nothing. `nstack registry show <owner>` lists these permissions as `network_read`, `writes_cache` and `runs_bundled_script`.

Each writing step has done criteria that a reviewer can check, and they are the same for the skill and for its fallback.

Every figure step includes a teaser check. From the teaser figure, a reader can say what the work is and how it works. Why it matters is there too, unless the motivation is already evident for that kind of work.

**English or Japanese.** NStack uses what the request says about the text, such as "論文の英語" or "this Japanese paragraph". The language of the answer, as in "explain the edits in English" or "説明は日本語で", does not count. NStack treats an English request that names no language as a request about English text. A Japanese request about a paper leaves the question open when it names no language, because the paper may be in English. The step then goes to paper-writing, which handles both languages, or to the built-in agent. A Japanese request about other prose, such as "ブログ記事を推敲して", means Japanese text.

**Choice of polishing skill.** A skill that the request names goes first. A skill that it refuses, as in "without yomiyasu" or "yomiyasuは使わないで", owns no step. "Do not use any skills" or "スキルは使わないで" gives every step to the built-in agent. Otherwise, English papers go to humanizer_academic, then to paper-writing, then to humanizer. Other English text goes to humanizer. humanizer_academic is written for medical papers, so the step tells it to keep the terms of the paper's field. It can hand text to another model, so its step has the `paid_api` gate and waits for your approval. If you do not want that, add "without humanizer_academic" to the request.

**yomiyasu** runs only when the request names it, or when one clause asks both for Japanese polishing and for a skill. "Polish this Japanese text. Use a skill to count the characters." does not ask for it. That is the rule of its upstream. For any other Japanese request, the step uses another owner and says how to ask for yomiyasu.

**Missing skills.** The `missing_skills` list of a plan names each skill that was wanted, the steps that wanted it, and the install command from the README of that skill. A copy counts only if it has every file that the step needs and its `SKILL.md` has the name of the skill. A copy that lacks a file is listed too, with its `missing_files`. `nstack doctor` shows the same commands for each host. It also shows the path of every copy it found, and whether the version or commit of the copy matches the pin.

[examples/walkthrough-writing.md](examples/walkthrough-writing.md) shows the output of `doctor` and `plan` for these cases.

**Layout comparison** needs PyMuPDF. If the Python that runs NStack cannot find it, the step is `degraded` and its `reason` says so. `nstack doctor` then lists `layout_comparison` as degraded.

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

NStack is MIT licensed (see [LICENSE](LICENSE)). gstack, pstack, GBrain, yomiyasu, humanizer and humanizer_academic are MIT licensed by their authors. The paper-writing repository has no license file at the pinned commit. All of them are installed separately, and NStack contains none of their code.
