"""The reading of a writing request: what the user asked for, as the host agent states it.

NStack cannot tell from the words of a request what the user allows, so it never tries. The host reads the request and
fills in the fields below. This module checks that the statement is complete, that it does not contradict itself, and
that it passes over no sentence with a word from RESTRICTS. Only the host and the user can tell whether it is right.
"""
import json
import re
import unicodedata
from pathlib import Path

from .adapters import separate_skills
from .text import fingerprint, visible

EDIT = {"edit": "the user asked for a change to a file or to a text in place"}
PROPOSE = {"propose": "report the new text and change no file"}
POLISH = {
    **EDIT,
    "plain": "the user asked that an English or Japanese text read less like a model wrote it, in its file or in place, and for no other polishing; only its wording then changes",
    "rebuild": "the user asked for the rebuild mode of humanizer_academic, which deletes content, writes the section again and can hand it to another model; it works on files, so it cannot answer in chat only",
    "feedback": "the user asked what to improve and for no new text",
    **PROPOSE,
}
FIGURES = {
    "design": "the user asked for a new or changed figure, table or caption in a file; the plan then also has a step that writes and runs the script of a plot",
    "propose": "report the design and change no file",
    "audit": "only inspect the figures; take it for work on a whole paper too",
    "none": "leave the figures out",
}
LAYOUT = {
    "yes": "compare the page layout with award papers; take it for work on a whole paper",
    "no": "the work is on a part of a paper, or the user ruled out a comparison with other papers",
}
LANGUAGE = {
    "en": "the text to work on is English",
    "ja": "it is Japanese",
    "other": "both, another language or unknown; the language of the request or of your answer does not count",
}
# The reviewers that panel.py of paper-writing knows, each with the name of the model whose service then gets the paper.
REVIEWERS = {"claude": "Claude", "codex": "Codex", "gemini": "Gemini"}
# What rules a refused skill out in the invocation of every step. The other skills are in a plan only as the owner of a step.
RULED_OUT = {"figures4papers": "Do not use the scientific-figure-making skill.", "paper-writing": "Do not use the paper-writing skill or its scripts."}
# The types with a step for the reviewers that the reading names in `panel`.
PANELS = ("paper-improve", "paper-review")
STAGES = {
    "plan": "a study or a new experiment is planned, and its data are not collected yet",
    "draft": "the text or its figures are written or changed",
    "submit": "the paper is about to go to its venue",
}


def _stage(usual):
    """The stages of the work, with the one at which this type usually is in the last place."""
    return {**{name: says for name, says in STAGES.items() if name != usual}, usual: STAGES[usual]}


# The fields of each writing type that take one value, with the values of each field and what a value says.
# The last value is the one that changes the least.
FIELDS = {
    "paper-draft": {
        "text": {**EDIT, **PROPOSE},
        "polish": {**POLISH, "edit": "the user asked to polish the text in its file, besides the draft", "propose": "the user asked for polishing besides the draft; report the new text and change no file",
                   "none": "the user asked for no polishing besides the draft"},
        "figures": FIGURES,
        "layout": LAYOUT,
        "language": LANGUAGE,
        "stage": _stage("draft"),
    },
    "paper-improve": {
        "text": {**EDIT, **PROPOSE},
        "layout": LAYOUT,
        "stage": _stage("draft"),
    },
    "paper-review": {
        "layout": LAYOUT,
        "compare": {"yes": "the user asked to compare the writing with other papers", "no": "the user did not"},
        "session": {"yes": "the user asked to prepare a reading session between people", "no": "the user did not"},
        "stage": _stage("submit"),
    },
    "paper-figures": {"figures": FIGURES, "stage": _stage("draft")},
    "paper-revision": {
        "manuscript": {"revise": "the user asked for changes to the manuscript", "propose": "report the changed passages and change no file", "none": "leave the manuscript out"},
        "figures": FIGURES,
        "reply": {"rewrite": "the user asked for a changed version of a reply that exists", "draft": "the user asked for a new reply to the reviewers",
                  "check": "the user asked whether a reply that exists is good", "none": "the user asked for no reply"},
        "stage": _stage("draft"),
    },
    "paper-plan": {
        "text": {"edit": "the user asked for the plan in a file, and the target names that file", "propose": "report the plan in your answer and change no file"},
        "stage": _stage("plan"),
    },
    "prose-polish": {
        "text": POLISH,
        "document": {"paper": "the text is part of a manuscript", "other": "it is any other text"},
        "language": LANGUAGE,
        "stage": _stage("draft"),
    },
}
# Which values of a child each value of its parent covers, by field: the same work and less of it. A new reply and a
# changed one are different work. `language`, `document` and `stage` are not here. They say what a text is and allow
# nothing, so a child states them for its own part.
WORDS = {"rebuild": ("rebuild", "edit", "plain", "propose", "feedback", "none"), "edit": ("edit", "plain", "propose", "feedback", "none"), "plain": ("plain", "propose", "feedback", "none"), "propose": ("propose", "feedback", "none"),
         "feedback": ("feedback", "none"), "none": ("none",)}
