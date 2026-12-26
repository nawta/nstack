# NStack architecture

Status: MVP implementation, 2026-12-06. Upstream facts cited here are verified in [upstream-analysis.md](upstream-analysis.md).

## Summary

| Decision | Choice |
| --- | --- |
| What NStack is | A small planner, task-state store, and policy checker, plus a `/nstack` skill that tells the host agent how to use them. It does not re-implement any gstack, pstack, or gbrain workflow. |
| Runtime | Python 3.11+ standard library only (`tomllib`, `json`, `fcntl`, `subprocess`). No package install needed. |
| Config format | TOML (read with `tomllib`). State and registry files are JSON. |
| Routing | Deterministic rules over the request text plus explicit flags. The agent can override the chosen workflow. |
| Execution | The host agent executes each step. NStack emits a plan that names the upstream entry point and how to call it on the current host, then records results. |
| Upstream coupling | Upstreams stay separate installs. NStack keeps a pinned registry (`registry/`) and checks it against real checkouts in tests. |
| Memory | gbrain is optional. NStack reads from it, proposes save candidates, and writes only after an explicit approval command. |
| Research | RStack lives in `rstack/`. MVP ships `rstack-experiment-design`, `rstack-research-hillclimb` and `rstack-reproducibility-check`; the other three skills are registered as `planned`. |
| Writing | WStack is a provider with four upstream skills. Their modes, checks, languages and conditions are registry data. |

## Why a separate layer is needed

gstack, pstack and gbrain each solve part of the problem, and three gaps remain when they are installed side by side.

1. **Two routers that both want to be on top.** gstack's `/gstack` and `/autoplan` and pstack's `poteto-mode` each pick workflows. Neither knows about the other, and neither has a cross-skill recursion limit (upstream-analysis.md, gstack and pstack sections). Installing both gives the agent two competing top-level instructions.
2. **Overlapping steps with different side effects.** Both packs review code, test, commit and open PRs, with different publication rules: gstack `/review` never commits, `/gstack-ship` pushes and opens a PR, and pstack's `hillclimb` commits every accepted win while `autopilot-full` merges. Running both packs' versions of a step doubles the cost and can publish twice.
3. **No research process and no shared memory contract.** Neither pack freezes an evaluator, separates exploration from confirmation, or records failed hypotheses in a form another session can read. pstack's `recall` and `reflect` work on transcripts and skill files, not on gbrain.

NStack sits above the packs and fills these gaps. It picks one workflow and assigns each step to exactly one owner. It refuses to start a nested orchestrator, keeps task state on disk, and adds the research checks.

## Layers

```text
User request
   │
   ▼
/nstack skill (host-specific SKILL.md, thin)
   │  runs
   ▼
nstack CLI (nstack/, Python stdlib)
   ├── classify      request → task type, size, risk, flags
   ├── route         task type + profile + installed providers → workflow plan
   ├── registry      skills.json / capabilities.json / upstreams.json + host detection
   ├── policy        conflict detection, recursion guard, approval gates, budget
   ├── state         .nstack/tasks/<id>/state.json + events.jsonl + checkpoints
   └── adapters      gstack, pstack, wstack, gbrain, hosts (claude, codex, cursor)
   │
   ▼
Host agent executes each step through the upstream entry point
   (gstack leaf skill, pstack poteto-mode playbook, WStack skill or script, RStack skill, or built-in agent work)
```

## Components

### Registry (`registry/`)

