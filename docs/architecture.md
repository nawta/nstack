# NStack architecture

Status: MVP implementation, 2026-12-06. Upstream facts cited here are verified in [upstream-analysis.md](upstream-analysis.md).

## Summary

| Decision | Choice |
| --- | --- |
| What NStack is | A small planner, task-state store, and policy checker, plus a `/nstack` skill that tells the host agent how to use them. It does not re-implement any gstack, pstack, or gbrain workflow. |
| Runtime | Python 3.11+ standard library only (`tomllib`, `json`, `fcntl`, `subprocess`). No package install needed. |
| Config format | TOML (read with `tomllib`). State and registry files are JSON. |
| Routing | Deterministic rules over the request text plus explicit flags. The agent can override the chosen workflow. Writing work is the exception: the host agent chooses the type and states what the request allows, and NStack checks and enforces that statement. |
| Execution | The host agent executes each step. NStack emits a plan that names the upstream entry point and how to call it on the current host, then records results. |
| Upstream coupling | Upstreams stay separate installs. NStack keeps a pinned registry (`registry/`) and checks it against real checkouts in tests. |
| Memory | gbrain is optional. NStack reads from it, proposes save candidates, and writes only after an explicit approval command. |
| Research | RStack lives in `rstack/`. MVP ships `rstack-experiment-design`, `rstack-research-hillclimb` and `rstack-reproducibility-check`; the other three skills are registered as `planned`. |
| Writing | WStack is a provider with five upstream skills, four for text and one for plots. Their modes, checks, languages and conditions are registry data. |
| Kaggle | KStack is a provider with four upstream skills. Each owns one step of the workflow `kaggle-survey`. |

## Why a separate layer is needed

gstack, pstack and gbrain each solve part of the problem, and three gaps remain when they are installed side by side.

1. **Two routers that both want to be on top.** gstack's `/gstack` and `/autoplan` and pstack's `poteto-mode` each pick workflows. Neither knows about the other, and neither has a cross-skill recursion limit (upstream-analysis.md, gstack and pstack sections). Installing both gives the agent two competing top-level instructions.
2. **Overlapping steps with different side effects.** Both packs review code, test, commit and open PRs, with different publication rules: gstack `/review` never commits, `/gstack-ship` pushes and opens a PR, and pstack's `hillclimb` commits every accepted win while `autopilot-full` merges. Running both packs' versions of a step doubles the cost and can publish twice.
3. **No research process and no shared memory contract.** Neither pack freezes an evaluator, separates exploration from confirmation, or records failed hypotheses in a form another session can read. pstack's `recall` and `reflect` work on transcripts and skill files, not on gbrain.

NStack sits above the packs and fills these gaps. It picks one workflow and assigns each step to exactly one owner. It refuses to start a nested orchestrator, keeps task state on disk, and adds the research checks.

## Layers

```text
User request
   │
   ▼
/nstack skill (host-specific SKILL.md, thin)
   │  runs
   ▼
nstack CLI (nstack/, Python stdlib)
   ├── classify      request → task type, size, risk, flags
   ├── reading       for writing: form for the host's reading, and the checks on it
   ├── route         task type + profile + installed providers → workflow plan
   ├── registry      skills.json / capabilities.json / upstreams.json + host detection
   ├── policy        conflict detection, recursion guard, approval gates, budget
   ├── state         .nstack/tasks/<id>/state.json + events.jsonl + checkpoints
   └── adapters      gstack, pstack, separate_skills, gbrain, hosts (claude, codex, cursor)
   │
   ▼
Host agent executes each step through the upstream entry point
   (gstack leaf skill, pstack poteto-mode playbook, WStack skill or script, KStack skill, RStack skill, or built-in agent work)
```

## Components

### Registry (`registry/`)

