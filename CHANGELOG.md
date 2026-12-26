# Changelog

## Unreleased

- Add WStack, a provider for four pinned writing skills: paper-writing, yomiyasu, humanizer and humanizer_academic.
- Add the task types `paper-draft`, `paper-figures`, `paper-review`, `paper-revision` and `prose-polish`, classified in English and Japanese.
- Find the writing skills in the folders that `registry/upstreams.json` lists for each host and scope. An entry is unavailable when an installed copy lacks any file that it runs or reads, or when its `SKILL.md` names another skill. The plan says what is missing. A plan lists missing skills with the upstream install command. `doctor` reports each copy and whether its version or commit matches the pin.
- Give each writing capability done criteria that the skill and its built-in fallback share. Every figure step includes the teaser check.
- Writing steps carry `side_effects` and `evidence`, and `reason` says why a preferred skill was not used.
- Read each writing request once, clause by clause, in English and Japanese. The verb and the thing it acts on decide the type, so "Review my paper on error messages" is a paper review and "Fix the paper upload bug" stays a bug fix.
- Edit files only when a clause asks for a change. A request that rules out edits, only asks a question or asks for ideas gets a report or a proposal. Every step quotes the limits of the request, such as "do not change the numbers".
- Give the concern table, a new reply and the check of an existing reply their own instructions. Skip the reply when the request asks only for the concerns.
- Keep a refused skill out of the plan. Run yomiyasu only when the request names it, or when one clause asks both for Japanese polishing and for a skill, as its upstream requires. It is `degraded` on Cursor, where its upstream has not tested it.
- Pick the editor by the language of the text, not by the language of the answer.
- Report low confidence when a request has a writing part and a software part.
- Add `--no-edit` and `--without SKILL` to `nstack plan`. The skill tells the host agent to use them when the plan allows something that the request rules out.
- Add the `paid_api` gate to every step whose owner can hand text to another model. humanizer_academic is the only such owner. `paid_api` takes only `--by user`, and a step with that gate neither starts nor closes before the approval.
- A skipped step passes its requirements on to the steps after it, in every workflow.
- Writing steps refuse empty evidence.
- Add `providers.wstack.enabled`. The `minimal` profile turns it off.
- The research `paper_review` step uses the paper-writing review when that skill is installed. The `rstack-paper-review` placeholder is removed. A copy that 0.1.0 installed stays in place until you run `nstack uninstall`.
- `registry validate` checks the writing entries and rejects a writing upstream with no 40-character pin, no license key, or a host with neither locations nor a reason. It also rejects an owner that does not declare its capability, and evidence that does not fit a report or an edit. The matrix test covers every registry entry, and `scripts/check_upstreams.sh` covers every upstream that a registry path points into.

## 0.1.0 - 2026-12-06

- Add task planning, policy checks, state, adapters and install commands.
- Add RStack experiment records, frozen evaluator checks and reproducibility capture.
- Add parallel waves, worktrees, advisory locks and workflow retro proposals.
- Add benchmark fixtures and a quota-gated runner. No benchmark results are published.