ASKED = {"yes": ("yes", "no"), "no": ("no",)}
COVERS = {
    "text": WORDS,
    "polish": WORDS,
    "manuscript": {"revise": ("revise", "propose", "none"), "propose": ("propose", "none"), "none": ("none",)},
    "figures": {"design": ("design", "propose", "audit", "none"), "propose": ("propose", "audit", "none"), "audit": ("audit", "none"), "none": ("none",)},
    "reply": {"rewrite": ("rewrite", "check", "none"), "draft": ("draft", "check", "none"), "check": ("check", "none"), "none": ("none",)},
    "layout": ASKED,
    "compare": ASKED,
    "session": ASKED,
}
# The kinds of edit that a parent step covers besides its own, by capability. The step that designs a figure answers for all
# of it, so its child may draw. The step that draws decides nothing about a figure, so its child may not design one. A round
# that improves a draft is made of the passes of a polish, and a polish is one pass over the text and no rounds.
COVERS_TOO = {"figure_design": ("figure_drawing",), "draft_improvement": ("prose_polish",)}
# The number of the rules that a writing plan is checked against: the fields and the tables above, the checks here and in
# `policy.check_child`, and what the workflows, the registry and the router put into its steps. Raise it with every change
# after which a new plan allows less than a saved one. A task with another number does no work.
RULES = 11
# What a caller adds to a plan after it was built.
ADDED = ("stamp", "supersedes", "task_id")
# The values that let a step edit files, and what the step may then change. A step names its field as `grant` in the workflow file.
# A capability or a value stands in SCOPES when its step may change less than the field allows.
EDITING = ("edit", "plain", "rebuild", "design", "revise")
SCOPES = {"text": "the text", "polish": "the wording of the text", "plain": "the wording of the text", "figures": "the figures, tables and captions", "manuscript": "the text of the manuscript", "figure_drawing": "the plots and the scripts that draw them",
          "study_planning": "the file that the target names for the plan"}

