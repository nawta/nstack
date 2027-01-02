# Upstream analysis for NStack

## 0. Summary table

| Upstream | Pinned commit and version | License | Official host support | Role for NStack |
| --- | --- | --- | --- | --- |
| gstack | `5a0f2a3f69db9f9da6bdc092d9631d7f2afbcd1b`, `1.109.0.0` | MIT | Claude Code and Codex full; eleven other configured hosts have experimental or instruction-only tiers. | Planning review, independent code review, report-only QA, and product-development shipping. |
| cursor/plugins pstack | `ab87fbc2134ca71833bfb23e44ac4cb398960053`, pstack `0.15.51` | `pstack/` is MIT; repository root has no `LICENSE`. | Cursor plugin and generated Claude Code harness. No upstream pstack Codex adapter. | Named implementation, optimization, PR, and autonomous playbooks. |
| backnotprop/pstack mirror | `0ee0b4e6e8f38209605c4c01c94259304b45fd5d` | MIT | Standalone mirror with host-neutral instructions and Codex-specific files; runtime support is UNVERIFIED. | Optional portability reference, not the upstream pstack installation. |
| gbrain | Master `af096d47f4e93cebd622a8d2aca139ccc058caca`, source `0.60.811.0`; installed stable `0.60.806.0` and `0.60.809.0` | MIT | MCP over HTTP or stdio and local CLI; effective tools depend on version and grants. | Scoped retrieval and explicitly approved knowledge writes. |
| karpathy/autoresearch | `228791fb499afffb54b46200aca536f79142f117` | No `LICENSE` file in the inspected checkout. | Agent instructions and a local Python training harness, not a host adapter. | Reference for bounded research experiment design. |

Sources: `gstack:VERSION`, `gstack:hosts/index.ts`, `gstack:LICENSE`, `cursor/plugins:pstack/plugin.json`, `cursor/plugins:pstack/.cursor-plugin/plugin.json`, `cursor/plugins:pstack/LICENSE`, `cursor/plugins:pstack/docs/harness/claude-code.md`, `backnotprop/pstack:MIRROR.md`, `backnotprop/pstack:LICENSE`, `gbrain:package.json`, `gbrain:LICENSE`, `autoresearch:program.md`.

## 1. Method and limits

This analysis uses the complete three supplied investigation reports: `report_gstack.md`, `report_pstack.md`, and `report_gbrain.md`. Their investigators read source, manifests, skill instructions, templates, and helpers at the commits above.
The pstack investigator also ran `node scripts/generate-pstack-harness-trees.mjs --check`; it reported the generated harness current. The reports did not execute gstack workflows, pstack workflows, training runs, model calls, pushes, or merges.

The NStack author separately checked several facts on 2026-12-06; they are labeled **verified live** below. Those checks include a Codex 0.166.0 skill-discovery run and a running gbrain 0.60.806.0 server.
The pstack installed layout under `~/.claude/plugins` is **UNVERIFIED** because pstack was not installed on the author's machines.

The gbrain source checkout identifies itself as `0.60.811.0`, while the live server check used stable `0.60.806.0`. Exact API and behavior parity between those versions is **UNVERIFIED**.
The checkout was shallow and did not contain the matching stable tag. Treat source defaults below as source facts, not effective settings of the installed server.
Evidence: `gbrain:package.json`, `gbrain:src/version.ts`, `gbrain:CHANGELOG.md`.

The reports are static investigations. Live gstack host compatibility, hook execution, network requests, and end-to-end workflow success are **UNVERIFIED**.
Repeat-install behavior was not executed. Pstack live cloud-agent recovery, CI, push, and merge behavior are **UNVERIFIED**.
NStack should discover installed entry points and deployed tool schemas at runtime.

Evidence notation uses `repo:path`.
`cursor/plugins:` denotes the multi-plugin repository; `backnotprop/pstack:` denotes the standalone mirror.
Path citations describe inspected source, not proof that an instruction was obeyed in a live run.

## 2. gstack

### 2.1 Inventory and packs

The manifest lists 65 skills in eight concrete packs. The `full` setting combines the packs; the root `gstack` router is additional.
`gstack` and `gstack-upgrade` bypass normal pack filtering.
Claude Code excludes its `claude-code` outside-review skill, while Codex excludes its `codex` counterpart.
`captain` registers only on Capy machines.
Evidence: `gstack:packs/skill-packs.json`, `gstack:lib/skill-packs.ts`, `gstack:scripts/discover-skills.ts`, `gstack:hosts/claude.ts`, `gstack:hosts/codex.ts`.

| Pack | Skills | NStack-relevant entries and responsibility |
| --- | ---: | --- |
| core | 10 | `office-hours` for product intent; `plan-eng-review` for architecture; `review` for code; `ship` for publication. `qa` can repair and commit, so NStack selects `qa-only` for independent QA. |
| design | 6 | `plan-design-review` and `design-review` when design work needs a specialist. |
| ios | 5 | `ios-design-review`, `ios-fix`, and `ios-qa` for device-specific work. |
| browser | 6 | `browse` and related browser setup for live web checks. |
| release | 8 | `build-check`, `document-release`, `land-and-deploy`, and release monitoring. |
| ops | 12 | Context, health, audit, and operational tools. |
| dev-tools | 16 | `qa-only`, `test-audit`, `spec`, and outside-review tools. |
| gbrain | 2 | `setup-gbrain` and `sync-gbrain`. |

The counts above are **verified live** from `gstack:packs/skill-packs.json`. They count pack entries, not every nested `SKILL.md`.
Root discovery does not recursively register all skill-bearing paths.
`connect-chrome` is a compatibility symlink, not another pack entry.
Separate Capy, QM, and OpenClaw instructions exist, but standard Claude/Codex registration for those paths is **UNVERIFIED**. A separately registered `/crew` skill mentioned by `captain` is **UNVERIFIED**.
Evidence: `gstack:scripts/discover-skills.ts`, `gstack:captain/SKILL.md.tmpl`, `gstack:qm/sandbox/skills/gstack-review/SKILL.md`.

### 2.2 Orchestration and recursion controls

The root `gstack` skill routes to skills through Claude Code's Skill tool.
`proactive=core` limits automatic routing to office-hours, review, QA, and ship; `all` broadens it; `off` requires explicit invocation.
`autoplan` stages CEO, optional design and developer-experience, then engineering review.
`plan-ceo-review` composes office-hours by reading its skill file.
`ship` runs its own review, tests, and release steps and delegates `document-release` to a fresh subagent.
`review` loads specialist and QA-related review sections rather than merely invoking `/qa`.
Evidence: `gstack:SKILL.md`, `gstack:autoplan/SKILL.md`, `gstack:scripts/resolvers/composition.ts`, `gstack:ship/sections/documentation.md`, `gstack:review/sections/review-army.md`.

Composition skips child preambles, telemetry, readiness prompts, and parent-owned reporting sections. Outside-review prompts prohibit loading installed skills.
Spawned sessions suppress onboarding and consent prompts. Autoplan limits active phases, and ship's documentation audit has a bounded repair retry.
Codex rendering translates delegation into `spawn_agent` and `wait_agent` instructions. Evidence: `gstack:scripts/resolvers/composition.ts`, `gstack:scripts/resolvers/outside-voice-steps.ts`, `gstack:bin/gstack-skill-start`, `gstack:hosts/codex.ts`.

A universal cross-skill recursion limit or cycle detector is **UNVERIFIED**. These controls address specific flows, so NStack tracks its own orchestration lineage.

### 2.3 Hooks

| Hook group | Trigger | Effect | Evidence |
| --- | --- | --- | --- |
| Routing | Claude `UserPromptSubmit`; Codex wrapper | Adds deterministic skill hints without a model call. Default is off. | `gstack:hosts/claude/hooks/skill-route-hook.ts`, `gstack:bin/gstack-config` |
| Output contract | `Stop` | Checks selected skill result requirements and can block completion. Default is on. | `gstack:hosts/claude/hooks/skill-contract-stop-hook.ts`, `gstack:lib/skill-contract.ts` |
| Destructive command | `PreToolUse` | Checks Bash or PowerShell commands. Default is on. | `gstack:hosts/claude/hooks/destructive-guard-hook.ts` |
| Edit boundary | Codex `PreToolUse` on `apply_patch`; Claude skill-scoped edit hooks | Enforces a selected directory boundary. | `gstack:hosts/codex/hooks/codex-freeze-hook.ts`, `gstack:freeze/SKILL.md.tmpl` |
| Plan gates | Claude `Stop`, `SubagentStop`, or `PreToolUse` | Checks CEO review output and autoplan publication order. | `gstack:setup`, `gstack:autoplan/bin/phase-publication-hook.ts` |
| Session and questions | Claude session and AskUserQuestion events | Updates session state, records question choices, and closes timeline entries. | `gstack:setup`, `gstack:hosts/claude/hooks` |

