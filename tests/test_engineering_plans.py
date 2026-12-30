import tempfile
import unittest

from nstack import router
from nstack.classify import classify
from tests.engineering_plans import FIXTURES, SETUPS, TYPES, playbooks, plans, read, rules, unforced


class EngineeringPlanTests(unittest.TestCase):
    maxDiff = 2000

    def setUp(self):
        self.rules, self.by_type, self.by_request = read((FIXTURES / "engineering_plans.json").read_text(encoding="utf-8"))

    def test_the_plan_of_each_type_is_the_one_of_that_version_in_every_field(self):
        now = plans()
        self.assertEqual(list(self.by_type), list(now))
        for name, plan in self.by_type.items():
            with self.subTest(plan=name):
                self.assertEqual(now[name], plan)

    def test_the_rules_that_choose_a_type_are_those_of_that_version(self):
        self.assertEqual(rules(), self.rules)

    def test_the_plan_of_a_request_without_a_type_is_the_one_of_that_version_in_every_field(self):
        now = unforced()
        self.assertEqual(list(self.by_request), list(now), "record the fixture again after adding a request")
        for request, recorded in self.by_request.items():
            for setup, before, after in zip(SETUPS, recorded, now[request], strict=True):
                with self.subTest(request=request, setup=setup):
                    self.assertEqual(after, before)

    def test_the_hint_names_the_writing_types(self):
        for request, kinds in {
            "Review my manuscript and run the experiments. Do not edit any files.": {"paper-review"}, "論文の誤植を直して。ファイルは編集しないで。": {"paper-draft"}, "Fix the caption of Figure 2": {"paper-figures"},
            "Write a rebuttal": {"paper-revision"}, "この文章を推敲して": {"prose-polish"}, "この論文をブラッシュアップして": {"prose-polish"}, "Brush up my paper": {"prose-polish"},
            "Validate and improve my draft": {"paper-improve"}, "Improve this paper": {"paper-improve"}, "この原稿を検証して改善して": {"paper-improve"},
            "Write the analysis plan for my captioning study": {"paper-plan"}, "字幕の実験を設計したい。実験計画を見て。": {"paper-plan"},
        }.items():
            with self.subTest(request=request):
                self.assertLessEqual(kinds, set(classify(request)["writing_hint"]))
        self.assertNotIn("writing_hint", classify("Fix the crash in the parser"))
        # Rounds are for a request that asks for more than a brush-up, and for a paper.
        for request in ("この論文をブラッシュアップして", "Brush up my paper", "Polish my draft"):
            self.assertNotIn("paper-improve", classify(request)["writing_hint"])
        self.assertNotIn("writing_hint", classify("Validate the input and improve the latency of the parser"))
        self.assertNotIn("writing_hint", classify("Fix the abstract of my paper", "bug-fix"))

    def test_a_request_for_wording_that_reads_less_like_a_model_gets_the_hint_of_the_type_with_that_value(self):
        for request in ("Make my draft in main.tex read less like a model wrote it", "Make the abstract sound less like it was written by an AI", "Remove the AI-sounding phrases from main.tex", "Take the machine wording out of my draft",
                        "main.tex の原稿からAIっぽい言い回しを直して", "原稿のAIっぽい表現を自然に直して", "main.texのAIっぽさを消して", "モデルが書いたような英語を直して", "イントロのAI語を書き直して"):
            with self.subTest(request=request):
                self.assertIn("prose-polish", classify(request)["writing_hint"])
        # What a request says of code or of a picture is no wording of a text.
        for request in ("AIっぽいアイコンを作って", "AIっぽいUIを直して", "Make the loader read the file like a stream", "機械学習のコードを直して", "Fix the crash in parser.py when the file is empty"):
            with self.subTest(request=request):
                self.assertNotIn("writing_hint", classify(request))

    def test_a_request_to_mend_such_wording_is_no_bug_fix(self):
        for request in ("main.tex の原稿からAIっぽい言い回しを直して", "原稿のAIっぽい表現を自然に直して", "論文のAI臭い文章を修正して", "AIっぽさを直して", "モデルが書いたような言い回しだけ直してください",
                        "イントロのLLMっぽい文章を自然な日本語に直して", "AIっぽい文章を人が書いたように直して", "AIっぽい表現を片っ端から直して", "AIっぽい文を短く区切って直して", "AIっぽい部分は元のニュアンス残しつつ直して",
                        "AIっぽい表現は読みにくいので直して", "AIっぽい書き方は読者に嫌われるから直して", "AIっぽい表現は明日提出なので直して", "AIっぽい文章を中学生でも分かるように直して", "AIっぽい文章を直してくれない？", "AIっぽい文章を直してもらえますか"):
            with self.subTest(request=request):
                found = classify(request)
                self.assertEqual((found["task_type"], found["confidence"], found["matched_rules"]), ("investigation", "none", []))
        # Between the text and the verb stands what a program does with the text, or the verb asks for nothing.
        for request in ("AIっぽい文章だけエラーになるので直して", "AIっぽい文章は検出できないので直して", "LLMっぽい表現は警告が出ないから直して", "AIっぽさだけ計算されないため修正して", "AIっぽい文章は表示が不自然なので直して", "AIっぽい文章は長いと落ちるので直して", "AIっぽい文章だけ選ばれないので直して",
                        "AIっぽい文章だけ落ちるの早く直して", "AIっぽい文章だけ文字化け直して", "AIっぽい文章だけ保存されない！直して", "AIっぽい文章だけ固まります直して", "AIっぽい文章も検出できるように直して",
                        "AIっぽい文章を直してもスコアが変わらない", "校正ツールがAIっぽい文章を直してくれないので調べて", "AIっぽい文章を直して保存すると消える"):
            with self.subTest(request=request):
                self.assertEqual(classify(request)["task_type"], "bug-fix")
        # A reason that the pattern does not know leaves the class as it was, and the hint names the type.
        found = classify("AIっぽい英語はおかしいから直して")
        self.assertEqual((found["task_type"], found["writing_hint"]), ("bug-fix", ["prose-polish"]))
        # The object of the verb is code, or the request names a fault too.
        for request in ("AIっぽい文章を検出する機能を直して", "モデルが書いたようなコードを直して", "AIっぽい画面を直して", "言い回しを変換する関数を直して", "AIっぽい言い回しを直して、ビルドのエラーも直して", "AIっぽい文章を直してと頼むと落ちるバグを直して"):
            with self.subTest(request=request):
                self.assertEqual(classify(request)["task_type"], "bug-fix")

    def test_the_flat_form_of_an_availability_record_gives_the_same_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = playbooks(folder)
            providers = {"gstack": False, "pstack": True, "builtin": True}
            for kind in TYPES:
                flat, nested = (router.build_plan("Implement a feature", "engineering", found, "claude", {"type": kind, "state_root": folder})["steps"]
                                for found in ({**providers, "paths": paths}, {"providers": providers, "paths": paths}))
                with self.subTest(kind=kind):
                    self.assertEqual(flat, nested)
                if kind == "feature":
                    step = next(s for s in flat if s["id"] == "implement")
                    self.assertEqual((step["owner"], step["status"]), ("pstack.playbook.feature", "available"))
                    self.assertIn(paths["pstack.playbook.feature"], step["invoke"])


if __name__ == "__main__":
    unittest.main()
