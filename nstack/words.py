"""The vocabulary of config/routing.toml, and the two records that the English and the Japanese reader fill in."""
import functools
import re
import tomllib
from dataclasses import dataclass, field

from .adapters import wstack
from .paths import repo_root

DOCUMENT = ("paper", "section", "figure", "reply", "reviews")
ASKS = ("write", "change", "refine", "polish", "draw", "review", "answer", "report", "tell", "propose")
EDITS = ("write", "change", "refine", "polish", "draw")
REPORTS = ("review", "report", "tell", "propose")
IRREGULAR = {"rewritten": "rewrite", "written": "write", "drawn": "draw", "redrawn": "redraw", "made": "make", "cut": "cut"}


@dataclass
class Thing:
    """What a noun phrase names: the list in [nouns] that its last noun is in, and the kind of thing it is a part of."""
    kind: str | None
    name: str = ""
    owner: str | None = None
    # True when the owner is only a word in the same compound, as in "system figure".
    loose: bool = False
    numbered: bool = False
    # True when a paper is named further up: 論文 in 論文の図の番号.
    rooted: bool = False
    mine: bool = False
    other: bool = False


@dataclass
class Clause:
    """One verb with what it acts on. `ask` is a list in [verbs], "work" for any other verb, or None when nothing is asked."""
    span: tuple
    ask: str | None = None
    verb: str = ""
    things: list = field(default_factory=list)
    mentions: list = field(default_factory=list)
    place: str | None = None
    names: set = field(default_factory=set)
    skill: bool = False
    languages: set = field(default_factory=set)
    fluent: bool = False
    only: bool = False
    # Asks for the text and for no file: "rewrite it in the chat", "show it to me".
    in_reply: bool = False
    # Speaks of something wrong or to be improved.
    fault: bool = False
    # The rest is for a clause that rules something out.
    ruled_out: bool = False
    words: set = field(default_factory=set)
    spared: set = field(default_factory=set)
    others: bool = False
    limited: bool = False


class Words:
    def __init__(self, table, skills):
        self.table = table
        self.nouns = {word.lower(): kind for kind, words in table["nouns"].items() for word in words}
        self.verbs = {}
        for name, words in table["verbs"].items():
            for word in words:
                self.verbs.setdefault(word.lower(), []).append(name)
        self.negators = {name: {word.lower() for word in words} for name, words in table["negators"].items()}
        self.places = {word.lower() for word in table["places"]["words"]}
        self.fluency = {word.lower() for word in table["fluency"]["words"]}
        self.skills = {re.sub(r"[_ ]", "-", name.lower()): name for name in skills}
        self.skill = re.compile(rf"[/$]?{wstack.spelled(skills)}", re.I)

    def named(self, text):
        return self.skills[re.sub(r"[_ ]", "-", self.skill.search(text)[0].strip("/$").lower())]

    def noun(self, words):
        """The kind of an English noun phrase by its last words, and how many words that took."""
        for size in range(min(3, len(words)), 0, -1):
            last = words[-1]
            for form in (last, *(last[:-len(end)] + put for end, put in (("ies", "y"), ("es", ""), ("s", "")) if last.endswith(end) and len(last) > 2)):
                if kind := self.nouns.get(" ".join([*words[-size:-1], form])):
                    # "The papers in this folder" are not the user's manuscript.
                    return (None if kind in ("paper", "transparent") and form != last else kind), size
        return None, 1

    def verb(self, words):
        """The lists that an English verb is in, its base form, its ending, and how many words it took."""
        for size in range(min(4, len(words)), 0, -1):
            forms = [(words[0], ""), (IRREGULAR.get(words[0], ""), "ed")]
            for end in ("ing", "ed", "es", "s", "d"):
                stem = words[0][:-len(end)]
                if words[0].endswith(end) and len(stem) > 2:
                    forms += [(stem, end), (stem + "e", end)] + ([(stem[:-1], end)] if stem[-1] == stem[-2] else [])
            for form, end in forms:
                phrase = " ".join([form, *words[1:size]])
                if phrase in self.verbs:
                    return self.verbs[phrase], phrase, end, size
        return [], "", "", 0


@functools.lru_cache(maxsize=4)
def _words(skills):
    return Words(tomllib.loads((repo_root() / "config/routing.toml").read_text(encoding="utf-8")), skills)


def load():
    return _words(tuple(sorted(wstack.upstreams())))
