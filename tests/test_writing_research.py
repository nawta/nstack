import unittest

from nstack import registry, router
from tests.writing_fixtures import WritingCase


class ResearchPaperReviewTests(WritingCase):
    REQUEST = "この研究アイデアの新規性を確認して、実験計画を立て、実装し、論文にまとめて"

    def review(self):
        plan = router.build_plan(self.REQUEST, "research", self.detect(), "claude", {"state_root": self.state})
        self.assertEqual(plan["task_type"], "research")
        return next(s for s in plan["steps"] if s["id"] == "paper_review"), plan

    def test_uses_paper_writing_when_installed_and_builtin_when_not(self):
        step, plan = self.review()
        self.assertEqual((step["owner"], step["status"]), ("builtin.review", "degraded"))
        self.assertEqual(plan["missing_skills"][0]["steps"], ["paper_review"])
        self.install("paper-writing")
        step, plan = self.review()
        self.assertEqual((step["owner"], step["status"], step["side_effects"]), ("wstack.paper-writing.review", "available", []))
        self.assertNotIn("missing_skills", plan)
        self.assertTrue(any("results recorded for this task" in line for line in step["done_when"]))

    def test_placeholder_is_gone(self):
        self.assertIsNone(registry.by_id("rstack.paper-review"))


if __name__ == "__main__":
    unittest.main()