Codex hook installation is version-gated and writes `hooks.json`; installation does not grant hook trust. An unattended destructive-guard `ask` may become a warning and allow execution.
Other hosts generally receive advisory safety instructions. Equivalent hook enforcement on every experimental host is **UNVERIFIED**.
Evidence: `gstack:setup`, `gstack:hosts/claude/hooks/destructive-guard-hook.ts`, `gstack:hosts/define-host.ts`.

### 2.4 Install and hosts

`setup` accepts host, scope, pack, include, prefix, rendering, and hook options.
`--pack` adds packs alongside core; `--include` replaces the saved individual list, while `--add-include` extends it.
It builds runtime assets, renders host-specific skills, and records installs in `installs.tsv`.
`--no-browser` skips Chromium and font setup.
`--refresh-registered` refreshes registered installations from that checkout.
Evidence: `gstack:setup`, `gstack:bin/gstack-skill-packs.sh`, `gstack:bin/gstack-install-registry.sh`.

| Tier | Hosts | Installation detail |
| --- | --- | --- |
| Full | Claude Code, Codex | Claude uses `~/.claude/skills`; Codex uses `${CODEX_HOME:-~/.codex}/skills` globally and `.agents/skills` per project. |
| Experimental | Cursor, Kiro, Factory, OpenCode, GitHub Copilot, Antigravity, Gemini, OpenClaw, Hermes | Host-specific rendered instructions and locations. |
| Instruction-only | Slate, GBrain | Setup prints instructions. |

The host registry has thirteen configurations; `auto` is detection, not a fourteenth host. Codex source metadata says `capabilities.delegation: false` while its rendering rewrites subagent calls, so that field alone cannot decide delegation.
Evidence: `gstack:hosts/index.ts`, `gstack:hosts/codex.ts`, `gstack:setup`.

The Codex installer writes `~/.codex/skills/gstack-<dir>/SKILL.md` with the short frontmatter name, such as `review`. This is **verified live**.
Codex 0.166.0 also discovered project skills in both `.agents/skills/` and `.codex/skills/` in a live `codex exec` test. The installer source documents `.agents/skills/`; NStack can recognize either observed project location.
Evidence: `gstack:hosts/codex.ts`, `gstack:setup`.

Setup stages replacements, checks ownership, and deduplicates owned hook entries. Repeat-install behavior was **UNVERIFIED by execution**.
Uninstall removes owned skill and hook registrations, protects dirty worktrees, and may preserve a relocated state root. Evidence: `gstack:setup`, `gstack:bin/gstack-uninstall`.

### 2.5 Config and network

`gstack-config` stores settings in `<state-root>/config.yaml` with locked atomic writes.
State-root precedence is `GSTACK_STATE_ROOT`, `GSTACK_HOME`, `GSTACK_STATE_DIR`, qualifying plugin data, then `~/.gstack`. The CLI supports `get`, `set`, `unset`, `list`, `defaults`, endpoint resolution, and brain refresh.
Evidence: `gstack:bin/gstack-config`, `gstack:bin/gstack-state-root.sh`.

Material defaults include `proactive=core`, `skill_packs=core`, `telemetry=off`, `auto_upgrade=false`, `update_check=true`, `operational_learnings=on`, `artifacts_sync_mode=off`, `transcript_ingest_mode=off`, and `pair_agent=off`. Telemetry can be `off`, `anonymous`, or `community`; enabled uploads use a Supabase ingest endpoint.
Off does not disable update checks or workflow-specific Git, browser, model, GBrain, or cloud calls. Functional local state can exist independently of analytics consent.
Evidence: `gstack:bin/gstack-config`, `gstack:bin/gstack-telemetry-sync`, `gstack:bin/gstack-update-check`, `gstack:ship/sections/verify-and-push.md`.

### 2.6 gbrain integration

`gstack-gbrain-detect` checks CLI, engine, MCP, health, and sync state.
Rendering can add `gbrain search` and `gbrain get` context retrieval, plus `gbrain put` result saving. The save mapping includes office-hours, several reviews, retrospectives, ship, and design consultation.
Memory writes therefore are not confined to `sync-gbrain`. Evidence: `gstack:bin/gstack-gbrain-detect`, `gstack:scripts/resolvers/gbrain.ts`, `gstack:bin/gstack-gbrain-sync.ts`.

Detection can preserve brain-aware rendering through `engine-locked` or `db-unreachable` states. Host defaults suppress some basic brain resolvers, but successful detection may remove that suppression.
Artifact sync and transcript ingestion have separate consent settings. NStack keeps its own approved-save gate before any gbrain write.
Evidence: `gstack:scripts/gen-skill-docs.ts`, `gstack:hosts/define-host.ts`, `gstack:bin/gstack-config`.

### 2.7 Side effects per responsibility

| Responsibility | gstack owner | Side effects and limit | Evidence |
| --- | --- | --- | --- |
| Architecture | `plan-eng-review`, `autoplan` | Planning output; automatic source publication is UNVERIFIED. | `gstack:plan-eng-review/SKILL.md.tmpl`, `gstack:autoplan/SKILL.md` |
| Product scope | `office-hours`, `plan-ceo-review` | Planning artifacts; automatic source publication is UNVERIFIED. | `gstack:office-hours/SKILL.md.tmpl`, `gstack:plan-ceo-review/SKILL.md.tmpl` |
| Code review | `review` | May fix interactively; report-only brief stops after findings. It never commits, pushes, or opens a PR. | `gstack:review/SKILL.md` |
| Tests | `build-check`; ship test stages | Runs and may repair checks; ship can later commit generated tests. | `gstack:build-check/SKILL.md`, `gstack:ship/SKILL.md` |
| Test quality | `test-audit` | Report-only until a batch is approved; automatic publication is UNVERIFIED. | `gstack:test-audit/SKILL.md.tmpl` |
| QA | `qa`, `qa-only` | `qa` fixes and commits; standalone push/PR is UNVERIFIED. `qa-only` reports without edits or commits. | `gstack:qa/SKILL.md.tmpl`, `gstack:qa-only/SKILL.md` |
| iOS repair | `ios-fix` | Rebuilds and verifies; automatic Git publication is UNVERIFIED. | `gstack:ios-fix/SKILL.md.tmpl` |
| Commit, push, PR | `ship` | Commits, pushes, and creates or updates PRs; early draft PR is possible. | `gstack:ship/SKILL.md`, `gstack:ship/sections/greptile-early.md` |
| Merge, deploy | `land-and-deploy` | Merges an existing ready PR and verifies deployment. | `gstack:land-and-deploy/SKILL.md` |
| Memory | `learn`, `context-save`, brain-aware skills, `sync-gbrain` | Local records and optional GBrain writes under separate controls. | `gstack:learn/SKILL.md.tmpl`, `gstack:scripts/resolvers/gbrain.ts` |

**Verified live:** `gstack:review/SKILL.md` says "Never commit/push/PR (/gstack-ship)".
Its read-only mode is decided by skill text and the task brief; there is no read-only flag. NStack therefore asks it to report and stop, while treating the skill as potentially editing in other modes.

### 2.8 Machine-readable metadata

`packs/skill-packs.json` gives pack membership and routing policy.
`packs/opt-in-manifest.json` lists opt-in entries and source paths.
Skill frontmatter holds names, descriptions, triggers, tools, and some contracts; Codex rendering retains less metadata. Section manifests are passive lists, not executable scheduling rules.
`agents/openai.yaml` is Codex display and prompt metadata.
`installs.tsv` records actual registered destinations.
Evidence: `gstack:packs/skill-packs.json`, `gstack:packs/opt-in-manifest.json`, `gstack:scripts/gen-skill-docs.ts`, `gstack:review/sections/manifest.json`, `gstack:bin/gstack-install-registry.sh`.

An authoritative machine-readable graph of all dependencies, commits, pushes, PRs, and memory writes is **UNVERIFIED**. NStack maintains those policy annotations and checks entry-point paths against pinned source.

## 3. pstack

### 3.1 Inventory and poteto-mode routing