# Words that can restrict the work, in English and Japanese. The list is broad on purpose: a sentence that it finds
# for nothing costs the host one entry of `not_limits`, and nothing else depends on it. English words end at a letter
# of the Latin alphabet and not at `\b`, which does not see the end of "read-only" in "read-onlyです".
RESTRICTS = re.compile(r"""
    n\s?'\s?t(?![a-z])
  | (?<![a-z])(?: (?:do|does|did|is|are|was|were|ca|wo|should|would|could|must|need|has|have|had)nt
    | not | cannot | non | no | never | none | nothing | nobody | neither | nor | without | w/o | zero | only | readonly | just | solely | merely | exactly
    | except[a-z]* | exclud[a-z]+ | other\ than | apart\ from | aside\ from | but | unless | until | if | instead | rather
    | avoid[a-z]* | refrain[a-z]* | stop[a-z]* | skip[a-z]* | omit[a-z]* | leav(?:e|es|ing) | keep[a-z]* | kept | preserv[a-z]+ | maintain[a-z]* | retain[a-z]* | remain[a-z]* | stays? | protect[a-z]*
    | unchanged | untouched | unedited | unmodified | intact | verbatim | as[ -]is | frozen | freez[a-z]+ | locked
    | forbid[a-z]* | prohibit[a-z]* | bans? | banned | disallow[a-z]* | refus[a-z]+ | limit | limits | limited | off[ -]limits | restrict[a-z]* | hands[ -]off | dry[ -]run
    | confidential[a-z]* | secret[a-z]* | private[a-z]* | embargo[a-z]* | nda
    | within | out\ of | myself | ourselves | anything | alone | chat | must | always | strict[a-z]* | requir[a-z]+
    # Approval
    | approv[a-z]+ | permission | permit[a-z]* | allow[a-z]* | consent | authori[sz][a-z]+ | sign(?:s|ed)?[ -]?off | go[ -]ahead | green\ light | okay | ok | confirm[a-z]*
    | ask | consult | check\ with | wait\ for | run\ it\ by | (?:tell|show|let)\ (?:me|us) | when\ (?:i|we)
    # Deferral
    | hold | wait[a-z]* | later | pending | postpon[a-z]+ | defer[a-z]* | delay[a-z]* | for\ now | after | once | before\ (?:you|any|chang|edit|touch|sav|writ|overwrit|commit)[a-z]*
    # Amounts
    | max | maximum | min | minimum | at\ (?:most|least) | up\ to | (?:more|less|fewer|longer|shorter|greater|smaller|higher|lower)\ than | exceed[a-z]*
    | (?:under|below|over|above|about|around|roughly|approximately)\ \d+ | half | (?:one|two|three|four|five|six|seven|eight|nine|ten|single)[ -](?:word|character|line|sentence|paragraph|page|column)s? ) (?![a-z])
  | \d[ -]?(?:words?|char(?:acter)?s?|lines?|sentences?|paragraphs?|pages?|columns?|percent)(?![a-z]) | \d\ ?%
  | な[いくけきし] | ナイ | ません | ませぬ | ず | ぬ | らん[でと] | せんで | [うくぐすつぬぶむる]な(?=[よっと]|\W|$)
  | 禁 | 違反 | 不可 | 不要 | 無用 | 無し | ナシ | ゼロ | 抜き | だけ | ダケ | のみ | オンリー | しか | 以外 | 除[いきく外] | 限[りるっ定] | 専用 | 制[限約] | 必ず | 必須 | 厳守
  | 機密 | 秘密 | 社外秘 | 部外秘 | 極秘 | 内密 | 内緒 | [非未]公開 | 守秘
  | まま | 維持 | 保[ちつっ] | 現状 | 据え置 | 残[しすせっ] | 固定 | 凍結 | (?<![ァ-ヶ])ロック | 通り | どおり | やめ | 止め | 控え | 避け | 遠慮 | 断り | 困 | だめ | ダメ | 駄目 | (?<![a-z])ng(?![a-z]) | 嫌
  | たら | なら | 場合 | る前に | 代わり | 勝手 | 自分で | 私が | こちらで | チャット | 見せて
  | 許可 | 承認 | 承諾 | 了承 | 了解 | 同意 | 合意 | 許諾 | オーケー | 確認(?:後|が取れ|が済|でき)
  | 保留 | 延期 | 見送 | 待[ちつった] | 後[でほ回] | あとで | 先送 | 先に | まだ | 当面 | 一旦 | いったん | た(?:後|あと) | てから | て以降 | まで
  | 以[内下上] | 未満 | 超え | 越え | 最[小大低高短長] | 上限 | 下限 | 程度 | 前後 | 多くても | 少なくとも | 長くても | せいぜい | ちょうど | ぴったり | 収[めま] | 抑え | [字語]数 | ページ数
  | [\d一二三四五六七八九十百千半]\ ?(?:字|文字|語|単語|ワード|文(?!献)|行|段落|ページ|頁|枚|割|パーセント)
""", re.I | re.X)
APOSTROPHES = str.maketrans(dict.fromkeys("’‘‛ʼ′´`", "'"))
# Quotation marks and brackets that can close, by their Unicode category, and the brackets that open. A mark that opens in one language closes in another.
CLOSING, OPENING = (re.escape(marks + "".join(char for char in map(chr, range(0x3100)) if unicodedata.category(char) in categories)) for marks, categories in (("\"'", ("Pe", "Pf", "Pi")), ("", ("Ps",))))
# A paragraph ends at an empty line, unless a colon or a comma stands before it, or a digit or a sign, as of a list, after it.
PARAGRAPH = r"(?<! [\s:,、] ) [^\S\n]* \n [^\S\n]* \n \s*+ (?! [^\w\s] | \d )"
PARAGRAPH_END = re.compile(PARAGRAPH, re.X)
# Where a sentence ends, for the check that no sentence is passed over. ".", "!" and "?" count only where nothing suggests
# that the sentence goes on: not before a small letter, a digit, a comma or a semicolon, and "." neither after an
# abbreviation such as "Fig.", nor after the number of a list item, nor directly before any letter. "。" has none of these
# limits. No mark counts when a closing quote or bracket and then, without a space, a letter or a digit follow it, or when
# any other sign than an opening bracket stands directly after it, because that sign can close a quotation too. A line
# break does not end a sentence, and the end of a paragraph does. This finds a wrong end now and then, for example after an
# abbreviation that is not listed. The list need not grow for that, because the briefs quote whole paragraphs.
GOES_ON = rf"[{CLOSING}]*+ [^\S\n]*+ (?: \n [^\S\n]*+ )?+ [a-z0-9,;]"
SENTENCE_END = re.compile(rf"""
    (?<![A-Za-z]) (?i: figs? | eqs? | eqns? | secs? | sect | tabs? | refs? | nos? | vols? | chs? | chap | app | appx | suppl? | algs? | thm | def | prop | lem | cor
      | vs | cf | e\.?g | i\.?e | etc | al | approx | ca | resp | incl | excl | esp | max | min | avg | a\.?k\.?a | pp? | eds? | dr | mrs? | ms | prof | st | inc | ltd | co | corp | jr | sr | [a-z] ) \.
  | ^ [^\S\n]*+ \d+ \.
  | (?P<end> (?: 。++ | [!?]++ (?! {GOES_ON} ) | \.++ (?! \w | {GOES_ON} ) ) (?! [{CLOSING}]+ \w ) [{CLOSING}]*+ (?! [^\w\s{OPENING}] )
    | {PARAGRAPH} )
""", re.X | re.M)


