"""The reading of a writing request: what the user asked for, as the host agent states it.

NStack cannot tell from the words of a request what the user allows, so it never tries. The host reads the request and
fills in the fields below. This module checks that the statement is complete, that it does not contradict itself, and
that it passes over no sentence that may restrict the work. Only the host and the user can tell whether it is right.
"""
import json
import re
import unicodedata
from pathlib import Path

from . import registry
from .adapters import wstack

# The fields besides `target`, `skills`, `limits` and `not_limits`, which every writing type needs.
USES = {
    "paper-draft": ("text", "figures", "language"),
    "paper-review": ("compare", "session"),
    "paper-figures": ("figures",),
    "paper-revision": ("manuscript", "figures", "reply"),
    "prose-polish": ("text", "document", "language"),
}
# The values of a field and what each one says. The last value is the one that changes the least.
VALUES = {
    "text": {"edit": "the user asked for a change to a file or to a text in place", "propose": "report the new text and change no file"},
    "figures": {"design": "the user asked for a new or changed figure, table or caption in a file", "propose": "report the design and change no file",
                "audit": "only inspect the figures, and the page layout of a draft; take it for work on a whole paper too", "none": "leave the figures out"},
    "manuscript": {"revise": "the user asked for changes to the manuscript", "propose": "report the changed passages and change no file", "none": "leave the manuscript out"},
    "reply": {"rewrite": "the user asked for a changed version of a reply that exists", "draft": "the user asked for a new reply to the reviewers",
              "check": "the user asked whether a reply that exists is good", "none": "the user asked for no reply"},
    "compare": {"yes": "the user asked for a comparison with other papers", "no": "the user did not"},
    "session": {"yes": "the user asked to prepare a reading session between people", "no": "the user did not"},
    "document": {"paper": "the text is part of a manuscript", "other": "it is any other text"},
    "language": {"en": "the text to work on is English", "ja": "it is Japanese", "other": "both, another language or unknown; the language of the request or of your answer does not count"},
}
# The one value of a field that lets a step edit files, and what the step may change. A step names its field as `grant` in the workflow file.
EDITS = {"text": ("edit", "the text"), "figures": ("design", "the figures, tables and captions"), "manuscript": ("revise", "the text of the manuscript")}

# Words that can restrict the work, in English and Japanese. The list is broad on purpose: a sentence that it finds
# for nothing costs the host one entry of `not_limits`, and nothing else depends on it.
RESTRICTS = re.compile(r"""
    n\s?'\s?t\b
  | \b(?: (?:do|does|did|is|are|was|were|ca|wo|should|would|could|must|need|has|have|had)nt
    | not | cannot | non | no | never | none | nothing | nobody | neither | nor | without | w/o | zero | only | readonly | just | solely | merely | exactly
    | except\w* | exclud\w+ | other\ than | apart\ from | aside\ from | but | unless | until | if | instead | rather
    | avoid\w* | refrain\w* | stop\w* | skip\w* | omit\w* | leav(?:e|es|ing) | keep\w* | kept | preserv\w+ | maintain\w* | retain\w* | remain\w* | stays? | hold\ off | protect\w*
    | unchanged | untouched | unedited | unmodified | intact | verbatim | as[ -]is | frozen | freez\w+ | locked
    | forbid\w* | prohibit\w* | bans? | banned | disallow\w* | refus\w+ | limit | limits | limited | off[ -]limits | restrict\w* | hands[ -]off | dry[ -]run
    | within | at\ most | up\ to | out\ of | maximum | myself | ourselves | anything | alone ) \b
  | な[いくけきし] | ナイ | ません | ませぬ | ず | ぬ | らん[でと] | せんで | [うくぐすつぬぶむる]な(?=[よっと]|\W|$)
  | 禁 | 違反 | 不可 | 不要 | 無用 | 無し | ナシ | ゼロ | 抜き | だけ | ダケ | のみ | しか | 以外 | 除[いきく外] | 限[りるっ定] | 専用
  | まま | 維持 | 保[ちつっ] | 現状 | 据え置 | 残[しすせっ] | 固定 | 通り | どおり | やめ | 止め | 控え | 避け | 遠慮 | 断り | 困 | だめ | ダメ | 駄目 | (?<![a-z])ng(?![a-z]) | 嫌
  | たら | なら | 場合 | る前に | 許可 | 承認 | 代わり | 勝手 | 自分で | 私が | こちらで | 以内 | 以下 | 未満 | 最小限
""", re.I | re.X)
APOSTROPHES = str.maketrans(dict.fromkeys("’‘‛ʼ′´`", "'"))
SENTENCE_END = re.compile(r"[。!?\n]+|\.(?=\W|$)")


def fields(kind):
    return ("target", *USES[kind], "skills", "limits", "not_limits")


