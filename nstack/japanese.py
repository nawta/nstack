"""Clauses of a Japanese sentence. The object stands before the verb, and a negator reaches back over its clause."""
import functools
import re
from dataclasses import dataclass

from .words import ASKS, DOCUMENT, EDITS, REPORTS, Clause, Thing

# A longer particle stands before the shorter one that it starts with.
PARTICLES = ("については", "について", "としては", "として", "からの", "への", "との", "での", "から", "まで", "より", "では", "には", "にも", "とは", "とも", "など", "だけ", "のみ", "を", "が", "は", "も", "に", "で", "と", "へ", "や", "の", "か", "な")
JOINS = ("の", "への", "との", "での", "からの", "な")
TE = r"(?:て|で)(?!い[るたなま]|[るん]|た(?!い)|ます|ある|あり|あっ|は|も(?!ら)|し[またょ]|す|き|いい|よい|かま|構)"
ASKING = re.compile(rf"[^てで]{{0,3}}{TE}|[^てで]{{0,3}}(?:たい|なさい|よう|ろ(?![ぁ-ん])|せよ|(?:だけ|のみ|ところまで)(?:に|で|$))|でき(?:ます|る|ない)")
# A draft of nothing in particular.
DRAFTS = {"ドラフト": "paper", "草稿": "paper", "初稿": "paper", "下書き": "prose"}
# 短くして, 自然にして: an adjective or a noun with する asks for a change.
CHANGING = re.compile(rf"[^くてで]{{0,4}}く(?:[しな]{TE}|し(?:たい|ろ)|する)|[^にてで]{{0,3}}に(?:し{TE}|したい|しろ|する)")
# 推敲をして, コメントをください: the noun is the verb.
WISH = re.compile("[をが](?:くださ|ちょうだい|ほし|もら|いただ)")
LIGHT = re.compile(rf"(?:だけ|のみ)?[をが]?(?:だけ|のみ)?(?:し(?:{TE}|たい)|や[っり]|くださ|ほし|もら|いただ|ちょうだい|よろしく)")
FINAL = re.compile(r"(?:す(?:る|べき)|[うくすつぬむるぐぶ]|ます)(?:こと|ように)?(?:か|ね|よ)?")


@dataclass
class Mark:
    """A word with the kana that follow it. `sign` names what is not a word."""
    text: str
    start: int
    end: int
    kind: str | None = None
    verbs: tuple = ()
    skill: str | None = None
    sign: str = ""
    after: str = ""


@dataclass
class Unit:
    """Nouns written together, such as 論文タイトル, and the particle after them."""
    marks: list
    particle: str = ""

    @property
    def text(self):
        return "".join(mark.text for mark in self.marks)


@functools.lru_cache(maxsize=4)
def _pattern(w):
    def any_of(items):
        return "|".join(re.escape(item) for item in sorted(items, key=len, reverse=True))

    lexicon = {*w.nouns, *w.verbs, *w.negators["except"], *w.negators["other"], *w.negators["degree"], *w.fluency, *w.places}
    kana = {word for word in lexicon if "ぁ" <= word[0] <= "ん"}
    return re.compile(
        rf"(?P<skill>[「『(\[\"'`]*{w.skill.pattern}[」』)\]\"'`]*)|(?P<not_one>{any_of(word for word in w.negators['not_one'] if not word.isascii())})"
        # A bare ない, なし, ず or な rules something out only at the end of a clause.
        rf"|(?P<negator>{any_of(w.negators['japanese'] | w.negators['japanese_unchanged'])}|ng(?![a-z])|ず(?![ぁ-ん])|(?:{any_of(w.negators['japanese_final'])})(?=です|でね?$|で[、。]|よ|ね|[。、!?\s]|$)|(?<=[るすくうむぐつぶ])な(?=よ|[。、!?\s]|$))"
        rf"|(?P<word>{any_of(word for word in lexicon - kana if not word.isascii())}|(?:(?<![ぁ-ん])|(?<=[をがはにもでの]))(?:{any_of(kana)}))"
        rf"|(?P<ascii>(?:{any_of(word for word in lexicon if word.isascii())})s?(?![a-z0-9_.])|[a-z0-9_.][\w./#+-]*)"
        rf"|(?P<other>[ァ-ヶー]+|[一-龠々])|(?P<kana>[ぁ-んー])|(?P<comma>[、,・])|(?P<sign>\S)", re.I | re.A)


