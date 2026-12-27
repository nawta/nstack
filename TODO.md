# TODO

## Done (0.1.0 MVP)

- Phases 1 and 2 of the design brief, plus the Phase 3 to 5 items marked done in docs/roadmap.md.

## Next

- Install pstack (`/plugin marketplace add cursor/plugins`, `/plugin install pstack@cursor-plugins`) and run a real Claude Code task through the pstack playbooks. pstack steps have only been tested with fake installs.
- The skill should make the agent record events as each step runs. Claude Code recorded them all at the end and skipped `budget check` and `memory propose`.
- Run the benchmark study (docs/roadmap.md Phase 5). This needs the user's approval because it uses paid model quota.
- RStack novelty-check, statistical-review, paper-review, research-retro.
- Move the pin of paper-writing to the merge commit when its branch lands, and then take the note about the branch out of README.md.
- Run a writing plan on a real host with figures4papers, yomiyasu, humanizer and humanizer_academic installed. The runs so far had an earlier paper-writing skill only. No step used the other four, no `paid_api` gate was met, and no host has run the polish mode, the questions step, the drawing step, a `paper-plan`, the record, the rounds, the packet or the panel.
- Decide whether the reading of a review should say whose paper it is. Today `panel` says it together with the wish for a panel, and the packet step leaves it to the agent.
- Measure how well a host fills in the reading, on requests that it has not seen. Six runs on three requests are all there is, and no test can cover this, because NStack cannot check whether a reading is right.
- Warn when a skill that the user named fits a step and another named skill owns it, and when `rebuild` falls back to another mode. The plan gives only the reason in the step, or nothing.
- Let `gate check` for a closed task name `reopen` in every case, and `approve` for a task that is blocked by its budget say that the task still needs `reopen`. `gate check` exits 3 when approvals are missing and 1 when none is.
- Decide whether a code review needs findings, whether test results need content, and whether only the user can approve a push or a pull request. These gaps are from 0.1.0, and docs/architecture.md lists them under "Which checks are advisory".
- GPU sampling for budgets; CI.

## For the user

- Approve pushing the branch feat/mvp-orchestrator and opening a PR.
- Decide whether to install NStack at user scope (`./install.sh --host both --scope user`).
