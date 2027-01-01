# Writing plan record

These commands were run on 2026-12-27 in a throwaway Git repository with a temporary home folder. After the pin of paper-writing had moved, `nstack doctor` and the plans whose invocations of that skill stand here were run again on 2026-12-31. Three writing skills were linked into `~/.claude/skills/` from checkouts at the pinned commits: paper-writing, yomiyasu and humanizer_academic. No skill ran and no host agent took part. A script ran the commands that the `/nstack` skill tells a host agent to run, with readings that were written beforehand. The output is from the CLI. `TASK` and `NEW` stand for task ids, and long lines are shortened.

## What is installed

`nstack doctor` lists every copy it found for each host and compares it with the pin. For a skill that is missing, it gives the install command from the upstream's own README.

```text
$ nstack doctor --project-dir . --json
"paper-writing": {
  "supported": true, "installed": true,
  "copies": [{"scope": "user", "path": ".../.claude/skills/paper-writing/SKILL.md",
              "version": null, "commit": "d0767ad3db05...", "matches_pin": true}],
  "invocation": "/paper-writing", "missing_files": []
},
"humanizer": {
  "supported": true, "installed": false, "copies": [],
  "repo": "https://github.com/blader/humanizer",
  "install": "/plugin marketplace add blader/humanizer; /plugin install humanizer@humanizer", ...
}
```

## From the request to a plan

The request is "この論文のイントロを書いて。主張は変えないで。" (write the introduction of this paper, do not change the claims). Without `--type`, NStack finds none of its nine other types and names the writing types to consider:

```text
$ nstack plan "この論文のイントロを書いて。主張は変えないで。" --no-save --json
"task_type": "investigation", "confidence": "none", ...
"writing_hint": ["paper-draft", "paper-review"]
```

The host agent chooses `paper-draft`. Without `--reading`, the command prints the form for that type and exits 1:

```text
$ nstack plan "この論文のイントロを書いて。主張は変えないで。" --type paper-draft
nstack: A paper-draft plan needs --reading '<json>' or --reading @<file>: a JSON object with what the user asked for. Give every field.
  "target": "..." the text, figure or file to work on, such as "the introduction of paper/main.tex"
  "text": "edit": the user asked for a change to a file or to a text in place | "propose": report the new text and change no file
  "polish": "edit": the user asked to polish the text in its file, besides the draft | "plain": ... | "rebuild": ... | "feedback": ... | "propose": ... | "none": ...
  "figures": "design": ... | "propose": ... | "audit": ... | "none": leave the figures out
  "layout": "yes": compare the page layout with award papers; ... | "no": the work is on a part of a paper, or the user ruled out ...
  "language": "en": the text to work on is English | "ja": it is Japanese | "other": ...
  "stage": "plan": a study or a new experiment is planned, ... | "submit": the paper is about to go to its venue | "draft": the text or its figures are written or changed
  "skills": {"use": [], "refuse": []} the writing skills that the user asked for and the ones that the user ruled out, ...
  "limits": [] every sentence or clause of the request that restricts the work, copied word for word
  "ruled_out": [] the fields whose edit a limit rules out, from text, polish, figures
  "not_limits": [] every other sentence of the request with a negation, a condition, an amount, a delay or a word such as "only" or "だけ", ...
When the request does not decide a field, ask the user or take the last value.
(exit code 1)
```

Three readings are refused here. The first leaves out a field, the second passes over a sentence, and the third allows an edit that it also says is ruled out:

```text
nstack: This reading cannot be used:
  "language" is missing
  nstack plan with --type paper-draft and no --reading prints the form
(exit code 1)

nstack: This reading cannot be used:
  may restrict the work, so copy it to limits or, if it restricts nothing, to not_limits: 主張は変えないで
  nstack plan with --type paper-draft and no --reading prints the form
(exit code 1)

nstack: This reading cannot be used:
  "text" is "edit", which edits files, and "ruled_out" says that a limit rules this edit out
  nstack plan with --type paper-draft and no --reading prints the form
(exit code 1)
```

