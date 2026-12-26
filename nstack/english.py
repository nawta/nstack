"""Clauses of an English sentence. The object stands after the verb, and a negator reaches on over its clause."""
import re
from dataclasses import dataclass

from .words import ASKS, DOCUMENT, EDITS, Clause, Thing

PREPOSITIONS = set("of in on at for from to with by about into onto over under through via per as against across between within during like regarding concerning around throughout inside using than based according including toward towards upon".split())
LINKS = set("that which who whose where when while if whether because since before after until unless how why what so once although though".split())
AUXILIARIES = set("is are was were be been am has have had does did can could will would should must may might need needs cannot can't isn't aren't doesn't didn't won't don't".split())
PRONOUNS = set("i you we he she they".split())
DETERMINERS = set("the a an my our your their his her its this that these those any some all each every no both either another one two three few several whole entire full".split())
# What can stand before the verb of a request.
LEADS = set("please pls plz kindly otherwise also then now first firstly second secondly next finally lastly so ok okay hi hello hey and or but again maybe perhaps instead thanks you to for let let's lets us me go ahead just only simply".split())
WISHES = set("can could would will shall should must may might want need like love hope wish have has going trying looking able mind feel free i'd we'd appreciate".split())
SUBJECTS = set("i we i'd we'd i'm we're i'll we'll i've we've he she they it there".split())
# What can stand after a noun phrase and is no part of it.
AFTERWORDS = set("below above attached here again today tonight tomorrow now overnight please pls plz instead too also together yet soon asap itself themselves first once twice well further ourselves yourself anyway thanks up down out off back right there".split())
QUESTIONS = set("is are was were does did has what which how why where when who whose".split())
TOPICS = {"on", "about", "regarding", "concerning"}
OWNERS = {"of", "in", "into", "to", "for", "from", "within", "throughout", "across", "inside", "at", "around"}
TOOLS = {"with", "using", "via", "through", "by"}
SKILL = {"skill", "skills"}
PEOPLE = {"i", "we", "i'll", "we'll", "me", "myself", "ourselves", "nobody"}
PERMITS = {"fine", "ok", "okay", "free", "welcome", "can", "may", "allowed"}
STAYS = set("stay stays remain remains look keep leave".split())
KEEPERS = {"keep", "keeping", "leave", "leaving", "left", "with", "treat"}
# "I do not know how to edit this" says something about the writer.
STATES = set("know think believe understand see feel care worry mind remember get have".split())


@dataclass
class Token:
    word: str
    start: int
    end: int
    skill: str | None = None


@dataclass
class Phrase:
    """A noun phrase after `label`. `aside` marks everything after a link word or after "to" with a verb, `joined` a phrase after "and"."""
    label: str
    tokens: list
    aside: bool = False
    joined: bool = False


def _texts(tokens):
    return [token.word for token in tokens]


def _tokens(sentence, start, w):
    found, at = [], 0
    for name in [*w.skill.finditer(sentence), None]:
        for match in re.finditer(r"[A-Za-z0-9.][\w'./+#-]*[\w#]|[A-Za-z0-9]|[^\w\s]", sentence[at:name.start() if name else len(sentence)]):
            word, first, end = match[0].lower(), start + at + match.start(), start + at + match.end()
            if word.endswith("'s") and word != "let's":
                found += [Token(word[:-2], first, end - 2), Token("'s", end - 2, end)]
            elif word not in "\"'`“”‘*_":
                found.append(Token(word, first, end))
        if name:
            found.append(Token("skill", start + name.start(), start + name.end(), w.named(name[0])))
            at = name.end()
    return found


def _find(tokens, phrases, start=0):
    """Where the first of these phrases stands, as (index, end). The longest phrase at that place counts."""
    for i in range(start, len(tokens)):
        for size in range(min(5, len(tokens) - i), 0, -1):
            if " ".join(_texts(tokens[i:i + size])) in phrases:
                return i, i + size
    return None


def _negator(tokens, w, start=0):
    """The next negator that governs what follows it, as (index, end), without the phrases that only look like one."""
    kinds = ("order", "modal", "past", "inline", "distance", "noun", "not", "whole")
    while found := _find(tokens, set().union(*(w.negators[kind] for kind in (*kinds, "not_one"))), start):
        if " ".join(_texts(tokens[slice(*found)])) not in w.negators["not_one"]:
            return found
        start = found[1]
    return None


