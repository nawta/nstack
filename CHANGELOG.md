# Changelog

## Unreleased

- Add WStack, a provider for four pinned writing skills: paper-writing, yomiyasu, humanizer and humanizer_academic.
- Add the task types `paper-draft`, `paper-figures`, `paper-review`, `paper-revision` and `prose-polish`, classified in English and Japanese.
- Find the writing skills in the folders that `registry/upstreams.json` lists for each host and scope. An entry whose own file is missing from an installed copy is unavailable, and the plan names the file. A plan lists missing skills with the upstream install command. `doctor` reports each copy and whether its version or commit matches the pin.
- Give each writing capability done criteria that the skill and its built-in fallback share. Every figure step includes the teaser check.
- Writing steps carry `side_effects` and `evidence`, and `reason` says why a preferred skill was not used.
- Read what a request rules out, in English and Japanese. If it rules out edits, every editing step of a writing plan reports the proposed text. A skill that the request refuses is never attached.
- Keep the type of software requests that name a paper, a review or a writing skill, such as "Fix the crash in pre-submission review".
- Run yomiyasu only when the request names it or asks for Japanese polishing with a skill, as its upstream requires. It is `degraded` on Cursor, where its upstream has not tested it.
- Add the `paid_api` gate to every step whose owner can hand text to another model. humanizer_academic is the only such owner.
- Add `providers.wstack.enabled`. The `minimal` profile turns it off.
- The research `paper_review` step uses the paper-writing review when that skill is installed. The `rstack-paper-review` placeholder is removed. A copy that 0.1.0 installed stays in place until you run `nstack uninstall`.
- `registry validate` checks the writing entries and rejects a writing upstream with no 40-character pin, no license key, or a host with neither locations nor a reason. The matrix test covers every registry entry, and `scripts/check_upstreams.sh` covers every upstream that a registry path points into.

## 0.1.0 - 2026-12-06

- Add task planning, policy checks, state, adapters and install commands.
- Add RStack experiment records, frozen evaluator checks and reproducibility capture.
- Add parallel waves, worktrees, advisory locks and workflow retro proposals.
- Add benchmark fixtures and a quota-gated runner. No benchmark results are published.