def _marks(sentence, start, w):
    marks = []
    for match in _pattern(w).finditer(sentence):
        text, group = match[0].lower(), match.lastgroup
        where = start + match.start(), start + match.end()
        if group == "kana":
            if not marks or marks[-1].sign in ("comma", "sign") or marks[-1].end != where[0]:
                marks.append(Mark("", *where, sign="kana"))
            marks[-1].after += text
            marks[-1].end = where[1]
        elif group == "skill":
            marks.append(Mark("skill", *where, "skill", skill=w.named(text)))
        elif group in ("word", "ascii", "other"):
            kind = w.noun([text])[0] if text.isascii() else w.nouns.get(text)
            verbs = w.verb([text])[0] if text.isascii() else w.verbs.get(text, [])
            if re.fullmatch(r"r\d", text):
                kind = "reviews"
            elif re.search(r"\.(tex|md|txt|docx?|pdf|bib)$", text):
                kind = "file"
            marks.append(Mark(text, *where, None if kind == "plain" else kind, tuple(verbs)))
        else:
            marks.append(Mark(text, *where, sign=group))
    return marks


def _native(mark):
    """直して and 書いて inflect the stem itself. 推敲して adds する to a noun."""
    return bool(mark.verbs) and (len(mark.text) == 1 or mark.text[-1] in "直換替込伝" or "ぁ" <= mark.text[-1] <= "ん")


def _action(mark):
    return next((name for name in ASKS if name in mark.verbs), None)


def _particle(after):
    return next((particle for particle in PARTICLES if after.startswith(particle)), "")


def _form(mark, following):
    """How a word stands in its clause: as a noun, as a request, or in a form that asks for nothing."""
    after, sign = mark.after, following.sign if following else "end"
    touching = following and following.start == mark.end
    if touching and sign == "negator" or mark.skill or mark.text.isdigit():
        return "noun"
    if sign == "sign" and following.text == "?" and not ASKING.match(after) and after:
        return "question"
    if touching and sign == "not_one":
        if following.text == "ないか" or following.text == "ませんか" and not ASKING.match(after + following.text):
            return "question"
        return "ask" if following.text in ("ないと", "なければ", "なきゃ", "なくては") or ASKING.match(after) else "aside"
    if CHANGING.match((mark.text[-1] if "ぁ" <= mark.text[-1] <= "ん" else "") + after):
        return "change"
    if mark.text == "お願い":
        return "ask"
    native = _native(mark)
    if mark.verbs and not native and LIGHT.match(after):
        return "ask"
    if WISH.match(after):
        return "wish"
    if after.endswith("く") and sign == "":
        return "adverb"
    if mark.verbs and not native:
        inflected = after[:1] in tuple("しすせさ") or after.startswith("でき")
    else:
        inflected = after and (not _particle(after) or re.match(r"か[せさ]|が[るりれらっ]|でき", after))
    if not inflected:
        return "noun"
    if re.fullmatch(r"[いきしちりみえけせ][をがはのもに]?", after) and (sign == "" or len(after) == 2):
        return "noun"
    if ASKING.match(after) and not after.endswith(("ので", "ため")):
        return "ask"
    if after.endswith("か") and len(after) > 1:
        return "question"
    if sign in ("end", "comma", "sign") and (FINAL.fullmatch(after) or sign == "comma" and re.fullmatch("[しいきりみえ]", after)):
        return "ask"
    if sign == "" and after.endswith(("い", "な")):
        return "adjective"
    return "attributive" if sign == "" and re.search(r"[うくすつぬむるぐぶただ]$", after) else "aside"


def _units(marks):
    units, joined = [], False
    for mark in marks:
        if mark.sign or not mark.text:
            if mark.sign == "comma" and units and not units[-1].particle:
                units[-1].particle = "、"
            joined = False
            continue
        if joined:
            units[-1].marks.append(mark)
        else:
            units.append(Unit([mark]))
        units[-1].particle = _particle(mark.after)
        joined = not mark.after
    return units


