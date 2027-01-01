"""What README, the documents and the walkthrough say about the panel, the packet, the record and the rounds of paper-writing."""
import json
import re
import unittest

from nstack import reading
from tests.writing_fixtures import ROOT, WritingCase

README, LOG, ARCHITECTURE, MATRIX, SECURITY, ANALYSIS, WALKTHROUGH, SKILL = (
    "README.md", "CHANGELOG.md", "docs/architecture.md", "docs/compatibility.md", "docs/security.md", "docs/upstream-analysis.md", "examples/walkthrough-writing.md", "skills/nstack/SKILL.md.tmpl")
PIN = json.loads((ROOT / "registry/upstreams.json").read_text())["paper-writing"]["pinned_commit"]
# What each document has to say, by the subject.
SAID = {
    "who gets the paper": (
        (README, "`panel` lists the reviewers that get the paper, from `claude`, `codex` and `gemini`. `[]` names nobody, and nothing is sent."),
        (README, "to the command lines of the reviewers that you name, from Claude, Codex and Gemini. They send it to their services."),
        (README, 'only when the reading names a reviewer, as in `"panel": ["claude", "codex"]`. The agent may name one only if you are an author of the paper, and asked for these reviews and named this reviewer or said yes to an offer that named it. If you asked for reviews and named nobody, the agent asks you who gets the paper.'),
        (README, "it names no skill and no reviewer that its parent does not name"),
        (LOG, "Ask the reviewers that the user names, from Claude, Codex and Gemini, for reviews of the authors' own paper"),
        (LOG, "The reading lists them in `panel`, and nothing is sent to anybody else or when the list is empty."),
        (LOG, "only the paper of its parent and only to reviewers that its parent names."),
        (ARCHITECTURE, "- `panel` names a reviewer, and the reading refuses paper-writing"),
        (ARCHITECTURE, "**Panel.** `panel` lists the reviewers that the user named, from `claude`, `codex` and `gemini`. The command that sends a paper needs each of them by name, so the names come from the user and not from the host."),
        (ARCHITECTURE, "`[]` is the default: nobody is named, the plan has no panel, and nothing is sent. One field holds the wish and the names, so no reading can ask for a panel without saying who gets the paper. If the user asked for such reviews and named nobody, the form tells the host to ask who."),
        (ARCHITECTURE, "`blind_panel` sends the paper to the services behind the command lines of the reviewers that `panel` names. It is in a `paper-review` or `paper-improve` only when `panel` names one"),
        (ARCHITECTURE, "Its brief names the services, and its invocation has the command"),
        (ARCHITECTURE, "refuses it (exit 2) when the stored reading names no reviewer."),
        (ARCHITECTURE, "A list in the reading, such as `panel`, meets it when one of its names is accepted."),
        (ARCHITECTURE, "`skills.use` and `panel` of a child name only the skills and the reviewers that its parent names there"),
        (ARCHITECTURE, "| D24 | A panel needs its reviewers in the reading, an approval"),
        (ARCHITECTURE, "| D25 | `panel` is the list of the reviewers that the user named | A field with the names beside a yes or no; all three without names | The upstream sends to nobody who is not named, and wants the services named when the user is asked. "
                       "With one list, a reading cannot ask for a panel and leave open who gets the paper. | A host has to ask the user for the names when the request has none. |"),
        (MATRIX, "The panel of paper-writing also needs the command line of each reviewer that the reading names: `claude`, `codex` or `agy` (Gemini)."),
        (SECURITY, "NStack plans it only when the reading of the host names one, and the command in its invocation names the same reviewers."),
        (SECURITY, "exits 2 when the stored reading names no reviewer."),
        (SECURITY, "If the user refuses paper-writing, the packet step is told so too, and it looks by hand."),
        (README, "It also looks by hand, and runs no script, if you rule out paper-writing."),
        (ARCHITECTURE, "A skipped step of a writing plan keeps its reason, and has no invocation, no brief and no done criteria, so a host that reads the plan finds nothing to follow in it."),
        (ARCHITECTURE, "`state.save` and `state.create` refuse a writing plan (exit 2) that has no stamp, that has the number of another version, or that is not as it was built,"),
        (ARCHITECTURE, "They also refuse a plan of another kind in which a step names `side_effects`, because only a writing plan does, and the checks take this field for the word of a stamped plan."),
        (LOG, "A plan of another kind is refused when a step of it names `side_effects`, which only a writing plan does."),
        (ANALYSIS, "`panel.py run --send` sends the paper to the services behind the command lines that `--reviewer` names, of `claude`, `codex` and `agy` |"),
        (ANALYSIS, "`panel.py run DIR --send` needs a `--reviewer` for each model that gets the paper, and takes no switch that is cut short."),
        (ANALYSIS, "`panel.py probe` sends no paper and starts the command lines that `--reviewer` names, or all three."),
    ),
    "what a yes covers": (
        (README, "Your yes covers the services, the version and the prompts that the question named, each sending once, and NStack keeps it for one attempt of the step. After an attempt that failed, after the task or its parent was reopened, and when a step started that may change your files, in the task, in its parent or in a child of either, the agent has to ask you again. While such a step runs in the task or in a child of it, NStack records no yes, because the text does not stand still."),
        (LOG, "- Keep an approval of `paid_api` for one attempt. It ends when the step fails, when the task or its parent is reopened, and when another step starts that may change files, in the task, in its parent or in a child of either. There is one exception. A child that works for the approved step changes files within the running attempt of that step, so neither ends the approval of the other. An approval of this child ends with the approval of its parent, for example when the attempt fails. In an engineering task, every step counts as one that may change files unless its owner is `read_only` in the registry."),
        (LOG, "If the plan of a task has no step with this gate, as in an engineering task, no step ends such an approval, and `approve` records it while any step runs. A step that the plan skips has the gate all the same."),
        (README, "It stops when its parent is closed, blocked or replaced. When the parent is reopened, your yes to the child ends. When an engineering parent or another child of it starts a step, your yes to a writing child ends, unless NStack knows that this step only reads. Say yes to the child after the step of its parent has started, so that the agent does not have to ask you twice."),
        (ARCHITECTURE, "This approval is for one attempt. It ends when the step fails, when the task or its parent is reopened, and when another step starts that may change files, in the task, in its parent or in a child of either. The event that ends it keeps it under `ended_approvals`."),
        (ARCHITECTURE, "The plan of an engineering task does not say which steps may change files, so every step of it counts unless its owner is `read_only` in the registry. This includes steps such as `verify` and `open_pr`, which seldom change a text, and the user is then asked once more."),
        (ARCHITECTURE, "An approval of `paid_api` on a task whose plan has no step with this gate, such as an engineering task, is no yes to a text. No step ends it, `approve` records it also while a step runs that may change files, and only `reopen` takes it away. A step that the plan skips has the gate all the same, so this does not hold for a writing plan that skips its panel."),
        (ARCHITECTURE, "NStack takes it off the task when the attempt fails, when the task or its parent is reopened and when another step starts that may change files, in the task, in its parent or in a child of either |"),
        (ARCHITECTURE, "An approval of a child for the same step ends with the one of its parent, because the child works within the attempt. A child does no work while its parent is closed or blocked, and nobody knows what happened to the text in that time, so the reopening of a parent ends the approval of each child, whatever step the child works for. A child edits the target of its parent, and a step of an engineering parent may change any file, so the steps of both count for each of them. | An attempt that failed before it sent anything needs a new yes too. A step that could have changed the text and did not ends the approval all the same. |"),
        (ARCHITECTURE, "and it names the other task and its step, or no step when that task was reopened while no step ran that may change files. It is written before the start of that step, so that after a crash in between the user is asked again. "
                       "The same happens when the parent is reopened, and when a child of the task or of its parent is reopened in the middle of such a step."),
        (ARCHITECTURE, "For that reason such a child starts no step that may change files before the step of its parent runs (exit 2). If the child has an approval of its own, that one ends with the approval of the parent, for example when the step of the parent fails."),
        (ARCHITECTURE, "- `step start`, `step fail` and `reopen` end the approvals of the other tasks first. The approval of a child that works for a step of its parent with the `paid_api` gate ends before the one of its parent."),
        (ARCHITECTURE, "Only `approve TASK paid_api` exits 1 for it, because reopening would end that approval at once. If the plan of a task has a step with this gate, `approve TASK paid_api` and a `gate check` that misses this approval exit 3 while a step that may change files runs in the task or in a child of it. They name that step and change nothing, because the text does not stand yet."),
        (LOG, "While a step that may change files runs in the task or in a child of it, and does not belong to the attempt that needs the approval, `approve` and `gate check` record nothing and name the step."),
        (ARCHITECTURE, "A task of number 6 also keeps an approval that an earlier attempt has used, so it could send the paper again without asking."),
        (SECURITY, "An approval is for one attempt of the step. It ends when the step fails, when the task or its parent is reopened, and when another step starts that may change files, in the task, in its parent or in a child of either. It also ends when a child of either is reopened in the middle of such a step. In an engineering task, every step counts as one that may change files unless its owner is `read_only` in the registry. When an approval has ended, `step start` and `gate check` of a step that still waits for it exit 3 again where the task and its parent may otherwise work. If failures blocked the parent, both commands say so first and exit 1, and the parent has to be reopened before the user is asked again. The event that ended the approval keeps it."),
        (SECURITY, "If the step of its parent needs one too, the attempt of that step covers what the child changes, and the child starts to change files only while that step runs (exit 2). In that case the approval of the child ends with the one of its parent, for example when that step fails. While a step that may change files runs in the task or in a child of it, and no approval covers it, `approve` and `gate check` exit 3 and record nothing."),
        (README, "When the parent or the child starts a step that may change files, your yes to the other one ends. The exception is a child that works for the very step that you said yes to. Your yes covers what this child changes, and the child starts no such step before the step of its parent runs. If this child needs a yes of its own, that yes ends with your yes to the parent, for example after an attempt of the parent that failed, and the agent has to ask you for both again."),
        (SECURITY, "NStack looks at no file of the paper, so it cannot tell whether the paper changed between the approval and the start, and it does not see how often the paper goes out within one attempt."),
        (SKILL, "- **A yes to `paid_api` is for one attempt.** It ends when the step fails, when the task or its parent is reopened, and when another step starts that may change files, in the task, in its parent or in a child of either. Ask the user again then, say how the earlier attempt ended and who may have the text already, and never record the earlier yes a second time. When the yes to a parent ends, the yes to its child for that step ends too, so ask for both, the parent first. If the task needs `reopen`, reopen it before you ask. If `gate check` or `approve` exits 3 and names a running step that may change files, end that step first, and ask the user after it. Leave every other running step as it is, because an attempt that needs the new yes goes on after it, and so does the step of a child for that attempt. When a child does the work of a step that may change files, start the step of the parent first, and ask for a yes to the child after that."),
        (WALKTHROUGH, "nstack approve TASK paid_api --by user. A yes is for one attempt, so one for an earlier attempt does not count (exit code 3)"),
        (README, 'After a no, the agent plans again with `"panel": []` or with the reviewers that you agree to.'),
        (README, "The agent names the services and the two prompts when it asks you. It also has to ask whether every co-author agrees that this version goes to them"),
        (README, "to ask again before any other sending"),
        (README, "A panel on the changed draft sends a new version, so it needs a plan and an approval of its own."),
        (LOG, "a yes covers the services, the version and the prompts that the question named, each sending once."),
        (ARCHITECTURE, "The upstream asks the authors before each sending of each version, so also before a panel on the changed draft."),
        (ARCHITECTURE, "rules out `panel.py`, because the approval was for one sending."),
        (ARCHITECTURE, "ask the user again before any other sending"),
        (ANALYSIS, "only after a question before each sending of each version"),
        (ANALYSIS, "asks them again before a panel on the changed draft"),
    ),
    "what a command does with a task that is gone": (
        (LOG, "A command that reads all tasks leaves this task out if the task is gone at the moment its state is read. A command that read the state before can still show the task."),
        (ARCHITECTURE, "A command that reads all tasks, such as `nstack status`, leaves out a task that is gone when it is read, because `plan` removes a new task that it could not save. A state that is there and cannot be read is an error."),
    ),
    "what a packet holds and what is refused": (
        (README, "or words in the PDF that its pages seem not to show, such as a name under a white patch."),
        (README, "Of names the script knows only those that the PDF gives as its authors, so the step also looks at the first page and the figures."),
        (README, "From a damaged PDF the script makes no packet, so the agent exports the PDF anew. Without PyMuPDF it makes none from any PDF, and the step looks by hand."),
        (README, "If the script is missing or makes no packet, the step sends nothing and reports that the panel is unavailable."),
        (ARCHITECTURE, "It also reports what the file holds and the packet leaves out, such as words that the pages seem not to show."),
        (ARCHITECTURE, "Without PyMuPDF there is no packet of a PDF, and the step looks by hand."),
        (MATRIX, "A packet from a PDF needs PyMuPDF, also for a panel. Without it, the script makes none."),
        (WALKTHROUGH, "It takes no LaTeX source and no file of another kind. ... Exit 1 means a sign of the authors, or a comment in a Markdown draft, because the draft goes in as it is. Exit 2 means that there is no packet, after a wrong call, for a LaTeX source or a file of another kind, for a PDF with comments, highlights, drawn marks or form fields, for a damaged PDF, or for a PDF without PyMuPDF."),
    ),
    "what the sixth review of the panel changed": (
        (README, "Of a PDF they get pictures of its pages. Of a Markdown or text draft that has no PDF they get the whole file, so they read its comments too."),
        (README, "to send only with `panel.py run DIR --send`, a `--reviewer` for each reviewer in the reading and `--effort codex=high` if Codex is one of them, to change an effort or name a model only as you asked, to ask again"),
        (README, "- **Model and effort.** The reading has no field for them, so say in your request which model or which effort a reviewer should have."),
        (README, "Without that, each command line uses its own default, except that Codex gets the effort `high`, because it runs without reasoning effort otherwise."),
        (README, "Of a PDF the packet holds pictures of the first 30 pages and nothing else of the file."),
        (README, "The words of the PDF stay beside the packet and are not sent. A Markdown or text draft goes in as it is, with its comments. The script names each comment of a Markdown draft like a sign of the authors, and it sends no packet with either unless the agent built it with `--as-is`."),
        (README, "If a comment in such a draft is not meant for a reviewer, the agent builds the packet for a panel from a copy of that text file without it."),
        (README, "A LaTeX source makes no packet. If your paper has no PDF of the source as it stands, the agent builds one outside the folder of the paper. If it cannot, there is no packet, and a panel sends nothing."),
        (README, "A PDF with comments, highlights, drawn marks or form fields makes no packet either, so the agent reports them and prints the PDF to a new one. It does not take the marks off, because a page then shows what they covered. A mark that does not print shows it too, so the agent looks at every picture of the new packet, and a panel sends nothing if one shows what a mark covered."),
        (LOG, "They get pictures of the pages of its PDF, or a draft without a PDF as it is, with its comments."),
        (LOG, "and report what in the paper could give the authors away."),
        (LOG, "The packet is made from the PDF of the paper, or from a Markdown (`.md` or `.markdown`) or text (`.txt`) draft that has none, and never from a LaTeX source or a file of another kind."),
        (ARCHITECTURE, "The reading says nothing about the model or the effort of a reviewer (D26), or about which of the two prompts of a panel the user took (D30)."),
        (ARCHITECTURE, "A draft that is not text in UTF-8 gives no record."),
        (ARCHITECTURE, "sends nothing and reports the signs of the authors in the paper."),
        (ARCHITECTURE, "Of a PDF the packet holds pictures of the pages and no text. A Markdown or text draft goes in as it is, so a reviewer reads its comments too. The script takes each comment of a Markdown draft for a sign, and the brief of the panel asks for a copy of that text file without a comment that is not meant for a reviewer."),
        (ARCHITECTURE, "A venue that is not anonymous gets a step whose signs of the authors do not matter, and the report says so."),
        (ARCHITECTURE, "- Neither step takes a LaTeX source. NStack looks at no file of the paper, so a plan has the same steps when the target is a LaTeX draft without a PDF."),
        (ARCHITECTURE, "The briefs of both steps have the host build the PDF outside the folder of the paper, as the project builds it."),
        (ARCHITECTURE, "If that fails, the packet step looks by hand, and the panel sends nothing and is reported as unavailable."),
        (ARCHITECTURE, "A PDF with comments, highlights, drawn marks or form fields makes no packet either, and the briefs ask for a print of it to a new PDF, because a mark that is taken off shows what it covered. A mark that does not print shows it too, so they also ask for a look at every picture of the new packet."),
        (ARCHITECTURE, "its invocation has the command with a `--reviewer` for each of them and an effort for Codex."),
        (ARCHITECTURE, "- `validate.py` puts a row for each reviewer of the panel into the record. It reads them from the record of the run and from the reviews, and not from `panel.json`. That sends nothing."),
        (ARCHITECTURE, "send each only with `panel.py run DIR --send`, a `--reviewer` for each reviewer that the reading names and an effort for Codex, change an effort or name a model only as the user asked and alike for both packets, ask the user again"),
        (ARCHITECTURE, "The panel sends an unpublished paper to other services."),
        (ARCHITECTURE, "| D26 | The reading has no field for the model or the effort of a reviewer. The command gives Codex the effort `high`, and the host changes either only as the user asked | A field for each reviewer; leave both to the host | Neither allows anything, and NStack cannot check the name of a model. Codex runs without reasoning effort unless the command gives it one, and `high` is the level that the upstream shows. | A plan does not show a model that the user asked for. The host has to add it, and the done criteria ask for the model and the effort of each reviewer. |"),
        (MATRIX, "It takes no LaTeX source, so a paper in LaTeX needs its PDF."),
        (SECURITY, "- The panel sends a paper to the services behind the command lines of the reviewers that the reading names, from Claude, Codex and Gemini."),
        (SECURITY, "They get pictures of the pages of its PDF, or, of a draft without a PDF, the Markdown or text file as it is, with its comments. The script names each comment of a Markdown draft, and none of a text draft, before anything is sent."),
        (SECURITY, "The words of the PDF stay in the folder of the panel."),
        (SECURITY, "- The packet and the panel need the PDF of a paper in LaTeX. If there is none, their briefs have the host agent build it on your machine, as the project builds it, outside the folder of the paper and without shell escape. NStack does not look at that build or limit what it can do."),
        (ANALYSIS, "and exits 1 when the paper has a sign of its authors, for which it also takes a comment in a Markdown file."),
        (ANALYSIS, "It takes a PDF, or a Markdown (`.md` or `.markdown`) or text (`.txt`) file, which goes in as it is, with its comments. Of a PDF the packet holds pictures of the first 30 pages, or of as many as `--pages` says."),
        (ANALYSIS, "The words of the PDF stay in `words.txt`, which is not sent. The prompt is a part of the packet, and `--form` gives it the review form of a venue as a text file."),
        (ANALYSIS, "It exits 2 and makes no packet for a LaTeX source or a file of another kind, for a PDF with comments, highlights, drawn marks or form fields, for a damaged PDF, and for a PDF without PyMuPDF."),
        (ANALYSIS, "`--model` and `--effort` say how a reviewer runs. Codex runs without reasoning effort unless it is given one, and it gets no tool that opens a file, so the pictures are attached to its prompt."),
        (ANALYSIS, "`run` checks one copy of the packet and its prompt again before it sends. It refuses a packet or a prompt that was changed, and a sign of the authors in the text, in the words of the pages or in the prompt, unless `--as-is` was given when the packet was made."),
        (ANALYSIS, "It does not ask a reviewer again that wrote a review of the packet, or whose run left no record of its end. The table calls such a reviewer `unsettled`."),
        (ANALYSIS, "- `validate.py` exits 1 when a draft includes a file which is not there, and 2 for a draft that is not text in UTF-8. It compares nothing of a check that did not read the whole draft. It reads a panel from the record of its run and from the reviews, and not from `panel.json` ("),
        (WALKTHROUGH, "because it sends the paper to the three services that the user named:"),
        (WALKTHROUGH, "`main.tex` is a LaTeX source, and the packet takes none, so the brief asks for the PDF:"),
        (WALKTHROUGH, "A LaTeX source or a file of another kind makes no packet. If there is no such PDF, build one outside the folder of the paper, as the project builds it and without shell escape. ..."),
    ),
    "a yes from before the plan": (
        (README, "If you said yes to exactly this sending before the plan, the agent records that yes and does not ask a second time. A plain yes to the offer is such a yes, because the offer names the services, the prompts, the co-authors and what may forbid the sending, and asks you to say yes only when these hold. It takes both prompts unless you took one of the two. A request that asks for these reviews is no such yes by itself, so the agent then asks for what the request leaves open. A yes with a condition or a doubt in it is no such yes either, and the agent then asks about it. It asks again if the paper changed since."),
        (LOG, "A yes that covers exactly the sending of the panel step is recorded at its gate without a second question."),
        (ARCHITECTURE, "The commands cannot see such a yes, so they ask for it like for any other."),
        (ARCHITECTURE, "| D32 | A yes that the user gave before the plan to exactly the sending of the panel is recorded at its gate, once and without a second question |"),
        (SECURITY, "NStack cannot check what the user was asked."),
        (WALKTHROUGH, "The request named the three reviewers and said nothing of the two prompts or the co-authors, so the agent asks here."),
    ),
    "the offer of a panel": (
        (README, "If you ask for a review of your own paper and say nothing about reviews by other models, the agent asks you once, before it states its reading, whether you also want the panel."),
        (README, "After a no, without an answer, or in a run without a person to ask, the reading has `\"panel\": []` and nothing is sent."),
        (README, "No step of a plan asks again, and no other type makes the offer. A review says so when no panel read the paper."),
        (LOG, "- Offer these reviews once for a `paper-review` of the user's own paper whose request does not mention them, before the host states its reading."),
        (ARCHITECTURE, "the skill and the form tell the host to offer them once before it states its reading, and the answer goes into the field (D31)."),
        (ARCHITECTURE, "| `Do not offer the panel.` | the step is the panel, which runs it. The host makes the offer before it states its reading |"),
        (ARCHITECTURE, "| D31 | For a `paper-review`, the host offers the panel once before it states its reading, and `panel` holds the answer |"),
        (SECURITY, "the skill has the host offer the panel once, and a no, no answer or nobody to ask names no reviewer."),
        (ANALYSIS, "- The review mode offers the authors a panel once, before its first step,"),
        (WALKTHROUGH, "so the agent first asks once whether you also want the panel. Here you say no. The review then says that no panel read the paper."),
    ),
    "the two prompts of a panel": (
        (README, "Each reviewer gets it twice, once with a review form and once with the single line that a reviewer in a hurry types, unless you take one of the two."),
        (README, "The report gives the reviews under the single line first, because that prompt asks for no weakness, and then what those under the form add. A reviewer counts once for a point, however many of its reviews make it."),
        (LOG, "Each of them gets it twice, with a review form and with the single line that a reviewer in a hurry types, unless the user takes one of the two."),
        (ARCHITECTURE, "Each reviewer gets the paper in two packets, one with the review form or the form of the venue and one with the single line of `--prompt short`, unless the user took one of the two. The one command stands for both packets."),
        (ARCHITECTURE, "the folder of the packet with the form as `--panel`, and each review under the single line as `--review`, under the name of its reviewer."),
        (ARCHITECTURE, "| D30 | Each reviewer of a panel gets the paper under two prompts, and the reading has no field for a user who takes one of them |"),
        (SECURITY, "Each of them gets it twice, under two prompts, unless the user took one of the two."),
        (ANALYSIS, "- A panel takes two reviews from each reviewer, each from a packet of its own with the same paper, one under a review form and one under the single line. The authors can take one of the two."),
    ),
    "the record, the rounds and the statistics": (
        (README, "If the reading names reviewers, they read the draft before that, and the record holds their status and their scores."),
        (README, "A check that could not read the whole draft, for example because an included file is missing, says nothing about it and is not compared."),
        (LOG, "after the panel if the reading names reviewers."),
        (ARCHITECTURE, "It comes after a panel and takes its folder, so the record holds the status and the score of each reviewer."),
        (ARCHITECTURE, "give `validate.py` the PDF, if it was built from the draft as it then stands."),
        (ARCHITECTURE, "A check that did not read the whole draft, for example because it includes a file which is not there, says nothing about the draft, and nothing of it is compared."),
        (WALKTHROUGH, "The record then describes the draft before anything is changed, with what came of the panel, and the rounds measure against it:"),
        (WALKTHROUGH, "With --baseline <earlier record> it also prints what differs. Exit 1 means that a check could not run on the input that it got, such as a draft that includes a file which is not there, and nothing of that check is compared. Exit 2 means a wrong call or a draft that is not text in UTF-8, and then there is no record."),
        (ANALYSIS, "`paper-writing:skills/paper-writing/references/panel.md`, `paper-writing:skills/paper-writing/references/reporting.md`,"),
        (ANALYSIS, "It runs a panel that the authors asked for before the first record"),
        (ANALYSIS, "In a plan the panel is a step of its own before the record and runs once."),
        (ANALYSIS, "with a confidence interval only where the authors, the venue, the plan or the method ask for one. A reporter adds no adjusted value of their own"),
    ),
    "the changes to a draft that a person has read": (
        (README, "take a copy of its text files before the first edit, which the skill calls a reading."),
        (README, "The agent keeps them outside the folder of the paper, and nothing is sent. If another skill or the built-in agent owns the step, it works without this record."),
        (LOG, "The invocation of the step says so, and keeps the copies that the script takes of the draft outside the folder of the paper."),
        (ARCHITECTURE, "The invocations of the five entries name the script and its page, and keep the readings and the sheets outside the folder of the paper."),
        (ARCHITECTURE, "Only `undo` writes into the draft, and the invocation of a step that may not edit rules that out with every other change of a file."),
        (MATRIX, "An older copy of paper-writing can lack `changes.py` and `wording.py`. The steps of its write, plain, polish, improve, review and revision modes and the record of a draft then go to the next owner until the copy is updated."),
        (ANALYSIS, "`undo` puts the text of the reading back for the rows that are named, and no other command writes into the draft"),
        (ANALYSIS, "`validate.py` runs it for every draft, so a record has a row for the wording."),
    ),
    "the main claim and the text that stands": (
        (README, "Anything else that the agent finds comes back as a proposal. An error in another place comes back with what is right."),
        (README, "A revision does not answer a reviewer's point on the claim by narrowing it."),
        (README, "If you say that the claims must not change, both are proposals."),
        (LOG, "A step changes the text that the request covers, mends an error there, and reports the rest as proposals."),
        (ARCHITECTURE, "The done criteria of `claim_evidence`, `reviewer_concerns`, `manuscript_revision`, `prose_polish` and `draft_improvement` say the parts of this that their step needs."),
        (ANALYSIS, "The table of modes names the page about writing for the write, plain, polish, improve, review, revision and panel modes."),
    ),
    "the concern sheet and the database of trends": (
        (README, "which puts the source check, the outline, the wording, the open questions and the open concerns into one record."),
        (README, "The agent keeps the records, the question sheet and the concern sheet outside the folder of the paper."),
        (README, "A full review, a panel, the record of `paper-improve` and the concern table of a revision fill in a sheet that says which of them your draft leaves open."),
        (README, "The order says what to read first and forecasts no decision."),
        (README, "The database is a file of the installed copy, so it is as recent as that copy, and a look into it sends nothing."),
        (LOG, "- Fill in the concern sheet of paper-writing in a review, in a panel, in the record of a draft that is improved in rounds and in the concern table of a revision."),
        (ARCHITECTURE, "with the sheet of the questions step and the concern sheet."),
        (ARCHITECTURE, "In a `paper-improve`, the record step fills it in, or goes on with the sheet of the panel step, so that the first record holds it."),
        (ARCHITECTURE, "The invocation of each of these steps, and that of the rounds, keeps the sheet outside the folder of the paper."),
        (ARCHITECTURE, "The entries of these modes list its files under `needs`."),
        (ARCHITECTURE, "| D29 | The concern sheet has no step of its own. The panel, the review, the record of a draft and the concern table of a revision fill it in |"),
        (SECURITY, "(`rubric.py`, `preflight.py`, `layout.py`, `questions.py`, `concerns.py`, `changes.py`, `wording.py`, `validate.py` and `panel.py`)"),
        (ANALYSIS, "It imports the scripts of all its checks, so a copy without `concerns.py`, `wording.py` or `panel.py` checks no draft at all."),
        (ANALYSIS, "Before the first record it fills in a question sheet and a concern sheet, and it brings both up to date in each round."),
        (ANALYSIS, "So the numbers of an installed copy can be newer than the pin, and nothing in the registry or in a plan repeats one of them."),
    ),
}