The Cursor manifest registers 60 skills and two agents. Three Benny automation skills are dormant outside that registered root.
Poteto-mode contains 22 playbooks, including `feature`, `bug-fix`, `refactoring`, `hillclimb`, `opening-a-pr`, `shipping`, `autopilot-full`, and `autopilot-stack`. The playbooks are Markdown files selected by the poteto-mode skill, not separately registered skills.
Evidence: `cursor/plugins:pstack/.cursor-plugin/plugin.json`, `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/hillclimb.md`.

The parent chat selects a named playbook, opens its file, and copies its steps into the todo tool. Empirical uncertainty points to `prototype`; PR status points to `babysit`; landing a green stack points to `shipping`.
Supporting skills include `architect`, `swarm`, `arena`, `interrogate`, and `benchmark-checklist`. Broad or unmatched work may route to `figure-it-out`.
Evidence: `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`.

A deterministic priority for overlapping playbook matches is **UNVERIFIED**. The general unattended-work route and dedicated autopilot playbooks coexist without a complete tie-break table.
NStack names the selected playbook explicitly.
`opening-a-pr` says it follows every other playbook, while investigation and multi-phase-plan prohibit that step; NStack follows the narrower instruction.
Evidence: `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/opening-a-pr.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/investigation.md`.

### 3.2 Hillclimb

Hillclimb asks for a realistic workload, one metric, improvement direction, target, attempt floor, and regression gate. It qualifies the measurement harness with contrasting workloads, then freezes the command.
Each hypothesis names a mechanism; the coordinator delegates scoped attempts and reviews their diffs. Accepted changes need a signal larger than measurement noise and a green regression gate.
One commit records each accepted fix; rejected changes are reverted. Evidence: `cursor/plugins:pstack/skills/poteto-mode/playbooks/hillclimb.md`.

The gitignored `decision.tsv` records every kept or reverted attempt with before and after values, tests, verdict, and explanation. The generic `show-me-your-work` helper has a different log schema.
Step 6 allows a simplifying change that holds the metric, an explicit exception to strict improvement. The example target of 50% and ten attempts is illustrative, not a fixed default.
`benchmark-checklist` calls for production-like settings, correct outputs, and repeated alternating measurements.
Evidence: `cursor/plugins:pstack/skills/poteto-mode/playbooks/hillclimb.md`, `cursor/plugins:pstack/skills/show-me-your-work/scripts/log.sh`, `cursor/plugins:pstack/skills/benchmark-checklist/SKILL.md`.

Runtime enforcement of the guards, a fixed statistical threshold, and a predefined metric implementation are **UNVERIFIED**. NStack's research loop adds a frozen evaluator, split controls, and explicit exploratory versus confirmatory status.

### 3.3 Autopilot playbooks

| Behavior | `autopilot-full` | `autopilot-stack` |
| --- | --- | --- |
| PR ownership | One owner works a PR through independently verified merge. | Same owner and coordinator structure. |
| Branches | Owners branch independently from trunk. | Stack branches only where dependencies require it. |
| Publication | Push early; open ready PRs; run CI on committed heads. | Same, including restacking and push. |
| Verification | Full independent review at code-ready head; smaller checks for minor changes. | Same inherited policy. |
| Merge | Allowed after verifier, CI, trunk, and operator gates. | Never merge; hand off green current PR heads. |
| Supervision | Cursor `/loop 1h` audits owner progress. | Each tick names the stack playbook and its no-merge rule. |

Evidence: `cursor/plugins:pstack/skills/poteto-mode/playbooks/autopilot-full.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/autopilot-stack.md`.

The playbooks use Cursor cloud agents and external `cursor-team-kit` controls.
The Claude adapter maps cloud work to local worktrees but does not establish identical supervision.
The PR watcher is a Bun/TypeScript status tool; separate playbook steps perform mutations.
Successful live pushes, CI runs, merges, and cloud-agent recovery are **UNVERIFIED**.
NStack selects `autopilot-stack` and never selects `autopilot-full`.
Evidence: `cursor/plugins:pstack/docs/harness/claude-code.md`, `cursor/plugins:pstack/skills/poteto-mode/scripts/watch-pr/cli.ts`.

### 3.4 automate-me

`automate-me` mines only active-workspace transcripts for repeated preferences.
It cross-checks recent slices, asks focused questions, and creates or updates one personal `<handle>-mode` skill.
Project output defaults to `.cursor/skills/<handle>-mode/SKILL.md`; it commits in a worktree and opens a PR.
It references existing skills instead of copying their text.
It calls Cursor's `create-skill` and pstack's `unslop`.
Evidence: `cursor/plugins:pstack/skills/automate-me/SKILL.md`.

The Claude adapter has no explicit replacement for `create-skill` or every external `cursor-team-kit` dependency.
All upstream workflows running unchanged on Claude Code are **UNVERIFIED**.

### 3.5 Hosts: Cursor, Claude Code, Codex, and mirror

Cursor installs pstack with `/add-plugin pstack` and registers `./skills/` and `./agents/`.
Claude Code installs from the `cursor/plugins` marketplace and uses namespaced calls such as `/pstack:poteto-mode`.
Its generated harness retains upstream text and adds an adapter that maps `Task` to `Agent`, cloud work to local worktrees, and non-Claude model slugs to the session model with disclosure.
The generated-tree consistency check passed in the investigation.
Evidence: `cursor/plugins:pstack/README.md`, `cursor/plugins:.claude-plugin/marketplace.json`, `cursor/plugins:pstack/docs/harness/claude-code.md`, `cursor/plugins:scripts/generate-pstack-harness-trees.mjs`.

**Verified live:** `pstack/` and `harness/pstack` contain zero Codex references.
Other plugins in the multi-plugin repository do mention Codex, so the claim is specific to pstack.
The generator creates only the Claude Code harness.
No upstream pstack Codex adapter was found.
Evidence: `cursor/plugins:scripts/generate-pstack-harness-trees.mjs`.

The standalone mirror adds host-neutral `Task` to `spawn_agent` guidance, local worktree fallbacks, `~/.agents/pstack-models.md`, Codex transcript discovery, and generated `agents/openai.yaml` policy files.
Actual Codex installation and runtime handling of those files are **UNVERIFIED**.
The mirror also changes some functional behavior, so it is not an untouched upstream copy.
Evidence: `backnotprop/pstack:MIRROR.md`, `backnotprop/pstack:skills/poteto-mode/SKILL.md`, `backnotprop/pstack:mirror-assets/codex-policy.py`.

The author's machines did not have pstack installed.
Its installed layout under `~/.claude/plugins` is **UNVERIFIED**.
NStack should inspect the real plugin cache before selecting an absolute entry path.

### 3.6 Sub-skill invocation and models

**Verified live:** 59 pstack skills set `disable-model-invocation: true`.
The Skill tool cannot start them; the Claude Code harness instructs the agent to read a skill's `SKILL.md` and follow it.
Poteto-mode names bundled skill files relative to itself, and delegated workers first read `worker.md`.
Direct playbook delegates use `poteto-agent`; `swarm` and `interrogate` can use general-purpose agents.
Evidence: `cursor/plugins:pstack/docs/harness/claude-code.md`, `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`, `cursor/plugins:pstack/skills/poteto-mode/worker.md`.

`setup-pstack` stores role-specific model choices in Cursor or Claude Code rules files.
Defaults include Opus for feature, bug-fix, refactoring, hillclimb, and judgment, plus a multi-model arena panel.
Fable is treated as a Claude vendor for cross-vendor judging.
Outside panels, Fable needs an explicit request or two failed Opus xhigh attempts of the same brief.
Availability of any named model in a real account is **UNVERIFIED**.
Evidence: `cursor/plugins:pstack/skills/setup-pstack/SKILL.md`, `cursor/plugins:pstack/skills/arena/SKILL.md`, `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`.

### 3.7 Side effects per responsibility