With this reading, the plan is saved:

```json
{"target": "the introduction of main.tex", "text": "edit", "polish": "none", "figures": "none", "layout": "no",
 "language": "ja", "stage": "draft", "skills": {"use": [], "refuse": []},
 "limits": ["主張は変えないで"], "ruled_out": [], "not_limits": []}
```

| Step | Owner | Status | Side effects |
| --- | --- | --- | --- |
| rubric | wstack.paper-writing.rubric | available | none |
| claims | wstack.paper-writing.claims | available | none |
| draft | wstack.paper-writing.write | available | `edits_files` |
| figure_design | wstack.paper-writing.figures | skipped (`The reading says figures = none`) | |
| figure_drawing | wstack.figures4papers | skipped (`The reading says figures = none`) | |
| questions | wstack.paper-writing.questions | available | none |
| polish | wstack.paper-writing.polish | skipped (`The reading says polish = none`) | |
| polish_feedback | wstack.paper-writing.polish-feedback | skipped (`The reading says polish = none`) | |
| figures | wstack.paper-writing.figure-audit | skipped (`The reading says figures = none`) | |
| preflight | wstack.paper-writing.preflight | available | none |
| layout | wstack.paper-writing.layout | skipped (`The reading says layout = no`) | |

The rubric step names the stage of the reading, so the script also prints the checklist of that stage:

```text
Run python3 ".../.claude/skills/paper-writing/scripts/rubric.py" --stage draft --venue "<venue>", or give --profile <field>, or
--config <paper-dir>/.paper-writing.json if that file exists, in place of --venue. It prints the criteria of the field and the
checklist of the stage. Use --list alone to see the fields. The work is at the stage draft. ...
```

The brief of the draft step says what it may change:

```text
Write or revise the requested part from the claim table. This step edits files. Change only the text, and only
what the request covers. Work on: the introduction of main.tex. The user set these limits: "主張は変えないで".
Around them the user wrote: "この論文のイントロを書いて。主張は変えないで".
```

## A draft in the file and a polish in chat

"Draft the related work in main.tex, then use humanizer_academic to suggest a polish in chat only." asks for an edit and a proposal. The reading has `"text": "edit"`, `"polish": "propose"`, `"language": "en"`, `"use": ["humanizer_academic"]`, `"limits": ["in chat only"]` and `"ruled_out": ["polish"]`. The two steps get different permissions:

| Step | Owner | Side effects | Gates |
| --- | --- | --- | --- |
| rubric | wstack.paper-writing.rubric | none | none |
| claims | wstack.paper-writing.claims | none | none |
| draft | wstack.paper-writing.write | `edits_files` | none |
| questions | wstack.paper-writing.questions | none | none |
| polish | wstack.humanizer_academic | `calls_paid_api` | `paid_api` |
| preflight | wstack.paper-writing.preflight | none | none |

## Order and evidence

preflight cannot start before the steps behind it. Evidence needs content, and it cannot be taken back:

```text
$ nstack step start TASK preflight
nstack: Step preflight requires completed steps: draft, claims, questions, rubric; or use --force --note
(exit code 2)
$ nstack step start TASK rubric
$ nstack step done TASK rubric
nstack: Step rubric needs evidence after step start: append review_findings; or use --unverified --note <why>
(exit code 2)
$ nstack state append TASK review_findings false
nstack: A finding is a text, or an object or list with content. If nothing was found, say what was checked and that no issues were found
(exit code 2)
$ nstack state append TASK review_findings '{"field": "hci", "venue": "CHI", "source": "stated by the user"}'
$ nstack state set TASK review_findings '[]'
Policy refusal: state set does not write review_findings. ...
(exit code 2)
$ nstack step done TASK rubric
(exit code 0)
```

## A corrected plan

Suppose that the user sees the reading and wants to read the new text before the file changes. The host agent plans again with `"text": "propose"`. NStack does not save a second task for the same request next to the first:

```text
$ nstack plan "この論文のイントロを書いて。主張は変えないで。" --type paper-draft --reading '{... "text": "propose" ...}'
Policy refusal: Task TASK for the same request can still run. Add --supersedes TASK to replace it with this plan
(exit code 2)
```

With `--supersedes TASK`, the new plan is saved as `NEW`, and the draft step is a proposal:

```json
{
  "id": "draft",
  "owner": "wstack.paper-writing.write",
  "invoke": "/paper-writing Use the write mode for the requested scope only. If a person has read the draft, take a reading of it with changes.py before the first edit, and account for every change with it, as references/changes.md of the same skill says. The readings and the sheets of changes are your own working files, so keep them outside the folder of the paper. Do not run layout.py, and give validate.py no --pdf. Use no measured conventions of award papers, such as those in exemplars.md, except the rates by which wording.py picks the lines to read again. Do not compare the writing with other papers, except by the rates of wording.py. Draw no plot. Do not offer the panel. Do not run panel.py. Return the result in your answer and change no file.",
  "brief": "Write or revise the requested part from the claim table. The user did not allow this step to edit. Report the proposed text and leave every file unchanged. Work on: the introduction of main.tex. The user set these limits: \"主張は変えないで\". Around them the user wrote: \"この論文のイントロを書いて。主張は変えないで\".",
  "side_effects": [],
  "evidence": ["review_findings"]
}
```

The old task does no more work in any command:

```text
$ nstack step start TASK claims
Policy refusal: Task TASK was replaced by a later plan, NEW, and cannot run again
(exit code 2)
$ nstack gate check TASK draft
Policy refusal: Task TASK was replaced by a later plan, NEW, and cannot run again
(exit code 2)
$ nstack reopen TASK --reason "try again"
Policy refusal: Task TASK was replaced by a later plan, NEW, and cannot run again
(exit code 2)
$ nstack resume TASK
status: closed
cannot_run: Task TASK was replaced by a later plan, NEW, and cannot run again
next_step: None
...
```

## A review before submission

For "review my CHI draft before submission", the type is `paper-review`, and the reading has `"layout": "yes"`, `"compare": "no"`, `"session": "no"`, `"stage": "submit"` and `"panel": []`. The `side_effects` list of every step is empty, so no step edits a file or sends text to a paid model. The owners can still read the network and write their own cache. `nstack registry show wstack.paper-writing.review` lists `network_read`, `writes_cache` and `runs_bundled_script` under `permissions`.

The request says nothing about reviews by other models, so the agent first asks once whether you also want the panel. Here you say no. The review then says that no panel read the paper. After a yes to Claude and Codex the reading has `"panel": ["claude", "codex"]`, and the plan has the panel step after the packet.

| Step | Owner | Status |
| --- | --- | --- |
| rubric | wstack.paper-writing.rubric | available |
| claims | wstack.paper-writing.claims | available |
| questions | wstack.paper-writing.questions | available |
| preflight | wstack.paper-writing.preflight | available |
| layout | wstack.paper-writing.layout | degraded |
| figures | wstack.paper-writing.figure-audit | available |
| compare | wstack.paper-writing.compare | skipped (`The reading says compare = no`) |
| packet | wstack.paper-writing.packet | available |
| panel | wstack.paper-writing.panel | skipped (`The reading says panel = []`) |
| review | wstack.paper-writing.review | available |
| peer_session | wstack.paper-writing.peer | skipped (`The reading says session = no`) |

The questions step names the script of the installed skill, and it keeps the sheet away from the paper:

```text
Run python3 ".../.claude/skills/paper-writing/scripts/questions.py" --new <sheet> for an empty sheet, or go on with the sheet of an
earlier session, and fill it in from the draft as references/questions.md of the same skill says. The sheet is your own working
file, so keep it where you like outside the folder of the paper. Then run python3 ".../questions.py" --check <sheet> --draft
<main.tex>, or give a PDF or a text file as the draft. ...
```

The packet step is there because the stage is `submit`. It builds what the assistant of a reviewer would get and sends nothing:

```text
Run python3 ".../.claude/skills/paper-writing/scripts/panel.py" packet <paper.pdf> --out <new folder> --venue "<venue>", or give a
Markdown (.md or .markdown) or text (.txt) draft that has no PDF yet in place of the PDF. It takes no LaTeX source and no file of
another kind. ... Exit 1 means a sign of the authors, or a comment in a Markdown draft, because the draft goes in as it is. Exit 2 means
that there is no packet, after a wrong call, for a LaTeX source or a file of another kind, for a PDF with comments, highlights, drawn
marks or form fields, for a damaged PDF, or for a PDF without PyMuPDF. ... Run only the packet command of panel.py, which sends nothing. ...
```

The layout step is degraded because PyMuPDF was not installed. Its `reason` says so:

```text
wstack.paper-writing.layout needs pymupdf, which .../python3.14 cannot import (pip install pymupdf);
if it stays missing, report the check as unavailable
```

If the user adds "do not compare it with other papers", the reading has `"layout": "no"` too, and neither comparison is in the plan. The invocation of every step then says so, because the upstream modes would use the measurements of award papers without being asked. The review keeps the rates by which `wording.py` picks the lines of an English draft to read again:

```text
/paper-writing Use the review mode. Its concern sheet is your own working file, so keep it outside the folder of the paper. If the panel
step filled one in, go on with that one. concerns.py then takes the folder of the packet with the form, or of the only packet, in --panel,
and of two packets each finished review under the one line in --review NAME=FILE. Do not run layout.py, and give validate.py no --pdf. Use
no measured conventions of award papers, such as those in exemplars.md, except the rates by which wording.py picks the lines to read
again. Do not compare the writing with other papers, except by the rates of wording.py. Draw no plot. Do not offer the panel. Do not run
panel.py. Return the result in your answer and change no file.
```

## A plot

For "Redraw the plot in Figure 3 of my CHI paper", the type is `paper-figures`, and the reading has `"target": "Figure 3 of main.tex"` and `"figures": "design"`. figures4papers was not installed, so the figures mode of paper-writing draws:

| Step | Owner | Status | Side effects |
| --- | --- | --- | --- |
| rubric | wstack.paper-writing.rubric | available | none |
| design | wstack.paper-writing.figures | available | `edits_files` |
| draw | wstack.paper-writing.figure-drawing | degraded (`wstack.figures4papers not used: not installed`) | `edits_files` |
| audit | wstack.paper-writing.figure-audit | available | none |

```text
"missing_skills": [{"skill": "figures4papers", "steps": ["draw"], "repo": "https://github.com/ChenLiu-1996/figures4papers",
  "install": "git clone https://github.com/ChenLiu-1996/figures4papers.git && cd figures4papers && mkdir -p ~/.claude/skills
              && ln -s \"$(pwd)/scientific-figure-making\" ~/.claude/skills/scientific-figure-making"}]
```

After this install, the same request gives the step to `wstack.figures4papers`. The design step says to draw no plot, and the drawing step may change only the plots:

```text
/scientific-figure-making Draw the plots that the design step decided on. Write the script, run it and look at the image. The licence
of this skill is CC BY-NC 4.0, so copy none of its code into a project that the licence does not fit. Do not run layout.py, and
give validate.py no --pdf. ...

Draw the plots that the design step decided on. Run only the scripts that you wrote or changed for them. This step edits files.
Change only the plots and the scripts that draw them, and only what the request covers. Work on: Figure 3 of main.tex.
```

## Brushing up a paper

For "Brush up my paper", the type is `prose-polish`, and the reading has `"text": "edit"`, `"document": "paper"` and `"language": "en"`. The rubric comes first, and one step polishes. It goes to `wstack.paper-writing.polish` with no gate:

```text
/paper-writing Use the polish mode for the named text only. Its question sheet and its records are your own working files, so keep
them outside the folder of the paper. Before the first edit take a reading of the draft with changes.py, and account for every change
with it, as references/changes.md of the same skill says. Keep the readings and the sheets of changes outside that folder too. Do not
run layout.py, and give validate.py no --pdf. Use no measured conventions of award papers, such as those in exemplars.md, except the
rates by which wording.py picks the lines to read again. Do not compare the writing with other papers, except by the rates of
wording.py. Draw no plot. Do not offer the panel. Do not run panel.py.
```