def _verb(tokens, w):
    return w.verb(_texts(tokens[:4]))


def _adverb(word, w):
    return word.endswith("ly") and not w.verb([word])[0]


def _after_leads(tokens, w):
    for i, token in enumerate(tokens):
        if token.word not in LEADS and not _adverb(token.word, w) or _verb(tokens[i:], w)[3] > 1:
            return tokens[i:]
    return []


def _starts_clause(tokens, w):
    """True for a verb in its base form with something to act on, for a subject and for a negator."""
    tokens = _after_leads(tokens, w)
    if not tokens:
        return False
    lists, _, ending, size = _verb(tokens, w)
    if lists and not ending and not tokens[0].skill:
        return len(tokens) > size and tokens[size].word not in {"of", "and", "or", ",", "'s", "&", *AUXILIARIES}
    return tokens[0].word in SUBJECTS or (_negator(tokens, w) or (1,))[0] == 0 and tokens[0].word != "nor"


def _states(tokens, w):
    """True for "we cut the latency": a subject, no wish, and then the verb."""
    texts = _texts(tokens)
    return bool(texts) and texts[0] in SUBJECTS and not set(texts[:3]) & WISHES and texts[0] not in WISHES


def _segments(tokens, w):
    """Cut a sentence into clauses at punctuation, at "but", and at a comma or "and" before a new verb."""
    segments, current = [], []

    def cut(*first, joined=False):
        nonlocal current
        # "We cut the latency and speed up the loop" states both.
        subject = current[:1] if joined and _states(current, w) else []
        segments.append(current)
        current = [*subject, *first]

    for i, token in enumerate(tokens):
        word, rest = token.word, tokens[i + 1:]
        negator = _negator(current, w)
        if word == "but" and current and rest and (current[-1].word in ("anything", "nothing", "everything", "any") or negator and (rest[0].skill or _texts(rest[:2])[-1] == "skill")):
            # "Anything but yomiyasu" names an exception.
            current.append(token)
        elif word in (";", ":", "(", ")", "[", "]", "—", "–", "-", "but", "however", "whereas", "yet"):
            cut()
        elif word in ("keeping", "leaving"):
            cut(token)
        elif word in (",", "and", "&", "or", "then", "plus"):
            following = _after_leads(rest, w)
            starts = _starts_clause(rest, w)
            narrows = bool(rest) and bool(w.negators["only"] & set(_texts(rest[:4])))
            # "Do not edit, rewrite or save it" shares its object, so the clause goes on until the verb has one.
            shares = negator and not _phrases(current[negator[1] + 1:], w) and not (following and {"review", "report"} & set(_verb(following, w)[0]))
            if word == "or" and negator or shares and not narrows or not starts and not (narrows and word == ","):
                current.append(token)
            else:
                cut(joined=word == "and")
        else:
            current.append(token)
    cut()
    return [segment for segment in segments if segment]


def _phrases(tokens, w):
    """The noun phrases of a clause, each with the word that introduces it."""
    phrases, label, aside, joined, current = [], "", False, False, []

    def push(new, join=False):
        nonlocal label, joined, current
        if current:
            phrases.append(Phrase(label, current, aside, joined))
        label, joined, current = new, join, []

    for i, token in enumerate(tokens):
        word, after = token.word, tokens[i + 1].word if i + 1 < len(tokens) else ""
        named = any(other.word not in DETERMINERS for other in current)
        if word == "to" and after not in DETERMINERS and _verb(tokens[i + 1:], w)[0] and not (i and "edit" in w.verb([tokens[i - 1].word])[0]):
            push("to do")
            aside = True
        elif word in PREPOSITIONS:
            push(word)
        elif word in LINKS and (word != "that" or named or not after or after in DETERMINERS | PRONOUNS) or word in AUXILIARIES | PRONOUNS:
            push("link")
            aside = True
        elif word in ("and", "or", "&", ",", "plus"):
            push(label, join=True)
        elif word in DETERMINERS and named and word != "one":
            push("")
            current.append(token)
        elif re.fullmatch(r"[^\w']+", word):
            push("link")
        else:
            current.append(token)
    push("")
    return phrases