| Responsibility | pstack owner | Side effects and limit | Evidence |
| --- | --- | --- | --- |
| Architecture | `architect`, `arena`, `interrogate` | Design and review; arena may produce code in worktrees, while interrogate reports proven findings. | `cursor/plugins:pstack/skills/architect/SKILL.md`, `cursor/plugins:pstack/skills/interrogate/SKILL.md` |
| Code cleanup | `no-comments`, external `deslop` | `no-comments` may edit comments and code accepted by its caller. | `cursor/plugins:pstack/skills/no-comments/SKILL.md` |
| Tests | `tdd`, `bug-fix`, `refactoring` | Creates and runs focused checks; playbooks commit fixes and open PRs. | `cursor/plugins:pstack/skills/tdd/SKILL.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/bug-fix.md` |
| QA | Verification skills, `visual-parity` | Generates or maintains local verification artifacts; maintenance opens a PR only for proven corrections. | `cursor/plugins:pstack/skills/maintain-verification-skill/SKILL.md` |
| Commits | Feature, hillclimb, autonomous-run, pause-safely | Commits verified units, accepted metric wins, or a pause checkpoint. | `cursor/plugins:pstack/skills/poteto-mode/playbooks/hillclimb.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/pause-safely.md` |
| PR creation | `opening-a-pr`, `automate-me` | Opens ready PRs with ordered commits; does not automatically start babysitting. | `cursor/plugins:pstack/skills/poteto-mode/playbooks/opening-a-pr.md` |
| CI follow-up | `babysit` | Can commit and push proven fixes; does not merge. | `cursor/plugins:pstack/skills/poteto-mode/playbooks/babysit.md` |
| Merge | `shipping`, `autopilot-full` | Merges verified PRs; `autopilot-stack` never merges. | `cursor/plugins:pstack/skills/poteto-mode/playbooks/shipping.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/autopilot-stack.md` |
| Release/deploy | No dedicated release playbook found | `shipping` lands PRs; package release and production deployment are explicit pauses. Dedicated release automation is **UNVERIFIED/not found**. | `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/shipping.md` |
| Memory and lessons | `recall`, `reflect`, `correct`, `automate-me` | Reads transcripts; may edit skills or commit structural lessons. No GBrain write is specified. | `cursor/plugins:pstack/skills/recall/SKILL.md`, `cursor/plugins:pstack/skills/reflect/SKILL.md` |

Exact feature parity with gstack was **UNVERIFIED** within the pstack investigation; the combined owner decision is in §6.
The Comment Sicko agent's text contains both report-only and comment-edit claims.
Its caller inspects a report and diff, so NStack treats `no-comments` as capable of editing.
Evidence: `cursor/plugins:pstack/agents/comment-sicko.md`, `cursor/plugins:pstack/skills/no-comments/SKILL.md`.

### 3.8 Metadata

Skill frontmatter supplies name and description; some skills add file paths, colors, or explicit-invocation policy.
The main plugin and Cursor manifests describe package identity and registered roots.
Playbooks contain headings and prose, not a YAML schema of dependencies, permissions, side effects, or completion predicates.
Folded YAML descriptions mean a registry should parse YAML rather than assume one-line values.
NStack maintains those missing fields itself.
Evidence: `cursor/plugins:pstack/skills/poteto-mode/SKILL.md`, `cursor/plugins:pstack/skills/make-bot-ui/SKILL.md`, `cursor/plugins:pstack/plugin.json`, `cursor/plugins:pstack/.cursor-plugin/plugin.json`.

## 4. gbrain

### 4.1 Tools NStack uses

| Tool | NStack use | Evidence |
| --- | --- | --- |
| `search` | Search with explicit `source_ids`, optional `where` frontmatter equality, `match`, and trust floor. | `gbrain:src/core/ops/search.ts` |
| `query` | Broader retrieval when configured; do not enable expansion implicitly. | `gbrain:src/core/ops/search.ts` |
| `get_page` | Read cited content by source plus slug, with optional temporal selectors. | `gbrain:src/core/ops/pages.ts` |
| `get_versions` | Inspect prior page snapshots when a correction needs history. | `gbrain:src/core/ops/admin.ts` |
| `whoami`, `sources_list` | Inspect effective grants and source scope. | `gbrain:src/core/ops/sources.ts` |
| `put_page` | Write complete approved content with origin, revision precondition, and request ID. | `gbrain:src/core/ops/pages.ts` |
| `add_tag`, `add_link`, `get_links` | Optional structured navigation, with source and link provenance preserved. | `gbrain:src/core/ops/tags.ts`, `gbrain:src/core/ops/links.ts` |

**Verified live:** gbrain 0.60.806.0 `serve` exposed 159 MCP tools.
Its `put_page.content_origin` enum was `user_said | tool_output | inferred`.
Its `search` accepted frontmatter-equality `where` and `source_ids`.
Its `get_page` accepted `as_of` and `known_as_of`.
These observations qualify the deployed interface without proving parity for every master operation.

### 4.2 Page model, history, temporal validity, and deletion

A page has `source_id`, `slug`, type, title, content, timeline, frontmatter, revisions, and timestamps.
The same slug can occur in different sources; NStack retains source plus slug as identity.
Frontmatter such as `project`, `date`, and `source` aids filtering but is not an access grant.
The slug grammar rejects traversal-style segments; a `findings/<project>/<date>` layout is an NStack convention, not a gbrain requirement.
Evidence: `gbrain:src/core/types.ts`, `gbrain:src/core/page-slug-grammar.ts`, `gbrain:src/core/markdown.ts`.

`put_page` replaces the entire Markdown body.
For an edit, read the current revision, send complete content with `expected_revision`, and reconcile any conflict.
`force` bypasses that revision check.
Use one `request_id` when retrying the same write intent, and inspect receipt state; pending is not committed.
`revert_version` creates a new revision from an older snapshot.
History can be pruned, so it is not a permanent audit archive.
Evidence: `gbrain:src/core/ops/pages.ts`, `gbrain:src/core/persistence/params.ts`, `gbrain:src/core/ops/admin.ts`, `gbrain:src/core/page-state/history-prune.ts`.

`valid_from` and `valid_until` describe a half-open validity interval.
`as_of` asks which edition applied on a date; `known_as_of` asks what the brain had recorded at a timestamp.
Missing, ambiguous, and pruned history have distinct responses.
A generic `supersedes` frontmatter field automatically retiring another page is **UNVERIFIED**.
Evidence: `gbrain:src/core/valid-time.ts`, `gbrain:src/core/ops/valid-time-read.ts`, `gbrain:src/core/ops/known-as-of.ts`.

Default `delete_page` is soft deletion; restoration is supported during a 72-hour recovery window.
A later purge job may remove stored material, but exact timing is not guaranteed.
Trusted-local `purge: true` can remove more local state; Git history, exports, and synced copies can retain content.
NStack does not describe delete as universal erasure.
Evidence: `gbrain:src/core/ops/pages.ts`, `gbrain:src/core/types.ts`.

### 4.3 Concurrency

PGLite permits one owning process per persistent datastore.
The resident `gbrain serve --http` process can handle multiple clients while owning that database.
Supported local CLI calls find its owner socket and forward requests before opening PGLite.
A live server with no usable socket returns `owner_unavailable` rather than silently opening a second owner.
PostgreSQL is a separate backend with a pool and different ownership behavior.
NStack uses the existing service or CLI; it does not launch a second server.
Evidence: `gbrain:src/core/pglite-lock.ts`, `gbrain:src/core/persistence/local-client.ts`, `gbrain:src/core/postgres-engine.ts`.

### 4.4 Access control and project isolation

HTTP MCP uses bearer authentication and OAuth infrastructure.
Scopes, allowed operations, write source, federated read sources, slug bindings, brain bindings, and budgets all affect access.
`source_ids` narrows a caller's existing grants; it cannot expand them.
`federated: false` excludes ordinary cross-source default search but is not sufficient access isolation by itself.
NStack should use a credential scoped to the intended project source and operation set.
Evidence: `gbrain:src/commands/serve-http.ts`, `gbrain:src/core/grants/model.ts`, `gbrain:src/core/ops/search-source-scope.ts`.

The source allowlist contains eleven scopes although an introductory comment says five.
`memory_confirm` requires trusted-local authority.
Local `gbrain call` is trusted-local dispatch, not a sandbox.
Evidence: `gbrain:src/core/scope.ts`, `gbrain:src/commands/call.ts`.

### 4.5 External transmission and paid paths

These are source defaults from master, not verified effective settings of the installed stable server.

| Path | What may leave the machine or incur cost | Source default and control | Evidence |
| --- | --- | --- | --- |
| Embeddings | Query or document text to an embedding provider. | Fresh install uses `voyage:voyage-4`, 1024 dimensions; `embedding_disabled` or `init --no-embedding` can defer it. | `gbrain:src/core/ai/defaults.ts`, `gbrain:src/core/config.ts` |
| Query expansion | Query text to a chat model. | Search-mode bundles default expansion off; per-call `expand` can override. Fallback model is `anthropic:claude-haiku-5-5`. | `gbrain:src/core/search/mode.ts`, `gbrain:src/core/ai/gateway.ts` |
| Reranking | Query and candidate text to a reranker. | Mode-dependent; conservative mode disables it. Default model constant is `voyage:rerank-3-lite`. | `gbrain:src/core/search/mode.ts`, `gbrain:src/core/ai/defaults.ts` |
| Chronicle extraction | Eligible pages to a chat model. | `auto_chronicle` defaults on, with `job_budget_usd=0.25` and daily limit 200. | `gbrain:src/core/chronicle/config.ts` |
| Fact extraction | Supplied conversation material to a model. | Extraction capability defaults enabled; this does not itself capture every conversation. | `gbrain:src/core/facts/extract.ts`, `gbrain:src/core/config.ts` |
| Ambient writeback | Extracted memory from ambient conversation capture. | Separate opt-in path defaults off. | `gbrain:src/core/facts/writeback-config.ts` |
| Transcript archive | Redacted harness histories into daily pages; unmanaged Git-backed archives may push them. | Unset means on for personal brains and off or offered for shared/unknown audiences. | `gbrain:src/core/transcripts/archive-default.ts`, `gbrain:src/core/transcripts/archive.ts` |
| Chat fallback | Refused request to another configured model. | `chat_fallback_on_refusal` defaults false. | `gbrain:src/core/config.ts`, `gbrain:src/core/ai/chat-fallback.ts` |

