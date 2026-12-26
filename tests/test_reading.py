"""What the CLI refuses in a reading. Whether a reading is right is not something that NStack can check."""
import json
import tempfile
import unittest
from pathlib import Path

from nstack import reading
from nstack.classify import WRITING_TYPES
from tests.writing_fixtures import LEAST, least

# Sentences that restrict the work, in common wordings and in ones that are easy to miss.
RESTRICTING = (
    "Don’t use humanizer_academic.", "Please don't use [yomiyasu].", "Do not, under any circumstances, redesign it.", "Do not use any skills or edit any files.", "Do not edit 原稿.tex.",
    "Output only a diff.", "If I approve, redesign it.", "I want only a list of reviewer concerns.", "I will write the reply myself.", "Dont touch the file.", "Ｄｏｎ’ｔ touch the file.",
    "Leave the .tex file alone.", "Keep the numbers.", "The files are frozen.", "main.tex is read-only.", "Polish it without yomiyasu.", "Suggestions only.", "Never change the author names.",
    "Everything except the abstract may change.", "At most 200 words.",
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
                                   ("paper-draft", "ruled_out", [1]),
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
        request = "Do not edit main.tex. Polish it in chat."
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
            for request in (f"Polish my abstract. {sentence}", f"{sentence} 論文の要旨を推敲して"):
                with self.subTest(request=request):
                    found = self.problem("prose-polish", request, least("prose-polish"))
                    quoted = sentence.rstrip(".。")
                    self.assertIn(f"copy it to limits or, if it restricts nothing, to not_limits: {quoted}\n", found)
                    self.assertEqual(found.count("may restrict"), 1)
                    for field in ("limits", "not_limits"):
                        for entry in (sentence, quoted):
                            reading.check("prose-polish", request, least("prose-polish", **{field: [entry]}))

    def test_a_plain_request_needs_no_entry(self):
        for request in ("Polish the English in my paper", "この論文のイントロを推敲して", "Design the teaser figure for my CHI paper", "査読コメントに対応して論文を修正して", "review my CHI draft before submission"):
            with self.subTest(request=request):
                reading.check("prose-polish", request, least("prose-polish"))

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


if __name__ == "__main__":
    unittest.main()