What `changes.py` calls a reading is a copy of the text files of the draft, and not the reading of your request. When the step is over, the agent hands over every change with its number and its reason, and you can have one taken back by its number.

For "Make my draft in main.tex read less like a model wrote it" and for 「main.tex の原稿からAIっぽい言い回しを直して」 (the same in Japanese), `writing_hint` names `prose-polish` too, and the reading has `"text": "plain"`. The step goes to `wstack.paper-writing.plain`, and its brief says "Change only the wording of the text":

```text
/paper-writing Use the plain mode for the named text only. Before the first edit take a reading of the draft with changes.py, and
account for every change with it, as references/changes.md of the same skill says. The readings and the sheets of changes are your own
working files, so keep them outside the folder of the paper. Do not run layout.py, and give validate.py no --pdf. Use no measured
conventions of award papers, such as those in exemplars.md, except the rates by which wording.py picks the lines to read again. Do not
compare the writing with other papers, except by the rates of wording.py. Draw no plot. Do not offer the panel. Do not run panel.py.
```

## Improving a paper in rounds, with a panel

For "Validate my draft in main.tex and improve it. Have Claude, Codex and Gemini review it first.", the type is `paper-improve`, and the reading has `"text": "edit"`, `"layout": "no"`, `"stage": "draft"` and `"panel": ["claude", "codex", "gemini"]`:

| Step | Owner | Side effects | Gates |
| --- | --- | --- | --- |
| rubric | wstack.paper-writing.rubric | none | none |
| questions | wstack.paper-writing.questions | none | none |
| panel | wstack.paper-writing.panel | `calls_paid_api` | `paid_api` |
| record | wstack.paper-writing.record | none | none |
| improve | wstack.paper-writing.improve | `edits_files` | none |

The panel comes before the record and waits for the user, because it sends the paper to the three services that the user named:

```text
$ nstack step start TASK panel
nstack: Step panel needs the user's approval for paid_api. Ask the user. Only after an explicit yes, run: nstack approve TASK paid_api --by user. A yes is for one attempt, so one
for an earlier attempt does not count
(exit code 3)
```

The request named the three reviewers and said nothing of the two prompts or the co-authors, so the agent asks here. If you had said yes before the plan to exactly this sending, it would record that yes with `nstack approve` and not ask a second time.

If the attempt fails, or if the task is closed and reopened, the same command gives the same answer again, whatever the user said before.

Its invocation ends with the demands of the upstream:

```text
/paper-writing Use the panel mode for the user's own paper, with a new folder for each packet. ... Send nothing if someone gave the user
this paper to review. Build two packets of the same paper first, one with the review form or the venue's own form and one with `--prompt
short`, unless the user took one of the two, and then build that one alone. Read what each prints before anything is sent. Send each
packet only with `panel.py run DIR --send --reviewer claude --reviewer codex --reviewer gemini --effort codex=high`, where DIR is the
folder of that packet, to no reviewer that this command does not name, and without panel.py send nothing. Give a reviewer another effort
with `--effort REVIEWER=LEVEL`, or a model with `--model REVIEWER=MODEL`, only as the user asked, and the same ones for both packets. The
user's yes covers exactly the sendings that the question named, each of them once: this version of the paper, these reviewers and these
prompts. Ask again before any other. Add nothing to a packet, and add no text for models to the paper. Keep the folders of the panel
outside the folder of the paper. Report a score as one model's answer to one prompt, and never as a forecast. Return the result in your
answer and change no file.
```

`main.tex` is a LaTeX source, and the packet takes none, so the brief asks for the PDF:

```text
Build the packets from the PDF of the paper as it stands, or from a Markdown (.md or .markdown) or text (.txt) draft that has no PDF. A
LaTeX source or a file of another kind makes no packet. If there is no such PDF, build one outside the folder of the paper, as the
project builds it and without shell escape. ...
```