def _kind(texts, w):
    """(kind of the last noun, kind of the nearest noun before it, whether a number follows it)."""
    numbered = False
    while len(texts) > 1 and re.fullmatch(r"#?\d+[a-z]?|#|[ivx]+|one|two|three|four|five", texts[-1]):
        texts, numbered = texts[:-1], True
    if not texts:
        return None, None, numbered
    if re.fullmatch(r"r\d+", texts[-1]):
        return "reviews", None, True
    if re.search(r"[a-z_]\.\w+$|^\.\w+$", texts[-1]):
        return "file" if re.search(r"\.(tex|md|txt|docx?|pdf|bib|rst)$", texts[-1]) else "software", None, numbered
    kind, size = w.noun(texts)
    near = next((found for end in range(len(texts) - size, 0, -1) if (found := w.noun(texts[:end])[0]) in (*DOCUMENT, "piece", "part", "software", "docs", "prose")), None)
    if texts[-1] in ("draft", "version", "part", "submission"):
        return near if near and near != "software" else {"draft": "paper", "submission": "submission"}.get(texts[-1], "whole"), None, numbered
    if texts[-1] in ("section", "chapter", "list") and near in ("piece", "part"):
        return "section" if texts[-1] != "list" else near, None, numbered
    if near == "software" and kind == "file":
        return "software", None, numbered
    if near == "reviews" and kind == "finding":
        return "reviews", None, numbered
    if kind is None and any(text in ("english", "japanese") for text in texts[:-1]):
        # "This Japanese announcement": what is in a language is a text.
        return "prose", None, numbered
    # The last noun is the head, so "the paper upload" and "the abstract factory" are no documents.
    return kind, near if near in (*DOCUMENT, "software", "docs") and kind not in (None, "paper", "reviews") else None, numbered


def _thing(tokens, w):
    texts = _texts(tokens)
    if tokens[-1].skill or set(texts) & SKILL and texts[-1] in SKILL | AFTERWORDS | w.negators["other"]:
        return Thing("skill", next((token.skill for token in tokens if token.skill), ""))
    mine, other = bool({"my", "our"} & set(texts)), bool(w.negators["other"] & set(texts))
    while len(texts) > 1 and texts[0] in DETERMINERS:
        texts = texts[1:]
    for k in range(1, len(texts) - 1):
        # "The code generating Figure 1" is code: what follows the participle is not the head.
        if texts[k].endswith("ing") and (texts[k + 1] in DETERMINERS or _kind(texts[k + 1:], w)[0] in DOCUMENT):
            texts = texts[:k]
            break
    while len(texts) > 1 and (texts[-1] in AFTERWORDS or texts[-1].endswith(("ly", "ed")) and not w.noun(texts)[0]):
        texts = texts[:-1]
    owner = None
    if "'s" in texts:
        cut = len(texts) - texts[::-1].index("'s")
        owner, texts = _kind(texts[:cut - 1], w)[0], texts[cut:] or texts[:cut - 1]
    kind, near, numbered = _kind(texts, w)
    if kind == "submission":
        kind = "paper" if mine else None
    if owner == "reviews" and kind in ("finding", "part", None):
        kind, owner = "reviews", None
    if kind == "reviews" and tokens[0].word in ("a", "an"):
        # "As a reviewer would": nobody has reviewed anything yet.
        kind = None
    if owner == "paper" and texts[-1] in ("results", "performance", "accuracy"):
        kind, owner = None, None
    return Thing(kind, " ".join(texts), owner or near, owner is None and near is not None, numbered, mine=mine, other=other)