def grants(kind):
    """The fields of this type that can let a step edit files."""
    return [field for field, values in FIELDS[kind].items() if any(value in EDITING for value in values)]


def fields(kind):
    return ("target", *FIELDS[kind], *(["panel"] if kind in PANELS else []), "skills", "limits", *(["ruled_out"] if grants(kind) else []), "not_limits")


def no_panel():
    """Why a type has no panel."""
    return ("The panel sends the paper to the service behind each reviewer that it names. That is only for the authors' own paper before its submission, when they asked for it or agreed to it and named the reviewers, "
            f"and never for a paper that someone was given to review, so only {' and '.join(PANELS)} have a step for it")


def form(kind):
    """What the host has to state for this type, one line per field."""
    skills = ", ".join(sorted(separate_skills.upstreams("wstack")))
    offer = "if the user wrote the paper and the request says nothing of such reviews, offer them once before you fill in this form, as item 1 of the nstack skill says; a yes names the reviewers in that question, and a no, no answer or nobody to ask is []; " if kind == "paper-review" else ""
    lines = {
        "target": '"..." the study to plan and, if the user named one, the file for the plan, such as "the captioning study, in notes/plan.md"' if kind == "paper-plan" else '"..." the text, figure or file to work on, such as "the introduction of paper/main.tex"',
        "panel": f"[] the reviewers that the user, an author of this paper, named for it, from {', '.join(REVIEWERS)}; each is a model that gets the paper and nothing else, once with a review form and once with one line, so after the user's approval "
                 f"a step sends the paper to the service behind each one; {offer}if the user asked for such reviews and named nobody, ask who; naming a skill names no reviewer, "
                 "a paper that someone gave the user to review goes to nobody, and [] sends nothing",
        "skills": f'{{"use": [], "refuse": []}} the writing skills that the user asked for and the ones that the user ruled out, from {skills}; "refuse": "all" if the user wants none; '
                  "a skill in use that does not take this language or this kind of text is left out, and the plan warns you",
        "limits": "[] every sentence or clause of the request that restricts the work, copied word for word",
        "ruled_out": f"[] the fields whose edit a limit rules out, from {', '.join(grants(kind))}",
        "not_limits": '[] every other sentence of the request with a negation, a condition, an amount, a delay or a word such as "only" or "だけ", copied whole; a sentence is in limits or here, never in both',
        **{field: " | ".join(f'"{value}": {meaning}' for value, meaning in values.items()) for field, values in FIELDS[kind].items()},
    }
    return "\n".join([
        f"A {kind} plan needs --reading '<json>' or --reading @<file>: a JSON object with what the user asked for. Give every field.",
        *(f'  "{field}": {lines[field]}' for field in fields(kind)),
        "When the request does not decide a field, ask the user or take the last value.",
    ])


