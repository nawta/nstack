# Changelog

## Unreleased

- Add WStack, a provider for four pinned writing skills: paper-writing, yomiyasu, humanizer and humanizer_academic.
- Add the task types `paper-draft`, `paper-figures`, `paper-review`, `paper-revision` and `prose-polish`, classified in English and Japanese.
- Detect the writing skills for each host at user, project and plugin scope. A plan lists missing skills with the upstream install command, and `doctor` reports what is installed.
- Writing steps carry `side_effects`, and `reason` says why a preferred skill was not used.
- Add `providers.wstack.enabled`. The `minimal` profile turns it off.
- The research `paper_review` step uses the paper-writing review when that skill is installed. The `rstack-paper-review` placeholder is removed. A copy that 0.1.0 installed stays in place until you run `nstack uninstall`.
- `registry validate` checks the writing entries, the matrix test covers every registry entry, and `scripts/check_upstreams.sh` covers every upstream that a registry path points into.

## 0.1.0 - 2026-12-06

- Add task planning, policy checks, state, adapters and install commands.
- Add RStack experiment records, frozen evaluator checks and reproducibility capture.
- Add parallel waves, worktrees, advisory locks and workflow retro proposals.
- Add benchmark fixtures and a quota-gated runner. No benchmark results are published.