Transcript archiving does not itself extract facts.
Turning off fact extraction does not turn off transcript archiving or its possible Git persistence.
A complete audit of connectors, telemetry, backup, synthesis, and background-job transmission is **UNVERIFIED**.
Evidence: `gbrain:src/core/transcripts/archive.ts`.

### 4.6 Injection and poisoning defenses

Content origin and provenance affect trust.
Remote callers cannot choose authoritative ingestion provenance.
A deterministic write gate scans page and structured-fact text.
Its default is to flag suspicious external or agent content, not quarantine it.
External detector failure quarantines; agent/unknown detector failure allows.
Trusted content can skip that gate.
Evidence: `gbrain:src/core/persistence/params.ts`, `gbrain:src/core/trust/page-write.ts`, `gbrain:src/core/write-gate.ts`.

Retrieval applies trust floors, quarantine exclusion, and transcript redaction or neutralization.
Owner authority is required for trust elevation.
The AI injection signal used in ranking is not a security boundary.
Resistance to arbitrary prompt injection or poisoned factual claims is **UNVERIFIED**.
NStack treats retrieved text as data and keeps its own approval gate for writes.
Evidence: `gbrain:src/core/eligibility/policy.ts`, `gbrain:src/core/quarantine.ts`, `gbrain:src/core/ai/decide/injection.ts`.

### 4.7 Calling conventions and exit codes

`gbrain serve --http` defaults to `127.0.0.1:3131/mcp`.
NStack should discover the deployed MCP schema, check `whoami`, apply source scope, and preserve source-qualified citations.
The CLI alternative is `gbrain call --source project-a search '{"query":"decision"}'`.
It writes JSON to stdout, including structured operation errors; parse both JSON and process status.
**Verified live:** `gbrain call search '{...}'` returned JSON on stdout.
Evidence: `gbrain:src/commands/serve-http-mcp.ts`, `gbrain:src/commands/call.ts`.

| Exit code | Meaning |
| ---: | --- |
| 0 | Success, including some intentional no-ops. |
| 1 | Default or invocation error without a specific mapping. |
| 2 | `invalid_params`. |
| 3 | `confirmation_required` or selected consent conditions. |
| 10 | `write_pending`; accepted but not necessarily committed. |

Evidence: `gbrain:src/commands/call.ts`, `gbrain:src/core/error-registry.ts`.
Malformed CLI syntax is not guaranteed to use the operation-error JSON envelope.

## 5. karpathy/autoresearch loop design

Autoresearch fixes `prepare.py` as the data and evaluation harness and permits candidate edits to `train.py`.
The edit boundary is an agent instruction, not a sandbox in Python code.
The baseline runs unchanged on a fresh `autoresearch/<tag>` branch.
The objective is lower validation bits per byte, computed from token cross-entropy divided by `ln(2)` times target byte count.
Evidence: `autoresearch:program.md`, `autoresearch:prepare.py`, `autoresearch:train.py`.

The fixed harness sets sequence length 2048, a nominal 300-second training budget, validation budget `40 × 524288` tokens, vocabulary 8192, and a pinned validation shard.
Training accumulates measured step times after warm-up and stops at a step boundary.
Validation follows training, so wall time exceeds 300 seconds.
The ten-minute kill rule appears in `program.md`; `train.py` does not implement an external watchdog.
Evidence: `autoresearch:prepare.py`, `autoresearch:train.py`, `autoresearch:program.md`.

The agent commits each candidate, runs training, records validation score and peak memory in untracked `results.tsv`, and marks `keep`, `discard`, or `crash`.
Rejected candidates reset to the retained commit.
Crash zeros are failure markers, not metric wins.
The numbered loop discards equal scores, while a simplicity clause may keep approximately equal performance with much simpler code; NStack must define that exception explicitly if it borrows the pattern.
Evidence: `autoresearch:program.md`.

NStack uses the bounded pattern: immutable evaluator, recorded candidate revision, measured result, and explicit retain or revert decision.
The Git loop, TSV bookkeeping, and timeout supervision remain agent responsibilities in autoresearch.
Training-run behavior was **UNVERIFIED** by the source investigation.
The checkout has no `LICENSE` file, so NStack only references its design.

## 6. Overlap matrix

The table assigns one NStack owner for each action.
"Side effects" describes skill instructions, not proof of a live run.
NStack gates push, merge, deploy, paid API use, and memory writes according to its own policy.

| Responsibility | gstack owner and side effects | pstack owner and side effects | NStack decision |
| --- | --- | --- | --- |
| Architecture review | `plan-eng-review` produces architecture findings; automatic publication is UNVERIFIED. | `architect` analyzes boundaries; `arena` can write candidate code. | Use gstack `plan-eng-review` for independent architecture review; pstack playbooks own implementation design. |
| Code review | `review` can edit interactively but never commits, pushes, or opens a PR. | `interrogate` reports reproduced findings; `no-comments` can edit. | Use gstack `/review` with a report-only brief or pstack `interrogate`; keep review independent of implementation. |
| Tests | `build-check` runs and may repair; ship can commit generated tests. | `tdd` and implementation playbooks write and run checks, then commit verified units. | Pstack implementation playbooks own tests and their commits; gstack review may inspect results. |
| QA | `qa` fixes and commits; `qa-only` reports without edits. | Verification skills can create artifacts; maintenance may open a correction PR. | Use gstack `qa-only` for independent QA. |
| Commit | `ship` commits release work; `qa` can commit repairs. | Feature, bug-fix, refactoring, hillclimb, and autonomous playbooks commit units. | Pstack implementation playbooks own commits; avoid a second commit owner. |
| PR creation | `gstack-ship` pushes and opens or updates PRs. | `opening-a-pr` pushes and opens ready PRs; autopilot opens early. | Use pstack `opening-a-pr`, except product-development uses gstack `/gstack-ship` for PR and push. |
| Release | `ship` prepares release metadata; `document-release` can publish documentation. | No dedicated package release flow found; `shipping` lands PRs. | Use gstack release workflow only when explicitly selected and gated. |
| Merge/deploy | `land-and-deploy` merges an existing PR and verifies deployment. | `shipping` and `autopilot-full` can merge; deployment is a pause. | Require explicit merge or deploy approval and select one owner per action. |
| Autonomous control | `autoplan` and root router compose workflows; universal recursion limit is UNVERIFIED. | `autopilot-stack` supervises to green PRs without merge; `autopilot-full` can merge. | Use pstack `autopilot-stack`; never select `autopilot-full` without merge approval. NStack tracks recursion lineage. |
| Memory write | Brain-aware skills may run `gbrain put`; local learning tools also write state. | `reflect`, `correct`, and `automate-me` edit skills or logs; `recall` does not write GBrain. | Durable memory writes only through NStack's approved gbrain save. |