class DocumentTests(WritingCase):
    def test_the_documents_say_what_the_plans_and_the_pinned_skill_do(self):
        for subject, rows in SAID.items():
            for file, words in rows:
                with self.subTest(subject=subject, file=file, words=words):
                    self.assertIn(words, " ".join((ROOT / file).read_text(encoding="utf-8").split()))

    def test_every_text_about_sending_a_paper_names_the_reviewers(self):
        files = [ROOT / README, ROOT / LOG, ROOT / "TODO.md", ROOT / SKILL, *(path for folder, kind in (("docs", "md"), ("examples", "md"), ("registry", "json"), ("workflows", "toml")) for path in (ROOT / folder).glob(f"*.{kind}"))]
        sends = 0
        for path in files:
            # A paragraph, a list item, a row of a table or a line of a data file.
            for block in re.split(r"\n\s*\n|\n(?=\s*(?:[-*|\"]|\w+ = ))", path.read_text(encoding="utf-8")):
                if "--send" in block:
                    sends += 1
                    with self.subTest(file=path.name, block=block[:200]):
                        self.assertIn("--reviewer", block)
                with self.subTest(file=path.name, block=block[:200]):
                    self.assertNotRegex(block, r'panel"?`? *(?:[:=]|is|says) *`?"?(?:yes|no)\b')
        self.assertGreater(sends, 5)

    def test_the_documents_name_the_pin_and_the_number_of_the_rules(self):
        self.assertIn(f"| [paper-writing](https://github.com/nawta/paper-writing-skill) | `{PIN[:7]}` |", (ROOT / README).read_text(encoding="utf-8"))
        self.assertIn(f'"commit": "{PIN[:12]}..."', (ROOT / WALKTHROUGH).read_text(encoding="utf-8"))
        rules = (ROOT / ARCHITECTURE).read_text(encoding="utf-8")
        self.assertIn(f"The number is {reading.RULES} since the approval of a child also ends when its parent is reopened, and with the approval of its parent for the step that the child works for. "
                      f"A task of number {reading.RULES - 1} can hold an approval from before its parent failed that step or was reopened, so it could send the text in a later attempt without asking. "
                      "A task of number 9 can hold one from before a step of its engineering parent, or of an engineering child of that parent, changed the text. A task of number 8 can hold one from before its writing parent or its own child changed the text. "
                      "The plans of number 7 were made for a script that took the comments out of a Markdown draft. They say that a draft without a PDF goes out as text, "
                      "and that a sign is no finding if the reviewers of the venue may know the authors. The script now names a comment as a sign, so under such a plan a private note could go out without a word to the user. "
                      "The plans of number 6 tell the host to run `panel.py packet` for a user who refuses paper-writing, which is a script of the refused skill, "
                      "and a panel step that they skip still says how to send the paper. A task of number 6 also keeps an approval that an earlier attempt has used, so it could send the paper again without asking. The plans of number 5 ask for a print of a PDF with comments, highlights or drawn marks, and for no look at the pictures of the packet. A mark that does not print shows what it covered, so such a plan could send what the authors had covered. The plans of number 4 ask for a copy without the marks, and a mark that is taken off shows what it covered too. "
                      "The plans of number 3 were made for a command that needed no names.", rules)
        self.assertIn("Their step sends with a command that the present script refuses, so an agent would have to choose the reviewers itself, and it asked the user about three services at once, whoever the user had named.", rules)

    def test_the_walkthrough_quotes_what_the_command_line_prints(self):
        self.install("paper-writing")
        text = (ROOT / WALKTHROUGH).read_text(encoding="utf-8")
        review, rounds = text.split("\n## A review before submission\n")[1].split("\n## ")[0], text.split("\n## Improving a paper in rounds, with a panel\n")[1].split("\n## ")[0]
        everybody = {"panel": ["claude", "codex", "gemini"]}
        for section, kind, given, quoted in ((review, "paper-review", {"layout": "yes", "stage": "submit"}, ("packet",)), (rounds, "paper-improve", {"text": "edit", "stage": "draft", **everybody}, ("panel", "record"))):
            plan = self.plan(kind, target="main.tex", **given)
            for field, value in {**{"panel": []}, **given}.items():
                with self.subTest(kind=kind, field=field):
                    self.assertIn(f'`"{field}": {json.dumps(value)}`', section)
            rows = dict(re.findall(r"^\| (\w+) \| (wstack\.[\w.-]+) \|", section, re.M))
            steps = {step["id"]: step["owner"] for step in plan["steps"]}
            with self.subTest(kind=kind):
                self.assertEqual(list(rows.items()), list(steps.items()))
                for step in plan["steps"]:
                    if step["status"] == "skipped" and kind == "paper-review":
                        self.assertIn(f"skipped (`{step['reason']}`)", section)
            blocks = [" ".join(block.split()) for block in re.findall(r"```text\n(.*?)\n```", section, re.S)]
            for name in quoted:
                invoke = self.step(plan, name)["invoke"]
                block, = [block for block in blocks if block.startswith(("Run python3", "/paper-writing")) and {"packet": '/panel.py" packet', "panel": "the panel mode", "record": "/validate.py"}[name] in block]
                # The places that the walkthrough leaves out are marked with three dots, and the path before the skill folder is one of them.
                for part in filter(None, re.split(r"\s*\.\.\.\s*", block.replace('".../.claude', '"... .claude'))):
                    with self.subTest(kind=kind, step=name, part=part):
                        self.assertIn(part, invoke)
            if kind == "paper-improve":
                brief, = [block.removesuffix(" ...") for block in blocks if block.startswith("Build the packets from the PDF")]
                self.assertIn(brief, self.step(plan, "panel")["brief"])

    def test_the_walkthrough_quotes_whole_invocations_of_the_modes(self):
        self.install("paper-writing")
        text = (ROOT / WALKTHROUGH).read_text(encoding="utf-8")
        blocks = [" ".join(block.split()) for block in re.findall(r"```text\n(.*?)\n```", text, re.S)]
        for kind, step, given in (("paper-review", "review", {}), ("prose-polish", "polish", {"text": "edit", "document": "paper", "language": "en"}), ("prose-polish", "polish", {"text": "plain", "document": "paper", "language": "en"})):
            with self.subTest(kind=kind, reading=given):
                self.assertIn(self.step(self.plan(kind, target="main.tex", **given), step)["invoke"], blocks)
        self.assertIn(json.dumps(self.step(self.plan("paper-draft"), "draft")["invoke"]), text)

    def test_the_walkthrough_quotes_the_refusal_of_a_panel_in_another_type(self):
        text = " ".join((ROOT / WALKTHROUGH).read_text(encoding="utf-8").split())
        self.assertIn(f'"panel" is not a field of paper-revision. {reading.no_panel()}', text)
        self.assertEqual(set(reading.PANELS), {kind for kind in reading.FIELDS if any(step["capability"] == "blind_panel" for step in self.plan(kind)["steps"])})


if __name__ == "__main__":
    unittest.main()