- `upstreams.json`: for each upstream, the repository, the pinned commit and version, the license, and per-host install locations. `nstack registry validate` rejects an upstream of WStack or KStack with no 40-character pin, no `license` key, or a host that has neither `locations` nor an `unsupported` status with a note.
- `skills.json`: one entry per entry point that NStack may route to. Fields:
  - `id` (e.g. `gstack.review`, `pstack.playbook.hillclimb`, `rstack.experiment-design`, `builtin.implement`)
  - `provider`
  - `upstream_path`: path inside the upstream repo, so a test can check that it exists
  - `kind`: `skill`, `playbook`, `mode` (one mode of a skill), `check` (a script inside a skill) or `builtin`
  - `capabilities`
  - `side_effects`: `edits_files`, `commits`, `pushes`, `opens_pr`, `merges`, `deploys`, `writes_memory`, `writes_memory_conditional`, `calls_paid_api`
  - `inputs`, `outputs`, `permissions`, `done_when`. A writing entry's permissions say whether it reads the network (`network_read`), writes a cache in the home folder (`writes_cache`), runs a script that the skill ships (`runs_bundled_script`) or runs a plot script that the step wrote (`runs_written_script`)
  - per-host `invoke` instructions
  - `status`: `available`, `degraded`, `unsupported` or `planned`
  - for the skills of WStack and KStack: `upstream` (the key in `upstreams.json`), and where they apply `suits` (fields of the host's reading with the values that the entry accepts), `only_if_asked` (the entry owns a step only when the user names its skill, with the reason), `gives_way` (the entry keeps its place in the order of owners when the user names its skill), `python_module` (a module that a script needs) and `needs` (the other files that the entry runs or reads). An upstream can list `mode_files`, which every mode of the skill needs

  These annotations are NStack-maintained, because upstream frontmatter carries only names and descriptions.
- `capabilities.json`: capability → ordered owner list per profile, and whether the capability is *exclusive*. Exclusive capabilities are `commit`, `open_pr`, `release`, `merge`, `memory_write` and `autonomous_control`; one task may have only one owner for each. A capability can also list the `evidence` that `step done` needs.

  `paper_review` is the review step of a research plan, as in 0.1.0. `manuscript_review` is the review of a `paper-review` plan, which the paper-writing skill can own.

  A writing capability has two more fields. `manuscript` is `report` or `edit`, and `done_when` holds the criteria that apply to every owner. `nstack registry validate` rejects five mistakes: a `report` capability with an owner that edits files, an `edit` capability with an owner that does not declare its edits, a writing capability with no built-in owner, an owner that does not declare the capability, and evidence other than `review_findings` for a report or `modified_files` for an edit.

Host detection checks real files:

| Item | Where NStack looks |
| --- | --- |
| gstack on Claude Code | `~/.claude/skills/gstack/<dir>/SKILL.md` |
| gstack on Codex | `~/.codex/skills/gstack-<dir>/SKILL.md` |
| pstack on Claude Code | the Claude plugin cache, found by searching `~/.claude/plugins` for `pstack/**/skills/poteto-mode/SKILL.md` |
| WStack and KStack skills | `SKILL.md` in each folder that `locations` lists for the skill and host in `upstreams.json`, and every file that the entry needs; see [compatibility.md](compatibility.md#fallbacks) |
| gbrain | `gbrain` on `PATH`, answering a `gbrain call search` health probe |

### Classifier (`nstack/classify.py`)

Without `--type`, the classifier assigns one of nine task types:

- `product-development`
- `feature`
- `bug-fix`
- `performance`
- `autonomous`
- `refactoring`
- `research`
- `investigation`
- `review-only`

It also returns a size, a risk level and flags (`touches_ui`, `needs_measurement`, `unattended`, `paper`, `has_spec`). It uses keyword and pattern rules in `config/routing.toml`, so a user can edit them. Every classification records the rules that matched, so the agent can see why. `--type` overrides it.

The seven writing types, `paper-draft`, `paper-improve`, `paper-review`, `paper-figures`, `paper-revision`, `paper-plan` and `prose-polish`, are reached only through `--type`. When a request has a word that suggests writing work, such as "manuscript" or "推敲", the result also has a `writing_hint` with the candidate types. It is advice for the host agent. It is not precise, and it changes no type, no confidence and no step. A request to improve or validate a paper gets the hint `paper-improve`, and one to polish it, to brush it up or to make it read less like a model wrote it gets `prose-polish`. The upstream has a mode for each of the three. The classifier can still class such a request as `bug-fix`, because its rules go by words: "Fix the grammar in my paper" has "fix", and 「main.tex の原稿からAIっぽい言い回しを直して」 (mend the wording that sounds like an AI) has 「直して」. The host chooses `prose-polish` for both, by the hint and by the step "Choose the type" of the NStack skill.

`kaggle-survey` is reached only through `--type` too, and needs no reading. A request that has "Kaggle", "competition" or "コンペ" and a word such as "discussion", "write-up", "公開" or "リーク" gets a `kaggle_hint`, which is advice in the same way. It also finds requests for other work, such as a check of the user's own model for a leak. The skill tells the host which requests are a survey and which are not, and to ask the user when a request wants both.

### The host's reading of a writing request (`nstack/reading.py`)

NStack does not try to tell from the text of a request what the user allows. The host agent has the request in front of it and answers to the user, so the host reads it. NStack demands the reading, checks it and enforces it.

A reading is a JSON object. Every type needs `target`, `skills` (with `use` and `refuse`), `limits` and `not_limits`. The other fields depend on the type:

| Type | Fields |
| --- | --- |
| `paper-draft` | `text`, `polish`, `figures`, `layout`, `language`, `stage`, `ruled_out` |
| `paper-improve` | `text`, `layout`, `panel`, `stage`, `ruled_out` |
| `paper-review` | `layout`, `compare`, `session`, `panel`, `stage` |
| `paper-figures` | `figures`, `stage`, `ruled_out` |
| `paper-revision` | `manuscript`, `figures`, `reply`, `stage`, `ruled_out` |
| `paper-plan` | `text`, `stage`, `ruled_out` |
| `prose-polish` | `text`, `document`, `language`, `stage`, `ruled_out` |

`nstack plan "<request>" --type <type>` without `--reading` exits 1 and prints the form: one line per field, with every value and what it says. The saved task records the reading as given, with credentials and e-mail addresses redacted as in every record.

**Checks.** `nstack plan` refuses a reading, and says what is wrong with it, in these cases:

- A field is missing, unknown, or has a value that it does not take. Silence is never read as permission.
- A skill name is unknown, or a name is in both `skills.use` and `skills.refuse`. `"refuse": "all"` covers every name.
- A field allows an edit, and `ruled_out` names that field. `ruled_out` holds the fields whose edit a limit rules out, as the host judges it. It needs an entry in `limits`.
- A field says `rebuild`, and `skills.use` does not name humanizer_academic, the only skill with that mode.
- `panel` names a reviewer, and the reading refuses paper-writing, which has the script of the panel.
- `panel` stands in a reading of a type without a panel. The error says why the type has none.
- An entry of `limits` or `not_limits` is not in the request character for character.
- One sentence of the request is in `limits` and in `not_limits`. NStack compares the places in the request, so a part of the sentence in one list and the whole sentence in the other counts too. When the same words stand in the request twice, the host has to quote more of the words around them.
- A sentence of the request may restrict the work, and the reading passes over it. NStack looks for a negation, a condition, a delay ("later", "保留"), an amount ("max 100 words", "100字まで"), a need for approval ("my approval", "許可"), a need for secrecy ("confidential", "社外秘") or a word such as "only", "chat" or "だけ", in English and Japanese. Typographic apostrophes and full-width letters count as plain ones, and an English word is found next to Japanese letters. Each word that it finds has to stand inside an entry of `limits`, or the whole sentence has to be in `not_limits`. The error quotes the sentence.

The last check finds too much on purpose, and it decides nothing. It makes the host look at the sentence. A restriction without any of these words, such as "a colleague is working in that file", is not found.

**Sentences.** This check works on sentences, and NStack ends one only where nothing suggests that it goes on. An abbreviation such as "Fig." does not end one, and neither does the number of a list item, a mark before a small letter, a digit or a comma, or a mark inside a quotation that goes on. A sentence also goes on when another sign than an opening bracket stands directly behind the mark, because that sign can close a quotation. A line break does not end one, and the end of a paragraph does. In a request without capital letters, the errors therefore quote more than one sentence at a time.

**Paragraphs.** Where a sentence ends is not always certain. An abbreviation that NStack does not know looks like an end. So the briefs quote more than the sentence. They give each limit as the host copied it, and then once each paragraph that holds a limit and something else. A paragraph ends at an empty line, unless a colon stands before it, or a digit or a sign after it, as in a list. What stands next to a limit in its paragraph, such as a list that it introduces or a second restriction, is in the brief that way.

`--reading` with one of the nine other types or with `kaggle-survey` is an error, because those workflows cannot keep to it.

**Stage.** `stage` is `plan`, `draft` or `submit`, and each type has its usual one last in the form: `plan` for `paper-plan`, `submit` for `paper-review` and `draft` for the rest. The invocation of the rubric step names it, for the script as `--stage` and for every owner in a sentence. Every plan for a paper starts with that step, and a `prose-polish` of another text has none. The stage allows nothing, so a child states its own. In a `paper-review` it also decides about the packet, which is described under [Router](#router-nstackrouterpy).

**Panel.** `panel` lists the reviewers that the user named, from `claude`, `codex` and `gemini`. The command that sends a paper needs each of them by name, so the names come from the user and not from the host. `[]` is the default: nobody is named, the plan has no panel, and nothing is sent. One field holds the wish and the names, so no reading can ask for a panel without saying who gets the paper. If the user asked for such reviews and named nobody, the form tells the host to ask who. For a `paper-review` of the user's own paper whose request says nothing of such reviews, the skill and the form tell the host to offer them once before it states its reading, and the answer goes into the field (D31). The question of the skill is the one of the upstream's review mode, and it names the venue besides, so that it asks all that the gate of the step asks. The skill also lists the cases without an offer. The reading says nothing about the model or the effort of a reviewer (D26), or about which of the two prompts of a panel the user took (D30).

**Grants.** Each editing step names its field as `grant` in the workflow file. The step that designs a figure and the step that draws it share `figures`. No other editing steps of a workflow share a field.

| Field | Value that allows edits | What the step may change |
| --- | --- | --- |
| `text` | `edit`, and `plain` and `rebuild` in `prose-polish` | the text, and in a `paper-plan` only the file that the target names for the plan |
| `polish` | `edit`, `plain`, `rebuild` | the wording of the text |
| `figures` | `design` | the figures, tables and captions, and in the drawing step only the plots and the scripts that draw them |
| `manuscript` | `revise` | the text of the manuscript |

With `propose`, the step keeps its owner, reports the proposed text, has no `edits_files` side effect, and needs `review_findings` as evidence. With any other value, the step is skipped. A skipped step of a writing plan keeps its reason, and has no invocation, no brief and no done criteria, so a host that reads the plan finds nothing to follow in it. The step that draws is in the plan only with `"figures": "design"`, because a proposal has no image. No step of a `paper-review` plan edits. A reply to reviewers is reported and never written to a file.

`plain` is an edit with the plain mode of paper-writing, for a request that a text read less like a model wrote it and for no other polishing. Whoever owns the step, its brief allows a change of the wording alone. The mode takes a paper in English or Japanese. Any other text goes to the owner that it has under `edit`, and a polishing skill that the user names still owns the step. The value is an edit, so a user who wants the new wording in chat only gets `propose`, which the polish mode takes.

`rebuild` is an edit with the rebuild mode of humanizer_academic. The mode deletes content, has the section written again from a list of claims, and can hand that list to another model. Its upstream procedure saves the claims, the list of what must stay and the prompt as files, and it describes no way without files. So `rebuild` is a value that edits, and a proposal cannot use the mode.

`feedback` is for a request that asks what to improve and wants no new text. It puts `polish_feedback` into the plan in place of `polish`. That step only reports, and its done criteria forbid replacement text. For a paper, the polish mode of paper-writing owns it and gives its findings alone. For any other text, the "Review only" request of humanizer covers English. yomiyasu and humanizer_academic describe no feedback without a rewrite, so the built-in agent covers the other languages.

**What NStack cannot check.** NStack cannot tell whether the reading is right, or whether the host passed on the request word for word. It does not judge what a limit means. A reading with `"text": "edit"`, the limit "Do not edit the file" and an empty `ruled_out` gives a plan that edits and quotes the limit. Two rules in the skill cover this. The host shows its reading with the plan, and it reads the request once more before a writing step changes a file.

### Router (`nstack/router.py`)

The router loads `workflows/<type>.toml`, drops steps whose `when` condition is false, and assigns each step to the first installed owner. Missing providers degrade in this order:

1. another installed provider with the same capability;
2. the `builtin` entry, which is the host agent doing the work directly with NStack's done-criteria;
3. `blocked`, with the reason stated.

The workflow file of a writing step names no owner. The router takes the owners of the capability in registry order. It drops the skills in `skills.refuse`, and those whose `suits` condition does not fit the reading, also when `skills.use` names them. Skills in `skills.use` go to the front. An entry with `only_if_asked` owns a step only when `skills.use` names it, as for yomiyasu and humanizer_academic. An entry with `gives_way` does not go to the front with its skill. The polish and plain modes of paper-writing have it, so that a polishing skill named next to paper-writing owns the polishing. The drawing in the figures mode has it too, because that mode leaves plots to figures4papers. When the router passes over an owner, the `reason` of the step says why. If the skill is not installed, the plan also lists it in `missing_skills` with the upstream install command. A skill in `skills.use` that fits no step is a warning, which says what the skill takes and what the reading says. It is not an error, because a request can name one skill for its English text and another for its Japanese text. Two cases have no warning. A named skill can fit a step that another named skill owns, and `rebuild` can fall back to another mode. The plan then gives the reason in the step, or nothing. Each writing step carries `side_effects` and the `evidence` that `step done` needs, and its brief quotes the target, the limits of the reading and the paragraphs that the limits come from.

**Drawing.** `figure_drawing` is a capability of its own, because its owners differ from those of the design. figures4papers comes first and has no `only_if_asked`, so it owns the step whenever it is installed. The figures mode of paper-writing and then the built-in agent stand in for it. The design step decides which data a plot shows and where the manuscript includes the image. The drawing step writes the script and the image, and its brief rules out running other scripts of the project.

**Study plans.** `study_planning` is the one step of `paper-plan` after the rubric. The entry `wstack.paper-writing.plan` calls the skill at its stage `plan`, which is a checklist and no mode of its table. It edits under the grant `text`, like a draft, and its scope is the file for the plan.

**The record and the rounds.** `draft_record` runs `validate.py` of paper-writing on the draft as it stands, with the sheet of the questions step and the concern sheet. It comes after a panel and takes its folder, so the record holds the status and the score of each reviewer. It is a report, and the record is a working file of the host outside the folder of the paper, like the two sheets. `draft_improvement` is the mode `improve` of the skill under the grant `text`. It reads the record, changes the text and measures again, for at most three rounds. With `"text": "propose"` it works on a copy outside that folder. The layout comparison is a part of the record and no step, so `"layout": "yes"` lets both steps give `validate.py` the PDF, if it was built from the draft as it then stands. A check that did not read the whole draft, for example because it includes a file which is not there, says nothing about the draft, and nothing of it is compared. A draft that is not text in UTF-8 gives no record.

**The packet and the panel.** Both run `panel.py` of paper-writing, and they are two capabilities.

- `review_packet` builds what the assistant of a reviewer would get, sends nothing and reports the signs of the authors in the paper. It also reports what the file holds and the packet leaves out, such as words that the pages seem not to show. It is in a `paper-review` at the stage `submit`, with or without a panel. The checklist of that stage asks for the same command. Of a PDF the packet holds pictures of the pages and no text. A Markdown or text draft goes in as it is, so a reviewer reads its comments too. The script takes each comment of a Markdown draft for a sign, and the brief of the panel asks for a copy of that text file without a comment that is not meant for a reviewer. Without PyMuPDF there is no packet of a PDF, and the step looks by hand.
- Neither step takes a LaTeX source. NStack looks at no file of the paper, so a plan has the same steps when the target is a LaTeX draft without a PDF. The briefs of both steps have the host build the PDF outside the folder of the paper, as the project builds it. If that fails, the packet step looks by hand, and the panel sends nothing and is reported as unavailable. A PDF with comments, highlights, drawn marks or form fields makes no packet either, and the briefs ask for a print of it to a new PDF, because a mark that is taken off shows what it covered. A mark that does not print shows it too, so they also ask for a look at every picture of the new packet. A damaged PDF makes no packet, and the briefs ask for a new export of it, because the script would take a print in which the lost pages are blank.
- `blind_panel` sends the paper to the services behind the command lines of the reviewers that `panel` names. It is in a `paper-review` or `paper-improve` only when `panel` names one, and `skills.use` has no say in that. Its brief names the services, and its invocation has the command with a `--reviewer` for each of them and an effort for Codex. Each reviewer gets the paper in two packets, one with the review form or the form of the venue and one with the single line of `--prompt short`, unless the user took one of the two. The one command stands for both packets. The step has the `paid_api` gate whoever owns it, because the built-in agent may find the script in a copy of the skill that lacks another file. `step start` also refuses it (exit 2) when the stored reading names no reviewer. If the user said yes to exactly this sending before the plan, the skill has the host record that yes at the gate in place of a second question (D32). The commands cannot see such a yes, so they ask for it like for any other.
- The upstream asks the authors before each sending of each version, so also before a panel on the changed draft. In a plan, the panel runs once, and the invocation of the rounds rules out `panel.py`, because the approval was for one sending.
- `validate.py` puts a row for each reviewer of the panel into the record. It reads them from the record of the run and from the reviews, and not from `panel.json`. That sends nothing. The record, the rounds and the review give it or `concerns.py` the folder of the packet with the form as `--panel`, and each review under the single line as `--review`, under the name of its reviewer. So a reviewer counts once, a quote can come from either review, and a score under the other prompt does not look like a change of the draft.

**Questions.** `question_check` runs `questions.py` of paper-writing. The host fills in a sheet that says where the text answers each question, and the script looks the quotes up. The step is a report. The sheet is a working file of the host, and the brief, the invocation and the done criteria keep it outside the folder of the paper. In a review, the step comes before the ranking of the findings. In a draft, it comes before the polishing, and in a `paper-improve` before the record, and both start from the open questions. It is the one check that reads the text before the polishing changes it. Without the skill, the step reports that the check is unavailable, because NStack has no copy of the questions.

**Concerns.** The concern sheet of paper-writing says which kinds of concern a draft leaves open, and `concerns.py` looks its quotes up. It has no step of its own, because the skill fills it in from what a step has just found (D29). The panel fills it in from its reviews, the review from the findings of the steps before it, and `reviewer_concerns` from the reviews that the user has. In a `paper-improve`, the record step fills it in, or goes on with the sheet of the panel step, so that the first record holds it. The invocation of each of these steps, and that of the rounds, keeps the sheet outside the folder of the paper. An entry that runs `concerns.py` or `validate.py` lists `concerns.py` under `needs`, because `validate.py` imports it also for a draft without a concern sheet.

**Changes.** The plain, polish, improve and revision modes of paper-writing take a reading of the draft with `changes.py` before the first edit, and give every change a reason. The text that every mode reads first asks the same of any edit to a draft that a person has read, so the invocation of the write mode says it with that condition. This has no step of its own, because the step that edits is the one that knows its reasons. The invocations of the five entries name the script and its page, and keep the readings and the sheets outside the folder of the paper. `mark` copies the text files of the draft into the folder that `--readings` names. Only `undo` writes into the draft, and the invocation of a step that may not edit rules that out with every other change of a file. A polishing skill that owns the step in place of one of these modes has no such sentence, because it does not ship the script.

**The main claim and the text that stands.** The pages of paper-writing leave the text of a draft that a person has read as it stands. A change needs a request of the authors in this round, an error in the places that they allowed, a reviewer's point that they decided to answer, or another change that it follows from. The rest is a proposal. The pages also want the main claim as one plain sentence with its scope in the experiments and the Discussion, and a revision gives the claim stronger grounds and no condition. The done criteria of `claim_evidence`, `reviewer_concerns`, `manuscript_revision`, `prose_polish` and `draft_improvement` say the parts of this that their step needs. They stand in the capability and not in the invocation, so the built-in agent and the other polishing skills have them too. A criterion that asked for the narrowest action, or for every hedge as it was, would make an agent choose between the plan and the page. A limit of the user comes first, so a claim that may not change gets a proposal.

**Trends.** The write and review modes of paper-writing name `trends.py`, which counts the terms in the titles of accepted papers, and the improve mode reaches it through the page of the concerns. No invocation names it, because the pages of the skill say when to use it. The entries of these modes list its files under `needs`. The database is a file of the skill, so it is as recent as the installed copy, and no sentence of a plan rests on a number in it.

**What an invocation rules out.** The modes of paper-writing do some work without being asked. Each of them can run `layout.py` on a draft PDF and draw a plot, with figures4papers if that skill is installed. The polish mode gives `validate.py` the PDF, which compares the layout too. The checklists and the rounds name `panel.py`, and the review mode offers the panel to the authors before its first step. The writing, figures and review modes apply conventions that the skill measured in award papers, and the revision mode drafts a reply. The router therefore ends the invocation of every active writing step with the sentences of this table, whoever owns the step and on every host:

| Sentence | It is left out when |
| --- | --- |
| `Do not run layout.py, and give validate.py no --pdf.` | the step is the layout comparison, or it is the record or the rounds and the reading says `"layout": "yes"` |
| `Use no measured conventions of award papers, such as those in exemplars.md.` | the reading says `"layout": "yes"` |
| `Do not compare the writing with other papers.` | the reading says `"compare": "yes"` |
| `Draw no plot.` | the step is the drawing |
| `Do not use the scientific-figure-making skill.` | neither the reading nor the parent task refuses figures4papers |
| `Do not use the paper-writing skill or its scripts.` | neither the reading nor the parent task refuses paper-writing |
| `Do not offer the panel.` | the step is the panel, which runs it. The host makes the offer before it states its reading |
| `Do not run panel.py.` | the step is the panel, or it is the packet and nobody refuses paper-writing |
| `Write no reply to the reviewers.` | the step is about the reply, or the type is not `paper-revision` |
| `Return the result in your answer and change no file.` | the step may edit |

A reading without the field `layout` or `compare` does not ask for that work, so the sentence is there.

The second sentence rules out that a mode measures the paper against the tables of `exemplars.md`, from which it would take a word budget or the length of a caption. The third rules out that it opens other papers and compares the writing with them. The layout comparison and the mode `compare` do this work when the reading asks for it. `wording.py` does neither. It takes the rates of award papers from `wording.json`, picks by them the lines of an English draft that the agent reads again, and prints the draft beside them. So in a step whose owner reads `plain.md` or runs `validate.py`, the second sentence ends with `, except the rates by which wording.py picks the lines to read again.` and the third with `, except by the rates of wording.py.` These are the write mode and its claim table, the plain, polish, improve and review modes and the record. The router knows them by the files in the registry (`READS_BY_RATES`). Every other step has both sentences as they stand in the table, so a step of another skill, or one for a user who refuses paper-writing, does not name a script that it may not run.

Two steps get sentences that no other step has. The packet step runs only the packet command of `panel.py`. If the user refuses paper-writing, it has another brief, `by_hand` in the workflow file, which makes no packet and runs no script. The invocation of the panel has the demands of its upstream (`PANEL_DEMANDS`): send nothing for a paper that someone gave the user to review, build a packet for each of the two prompts first, or for the one that the user took, and read what each prints, send each only with `panel.py run DIR --send`, a `--reviewer` for each reviewer that the reading names and an effort for Codex, change an effort or name a model only as the user asked and alike for both packets, ask the user again before any other sending, add nothing to a packet and no text for models to the paper, keep the folders of the panel outside the folder of the paper, and report a score as one model's answer to one prompt and never as a forecast.

A condition in a writing workflow is a table of fields and values, such as `when = {figures = ["design", "propose", "audit"]}`. A list in the reading, such as `panel`, meets it when one of its names is accepted. The three replies to reviewers are three capabilities with one step each, so the value of `reply` picks the entry before any skill name does, and a check, a new reply and a rewrite have their own done criteria.

Bug fixes and refactorings never get product-discovery or design-review steps, because those workflow files do not contain them.

### Policy (`nstack/policy.py`)

- **Conflict detection.** It rejects a plan in which an exclusive capability has two owners. A second review is allowed only as an *independent review*, and only when three conditions hold: `verification.independent_review` is `always`, or it is `adaptive` and the risk is high or the diff is large; the reviewer's provider or model differs from the implementer's; and the review step is asked to report without editing. gstack `/review` can apply fixes in its interactive mode, and the skill decides its read-only mode in its own instructions rather than through a flag (upstream-analysis.md, gstack section). The registry therefore marks it `edits_files: true`, and the plan brief asks it to report and stop. gstack `/qa` commits its fixes, so it is never used as an independent reviewer.
- **Recursion guard.** Plans never route to an upstream orchestrator: `gstack.router`, `gstack.autoplan`, and pstack `poteto-mode` without a named playbook. The plan for a pstack step names one playbook and tells the agent not to invoke `/nstack`, `/gstack` or `/autoplan` inside it. The task state stores `orchestrator_depth`, `parent_task` and `active_step`. The guard follows lineage, not the project:
  - `nstack plan --child-of <task>` creates a child at depth `parent + 1` and refuses depth > 1;
  - a second child for a step that has an active or blocked child is refused, also when it would come from reopening one;
  - a child needs a parent that may work and a parent step that is pending, failed or running. It can be planned ahead. It works only when the parent step runs or could start: the steps behind the parent step are done or skipped, unless the step was forced to start, and every gate of the parent step has its approval;
  - a plan that replaces a child works for the same parent step, with the same checks, unless `--child-of` and `--step` name another one;
  - a child of a writing task is a writing task with a request of its own. The limits of the parent go into its briefs, and the skills that the parent refuses stay refused;
  - every field of a writing child asks for the same work as its writing parent or for less. `COVERS` in `nstack/reading.py` lists, for each field and each value of the parent, the values that a child may have. `language`, `document` and `stage` are not in it, because they describe a text and allow nothing. A field that the parent does not have covers only its last value, with one exception: the figure audit of a review covers `"figures": "audit"`. The `text` of a `prose-polish` or `paper-improve` plan is compared with `polish` of a draft. `skills.use` and `panel` of a child name only the skills and the reviewers that its parent names there, because the host writes the request of a child, and not the user;
  - an editing step of a writing child needs a parent step that may make the same kind of edit, and `rebuild` needs a parent step with `rebuild`. The step that designs a figure also covers the drawing, so a figure plan can work for it. The step that draws does not cover a design. The rounds that improve a draft also cover a polish, and a polish covers no rounds (`COVERS_TOO`). Under an engineering parent, it needs a step whose owner is not `read_only` in the registry;
  - only a child of a panel step has a panel, also under an engineering parent, whose request nobody read for one. The approval for the parent does not count for the child, which has a gate of its own;
  - a child of a writing task that has an editing step or a panel gives the `target` of its parent, character for character. NStack cannot tell whether another target lies inside that one, so it refuses every other text. The two are compared by `target_id`, which is taken before redaction. The request of the child names its part of the target;
  - `state.save` makes these checks, so a caller of the Python functions gets the same answer as the command line. It also refuses a plan whose briefs do not quote the limits of the parent, or that gives a step to a skill that the parent refuses;
  - independent top-level tasks in one project may run in parallel;
  - `nstack status` reports a task as stale when its last event is older than `execution.stale_task_hours`, and `nstack close <task> --reason …` ends it.
- **Approval gates.** Each step lists the actions that need approval: push, merge, deploy, destructive delete, paid API, memory write, budget increase, or use of the final test set. `auto_push`, `auto_merge` and `auto_deploy` default to false in every profile. A step whose owner has the side effect `calls_paid_api` always carries the `paid_api` gate, whatever the workflow file or the saved step says, because `gate check` and `step` look the owner up in the registry. `nstack gate check <step>` exits non-zero when an unapproved action is pending, and the task then waits. After the approval, a second `gate check` lets it go on. For a step that is done or skipped, it exits 2 and the task does not wait. `nstack approve <action>` records the user's approval in the state with a timestamp. `paid_api` takes only `--by user`, and `step start` and `step done` exit 3 without it. This approval is for one attempt. It ends when the step fails, when the task or its parent is reopened, and when another step starts that may change files, in the task, in its parent or in a child of either. The event that ends it keeps it under `ended_approvals`. If the other step belongs to another task, this event is `approval_ended` in the log of the task that had the approval, and it names the other task and its step, or no step when that task was reopened while no step ran that may change files. It is written before the start of that step, so that after a crash in between the user is asked again. The same happens when the parent is reopened, and when a child of the task or of its parent is reopened in the middle of such a step. The plan of an engineering task does not say which steps may change files, so every step of it counts unless its owner is `read_only` in the registry. This includes steps such as `verify` and `open_pr`, which seldom change a text, and the user is then asked once more. The attempt of a step that has its approval covers what the child for this step changes, so neither ends the approval of the other. For that reason such a child starts no step that may change files before the step of its parent runs (exit 2). If the child has an approval of its own, that one ends with the approval of the parent, for example when the step of the parent fails. A step that was running when its task was closed needs a new one too, also for `step done`. An approval of `paid_api` on a task whose plan has no step with this gate, such as an engineering task, is no yes to a text. No step ends it, `approve` records it also while a step runs that may change files, and only `reopen` takes it away. A step that the plan skips has the gate all the same, so this does not hold for a writing plan that skips its panel. NStack records the approval. It cannot tell who typed the command, so the host has to ask the user first.
- **Protected settings.** `config/protected.toml` lists keys that self-improvement proposals may not loosen (for example `execution.auto_push`, `verification.require_tests`, `budget.*`, `memory.write_policy`). The proposal writer refuses any change that loosens them.

### Which checks are advisory

NStack is a command line that the host agent runs. An agent that skips the commands meets no check at all. Within the commands, five checks are weaker than the procedure in the skill suggests. The first four behave as in 0.1.0.

| What | What NStack accepts | What the skill asks for |
| --- | --- | --- |
| Evidence of a code review | `step done` closes a `code_review` step with nothing on record. The same holds for every capability without an `evidence` list in `capabilities.json`. | Findings, or what was checked and that no issues were found |
| Content of test results | `state append TASK test_results <value>` takes any JSON value, also `null` or `false`, and that value closes a `verification` step. NStack cannot tell a passed test from a failed one. | The results of the tests that ran |
| Who approves a push or a pull request | `approve TASK push --by <name>` and `approve TASK open_pr --by <name>` take any name, also `agent`, and `gate check` then passes. | The user's explicit yes |
| Waiting for a push or a pull request | `step start TASK open_pr` starts without these approvals. Only `gate check` reports that they are missing. | `gate check` before the step |
| Content of a finding in a `kaggle-survey` | `step done` closes a collecting step or the summary with any finding that is not empty, also with `{"exit_code": 3}`. NStack does not read the exit code, does not look for the report, does not compare its time or the commit of the skill, and cannot tell which files the summary read. | The finding that `done_when` describes, `step fail` after a run that failed, and a summary from what the findings name |

Three approvals take only `--by user`: `paid_api`, a memory candidate, and `final_test_set` for `research confirm`. For these too, NStack cannot tell who typed the command.

### Publication ownership

pstack playbooks publish on their own (upstream-analysis.md, pstack section):

- `feature`, `bug-fix` and `refactoring` end by opening a PR;
- `hillclimb` commits every accepted win;
- `autopilot-stack` pushes early;
- `autopilot-full` merges.

gstack `/gstack-ship` also commits, pushes and opens a PR. NStack therefore gives each workflow a single owner for commits and for PRs and pushes:

| Workflow | Implementation owner | Commit owner | PR and push owner |
| --- | --- | --- | --- |
| product-development | pstack `feature` playbook | pstack playbook (unit commits) | gstack `/gstack-ship`, after approval |
| feature, bug-fix, refactoring | pstack playbook | pstack playbook | pstack `opening-a-pr`, after approval |
| performance | pstack `hillclimb` | pstack `hillclimb` (one commit per accepted win) | pstack `opening-a-pr`, after approval |
| autonomous | pstack `autopilot-stack` | pstack playbook | pstack `autopilot-stack`, which never merges. NStack never selects `autopilot-full`; merging stays with the user. |
| research | builtin agent work and RStack skills | builtin | none by default |
| the seven writing workflows | WStack skills or builtin agent work | none; the user commits | none |
| kaggle-survey | KStack skills or builtin agent work, which write reports and no code | none; the user commits | none |

Each pstack step in a plan carries a `stop_before` list, by default `open_pr`, `push` and `merge`. The plan text tells the agent to stop at that point unless `nstack approve` has recorded the action. Both autopilot playbooks are `degraded` on Claude Code, because they depend on Cursor cloud agents and Cursor's `/loop`.

### Step failures

Each step records a `status`: `pending`, `running`, `done`, `failed`, `skipped` or `blocked`.

- **Order.** A step starts only when every step behind it is `done` or `skipped`. `step start --force --note "<why>"` starts one step early. It does not release the steps after it, which still wait for the steps that were passed over.
- **End.** `step fail` ends a running attempt in any task, also after the task was closed or replaced or the step of its parent ended. Without it, such an attempt would stay on record as running.
- **Retry.** A failed step may be retried once. The failure goes into `known_failures` and into the retry brief. Evidence counts only for the attempt that it was recorded in.
- **Contradiction.** A writing step without the `edits_files` side effect does not close while its attempt has a changed file on record, also with `--unverified`. The way on is to undo the change, fail the step and start it again. The report of the edit stays in `modified_files` and in `unexpected_edits`, which `resume` and `state summary` show. For any step, `--no-changes` is refused when the attempt recorded a changed file.
- **Fall back.** A step whose provider is missing on this host selects another owner for the capability, then `builtin` if needed. An owner marked `degraded` can still be selected.
- **Stop.** A second failure, a failed gate or an exceeded budget sets the task to `blocked`. NStack writes a checkpoint and reports what is needed to continue. It keeps the acceptance criteria as they are.

### Task state (`nstack/state.py`)

The state root is `.nstack/` next to the **main** checkout. NStack finds it with `git rev-parse --git-common-dir`, so a worker in a `git worktree` sees the same tasks as the coordinator. Outside git, the root is `.nstack/` in the current directory. The directory is gitignored by default. Each task lives in `.nstack/tasks/<task-id>/`:

- `state.json` holds the fields listed in the task brief:
  - task id, type, user intent, requirements, constraints, acceptance criteria;
  - current phase, selected skills (the plan) and the reading of a writing task;
  - design decisions, modified files, test results, experiment results;
  - known failures, remaining tasks, resource budget and approvals;
  - `orchestrator_depth` and `parent_task`.
- `events.jsonl`: an append-only log of what happened.
- `checkpoints/NNNN.json`: a full copy of the state at each phase boundary, written by `nstack checkpoint`.
- `artifacts/`: large outputs (logs, reports), referenced by path from the state, never inlined.

The agent reads only what it needs: `nstack state get <dotted.path>`, `nstack state summary` (a fixed-size digest) and `nstack resume` (the summary plus the next step). Each write takes an `fcntl` lock on the task directory and replaces the file atomically, so parallel agents do not corrupt it. A command that reads all tasks, such as `nstack status`, leaves out a task that is gone when it is read, because `plan` removes a new task that it could not save. A state that is there and cannot be read is an error.

| Fields | Written by |
| --- | --- |
| `requirements`, `constraints`, `acceptance_criteria`, `design_decisions`, `remaining_tasks` | `state set`, `state append` |
| `modified_files`, `test_results`, `review_findings` | `state append` |
| everything else, such as the plan, `approvals`, `step_status` and `experiment_results` | the command that the field belongs to, such as `plan`, `approve`, `step` or `research` |

Evidence is never changed or removed. A finding is a text, or an object or list with content. `null`, `false` and `0` are not findings, and `{"issues": 0}` is one. A changed file is a path without a NUL character. A finding, a path, a note that `--force`, `--no-changes` or `--unverified` needs, and the reason of `reopen` need a character that a person can see, so a zero-width space is not enough. `test_results` takes any value, as in 0.1.0. These rules stop a wrong command, not an agent that edits `state.json` itself.

**When a write fails.** When the event of a change cannot be written to the log, the state and the log of the task go back to what they were, and the command fails. If the old state cannot be written either, the change stays without its event, and the command fails too. When `plan` cannot save a new task, it removes the folder of that task, so `--supersedes` replaces nothing. This holds for one change of one task. A command that writes more than that leaves what it wrote before the failure:

- `step start`, `step fail` and `reopen` end the approvals of the other tasks first. The approval of a child that works for a step of its parent with the `paid_api` gate ends before the one of its parent. If the command then fails, these approvals have ended all the same, and the user is asked again.
- `plan --supersedes` saves the new task and then closes the old one and its children. If a closing fails, they are replaced all the same. The next `plan --supersedes` for the old task names the new one.
- `research trial` and `research confirm` write their record before its event and keep it, so that no result is lost. A second `confirm` exits 1, because the result is already recorded. A second `trial` counts the same trial twice, so look at `nstack state get TASK experiment_results` first.
- `research freeze --refreeze` marks the earlier trials and then writes the new hashes. If it fails in between, the old freeze stays, and the same command works again.
- A `step fail` for the second failure of a step, and a `budget check` that finds a limit exceeded, block the task and then write the checkpoint. The task stays blocked without it.
- `worktree remove` removes the checkout before the record, and the same command works again. `memory commit` writes the page to GBrain before it records it in the task.

**Which task may work.** One function, `refusal` in `nstack/state.py`, answers whether a task may start, schedule or do work. These commands ask it: `step`, `gate check`, `approve`, `parallel waves`, `worktree add`, `lock acquire --task`, `memory approve`, `memory commit`, `plan --child-of`, and `research` with `init`, `freeze`, `trial`, `confirm` or `repro`. `resume` and `state summary` ask it too, and show the answer as `cannot_run` with no next step. A task may not work in these cases:

- **For good (exit 2).** Another task names it in `supersedes`. It is a writing task that other rules checked. It is a child whose parent is one of these, or whose parent step is over.
- **For now.** It is closed, or blocked by a second failure or by the budget, and needs `reopen` (exit 1). It waits at a gate for the user (exit 3). It is a child, and its parent is in one of these states. It is a child, and its parent step waits for other steps (exit 2) or for an approval (exit 3).

Approvals have exceptions. `approve`, `memory approve` and `gate check` also work for a blocked task, because an approval leads out of a gate. They work for a task that failures or the budget blocked too, and such a task still needs `reopen`. Only `approve TASK paid_api` exits 1 for it, because reopening would end that approval at once. If the plan of a task has a step with this gate, `approve TASK paid_api` and a `gate check` that misses this approval exit 3 while a step that may change files runs in the task or in a child of it. They name that step and change nothing, because the text does not stand yet. The step that waits for the approval is no such step while it runs, and neither is a step of the child for it. `gate check` for a closed task exits 3 when an approval is missing and 1 when none is.

**Which rules checked a task.** A saved writing task has the number of the rules that checked its plan in `rules`. The present number is `RULES` in `nstack/reading.py`. A task of an earlier version has another number or none, and its plan can allow what a new plan would not. The number is 11 since the approval of a child also ends when its parent is reopened, and with the approval of its parent for the step that the child works for. A task of number 10 can hold an approval from before its parent failed that step or was reopened, so it could send the text in a later attempt without asking. A task of number 9 can hold one from before a step of its engineering parent, or of an engineering child of that parent, changed the text. A task of number 8 can hold one from before its writing parent or its own child changed the text. The plans of number 7 were made for a script that took the comments out of a Markdown draft. They say that a draft without a PDF goes out as text, and that a sign is no finding if the reviewers of the venue may know the authors. The script now names a comment as a sign, so under such a plan a private note could go out without a word to the user. The plans of number 6 tell the host to run `panel.py packet` for a user who refuses paper-writing, which is a script of the refused skill, and a panel step that they skip still says how to send the paper. A task of number 6 also keeps an approval that an earlier attempt has used, so it could send the paper again without asking. The plans of number 5 ask for a print of a PDF with comments, highlights or drawn marks, and for no look at the pictures of the packet. A mark that does not print shows what it covered, so such a plan could send what the authors had covered. The plans of number 4 ask for a copy without the marks, and a mark that is taken off shows what it covered too. The plans of number 3 were made for a command that needed no names. Their step sends with a command that the present script refuses, so an agent would have to choose the reviewers itself, and it asked the user about three services at once, whoever the user had named. The plans of number 2 were made for a paper-writing skill without `panel.py`, so their invocations do not rule it out, and the present skill names it in its checklists. They do not rule out the layout part of `validate.py` either. Under number 1, a paper could go to humanizer_academic without being asked, and the figure steps could draw with figures4papers, which no reading of that time could refuse. Such a task does no work until its request is planned again with `--supersedes`, the parent before its children. A plan gets the number when it is built and not when it is saved. `router.build_plan` puts a `stamp` into a writing plan, with the number of the rules and a SHA-256 of the request and the whole plan. `state.save` and `state.create` refuse a writing plan (exit 2) that has no stamp, that has the number of another version, or that is not as it was built, such as a preview of an earlier version or a plan whose reading was changed after its steps were rendered. They also refuse a plan of another kind in which a step names `side_effects`, because only a writing plan does, and the checks take this field for the word of a stamped plan. The router keeps a copy of the reading that it was given. The stamp finds a mistake, and it is no signature. `step start` also compares the plan with the reading. A step that would edit files starts only when the field that it names as `grant` holds an editing value in the stored reading.

Commands that show a task, write notes, evidence or used budget, make a checkpoint, remove a worktree or close a task do not ask. `step fail` does not ask when the step runs.

**What a command writes in the project.** The five `research` commands above write the files of an experiment. They refuse every writing task (exit 2), because no step of a writing plan runs an experiment. `research validate`, `verify-frozen` and `summary` stay open. `worktree add` needs a step that still has work. In a writing task, the field of that step has to allow an edit (exit 2).

**The moment of work.** The answer holds only while nobody replaces, closes or blocks the task. These changes, the changes of a step status, `worktree remove` and the commands above all take one lock on the state root, `tasks.lock`.

- **Before the lock**, a command reads the files and streams that it was given, and waits for a lease or for the answer of gbrain. So `memory commit` calls `get_page` without the lock.
- **Under the lock**, it asks the rule, takes what it needs from the task and writes. For a trial, that includes the hashes of the frozen files. For a reproducibility record, it includes the folder of the experiment and its seeds.
- **Waiting.** A command waits at most 30 seconds for the lock, and then exits 1 with a message that another NStack command holds it. With `lock acquire --timeout N`, all waits together take at most N seconds. While `put_page` or `git worktree add` runs, the commands of this list wait, for all tasks of the state root.
- **Programs under the lock.** A program that a command starts under the lock inherits the environment variable `NSTACK_LOCK_HELD`. An NStack command inside that program, for example in a Git hook, would wait for the command that waits for it. It exits 1 at once when it needs the lock.
- **Git.** Git and its hooks run for at most five minutes, and then NStack ends them. If Git fails, takes too long or is stopped after it made a checkout, or if the worktree cannot be recorded, `worktree add` removes the checkout and the branch before it reports the failure. It reports only that failure, and not a checkout or a branch that it could not remove. The next `worktree add` for the step exits 1 and names what stayed, because the command refuses a step whose checkout or branch exists already.

**One task for a request.** When the new plan or an existing one is a writing plan, `nstack plan` does not save it while a task for the same request can still run. It exits 2 and names the task, and `--supersedes TASK` replaces it. `reopen` refuses for the same reason. The same request is told by `request_id`, a SHA-256 of the request before redaction. The `/nstack` or `$nstack` in front does not count, and neither do differences in white space. A task of an earlier version has no such identifier, so its redacted text is compared. A host that changes the words of the request has to name the old task itself.

**Replacing in one step.** Under `tasks.lock`, NStack first checks the old task, the parent and the other tasks, and changes nothing if one of these checks fails. Then it writes the new task with `supersedes`. A task counts as replaced because another one names it, so this one write replaces it, together with its children. Closing them afterwards only shows it. If the process stops in between, the old task still cannot run.

### Budget (`nstack/budget.py`)

| Item | How it is measured |
| --- | --- |
| Wall-clock runtime | From state timestamps. |
| Experiment count | From recorded experiment results. |
| GPU hours | From explicit `nstack budget record gpu_hours=…` entries. |
| Tokens and API cost | Recorded only when the agent or user supplies the numbers. Hosts do not expose them to a subprocess. |

`nstack budget check` exits non-zero when a measured value exceeds its limit. It prints which items are unmeasured.

### Adapters (`nstack/adapters/`)

- **gstack.** Maps registry ids to host invocations: `/review` on Claude Code and `$review` on Codex. `ship` is `/gstack-ship` and `$gstack-ship` on both hosts. It never routes to `/gstack` or `/autoplan`. NStack does not read gstack config.
- **pstack.** pstack skills set `disable-model-invocation: true`, so the Skill tool cannot start them. The pstack adapter in Claude Code uses the method pstack documents for its Claude Code harness:
  1. read the installed `poteto-mode/SKILL.md`;
  2. read `playbooks/<name>.md`;
  3. follow that one playbook.

  The plan prints both absolute paths. Upstream pstack has no Codex adapter. On Codex the step is marked `degraded` and routes to the `builtin` owner with the playbook's done-criteria copied into the plan. The standalone mirror `backnotprop/pstack` is listed as an optional Codex source, but NStack does not install it.
- **WStack.** `separate_skills.py` detects the five skills from registry data and builds their invocations. It takes the provider, so KStack shares it. The name in a `SKILL.md` has to be the name of the skill's folder in its repository, or the key in `upstreams.json` when the skill is the whole repository. So the skill of figures4papers is `scientific-figure-making`.
  - A mode is called through its skill: `/paper-writing …` on Claude Code and `$paper-writing …` on Codex.
  - A check is a `python3` command with the absolute path of the installed script.
  - A skill that is installed only as a plugin is called by its plugin name, such as `/yomiyasu:yomiyasu`.
  - NStack reads files only. It never runs a skill, script, hook or installer. When the host agent runs a paper-writing mode, that skill may run its own script, fetch public writing guides from GitHub and keep them in `~/.cache/paper-writing`. The registry lists this as the permissions `runs_bundled_script`, `network_read` and `writes_cache`. When the host agent draws a plot, it runs the script that it wrote, which the registry lists as `runs_written_script`.
- **KStack.** Detects the four Kaggle skills with the same module, by the same rules: the folder, the name in the `SKILL.md`, the needed files and the commit against the pin. Each skill is the whole repository, and is called as `/<name> --competition <slug>` on Claude Code.
  - NStack leaves `<slug>` to the host agent, because it cannot tell a slug from another word with hyphens.
  - The invocation names what the skill does by default. The one for kaggle-model-sync rules out `--source page`.
  - The invocation also says what each exit code of the skill means. The router gives the step two done criteria about the run: whether it is done or failed, and what its finding holds. The table under [After a run](../README.md#kaggle-competitions-kstack) has the ends of a run. The router, the skill, the README and the changelog name the same ones, and a test fails when one of them names another.
  - The finding has the commit of the copy, because the plan does not warn about one at another commit than the pin, and the codes and defaults in the invocation are those of the pin.
  - The step of a Kaggle skill has a second brief, `by_hand`, for the built-in agent, unless the first one fits both. The router adds which APIs the agent may use and that it writes no file, and gives the step a done criterion for a finding without an exit code.
  - The router tells every owner to take the competition from the request, and to ask the user if the request names none.
  - A skill that is missing or lacks a file is in `missing_skills`, as in a writing plan. For an installed copy that lacks files, `REPAIRS` in `separate_skills.py` has a command and a `note` for each thing that Git can find in the folder. A clone on a branch gets the `update` command of the upstream. A clone at a detached commit gets no command, because `git pull` fails there. Both notes name `git status` for a copy that the update does not repair, because neither `git pull` nor `git submodule update` brings back a file that was deleted by hand. A plain copy gets the `install` command and has to be moved away first, because `git clone` fails where the folder exists and `git -C` would act on the repository around it. A folder in which Git gives no answer counts as a plain copy. Where a folder without a `SKILL.md` is in the way, the `note` next to `install` says to move it away. An empty folder is not in the way. A skill on a host that it does not document, or of a provider that is turned off, is not, because no install would change that. The `reason` of the step says why.
  - The step for leaked models has one brief for both owners. It is the only step that searches the web, and it asks for every place that was searched, because a scan without a candidate does not show that nothing is leaked. The script of kaggle-model-leak-scan stores text of cards in the project, which NStack cannot change; see [security.md](security.md#upstream-code).
  - NStack does not look for a Python that can run these skills, because the launcher of each skill does that at every start. A run that finds none ends with exit code 3 and says that the skill `needs Python`. The router, the skill, the README and the changelog have the host agent ask the user before it runs the command in that message, and a test fails when one of them does not.
  - A plan does not warn about an installed copy at another commit than the pin. `nstack doctor` shows it, as for a writing skill. The install command clones the default branch and not the pin.
- **gbrain.**
  - `recall` runs `gbrain call search` and keeps hits whose frontmatter `project` matches, using the `where` filter that the live `search` schema supports.
  - `propose` writes save candidates into the task state.
  - `nstack memory approve TASK CANDIDATE --by user` marks the candidate and records the `memory_write` approval of the task. `nstack memory commit TASK CANDIDATE` needs both, and calls `put_page` with frontmatter (`project`, `date`, `source`, `valid_from`) and `content_origin` (`user_said`, `tool_output` or `inferred`, the values the live schema accepts). `content_origin` defaults to `inferred`; the caller must set `--origin tool_output` for text taken from documents, issues, web pages or logs, which gbrain stores as untrusted.
  - Before any write, a secret and PII scan rejects key-like strings, and the write is refused when `memory.write_policy` is not `explicit` or the candidate is unapproved.
  - When `gbrain` is missing or the call fails, every command returns `{"available": false}` and exits 0, so workflows continue.
- **Hosts.** `claude`, `codex` and `cursor` describe skill directories, invocation syntax (`/name`, `$name`), whether a Skill tool exists, and subagent syntax (`Agent` or `spawn_agent`).

### RStack (`nstack/research.py`, `rstack/skills/`)

The CLI and three installed procedures implement these checks:

- **`rstack-experiment-design`.** Writes a preregistration file, `experiment.toml`, holding the research question, hypotheses, metric, splits, baselines, ablations, seeds, budget and stop rule.
- **`rstack-research-hillclimb`.** Follows pstack's hillclimb loop with research guards. `nstack research freeze` hashes the evaluator files and the split manifest. Every trial compares the hashes when it writes its record, and is rejected if one changed. Trials are labelled `exploratory` or `confirmatory`. The test split can be evaluated only through `nstack research confirm`, which needs an approval and runs once per frozen spec. Every trial, kept or discarded, is appended to `trials.jsonl`.
- **`rstack-reproducibility-check`.** `nstack research repro` records the environment and compares hyperparameter values in `experiment.toml` with values found in matching config files. Comparing README or paper commands and seeds is a manual step. It records:
  - Python and platform;
  - the `uv.lock` or requirements hash;
  - the git commit and dirty state;
  - GPU model and driver when available;
  - seeds and the commands run.

  The status is `unknown` when no config file or hyperparameter value was checked; it is `ok` only after at least one comparison without a mismatch.

`novelty-check`, `statistical-review`, `paper-review` and `research-retro` exist as registry entries with status `planned` and a SKILL.md that states they are not implemented.

### Workflow improvement (`nstack/retro.py`)

`nstack retro` reads `events.jsonl` across finished tasks and counts four things:

- skipped steps;
- failed gates;
- repeated failures;
- the slowest steps.

It writes proposals to `.nstack/proposals/<date>-<slug>.md` as diffs against `config/` or `workflows/`. It never applies them. The user applies a proposal by editing the files, which are in git, so rollback is `git revert`. Proposals that loosen a protected key are rejected when they are generated.

### Parallel work (`nstack/parallel.py`)

- `nstack parallel waves` groups the steps that are neither done nor skipped into waves from their `requires` edges and declared file sets. It puts two steps in the same wave only if they are independent and their file sets do not overlap.
- `nstack worktree add <task> <step>` creates `git worktree` checkouts under `.nstack/worktrees/`.
- `nstack lock acquire <name>` creates an advisory lease in `~/.nstack/locks/`, for example `gpu:0`. The folder is the same for every project, because the leases are for a GPU and other resources that projects share. `nstack lock status` reads this folder. A lease cannot have the name `tasks` when the state root is this folder, because its file would be the lock of the tasks.
- Memory writes go through the single gbrain server, which serializes them; NStack does not open the gbrain database.
- SSH and Slurm execution are not implemented. The step schema has an `executor` field (`local` today) so remote executors can be added later.

## Component status

| Component | Status in this MVP |
| --- | --- |
| Registry, classifier (with confidence), router, workflows | implemented |
| Evidence check on `step done` (changes or test results after `step start`) | implemented; overrides are logged |
| Conflict detection, recursion guard, approval gates, protected settings | implemented; gates are advisory |
| Task state, events, checkpoints, resume | implemented |
| One rule for which task may work, asked again when a command writes; replacement in one step; authority of the children of writing tasks | implemented; what an engineering child of an engineering task edits is not checked |
| gstack, pstack and host adapters | implemented |
| WStack detection, routing and writing workflows | implemented; six runs on two real hosts with the paper-writing skill only, before the polish mode, the questions and the drawing had steps, and before the study plan, the record, the rounds, the packet and the panel |
| KStack detection and the `kaggle-survey` workflow | implemented; tested with fake installs, and the registry against the four checkouts at their pins. No real host has run it |
| The host's reading of a writing request | form, checks and grants implemented; two hosts filled it in for three requests each, and how often a host misreads a request is not measured. No host has filled in `stage` or `panel` |
| gbrain adapter (recall, propose, approved commit) | implemented |
| Installer, uninstaller, doctor | implemented |
| RStack `rstack-experiment-design`, `rstack-research-hillclimb`, `rstack-reproducibility-check` | implemented |
| RStack novelty-check, statistical-review, paper-review, research-retro | planned |
| Budget: wall-clock time and experiment counts | implemented; GPU hours, tokens and cost count only when recorded |
| Parallel waves, worktrees, locks | implemented as helpers; no scheduler launches parallel agents |
| Retro proposals | implemented |
| SSH and Slurm executors | planned |
| Benchmark harness | implemented; no results yet |

This table is updated at the end of each phase to match what the tests cover.

## Configuration

`config/default.toml` holds every key. `config/profiles/{minimal,product,engineering,research,autonomous}.toml` override it. A project file, `.nstack/config.toml`, overrides both. The keys follow the brief's example: `providers.*.enabled`, `execution.*`, `verification.*`, `memory.*` and `budget.*`.

## Installation

`./install.sh` runs `python3 bin/nstack install`, with these options:

- `--host claude|codex|both`
- `--scope user|project`
- `--dry-run`
- `--home <dir>`, which sets the HOME used for paths, so tests can run in a temporary directory

The installer renders `skills/nstack/SKILL.md` and the RStack skills from templates, with the absolute path of the NStack CLI filled in. A project-scope install is therefore self-contained and needs nothing on `PATH`. The rendered skills go to these directories:

| Host | User scope | Project scope |
| --- | --- | --- |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| Codex | `~/.codex/skills/` | `.agents/skills/` |

In a live test on 2026-12-06, Codex 0.166.0 found project skills in both `.agents/skills/` and `.codex/skills/`. A user-scope install can also link the CLI to `~/.local/bin/nstack` (`--link-cli`). A user-scope install writes `~/.nstack/install-manifest.json`; a project-scope install writes `<project>/.nstack/install-manifest.json`, which lists every path it created and every path it backed up. It does not edit `CLAUDE.md`, `AGENTS.md`, MCP config, hooks or `settings.json`. `nstack uninstall` removes only what the manifest lists and restores the backups. `nstack doctor` reports installed upstreams, gstack commits compared with the pinned commit, the host skill directories and gbrain reachability.

## Decision log

| # | Decision | Alternatives | Why | Trade-off |
| --- | --- | --- | --- | --- |
| D1 | Python stdlib CLI | Bun/TypeScript like gstack and gbrain; plain shell | Python 3.11+ is present on both target machines, needs no install, and has TOML and locking in the stdlib. | gstack's TypeScript helpers cannot be imported; NStack talks to them only through files and commands. |
| D2 | TOML config instead of YAML | YAML (needs PyYAML); JSON | `tomllib` is stdlib and TOML allows comments. | The brief's example is YAML; the keys stay the same. |
| D3 | The agent executes steps; NStack plans and checks | NStack spawns `claude -p` or `codex exec` for every step | Skills run inside the host's own session. Shelling out to a second agent for each step would double cost and lose context. | NStack cannot force the agent to follow the plan. Gates and state checks catch skipped steps afterwards. |
| D4 | NStack is the only router; upstream routers are never targets | Delegate whole tasks to `/autoplan` or `poteto-mode` | This prevents nested orchestration and double review. | Users lose the upstream routers' own judgement inside a step; they can still call those routers directly outside NStack. |
| D5 | pstack steps name one playbook and are run by reading files | Skill-tool invocation | pstack's frontmatter blocks model invocation. Reading the file is the method pstack documents for Claude Code. | It depends on install paths; `doctor` checks them. |
| D6 | Registry annotations maintained by NStack, checked against pinned checkouts | Parse upstream frontmatter at runtime | Upstream metadata has no side-effect or permission fields. | Annotations can drift; the upstream regression test catches renamed or removed paths, but not changed behaviour. |
| D7 | Memory writes need an explicit approve command | Auto-save after tasks | The user's standing rule: save only on request, never personal data or credentials. | Less knowledge is captured automatically. |
| D8 | Benchmark harness ships without results | Run all six conditions now | The six conditions use paid model quota and need the user's approval. | The README makes no performance claims until the harness has run. |
| D9 | A writing task type with a workflow file of its own for each kind of work | One `writing` type with flags | Each type asks for few fields, and `paper-review.toml` contains no step that edits. | A request that mixes two kinds of writing needs two plans, or the host picks the type that covers more of it. |
| D10 | Done criteria of writing steps belong to the capability | Repeat them in each workflow or registry entry | The built-in fallback meets the same criteria as the skill, and the plans share one text. | A reader of a workflow file has to open `capabilities.json` for the criteria. |
| D11 | A research plan keeps the `paper_review` step of 0.1.0, with the planned skill `rstack.paper-review` | Give the step to the paper-writing review when that skill is installed | A research plan takes no reading, so it could not keep a refused writing skill out of the step. | A user who wants the paper-writing review asks for a `paper-review` plan as well. |
| D12 | The host reads a writing request, and NStack checks and enforces the reading | Patterns over the text; a clause grammar with word lists | Three rounds of patterns and a parser of about 1,400 lines each missed a request one word away from a fixed one, and every miss allowed more than the request did. The host is a language model that has the request and answers to the user. | The host makes one more call and fills in a form. NStack cannot tell whether the reading is right. |
| D13 | Refuse to save a writing plan next to a task for the same request | Preview by default; close the old task without asking | A task that was planned again must not stay runnable, and a second task for the same text can be meant. The host names the task that it replaces. | The rule compares the text of the request, so a changed request needs `--supersedes` from the host. |
| D14 | A task is replaced when another task names it, and nothing in the old task says so | A flag in the old task; a journal of started replacements | One write replaces a task, so no crash leaves two tasks that can run, or none. | Each command that works reads the state of every task. |
| D15 | A named skill that does not take the text is a warning | An error | One request can name a skill for each of two languages, and one of them fits. | The host has to show the warning to the user. |
| D16 | The host states in `ruled_out` which edits the limits rule out | Judge the limits in NStack; compare nothing | The host states the same thing twice in two forms, and NStack refuses a reading in which the two disagree. | A host that misreads a limit can still misread it in both places. |
| D17 | A brief quotes the paragraphs of the limits | Quote the sentence; quote the whole request | Two reviews in a row found sentences that were cut and lost a restriction, the second time at marks that the first fix did not know. A paragraph needs no list of marks and abbreviations. | The brief repeats sentences that restrict nothing. |
| D18 | One lock for all commands that work for a task | A lock for each task and its parent | What a task may do depends on the tasks that replace it, on its parent and on the steps of the parent. | Commands for unrelated tasks wait for each other while one of them writes, and fail after 30 seconds. |
| D19 | A saved writing task names the rules that checked it, and works only under the same rules | Check the saved plan again; accept what an earlier version saved | Each review of an earlier version tightened the checks, and the tasks that it had saved kept the authority of the old ones. A number needs no list of what changed. | After an update with new rules, every open writing task has to be planned again. |
| D20 | The drawing of a plot is a step after the design, and figures4papers owns it unasked | Let the design step also draw; draw only when the user names the skill | What a figure shows and how it is drawn have different owners and different done criteria. The maintainer wants this skill for every plot. | A request that changes only a caption also gets the drawing step, which then has nothing to do, and a missing figures4papers is listed. |
| D21 | The polish mode of paper-writing polishes a paper unless the user names another skill | Keep humanizer_academic as the first owner for English | The mode works on the message, the open questions and the paragraphs before the words, takes every language on both hosts, and hands no text to another model. | A user who wants humanizer_academic for a paper has to name it. |
| D22 | Improving a draft in rounds is a type of its own, and `prose-polish` stays one pass | A field for the number of rounds in `prose-polish` | The rounds need the question sheet and a record of the draft before the first change, and a brush-up of a paragraph needs neither. | A host has to tell "improve" from "polish". The hint and the skill say which is which. |
| D23 | A review at the stage `submit` builds the packet without sending it | Build it only with a panel; ask for it in the reading | It sends nothing, needs no approval, and lists what could give the authors away while there is time to change it. The checklist of the upstream for that stage asks for it. | A venue that is not anonymous gets a step whose signs of the authors do not matter, and the report says so. |
| D24 | A panel needs its reviewers in the reading, an approval for the step whoever owns it, and a parent step that is a panel | Treat it like humanizer_academic: a skill that the user names, with a gate from its owner | The panel sends an unpublished paper to other services. paper-writing owns most steps of a plan, so naming it says nothing about a panel. | A user without paper-writing is asked for an approval, although the step can then only report that the panel is unavailable. |
| D25 | `panel` is the list of the reviewers that the user named | A field with the names beside a yes or no; all three without names | The upstream sends to nobody who is not named, and wants the services named when the user is asked. With one list, a reading cannot ask for a panel and leave open who gets the paper. | A host has to ask the user for the names when the request has none. |
| D26 | The reading has no field for the model or the effort of a reviewer. The command gives Codex the effort `high`, and the host changes either only as the user asked | A field for each reviewer; leave both to the host | Neither allows anything, and NStack cannot check the name of a model. Codex runs without reasoning effort unless the command gives it one, and `high` is the level that the upstream shows. | A plan does not show a model that the user asked for. The host has to add it, and the done criteria ask for the model and the effort of each reviewer. |
| D27 | An approval for a step that can hand text to another model is for one attempt. NStack takes it off the task when the attempt fails, when the task or its parent is reopened and when another step starts that may change files, in the task, in its parent or in a child of either | Keep it for the task; end it at the start; bind it to a hash of the paper | The upstream has the user asked before each sending of each version. NStack looks at no file of the paper, so it cannot compare versions, but it knows when an attempt is over and when a step could have changed the text. The attempt keeps the approval while it runs, because `step done` and a child ask for it. An approval of a child for the same step ends with the one of its parent, because the child works within the attempt. A child does no work while its parent is closed or blocked, and nobody knows what happened to the text in that time, so the reopening of a parent ends the approval of each child, whatever step the child works for. A child edits the target of its parent, and a step of an engineering parent may change any file, so the steps of both count for each of them. | An attempt that failed before it sent anything needs a new yes too. A step that could have changed the text and did not ends the approval all the same. |
| D28 | A writing plan has a stamp from the moment when it is built, and is saved only as it was built | Compare the target, the command and the grants of each step with the reading; build the plan again when it is saved | The stamp covers the whole plan, so no list of the parts that have to agree can miss one. Building again would look for the installed skills a second time and could give another plan. | A caller of the Python functions that wants to change a plan has to build it again. |
| D29 | The concern sheet has no step of its own. The panel, the review, the record of a draft and the concern table of a revision fill it in | A step like the question check in each of these types | The upstream fills the sheet in from the reviews of a panel, from the findings of a review or from the comments of the reviewers, and each of these is what one step has just found. | Five invocations say where the sheet has to lie, those of the four steps and that of the rounds. Without paper-writing, a review has no such sheet, and the record says that the check was left out. |
| D30 | Each reviewer of a panel gets the paper under two prompts, and the reading has no field for a user who takes one of them | A field with the prompts; the review form alone | The upstream asks for both. The single line asks for no weakness, so a point under it is one that the model raises by itself. The choice can only make the panel send less, and the yes of the user names the prompts. | A plan does not show that the user took one prompt. The host has to keep to the words of the user, and the done criteria ask for the prompts that the paper went out with. |
| D31 | For a `paper-review`, the host offers the panel once before it states its reading, and `panel` holds the answer | Only on request; a field that says that the user was asked; the offer inside the review step, as the upstream makes it | A user who has not heard of the panel does not ask for it, and the upstream offers it in its review mode only. Inside a step the answer comes too late for the plan. So the invocation of every step but the panel rules the offer out. | NStack cannot tell whether the host asked. A plan with `"panel": []` looks the same after a no and after an offer that the host forgot. The review says that no panel read the paper, so the user sees it there. |
| D32 | A yes that the user gave before the plan to exactly the sending of the panel is recorded at its gate, once and without a second question | Ask at the gate each time; take a reviewer in the reading for the approval | The offer asks all that the gate asks, and a second question for the same sending tells the user nothing new. A plain yes to the offer counts, because the offer tells the user to say yes only when the co-authors agree and nothing forbids the sending. A name in the reading does not show what the user was told, so it approves nothing. The skill names what the yes has to cover, and has the host ask in every other case. | NStack cannot tell such a yes from a missing one. It has to take the word of the host, as for every approval. |
| D33 | `kaggle-survey` takes no reading and always has one step for each skill | A reading, as for writing; only the steps that the request names | The four skills change nothing that exists but their own reports, so there is no permission to state. NStack cannot tell from the words of a request which steps it rules out. | A plan for the discussions alone has three steps that nobody asked for. The skill tells the host to skip them before it starts one, and the summary says that they were not asked for. |
| D34 | Only `--type` reaches `kaggle-survey`, and the classifier gives a hint | A rule of the classifier with patterns for the words of a survey, for a competition and for other work | Such a rule was built and taken out before a release. It gave a survey to a leak check of the user's own model, to an audit of a data split and to a code review, with confidence `high`. Such a plan has no step for the work that was asked, and its result looks complete. More patterns do not close this, because the same words ask for both. | NStack does not find a survey by itself. Without a host agent, the user has to give the type. |
