# TODO

## Done (0.1.0 MVP)

- Phases 1 and 2 of the design brief, plus the Phase 3 to 5 items marked done in docs/roadmap.md.

## Next

- Install pstack (`/plugin marketplace add cursor/plugins`, `/plugin install pstack@cursor-plugins`) and run a real Claude Code task through the pstack playbooks. pstack steps have only been tested with fake installs.
- The skill should make the agent record events as each step runs. Claude Code recorded them all at the end and skipped `budget check` and `memory propose`.
- Run the benchmark study (docs/roadmap.md Phase 5). This needs the user's approval because it uses paid model quota.
- RStack novelty-check, statistical-review, paper-review, research-retro.
- Run a writing plan on a real host with yomiyasu, humanizer and humanizer_academic installed. The runs so far had the paper-writing skill only, so no step used the other three and no `paid_api` gate was met.
- Measure how well a host fills in the reading, on requests that it has not seen. Six runs on three requests are all there is, and no test can cover this, because NStack cannot check whether a reading is right.
- Record in a saved task which version checked its plan, and compare its editing grants with the reading before a step starts. A reading of the present form that somebody wrote into a task of an earlier version counts as checked now.
- Warn when a skill that the user named fits a step and another named skill owns it, and when `rebuild` falls back to another mode. The plan gives only the reason in the step, or nothing.
- Say in docs/architecture.md that `approve` works for a task that is blocked by its budget, and let `gate check` for a closed task name `reopen` in every case. It exits 3 when approvals are missing and 1 when none is.
- Decide whether a code review needs findings, whether test results need content, and whether only the user can approve a push or a pull request. These gaps are from 0.1.0, and docs/architecture.md lists them under "Which checks are advisory".
- GPU sampling for budgets; CI.

## For the user

- Approve pushing the branch feat/mvp-orchestrator and opening a PR.
- Decide whether to install NStack at user scope (`./install.sh --host both --scope user`).
