import tempfile
import unittest
from pathlib import Path

from nstack import router
from tests.engineering_plans import TYPES, playbooks, plans, read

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
