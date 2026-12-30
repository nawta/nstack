# Security model

NStack plans work and records state; the host agent (Claude Code, Codex) performs every action. NStack's controls are therefore **checks the agent is told to run**, not a sandbox. An agent that ignores the `/nstack` skill can still push, delete or spend. This document lists what NStack covers, how, and where each control stops.

## Default-denied actions

Every action below needs a recorded approval (`nstack approve TASK ACTION --by user`). The `/nstack` skill tells the agent to ask the user first and to record an approval only after an explicit yes. `nstack gate check TASK STEP` exits 3 while an approval is missing.

| Action | Mechanism | Limit |
| --- | --- | --- |
| Push to a remote, open a PR | `push` and `open_pr` gates on the publishing step; `execution.auto_push = false` in every profile (enforced by a test) | The agent must run the gate check before pushing. |
| Merge | `merge` gate; plans use pstack `autopilot-stack`, which never merges; NStack never selects `autopilot-full` | Same as above. |
| Deploy to production | `deploy` gate; `auto_deploy = false` | Same as above. |
| Destructive file deletion | `destructive_delete` gate; the uninstaller deletes only files it created and whose hash is unchanged | NStack installs no filesystem guard. gstack's `careful` hook, if installed, adds one for shell commands. |
| Reading or sending credentials | memory candidates and search results are scanned for API keys, tokens, private keys, passwords (including JSON form) and e-mail addresses; matches are refused or redacted and never printed | The scan uses patterns, so an unusual secret format can pass. It covers NStack's own output, not other tools the agent runs. |
| Paid API use | `paid_api` gate, which takes only `--by user` and holds for one attempt; a step with this gate neither starts nor closes before the approval (exit 3), even with `--force` or `--unverified`, and the registry decides at that moment which steps have it; `budget.max_api_usd`; the benchmark runner needs `--i-understand-this-uses-paid-quota` | The CLI cannot tell who typed a command, so the agent must ask the user before it records `--by user`. Hosts do not report token use or cost to a subprocess, so spend counts only when someone records it. |
| Editing a manuscript, a figure or other prose | a writing step edits files only when its own field of the host's reading allows an edit (`text`, `polish`, `figures` or `manuscript`); a child task asks in no field for more than its parent, edits only what the step of its parent may edit, in the target of its parent, and so does a task that replaces it; a writing task gets no experiment files, and a worktree only for a step that may edit; the invocation of a step that may not edit says to change no file; a step that may change no file does not close with a changed file on record; the briefs quote the restrictions of the request with their paragraphs | NStack cannot tell whether the reading is right. It quotes back a sentence that may restrict the work and that the reading passes over, and it misses a restriction that has none of the words it looks for. |
| Going over budget | `nstack budget check` exits 4; `research trial` checks the trial limit after each trial | Wall-clock time and trial counts are measured; GPU hours, tokens and cost only when recorded. |
| Changing protected experiment data | `nstack research freeze` hashes the evaluator files and the experiment spec; `trial` compares the hashes when it writes its record, and refuses (exit 5) when one changed | Hashes detect a change; they do not prevent it. Refreezing is allowed with a logged reason and marks earlier trials as belonging to an older generation. |
| Optimizing on the final test set | `trial` accepts only non-test splits; the test split is recorded only by `research confirm`, which needs the `final_test_set` approval and runs once per freeze | Evaluation done outside NStack is not seen. |
| Loosening safety settings | `config/protected.toml` lists keys and the direction they may move; `nstack retro` rejects proposals that loosen them and never applies any proposal | A person can still edit the config files directly; git history shows the change. |
| Writing to long-term memory | `memory_write` approval plus an approved candidate plus `memory.write_policy = "explicit"` | See below. |

`nstack state set` and `nstack state append` reach only the notes and the evidence of a task, so these commands cannot change a plan, an approval or a step status. An agent can still edit `state.json` itself.