def _objects(phrases, w):
    """What the verb acts on: the first noun phrase, the ones joined to it, and what they are a part of."""
    if not phrases:
        return []
    count = next((i for i, phrase in enumerate(phrases) if i and not phrase.joined), len(phrases))
    things = [_thing(phrase.tokens, w) for phrase in phrases[:count]]
    if things[0].kind == "whole" and things[0].name not in ("it", "one") and phrases[count:] and phrases[count].label in ("of", "for"):
        # "A shorter version of my abstract" is about the abstract.
        return _objects(phrases[count:], w)
    for phrase in phrases[count:]:
        if phrase.aside or phrase.label not in OWNERS | TOPICS | {""}:
            break
        part = _thing(phrase.tokens, w)
        kind = part.owner if part.owner and (part.kind in ("piece", "part", "finding", "language", "passage", None) or part.owner == "software" and part.kind != "paper") else part.kind
        if kind not in (*DOCUMENT, "software", "docs", "prose", "venue") or kind == "software" and (phrase.label == "from" or re.fullmatch(r"\d+|one|two|three|half", phrase.tokens[0].word)):
            continue
        for thing in things:
            # "Comments on the PR" are about the PR. "A paragraph on databases" has a topic.
            relates = phrase.label in OWNERS or phrase.label in TOPICS and thing.kind in ("reviews", "finding", "answer", "figure", "part", None) and (kind != "software" or phrase.tokens[0].word in DETERMINERS or thing.kind == "reviews")
            relates = relates and not (thing.kind is None and phrase.label in ("for", "from") or thing.kind in ("prose", "reply", "answer") and kind == "software" and phrase.label in ("for", "to"))
            settled = thing.owner and not thing.loose and not (
                thing.owner == "software" and kind in ("paper", "section") and thing.kind in ("figure", "section", "piece", "part")
                or thing.owner == "reviews" and kind == "software" and phrase.label == "in")
            thing.rooted = thing.rooted or part.kind == "paper"
            if relates and not settled:
                thing.owner, thing.loose, thing.numbered = kind, False, thing.numbered or part.numbered
                if phrase.label in ("to", "into") and kind == "paper":
                    thing.kind = thing.kind or "part"
    return things


def _mentions(phrases, w):
    """Everything that a clause names, without the topic of a paper: "my paper on code review"."""
    found, topic = [], False
    for phrase in phrases:
        topic = phrase.label in TOPICS and bool(found) and found[-1].kind in ("paper", "section", "figure") or topic and phrase.label in ("of", "in", "for", "from", "")
        if not topic:
            found.append(_thing(_subject(phrase, w).tokens, w))
    return found


def _noun_action(phrase, w):
    """The verb that a noun stands for: a review, some edits, feedback, a second look."""
    kind = _thing(phrase.tokens, w).kind
    lists = ["review"] if kind == "session" else w.verb([phrase.tokens[-1].word])[0] if kind in ("finding", "reviews", None) else []
    return next((name for name in ("change", "polish", "review") if name in lists), None)


def _clause(tokens, questioned, w):
    """One clause that rules nothing out."""
    if (opener := _find(tokens, w.negators["not_one"])) and opener[0] == 0 and opener[1] < len(tokens):
        # "Don't forget to", "why don't you".
        tokens, questioned = tokens[opener[1]:], False
    clause = Clause((tokens[0].start, tokens[-1].end), names={token.skill for token in tokens if token.skill})
    texts = _texts(tokens)
    clause.fluent = bool(w.fluency & set(texts))
    clause.only = bool(w.negators["only"] & set(texts))
    clause.fault = any(w.noun([text])[0] in ("finding", "fault") or "change" in w.verb([text])[0] or text in ("whether", "if") for text in texts)
    i, wished, subject = 0, False, None
    while i < len(texts) and _verb(tokens[i:], w)[3] < 2 and (texts[i] in LEADS | WISHES | SUBJECTS | {"help"} or _adverb(texts[i], w)):
        # "I will do the edits" is a plan of the user and no request.
        wished = wished or texts[i] in WISHES - ({"will", "shall"} if subject else set()) or texts[i] == "help"
        subject = texts[i] if texts[i] in SUBJECTS else subject
        i += 1
    for k in range(i, len(texts) - 2):
        # "My advisor wants me to shorten it", "it would help if you could shorten it".
        if not _verb(tokens[i:], w)[0] and texts[k] in ("me", "us", "you", "someone", "somebody") and texts[k + 1] in WISHES | {"to"} and _verb(tokens[k + 2:], w)[0]:
            i, wished = k + 2, True
            break
    asks_you = len(texts) > 1 and texts[1] in ("you", "we", "someone", "anyone")
    if texts[0] in QUESTIONS or questioned and not asks_you and (texts[0] in WISHES or i < len(texts) and texts[i] in ("do", "have", "any", "anything")):
        return _question(clause, tokens, w)
    if not subject and (need := _find(tokens, {"need", "needs", "requires"}, i)) and need[0] > i and not _verb(tokens[i:], w)[0]:
        # "Our paper needs a figure", "my abstract needs to be shorter".
        lacks = _objects(_phrases([token for token in tokens[need[1]:] if token.word not in ("to", "be")], w), w)
        clause.mentions = _mentions(_phrases(tokens, w), w)
        clause.ask, clause.things = "propose", lacks if lacks and lacks[0].kind not in (None, "fault") else _objects(_phrases(tokens[i:need[0]], w), w)
        return clause
    lists, base, ending, size = _verb(tokens[i:], w)
    if tokens[i:] and tokens[i].skill or subject and not wished or ending and not (wished and ending == "ing"):
        lists, size = [], 0
    body = tokens[i + size:]
    while body and body[0].word in ("me", "us", "up", "out", "down", "off"):
        body = body[1:]
    phrases = _phrases(body, w)
    clause.mentions = _mentions(phrases, w)
    if lists:
        _ask(clause, lists, base, body, w)
    elif phrases and (wished or not subject):
        # No verb: "Feedback on my abstract, please", or a statement.
        head = _thing(phrases[0].tokens, w)
        verb_like = len(phrases) > 1 and not phrases[1].label
        if (action := _noun_action(phrases[0], w)) and not verb_like:
            clause.ask, clause.things = action, [head] if head.kind == "session" else _objects(phrases[1:], w)
        elif wished and (done := next((found for phrase in phrases if phrase.tokens[-1] is not body[0] and (found := w.verb([phrase.tokens[-1].word]))[2] == "ed"), None)):
            # "I need the introduction revised."
            clause.verb = done[1]
            clause.ask, clause.things = next((name for name in ASKS if name in done[0]), "work"), _objects(phrases, w)
        elif wished:
            # "Help me with my introduction", "I need a title for my paper": a wish gives no permission to edit.
            clause.ask, clause.things = "propose", _objects(phrases, w)
        elif head.kind == "reply" and not any(phrase.aside for phrase in phrases):
            clause.ask, clause.things = "write", [head]
    _name_languages(clause, tokens, w)
    clause.in_reply = _in_reply(clause, tokens, i, w)
    return clause


