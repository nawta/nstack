"""Read a request once: what it asks for, and what it rules out.

Classification, flags, owners and briefs all use this reading, and nothing else in NStack looks for a
prohibition. english.py and japanese.py cut the text into clauses. This module says what the clauses mean.
"""
import re
import unicodedata

from . import english, japanese, words
from .words import DOCUMENT, EDITS, REPORTS

# A ban on editing one of these rules out every edit. A ban that names any other known thing
# limits the edit, unless that is the very thing to be edited.
WHOLE = ("whole", "file", "body", "paper", "prose", "finding", "answer", "reply")


PRONOUNS = ("it", "this", "that", "them", "these", "those", "one")


def _sentences(text):
    """(start, sentence) pairs. A colon ends one too, because what follows it can be the text to work on."""
    start = 0
    for match in re.finditer(r"[。!?\n]+|:(?=\s|[^\x00-\x7f])|(?<!\bfig)(?<!\bvs)(?<!\be\.g)(?<!\bi\.e)(?<!\betc)\.(?=\s|$|[^\x00-\x7f])", text, re.I):
        yield start, text[start:match.end()]
        start = match.end()
    yield start, text[start:]


def _same(one, other):
    """Two names for one thing. "The figure" can be Figure 1, and Figure 2 cannot."""
    return bool(one and other) and (one.startswith(other) or other.startswith(one) or one.endswith(other) or other.endswith(one))


class _Context:
    def __init__(self, clauses, w):
        self.clauses, self.w = clauses, w
        things = [thing for clause in clauses for thing in (*clause.things, *clause.mentions)]
        kinds = {kind for thing in things if thing.owner != "software" for kind in (thing.kind, thing.owner)}
        self.paper = bool(kinds & {"paper", "section", "venue", "reviews"}) or any(thing.rooted for thing in things if "software" not in (thing.kind, thing.owner))
        self.reviews = "reviews" in kinds or "colleague" in kinds and (self.paper or bool(kinds & {"answer", "reply"}))
        self.figures = "figure" in kinds
        self.numbered = any(thing.numbered for thing in things if thing.kind == "figure" and thing.owner != "software")

    def about(self, thing, clause):
        """(what a thing is, whether that is certain). The kinds are DOCUMENT, prose, language, docs, software, session, research or None."""
        kind, owner = thing.kind, thing.owner
        text_only = "text_only" in self.w.verbs.get(clause.verb, ())
        if owner == "software" and thing.loose and self.paper and kind in ("figure", "section"):
            owner = None
        if kind == "paper":
            return "paper", True
        if "software" in (kind, owner):
            return "software", True
        if "docs" in (kind, owner):
            return "docs", True
        if kind == "colleague":
            return ("reviews", True) if self.reviews else (None, True)
        if kind == "answer":
            return ("reply", True) if self.reviews else (None, True)
        if kind == "figure" and owner == "reviews":
            return "reviews", True
        if kind == "figure" or owner == "figure":
            teaser = re.search(r"teaser fig|ティー?ザー図", thing.name)
            if self.numbered or thing.numbered or teaser or owner in ("paper", "section") or self.paper:
                return "figure", True
            return ("figure", False) if text_only and kind == "figure" or re.search("caption|キャプション", thing.name) else (None, True)
        if owner == "reply" or owner == "reviews" and kind in ("listing", "finding", "part"):
            # The English of the rebuttal, a list of the reviewer comments.
            return owner, True
        if kind in ("section", "reply", "reviews", "language", "session"):
            return kind, True
        if kind == "prose" and owner == "paper" and clause.ask == "refine":
            return "prose", True
        if owner in DOCUMENT and (kind not in (None, "finding") or clause.ask in ("write", "change", "review", "report", "propose") and clause.verb != "make" or clause.fault):
            # "The autosave of my draft" is a part of a paper as far as the words go, and nobody can be sure.
            return "section" if owner == "paper" and kind != "finding" else owner, kind is not None or owner != "paper"
        if kind == "research":
            return "research", True
        if kind in ("prose", "passage") or owner == "prose":
            # "The text that answers the reviews" is a reply.
            return "reply" if self.reviews and clause.ask == "write" else "prose", True
        if kind in ("piece", "body"):
            return "section", self.paper or thing.numbered
        if kind == "part":
            # "Run the code of my paper and check the results": a part belongs to what was named last.
            about = self.antecedent(clause)[1]
            return about if about[0] or not self.paper else ("section", True)
        return None, True

    def antecedent(self, clause):
        """What "it", or a verb without an object, acts on: the nearest thing named before it, or else after it."""
        at = self.clauses.index(clause)
        before = [thing for other in self.clauses[:at] for thing in (*other.mentions, *other.things) if other.ask != "work" or thing.kind]
        if not any(thing.name in PRONOUNS for thing in clause.things):
            before += clause.mentions
        after = [thing for other in self.clauses[at + 1:] for thing in (*other.things, *other.mentions)]
        for thing in [*reversed(before), *after]:
            if thing.kind not in ("whole", "file", "finding", "fault", "skill", "venue", "place", None) and (thing.kind != "part" or thing.owner) or thing.kind is None and thing.owner in DOCUMENT and "text_only" in self.w.verbs.get(clause.verb, ()):
                about = self.about(thing, clause)
                if about[0]:
                    return thing, about
        return None, (None, True)


