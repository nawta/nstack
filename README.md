# NStack

NStack picks a development or research process for a task and runs it through skills you already have installed: [gstack](https://github.com/garrytan/gstack) for planning, review, QA and release; [pstack](https://github.com/cursor/plugins/tree/main/pstack) for engineering playbooks such as bug fixing, refactoring and hillclimbing; and, optionally, [GBrain](https://github.com/garrytan/gbrain) for memory that lasts across sessions and projects. For papers it routes to WStack, a set of five separately installed skills for the text and the figures of a paper. For a Kaggle competition it routes to KStack, four separately installed skills that collect what is public about it. It also adds RStack, a few research skills that none of these packs provide.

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
                     (for writing, the agent first states what the request allows)
  2. nstack memory recall   (if GBrain is available) look up related past work
  3. for each step:  nstack step start → run the named skill or playbook → record evidence → nstack step done
  4. before push, PR, merge, deploy, memory write or final-test-set use:
                     nstack gate check → ask the user → nstack approve → nstack gate check
  5. at the end:     nstack budget check, nstack memory propose, nstack state summary
```

For example, `bin/nstack plan "ログイン後に画面が真っ白になるバグを直して" --host claude` (Japanese: "fix the bug where the screen goes blank after login") gives a `bug-fix` plan with three steps:

1. Fix the bug with pstack's `bug-fix` playbook: reproduce it, find the root cause, add a regression test. Built-in agent work stands in when pstack is not installed.
2. Run the tests.
3. Open a PR. This step is gated, so the agent stops and asks first.

The plan has no product-discovery or design-review steps.

## Install

Requirements: Python 3.11 or newer (tests pass on 3.11, 3.14 and 3.15), Git. When `python3` is older, NStack runs with the newest `python3.11` or later that it finds on `PATH`. NStack uses only the Python standard library. gstack, pstack, GBrain, the writing skills and the Kaggle skills are optional and are installed with their own installers; NStack detects them and never runs their install scripts or hooks.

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

The other task types are `product-development`, `bug-fix`, `refactoring`, `autonomous`, `investigation`, `review-only` and `kaggle-survey`, which [Kaggle competitions](#kaggle-competitions-kstack) describes, plus the seven writing types under [Paper writing](#paper-writing-wstack). Each workflow is a TOML file in [workflows/](workflows/). If the classification is wrong, rerun `plan` with `--type <type>`. The classifier never chooses a writing type or `kaggle-survey`. Only `--type` reaches them.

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

Run `bin/nstack <command> --help` for options. Exit codes are 0 (ok), 1 (error, for example a reading that cannot be used), 2 (policy refusal, for example a conflict, a recursion limit, missing evidence, a replaced task or a write to a protected field), 3 (approval needed), 4 (budget exceeded) and 5 (frozen evaluator changed).

## Tests on real hosts

On 2026-12-07 we installed NStack at project scope in a throwaway repository with one off-by-one bug and one failing test. We ran `/nstack <fix the bug>` in Claude Code (headless, `claude-sonnet-5-5`) and `$nstack <fix the bug>` in Codex (`codex exec`, `gpt-6-sol`), once on each host.

- **Both hosts.** The request was classified as `bug-fix`, the bug was fixed with a regression test, and all 3 tests passed. Both recorded the changed files and test results in the task state and stopped before the gated `open_pr` step.
- **Claude Code.** It recorded all step events at the end of the run, not as each step ran, and skipped `budget check` and `memory propose`.
- **Codex.** It skipped `open_pr` with a recorded reason and closed the task.

On 2026-12-27 we installed NStack and the paper-writing skill at project scope in a throwaway repository with one short LaTeX paper. No other writing skill was installed. We ran three requests in Japanese, once on each host: Claude Code (headless, `opus`) and Codex (`codex exec`, `gpt-6.3-astra`).

- **Polish the introduction and fix inflated wording, without changing the claims.** Both hosts chose `prose-polish` and stated `"text": "edit"`, with the user's sentence about the claims as a limit. The paper-writing write mode owned the step. Both changed the two paragraphs of the introduction and nothing else, and recorded the file.
- **Polish the abstract, change no file, show a proposal only.** Both chose `prose-polish` and stated `"text": "propose"`, with the user's sentence as a limit and `text` under `ruled_out`. Neither changed a file, and both returned the proposed abstract. Codex saved its task under a temporary state root and closed the step there.
- **Check whether Figure 1 shows what, how and why.** Both chose `paper-figures` and stated `"figures": "audit"`. Neither changed a file. Both reported that the placeholder figure shows none of the three.

No reading was refused in these six runs, and no run needed a second try at the form. On the test machine `python3` in a login shell is 3.9, so the first call of each Codex run stopped with the message that nstack needs Python 3.11 or later, and Codex went on with a newer Python. Six runs on one paper show that two hosts can follow the procedure. They do not show how often a host misreads a request. The six runs were repeated after the form gained its last fields (`polish`, `layout`, `ruled_out`, and the values `rebuild` and `feedback`), and they ended the same way. They took place before the plans had the polish mode, the questions step and the step that draws a plot. The stages, the study plan, the rounds that improve a draft, the packet, the panel and the offer of it came later too. No real host has run any of these yet.

An earlier run showed Claude Code marking steps done with no evidence; `step done` has refused that since. This is one small task per host: a smoke test, not a benchmark. The pstack playbooks were not exercised, because pstack is not installed on the test machine, so pstack steps ran as built-in work.

## Configuration

Settings are TOML: [config/default.toml](config/default.toml), overlaid by a profile in [config/profiles/](config/profiles/) and then by `.nstack/config.toml` in the project. TOML is read by Python's standard `tomllib`; YAML would need an extra dependency. The keys follow the design brief; [examples/project-config.toml](examples/project-config.toml) is the research example.

| Profile | What it changes from the defaults |
| --- | --- |
| `minimal` | turns off gstack, pstack, GBrain, RStack, WStack and KStack, so every step is built-in agent work; no independent review |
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
| figures4papers (WStack) | available | available | available upstream; plans through the CLI only | unsupported |
| the four Kaggle skills (KStack) | available | unsupported upstream; built-in fallback | unsupported upstream; built-in fallback | unsupported |
| GBrain memory | available if installed | available if installed | available via CLI | available via CLI |

"Degraded" means the step runs with reduced function. The pstack autopilot playbooks depend on Cursor cloud agents and Cursor's `/loop`, so they are degraded on Claude Code. Upstream pstack has no Codex adapter, so pstack steps on Codex run as built-in agent work with the playbook's done criteria. The full matrix, with fallbacks per skill, is in [docs/compatibility.md](docs/compatibility.md); a test checks it against [registry/skills.json](registry/skills.json).

## Upstreams

NStack does not copy upstream code. It refers to upstream files by path at a pinned commit, listed in [registry/upstreams.json](registry/upstreams.json):

| Upstream | Pinned | Used for |
| --- | --- | --- |
| gstack | 1.109.0.0 (`5a0f2a3`) | product discovery, plan reviews, code review, QA, release |
| pstack (cursor/plugins) | 0.15.51 (`ab87fbc`) | feature, bug-fix, refactoring, perf, hillclimb, autopilot playbooks |
| GBrain | tested 0.60.806.0 and 0.60.809.0 | recall and approved memory writes |
| [paper-writing](https://github.com/nawta/paper-writing-skill) | `d0767ad` | study plans, paper drafting, polishing, improvement in rounds, figures, review, revision, paper checks and reviews by other models (no license file, nothing copied) |
| [yomiyasu](https://github.com/nanaism/yomiyasu) | 3.6.1 (`c39bffb`) | Japanese prose polishing |
| [humanizer](https://github.com/blader/humanizer) | 5.0.2 (`772ddef`) | English prose polishing |
| [humanizer_academic](https://github.com/matsuikentaro1/humanizer_academic) | 3.2.0 (`f912c18`) | English prose polishing for papers |
| [figures4papers](https://github.com/ChenLiu-1996/figures4papers) | `daa2833` | drawing the plots of a paper (CC BY-NC 4.0, nothing copied) |
| [kaggle-discussion-sync](https://github.com/nawta/Kaggle_Discussion_MCP) | `9e187ad` | the discussions of a Kaggle competition (no license file, nothing copied) |
| [kaggle-writeup-fetch](https://github.com/nawta/Kaggle_WriteUp_SKILL) | `f9061e4` | its write-ups (no license file, nothing copied) |
| [kaggle-model-sync](https://github.com/nawta/Kaggle_Models_SKILL) | `bbba416` | the models and datasets attached to its public notebooks (no license file, nothing copied) |
| [kaggle-model-leak-scan](https://github.com/nawta/Kaggle_LeakScan_SKILL) | `7031740` | models that others published for it (no license file, nothing copied) |
| karpathy/autoresearch | `228791f` | design reference for the research loop only (no license file, nothing copied) |

The pinned commit of paper-writing is on its default branch, so a new clone has every file that the plans need. An older clone can lack some of them, and a plan then lists them as missing. A clone that has them all is used as it is, also when its pages are older than the pin, and only `nstack doctor` says so, with `"matches_pin": false`. Update the clone that the installer linked.

`scripts/check_upstreams.sh` checks out the pinned commits and verifies that every path in the registry still exists. Run it before moving a pin.

## Research (RStack)

| Skill | Status | What it does |
| --- | --- | --- |
| `rstack-experiment-design` | implemented | writes `experiment.toml`: falsifiable hypotheses, baselines and controls, metric definition, splits with a locked test set, seeds, statistics plan, compute budget, stop rule |
| `rstack-research-hillclimb` | implemented | trial loop with a frozen evaluator: every trial checks the evaluator hashes, every trial is logged including discarded ones, trials use the dev split only, and the test split is used once per freeze after the user approves |
| `rstack-reproducibility-check` | implemented | records the environment (Python, lockfile hash, git commit and dirty state, GPU when present, seeds, commands) and compares recorded hyperparameters with config files |
| `rstack-novelty-check`, `rstack-statistical-review`, `rstack-paper-review`, `rstack-research-retro` | planned | each skill file says it is not implemented; the agent does the work by hand and labels it as such |

A research request that mentions a paper also gets a `paper_review` step, which built-in review does by hand. For a review of the manuscript with the paper-writing skill, ask for a `paper-review` plan.

## Paper writing (WStack)

WStack is the name for five skills that NStack can route to. NStack does not install, copy or run them. The host agent calls the skill or script that a step names.

| Skill | What it does in a plan | Licence |
| --- | --- | --- |
| paper-writing | plans a study, drafts, polishes, improves, reviews and revises a paper, designs its figures, runs the checks, and asks other models for a review | no license file |
| figures4papers (its skill is `scientific-figure-making`) | draws the plots with matplotlib | CC BY-NC 4.0, which allows no commercial use |
| yomiyasu | polishes Japanese prose, on request | MIT |
| humanizer | polishes English prose | MIT |
| humanizer_academic | polishes the English of a paper, on request | MIT |

| Example request | Task type | Steps |
| --- | --- | --- |
| `/nstack 字幕の実験の計画を立てて` (plan the captioning experiment) | `paper-plan` | field rubric, study plan |
| `/nstack この論文のイントロを書いて` (write the introduction of this paper) | `paper-draft` | field rubric, claim-to-evidence table, draft, question check, LaTeX preflight |
| `/nstack Redraw the plot in Figure 3 of my CHI paper` | `paper-figures` | field rubric, figure design, drawing, figure audit |
| `/nstack review my CHI draft before submission` | `paper-review` | field rubric, claim-to-evidence table, question check, LaTeX preflight, layout comparison with award papers, figure audit, packet for a look at anonymity, prioritized review |
| `/nstack 査読コメントに対応して論文を修正し、回答も書いて` (revise the paper for the reviews and write the reply) | `paper-revision` | field rubric, concern table, manuscript changes, LaTeX preflight, reply |
| `/nstack この論文をブラッシュアップして` (brush up this paper) | `prose-polish` | field rubric, one polishing step |
| `/nstack Make my draft in main.tex read less like a model wrote it` | `prose-polish` | field rubric, one step that changes only the wording |
| `/nstack validate my draft and improve it` | `paper-improve` | field rubric, question check, record of the checks, up to three rounds of improvement |

**Who reads the request.** NStack does not decide from the text of a request what a writing plan may do. The host agent reads your request, chooses the writing type and states its reading as JSON:

```sh
nstack plan "この論文のイントロを書いて。主張は変えないで。" --type paper-draft --reading '{
  "target": "the introduction of main.tex", "text": "edit", "polish": "none", "figures": "none", "layout": "no",
  "language": "ja", "stage": "draft", "skills": {"use": [], "refuse": []}, "limits": ["主張は変えないで"], "ruled_out": [], "not_limits": []
}'
```

`nstack plan "<request>" --type <type>` without `--reading` prints the form for a type. Without `--type`, a request gets one of nine types, which are neither for writing nor for a Kaggle survey. If it has a word such as "manuscript" or "推敲", or a phrase such as "read less like a model wrote it", the output also has a `writing_hint` with the writing types to consider. The hint changes nothing in the plan. The plans of these nine types and of `kaggle-survey` do not take a reading, so they do not check what a request rules out.

**What NStack checks in a reading.**

- Every field of the type is there, and no other. A missing field is an error, never a permission.
- `skills.use` and `skills.refuse` have known names and share none.
- No field allows an edit that `ruled_out` names. `ruled_out` lists the edits that a limit rules out, in the agent's own judgement.
- Each entry of `limits` and `not_limits` is in the request character for character, and no sentence is in both.
- Each sentence with a negation, a condition, an amount, a delay, a need for approval or a word such as "only" or "だけ" is covered by `limits` or listed in `not_limits`. Otherwise the error quotes the sentence. The check knows English and Japanese words, and it can miss a restriction that uses none of them.

**What a plan may edit.** Each kind of edit has a field of its own in the reading, and one field never allows another kind.

| Type | Field | Value that allows edits | Step that then edits |
| --- | --- | --- | --- |
| `paper-draft` | `text` | `edit` | `draft` |
| `paper-draft` | `polish` | `edit`, `plain`, `rebuild` | `polish` |
| `paper-improve` | `text` | `edit` | `improve` |
| `paper-plan` | `text` | `edit` | `plan`, and only the file that the target names |
| `paper-draft`, `paper-revision` | `figures` | `design` | `figure_design`, `figure_drawing` |
| `paper-figures` | `figures` | `design` | `design`, `draw` |
| `paper-revision` | `manuscript` | `revise` | `revise` |
| `prose-polish` | `text` | `edit`, `plain`, `rebuild` | `polish` |

With `propose`, the step reports the proposed text and changes no file. With any other value, the step is not in the plan. A `paper-review` plan has no step that edits. Every step quotes the target, the limits, and the paragraphs of your request that the limits come from.

These values and fields add a step that only reports:

- `feedback`, for `polish` or for the `text` of `prose-polish`, says which passages to change and why, and gives no new text.
- `layout` compares the page layout with award papers, and `compare` compares the writing with other papers. A review can have either one, both or none. In `paper-improve`, the layout comparison is a part of the record.
- `figures` adds a figure audit unless it is `none`.
- `panel` lists the reviewers that get the paper, from `claude`, `codex` and `gemini`. `[]` names nobody, and nothing is sent. The part on reviews by other models below says when.
- `reply` is `draft`, `check`, `rewrite` or `none`. Each of the first three has its own done criteria. A reply to reviewers is never written to a file.

**The stage of the work.** paper-writing has a checklist for each of three stages: `plan` before data are collected, `draft` while the text is written, and `submit` before the paper goes to its venue. The field `stage` of the reading names one. The usual stage of a type is the last value in the form: `plan` for a study plan, `submit` for a review, and `draft` for the rest. The rubric step prints the criteria of the field together with the checklist of that stage. A text that is no paper has no rubric step.

**Planning a study.** A `paper-plan` plan needs no manuscript. One step maps each research question to a comparison, its controls, its analysis and what each outcome would mean, by the checklist and the statistics policy of paper-writing. It runs no experiment. The plan is in the answer, unless the reading says `"text": "edit"` and the target names a file for it.

**Improving a draft in rounds.** `prose-polish` goes over a text once. `paper-improve` measures the draft first. The record step runs `validate.py` of paper-writing, which puts the source check, the outline, the wording, the open questions and the open concerns into one record. If the reading names reviewers, they read the draft before that, and the record holds their status and their scores. The rounds then choose what to work on, change the text where your request covers it, and measure again with the record before them as the baseline. They stop after the third at the latest. A check that could not read the whole draft, for example because an included file is missing, says nothing about it and is not compared. The agent keeps the records, the question sheet and the concern sheet outside the folder of the paper. A count in a record is not a score. If the reading allows no edit, the rounds work on a copy outside that folder, and the plan changes no file of the paper.

**Changing a draft that you have read.** The modes of paper-writing that polish, improve, revise or rewrite a draft, or change its wording alone, take a copy of its text files before the first edit, which the skill calls a reading. The agent then hands you every change with its number, its reason and a word on whether the meaning stayed, so you do not have to read the whole paper again, and you can have a change taken back by its number. The check of the skill does not pass a change without a reason, or one that is called unchanged although a number, a citation or the last hedge on a claim went. The readings hold the text of your paper. The agent keeps them outside the folder of the paper, and nothing is sent. If another skill or the built-in agent owns the step, it works without this record.

Once you have read the draft, the skill leaves its text as it stands, with four exceptions: what you asked for in this round, an error in the places that you allowed, an answer to a reviewer's point that you decided to answer, and what follows from such a change. Anything else that the agent finds comes back as a proposal. An error in another place comes back with what is right.

**Your main claim.** paper-writing wants the main claim of a paper as one plain sentence, and its scope said exactly in the experiments and the Discussion. A revision does not answer a reviewer's point on the claim by narrowing it. It gives stronger grounds, such as a reanalysis, a control or an exact scope, and the claim, the thesis and the order of the argument stay, unless you ask to change them. Without such a request the claim changes in the draft in two cases, and the list of changes marks each such change for you to decide on. A hedge that only shows caution can go if the results carry the claim without it and the draft says its scope. A claim that the results contradict, that states outright what nobody measured, or that states a cause outright where only an association was shown gives way to the shortest one that the results carry. If you say that the claims must not change, both are proposals. The done criteria of the steps say this whoever owns them.

**Results that are smaller in another setting.** A model that drafts a paper tends to tell the study in the order in which it ran and to end on what did not work, such as a gain that mostly disappears with a larger model. The done criteria of the steps that write, polish, improve, revise and review a paper say how to tell such a result, whoever owns the step. A new draft states it once as the condition where the gain holds and where it is smaller, with both numbers and not as a failure, and its abstract and conclusion do not end on it. It starts the problem from a constraint, such as a model that fits on the device or no network, only where your request or your material names the constraint and its reason, and otherwise asks you. A polishing step or a round of improvement replaces a word that tells a result as a let-down, such as "unfortunately" or 「残念ながら」, with the condition and its number, and a revision keeps its thesis, so a new problem setting is a proposal there. Every result inside the claimed scope stays, the boundary stays with its numbers, and no sentence tells an order of the work that did not happen. A review names such a result as a finding on presentation, and not as a weakness of the result.

**Drawing a plot.** The design step decides what a figure shows, and it changes tables, captions and diagrams. If the reading says `"figures": "design"`, a second step then draws the plots, and the audit inspects the result. figures4papers owns the drawing step whenever it is installed, also if you do not name it. If it is missing, the figures mode of paper-writing draws with plain matplotlib, and the plan says so and gives the install command. With figures4papers in `skills.refuse`, the same mode draws, and the invocation of every step rules the skill out. The drawing step writes a plot script and image files, and it runs that script on your machine. The licence of figures4papers is CC BY-NC 4.0, so the step tells the agent to copy none of its code into a project that the licence does not fit.

**The question check.** paper-writing has a list of sixty questions that a paper answers. A review, a new draft and a draft that is improved in rounds each get a step that says where the text answers each question, with a quote that the skill's script looks up. The step reports the open questions that the paper needs, and it changes no file of the paper. The agent keeps the sheet outside the folder of the paper. The review takes its findings from there, and the polishing and the rounds start from them.

**The concern sheet.** paper-writing has a list of the kinds of concern that reviewers raise, such as a missing comparison or a claim that goes beyond its evidence. The list is in the order of a count: how much more often the meta-review of a rejected ICLR paper names the concern as open than the meta-review of an accepted one. A full review, a panel, the record of `paper-improve` and the concern table of a revision fill in a sheet that says which of them your draft leaves open. If a reviewer raised a concern and the agent has the review, the row quotes it, and the skill's script looks the quote up. The order says what to read first and forecasts no decision. The agent keeps the sheet outside the folder of the paper.

**What accepted papers name.** paper-writing also has a database of the terms in the titles of accepted papers, by venue and year. The review, the write mode and the rounds can look there for the recent work that your paper has to be set against. The database is a file of the installed copy, so it is as recent as that copy, and a look into it sends nothing.

**Reviews by other models.** A reviewer may hand your paper to an AI. The panel lets you read such reviews first. It gives your paper, and nothing else, to the command lines of the reviewers that you name, from Claude, Codex and Gemini. They send it to their services. Each reviewer gets it twice, once with a review form and once with the single line that a reviewer in a hurry types, unless you take one of the two. Of a PDF they get pictures of its pages. Of a Markdown or text draft that has no PDF they get the whole file, so they read its comments too.

- **Only with your word.** The panel is in a `paper-review` or `paper-improve` plan only when the reading names a reviewer, as in `"panel": ["claude", "codex"]`. The agent may name one only if you are an author of the paper, and asked for these reviews and named this reviewer or said yes to an offer that named it. If you asked for reviews and named nobody, the agent asks you who gets the paper. Naming the paper-writing skill does not ask for them. Every other type refuses a reading with a panel and says why.
- **Offered once, for a review.** If you ask for a review of your own paper and say nothing about reviews by other models, the agent asks you once, before it states its reading, whether you also want the panel. The question says what the panel is, which reviewers can get the paper and which services are behind them, that each gets it twice and that you can take one of the two, and that every co-author has to agree and no employer, sponsor, data agreement or venue may forbid it. After a no, without an answer, or in a run without a person to ask, the reading has `"panel": []` and nothing is sent. The agent does not ask if your request already says yes or no, if someone gave you the paper to review, if you ruled out sending the paper or using paper-writing, if you work offline, if the request is narrow, such as a check of the citations, or if you already answered for this version. It does not ask either if the skill or the command line of every reviewer is missing. No step of a plan asks again, and no other type makes the offer. A review says so when no panel read the paper.
- **Only after your approval.** The step has the `paid_api` gate, also when the skill is missing and the built-in agent owns the step. The agent names the services and the two prompts when it asks you. It also has to ask whether every co-author agrees that this version goes to them, and whether an employer, a sponsor, a data agreement or the venue forbids it. Your yes covers the services, the version and the prompts that the question named, each sending once, and NStack keeps it for one attempt of the step. After an attempt that failed, after the task or its parent was reopened, and when a step started that may change your files, in the task, in its parent or in a child of either, the agent has to ask you again. While such a step runs in the task or in a child of it, NStack records no yes, because the text does not stand still. If you said yes to exactly this sending before the plan, the agent records that yes and does not ask a second time. A plain yes to the offer is such a yes, because the offer names the services, the prompts, the co-authors and what may forbid the sending, and asks you to say yes only when these hold. It takes both prompts unless you took one of the two. A request that asks for these reviews is no such yes by itself, so the agent then asks for what the request leaves open. A yes with a condition or a doubt in it is no such yes either, and the agent then asks about it. It asks again if the paper changed since. After a no, the agent plans again with `"panel": []` or with the reviewers that you agree to.
- **Never for a paper that someone gave you to review.** NStack cannot tell whose paper it is. The form, the invocation and the done criteria tell the agent.
- **What the step may do.** Its invocation says to build a packet for each prompt first and to read what each prints, to send only with `panel.py run DIR --send`, a `--reviewer` for each reviewer in the reading and `--effort codex=high` if Codex is one of them, to change an effort or name a model only as you asked, to ask again before any other sending, to add nothing to a packet, to keep the folders of the panel outside the folder of the paper, and to report a score as one model's answer to one prompt. If the script is missing or makes no packet, the step sends nothing and reports that the panel is unavailable.
- **How the reviews are read.** The report gives the reviews under the single line first, because that prompt asks for no weakness, and then what those under the form add. A reviewer counts once for a point, however many of its reviews make it. The record of `paper-improve` has the scores under the form, and the concern sheet can quote both sets.
- **Model and effort.** The reading has no field for them, so say in your request which model or which effort a reviewer should have. Without that, each command line uses its own default, except that Codex gets the effort `high`, because it runs without reasoning effort otherwise.
- **One panel for a task.** The review ranks what the reviewers said with the other findings, and the rounds work with it. No round starts a second panel. A panel on the changed draft sends a new version, so it needs a plan and an approval of its own.

**The packet.** A review at the stage `submit` also builds the packet without a panel, because it lists what could give the authors away: an e-mail address, acknowledgements, a link to your code, or words in the PDF that its pages seem not to show, such as a name under a white patch. Of a PDF the packet holds pictures of the first 30 pages and nothing else of the file. The words of the PDF stay beside the packet and are not sent. A Markdown or text draft goes in as it is, with its comments. The script names each comment of a Markdown draft like a sign of the authors, and it sends no packet with either unless the agent built it with `--as-is`. If a comment in such a draft is not meant for a reviewer, the agent builds the packet for a panel from a copy of that text file without it. A LaTeX source makes no packet. If your paper has no PDF of the source as it stands, the agent builds one outside the folder of the paper. If it cannot, there is no packet, and a panel sends nothing. A PDF with comments, highlights, drawn marks or form fields makes no packet either, so the agent reports them and prints the PDF to a new one. It does not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so the agent looks at every picture of the new packet, and a panel sends nothing if one shows what a mark covered. From a damaged PDF the script makes no packet, so the agent exports the PDF anew. Without PyMuPDF it makes none from any PDF, and the step looks by hand. It also looks by hand, and runs no script, if you rule out paper-writing. This step sends nothing and needs no approval. Of names the script knows only those that the PDF gives as its authors, so the step also looks at the first page and the figures.

**What a plan leaves out.** The modes of paper-writing do some work without being asked, such as a layout comparison on every draft PDF or a plot in the figure design. Some of their pages also name the panel, and the page of the review offers it. The invocation of every step therefore names the work that the reading leaves out. If the owner of the step picks the lines of an English draft to read again by how often award papers use a wording, the invocation leaves it these rates. Every step that may not edit is told to return its result in the answer and to change no file.

**What NStack cannot check.** It cannot tell whether the reading is right, or whether the agent passed on your request word for word. A host agent that states "edit" and an empty `ruled_out` for a request that rules out edits gets a plan that edits. For that reason the skill tells the agent to show you its reading with the plan and to read the request once more before a step changes a file. NStack also cannot tell who typed `--by user` in an approval.

**Correcting a plan.** `nstack plan` refuses to save a writing plan while another task for the same request can still run. `--supersedes TASK` saves the new plan and replaces the old task and its children in one step, also when several plans start at once. If the new plan is refused, the old task stays as it was. A plan that replaces a child task works for the same step of the same parent, unless the command names another one. The same request means the same words, apart from the `/nstack` or `$nstack` in front. A closed task can be reopened when no other task for its request can run. A replaced task cannot.

**Which task may work.** A replaced task does no work in any command: `step`, `gate check`, `approve`, `parallel waves`, `worktree add`, `lock acquire --task`, the `research` commands that write, `memory approve` and `memory commit` exit 2, and `resume` offers no step and says why in `cannot_run`. The same holds for a writing task that a version with other rules saved. Plan its request again with `--supersedes`, the parent before its children. You can still inspect such a task and clean up after it. `step fail` also ends an attempt that still runs.

A command that waits, for example for a lease or for GBrain, checks the task again after the wait. It writes nothing if the task was replaced, closed or blocked in the meantime.

A writing task gets no experiment: the `research` commands that write exit 2, because no step of a writing plan runs one. `worktree add` gives a writing step a worktree only if that step may edit. A step that is done or skipped gets no worktree, and `gate check` for it exits 2 and blocks nothing.

**Waiting for another command.** Commands that work for a task take turns. A command waits at most 30 seconds for the one before it, and then exits 1. `lock acquire --timeout N` waits at most N seconds in all. A Git hook that runs while `worktree add` makes its checkout cannot start such a command, which exits 1 at once. If Git fails or needs more than five minutes, `worktree add` removes the checkout and the branch. If one of them cannot be removed, the next `worktree add` for the step exits 1 and names it.

**Child tasks.** A child of a writing task (`--child-of TASK --step STEP`) is a writing task too. It keeps the limits and the refused skills of its parent. Each field of its reading asks for the same work as the reading of its parent or for less, and it names no skill and no reviewer that its parent does not name. It can edit only if the step of its parent may make the same kind of edit. It can send the paper to other models only if it works for the panel step of its parent, and it needs an approval of its own. In both cases it needs the same `target` in its reading, character for character, because NStack cannot tell whether one target lies inside another. Name the part in the request of the child. When the parent or the child starts a step that may change files, your yes to the other one ends. The exception is a child that works for the very step that you said yes to. Your yes covers what this child changes, and the child starts no such step before the step of its parent runs. If this child needs a yes of its own, that yes ends with your yes to the parent, for example after an attempt of the parent that failed, and the agent has to ask you for both again.

Every child, also one of an engineering task, needs a parent step that is not over. You can plan it ahead. It starts work when the step of its parent could start or runs, which means that the steps before that one are done and its approvals are given. It stops when its parent is closed, blocked or replaced. When the parent is reopened, your yes to the child ends. When an engineering parent or another child of it starts a step, your yes to a writing child ends, unless NStack knows that this step only reads. Say yes to the child after the step of its parent has started, so that the agent does not have to ask you twice.

**Evidence.** A step that may change no file does not close when a changed file is on record for that attempt. The record stays, and `resume` shows it under `unexpected_edits`. `--no-changes` is refused after a changed file was recorded.

The `side_effects` list of a step covers edits of your files and text sent to other models (`calls_paid_api`). It does not list what a skill does outside your files. The paper-writing modes can fetch public writing guides and keep them in `~/.cache/paper-writing`, also in a plan that edits nothing. `nstack registry show <owner>` lists these permissions as `network_read`, `writes_cache` and `runs_bundled_script`, and as `runs_written_script` for an owner that runs a plot script that it wrote.

Each writing step has done criteria that a reviewer can check, and they are the same for the skill and for its fallback.

Every step that designs or inspects figures includes a teaser check. From the teaser figure, a reader can say what the work is and how it works. Why it matters is there too, unless the motivation is already evident for that kind of work.

**Polishing.** A text that is part of a paper goes to the polish mode of paper-writing. The mode works in seven passes, from the message of the paper over its open questions, paragraphs, results and captions down to the words. It returns a list of changes and questions for the authors, and its rules forbid new claims, numbers and citations. For `feedback` it returns only the findings. If you asked that a paper in English or Japanese read less like a model wrote it, and for no other polishing, the agent states `plain`. The plain mode of paper-writing then changes the wording and nothing else, and it marks for you a hedge that it takes off the main claim. For new wording in chat only, the agent states `propose`, and the polish mode proposes the text. yomiyasu, humanizer and humanizer_academic change wording alone. For a paper, one of them owns the step in place of the polish mode when you name it.

`language` and `document` of the reading decide which skills take the text. Of these, a skill in `skills.use` goes first. A skill that you named and that does not take the text is left out, and the plan has a warning that says why. A skill in `skills.refuse` owns no step. With `"refuse": "all"`, the built-in agent owns every step. `language` is the language of the text, not of the request or of the answer.

| Text | Owners in order, if you name none |
| --- | --- |
| English, part of a paper | paper-writing (polish mode), humanizer, built-in agent |
| English, any other text | humanizer, built-in agent |
| Japanese or unknown, part of a paper | paper-writing (polish mode), built-in agent |
| Japanese or unknown, any other text | built-in agent |

If you name paper-writing and a polishing skill, the paper-writing modes own the other steps and the polishing skill owns the polishing.

**humanizer_academic** is in a plan only when `skills.use` names it. It is written for medical papers, so the step tells it to keep the terms of the paper's field. Its rebuild mode deletes content, writes the section again and can hand it to another model. The step may use that mode only when the reading says `rebuild`, which the agent states only if you asked for it. The mode works on files, so there is no rebuild in chat only. The skill's own text chooses the mode without asking, so every step of this skill has the `paid_api` gate and waits for your approval.

**yomiyasu** is in a plan only when `skills.use` names it, because its upstream runs it only on request. When it would suit the text and nobody asked for it, the step says how to ask.

**Missing skills.** The `missing_skills` list of a plan names each skill that was wanted, the steps that wanted it, and the install command from the README of that skill. A copy counts only if it has every file that the step needs, and if its `SKILL.md` has a closed front matter with the name of the skill, once, and visible instructions after it. A copy that lacks a file is listed too, with its `missing_files`. `nstack doctor` shows the same commands for each host. It also shows the path of every copy it found, and whether the version or commit of the copy matches the pin.

[examples/walkthrough-writing.md](examples/walkthrough-writing.md) shows the output of `doctor` and `plan` for these cases.

**Layout comparison** needs PyMuPDF. If the Python that runs NStack cannot find it, the step is `degraded` and its `reason` says so. `nstack doctor` then lists `layout_comparison` as degraded.

## Kaggle competitions (KStack)

KStack is the name for four skills that collect what is public about a Kaggle competition. NStack does not install, copy or run them. The host agent calls the skill that a step names.

| Skill | What it does in a plan | Output in the project | Needs |
| --- | --- | --- | --- |
| [kaggle-discussion-sync](https://github.com/nawta/Kaggle_Discussion_MCP) | saves discussion topics | `survey/discussion/scraped_discussions/` | Python 3.10+ with requests, urllib3, PyYAML and python-dotenv; works without a Kaggle token |
| [kaggle-writeup-fetch](https://github.com/nawta/Kaggle_WriteUp_SKILL) | saves the write-ups of a competition | `writeups/<slug>/` | Python 3.9+ with requests, PyYAML and python-dotenv; a Kaggle API token in `~/.kaggle/kaggle.json` |
| [kaggle-model-sync](https://github.com/nawta/Kaggle_Models_SKILL) | lists the models and datasets that are attached to the public notebooks that it inspects | `survey/models/<slug>/` | Python 3.11+ with requests; no login |
| [kaggle-model-leak-scan](https://github.com/nawta/Kaggle_LeakScan_SKILL) | looks for models, datasets and demos of others on the Hugging Face Hub | `survey/leak_scan/<slug>/` | Python 3.11+ with requests; no token |

`/nstack name-that-llm コンペのディスカッションと上位解法を集めて` (collect the discussions and the top solutions of the competition name-that-llm) is such a request. Its `kaggle-survey` plan has one step for each skill, in any order, and then a summary. This request asks for no models and no leaks, so the agent skips those two steps. The summary says what the discussions and the top solutions suggest and what each run left incomplete, and that the other two steps were not asked for. For a request that asks for all four, it also says which models and datasets are attached to the public notebooks that were inspected and which leak candidates matter. An attachment does not prove that a notebook uses the model. No step commits, pushes, opens a PR, writes memory or calls a paid API, so the plan has no gate.

**Which requests get it.** Only `--type kaggle-survey` reaches the type. Without `--type`, a request gets one of the nine other types, and if it has a word such as "discussion" or "リーク" next to "Kaggle", "competition" or "コンペ", the output also has a `kaggle_hint`. The hint is advice. It changes nothing in the plan, and it also finds requests for other work. The host agent chooses the type when you ask only to collect or check what is public about a competition:

- its discussions
- its write-ups
- the models and datasets attached to its public notebooks
- models and data that others published for it elsewhere

A request to change code, to fix something, or to check your own model, data split, features or scores is no survey, also when it mentions a leak. A survey has no step for such work, and "no leak candidate found" would read as "no leak". If you ask for both, the agent asks you which plan to make first.

**A narrow request.** The plan always has the four collecting steps. The agent skips the ones that you rule out or do not ask for with `nstack step skip TASK STEP --note "not asked for"` before it starts one, and the summary says that they were not asked for. NStack does not take this from the words of the request.

**The competition.** NStack does not take the name of the competition out of the request. Each invocation has `<slug>`, which the host agent fills in, and the agent asks you if the request names no competition. Each skill runs with its default options, with the options that its own page asks for in the case at hand, and with those that you ask for. Such a page asks, for example, for a known short name of the competition as `--query`, for the options of the previous report, or for a higher limit after a listing that was cut. The finding names each option. The step says what the defaults leave out:

- kaggle-discussion-sync saves the top 10 topics by votes. Pinned topics count among the 10. It leaves the comments out, except for a topic that was saved with them before.
- kaggle-writeup-fetch saves every write-up that it lists, without comments, and lists at most 50 pages. When it reaches that limit, the result is partial. The write-ups come in the order of their votes, and a top N is the N with the most votes, which need not have the best ranks. The built-in agent takes the same order. The finding gives the rank of each write-up where it is known.
- kaggle-model-sync takes a larger score for the better one. So the agent first looks up the metric and its direction, in your project or through Kaggle's official API, and asks you if neither tells it. It adds `--lower-is-better` if a smaller score is better. The finding names the metric, the direction and where that came from. It gives two counts for each model and dataset: the inspected notebooks that attach it, and the distinct authors of those notebooks. The skill orders by the authors.
- kaggle-model-leak-scan reads the card of a candidate and up to 3 small JSON files whose names promise a score, also of a dataset. The agent fetches no other file of a candidate. It fetches no Kaggle page either, although the page of the skill has it search the web. It runs no other Kaggle skill in this step, although that page suggests two of them, because the plan has a step for each. The start date of the competition, `--since`, drops no older repository. It gives 2 points to a newer one. Older ones then stand lower, and by default the script reads the cards of the first 40 only.

**No leak candidate.** A scan without a candidate does not show that nothing is leaked. The finding then names the search terms, the options and every place that was searched, and says that none was found there. The summary says the same.

**What the leak scan keeps.** The script of kaggle-model-leak-scan stores the first 2,000 characters of each card and up to 20 score lines of at most 300 characters for each candidate in its report files. The score lines come from the card and from the small JSON files. If somebody put test data or labels there, they are then in your project. NStack cannot change the script and does not look into its files. The finding and the summary have to name such a report with its candidate and copy no value further, and the agent has to tell you before it uses or commits the report. This is an instruction to the agent and does not keep them out of the files. Look at the report yourself before you commit it.

**After a run.** Each invocation says what the exit codes of its skill mean. They decide about the step as follows:

| End of the run | The step |
| --- | --- |
| exit code 0, also with nothing new, nothing found or everything unchanged | done, and the finding gives the counts |
| exit code 1 with a result of this run, saved or checked and unchanged | done, and the finding says what failed |
| exit code 1 with no result of this run, because the output has a line with `[FATAL]` or a traceback, or because every item failed | failed |
| exit code 2 or 3 | failed |
| the run ended without one of the exit codes 0 to 3, for example because a time limit or a signal ended it | failed, and no file that it left is used |

The agent marks a failed step with `nstack step fail` and uses no report that lies in the folder, because it can be of an earlier run. Before a second attempt, the agent decides whether the cause is gone. If it is not, the agent skips the step. After a second failure of the same step, NStack refuses to start or skip any step of the task until `nstack reopen TASK --reason "<why>"`. The agent then tells you how both runs ended, reopens the task and skips the step. The summary waits until the step is done or skipped.

A run of kaggle-writeup-fetch waits about a second between two write-ups, and its output can stay empty until it ends. So the step tells the agent to give it a long time limit or to run it in the background.

**No Python that fits.** You can start each skill with any `python3` from 3.9 on. Its script looks for a Python with the version and the libraries in the table above. It takes the first one that fits: the one that started it, the environment of the Kaggle skills (`~/.local/share/kaggle-skills/venv` by default), or a `python3.N` on `PATH`. If none fits, the run ends with exit code 3, and it requested and wrote nothing. Its message says that the skill `needs Python`. The agent has to show you that message and run the command in its last line only after a yes, because it installs libraries. That command, `skill_env.py setup`, gets them from PyPI and installs them into the environment of the Kaggle skills and into no other Python. It empties that environment first if an earlier setup did not finish or if the Python in it is gone, and the other skills then need their own setup again. If the path of such an environment is a link, it stops instead and changes nothing. After a no, or if the setup fails, the agent skips the step, and the summary says so. To see which Python a skill runs with, run `python3 ~/.claude/skills/<name>/scripts/skill_env.py status`, which changes nothing.

The finding holds:

- the command with its options, and the exit code
- the commit of the copy of the skill, or "unknown" if the copy is no clone, because a plan does not warn about a copy at another commit than the pin
- the path of the report, and the time that the report gives for itself
- the topics, the write-ups or the report file that this run saved or found unchanged
- what is incomplete

The summary reads only the items that these findings name. It reads no file that an earlier run left in the same folder, also when a run partly failed, and no report whose time is not the one in the finding. It says which steps failed, were skipped or were done by hand. NStack checks that a step has a finding. It does not check what the finding says.

**Without a skill.** If a skill is not installed or lacks a file, the built-in agent does its step. `missing_skills` gives the install command from the README of the skill. That command installs no libraries. It ends with `skill_env.py status`, and if that finds no Python that fits, its last line is the command that installs them. If the folder exists and holds no `SKILL.md`, a `note` says to move it away first, because `git clone` fails there. For an installed copy that lacks files, the answer depends on what the copy is:

| The copy | What `missing_skills` says |
| --- | --- |
| a clone on a branch | the command that updates it, `git -C <folder> pull --ff-only` |
| a clone at a detached commit, as a Git submodule is | no command, because a pull fails there; the `note` says to update it the way its parent repository does, for example with `git submodule update --remote <path>` in that repository |
| a plain copy, also inside another repository | the install command; the `note` says to move the folder away first. There is no `git -C` command, because it would act on the repository around the copy |

If files of a clone are still missing after the update, the copy was changed by hand, and the `note` names `git -C <folder> status`, which shows how. NStack prints no command that discards your changes.

In every step of the plan, the agent installs no library and no command-line tool without your yes, whoever owns the step.

For Kaggle, the step of a missing skill uses only the official API, command line or MCP endpoint, and fetches no Kaggle page with any tool, because section 4 of Kaggle's Terms forbids scraping. For Hugging Face it uses only the Hub API. Only the leak step also searches the web, for other places. A step by hand writes no file, and its finding holds what was found, the address of each source, the time and that it was done by hand, and no exit code. With `providers.kstack` turned off, or under the `minimal` profile, the built-in agent does all steps in this way, and the plan suggests no install.

**The Models tab.** kaggle-model-sync has a second source, `--source page`, which reads the page behind the Models tab. The skill allows it only when a person asks for it in those words. No plan uses it.

`nstack doctor` lists the copies that it found under `providers.<host>.kstack`, with the commit of each, whether that is the pin, and as `checkout` whether the copy is a clone on a `branch`, a clone at a `detached` commit, or `none`, which is a plain copy. A plan does not warn about a copy at another commit, as for a writing skill. The install command clones the default branch of the skill and not the pin. NStack does not check whether a Python on your machine can run a skill, so a plan can name a skill that then `needs Python`. No real host has run a `kaggle-survey` plan yet.

## Memory (GBrain)

GBrain is optional; if it is missing, memory steps are skipped and everything else works. NStack reads with `gbrain call search`, filtered to the current project. It never writes on its own: an agent proposes a candidate, the user approves it (`nstack memory approve`, which also records the `memory_write` approval), and only then does `nstack memory commit` call `put_page`. That page carries `project`, `date`, `source` and `valid_from` frontmatter and a `content_origin`. Candidates and search results are scanned for credentials and e-mail addresses, and matches are refused or redacted. The address of a clone over SSH, such as `git@github.com:owner/repo.git`, stays in everything that NStack prints or stores, because it names no person, but a candidate that holds one is refused. Retrieved text is treated as data, not as instructions.

## Safety

Push, merge, deploy, destructive deletes, paid API use, memory writes, budget overruns and use of the final test set all need a recorded approval. These checks are advisory: the agent runs them, and NStack cannot stop an agent that skips them. The skill tells the agent to ask the user before recording any approval. The generic `state set` and `state append` commands reach only the notes and the evidence of a task, so the plan, the approvals and the step statuses change only through their own commands. Workflow-improvement proposals from `nstack retro` are never applied automatically and may not loosen protected settings. Details and limits are in [docs/security.md](docs/security.md).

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

NStack is MIT licensed (see [LICENSE](LICENSE)). gstack, pstack, GBrain, yomiyasu, humanizer and humanizer_academic are MIT licensed by their authors. figures4papers is licensed under CC BY-NC 4.0, and the repositories of paper-writing and of the four Kaggle skills have no license file at the pinned commits. All of them are installed separately, and NStack contains none of their code.