def _in_reply(clause, tokens, i, w):
    """True for "rewrite it in the chat", "print it here" and "show me the new version": the result is a text, and no file changes."""
    texts, phrases = _texts(tokens), _phrases(tokens, w)
    lists = _verb(tokens[i:], w)[0]
    for phrase in phrases:
        goal = _thing(phrase.tokens, w)
        # "Readable on screen" says how something looks, and "print it on the screen" where it goes.
        if phrase.label in ("in", "into", "to", "as") and goal.name in w.places or phrase.label == "on" and goal.name == "screen" and "hand" in lists or phrase.tokens[0].word == "your" and phrase.label == "in" and goal.kind == "answer":
            return True
    ends = {text for text, after in zip(texts, [*texts[1:], ","]) if after in (",", ".", "!", "and", "instead")}
    if {"text_only", "write", "hand"} & set(lists) and {"here", "below"} & ends:
        return True
    given = clause.things[0] if clause.things else Thing("whole")
    if "answer" in lists and any(phrase.label == "with" for phrase in phrases) and given.kind not in DOCUMENT:
        # "Answer with the text only."
        return True
    if "hand" not in lists:
        return False
    return "out" in ends or bool({"me", "us"} & set(texts[i:])) and (given.kind in ("whole", "paper", "section", "piece", "passage", "prose") or "version" in given.name)


