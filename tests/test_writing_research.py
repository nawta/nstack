import json
import unittest

from nstack import router
from tests.writing_fixtures import WRITING, WritingCase


class ResearchPaperReviewTests(WritingCase):
    """An installed writing skill changes nothing in a research plan, and the built-in reviewer keeps the paper review."""

    REQUESTS = ("この研究アイデアの新規性を確認して、実験計画を立て、実装し、論文にまとめて", "Run experiments on the paper. Do not use paper-writing.")

    def plans(self):
        return [router.build_plan(request, "research", self.detect(), "claude", {"state_root": self.state}) for request in self.REQUESTS]

    def test_an_installed_writing_skill_changes_nothing_in_a_research_plan(self):
        before = self.plans()
        self.install(*WRITING)
        self.assertEqual(self.plans(), before)
        for plan in before:
            with self.subTest(request=plan["classification"]):
                self.assertEqual(plan["task_type"], "research")
                review = self.step(plan, "paper_review")
                self.assertEqual((review["owner"], review["status"]), ("builtin.review", "degraded"))
                self.assertIn("paper_review: planned skill replaced by builtin.review; result requires manual verification", plan["warnings"])
                self.assertNotIn("wstack", json.dumps(plan))


if __name__ == "__main__":
    unittest.main()
