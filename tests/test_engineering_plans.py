import unittest
from pathlib import Path

from tests.engineering_plans import plans, read

RECORDED = Path(__file__).parent / "fixtures/engineering_plans.json"


class EngineeringPlanTests(unittest.TestCase):
    maxDiff = 2000

    def test_each_step_is_the_one_planned_before_the_writing_skills_existed(self):
        before, now = read(RECORDED.read_text()), plans()
        self.assertEqual(list(before), list(now))
        for name, steps in before.items():
            for old, new in zip(steps, now[name], strict=True):
                with self.subTest(plan=name, step=old["id"]):
                    if old["id"] == "paper_review":
                        # The one intended change: the planned skill rstack.paper-review gave way to the writing skills.
                        self.assertIn(new["owner"], ("wstack.paper-writing.review", "builtin.review"))
                        old, new = ({key: step[key] for key in ("capability", "requires", "gates", "stop_before")} for step in (old, new))
                    self.assertEqual(new, old)


if __name__ == "__main__":
    unittest.main()
