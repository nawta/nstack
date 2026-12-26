import unittest

from nstack import request, words


class ReadingTests(unittest.TestCase):
    def reading(self, text):
        return request.read(text)

    def test_the_clauses_that_rule_something_out_are_kept_apart_word_for_word(self):
        for text, asked, limits in (
            ("Polish my abstract without changing the meaning.", "Polish my abstract", ["without changing the meaning"]),
            ("Do not edit files. Review my paper.", "Review my paper.", ["Do not edit files"]),
            ("論文のイントロを推敲して。数値は変更しないで", "論文のイントロを推敲して。", ["数値は変更しないで"]),
            ("スキルを使わず日本語の文章を推敲して", "日本語の文章を推敲して", ["スキルを使わず"]),
            ("日本語の文章をyomiyasuを使わずに推敲して", "日本語の文章を 推敲して", ["yomiyasuを使わずに"]),
            ("Revise the introduction, not the conclusion", "Revise the introduction,", ["not the conclusion"]),
        ):
            with self.subTest(request=text):
                found = self.reading(text)
                self.assertEqual((found["asked"], found["limits"]), (asked, limits))

    def test_words_that_only_look_like_a_negator_rule_nothing_out(self):
        for text in ("まず論文のイントロを推敲して", "必ず論文のイントロを推敲して", "分野を問わず通じるように論文のイントロを直して", "論文に誤りがないか確認して", "論文を直さないといけない", "論文を直してくれませんか",
                     "Tighten the introduction, not only the first paragraph", "Don't forget to update the abstract", "Why don't you rewrite my introduction?", "The abstract does not say what we found. Rewrite it.", "I can't get the introduction right, please rewrite it."):
            with self.subTest(request=text):
                found = self.reading(text)
                self.assertEqual((found["limits"], found["forbids"]), ([], {"edit": False, "design": False, "reply": False, "skills": []}))

    def test_a_ban_is_told_from_a_limit_by_what_it_protects(self):
        for text, banned in {
            "Do not edit.": True, "Do not edit the paper or its figures.": True, "Leave the .tex file alone.": True, "Do not make changes to the manuscript.": True, "Nothing in the repo may change.": True, "Do not touch the vibe.": True,
            "Do not make changes to the title.": False, "Do not change anything else.": False, "Do not change anything in the methods section.": False, "Do not rewrite it completely.": False, "Do not change it to passive voice.": False,
            "Do not change the spirit of the paper.": False, "Do not touch the code.": False,
            "編集不要": True, "ファイルは触らないで": True, "原稿には手を加えないで": True, "勝手に直すな": True, "雰囲気は変えないで": False, "イントロ以外は変えないで": False, "他は触らないで": False, "大きく変えないで": False, "論文の構成は変えないで": False,
        }.items():
            with self.subTest(request=text):
                self.assertEqual(self.reading(text)["forbids"]["edit"], banned)

    def test_a_ban_on_the_very_thing_that_should_change_is_a_ban(self):
        self.assertTrue(self.reading("Improve my abstract, but do not change the abstract")["forbids"]["edit"])
        self.assertFalse(self.reading("Rewrite the second paragraph of my introduction, but do not change the first paragraph")["forbids"]["edit"])

    def test_which_skills_a_request_refuses(self):
        others = sorted(set(words.load().skills.values()) - {"yomiyasu"})
        for text, refused in {
            "Do not use any skills, including yomiyasu": "all", "スキルは使わないで": "all", "No humanizer and no yomiyasu, please": ["humanizer", "yomiyasu"], "“yomiyasu”なしで": ["yomiyasu"], "Skip $humanizer_academic": ["humanizer_academic"],
            "Do not use any skill except yomiyasu": others, "yomiyasu以外は使わないで": others, "yomiyasuで直して。他のスキルは使わないで": others, "Use yomiyasu": [],
        }.items():
            with self.subTest(request=text):
                self.assertEqual(self.reading(text)["forbids"]["skills"], refused)

    def test_the_object_is_the_noun_that_the_verb_acts_on(self):
        for text, action, about in (
            ("Review my paper on error messages", "review", "paper"), ("Fix the paper upload bug", "change", "software"), ("Fix the paper trail", "change", None), ("Review the code generating Figure 1", "review", "software"),
            ("Fix the English in the error messages", "change", "software"), ("My abstract is too long. Shorten it.", "change", "section"), ("Could you proofread and shorten my abstract?", "polish", "section"),
            ("論文の図を描くコードの変更をレビューして", "review", "software"), ("論文のアプリの図を直して", "change", "figure"), ("論文一覧を直して", "change", "software"), ("イントロが弱いので直して", "change", "section"), ("地図を直して", "change", None),
        ):
            with self.subTest(request=text):
                ask = self.reading(text)["asks"][0]
                self.assertEqual((ask["action"], ask["about"]), (action, about))


if __name__ == "__main__":
    unittest.main()