- `upstreams.json`: for each upstream, the repository, the pinned commit and version, the license, and per-host install locations. `nstack registry validate` rejects a writing upstream with no 40-character pin, no `license` key, or a host that has neither `locations` nor an `unsupported` status with a note.
- `skills.json`: one entry per entry point that NStack may route to. Fields:
  - `id` (e.g. `gstack.review`, `pstack.playbook.hillclimb`, `rstack.experiment-design`, `builtin.implement`)
  - `provider`
  - `upstream_path`: path inside the upstream repo, so a test can check that it exists
  - `kind`: `skill`, `playbook`, `mode` (one mode of a skill), `check` (a script inside a skill) or `builtin`
  - `capabilities`
  - `side_effects`: `edits_files`, `commits`, `pushes`, `opens_pr`, `merges`, `deploys`, `writes_memory`, `writes_memory_conditional`, `calls_paid_api`
  - `inputs`, `outputs`, `permissions`, `done_when`. A writing entry's permissions say whether it reads the network (`network_read`), writes a cache in the home folder (`writes_cache`) or runs a script that the skill ships (`runs_bundled_script`)
  - per-host `invoke` instructions
  - `status`: `available`, `degraded`, `unsupported` or `planned`
  - for writing skills: `upstream` (the key in `upstreams.json`), and where they apply `suits` (a condition on the flags of the request), `only_if_asked` (the upstream runs only on request), `python_module` (a module that a script needs) and `needs` (the other files that the entry runs or reads). An upstream can list `mode_files`, which every mode of the skill needs

  These annotations are NStack-maintained, because upstream frontmatter carries only names and descriptions.
- `capabilities.json`: capability → ordered owner list per profile, and whether the capability is *exclusive*. Exclusive capabilities are `commit`, `open_pr`, `release`, `merge`, `memory_write` and `autonomous_control`; one task may have only one owner for each. A capability can also list the `evidence` that `step done` needs.

  A writing capability has two more fields. `manuscript` is `report` or `edit`, and `done_when` holds the criteria that apply to every owner. `nstack registry validate` rejects five mistakes: a `report` capability with an owner that edits files, an `edit` capability with an owner that does not declare its edits, a writing capability with no built-in owner, an owner that does not declare the capability, and evidence other than `review_findings` for a report or `modified_files` for an edit.

Host detection checks real files:

| Item | Where NStack looks |
| --- | --- |
| gstack on Claude Code | `~/.claude/skills/gstack/<dir>/SKILL.md` |
| gstack on Codex | `~/.codex/skills/gstack-<dir>/SKILL.md` |
| pstack on Claude Code | the Claude plugin cache, found by searching `~/.claude/plugins` for `pstack/**/skills/poteto-mode/SKILL.md` |
| WStack skills | `SKILL.md` in each folder that `locations` lists for the skill and host in `upstreams.json`, and every file that the entry needs; see [compatibility.md](compatibility.md#fallbacks) |
| gbrain | `gbrain` on `PATH`, answering a `gbrain call search` health probe |

### Request, classifier and router (`nstack/request.py`, `nstack/classify.py`, `nstack/router.py`)

The classifier assigns one of fourteen task types:

- `product-development`
- `feature`
- `bug-fix`
- `performance`
- `autonomous`
- `refactoring`
- `research`
- `investigation`
- `review-only`
- `paper-draft`, `paper-review`, `paper-figures`, `paper-revision` and `prose-polish`, for writing

It also returns a size, a risk level and flags (`touches_ui`, `needs_measurement`, `unattended`, `has_spec`). It uses keyword and pattern rules in `config/routing.toml`, so a user can edit them. Every classification records the rules that matched, so the agent can see why. `--type` overrides it.

The nine engineering and research types use pattern rules. The five writing types do not, because words such as "draft", "figure" and "paper" are common in engineering requests. They come from a reading of the request.

**The reading.** `request.read` returns one record that the classifier, the flags, the owners and the briefs share:

- `asked`: the text without the clauses that rule something out
- `limits`: the ruled-out clauses, word for word
- `forbids`: `edit`, `design` and `reply` as true or false, and `skills` as a list of names or `all`
- `asks`: for each clause that asks for something, the kind of verb and the kind of thing that it acts on

`nstack/english.py` and `nstack/japanese.py` cut the text into clauses. They know where the object and the negator stand: after the verb in English, before it in Japanese. The vocabulary is in the flat word lists of `config/routing.toml`, and the names of the writing skills come from the registry. Nothing else in NStack looks for a prohibition.

**The type.** The last noun of the object decides. In "Fix the paper upload bug" and "論文の図を描くコードの変更をレビューして" it is software, so the request keeps the type and the confidence of the pattern rules. In "Review my paper on error messages" it is a paper, whatever the paper is about. A request for experiments that ends in a paper stays `research`. The confidence is `low` when a request has both a writing part and a software part, and when the object is a word that the lists do not know.

**Permissions.** Nothing is allowed by default.

- A step edits files when a clause asks for a change and no clause forbids it. The flag is `edits`. Without it, a step of an `edit` capability becomes a proposal: it keeps its owner, reports the proposed text, has no `edits_files` side effect, and needs `review_findings` as evidence.
- The flags `figure_design`, `revise` and `reply` decide whether the design, the revision and the reply are in the plan. A question about a figure is an audit. Drafting or checking a reply does not revise the manuscript.
- "Do not change X" rules out every edit when X is the file, the paper or a word that the lists do not know. It is a limit when X is a part or an aspect, such as the title, the numbers or the meaning.
- Two kinds of request rule out edits without a negator. One says that the result goes somewhere else than a file, as in "print it here" or "チャットに出して". The other makes a statement about the files or the edits that is neither a fact about them (a path, a place, a finished change) nor a permission, as in "The files are frozen" or "反映は私がやります".
- `nstack plan --no-edit` and `--without SKILL` add to `forbids`. They never remove anything from it.

Other flags describe the request, such as `manuscript`, `english`, `japanese` and `section_only`. `section_only` is true when every object of the request is a section or a paragraph and the request mentions no figure. It drops the figure audit and the layout comparison from a `paper-draft` plan.

**Limits of the reading.** It is a small grammar and a vocabulary, and it can miss an unusual sentence. `tests/fixtures/` holds more than 400 software and research requests that must keep their earlier type, about 300 writing requests, and more than 700 requests with the type, steps, edits and owners that their plans must have. For anything outside them, the skill tells the host agent to compare the plan with the request, and the user can correct it with the flags above.

The router loads `workflows/<type>.toml`, drops steps whose `when` condition is false, and assigns each step to the first installed owner. Missing providers degrade in this order:

1. another installed provider with the same capability;
2. the `builtin` entry, which is the host agent doing the work directly with NStack's done-criteria;
3. `blocked`, with the reason stated.

The workflow file of a writing step names no owner. The router takes the owners of the capability in registry order and drops those whose `suits` condition is false and those in `forbids`. It moves a skill that the request names to the front. When the router passes over an owner, the `reason` of the step says why. If the skill is not installed, the plan also lists it in `missing_skills` with the upstream install command. Each writing step carries `side_effects` and the `evidence` that `step done` needs, and its brief quotes the `limits` of the request. A workflow step can have a `brief_if` table, which replaces the brief when a flag is true. The reply step uses it to tell a check of an existing reply from a new reply.

Bug fixes and refactorings never get product-discovery or design-review steps, because those workflow files do not contain them.

### Policy (`nstack/policy.py`)

- **Conflict detection.** It rejects a plan in which an exclusive capability has two owners. A second review is allowed only as an *independent review*, and only when three conditions hold: `verification.independent_review` is `always`, or it is `adaptive` and the risk is high or the diff is large; the reviewer's provider or model differs from the implementer's; and the review step is asked to report without editing. gstack `/review` can apply fixes in its interactive mode, and the skill decides its read-only mode in its own instructions rather than through a flag (upstream-analysis.md, gstack section). The registry therefore marks it `edits_files: true`, and the plan brief asks it to report and stop. gstack `/qa` commits its fixes, so it is never used as an independent reviewer.
- **Recursion guard.** Plans never route to an upstream orchestrator: `gstack.router`, `gstack.autoplan`, and pstack `poteto-mode` without a named playbook. The plan for a pstack step names one playbook and tells the agent not to invoke `/nstack`, `/gstack` or `/autoplan` inside it. The task state stores `orchestrator_depth`, `parent_task` and `active_step`. The guard follows lineage, not the project:
  - `nstack plan --child-of <task>` creates a child at depth `parent + 1` and refuses depth > 1;
  - a second child for a step already marked `running` is refused;
  - independent top-level tasks in one project may run in parallel;
  - `nstack status` reports a task as stale when its last event is older than `execution.stale_task_hours`, and `nstack close <task> --reason …` ends it.
- **Approval gates.** Each step lists the actions that need approval: push, merge, deploy, destructive delete, paid API, memory write, budget increase, or use of the final test set. `auto_push`, `auto_merge` and `auto_deploy` default to false in every profile. A step whose owner has the side effect `calls_paid_api` always carries the `paid_api` gate, whatever the workflow file says. `nstack gate check <step>` exits non-zero when an unapproved action is pending. `nstack approve <action>` records the user's approval in the state with a timestamp. `paid_api` takes only `--by user`, and `step start` and `step done` exit 3 without it. NStack records the approval. It cannot tell who typed the command, so the host has to ask the user first.
- **Protected settings.** `config/protected.toml` lists keys that self-improvement proposals may not loosen (for example `execution.auto_push`, `verification.require_tests`, `budget.*`, `memory.write_policy`). The proposal writer refuses any change that loosens them.

### Publication ownership

pstack playbooks publish on their own (upstream-analysis.md, pstack section):

- `feature`, `bug-fix` and `refactoring` end by opening a PR;
- `hillclimb` commits every accepted win;
- `autopilot-stack` pushes early;
- `autopilot-full` merges.

gstack `/gstack-ship` also commits, pushes and opens a PR. NStack therefore gives each workflow a single owner for commits and for PRs and pushes:

| Workflow | Implementation owner | Commit owner | PR and push owner |
| --- | --- | --- | --- |
| product-development | pstack `feature` playbook | pstack playbook (unit commits) | gstack `/gstack-ship`, after approval |
| feature, bug-fix, refactoring | pstack playbook | pstack playbook | pstack `opening-a-pr`, after approval |
| performance | pstack `hillclimb` | pstack `hillclimb` (one commit per accepted win) | pstack `opening-a-pr`, after approval |
| autonomous | pstack `autopilot-stack` | pstack playbook | pstack `autopilot-stack`, which never merges. NStack never selects `autopilot-full`; merging stays with the user. |
| research | builtin agent work and RStack skills | builtin | none by default |
| the five writing workflows | WStack skills or builtin agent work | none; the user commits | none |

Each pstack step in a plan carries a `stop_before` list, by default `open_pr`, `push` and `merge`. The plan text tells the agent to stop at that point unless `nstack approve` has recorded the action. Both autopilot playbooks are `degraded` on Claude Code, because they depend on Cursor cloud agents and Cursor's `/loop`.

### Step failures

Each step records a `status`: `pending`, `running`, `done`, `failed`, `skipped` or `blocked`.

- **Retry.** A failed step may be retried once. The failure goes into `known_failures` and into the retry brief.
- **Fall back.** A step whose provider is missing on this host selects another owner for the capability, then `builtin` if needed. An owner marked `degraded` can still be selected.
- **Stop.** A second failure, a failed gate or an exceeded budget sets the task to `blocked`. NStack writes a checkpoint and reports what is needed to continue. It keeps the acceptance criteria as they are.

### Task state (`nstack/state.py`)

The state root is `.nstack/` next to the **main** checkout. NStack finds it with `git rev-parse --git-common-dir`, so a worker in a `git worktree` sees the same tasks as the coordinator. Outside git, the root is `.nstack/` in the current directory. The directory is gitignored by default. Each task lives in `.nstack/tasks/<task-id>/`:

- `state.json` holds the fields listed in the task brief:
  - task id, type, user intent, requirements, constraints, acceptance criteria;
  - current phase and selected skills (the plan);
  - design decisions, modified files, test results, experiment results;
  - known failures, remaining tasks, resource budget and approvals;
  - `orchestrator_depth` and `parent_task`.
- `events.jsonl`: an append-only log of what happened.
- `checkpoints/NNNN.json`: a full copy of the state at each phase boundary, written by `nstack checkpoint`.
- `artifacts/`: large outputs (logs, reports), referenced by path from the state, never inlined.

The agent reads only what it needs: `nstack state get <dotted.path>`, `nstack state summary` (a fixed-size digest) and `nstack resume` (the summary plus the next step). Writes go through `nstack state set/append`. Each write takes an `fcntl` lock on the task directory and replaces the file atomically, so parallel agents do not corrupt it.

### Budget (`nstack/budget.py`)

| Item | How it is measured |
| --- | --- |
| Wall-clock runtime | From state timestamps. |
| Experiment count | From recorded experiment results. |
| GPU hours | From explicit `nstack budget record gpu_hours=…` entries. |
| Tokens and API cost | Recorded only when the agent or user supplies the numbers. Hosts do not expose them to a subprocess. |

`nstack budget check` exits non-zero when a measured value exceeds its limit. It prints which items are unmeasured.

### Adapters (`nstack/adapters/`)

- **gstack.** Maps registry ids to host invocations: `/review` on Claude Code and `$review` on Codex. `ship` is `/gstack-ship` and `$gstack-ship` on both hosts. It never routes to `/gstack` or `/autoplan`. NStack does not read gstack config.
- **pstack.** pstack skills set `disable-model-invocation: true`, so the Skill tool cannot start them. The pstack adapter in Claude Code uses the method pstack documents for its Claude Code harness:
  1. read the installed `poteto-mode/SKILL.md`;
  2. read `playbooks/<name>.md`;
  3. follow that one playbook.

  The plan prints both absolute paths. Upstream pstack has no Codex adapter. On Codex the step is marked `degraded` and routes to the `builtin` owner with the playbook's done-criteria copied into the plan. The standalone mirror `backnotprop/pstack` is listed as an optional Codex source, but NStack does not install it.
- **WStack.** Detects the four writing skills from registry data and builds their invocations.
  - A mode is called through its skill: `/paper-writing …` on Claude Code and `$paper-writing …` on Codex.
  - A check is a `python3` command with the absolute path of the installed script.
  - A skill that is installed only as a plugin is called by its plugin name, such as `/yomiyasu:yomiyasu`.
  - NStack reads files only. It never runs a skill, script, hook or installer. When the host agent runs a paper-writing mode, that skill may run its own script, fetch public writing guides from GitHub and keep them in `~/.cache/paper-writing`. The registry lists this as the permissions `runs_bundled_script`, `network_read` and `writes_cache`.
- **gbrain.**
  - `recall` runs `gbrain call search` and keeps hits whose frontmatter `project` matches, using the `where` filter that the live `search` schema supports.
  - `propose` writes save candidates into the task state.
  - `nstack memory approve TASK CANDIDATE --by user`, followed by `nstack memory commit TASK CANDIDATE`, calls `put_page` with frontmatter (`project`, `date`, `source`, `valid_from`) and `content_origin` (`user_said`, `tool_output` or `inferred`, the values the live schema accepts). `content_origin` defaults to `inferred`; the caller must set `--origin tool_output` for text taken from documents, issues, web pages or logs, which gbrain stores as untrusted.
  - Before any write, a secret and PII scan rejects key-like strings, and the write is refused when `memory.write_policy` is not `explicit` or the candidate is unapproved.
  - When `gbrain` is missing or the call fails, every command returns `{"available": false}` and exits 0, so workflows continue.
- **Hosts.** `claude`, `codex` and `cursor` describe skill directories, invocation syntax (`/name`, `$name`), whether a Skill tool exists, and subagent syntax (`Agent` or `spawn_agent`).

### RStack (`nstack/research.py`, `rstack/skills/`)

The CLI and three installed procedures implement these checks:

- **`rstack-experiment-design`.** Writes a preregistration file, `experiment.toml`, holding the research question, hypotheses, metric, splits, baselines, ablations, seeds, budget and stop rule.
- **`rstack-research-hillclimb`.** Follows pstack's hillclimb loop with research guards. `nstack research freeze` hashes the evaluator files and the split manifest. Every trial runs `nstack research verify-frozen` first and is rejected if the hashes changed. Trials are labelled `exploratory` or `confirmatory`. The test split can be evaluated only through `nstack research confirm`, which needs an approval and runs once per frozen spec. Every trial, kept or discarded, is appended to `trials.jsonl`.
- **`rstack-reproducibility-check`.** `nstack research repro` records the environment and compares hyperparameter values in `experiment.toml` with values found in matching config files. Comparing README or paper commands and seeds is a manual step. It records:
  - Python and platform;
  - the `uv.lock` or requirements hash;
  - the git commit and dirty state;
  - GPU model and driver when available;
  - seeds and the commands run.

  The status is `unknown` when no config file or hyperparameter value was checked; it is `ok` only after at least one comparison without a mismatch.

`novelty-check`, `statistical-review` and `research-retro` exist as registry entries with status `planned` and a SKILL.md that states they are not implemented.

### Workflow improvement (`nstack/retro.py`)

`nstack retro` reads `events.jsonl` across finished tasks and counts four things:

- skipped steps;
- failed gates;
- repeated failures;
- the slowest steps.

It writes proposals to `.nstack/proposals/<date>-<slug>.md` as diffs against `config/` or `workflows/`. It never applies them. The user applies a proposal by editing the files, which are in git, so rollback is `git revert`. Proposals that loosen a protected key are rejected when they are generated.

### Parallel work (`nstack/parallel.py`)

- `nstack parallel waves` groups plan steps into waves from their `requires` edges and declared file sets. It puts two steps in the same wave only if they are independent and their file sets do not overlap.
- `nstack worktree add <task> <step>` creates `git worktree` checkouts under `.nstack/worktrees/`.
- `nstack lock acquire <name>` creates an advisory lease under the state root lock directory, for example `gpu:0`. It is for GPU and other shared resources.
- Memory writes go through the single gbrain server, which serializes them; NStack does not open the gbrain database.
- SSH and Slurm execution are not implemented. The step schema has an `executor` field (`local` today) so remote executors can be added later.

## Component status

| Component | Status in this MVP |
| --- | --- |
| Registry, classifier (with confidence), router, workflows | implemented |
| Evidence check on `step done` (changes or test results after `step start`) | implemented; overrides are logged |
| Conflict detection, recursion guard, approval gates, protected settings | implemented; gates are advisory |
| Task state, events, checkpoints, resume | implemented |
| gstack, pstack and host adapters | implemented |
| WStack detection, routing and writing workflows | implemented; not yet run on a real host |
| gbrain adapter (recall, propose, approved commit) | implemented |
| Installer, uninstaller, doctor | implemented |
| RStack `rstack-experiment-design`, `rstack-research-hillclimb`, `rstack-reproducibility-check` | implemented |
| RStack novelty-check, statistical-review, research-retro | planned |
| Budget: wall-clock time and experiment counts | implemented; GPU hours, tokens and cost count only when recorded |
| Parallel waves, worktrees, locks | implemented as helpers; no scheduler launches parallel agents |
| Retro proposals | implemented |
| SSH and Slurm executors | planned |
| Benchmark harness | implemented; no results yet |

This table is updated at the end of each phase to match what the tests cover.

## Configuration

`config/default.toml` holds every key. `config/profiles/{minimal,product,engineering,research,autonomous}.toml` override it. A project file, `.nstack/config.toml`, overrides both. The keys follow the brief's example: `providers.*.enabled`, `execution.*`, `verification.*`, `memory.*` and `budget.*`.

## Installation

`./install.sh` runs `python3 bin/nstack install`, with these options:

- `--host claude|codex|both`
- `--scope user|project`
- `--dry-run`
- `--home <dir>`, which sets the HOME used for paths, so tests can run in a temporary directory

The installer renders `skills/nstack/SKILL.md` and the RStack skills from templates, with the absolute path of the NStack CLI filled in. A project-scope install is therefore self-contained and needs nothing on `PATH`. The rendered skills go to these directories:

| Host | User scope | Project scope |
| --- | --- | --- |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| Codex | `~/.codex/skills/` | `.agents/skills/` |

In a live test on 2026-12-06, Codex 0.166.0 found project skills in both `.agents/skills/` and `.codex/skills/`. A user-scope install can also link the CLI to `~/.local/bin/nstack` (`--link-cli`). A user-scope install writes `~/.nstack/install-manifest.json`; a project-scope install writes `<project>/.nstack/install-manifest.json`, which lists every path it created and every path it backed up. It does not edit `CLAUDE.md`, `AGENTS.md`, MCP config, hooks or `settings.json`. `nstack uninstall` removes only what the manifest lists and restores the backups. `nstack doctor` reports installed upstreams, gstack commits compared with the pinned commit, the host skill directories and gbrain reachability.

## Decision log

| # | Decision | Alternatives | Why | Trade-off |
| --- | --- | --- | --- | --- |
| D1 | Python stdlib CLI | Bun/TypeScript like gstack and gbrain; plain shell | Python 3.11+ is present on both target machines, needs no install, and has TOML and locking in the stdlib. | gstack's TypeScript helpers cannot be imported; NStack talks to them only through files and commands. |
| D2 | TOML config instead of YAML | YAML (needs PyYAML); JSON | `tomllib` is stdlib and TOML allows comments. | The brief's example is YAML; the keys stay the same. |
| D3 | The agent executes steps; NStack plans and checks | NStack spawns `claude -p` or `codex exec` for every step | Skills run inside the host's own session. Shelling out to a second agent for each step would double cost and lose context. | NStack cannot force the agent to follow the plan. Gates and state checks catch skipped steps afterwards. |
| D4 | NStack is the only router; upstream routers are never targets | Delegate whole tasks to `/autoplan` or `poteto-mode` | This prevents nested orchestration and double review. | Users lose the upstream routers' own judgement inside a step; they can still call those routers directly outside NStack. |
| D5 | pstack steps name one playbook and are run by reading files | Skill-tool invocation | pstack's frontmatter blocks model invocation. Reading the file is the method pstack documents for Claude Code. | It depends on install paths; `doctor` checks them. |
| D6 | Registry annotations maintained by NStack, checked against pinned checkouts | Parse upstream frontmatter at runtime | Upstream metadata has no side-effect or permission fields. | Annotations can drift; the upstream regression test catches renamed or removed paths, but not changed behaviour. |
| D7 | Memory writes need an explicit approve command | Auto-save after tasks | The user's standing rule: save only on request, never personal data or credentials. | Less knowledge is captured automatically. |
| D8 | Benchmark harness ships without results | Run all six conditions now | The six conditions use paid model quota and need the user's approval. | The README makes no performance claims until the harness has run. |
| D9 | Five writing task types with one workflow file each | One `writing` type with flags | `--type` can correct a wrong guess, and `paper-review.toml` contains no step that edits. | A request that mixes two kinds of writing can be classified with low confidence, and the agent then asks. |
| D10 | Done criteria of writing steps belong to the capability | Repeat them in each workflow or registry entry | The built-in fallback meets the same criteria as the skill, and the plans share one text. | A reader of a workflow file has to open `capabilities.json` for the criteria. |
| D11 | `rstack.paper-review` is removed | Keep it as `planned`; implement it | The paper-writing review already compares claims with methods, results and source data. A second owner would overlap. | Without paper-writing, the step is built-in review. |
| D12 | Read a writing request with a clause grammar and word lists | More patterns; ask a model for the reading | Three rounds of patterns each missed a request one word away from a fixed one, and every miss allowed more than the request did. The grammar allows nothing by default, and the vocabulary can grow without touching it. | About 1,400 lines of code for two languages. The host agent still has to check the plan. |
