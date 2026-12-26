# Writing plan record

These commands were run on 2026-12-27 in a throwaway Git repository with a temporary home folder. Three writing skills were linked into `~/.claude/skills/` from checkouts at the pinned commits: paper-writing, yomiyasu and humanizer_academic. No skill ran, because only the CLI was used. The output is from the CLI. `TASK` stands for a task id, and long lines are shortened.

## What is installed

`nstack doctor` lists every copy it found for each host and compares it with the pin. For a skill that is missing, it gives the install command from the upstream's own README.

```text
$ nstack doctor --project-dir . --json
"paper-writing": {
  "supported": true, "installed": true,
  "copies": [{"scope": "user", "path": ".../.claude/skills/paper-writing/SKILL.md",
              "version": null, "commit": "de7e5d33b197...", "matches_pin": true}],
  "invocation": "/paper-writing", "missing_files": []
},
"humanizer": {
  "supported": true, "installed": false, "copies": [],
  "repo": "https://github.com/blader/humanizer",
  "install": "/plugin marketplace add blader/humanizer; /plugin install humanizer@humanizer", ...
}
```

## A review before submission

`nstack plan "review my CHI draft before submission" --host claude --json` gives a `paper-review` plan with confidence `high`. The `side_effects` list of every step is empty, so no step edits a file or sends text to a paid model. The owners can still read the network and write their own cache. `nstack registry show wstack.paper-writing.review` lists `network_read`, `writes_cache` and `runs_bundled_script` under `permissions`.

| Step | Owner | Status |
| --- | --- | --- |
| rubric | wstack.paper-writing.rubric | available |
| claims | wstack.paper-writing.claims | available |
| preflight | wstack.paper-writing.preflight | available |
| layout | wstack.paper-writing.layout | degraded |
| figures | wstack.paper-writing.figure-audit | available |
| compare | wstack.paper-writing.compare | skipped (`Condition false: compare`) |
| review | wstack.paper-writing.review | available |
| peer_session | wstack.paper-writing.peer | skipped (`Condition false: peer`) |

The layout step is degraded because PyMuPDF was not installed. Its `reason` says so:

```text
wstack.paper-writing.layout needs pymupdf, which .../python3 cannot import (pip install pymupdf);
if it stays missing, report the check as unavailable
```

## Order and evidence

`nstack plan "この論文のイントロを推敲して" --host claude` (revise the introduction of this paper) gives a `paper-draft` plan with the steps rubric, claims, draft and preflight. Only draft has the side effect `edits_files`. preflight cannot start before the draft, although two steps between them are skipped:

```text
$ nstack step start TASK preflight
nstack: Step preflight requires completed steps: draft; or use --force --note
(exit code 2)
$ nstack step start TASK rubric
$ nstack step done TASK rubric
nstack: Step rubric needs evidence after step start: append review_findings; or use --unverified --note <why>
(exit code 2)
$ nstack state append TASK review_findings '{"field": "hci", "venue": "CHI", "source": "stated by the user"}'
$ nstack step done TASK rubric
(exit code 0)
```

## A request that rules out edits

With "ファイルは変更しないで" (do not change the file) added to the same request, the draft step keeps its owner and becomes a proposal:

```json
{
  "id": "draft",
  "owner": "wstack.paper-writing.write",
  "invoke": "/paper-writing Use the write mode for the requested scope only. Return the result in the reply and change no file.",
  "brief": "Write or revise the requested part from the claim table. The request does not allow edits. Report the proposed text and leave every file unchanged. The request sets these limits: \"ファイルは変更しないで\".",
  "side_effects": [],
  "evidence": ["review_findings"]
}
```

"数式は触らないで" (do not touch the equations) names a part, so it is a limit. The draft step keeps `edits_files`, and its brief ends with `The request sets these limits: "数式は触らないで".`

If the plan allows something that the request rules out, the host agent adds the restriction itself:

```text
$ nstack plan "Polish the English in my paper" --no-edit --without humanizer_academic
```

The polish step then goes to `wstack.paper-writing.write`, with empty `side_effects`.

## Consent before text leaves the agent

`nstack plan "Polish the English in my paper" --host claude` gives the step to humanizer_academic, which can hand text to another model. The step carries the `paid_api` gate:

```text
$ nstack gate check TASK polish
approved: False
missing: ["paid_api"]
(exit code 3)
$ nstack approve TASK paid_api --by user
$ nstack gate check TASK polish
approved: True
missing: []
(exit code 0)
```

`Polish my abstract without humanizer_academic` gives the step to `wstack.paper-writing.write` with no gate.

## Japanese polishing and yomiyasu

yomiyasu was installed, but `この日本語の文章を推敲して` (polish this Japanese text) does not name it. The step goes to `builtin.write`, and its `reason` says how to ask:

```text
wstack.yomiyasu not used: upstream runs yomiyasu only when the request names it or asks for
Japanese polishing with a skill; name yomiyasu to use it
```