The record then describes the draft before anything is changed, with what came of the panel, and the rounds measure against it:

```text
Run python3 ".../.claude/skills/paper-writing/scripts/validate.py" <main.tex> --sheet <sheet of the questions step> --concerns <concern
sheet> --json <record>, with --root <dir> if LaTeX is compiled from another folder, and with --panel <folder of the packet with the form,
or of the only packet> if a panel read the paper. Of two packets, the reviews under the one line go in with --review
<reviewer>=<review.md>, one for each reviewer that is ok in the table of that packet. Fill in the concern sheet before that, as
references/concerns.md of the same skill says. concerns.py in the same folder writes an empty one with --new <concern sheet>. If the panel
step filled one in, go on with that one. Leave out the input that you do not have, and a PDF that is older than the source. ... With --baseline <earlier record> it also prints what differs. Exit 1 means that a
check could not run on the input that it got, such as a draft that includes a file which is not there, and nothing of that check is
compared. Exit 2 means a wrong call or a draft that is not text in UTF-8, and then there is no record. ...
```

A type without a panel refuses the same wish:

```text
$ nstack plan "Answer my reviewers" --type paper-revision --reading '{... "panel": ["claude"] ...}'
nstack: This reading cannot be used:
  "panel" is not a field of paper-revision. The panel sends the paper to the service behind each reviewer that it names. That is only
  for the authors' own paper before its submission, when they asked for it or agreed to it and named the reviewers, and never for a
  paper that someone was given to review, so only paper-improve and paper-review have a step for it
(exit code 1)
```

## A study before its data are collected

For "字幕の4条件を比べる実験を計画して" (plan the experiment that compares four caption conditions), the type is `paper-plan`, and the reading has `"text": "propose"` and `"stage": "plan"`. There is no manuscript. The rubric step runs `rubric.py --stage plan`, and the second step changes no file:

```text
/paper-writing Use the plan stage for the named study, which needs no manuscript. Map each research question to a comparison, its
controls, its analysis and what each outcome would mean, by references/plan.md and references/statistics.md of the skill. Run no
experiment. ... Return the result in your answer and change no file.
```

## Consent before text leaves the agent

For "Polish the English in my paper with humanizer_academic", the reading is the same with `"use": ["humanizer_academic"]`. The polish step goes to humanizer_academic, which can hand text to another model. It carries the `paid_api` gate. The rubric step is over by then. The task waits until the user's approval is recorded and the gate is checked again:

```text
$ nstack gate check TASK polish
approved: False
missing: ["paid_api"]
(exit code 3)
$ nstack approve TASK paid_api --by agent
nstack: paid_api takes only the user's own approval, not one by agent. Ask the user. Only after an explicit yes, run: ...
(exit code 3)
$ nstack approve TASK paid_api --by user
$ nstack step start TASK polish
nstack: The approval for step polish is recorded. To go on, run nstack gate check TASK polish
(exit code 3)
$ nstack gate check TASK polish
approved: True
missing: []
(exit code 0)
$ nstack step start TASK polish
(exit code 0)
```

The invocation tells the skill to edit in place and not to use its rebuild mode. That mode needs `"text": "rebuild"`, which the host states only when the user asked for it.

"Polish my abstract without humanizer_academic" gets the reading with `"refuse": ["humanizer_academic"]` and the limit "without humanizer_academic". The step goes to `wstack.paper-writing.polish` with no gate.

## Japanese polishing and yomiyasu

yomiyasu was installed. For "この日本語の文章を推敲して" (polish this Japanese text), `skills.use` is empty. The step goes to `builtin.write`, and its `reason` says how to ask:

```text
wstack.yomiyasu not used: upstream runs yomiyasu only when the user asks for it; name yomiyasu to use it
```

With `"use": ["yomiyasu"]`, `wstack.yomiyasu` owns the step. If the reading also said that the text is English, yomiyasu would not own it, and the plan would have this warning:

```text
yomiyasu was asked for and is not used: it takes language = ja, and the reading says en
```