def _chains(marks):
    """Units joined by の, such as 論文 の 図 の ラベル. The last one is the head."""
    chains, current = [], []
    for unit in _units(marks):
        current.append(unit)
        if unit.particle not in JOINS:
            chains.append(current)
            current = []
    return chains + ([current] if current else [])


def _unit_kind(unit):
    """The kind of the last noun, and of a noun before it in the compound. 論文一覧 is a list, 論文ドラフト a paper."""
    marks = [mark for mark in unit.marks if not re.fullmatch(r"[\d.]+|第|[a-z]", mark.text)] or unit.marks
    kind = marks[-1].kind
    near = next((mark.kind for mark in reversed(marks[:-1]) if mark.kind in (*DOCUMENT, "answer", "colleague", "piece", "part", "software", "prose", "language", "docs")), None)
    if kind == "transparent":
        return near or "transparent", None
    if kind is None and any(mark.kind == "file" for mark in marks[:-1]):
        # ファイル操作
        return "file", None
    if near in ("reviews", "colleague") and (kind in ("finding", "part") or kind is None and marks[-1].verbs):
        return near, None
    if kind == "paper" and near == "prose" or kind is None and near == "language" and not marks[-1].verbs:
        return "prose", None
    return kind, near if near in (*DOCUMENT, "colleague", "software", "docs") else None


def _thing(chain, w):
    """What a chain names. A paper owns the head even with software between them, as in 論文のアプリの図."""
    kind, owner = _unit_kind(chain[-1])
    loose, software, rooted = owner is not None, False, False
    for unit in reversed(chain[:-1]):
        left, near = _unit_kind(unit)
        if kind == "transparent":
            kind, owner, loose = left, near, near is not None
            continue
        rooted = rooted or left == "paper"
        if left == "software" or near == "software" and left != "paper":
            software = True
        elif left in (*DOCUMENT, "colleague", "docs", "prose") and (owner is None or loose or owner == "part"):
            owner, loose = left, False
        elif left in ("piece", "part", "language") and kind is None and owner is None:
            # 記号の定義: what belongs to a part is a part.
            owner = "part"
        if rooted:
            break
    if kind == "transparent":
        kind = DRAFTS.get(chain[-1].marks[-1].text, "whole")
    if software and not (rooted and kind in ("section", "piece", "part", "figure", "language")):
        owner, loose = "software", False
    if owner in ("reviews", "colleague"):
        kind = {"answer": "reply", "finding": owner, "part": owner, None: owner}.get(kind, kind)
    return Thing(kind, "の".join(unit.text for unit in chain), owner, loose,
                 rooted=rooted, numbered=any(re.search(r"\d", mark.text) for unit in chain for mark in unit.marks), other=any(mark.text in w.negators["other"] for unit in chain for mark in unit.marks))


def _object(found, action, asks_back):
    """The noun chain that the verb acts on: the last one with を, or else with the next particle listed here. In "XがYか確認して" it is X."""
    known = [entry for entry in found if entry[1].kind not in (None, "fault", "finding") or entry[1].owner]
    if asks_back and known:
        return known[0]
    for particle in ("を", "だけ", "のみ", *(("に", "へ") if action == "answer" else ()), "が", "は", "も", "については", "について", "、", ""):
        # 最終チェック: a word written together with the verb is its object only when it names a thing.
        if entry := next((entry for entry in reversed(found) if entry[0] == particle and (particle or entry[1].kind) and entry[1].kind != "fault"), None):
            return entry
    return known[-1] if known else None