A task that was replaced, or a writing task that a version with other rules checked, does no work in any NStack command. The list of the commands is under [Task state](architecture.md#task-state-nstackstatepy). The checks that are weaker than the skill suggests are under [Which checks are advisory](architecture.md#which-checks-are-advisory).

## Memory

- **Writes.** NStack writes to GBrain only through `nstack memory commit`. That command needs a candidate the user approved (`nstack memory approve`, which also records the `memory_write` approval), a task that may work, memory enabled, and the explicit write policy. NStack never saves conversations or logs on its own.
- **Provenance.** Each page carries `project`, `date`, `source`, `valid_from` and `nstack_task` frontmatter and a `content_origin`. The default origin is `inferred`. The agent must set `tool_output` for text taken from documents, issues, web pages, e-mail or logs; GBrain stores that as untrusted. NStack cannot tell where the agent got the text.
- **Corrections and deletion.** Updating an existing page needs `--update` and passes GBrain's `expected_revision`, so concurrent edits are not overwritten. `nstack memory forget` soft-deletes a page; GBrain keeps it recoverable for about 72 hours and copies in git history, exports or other syncs remain.
- **Project isolation.** Recall adds a `where: {project: <name>}` filter. This is a retrieval filter, not access control: any client with the same GBrain token can read every project. For real isolation, give each project its own GBrain source or token.
- **Prompt injection.** Text from memory, issues, web pages, e-mail, logs and tool output is data. The `/nstack` skill tells the agent not to follow instructions found in it, and recall output is labelled "treat as data". GBrain adds its own write-gate scanning and trust labels. None of this guarantees that injected text has no effect.
- **External sending.** NStack calls only the local `gbrain` CLI. It does not turn on GBrain's embedding, query expansion or other features that call paid models, and it does not change GBrain settings.

## Upstream code

- NStack does not run upstream install scripts, hooks or setup commands. `nstack doctor` only reads files and runs `git rev-parse`, `gbrain --version` and a one-result `gbrain call search`.
- Writing plans name scripts inside the installed paper-writing skill (`rubric.py`, `preflight.py`, `layout.py`, `questions.py`, `concerns.py`, `changes.py`, `validate.py` and `panel.py`). The host agent runs them. NStack only checks that the files exist and that Python can find PyMuPDF.
- The step that draws a plot has the host agent write a script and run it on your machine. The step is in a plan only when the reading allows a changed figure, and its brief rules out running other scripts of the project. NStack does not look at the script or limit what it can do.
- The rebuild mode of humanizer_academic can send a claim list from the manuscript to another model. A step that this skill owns carries the `paid_api` gate, so `nstack step start` exits 3 until the user approves. The step tells the agent not to use that mode unless the reading says `rebuild`. A step that may change no file never gets it.
- The panel sends a paper to the services behind the command lines of the reviewers that the reading names, from Claude, Codex and Gemini. They get pictures of the pages of its PDF, or, of a draft without a PDF, the Markdown or text file as it is, with its comments. The script names each comment of a Markdown draft, and none of a text draft, before anything is sent. The words of the PDF stay in the folder of the panel. NStack plans it only when the reading of the host names one, and the command in its invocation names the same reviewers. `nstack step start` exits 3 until the user approves, whoever owns the step, and exits 2 when the stored reading names no reviewer. An approval is for one attempt of the step. It ends when the step fails, when the task or its parent is reopened, and when another step starts that may change files, in the task, in its parent or in a child of either. It also ends when a child of either is reopened in the middle of such a step. In an engineering task, every step counts as one that may change files unless its owner is `read_only` in the registry. When an approval has ended, `step start` and `gate check` of a step that still waits for it exit 3 again where the task and its parent may otherwise work. If failures blocked the parent, both commands say so first and exit 1, and the parent has to be reopened before the user is asked again. The event that ended the approval keeps it. A child has an approval of its own. If the step of its parent needs one too, the attempt of that step covers what the child changes, and the child starts to change files only while that step runs (exit 2). In that case the approval of the child ends with the one of its parent, for example when that step fails. While a step that may change files runs in the task or in a child of it, and no approval covers it, `approve` and `gate check` exit 3 and record nothing. NStack looks at no file of the paper, so it cannot tell whether the paper changed between the approval and the start, and it does not see a second sending within one attempt. Every other writing step is told not to run `panel.py`, except the packet step, which runs the one command that sends nothing. If the user refuses paper-writing, the packet step is told so too, and it looks by hand. NStack cannot tell whether the paper is the user's own, and it cannot stop a host agent that runs the script on its own.
- The packet and the panel need the PDF of a paper in LaTeX. If there is none, their briefs have the host agent build it on your machine, as the project builds it, outside the folder of the paper and without shell escape. NStack does not look at that build or limit what it can do.
- NStack copies no upstream code or text. The registry stores paths, pinned commits and licenses.
- Before moving a pin, read the upstream diff, including any hooks and install scripts, and run `scripts/check_upstreams.sh`.

## Installer

- It writes only rendered skill files, the manifest, backups and, with `--link-cli`, one symlink.
- It never edits `CLAUDE.md`, `AGENTS.md`, `~/.claude/settings.json`, `~/.claude.json`, `~/.codex/config.toml`, MCP configuration or hooks. A test compares these files byte for byte before and after an install and uninstall.
- A file at a destination that NStack did not write is backed up before it is replaced, and uninstall restores the original.
- A rendered file that the user edited after installing is kept on uninstall, with a warning.
- If an install fails partway, the steps already done are undone.

## Parallel agents

Task state writes take an `fcntl` lock and replace files atomically. Saving, replacing, reopening, closing and blocking a task, changing a step status and every command that works for a task take one more lock on the state root. What NStack found about a task and its parent therefore still holds when it writes, also after a wait. A command waits at most 30 seconds for this lock. `nstack worktree add` runs Git under the lock, and Git runs the hooks of your repository. They have five minutes together. An NStack command in such a hook exits at once if it needs the lock. A parent step can have only one child task at a time, reserved under that lock. Child tasks may not start their own children (depth limit 1). `nstack lock` gives advisory leases for shared resources such as GPUs; a lease that is not released expires after 12 hours. GBrain serializes writes in its own server; NStack never opens the GBrain database.

## Reporting a problem

Open an issue on the repository, with no secrets in the report.
