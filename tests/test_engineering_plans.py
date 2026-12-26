import tempfile
import unittest

from nstack import router
from nstack.classify import classify
from tests.engineering_plans import FIXTURES, TYPES, playbooks, plans, read, rules, unforced


class EngineeringPlanTests(unittest.TestCase):
    maxDiff = 2000

    def setUp(self):
        self.rules, self.by_type, self.by_request = read((FIXTURES / "engineering_plans.json").read_text(encoding="utf-8"))

    def compare(self, before, now):
        for old, new in zip(before, now, strict=True):
            if old["id"] == "paper_review":
                # The one intended change: the planned skill rstack.paper-review gave way to the writing skills.
                self.assertIn(new["owner"], ("wstack.paper-writing.review", "builtin.review"))
                old, new = ({"skipped": step["status"] == "skipped", **{key: step[key] for key in ("capability", "requires", "gates", "stop_before")}} for step in (old, new))
            self.assertEqual(new, old)

    def test_each_step_is_the_one_planned_before_the_writing_skills_existed(self):
        now = plans()
        self.assertEqual(list(self.by_type), list(now))
        for name, steps in self.by_type.items():
            with self.subTest(plan=name):
                self.compare(steps, now[name])

    def test_the_rules_that_choose_a_type_are_those_of_that_version(self):
        self.assertEqual(rules(), self.rules)

    def test_a_request_without_a_type_gets_the_type_the_confidence_and_the_plan_of_that_version(self):
        now = unforced()
        self.assertEqual(list(self.by_request), list(now), "record the fixture again after adding a request")
        for request, (kind, confidence, steps) in self.by_request.items():
            with self.subTest(request=request):
                self.assertEqual(now[request][:2], (kind, confidence))
                self.compare(steps, now[request][2])

    def test_the_hint_names_the_writing_types(self):
        for request, kinds in {
            "Review my manuscript and run the experiments. Do not edit any files.": {"paper-review"}, "論文の誤植を直して。ファイルは編集しないで。": {"paper-draft"}, "Fix the caption of Figure 2": {"paper-figures"},
            "Write a rebuttal": {"paper-revision"}, "この文章を推敲して": {"prose-polish"},
        }.items():
            with self.subTest(request=request):
                self.assertLessEqual(kinds, set(classify(request)["writing_hint"]))
        self.assertNotIn("writing_hint", classify("Fix the crash in the parser"))
        self.assertNotIn("writing_hint", classify("Fix the abstract of my paper", "bug-fix"))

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