def _ask(clause, lists, base, body, w):
    """Fill in what a verb asks for and what it acts on."""
    phrases = _phrases(body, w)
    clause.verb = base
    clause.skill = clause.skill or any(phrase.label in TOOLS and not phrase.aside and (SKILL & set(_texts(phrase.tokens)) or any(token.skill for token in phrase.tokens)) for phrase in phrases)
    if len(phrases) > 1 and phrases[1].label == "of" and set(_texts(phrases[1].tokens)) & SKILL:
        # "One of your skills" is a skill.
        phrases = phrases[1:]
    first = _thing(phrases[0].tokens, w) if phrases else Thing(None)
    if "use" in lists:
        for k, token in enumerate(body):
            # "Use a skill to polish this": the verb after "to" is the request.
            if token.word == "to" and _verb(body[k + 1:], w)[0]:
                clause.skill = first.kind == "skill"
                inner = _verb(body[k + 1:], w)
                return _ask(clause, inner[0], inner[1], body[k + 1 + inner[3]:], w)
    if "use" in lists and first.kind == "skill":
        clause.skill = True
        clause.ask = "polish"
        clause.things = [_thing(phrase.tokens, w) for phrase in phrases[1:] if phrase.label in OWNERS | TOPICS][:1]
        return None
    if "light" in lists or base in ("write", "leave"):
        for phrase in [phrase for phrase in phrases if not phrase.label][:2]:
            if action := _noun_action(phrase, w):
                session = _thing(phrase.tokens, w)
                clause.ask, clause.things = action, [session] if session.kind == "session" else _objects([other for other in phrases if other is not phrase], w)
                return None
    if base in ("give", "get", "provide", "offer"):
        # "Give me a caption" asks for words, and "give Figure 2 a caption" asks for a change to the figure.
        lists = ["change"] if first.kind in DOCUMENT and len(phrases) > 1 and not phrases[1].label else ["propose"]
    clause.ask = next((name for name in ASKS if name in lists), "work")
    if base == "turn":
        if first.kind == "reviews":
            # "Turn the reviewer comments into a checklist" sorts them.
            clause.ask = "report"
        else:
            phrases = [phrase for phrase in phrases if phrase.label == "into"] or phrases
    elif base == "make":
        phrases = [Phrase(phrase.label, _before_adjective(phrase.tokens, w), phrase.aside) for phrase in phrases]
    elif base in ("read through", "read over") and not first.mine:
        clause.ask = "work"
    if clause.ask in ("report", "tell", "review") and phrases and phrases[0].aside:
        # "Tell me how to fix Figure 2", "check whether the tables are readable".
        clause.things = _known(phrases, w)[:1]
    else:
        clause.things = _objects(phrases, w)
    clause.place = next((kind for phrase in phrases[1:] if phrase.label in ("in", "into") and (kind := _thing(phrase.tokens, w).kind) in ("paper", "section")), None)
    return None


def _subject(phrase, w, question=False):
    """The noun phrase without what follows it: "the figures" in "the figures match", "Figure 2" in "Figure 2 legible".

    A number ends a noun phrase. In a question or a statement the verb has more words after it, as in "does my
    rebuttal answer it", unless all of them name software.
    """
    texts = _texts(phrase.tokens)
    if question and (size := next((i for i in range(len(texts), 0, -1) if _kind(texts[:i], w)[0] == "software"), 0)):
        return Phrase(phrase.label, phrase.tokens[:size], phrase.aside)

    def ends(i):
        noun, verb = w.noun([texts[i]])[0], w.verb([texts[i]])[0]
        return noun == "fault" or not noun and texts[i - 1].isdigit() and texts[i] != "'s" or verb and (question or i + 1 == len(texts) and not w.noun(texts)[0])

    end = next((i for i in range(1, len(texts)) if _kind(texts[:i], w)[0] and ends(i)), len(texts))
    return Phrase(phrase.label, phrase.tokens[:end], phrase.aside)


def _known(phrases, w):
    phrases = [_subject(phrase, w) for phrase in phrases]
    things = [thing for i in range(len(phrases)) for thing in _objects(phrases[i:], w)[:1]]
    return [thing for thing in things if thing.kind in (*DOCUMENT, "answer", "software", "docs", "prose") or thing.owner]


def _question(clause, tokens, w):
    """A question asks for an answer, so the most that it asks for is a check."""
    texts = _texts(tokens)
    phrases = _phrases([token for token in tokens if token.word not in ("do", "not", "there")], w)
    if texts[0] in {"does", "did", "do", *WISHES}:
        phrases = [_subject(phrase, w, question=True) for phrase in phrases[:1]] + phrases[1:]
    clause.mentions = _mentions(phrases, w)
    known = _known([Phrase(phrase.label, phrase.tokens) for phrase in phrases], w)
    yes_or_no = texts[0] not in LINKS and texts[0] not in ("who", "whose")
    literature = yes_or_no and texts[0] in ("does", "did", "do", "has") and known and known[0].kind == "paper" and not known[0].mine
    if known and (yes_or_no or clause.fault) and not literature:
        clause.ask, clause.things = "review", known[:1]
    return clause