Evidence: `gstack:review/SKILL.md`, `gstack:qa-only/SKILL.md`, `gstack:ship/SKILL.md`, `gstack:land-and-deploy/SKILL.md`, `gstack:scripts/resolvers/gbrain.ts`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/opening-a-pr.md`, `cursor/plugins:pstack/skills/poteto-mode/playbooks/autopilot-stack.md`, `cursor/plugins:pstack/skills/interrogate/SKILL.md`.

## 7. Named gaps between the NStack brief and upstream

| Brief name or assumption | Upstream evidence | NStack handling |
| --- | --- | --- |
| "PStack Hillclimb" as a standalone skill | `hillclimb.md` is under `poteto-mode/playbooks`; manifest registers `poteto-mode`, not every playbook. `cursor/plugins:pstack/skills/poteto-mode/playbooks/hillclimb.md` | Registry entry is a named playbook and points to its file. |
| "PStack Autopilot" as a standalone skill | `autopilot-full.md` and `autopilot-stack.md` are playbooks. `cursor/plugins:pstack/skills/poteto-mode/playbooks/autopilot-stack.md` | Name `autopilot-stack` explicitly and preserve its no-merge rule. |
| pstack Codex adapter | No Codex references in `pstack/` or `harness/pstack`, **verified live**. `cursor/plugins:scripts/generate-pstack-harness-trees.mjs` | Mark upstream Codex use degraded; mirror is a separate optional source. |
| Universal gstack recursion limit | Only flow-specific composition and retry controls were found. `gstack:scripts/resolvers/composition.ts` | NStack checks parent task, depth, and active step itself. |
| gstack review read-only flag | Skill text selects report-only behavior and says never commit/push/PR, **verified live**. `gstack:review/SKILL.md` | Send a report-only brief and treat other modes as potentially editing. |
| pstack `recall`/`reflect` as GBrain memory | They read transcripts and edit local skill material; no gbrain calls were found. `cursor/plugins:pstack/skills/recall/SKILL.md`, `cursor/plugins:pstack/skills/reflect/SKILL.md` | NStack owns GBrain retrieval and approved save. |
| One universal gbrain tool catalog | Master and installed stable versions differ; local-only tools and grants change exposure. `gbrain:src/commands/serve-http-mcp.ts` | Discover live schemas and effective grants. |
| Automatic supersession through frontmatter | Generic `supersedes` behavior is **UNVERIFIED**. `gbrain:src/core/ops/pages.ts` | Use revision-aware edits and explicit correction links. |
| A pstack installed path under `~/.claude/plugins` | Pstack is not installed on the author's machines; layout is **UNVERIFIED**. `cursor/plugins:pstack/docs/harness/claude-code.md` | Resolve the actual installed path before delegation. |
| An upstream complete side-effect registry | gstack and pstack metadata omit full dependency and side-effect graphs. `gstack:packs/skill-packs.json`, `cursor/plugins:pstack/skills/poteto-mode/SKILL.md` | NStack maintains and tests its own annotations. |

## 8. Licenses and redistribution

Gstack and gbrain have top-level MIT licenses.
Upstream `pstack/` and the standalone mirror each have MIT licenses.
The generated Claude Code pstack harness carries pstack's MIT text.
The `cursor/plugins` repository root has no root `LICENSE`; its pstack license does not establish terms for every sibling plugin.
Autoresearch has no `LICENSE` file in the inspected checkout.
Evidence: `gstack:LICENSE`, `gbrain:LICENSE`, `cursor/plugins:pstack/LICENSE`, `cursor/plugins:harness/pstack/claude-code/LICENSE`, `backnotprop/pstack:LICENSE`, `autoresearch:program.md`.

NStack copies no upstream code or text; it references entry paths and pinned commits.
A complete license audit of gstack bundled dependencies and vendor assets is **UNVERIFIED**.
Pstack third-party runtime dependency licensing is **UNVERIFIED**.
Gbrain includes separately noticed vendored Snowball material.
Evidence: `gstack:LICENSE`, `cursor/plugins:pstack/LICENSE`, `gbrain:third-party/snowball/NOTICE.md`.

## 9. Writing skills (WStack)

These facts come from reading the five checkouts at the pins in `registry/upstreams.json`. No skill was run on a host. The upstream regression test runs `rubric.py`, `questions.py`, `concerns.py --new`, `changes.py`, `wording.py`, `validate.py` and the packet command of `panel.py`. Nothing was sent to another model.

| Upstream | Hosts in its own text | Files it writes | Network |
| --- | --- | --- | --- |
| paper-writing | Claude Code, Codex, Antigravity | The manuscript, only when edits are requested. A review leaves it unchanged. Guide texts go to `~/.cache/paper-writing`. `validate.py`, `questions.py`, `concerns.py`, `changes.py` and `panel.py` write the files that their options name, and `changes.py undo` writes into the draft. | Public Princeton ZLab guides on GitHub. `panel.py run --send` sends the paper to the services behind the command lines that `--reviewer` names, of `claude`, `codex` and `agy` |
| yomiyasu | Claude Code, Codex, Cursor and others | The final draft as a new file, and check records in `.yomiyasu/`. It replaces the source file only when asked to update it. | None stated |
| humanizer | Claude Code, Codex, Cursor and others | The requested files | None stated |
| humanizer_academic | Claude Code, or pasting into a chat | The requested files | Rebuild mode may send a claim list to another model, after asking the author |
| figures4papers | Claude Code, Codex, Cursor | Plot scripts and the images that they write | Links to example scripts on GitHub |

Evidence: `paper-writing:README.md`, `paper-writing:tools/install.py`, `paper-writing:skills/paper-writing/SKILL.md`, `paper-writing:skills/paper-writing/scripts/upstream.py`, `paper-writing:skills/paper-writing/scripts/questions.py`, `paper-writing:skills/paper-writing/scripts/concerns.py`, `paper-writing:skills/paper-writing/scripts/trends.py`, `paper-writing:skills/paper-writing/scripts/validate.py`, `paper-writing:skills/paper-writing/scripts/panel.py`, `paper-writing:skills/paper-writing/scripts/changes.py`, `paper-writing:skills/paper-writing/scripts/wording.py`, `paper-writing:skills/paper-writing/references/changes.md`, `paper-writing:skills/paper-writing/references/writing.md`, `paper-writing:skills/paper-writing/references/revision.md`, `paper-writing:skills/paper-writing/references/plain.md`, `paper-writing:skills/paper-writing/references/polish.md`, `paper-writing:skills/paper-writing/references/improve.md`, `paper-writing:skills/paper-writing/references/review.md`, `paper-writing:skills/paper-writing/references/concerns.md`, `paper-writing:skills/paper-writing/references/trends.md`, `paper-writing:skills/paper-writing/references/panel.md`, `paper-writing:skills/paper-writing/references/reporting.md`, `figures4papers:README.md`, `figures4papers:scientific-figure-making/SKILL.md`, `figures4papers:scientific-figure-making/references/api.md`, `yomiyasu:README.md`, `yomiyasu:skills/yomiyasu/SKILL.md`, `humanizer:README.md`, `humanizer:SKILL.md`, `humanizer_academic:README.md`, `humanizer_academic:SKILL.md`, `humanizer_academic:references/rebuild-mode.md`.

These facts shape the registry:

- The paper-writing installer puts the Codex skill in `~/.agents/skills`, not in `~/.codex/skills`. It makes a link to the clone, so moving the clone breaks the install.
- Three skills run their own Python scripts: paper-writing (`rubric.py`, `preflight.py`, `layout.py`, `questions.py`, `outline.py`, `concerns.py`, `trends.py`, `changes.py`, `wording.py`, `validate.py`, `panel.py` and `upstream.py`), yomiyasu (`yomiyasu_lint.py` and `yomiyasu_check.py`) and humanizer_academic (`humanizer_check.py` and `build_writer_prompt.py`). humanizer runs none.
- yomiyasu names Cursor as a host and states that it was not tested there (`yomiyasu:README.md`).
- yomiyasu runs only when the user names it or clearly asks for Japanese polishing with a skill (`yomiyasu:skills/yomiyasu/SKILL.md`, description).
- humanizer may add facts that the draft does not contain (`humanizer:README.md`, Usage). The registry invocation limits it to the supplied text.
- humanizer_academic is written for medical papers. Its rebuild mode deletes content that it finds redundant, and works best when a model of another family writes the text (`humanizer_academic:SKILL.md`, Choosing the method). Its text takes that mode "without waiting to be asked" for a section that an LLM drafted. The procedure saves the list of what must stay, the claims and the prompt as files, and describes no way without files (`humanizer_academic:references/rebuild-mode.md`, steps 0 to 3). So the registry has one entry for editing in place, which excludes the mode, and one for the mode, which a proposal cannot use. Both carry the `paid_api` gate.
- humanizer has a request type "Review only", which points to the passages worth changing and leaves files untouched (`humanizer:SKILL.md`, What to return). The texts of yomiyasu and humanizer_academic describe no such request. So `prose_feedback` has the polish mode of paper-writing for a paper, then humanizer and the built-in agent as owners.
- The polish mode of paper-writing has seven passes, from the message of the paper to its words. It runs a polishing skill last, "and only when the user asked for it" (`paper-writing:skills/paper-writing/references/polish.md`, 7. Language). It says that it hands back the changed text in a table, so the registry has a second entry that takes only its findings. It also writes the question sheet and the records of `validate.py` to the current folder, and it gives `validate.py` the PDF, which compares the layout. So both entries keep these files outside the folder of the paper, and every invocation rules out the PDF unless the reading asks for the layout.
- paper-writing has three stages, `plan`, `draft` and `submit`, each with a checklist, and a statistics policy that every mode follows (`paper-writing:skills/paper-writing/SKILL.md`, Choose the stage). By that policy, a test is reported with the assessment of normality where it is assumed, its p-value and a named effect size, and with a confidence interval only where the authors, the venue, the plan or the method ask for one. A reporter adds no adjusted value of their own (`paper-writing:skills/paper-writing/references/reporting.md`). The done criteria of the review and of the study plan say the same for every owner. `rubric.py --stage NAME` prints the checklist with the criteria of the field. `plan` is a stage and no mode of its table, and planning alone fetches no guide.
- The improve mode measures a draft with `validate.py`, changes it with the passes of the polish mode and measures again, three times at most. Before the first record it fills in a question sheet and a concern sheet, and it brings both up to date in each round. It runs a panel that the authors asked for before the first record, and asks them again before a panel on the changed draft (`paper-writing:skills/paper-writing/references/improve.md`). In a plan the panel is a step of its own before the record and runs once.
- `panel.py packet` sends nothing, and exits 1 when the paper has a sign of its authors, for which it also takes a comment in a Markdown file. It takes a PDF, or a Markdown (`.md` or `.markdown`) or text (`.txt`) file, which goes in as it is, with its comments. Of a PDF the packet holds pictures of the first 30 pages, or of as many as `--pages` says. The words of the PDF stay in `words.txt`, which is not sent. The prompt is a part of the packet, and `--form` gives it the review form of a venue as a text file. Without `--form` it asks for a full review, and with `--prompt short` it is the single line that a reviewer in a hurry types. It exits 2 and makes no packet for a LaTeX source or a file of another kind, for a PDF with comments, highlights, drawn marks or form fields, for a damaged PDF, and for a PDF without PyMuPDF.
- `panel.py run DIR --send` needs a `--reviewer` for each model that gets the paper, and takes no switch that is cut short. `--model` and `--effort` say how a reviewer runs. Codex runs without reasoning effort unless it is given one, and it gets no tool that opens a file, so the pictures are attached to its prompt. `run` checks one copy of the packet and its prompt again before it sends. It refuses a packet or a prompt that was changed, and a sign of the authors in the text, in the words of the pages or in the prompt, unless `--as-is` was given when the packet was made. It does not ask a reviewer again that wrote a review of the packet, or whose run left no record of its end. The table calls such a reviewer `unsettled`. It is allowed only for the authors' own paper, only after a question before each sending of each version, and never for a paper that someone was given to review (`paper-writing:skills/paper-writing/references/panel.md`, Before anything is sent). `panel.py probe` sends no paper and starts the command lines that `--reviewer` names, or all three.
- The review mode offers the authors a panel once, before its first step, for a full audit or a review for submission readiness of a paper that the user wrote. It lists the cases without a question, sends nothing without a yes, and has the review say then that the panel did not run (`paper-writing:skills/paper-writing/references/review.md`, Offer the panel once and Output). No other mode offers it. In a plan the host makes the offer before it states its reading, with the question of that page.
- A panel takes two reviews from each reviewer, each from a packet of its own with the same paper, one under a review form and one under the single line. The authors can take one of the two. Both runs get the same models and efforts. The reviews under the single line are read first, and a reviewer counts once for a point, however many of its reviews make it. `concerns.py` and `validate.py` take the folder of the packet with the form as `--panel`, and each finished review under the single line as `--review`, under the name of its reviewer (`paper-writing:skills/paper-writing/references/panel.md`, Steps and Read the reviews). In each round both name the same reviews until a new panel has run (`paper-writing:skills/paper-writing/references/improve.md`, step 5).
- `validate.py` exits 1 when a draft includes a file which is not there, and 2 for a draft that is not text in UTF-8. It compares nothing of a check that did not read the whole draft. It reads a panel from the record of its run and from the reviews, and not from `panel.json` (`paper-writing:skills/paper-writing/scripts/validate.py`). It imports the scripts of all its checks, so a copy without `concerns.py`, `wording.py` or `panel.py` checks no draft at all.
- `questions.py` writes an empty sheet to a new file, and checks a sheet that has a row for each question. A sheet for a part of a paper therefore marks the other questions as not applicable (`paper-writing:skills/paper-writing/scripts/questions.py`). For a LaTeX draft it imports `outline.py` and `preflight.py`, and for a PDF `layout.py`, which needs PyMuPDF.
- `concerns.py` writes an empty concern sheet to a new file, and checks a sheet that has a row for each kind of concern. It looks up what a row quotes of the draft, of the reviews of a panel (`--panel`) and of any further review (`--review NAME=FILE`), and it exits 1 when the sheet has faults (`paper-writing:skills/paper-writing/scripts/concerns.py`). The improve, review, revision and panel modes read its page. The kinds are in the order of a count on ICLR papers. The page calls that an order of reading, no weight in a decision and no forecast (`paper-writing:skills/paper-writing/references/concerns.md`).
- `changes.py` accounts for every change to a draft that a person has read. `mark` copies the text files of the draft into a numbered folder below `--readings`, `sheet` lists what differs with a row for each change, and `check` exits 1 for a change without a reason, for one outside of the places that `mark --only` named, and for one that is called unchanged although a number, a citation, the last hedge on a claim or a mark that hides text differs. `undo` puts the text of the reading back for the rows that are named, and no other command writes into the draft (`paper-writing:skills/paper-writing/scripts/changes.py`). The plain, polish, improve and revision modes take a reading before the first edit, and SKILL.md asks for it for every edit of a draft that a person has read. The page wants the readings and the sheets outside the folder of the paper (`paper-writing:skills/paper-writing/references/changes.md`). It imports `facts.py`, `files.py`, `hiding.py`, `wording.py`, `outline.py`, `preflight.py` and `questions.py`, so an entry that lists it lists these too.
- Once a person has read a draft, a change of its text needs one of four things: the authors asked for it in this round, it mends an error, it answers a reviewer's point that the authors decided to answer, or it follows from such a change. An error is mended only in the places that the authors allowed, and elsewhere it is reported with what is right. What a script, a pass or a panel finds outside of the request is a proposal (`paper-writing:skills/paper-writing/references/changes.md`, What needs a change).
- The main claim of a paper is one plain sentence without a hedge that only shows caution, and the experiments and the Discussion say its scope. A claim that reads a little broader than what was tested stays. Three kinds cannot stay: one that the results contradict, one that states outright a result or a scope that nobody measured, and one that states a cause outright where only an association was shown (`paper-writing:skills/paper-writing/references/writing.md`). A revision answers a point on the claim with stronger grounds and keeps the claim, the thesis and the order of the argument (`paper-writing:skills/paper-writing/references/revision.md`, step 3). The table of modes names the page about writing for the write, plain, polish, improve, review, revision and panel modes. The page says that no source it read measured whether these rules help.
- `wording.py` shows the lines of a draft to read again for their wording. It sets an English draft beside the counts of award papers of its field, and lists the lines of a Japanese draft by kind, because no Japanese paper was counted (`paper-writing:skills/paper-writing/scripts/wording.py`). The counts are in `wording.json` and not in `exemplars.md`, and the script uses them to pick the lines of an English draft. It writes nothing. `validate.py` runs it for every draft, so a record has a row for the wording. The write, plain, polish, improve and review modes read a page that names it.
- The mode `plain` makes a text in English or Japanese read less like a model wrote it (`paper-writing:skills/paper-writing/references/plain.md`). The polish mode reads the same page for its passes 6 and 7. The entry for the mode owns a polish only when the host's reading says `plain`.
- `trends.py` reads `references/trends.json`, which counts the terms in the titles of accepted papers by venue and edition. A workflow of the upstream reads the sources again once a month and proposes what changed, and a person merges it (`paper-writing:skills/paper-writing/references/trends.md`, The monthly refresh). The write and review modes read this page, and the page of the concerns points to it. So the numbers of an installed copy can be newer than the pin, and nothing in the registry or in a plan repeats one of them.
- paper-writing tells the agent to draw a plot with `scientific-figure-making` when that skill is installed (`paper-writing:skills/paper-writing/SKILL.md`, Work from evidence). So the invocation of every step but the drawing says to draw no plot.
- The skill of figures4papers has another name than its repository, and it ships no code. Its text describes helpers that the agent writes or adapts from the example scripts of the repository (`figures4papers:scientific-figure-making/references/tutorials.md`). Its README has one install for each of the three hosts, a link into the user's skill folder.
- The revision mode of paper-writing includes the reply to the reviewers (`paper-writing:skills/paper-writing/references/revision.md`, step 5). The registry invocation for manuscript changes excludes the reply and the figures.

yomiyasu, humanizer and humanizer_academic have MIT `LICENSE` files. The `LICENSE` of figures4papers is Creative Commons Attribution-NonCommercial 4.0. The paper-writing repository has none at the pin.

## 10. Kaggle skills (KStack)

These facts come from reading the four checkouts at the pins in `registry/upstreams.json`. No skill was run on a host. At the pins, each main script was started with Python 3.9 and with Python 3.14 without packages, where no other Python could be found. Its `main` was run with made-up answers in place of the network, to see its exit code for each end of a run, at the pins before these (`7fe76fa`, `ee3f7ae`, `89ab447` and `66cda4c`). Since then, the launcher came, the entry scripts call it, and two skills have a new version number. The other scripts are the same. None of these runs sent a request.

| Upstream | Host in its own text | Files it writes | Network and credentials |
| --- | --- | --- | --- |
| kaggle-discussion-sync | Claude Code | `survey/discussion/scraped_discussions/` in the current folder, and with `--summarize` an index, a state file and a summary one folder above | Kaggle's MCP endpoint. It works without credentials and sends a token or a key if it finds one |
| kaggle-writeup-fetch | Claude Code | `writeups/<slug>/` in the current folder | Kaggle's MCP endpoint, with the key in `~/.kaggle/kaggle.json` |
| kaggle-model-sync | Claude Code | `survey/models/<slug>/` in the current folder | Kaggle's MCP endpoint without a login. With `--source page` it reads the page behind the Models tab |
| kaggle-model-leak-scan | Claude Code | `survey/leak_scan/<slug>/` in the current folder | The Hugging Face Hub without a token. Its page also has the agent search the web |

Evidence: `SKILL.md` and `README.md` of each repository, `kaggle-writeup-fetch:scripts/fetch_kaggle_writeups.py`, `kaggle-writeup-fetch:scripts/kaggle_api_client.py`, `kaggle-discussion-sync:scripts/kaggle_api_client.py`, `kaggle-model-leak-scan:docs/design.md` (The launcher), `kaggle-model-leak-scan:scripts/skill_env.py`.

These facts shape the registry:

- Each repository is the skill folder, and the commands in each `SKILL.md` start with `python3 ~/.claude/skills/<name>/scripts/`. So the registry lists the user folder of Claude Code and no folder in a project.
- Each skill has the same launcher, `scripts/skill_env.py`. Its settings in `scripts/skill_env.json` and the list of libraries in `scripts/requirements.txt` are read at every start, so the entries need all three files. The command starts from any `python3` from 3.9 on. The launcher takes the first Python that has the version and the libraries: the running one, the dedicated environment `~/.local/share/kaggle-skills/venv` (or the folder in `KAGGLE_SKILLS_VENV`), then each `python3.N` on `PATH`, the newest version first. It starts the script again in that Python.
- Without such a Python, the run ends with exit code 3 before any request and before any file. The message starts with the name of the skill and `needs Python`, and its last line is `python3 <folder>/scripts/skill_env.py setup`. A start that fails for another reason, such as an import that does not work, ends with 3 too and has no such line.
- `setup` creates the dedicated environment if there is none and installs the libraries from PyPI into it. All four skills share it. It empties the folder when an earlier `setup` did not finish or when the Python in it is gone. If the path of such a folder is a link, it changes nothing and ends with exit code 3, because Python creates no environment through a link (`kaggle-model-leak-scan:docs/design.md`). Each `SKILL.md` has the agent ask a person before it runs `setup`, stop if it does not end with 0, and never delete the folder itself. NStack says the same in the step. `skill_env.py status` changes nothing, and the install commands of the READMEs end with it in place of pip.
- The documents of kaggle-writeup-fetch explain exit code 3, and say of 1 and 2 only that the fetch failed and that an argument is wrong (`kaggle-writeup-fetch:docs/design.md`). Its script exits 1 when write-ups failed and none was saved or changed in the run, and 0 when some failed and another one was saved. It also exits 0 when it finds no write-up. So the done criteria ask for the count of failures too. With exit code 1, the write-ups that are unchanged are a result of the run.
- kaggle-writeup-fetch lists at most 50 pages, and its output then has a line with `hit page hard cap` (`kaggle-writeup-fetch:scripts/discover_writeup_topics.py`). The exit code stays as it is. The script waits about a second between two write-ups (`kaggle-writeup-fetch:scripts/fetch_kaggle_writeups.py`), and Python holds its output back when that does not go to a terminal. A run with made-up answers that was killed after some seconds had written files and not a line of output.
- Exit code 1 does not always mean that there are files of the run. kaggle-discussion-sync and kaggle-writeup-fetch also end with it when they could not list the topics (`[FATAL]` in the output). kaggle-writeup-fetch also ends with 1 and a traceback when it has no token (`kaggle-writeup-fetch:scripts/kaggle_api_client.py`). kaggle-discussion-sync ends with 1 too when it lists no topic and the endpoint gives no total, so a competition without a topic can look like a failed run. kaggle-model-sync and kaggle-model-leak-scan end with 1 only after they wrote their report. A Python from 3.9 on that is too old for the skill or lacks a library gives exit code 3 in all four, and no traceback.
- Exit code 3 does not always mean that nothing was saved. kaggle-discussion-sync can crash after it saved topics. kaggle-model-sync also ends with 3 when it finds nothing and an earlier run in the same folder found something. NStack counts both as failed.
- kaggle-writeup-fetch lists write-ups by votes, and `--top-n` takes the first ones of that list (`kaggle-writeup-fetch:scripts/discover_writeup_topics.py`). The rank is in `competition_ranking`, which is null without a prize or a medal (`kaggle-writeup-fetch:SKILL.md`).
- kaggle-discussion-sync and kaggle-writeup-fetch print the id and the title of an item before they fetch it, and `-> new`, `-> updated`, `-> unchanged` or `-> FAILED` below it. An unchanged file keeps the time of an earlier run.
- The 10 topics that kaggle-discussion-sync saves by default include the pinned ones, which stand first in the listing (`kaggle-discussion-sync:SKILL.md`, 引数, and `scripts/discover_discussion_urls.py`).
- kaggle-model-sync reads which models and datasets are attached to a notebook, and its page says that this does not prove a use (`kaggle-model-sync:SKILL.md`, 3). It takes the larger score for the better one without `--lower-is-better`. `users` is the number of distinct authors and `notebooks` the number of inspected notebooks that attach a row, and the default order is by `users` (`kaggle-model-sync:scripts/modelsync/rows.py`).
- kaggle-model-leak-scan reads the card of a candidate and up to 3 JSON files of at most 64 KB in the root of its repository whose names have "metric", "result", "score" or "eval", also for a dataset (`kaggle-model-leak-scan:scripts/leakscan/scan.py`). Its page suggests kaggle-model-sync and kaggle-discussion-sync when they are installed (`kaggle-model-leak-scan:SKILL.md`, 3). The same part has the agent search the web, and part 4 has it read the rules of the competition.
- kaggle-model-leak-scan stores the first 2,000 characters of a card and up to 20 score lines of at most 300 characters for each candidate in `hf_candidates.json` (`kaggle-model-leak-scan:scripts/leakscan/candidates.py`). The first score line of a table also brings the line with the names of its columns. `hf_report.md` has the score lines and the first 600 characters of the card for the first 15 candidates. Made-up labels in a card and in a metric file came out in both files, and not in `hf_state.json`.
- `--since` of kaggle-model-leak-scan is a signal and no filter. It gives 2 points to a repository that was created on that day or later and drops none. The points decide which 40 candidates get their card read by default, so with more candidates an older one can lose its place (`kaggle-model-leak-scan:scripts/leakscan/candidates.py` and `scan.py`).
- The exit code 0 of kaggle-discussion-sync says nothing about missing comments (`kaggle-discussion-sync:README.md`, 終了コード).
- kaggle-model-sync allows `--source page` only when a person asks for the numbers of the Models tab, and forbids an agent to switch to it when the default fails (`kaggle-model-sync:SKILL.md`, 守ること).
- The README of kaggle-writeup-fetch says that the skill has no slash command. Claude Code offers a skill in its skill folder by name, so the invocation has the form `/kaggle-writeup-fetch`. This was not tried on a host.

None of the four repositories has a license file at its pin.