def form(kind):
    """What the host has to state for this type, one line per field."""
    skills = ", ".join(sorted(wstack.upstreams()))
    lines = {
        "target": '"..." the text, figure or file to work on, such as "the introduction of paper/main.tex"',
        "skills": f'{{"use": [], "refuse": []}} the writing skills that the user asked for and the ones that the user ruled out, from {skills}; "refuse": "all" if the user wants none',
        "limits": "[] every sentence or clause of the request that restricts the work, copied word for word",
        "not_limits": '[] every other sentence of the request with a negation or a word such as "only", "if" or "だけ", copied whole',
        **{field: " | ".join(f'"{value}": {meaning}' for value, meaning in values.items()) for field, values in VALUES.items()},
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
    text = Path(argument[1:]).read_text(encoding="utf-8") if argument.startswith("@") else argument
    try:
        given = json.loads(text, object_pairs_hook=_object)
    except json.JSONDecodeError as error:
        raise ValueError(f"--reading is not JSON: {error}") from None
    if not isinstance(given, dict):
        raise ValueError("--reading must be a JSON object")
    return given


def check(kind, request, given):
    """Return the reading, or raise a ValueError that names everything wrong with it."""
    if given is None:
        raise ValueError(form(kind))
    problems = [*_shape(kind, given)] or [*_skills(given["skills"]), *_quotes(request, given)]
    if problems:
        raise ValueError("\n  ".join(["This reading cannot be used:", *problems, f"nstack plan with --type {kind} and no --reading prints the form"]))
    return given


def _texts(value):
    return isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)


def _shape(kind, given):
    needed = fields(kind)
    yield from (f'"{field}" is missing' for field in needed if field not in given)
    yield from (f'"{field}" is not a field of {kind}' for field in given if field not in needed)
    for field, values in VALUES.items():
        if field in needed and field in given and given[field] not in list(values):
            yield f'"{field}" must be one of {", ".join(values)}'
    if "target" in given and not _texts([given["target"]]):
        yield '"target" must be a text that says what to work on'
    for field in ("limits", "not_limits"):
        if field in given and not _texts(given[field]):
            yield f'"{field}" must be a list of texts'
    if "skills" in given:
        skills = given["skills"]
        if not isinstance(skills, dict) or skills.keys() != {"use", "refuse"} or not _texts(skills["use"]) or not (skills["refuse"] == "all" or _texts(skills["refuse"])):
            yield '"skills" must be {"use": [names], "refuse": [names] or "all"}'


def _skills(skills):
    known = sorted(wstack.upstreams())
    refused = known if skills["refuse"] == "all" else skills["refuse"]
    if unknown := [name for name in (*skills["use"], *refused) if name not in known]:
        yield f"unknown writing skill: {', '.join(unknown)}; the names are {', '.join(known)}"
    if both := [name for name in skills["use"] if name in refused]:
        yield f"{', '.join(both)} is in both skills.use and skills.refuse"


def _places(entries, request):
    return [(match.start(), match.start() + len(entry)) for entry in entries for match in re.finditer(f"(?={re.escape(entry)})", request)]


def _inside(span, places):
    return any(start <= span[0] and span[1] <= end for start, end in places)


def _plain(request):
    """The request with plain apostrophes, letters and marks. Every character keeps its place, so that a place found here can be quoted from the request."""
    return "".join(plain if len(plain := unicodedata.normalize("NFKC", char)) == 1 else char for char in request.translate(APOSTROPHES))


def _sentences(text):
    """The place of each sentence, without the spaces around it and the marks that end it."""
    start = 0
    for end in [*(match.end() for match in SENTENCE_END.finditer(text)), len(text)]:
        first = start + len(text[start:end]) - len(text[start:end].lstrip())
        yield first, first + len(text[first:end].rstrip("。.!? \n"))
        start = end


def _quotes(request, given):
    """Entries that the request does not hold, and sentences that may restrict the work and that no entry covers."""
    yield from (f"not in the request word for word: {entry}" for entry in (*given["limits"], *given["not_limits"]) if entry not in request)
    limits, passed, text = _places(given["limits"], request), _places(given["not_limits"], request), _plain(request)
    for sentence in _sentences(text):
        words = [match.span() for match in RESTRICTS.finditer(text, *sentence)]
        if words and not _inside(sentence, passed) and not all(_inside(word, limits) for word in words):
            yield f"may restrict the work, so copy it to limits or, if it restricts nothing, to not_limits: {request[slice(*sentence)]}"


def _in_context(request, limit):
    """A limit as the briefs quote it. When it is a part of a sentence, the sentence follows, so that nothing next to it is lost."""
    places = _places([limit], request)
    around = [request[slice(*sentence)] for sentence in _sentences(_plain(request)) if not _inside(sentence, places) and any(start < sentence[1] and sentence[0] < end for start, end in places)]
    return " in ".join(f'"{text}"' for text in (limit, *around))


def facts(request, given):
    """What a condition in a workflow file or in the registry can ask about, and the limits as the briefs quote them."""
    polishing = [entry["upstream"] for entry in registry.query("prose_polish", "wstack") if entry["kind"] == "skill"]
    return {"document": "paper", **given, "limits": [_in_context(request, limit) for limit in given["limits"]],
            "polish_skill": "yes" if any(name in polishing for name in given["skills"]["use"]) else "no"}