def _before_adjective(tokens, w):
    """The noun phrase of "make the introduction shorter" without the adjective."""
    for i, token in enumerate(tokens[1:], 1):
        if token.word in ("more", "less", "sound", "read", "look", "feel", "flow", "fit", "work", "clear", "worse") and not w.noun(_texts(tokens[:i + 1]))[0] or w.noun([token.word])[0] == "fault" or re.search(r"(?:er|ible|able|ive)$", token.word) and not w.noun([token.word])[0]:
            return tokens[:i]
    return tokens


def _name_languages(clause, tokens, w):
    """Languages of the text. "Explain it in English" and "with comments in English" name the answer."""
    texts = _texts(tokens)
    for k, text in enumerate(texts):
        if text in ("english", "japanese"):
            before = texts[:k - 1]
            answer = k and texts[k - 1] in ("in", "into") and (clause.ask not in EDITS or w.noun(before)[0] in ("finding", "answer"))
            if not answer:
                clause.languages.add(text)


# ---- What a clause rules out ------------------------------------------------

def _split(tokens, questioned, w):
    """The clauses of one segment: a negator can stand in the middle of it."""
    if found := _find(tokens, w.negators["after"]):
        return [_ban(tokens, tokens, w)]
    found = _find(tokens, w.negators["unchanged"])
    if found and not questioned and (tokens[found[0]].word != "the" or STAYS & set(_texts(tokens))):
        opener = next((i for i in range(found[0], -1, -1) if tokens[i].word in KEEPERS), 0)
        if tokens[found[0]].word != "alone" or tokens[opener].word.startswith("lea"):
            before = _after_leads(tokens[:opener], w)
            ban = _ban(tokens[opener:], tokens[opener + (tokens[opener].word in KEEPERS):found[0]], w)
            ban.words.add("edit")
            return [*([_clause(before, questioned, w)] if before else []), ban]
    if (found := _find(tokens, {"before", "until"})) and not _negator(tokens[:found[0]], w) and any("wait" in w.verb([token.word])[0] for token in tokens[:found[0]]) and any("edit" in w.verb([token.word])[0] for token in tokens[found[1]:]):
        # "Ask me before changing a file": an edit that waits for the user is not allowed yet.
        return [_ban(tokens, tokens[found[1]:], w)]
    start = 0
    while found := _negator(tokens, w, start):
        i, start = found
        kept = _reach(tokens, i, start, w)
        if kept is not None:
            before = _after_leads(tokens[:kept], w)
            ban = _ban(tokens[kept:], tokens[kept:i] + tokens[start:], w)
            if " ".join(_texts(tokens[i:start])) in w.negators["distance"]:
                ban.words.add("edit")
            if "wait" in _verb(tokens[start:], w)[0] and "edit" not in _verb(tokens[start:], w)[0]:
                # "No need to ask before you change a file" is a permission.
                return [_clause(tokens[:kept], questioned, w)] if before else []
            return [*([_clause(tokens[:kept], questioned, w)] if before else []), ban]
    if found := _find(tokens, {f"{noun} {word}" for noun in ("anything", "skill", "skills") for word in w.negators["except"]}):
        # "With anything but yomiyasu" refuses yomiyasu.
        return [_clause(tokens[:found[0]], questioned, w), _ban(tokens[found[0]:], tokens[found[1]:], w)] if found[0] else [_ban(tokens, tokens[found[1]:], w)]
    clause = _clause(tokens, questioned, w)
    return [_ban(tokens, tokens, w, stated=True)] if not clause.ask and not questioned and _restricts(tokens, clause, w) else [clause]


def _restricts(tokens, clause, w):
    """True for a statement about the files or the edits that is no fact about them: "the files are frozen", "I'll apply the edits".

    A path, a place, a fault, a finished action or another known thing makes it a fact, and "fine" or "may" a permission.
    """
    texts = _texts(tokens)
    things = [thing for thing in clause.mentions if thing.kind and thing.name not in PRONOUNS | {"it", "this", "that"}]
    files = [thing for thing in things if thing.kind == "file"]
    if _negator(tokens, w) or PERMITS & set(texts):
        return False
    if any("edit" in w.verb([text])[0] and w.verb([text])[2] != "ed" for text in texts):
        return bool(files) and not any(w.noun([text])[0] == "fault" for text in texts) or bool(PEOPLE & set(texts))
    done = any(w.verb([text])[2] == "ed" for text in texts)
    return bool(files) and len(things) == 1 and not clause.fault and not done and not set(texts) & {"in", "at", "under", "below", "here", "attached"} and not any(re.search(r"[/.]\w", text) for text in texts)


