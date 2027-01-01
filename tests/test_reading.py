"""What the CLI refuses in a reading. Whether a reading is right is not something that NStack can check."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from nstack import reading
from nstack.classify import WRITING_TYPES
from tests.writing_fixtures import LEAST, PANELS, least

# Sentences that restrict the work, in common wordings and in ones that are easy to miss.
RESTRICTING = (
    "Don’t use humanizer_academic.", "Please don't use [yomiyasu].", "Do not, under any circumstances, redesign it.", "Do not use any skills or edit any files.", "Do not edit 原稿.tex.",
    "Output only a diff.", "If I approve, redesign it.", "I want only a list of reviewer concerns.", "I will write the reply myself.", "Dont touch the file.", "Ｄｏｎ’ｔ touch the file.",
    "Leave the .tex file alone.", "Keep the numbers.", "The files are frozen.", "main.tex is read-only.", "Polish it without yomiyasu.", "Suggestions only.", "Never change the author names.",
    "Everything except the abstract may change.", "At most 200 words.",
    # Approval, deferral and amounts.
    "Changes require my approval.", "Edit it once I sign off.", "Show me the diff first.", "Check with my advisor.", "Edit the file later.", "Hold the edits.", "Put it on hold.", "Wait for the camera-ready.",
    "Subject to my approval.", "Edits need my consent.", "Max 5 edits.", "Up to five edits.", "Between 100 and 150 words.", "Max 100 words.", "Two pages.", "A 200-word abstract.", "Fewer than three figures.", "Show it in chat.",
    "変更は図1まで。", "変更は上限5件。", "ファイルの更新は保留。", "更新は後で。", "編集は明日まで待って。", "先に見せて。", "確認が取れてから直して。", "了承を得てから直して。", "100字まで。", "一ページに収めて。", "最大300語。", "五行程度。", "半分に。文字数は守って。",
    # English words that stand next to Japanese letters.
    "原稿はread-onlyです。", "変更はonlyイントロ。", "OKが出たら直して。", "図はkeepで。", "maxで100語。",
    # Words that restrict where a text may go.
    "The draft is confidential.", "The method is a trade secret.", "The results are under embargo.", "It is under NDA.", "The data are private.", "原稿は機密です。", "社外秘の原稿です。", "未公開の結果を含みます。", "守秘義務があります。", "内密に頼みます。",
    "ファイルの編集もスキルの使用も禁止。", "原稿は閲覧専用です。", "私が許可したら描き直して。", "原稿だけ修正して。", "ファイルは編集しないで。", "数値を変えずに直して。", "勝手に直すな。", "編集不要。",
    "イントロ以外は触らないで。", "yomiyasu抜きで。", "元のまま残して。", "変更はＮＧ。", "提案のみでお願いします。", "200語以内で。",
)


class ReadingTests(unittest.TestCase):
    def problem(self, kind, request, given):
        with self.assertRaises(ValueError) as caught:
            reading.check(kind, request, given)
        return str(caught.exception)

    def test_a_complete_reading_is_returned_as_given(self):
        self.assertEqual(set(LEAST), set(WRITING_TYPES))
        for kind in WRITING_TYPES:
            with self.subTest(kind=kind):
                given = least(kind)
                self.assertEqual(reading.check(kind, "Polish my abstract", given), least(kind))

    def test_a_missing_reading_prints_the_form_with_one_line_for_each_field(self):
        for kind in WRITING_TYPES:
            lines = self.problem(kind, "x", None).splitlines()
            for field in least(kind):
                with self.subTest(kind=kind, field=field):
                    self.assertEqual(len([line for line in lines if line.startswith(f'  "{field}": ')]), 1)
            self.assertEqual(len(lines), len(least(kind)) + 2)

    def test_the_form_names_the_safest_value_last_and_says_to_take_it_in_doubt(self):
        for kind in WRITING_TYPES:
            form = self.problem(kind, "x", None)
            self.assertIn("When the request does not decide a field, ask the user or take the last value.", form)
            for field, value in LEAST[kind].items():
                with self.subTest(kind=kind, field=field):
                    line, = [line for line in form.splitlines() if line.startswith(f'  "{field}": ')]
                    self.assertTrue(line.split(" | ")[-1].startswith(f'"{value}": '))

    def test_every_field_is_required_and_no_other_is_taken(self):
        for kind in WRITING_TYPES:
            for field in least(kind):
                with self.subTest(kind=kind, missing=field):
                    given = least(kind)
                    del given[field]
                    self.assertIn(f'"{field}" is missing', self.problem(kind, "x", given))
        self.assertIn('"reply" is not a field of prose-polish', self.problem("prose-polish", "x", least("prose-polish", reply="none")))
        self.assertIn('"edit" is not a field of paper-draft', self.problem("paper-draft", "x", least("paper-draft", edit=True)))

    def test_a_field_takes_only_its_own_values(self):
        for kind, field, value in (("paper-draft", "text", "revise"), ("paper-draft", "text", "none"), ("paper-draft", "text", True), ("paper-draft", "figures", "edit"), ("paper-revision", "manuscript", "edit"),
                                   ("paper-revision", "reply", ["draft"]), ("prose-polish", "language", "english"), ("paper-review", "compare", None), ("paper-draft", "target", " "), ("paper-draft", "target", []),
                                   ("paper-draft", "limits", "do not"), ("paper-draft", "limits", [""]), ("paper-draft", "not_limits", None), ("paper-draft", "skills", []), ("paper-draft", "skills", {"use": []}),
                                   ("paper-draft", "polish", "yes"), ("paper-draft", "text", "rebuild"), ("paper-review", "layout", "maybe"), ("paper-draft", "ruled_out", "text"), ("paper-draft", "ruled_out", ["language"]),
                                   ("paper-draft", "ruled_out", [1]), ("paper-review", "panel", "claude"), ("paper-review", "panel", "yes"), ("paper-improve", "panel", ["Claude"]), ("paper-improve", "panel", ["claude", "gpt"]), ("paper-improve", "panel", [1]),
                                   ("paper-draft", "skills", {"use": "all", "refuse": []}), ("paper-draft", "skills", {"use": [], "refuse": "none"}), ("paper-draft", "skills", {"use": [], "refuse": [], "maybe": []})):
            with self.subTest(kind=kind, field=field, value=value):
                self.assertIn(f'"{field}" must be', self.problem(kind, "do not", least(kind, **{field: value})))

    def test_a_skill_is_known_and_is_not_both_asked_for_and_refused(self):
        def skills(use, refuse):
            return least("prose-polish", skills={"use": use, "refuse": refuse})

        self.assertIn("unknown writing skill: nope", self.problem("prose-polish", "x", skills(["nope"], [])))
        self.assertIn("unknown writing skill: nope", self.problem("prose-polish", "x", skills([], ["nope"])))
        self.assertIn("yomiyasu is in both", self.problem("prose-polish", "x", skills(["yomiyasu"], ["humanizer", "yomiyasu"])))
        self.assertIn("yomiyasu is in both", self.problem("prose-polish", "x", skills(["yomiyasu"], "all")))
        reading.check("prose-polish", "x", skills(["yomiyasu"], ["humanizer"]))
        reading.check("prose-polish", "x", skills([], "all"))

    def test_the_form_says_what_happens_to_a_named_skill_that_does_not_fit(self):
        for kind in WRITING_TYPES:
            with self.subTest(kind=kind):
                self.assertIn("a skill in use that does not take this language or this kind of text is left out, and the plan warns you", self.problem(kind, "x", None))

    def test_an_edit_that_a_limit_rules_out_is_not_also_allowed(self):
        request = "Do not edit main.tex. Polish it."
        limits = ["Do not edit main.tex."]
        for kind, field, value in (("prose-polish", "text", "edit"), ("prose-polish", "text", "rebuild"), ("paper-draft", "text", "edit"), ("paper-draft", "polish", "edit"), ("paper-draft", "figures", "design"),
                                   ("paper-figures", "figures", "design"), ("paper-revision", "manuscript", "revise"), ("paper-revision", "figures", "design")):
            use = ["humanizer_academic"] if value == "rebuild" else []
            with self.subTest(kind=kind, field=field, value=value):
                self.assertIn(f'"{field}" is "{value}", which edits files, and "ruled_out" says that a limit rules this edit out', self.problem(kind, request, least(kind, use=use, limits=limits, ruled_out=[field], **{field: value})))
                reading.check(kind, request, least(kind, limits=limits, ruled_out=[field]))
        # An edit of the text is still open when the limit rules out only the figures.
        reading.check("paper-draft", request, least("paper-draft", text="edit", limits=limits, ruled_out=["figures"]))
        self.assertIn('"limits" has no sentence that rules it out', self.problem("prose-polish", "Polish it", least("prose-polish", ruled_out=["text"])))

    def test_a_panel_needs_the_skill_that_has_it(self):
        for kind in PANELS:
            for refuse in (["paper-writing"], "all"):
                with self.subTest(kind=kind, refuse=refuse):
                    self.assertIn('"panel" is a mode of paper-writing, and skills.refuse rules that skill out', self.problem(kind, "x", least(kind, panel=["codex"], refuse=refuse)))
                    reading.check(kind, "x", least(kind, refuse=refuse))
            reading.check(kind, "x", least(kind, panel=["codex"], refuse=["humanizer"]))

    def test_a_type_without_a_panel_refuses_it_and_says_why(self):
        for kind in WRITING_TYPES:
            for said in (["claude", "codex", "gemini"], ["gemini"], []):
                with self.subTest(kind=kind, panel=said):
                    if kind in PANELS:
                        reading.check(kind, "x", least(kind, panel=said))
                        continue
                    found = self.problem(kind, "x", least(kind, panel=said))
                    self.assertIn(f'"panel" is not a field of {kind}. The panel sends the paper to the service behind each reviewer that it names.', found)
                    self.assertIn("when they asked for it or agreed to it and named the reviewers", found)
                    self.assertIn("never for a paper that someone was given to review, so only paper-improve and paper-review have a step for it", found)

    def test_the_form_asks_for_the_reviewers_by_name_and_takes_none_when_the_user_named_none(self):
        for kind in PANELS:
            line, = [line for line in self.problem(kind, "x", None).splitlines() if line.startswith('  "panel": ')]
            for words in ("[] the reviewers that the user, an author of this paper, named for it, from claude, codex, gemini;", "after the user's approval a step sends the paper to the service behind each one",
                          "if the user asked for such reviews and named nobody, ask who", "naming a skill names no reviewer", "a paper that someone gave the user to review goes to nobody", "[] sends nothing"):
                with self.subTest(kind=kind, words=words):
                    self.assertIn(words, line)
            with self.subTest(kind=kind, said="yes"):
                self.assertIn('"panel" must be a list of the reviewers that the user named, from claude, codex, gemini, and [] when the user named none', self.problem(kind, "x", least(kind, panel="yes")))

    def test_the_form_has_the_host_offer_a_panel_for_a_review_and_for_no_other_type(self):
        for kind in WRITING_TYPES:
            form = self.problem(kind, "x", None)
            for words in ("if the user wrote the paper and the request says nothing of such reviews, offer them once before you fill in this form, as item 1 of the nstack skill says;",
                          "a yes names the reviewers in that question, and a no, no answer or nobody to ask is [];"):
                with self.subTest(kind=kind, words=words):
                    self.assertEqual(words in form, kind == "paper-review")
            with self.subTest(kind=kind):
                self.assertEqual("gets the paper and nothing else, once with a review form and once with one line," in form, kind in PANELS)

    def test_the_rebuild_mode_needs_the_skill_that_has_it(self):
        for kind, field in (("prose-polish", "text"), ("paper-draft", "polish")):
            with self.subTest(kind=kind):
                self.assertIn("skills.use has to name it", self.problem(kind, "x", least(kind, **{field: "rebuild"})))
                reading.check(kind, "x", least(kind, use=["humanizer_academic"], **{field: "rebuild"}))
        # The word means nothing anywhere else.
        reading.check("prose-polish", "x", least("prose-polish", target="rebuild"))

    def test_a_limit_is_quoted_from_the_request_character_for_character(self):
        request = "論文の要旨を推敲して。「ＡＩ」という表記は変更しないで。Don’t touch the title."
        exact = ["「ＡＩ」という表記は変更しないで", "Don’t touch the title"]
        reading.check("prose-polish", request, least("prose-polish", limits=exact))
        for field in ("limits", "not_limits"):
            for wrong in ("「AI」という表記は変更しないで", "Don't touch the title", "don’t touch the title", "Don’t touch  the title"):
                with self.subTest(field=field, entry=wrong):
                    self.assertIn(f"not in the request word for word: {wrong}", self.problem("prose-polish", request, least("prose-polish", **{field: [*exact, wrong]})))

    def test_a_sentence_that_may_restrict_the_work_is_not_passed_over(self):
        for sentence in RESTRICTING:
            requests = [f"{sentence} 論文の要旨を推敲して"]
            if not re.match("[a-z0-9]", sentence):  # A small letter or a digit may go on with the sentence before it.
                requests.append(f"Polish my abstract. {sentence}")
            for request in requests:
                with self.subTest(request=request):
                    found = self.problem("prose-polish", request, least("prose-polish"))
                    quoted = sentence.split("。")[-2 if sentence.endswith("。") else -1].rstrip(".")
                    self.assertIn(f"copy it to limits or, if it restricts nothing, to not_limits: {quoted}\n", found)
                    self.assertEqual(found.count("may restrict"), 1)
                    for field in ("limits", "not_limits"):
                        for entry in (sentence, quoted):
                            reading.check("prose-polish", request, least("prose-polish", **{field: [entry]}))

    def test_a_plain_request_needs_no_entry(self):
        for request in ("Polish the English in my paper", "この論文のイントロを推敲して", "Design the teaser figure for my CHI paper", "査読コメントに対応して論文を修正して", "review my CHI draft before submission",
                        "ブロック図を描いて", "Describe the threshold and the holder in Section 3", "この図を確認して"):
            with self.subTest(request=request):
                reading.check("prose-polish", request, least("prose-polish"))

    def test_a_sentence_is_not_both_a_limit_and_none(self):
        for request, limits, passed in (
            ("Polish. Do not edit.", ["Do not edit."], ["Do not edit."]),
            # Another part of the sentence, a longer quotation and one that starts in the sentence before.
            ("Do not change the numbers, and never touch the title", ["Do not change the numbers"], ["and never touch the title"]),
            ("Polish. Do not edit main.tex.", ["Do not edit"], ["Do not edit main.tex."]),
            ("Polish. Do not edit main.tex.", ["Do not edit main.tex."], ["Polish. Do not edit"]),
            ("推敲して。編集は禁止。", ["禁止"], ["編集は禁止。"]),
            # The same words twice: the text alone does not say which of the two is meant.
            ("Do not edit. The editor wrote: Do not edit.", ["Do not edit."], ["The editor wrote: Do not edit."]),
        ):
            with self.subTest(request=request, limits=limits, not_limits=passed):
                self.assertIn("in limits and in not_limits", self.problem("prose-polish", request, least("prose-polish", limits=limits, not_limits=passed)))
        two = "Do not edit main.tex. I only have one day."
        reading.check("prose-polish", two, least("prose-polish", limits=["Do not edit main.tex."], not_limits=["I only have one day."]))
        # With more of the words around it, the first of the two is told from the second.
        reading.check("prose-polish", "Polish it. Do not edit. The editor wrote: Do not edit.", least("prose-polish", limits=["Polish it. Do not edit."], not_limits=["The editor wrote: Do not edit."]))

    def test_a_sentence_goes_on_behind_a_sign_that_may_close_a_quotation(self):
        for opens, closes in (("❝", "❞"), ("❛", "❜"), ("**", "**"), ("$", "$"), ("<b>", "</b>"), ("«", "»")):
            whole = f"Do not change the names in {opens}Methods.{closes} or the labels"
            request = f"Polish. {whole}. Thanks."
            with self.subTest(request=request):
                self.assertIn(f"not_limits: {whole}\n", self.problem("prose-polish", request, least("prose-polish", not_limits=[f"Do not change the names in {opens}Methods"])))
                reading.check("prose-polish", request, least("prose-polish", not_limits=[whole]))
        for request, whole in (("❝変更しない。❞と書いた文は触らないで。他は直して。", "❝変更しない。❞と書いた文は触らないで"), ("要旨は変えないで。（図も。）他は直して。", "要旨は変えないで"), ("変えないで。「次」は直して。", "変えないで")):
            with self.subTest(request=request):
                self.assertIn(f"not_limits: {whole}\n", self.problem("prose-polish", request, least("prose-polish")))

    def test_a_sentence_ends_only_where_nothing_suggests_that_it_goes_on(self):
        for request, whole in (
            ("Polish it. Please don’t edit Fig. 2 or its caption.", "Please don’t edit Fig. 2 or its caption"),
            ("Polish it. Do not change Eq. (3), Sec. IV, Fig. S1 vs. Tab. A or Smith et al. (2020).", "Do not change Eq. (3), Sec. IV, Fig. S1 vs. Tab. A or Smith et al. (2020)"),
            ("Polish it. Do not touch the suppl. material, the approx. values, e.g. the times.", "Do not touch the suppl. material, the approx. values, e.g. the times"),
            ("Polish it. Do not edit (really!) the title.", "Do not edit (really!) the title"),
            ("Polish it. Do not edit\nmain.tex or use humanizer.", "Do not edit\nmain.tex or use humanizer"),
            ("Polish it. Do not touch:\n- main.tex\n- refs.bib\n\nThanks.", "Do not touch:\n- main.tex\n- refs.bib"),
            ("Polish it. Do not touch these files:\n\nmain.tex\n\nThanks.", "Do not touch these files:\n\nmain.tex"),
            ("Polish it. Do not touch these files\n\n1. main.tex\n2. refs.bib\n\nThanks.", "Do not touch these files\n\n1. main.tex\n2. refs.bib"),
            ("推敲して。「変更しない。」と書いた文は触らないで。他は直して。", "「変更しない。」と書いた文は触らないで"),
            ("Polish it. Do not change any of these:\n1. Abstract\n2. Figure captions", "Do not change any of these:\n1. Abstract\n2. Figure captions"),
            *((f"Polish it. Do not change the names in {opens}Methods.{closes} or the labels.", f"Do not change the names in {opens}Methods.{closes} or the labels") for opens, closes in ("“”", "‘’", "„“", "«»", "»«", '""', "()", "「」", "〝〟")),
        ):
            with self.subTest(request=request):
                self.assertIn(f"not_limits: {whole}\n", self.problem("prose-polish", request, least("prose-polish")))
        for request, whole in (("Read the PDF. Do not edit it.", "Do not edit it"), ("Stop!編集して", "Stop"), ("推敲して。abstractは編集しないで。100字まで。", "abstractは編集しないで"), ("Polish it.\n\nnever edit the title", "never edit the title"),
                               ('He wrote "Do not edit." Polish it.', 'He wrote "Do not edit."'), ("He wrote “Do not edit.” Polish it.", "He wrote “Do not edit.”")):
            with self.subTest(request=request):
                self.assertIn(f"not_limits: {whole}\n", self.problem("prose-polish", request, least("prose-polish")))

    def test_an_entry_has_to_cover_what_was_found(self):
        two = "Do not change the numbers, and never touch the title"
        for limits, enough in ((["Do not change the numbers"], False), (["never touch the title"], False), (["Do not change the numbers", "never touch the title"], True), ([two], True)):
            with self.subTest(limits=limits):
                given = least("prose-polish", limits=limits)
                if enough:
                    reading.check("prose-polish", two, given)
                else:
                    self.assertIn(f"may restrict the work, so copy it to limits or, if it restricts nothing, to not_limits: {two}", self.problem("prose-polish", two, given))
        # A sentence that restricts nothing is listed whole, so that a word of it does not stand for the rest.
        self.assertIn("may restrict the work", self.problem("prose-polish", two, least("prose-polish", not_limits=["Do not change", "never"])))
        reading.check("prose-polish", "主張は変えず、英語を推敲して", least("prose-polish", limits=["主張は変えず"]))

    def test_the_argument_is_json_or_a_file_with_json(self):
        given = least("paper-draft", limits=["主張は変えず"])
        self.assertEqual(reading.load(json.dumps(given)), given)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "reading.json")
            path.write_text(json.dumps(given, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(reading.load(f"@{path}"), given)
        for text in ("", "text=edit", '{"text": "edit"'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "--reading is not JSON"):
                reading.load(text)
        for text in ("[]", '"edit"', "null", "1"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "must be a JSON object"):
                reading.load(text)
        with self.assertRaisesRegex(ValueError, "gives text twice"):
            reading.load('{"text": "propose", "text": "edit"}')

    def test_a_file_that_cannot_be_read_is_named_in_the_error(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "latin.json").write_bytes(b'{"target": "caf\xe9"}')
            for name in (folder, f"{folder}/none.json", f"{folder}/latin.json"):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "--reading cannot read") as caught:
                    reading.load(f"@{name}")
                self.assertIn(name, str(caught.exception))

    def test_a_target_and_a_limit_have_text_that_a_person_can_see(self):
        for blank in ("\u200b", "\u3164", "\u2060\ufe0f", "\x00", "\u00ad"):
            with self.subTest(blank=blank):
                self.assertIn('"target" must be', self.problem("prose-polish", "x", least("prose-polish", target=blank)))
                self.assertIn('"limits" must be', self.problem("prose-polish", f"x{blank}", least("prose-polish", limits=[blank])))


if __name__ == "__main__":
    unittest.main()