class Reader:
    """Walks the words of one sentence and closes a clause at each verb and at each negator."""

    def __init__(self, sentence, start, w):
        self.w, self.sentence, self.marks = w, sentence, _marks(sentence, start, w)
        self.clauses, self.buffer, self.mentions = [], [], []
        self.begin = self.marks[0].start if self.marks else start
        self.waits, self.about_noun = False, Clause((0, 0))
        self.asks_back, self.instrument, self.fault, self.held, self.made = False, None, False, None, None

    def read(self):
        for mark, following in zip(self.marks, [*self.marks[1:], None]):
            if self.waits and "wait" in mark.verbs and _form(mark, following) == "ask":
                self.waits = False
                self.rule_out(mark, following)
            elif mark.sign == "negator":
                self.rule_out(mark, following)
            elif mark.sign == "not_one":
                self.asks_back = self.asks_back or mark.text == "ないか"
                if mark.text != "ないか" and "な" in mark.text:
                    self.set_aside()
            elif mark.sign == "sign" and mark.text in ":;":
                self.set_aside()
            elif mark.sign == "sign" and mark.text == "?":
                self.asks_back = bool(self.buffer)
            elif mark.sign:
                self.buffer.append(mark)
            else:
                self.word(mark, following)
        self.finish()
        return self.clauses

    def word(self, mark, following):
        form, action = _form(mark, following), _action(mark)
        self.fault = self.fault or form != "ask" and mark.kind in ("finding", "fault")
        if form == "noun" and re.match(r"[いきしちりみえけせ](?![ぁ-ん])|[いきしちりみえけせ][をがはのもに]$", mark.after) and not mark.skill and following and following.sign not in ("negator", "not_one"):
            # 書き出し, 見通しを: a noun made from a verb.
            mark.text, mark.after = mark.text + mark.after[0], mark.after[1:]
        if form == "noun" and action and not mark.after and not _native(mark) and following and following.sign == "comma" and self.buffer and _particle(self.buffer[-1].after) == "を":
            # 考察を改訂、: a request that stops at the noun.
            form = "ask"
        if form == "change" and mark.kind in ("figure", "software", "listing"):
            # 箇条書きにして lists what it names. 結果を表にして makes a table.
            self.ask("draw" if mark.kind == "figure" else "report", mark)
            if mark.kind == "figure" and not any(thing.kind in ("reviews", "colleague") for thing in self.clauses[-1].things):
                self.clauses[-1].things = [Thing("figure", mark.text, next((thing.owner or thing.kind for thing in self.clauses[-1].things), None))]
        elif form == "change":
            self.ask(action if action in EDITS and _native(mark) else "change", mark)
        elif form == "ask" and "hand" in mark.verbs and self.made and all(thing.kind in ("prose", "whole", None) for _, thing, _ in self.things(self.buffer)):
            # 推敲した文章を見せて asks for the polishing.
            action, self.buffer = self.made
            self.ask(action, mark)
            self.clauses[-1].in_reply = True
        elif form == "ask" and "light" in mark.verbs and not action:
            self.lend(mark)
        elif form == "wish":
            # 改善案をください: a wish gives no permission to edit.
            self.buffer.append(mark)
            self.lend(mark)
        elif form == "ask" and "use" in mark.verbs:
            self.use(mark)
        elif form == "ask" and (action or "other" in mark.verbs or "hand" in mark.verbs):
            # 合っているか調べて: finding out whether something holds is a check.
            self.ask(action or ("review" if self.asks_back else "work" if "other" in mark.verbs else "tell"), mark)
        elif form == "noun" and re.search(".(?:ので|から|けど|ため)$", mark.after):
            # 反映は私がやるので: the clause ends here, although its verb is only kana.
            self.buffer.append(mark)
            self.state(mark)
        elif form in ("noun", "question"):
            if form == "question" and _native(mark):
                # どこを直すべきか: the verb is no part of what stands before it.
                mark.sign = "verb"
            self.buffer.append(mark)
            self.asks_back = self.asks_back or form == "question"
        elif form == "attributive" and "edit" in mark.verbs and following.text == "前":
            # ファイルを変更する前に確認して: an edit that waits for the user is not allowed yet.
            self.buffer.append(mark)
            self.waits = True
        elif action in EDITS and re.match("[^てで]{0,2}[ただ](?:もの|やつ)", mark.after):
            # 書き直したものを見せて: もの stands for the new text.
            self.made = (action, self.buffer)
            self.buffer = []
        elif form == "aside":
            self.state(mark)
        elif form in ("ask", "attributive"):
            if form == "attributive" and mark.text in tuple("関扱題"):
                # コード生成に関する論文: what stands before 関する is a topic.
                self.buffer = []
            elif form == "attributive":
                # 英語で書いた記事: the language of the clause is the language of the noun after it.
                self.name_languages(self.about_noun, "write", [])
                self.made = (action, self.buffer) if action in EDITS else self.made
            self.set_aside()

    def things(self, marks):
        return [(chain[-1].particle, _thing(chain, self.w), chain) for chain in _chains(marks)]

    def state(self, mark):
        """Close a clause that asks for nothing. It rules out edits, or it is context for the clauses around it."""
        if self.restricts(end=mark):
            self.clauses.append(Clause((self.begin, mark.end), ruled_out=True, words={"edit"}))
            self.buffer, self.begin = [], mark.end
        else:
            self.set_aside()

    def set_aside(self):
        """Keep what the words so far name, as context for the clauses around them."""
        found = self.things(self.buffer)
        self.mentions += [thing for _, thing, _ in found]
        self.held = next((entry for particles in (("を", "は", "、"), ("が",)) for entry in reversed(found) if entry[1].kind and entry[0] in particles), self.held)
        if any(mark.text in self.w.places and mark.text not in ("画面", "ここ", "こちら", "この場") for mark in self.buffer):
            # 本文はチャットに: the statement says where the text goes.
            self.clauses.append(Clause((self.begin, self.begin), in_reply=True))
        self.buffer = []

    def ask(self, action, mark):
        buffer = self.buffer
        if buffer and buffer[-1].after in JOINS and (mark.after[:1] in tuple("をがだの") or not mark.text):
            # 論文の推敲をして: what の joins to the verb is its object.
            buffer[-1].after = "を"
        found = self.things(buffer)
        chosen = _object(found, action, self.asks_back)
        if not chosen and self.held:
            # この原稿を8ページに収まるように短くして: the verb between them does not take the object.
            found, chosen = [self.held, *found], self.held
        clause = Clause((self.begin, mark.end), action, mark.text, mentions=self.mentions + [thing for _, thing, _ in found])
        if chosen and action in REPORTS and chosen[2][-1].marks[-1].text == "案" and any(set(EDITS) & set(other.verbs) for other in chosen[2][-1].marks):
            # 書き直し案を示して: a proposal, not a check.
            clause.ask = "propose"
        clause.fluent = any(other.text in self.w.fluency for other in (*buffer, mark))
        clause.fault = self.fault or any("change" in other.verbs for other in buffer)
        if chosen:
            first = last = found.index(chosen)
            while first and found[first - 1][0] in ("と", "や", "、", "か") and found[first - 1][1].kind:
                first -= 1
            while self.asks_back and found[last][0] in ("と", "や") and last + 1 < len(found):
                last += 1
            clause.things = [thing for _, thing, _ in found[first:last + 1]]
        for particle, thing, _ in found:
            if particle in ("に", "へ", "には", "にも", "で") and thing not in clause.things and thing.kind in (*DOCUMENT, "piece", "software"):
                clause.place = clause.place or thing.kind
                for target in clause.things if particle != "で" else ():
                    # 考察を論文に追加して: whatever goes into a paper is a part of it.
                    target.owner, target.kind = target.owner or ("section" if thing.kind == "piece" else thing.kind), target.kind or "part"
        clause.skill = self.instrument is not None or any(other.after.startswith("で") and (other.skill or other.text == "スキル") for other in buffer)
        self.name_skills(clause)
        clause.names |= self.instrument or set()
        narrowed = [chain[-1].marks[-1] for particle, _, chain in found if particle in ("だけ", "のみ")]
        clause.only = any(other.kind == "finding" or _action(other) in REPORTS for other in narrowed) or _action(mark) in REPORTS and re.search("だけ|のみ", mark.after) is not None
        # ここに書いて, チャットに出して and 新しい文章を見せて ask for a text, and no file changes.
        goal = any(particle in ("に", "で", "には", "では", "へ") and thing.name in self.w.places and (thing.name != "画面" or "hand" in mark.verbs) for particle, thing, _ in found)
        clause.in_reply = goal or mark.text in ("見せ", "読ませ") and not any(thing.kind in ("finding", "software") for thing in clause.things)
        self.name_languages(clause, action, found)
        clause.languages |= self.about_noun.languages
        self.about_noun = Clause((0, 0))
        self.clauses.append(clause)
        self.buffer, self.mentions, self.begin = [], [], mark.end
        self.asks_back, self.instrument, self.fault, self.held, self.made = False, None, False, None, None

    def name_skills(self, clause):
        for mark, following in zip(self.buffer, [*self.buffer[1:], None]):
            if mark.skill and following and following.text == "以外" and not mark.after:
                # yomiyasu以外のスキルで: this refuses yomiyasu.
                self.clauses.append(Clause((mark.start, following.end), names={mark.skill}, ruled_out=True))
            elif mark.skill:
                clause.names.add(mark.skill)

    def name_languages(self, clause, action, found):
        """Languages of the text. 日本語で説明して and 説明は日本語で name the answer."""
        answers = action in ("report", "tell", "answer") or any(thing.kind in ("finding", "answer") and particle in ("は", "を", "も") for particle, thing, _ in found)
        for mark in self.buffer:
            language = "japanese" if mark.text in ("日本語", "和文", "japanese") else "english" if mark.text in ("英語", "英文", "english") else None
            if language and not ((answers or action not in EDITS) and mark.after.startswith(("で", "に"))):
                clause.languages.add(language)

    def lend(self, light):
        """The noun before a light verb is the verb: 論文の査読 をお願い, コメント を出して."""
        while self.buffer and not self.buffer[-1].text:
            self.buffer.pop()
        noun = self.buffer[-1] if self.buffer else None
        if noun and _action(noun) and not _native(noun):
            self.buffer.pop()
            self.ask(_action(noun), Mark(noun.text, noun.start, light.end, verbs=noun.verbs, after=noun.after or "を"))
        elif noun:
            self.ask("propose", Mark("", light.end, light.end))
        if noun and re.search("だけ|のみ", light.after):
            self.clauses[-1].only = True

    def use(self, mark):
        """yomiyasuを使って is the tool of the next verb. この文章をyomiyasuにかけて is a request of its own."""
        found = self.things(self.buffer)
        tools = [thing for _, thing, _ in found if thing.kind == "skill" or "スキル" in thing.name]
        if not tools:
            self.set_aside()
        elif any(particle == "を" and thing not in tools for particle, thing, _ in found):
            self.ask("polish", mark)
        else:
            self.name_skills(tool := Clause((0, 0)))
            self.mentions += [thing for _, thing, _ in found if thing not in tools]
            self.instrument, self.buffer = tool.names, []

    def rule_out(self, mark, following):
        w, marks = self.w, self.buffer
        if not marks:
            if self.held and self.clauses[-1:] != [self.held]:
                # 回答書は共著者が書くので不要です: what is not needed was named before the reason.
                self.clauses.append(Clause((self.begin, mark.end), ruled_out=True, things=[self.held[1]]))
                self.begin, self.held = mark.end, None
            return
        # A verb has one object, so an earlier one belongs to the verb after the negated one.
        heads = [i for i, other in enumerate(marks) if _particle(other.after) in ("を", "は", "が", "も")]
        last = next((i for i in reversed(heads) if _particle(marks[i].after) == "を"), None)
        keep = max((i + 1 for i in heads if last is not None and i < last), default=0)
        if skills := [i for i, other in enumerate(marks) if other.skill or other.text == "スキル"]:
            # A refused skill stands alone: この文章、yomiyasuは使わないで直して.
            keep = skills[0]
            while keep and not marks[keep - 1].sign and marks[keep - 1].after in ("", "の"):
                keep -= 1
        if not following:
            keep = min(keep, skills[0]) if skills else 0
        kept, used = marks[:keep], marks[keep:]
        clause = Clause((used[0].start, mark.end), ruled_out=True)
        clause.words = {name for other in used for name in other.verbs}
        if "wait" in clause.words and "edit" not in clause.words:
            # いちいち確認しなくていい is a permission.
            self.set_aside()
            return
        if mark.text in w.negators["japanese_unchanged"] or mark.text == "そのまま":
            clause.words.add("edit")
        found = self.things([other for other in used if other.text == "手" or not _native(other)])
        clause.skill = any("スキル" in thing.name and not any(m.skill for unit in chain for m in unit.marks) for _, thing, chain in found)
        clause.others = any(thing.other for _, thing, _ in found)
        clause.limited = bool(w.negators["degree"] & {other.text for other in used})
        for i, other in enumerate(used):
            if other.text in w.negators["except"]:
                clause.spared |= {previous.skill for previous in used[:i] if previous.skill}
                clause.limited = clause.limited or not clause.spared
        clause.names = {other.skill for other in used if other.skill} - clause.spared
        if any(particle for particle, _, _ in found):
            # 一切, 直接, 一字一句: a word without a particle is an adverb when another noun has one.
            found = [entry for entry in found if entry[0] or entry[1].kind]
        for _, thing, chain in found:
            # ファイルの編集は禁止 protects the file.
            while chain and chain[-1].marks[-1].verbs and not chain[-1].marks[-1].kind and chain[-1].marks[-1].text != "手":
                rest = chain[-1].marks[:-1]
                chain = [*chain[:-1], Unit(rest)] if rest else chain[:-1]
            if chain and chain[-1].marks[-1].text != "手":
                clause.things.append(_thing(chain, w))
        if clause.words or clause.names or clause.spared or clause.skill or any(thing.kind in ("whole", "file", "reply", "answer") for thing in clause.things):
            self.clauses.append(clause)
            self.buffer, self.begin = kept, mark.end
        else:
            self.set_aside()

    def finish(self):
        """What is left at the end of a sentence: a question, a request that ends in a noun, or a statement."""
        end = self.marks[-1].end if self.marks else self.begin
        last = next((mark for mark in reversed(self.buffer) if mark.text and not mark.sign), None)
        if self.instrument is not None and not last:
            self.ask("polish", Mark("", end, end))
        elif last and self.asks_back and (self.fault or not re.search("何|なぜ|どう|どの|どんな|どれ|誰|いつ", self.sentence)):
            # 読みやすいですか asks for a check, and 何を言っていますか does not.
            self.ask("review", Mark("", end, end))
        elif last and re.fullmatch(r"(?:だけ|のみ)?[でを]?(?:です)?", last.after) and (_action(last) and not _native(last) or last.kind == "finding"):
            self.buffer = self.buffer[:self.buffer.index(last)]
            self.ask(_action(last) or "report", Mark(last.text, last.start, end, verbs=last.verbs, after=last.after or "を"))
            self.clauses[-1].only = last.after.startswith(("だけ", "のみ"))
        elif self.restricts():
            self.clauses.append(Clause((self.begin, end), ruled_out=True, words={"edit"}))
        elif self.buffer or self.mentions:
            clause = Clause((self.begin, end))
            self.name_languages(clause, None, self.things(self.buffer))
            self.name_skills(clause)
            self.set_aside()
            clause.mentions = self.mentions
            self.clauses.append(clause)


    def restricts(self, end=None):
        """True for a statement about the files or the edits that is no fact about them: ファイルはロック中です, 反映は私がやります.

        A path, a place, a fault, a finished action or another known thing makes it a fact, and いいです a permission.
        """
        said = [mark for mark in self.marks if mark.start >= self.begin and mark.text and not mark.sign and (not end or mark.end <= end.end)]
        kana = "".join(mark.after for mark in said)
        if any(mark.text in ("私", "自分", "僕", "俺", "こちら") and mark.after.startswith(("が", "で", "だけ")) for mark in said) and any("edit" in mark.verbs and "した" not in mark.after for mark in said):
            return True
        files, others = [mark for mark in said if mark.kind == "file"], [mark for mark in said if mark.kind not in ("file", None)]
        fact = re.search("にあ|した|いい|よい|かまわ", kana) or any(mark.after == "です" and mark.kind == "file" or re.search(r"[/.]\w|置|添付|構", mark.text) for mark in said)
        return bool(files) and not others and not fact


def clauses(sentence, start, w):
    return Reader(sentence, start, w).read()