def _object(pairs):
    names = [name for name, _ in pairs]
    if twice := {name for name in names if names.count(name) > 1}:
        raise ValueError(f"--reading gives {', '.join(sorted(twice))} twice")
    return dict(pairs)


def load(argument):
    """The object in a --reading argument, which is JSON or @ and the name of a file with JSON."""
    try:
        text = Path(argument[1:]).read_text(encoding="utf-8") if argument.startswith("@") else argument
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"--reading cannot read {argument[1:]}: {error}") from None
    try:
        given = json.loads(text, object_pairs_hook=_object)
    except json.JSONDecodeError as error:
        raise ValueError(f"--reading is not JSON: {error}") from None
    if not isinstance(given, dict):
        raise ValueError("--reading must be a JSON object")
    return given


def check(kind, request, given, parent=None):
    """Return the reading, or raise a ValueError that says what is wrong with it. `parent` is the task that a child works for."""
    if given is None:
        raise ValueError(form(kind))
    problems = [*_shape(kind, given)] or [*_conflicts(given), *_quotes(request, given)]
    if not problems and (refused := [name for name in given["skills"]["use"] if refuses(parent, name)]):
        problems = [f"the parent task rules out {', '.join(refused)}, so skills.use cannot name it"]
    if problems:
        raise ValueError("\n  ".join(["This reading cannot be used:", *problems, f"nstack plan with --type {kind} and no --reading prints the form"]))
    return given


def _texts(value):
    return isinstance(value, list) and all(isinstance(item, str) and visible(item) for item in value)


