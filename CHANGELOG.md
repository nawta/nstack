# Changelog

## Unreleased

- Add WStack, a provider for five pinned skills: paper-writing, yomiyasu, humanizer and humanizer_academic for text, and figures4papers for plots.
- Add the task types `paper-draft`, `paper-figures`, `paper-improve`, `paper-plan`, `paper-review`, `paper-revision` and `prose-polish`. Only `--type` reaches them. A request without `--type` keeps the whole plan of 0.1.0, with its warnings and skipped steps. When it looks like writing work, the output also names the writing types to consider in `writing_hint`.
- Add `nstack plan --reading`. A writing plan needs the host agent's reading of the request: the target, what may be edited, the language, the skills that the user asked for and ruled out, the restrictions word for word, and the edits that they rule out. Without it, the command prints the form for the type. NStack refuses a reading that is incomplete, contradicts itself, misquotes the request or passes over a sentence that may restrict the work. It cannot tell whether a reading is right.
- Let the reading say the stage of the work, `plan`, `draft` or `submit`. The rubric step of every plan for a paper prints the criteria of the field with the checklist of that stage.
- Plan a study with `paper-plan`. It needs no manuscript, maps each research question to a comparison, controls, an analysis and the meaning of each outcome, and changes no file unless the user named one for the plan.
- Improve a draft in rounds with `paper-improve`. A read-only step records every check of the draft with `validate.py` of paper-writing, after the panel if the reading names reviewers. At most three rounds then change the text and measure again. `prose-polish` stays one pass.
- Ask the reviewers that the user names, from Claude, Codex and Gemini, for reviews of the authors' own paper, in a `paper-review` or `paper-improve` plan. The reading lists them in `panel`, and nothing is sent to anybody else or when the list is empty. The step waits for the user's approval whoever owns it, and a yes is for one sending of one version. Other types refuse such a reading. A child sends a paper only for the panel step of its parent, only the paper of its parent and only to reviewers that its parent names.
- Build the packet that a reviewer's assistant would get in every review before a submission, without sending it, and report what in it could give the authors away.
- Draw a plot in a step of its own after the figure design, when the reading allows a changed figure. figures4papers owns the step whenever it is installed. If it is missing or refused, the figures mode of paper-writing draws, and a missing skill is listed with its install command. The step writes the plot script and runs it.
- Check a manuscript, a new draft and a draft that is improved in rounds against the sixty questions of paper-writing, in a step that changes no file of the paper. The review, the polishing of a draft and the rounds work from the open questions.
- Polish a paper with the polish mode of paper-writing, in every language, and use its findings alone for `feedback`. yomiyasu, humanizer or humanizer_academic owns the polishing of a paper when the user names it.
- Give each kind of edit a grant of its own. The draft, the polishing of a draft, the figures and the manuscript of a revision each have a field in the reading. Otherwise the step reports a proposal or is not in the plan. Every step quotes the target, the limits and the paragraphs that the limits come from.
- Let the reading ask for feedback on a text without new text, and leave out the layout comparison and the comparison with other papers each by itself. The invocation of every writing step, on every host, rules out the work that the reading leaves out and that the upstream modes would do unasked. For a step that may not edit, it also says to return the result in the answer and to change no file.
- Use the rebuild mode of humanizer_academic only when the reading says `rebuild`. The mode works on files, so a proposal cannot use it.
- Use a skill that the user named only for a language and a kind of text that it takes. Otherwise the plan has a warning that says why.
- Give the concern table and the three replies to reviewers (a new one, a check and a rewrite of an existing one) their own steps, instructions and done criteria.
- Run yomiyasu and humanizer_academic only when the reading asks for them. yomiyasu is `degraded` on Cursor, where its upstream has not tested it.
- Add `nstack plan --supersedes TASK`, which replaces the old task and its children for good, in one step. A writing plan is not saved while another task for the same request can still run, and a closed task is not reopened next to one. The same request is told by an identifier that is taken before redaction and without the `/nstack` or `$nstack` in front.
- Ask one rule in every command that starts, schedules or does work for a task, and ask it again at the moment the command writes, under the lock that replacing, closing and blocking a task take. A replaced task does no work, and neither does a writing task that a version with other rules saved. `resume` shows the reason as `cannot_run`. The commands that show a task or clean up stay open.
- A command reads its input before it takes that lock, and takes what it needs from the task under it. It waits at most 30 seconds for the lock and then exits 1. `lock acquire --timeout` covers this wait too. An NStack command in a Git hook that runs under the lock exits at once.
- `worktree add` gives Git five minutes, and removes the checkout and the branch when Git fails, takes too long or is stopped. It refuses a step whose branch exists already.
- `research init` records the folder of an experiment only when it could start it. `research trial` compares the frozen files when it writes the record.
- Keep a child of a writing task within the authority of its parent and of the step that it works for. It is a writing task, asks in no field of its reading for more than its parent, edits only what that step may edit and only the exact target of its parent, keeps the limits and the refused skills of its parent, and stops with it. `state.save` makes these checks for the command line and for callers of the Python functions. An engineering child of an engineering task is not checked in this way, as before.
- A plan that replaces a child task works for the same step of the same parent, unless the command names another one. An empty `--child-of`, `--step` or `--supersedes` is an error.
- A child of any task can be planned ahead, and it works only when the step of its parent could start or runs.
- `step fail` ends a running attempt in any task, also in one that may no longer work.
- The `research` commands that write refuse every writing task. `worktree add` refuses a writing step that may not edit. `worktree add` and `gate check` refuse a step that is done or skipped, and `gate check` does not block the task for it.
- `memory approve` records the `memory_write` approval, and `memory commit` needs it.
- Find the writing skills in the folders that `registry/upstreams.json` lists for each host and scope. An entry is unavailable when an installed copy lacks any file that it runs or reads, or when its `SKILL.md` has another name, two names, no end of its front matter or no visible instructions. The plan says what is missing. A plan lists missing skills with the upstream install command. `doctor` reports each copy and whether its version or commit matches the pin.
- Give each writing capability done criteria that the skill and its built-in fallback share. Every step that designs or inspects figures includes the teaser check.
- Writing steps carry `side_effects` and `evidence`, and `reason` says why a preferred skill was not used.
- Add the `paid_api` gate to every step that can hand text to another model. These are the steps of humanizer_academic and the panel. `paid_api` takes only `--by user`, and a step with that gate neither starts nor closes before the approval. The gate comes from the registry and the kind of step when the step starts, so a saved step cannot leave it out. A task that waits at a gate names the approval and the second `gate check` as the way on.
- `state set` and `state append` write only the notes and the evidence of a task. The plan, the approvals, the step statuses and the other records change only through their own commands. Evidence can be appended and not changed.
- `state append` refuses a finding without content that a person can see, a changed file that is not a path, and an empty `--step`.
- A writing step that may change no file does not close with a changed file on record, and `resume` lists the file under `unexpected_edits`. `--no-changes` is refused in any step whose attempt recorded a changed file.
- A step waits for every step behind it, also behind a step that was skipped or forced, in every workflow. `parallel waves` leaves out the steps that are done or skipped. `--force`, `--no-changes` and `--unverified` need a note with text.
- Add `providers.wstack.enabled`. The `minimal` profile turns it off.
- A file that cannot be read is an error message in every command.
- `registry validate` checks the writing entries and rejects a writing upstream with no 40-character pin, no license key, or a host with neither locations nor a reason. It also rejects an owner that does not declare its capability, and evidence that does not fit a report or an edit. The matrix test covers every registry entry, and `scripts/check_upstreams.sh` covers every upstream that a registry path points into.

## 0.1.0 - 2026-12-06

- Add task planning, policy checks, state, adapters and install commands.
- Add RStack experiment records, frozen evaluator checks and reproducibility capture.
- Add parallel waves, worktrees, advisory locks and workflow retro proposals.
- Add benchmark fixtures and a quota-gated runner. No benchmark results are published.