def _asks(clauses, context):
    asks = []
    for clause in clauses:
        if clause.ruled_out or not clause.ask:
            continue
        # "List the problems" is about what was named before.
        things = [thing for thing in clause.things if thing.kind not in ("whole", "file", "skill", "place") and (thing.kind != "finding" or thing.owner)]
        found = [(thing, context.about(thing, clause)) for thing in things]
        if not things:
            found = [context.antecedent(clause)]
        for thing, (about, sure) in found:
            # 査読コメントを整理して and "make a table of the reviewer concerns" sort the comments and change no text.
            lists = context.w.verbs.get(clause.verb, ())
            sorts = about == "reviews" and clause.ask in EDITS and ("report" in lists or not {"change", "refine"} & set(lists) or thing.kind in ("figure", "listing"))
            asks.append({"action": "report" if sorts else clause.ask, "verb": clause.verb, "text_only": "text_only" in context.w.verbs.get(clause.verb, ()), "about": about, "sure": sure, "name": thing.name if thing else "", "place": clause.place, "fluent": clause.fluent, "fault": clause.fault, "skills": sorted(clause.names) if clause.skill else []})
    return asks


def _forbids(clauses, asks, context, w):
    forbids = {"edit": False, "design": False, "reply": False, "skills": []}
    everyone, asked = set(w.skills.values()), {name for clause in clauses if not clause.ruled_out for name in clause.names}
    refused, every = set(), False
    edited = [ask for ask in asks if ask["action"] in EDITS]
    for clause in clauses:
        if not clause.ruled_out:
            findings = clause.ask in REPORTS or not clause.ask and any(thing.kind == "finding" for thing in clause.mentions)
            forbids["edit"] = forbids["edit"] or clause.in_reply or clause.only and findings
            continue
        if clause.names or clause.spared or clause.skill:
            refused |= clause.names
            if clause.spared or clause.skill and clause.others:
                refused |= everyone - clause.spared - asked
            elif clause.skill:
                every = True
            continue
        targets = clause.things
        if clause.words & {"design"}:
            others = [ask for ask in edited if ask["about"] == "figure" and targets and all(target.kind not in ("whole", "file") and not _same(target.name, ask["name"]) for target in targets)]
            forbids["design"] = forbids["design"] or not others
        named = [context.antecedent(clause)[1][0] if target.kind == "whole" and clause.words & {"write", "answer"} else target.kind for target in targets]
        reply = bool({"reply", "answer"} & set(named))
        if (reply and not clause.words & {"edit"} or "answer" in clause.words and not reply) and not any(target.numbered for target in targets):
            forbids["reply"] = True
        elif "edit" in clause.words or clause.words <= {"write"} and any(target.kind in ("whole", "file") for target in targets):
            forbids["edit"] = forbids["edit"] or not clause.limited and (not targets or any(_bans(target, edited, w) for target in targets))
    forbids["skills"] = "all" if every else sorted(refused)
    return forbids


def _bans(target, edited, w):
    """Whether "do not change X" rules out every edit. It limits the edit when X is a part, and is a ban when nobody can tell."""
    if target.other or target.kind == "body" and edited and all(ask["about"] == "figure" for ask in edited):
        return False
    if target.kind in WHOLE or any(target.name.endswith(name) for name in w.negators["files"]) or target.kind is None and target.owner not in (*DOCUMENT, "part"):
        return True
    return any(ask["name"] and _same(target.name, ask["name"]) and len(re.findall("[ の]", target.name)) == len(re.findall("[ の]", ask["name"])) for ask in edited)


def read(request):
    """The reading of a request: `asked` and `limits` split its text, `forbids` says what is ruled out, `asks` lists the verbs."""
    text, w = unicodedata.normalize("NFKC", request), words.load()
    clauses = []
    for start, sentence in _sentences(text):
        clauses += (japanese if re.search("[ぁ-んァ-ヶ一-龠]", sentence) else english).clauses(sentence, start, w)
    clauses = [clause for clause in clauses if clause.ruled_out or clause.ask or clause.mentions or clause.names or clause.in_reply]
    context = _Context(clauses, w)
    asks = _asks(clauses, context)
    asked, limits, end = "", [], 0
    for first, last in sorted(clause.span for clause in clauses if clause.ruled_out):
        asked += text[end:max(first, end)] + " "
        limits.append(text[first:last].strip(" ,、。.;"))
        end = max(end, last)
    forbids = _forbids(clauses, asks, context, w)
    polishing = [clause for clause in clauses if not clause.ruled_out and clause.skill and any(ask["verb"] == clause.verb for ask in asks if ask["action"] in EDITS)]
    named = {name for clause in clauses for name in (clause.spared if clause.ruled_out else clause.names)} & set(w.skills.values())
    return {
        "asked": (asked + text[end:]).strip(), "limits": limits, "forbids": forbids, "asks": asks,
        "names": sorted(named), "polish_with_skill": bool(polishing),
        "languages": sorted({language for clause in clauses if not clause.ruled_out for language in clause.languages}),
        "japanese": bool(re.search("[ぁ-ん]", text)), "paper": context.paper, "reviews": context.reviews, "figures": context.figures,
    }


def restrict(reading, no_edit=False, without=()):
    """Add restrictions that the host saw and the reading missed. Nothing here lifts one."""
    known = words.load().skills.values()
    if unknown := set(without) - set(known):
        raise ValueError(f"Unknown writing skill: {', '.join(sorted(unknown))}. Use one of {', '.join(sorted(known))}")
    forbids = {**reading["forbids"], "edit": reading["forbids"]["edit"] or no_edit}
    if forbids["skills"] != "all":
        forbids["skills"] = sorted({*forbids["skills"], *without})
    return {**reading, "forbids": forbids}