def _shape(kind, given):
    needed = fields(kind)
    yield from (f'"{field}" is missing' for field in needed if field not in given)
    yield from (f'"{field}" is not a field of {kind}' + (f". {no_panel()}" if field == "panel" else "") for field in given if field not in needed)
    for field, values in FIELDS[kind].items():
        if field in given and given[field] not in list(values):
            yield f'"{field}" must be one of {", ".join(values)}'
    if "target" in given and not _texts([given["target"]]):
        yield '"target" must be a text that says what to work on'
    for field in ("limits", "not_limits"):
        if field in given and not _texts(given[field]):
            yield f'"{field}" must be a list of texts'
    if "ruled_out" in given and not (_texts(given["ruled_out"]) and all(field in grants(kind) for field in given["ruled_out"])):
        yield f'"ruled_out" must be a list of names from {", ".join(grants(kind))}'
    if "panel" in needed and "panel" in given and not (_texts(given["panel"]) and set(given["panel"]) <= set(REVIEWERS)):
        yield f'"panel" must be a list of the reviewers that the user named, from {", ".join(REVIEWERS)}, and [] when the user named none'
    if "skills" in given:
        skills = given["skills"]
        if not isinstance(skills, dict) or skills.keys() != {"use", "refuse"} or not _texts(skills["use"]) or not (skills["refuse"] == "all" or _texts(skills["refuse"])):
            yield '"skills" must be {"use": [names], "refuse": [names] or "all"}'


def _conflicts(given):
    """What the fields of a reading say against each other."""
    skills, known = given["skills"], sorted(separate_skills.upstreams("wstack"))
    refused = known if skills["refuse"] == "all" else skills["refuse"]
    if unknown := [name for name in (*skills["use"], *refused) if name not in known]:
        yield f"unknown writing skill: {', '.join(unknown)}; the names are {', '.join(known)}"
    if both := [name for name in skills["use"] if name in refused]:
        yield f"{', '.join(both)} is in both skills.use and skills.refuse; a skill that the user declines moves from use to refuse"
    if "rebuild" in (given.get("text"), given.get("polish")) and "humanizer_academic" not in skills["use"]:
        yield '"rebuild" is a mode of humanizer_academic, so skills.use has to name it'
    if given.get("panel") and "paper-writing" in refused:
        yield '"panel" is a mode of paper-writing, and skills.refuse rules that skill out'
    for field in given.get("ruled_out", []):
        if given[field] in EDITING:
            yield f'"{field}" is "{given[field]}", which edits files, and "ruled_out" says that a limit rules this edit out'
    if given.get("ruled_out") and not given["limits"]:
        yield '"ruled_out" names an edit, and "limits" has no sentence that rules it out'


def _places(entries, request):
    return [(match.start(), match.start() + len(entry)) for entry in entries for match in re.finditer(f"(?={re.escape(entry)})", request)]


def _inside(span, places):
    return any(start <= span[0] and span[1] <= end for start, end in places)


def _touches(span, places):
    return any(start < span[1] and span[0] < end for start, end in places)


def _plain(request):
    """The request with plain apostrophes, letters and marks. Every character keeps its place, so that a place found here can be quoted from the request."""
    return "".join(plain if len(plain := unicodedata.normalize("NFKC", char)) == 1 else char for char in request.translate(APOSTROPHES))


def _parts(text, ends):
    """The place of each part of a text between these ends, without the spaces around it and the marks that end it."""
    start = 0
    for end in [*ends, len(text)]:
        first = start + len(text[start:end]) - len(text[start:end].lstrip())
        if length := len(text[first:end].rstrip().rstrip("。.!?").rstrip()):
            yield first, first + length
        start = end


def _quotes(request, given):
    """Entries that the request does not hold, sentences that both lists claim, and sentences that may restrict the work and that no entry covers."""
    yield from (f"not in the request word for word: {entry}" for entry in (*given["limits"], *given["not_limits"]) if entry not in request)
    limits, passed, text = _places(given["limits"], request), _places(given["not_limits"], request), _plain(request)
    for sentence in _parts(text, [match.end() for match in SENTENCE_END.finditer(text) if match["end"]]):
        words = [match.span() for match in RESTRICTS.finditer(text, *sentence)]
        if _touches(sentence, limits) and _touches(sentence, passed):
            yield f"in limits and in not_limits; take it out of not_limits if any part of it restricts the work, and quote more of the words around it if they stand in the request twice: {request[slice(*sentence)]}"
        elif words and not _inside(sentence, passed) and not all(_inside(word, limits) for word in words):
            yield f"may restrict the work, so copy it to limits or, if it restricts nothing, to not_limits: {request[slice(*sentence)]}"