def _reach(tokens, i, end, w):
    """Where the clause of the negator at i begins, or None when it states a fact and rules nothing out."""
    word, rest = " ".join(_texts(tokens[i:end])), tokens[end:]
    kind = next(name for name, words in w.negators.items() if word in words)

    def acts(part, *names):
        return any(name in w.verb([token.word])[0] for token in part for name in names)

    if kind == "whole":
        return 0 if acts(tokens, "edit") else None
    if not rest:
        return None
    before, last = tokens[:i], tokens[i - 1].word if i else ""
    if kind == "order":
        subject = [token for token in before if token.word not in LEADS | SUBJECTS]
        return None if subject or rest[0].word in STATES else 0
    if kind == "modal":
        subject = [token for token in before if token.word not in LEADS]
        return None if last in ("i", "we") or subject and last != "you" and not acts(rest, "edit", "use") else 0
    if kind == "past":
        return 0 if {"rather", "prefer", "better"} & set(_texts(before)) else None
    if kind in ("inline", "distance"):
        return i
    if kind == "not" and acts(before, "edit") and (_verb(_after_leads(before, w), w)[0] == [] or _verb(_after_leads(before, w), w)[2]):
        # "Changes to the file are not welcome."
        return 0
    # "No" and "not" rule out what they stand before when it is a known thing or a known verb.
    noun = _phrases(rest, w)[:1]
    known = _verb(rest, w)[0] or noun and (_thing(noun[0].tokens, w).kind or acts(noun[0].tokens[-1:], "edit"))
    if kind == "noun":
        return i if known and (last not in AUXILIARIES | {"there"} or acts(rest[:1], "edit")) else None
    return i if last not in AUXILIARIES | {"'s", "do"} and (known or rest[0].word in PREPOSITIONS) else None


def _ban(tokens, governed, w, stated=False):
    """The clause that a negator governs, with the things that it protects. A statement protects everything."""
    clause = Clause((tokens[0].start, tokens[-1].end), ruled_out=True)
    if stated:
        clause.words = {"edit"}
        return clause
    texts = _texts(governed)
    exception = _find(governed, w.negators["except"])
    spared = governed[exception[1]:] if exception else []
    main = governed[:exception[0]] if exception else governed
    clause.names = {token.skill for token in main if token.skill}
    clause.spared = {token.skill for token in spared if token.skill}
    clause.limited = bool(spared) and not clause.spared or bool(w.negators["degree"] & set(texts))
    clause.words = {name for i in range(len(main)) for name in w.verb([main[i].word])[0]}
    of_edit = True
    main = _after_leads(main, w)
    lists, _, ending, size = _verb(main, w)
    for phrase in _phrases(main[size if lists and ending in ("", "ing") else 0:], w):
        if len(phrase.tokens) == 1 and _verb(phrase.tokens, w)[2] == "ing":
            # "Without writing to a file."
            continue
        nouns = [token for token in phrase.tokens if not (token.word in ("want", "need", "make", "making", "any", "please", "be") or token.word not in DETERMINERS and w.verb([token.word])[0] and w.noun([token.word])[0] in (None, "language"))]
        clause.skill = clause.skill or bool(SKILL & set(_texts(phrase.tokens))) and not any(token.skill for token in phrase.tokens)
        if not nouns or all(token.word in DETERMINERS - {"this", "that", "these", "those", "one"} for token in nouns):
            of_edit = True
            continue
        thing = _thing(nouns, w)
        if clause.things and not of_edit and phrase.label in OWNERS:
            held = clause.things[-1]
            if held.kind == "whole" and thing.kind not in ("whole", "file", "paper", None):
                clause.things[-1] = thing
            else:
                held.owner = held.owner or ("part" if thing.kind == "piece" else thing.kind)
        elif phrase.label not in ("link", "to do", "by") or not clause.things:
            clause.things.append(thing)
        of_edit = False
    clause.others = any(thing.other for thing in clause.things)
    return clause


def clauses(sentence, start, w):
    questioned = sentence.rstrip().endswith("?")
    return [clause for tokens in _segments(_tokens(sentence, start, w), w) for clause in _split(tokens, questioned, w)]