def _around(request, limits):
    """The paragraphs that hold a limit and more than that limit. The briefs quote them whole, because where a sentence ends is not certain and what stands next to a limit can restrict the work too."""
    places, text = _places(limits, request), _plain(request)
    return [request[slice(*part)] for part in _parts(text, [match.end() for match in PARAGRAPH_END.finditer(text)]) if _touches(part, places) and not _inside(part, places)]


def refuses(task, name):
    refused = task["reading"]["skills"]["refuse"] if task and task.get("reading") else []
    return refused == "all" or name in refused


def restrictions(task):
    """What the briefs quote of a writing task: its limits, and the text around them."""
    limits = task["reading"]["limits"]
    return limits, _around(task["user_intent"], limits)


def facts(request, given, parent=None):
    """What a condition in a workflow file or in the registry can ask about, and what the briefs quote.

    A child also keeps the limits of a writing parent and the skills that it refuses.
    """
    own = {"reading": given, "user_intent": request}
    quoted = [restrictions(task) for task in (own, parent) if task and task.get("reading")]
    limits, around = (list(dict.fromkeys(text for part in parts for text in part)) for parts in zip(*quoted))
    refused = [name for name in separate_skills.upstreams("wstack") if refuses(own, name) or refuses(parent, name)]
    return {"document": "paper", **given, "panel": [name for name in REVIEWERS if name in given.get("panel", [])], "limits": limits, "around": around, "skills": {**given["skills"], "refuse": refused}}


def stamp(plan, request):
    """What tells that a writing plan was built by these rules, for this request, and not changed since. The steps say what the reading said when they were rendered, so a later change of either would have the task do what nobody checked."""
    content = {name: value for name, value in plan.items() if name not in ADDED}
    return {"rules": RULES, "content": fingerprint(json.dumps([request, content], sort_keys=True))}


def _said(parent, kind, field):
    """The field of the parent that speaks of the work of this field, or None.

    A plan that polishes a text or improves it calls `text` what a draft calls `polish`. A draft with `none` there is still work on its text.
    """
    if field == "text" and kind in ("prose-polish", "paper-improve") and parent.get("polish", "none") != "none":
        return "polish"
    return next((name for name in (field, *(["text"] if field == "polish" else [])) if name in parent), None)


def beyond(kind, given, parent, step):
    """What a child asks for and the reading of its parent does not cover, one text for each field. `step` is the parent step that it works for."""
    # A review inspects the figures in a step of its own, and its reading has no field for that.
    above = {**({"figures": "audit"} if step["capability"] == "figure_audit" else {}), **parent["reading"]}
    for field, values in FIELDS[kind].items():
        if field not in COVERS:
            continue
        name = _said(above, kind, field)
        # What the parent has no field for, nobody asked for.
        covered = COVERS[field][above[name] if name else list(values)[-1]]
        if given[field] not in covered:
            says = f"the reading of its parent says {name} = {above[name]}, which does not cover it" if name else f"a {parent['task_type']} reading has no field for this work"
            instead = " or ".join(f'"{value}"' for value in values if value in covered)
            yield f"The child says {field} = {given[field]}, and {says}. " + (f"Give {instead} for {field}." if instead else f"No {kind} plan can work for this step.")
    # The host writes the request of a child, so only the reading of its parent can say which skills and which reviewers the user named.
    for field, names, asked in (("skills.use", given["skills"]["use"], parent["reading"]["skills"]["use"]), ("panel", given.get("panel", []), parent["reading"].get("panel", []))):
        if more := [name for name in names if name not in asked]:
            yield f"The child says {field} = {', '.join(more)}, and the reading of its parent says {', '.join(asked) or 'none'}. Take it out of {field}."
