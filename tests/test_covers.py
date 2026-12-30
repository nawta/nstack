"""What a child may do with what its parent was given: every value of every field, every way to save a child."""
import copy
import functools
import itertools
import json
import unittest
from unittest.mock import patch

from nstack import policy, reading, registry, router, state
from nstack.classify import WRITING_TYPES
from tests.test_task_rule import RuleCase
from tests.writing_fixtures import least

# The work that each value stands for, from the most to the least. A value covers itself and what stands after it in one of these lines.
LINES = {
    "text": ["rebuild edit plain propose feedback none"],
    "polish": ["rebuild edit plain propose feedback none"],
    "manuscript": ["revise propose none"],
    "figures": ["design propose audit none"],
    # A new reply is not a changed version of the old one.
    "reply": ["rewrite check none", "draft check none"],
    "layout": ["yes no"],
    "compare": ["yes no"],
    "session": ["yes no"],
}
# These say what the text is and where the work stands. A child says it for its own part.
DESCRIBE = {"language", "document", "stage"}


def covers(field, above, below):
    return field in DESCRIBE or any(line.index(above) <= line.index(below) for line in map(str.split, LINES[field]) if above in line and below in line)


class CoversTests(RuleCase):
    def setUp(self):
        super().setUp()
        # The registry does not change here, and most of the time of a plan goes into reading it.
        cached = patch.object(registry, "load", functools.cache(registry.load))
        cached.start()
        self.addCleanup(cached.stop)

    def said(self, field, value):
        return {field: value, **({"use": ["humanizer_academic"]} if value == "rebuild" else {})}

    def test_the_table_has_every_field_that_allows_work_and_every_value(self):
        self.assertEqual({field for fields in reading.FIELDS.values() for field in fields} - set(reading.COVERS), DESCRIBE)
        for field, covered in reading.COVERS.items():
            values = {value for fields in reading.FIELDS.values() for value in fields.get(field, ())}
            with self.subTest(field=field):
                self.assertLessEqual(values, set(covered))
                self.assertEqual({(above, below) for above in covered for below in covered[above]}, {(above, below) for above in covered for below in covered if covers(field, above, below)})

    def test_a_child_asks_for_the_work_of_its_parent_or_for_less(self):
        pairs = refused = 0
        for kind in WRITING_TYPES:
            for field, values in reading.FIELDS[kind].items():
                for above, below in itertools.product(values, values):
                    parent = state.create(self.plan(kind, "the paper", found=self.found, **self.said(field, above)), "the paper")
                    # An edit needs the step that makes it. Any other step stands for the reading of its task.
                    steps = [step for step in parent["selected_skills"] if step["status"] != "skipped"]
                    step = next((step for step in steps if below in reading.EDITING and step.get("grant") == field), steps[0])["id"]
                    plan = self.plan(kind, found=self.found, **self.said(field, below))
                    pairs += field not in DESCRIBE
                    with self.subTest(kind=kind, field=field, parent=above, child=below):
                        if covers(field, above, below):
                            policy.check_child(plan, parent, step)
                            continue
                        refused += 1
                        with self.assertRaises(policy.PolicyConflict) as caught:
                            policy.check_child(plan, parent, step)
                        if below not in reading.EDITING:
                            for part in (f"The child says {field} = {below}", f"the reading of its parent says {field} = {above}", f"--supersedes {parent['task_id']}"):
                                self.assertIn(part, str(caught.exception))
        self.assertGreater(refused, pairs // 4)

    def test_a_child_of_another_type_is_compared_by_the_work_and_not_by_the_name_of_the_field(self):
        feedback, academic = {"text": "feedback"}, {"use": ["humanizer_academic"]}
        for above, said, step, kind, changes, allowed in (
            # New text, by whatever plan, is more than feedback.
            ("prose-polish", feedback, "polish_feedback", "prose-polish", {}, False),
            ("prose-polish", feedback, "polish_feedback", "paper-draft", {}, False),
            ("prose-polish", feedback, "polish_feedback", "prose-polish", feedback, True),
            ("paper-draft", {"text": "edit", "polish": "feedback"}, "polish_feedback", "prose-polish", {}, False),
            ("paper-draft", {"text": "edit", "polish": "feedback"}, "polish_feedback", "prose-polish", feedback, True),
            # What a polishing plan calls `text`, a draft calls `polish`.
            ("paper-draft", {"polish": "edit"}, "polish", "prose-polish", {"text": "edit"}, True),
            ("paper-draft", {"text": "edit", "polish": "propose"}, "polish", "prose-polish", {"text": "edit"}, False),
            ("paper-draft", {"polish": "edit", "language": "en"}, "polish", "prose-polish", {"text": "plain", "language": "en"}, True),
            ("paper-draft", {"text": "edit", "polish": "plain", "language": "en"}, "polish", "prose-polish", {"text": "edit", "language": "en"}, False),
            ("paper-draft", {"polish": "rebuild", **academic}, "polish", "prose-polish", {"text": "rebuild", **academic}, True),
            ("prose-polish", {}, "polish", "paper-draft", {"polish": "propose"}, True),
            ("prose-polish", feedback, "polish_feedback", "paper-draft", {"polish": "propose"}, False),
            # A draft without polishing is still work on its text.
            ("paper-draft", {"text": "edit"}, "claims", "prose-polish", {}, True),
            ("paper-draft", {"text": "edit"}, "claims", "paper-draft", {"polish": "propose"}, False),
            # The rounds that improve a text are work on its wording, as a polish is.
            ("paper-draft", {"text": "edit", "polish": "feedback"}, "polish_feedback", "paper-improve", {}, False),
            ("paper-draft", {"text": "edit", "polish": "propose"}, "polish", "paper-improve", {}, True),
            ("paper-improve", {}, "improve", "prose-polish", {}, True),
            ("paper-improve", {}, "improve", "paper-improve", {"layout": "yes"}, False),
            ("paper-improve", {"layout": "yes"}, "improve", "paper-improve", {"layout": "yes"}, True),
            # A study plan is not the text of a paper, and in chat neither changes a file.
            ("paper-plan", {"text": "edit"}, "plan", "paper-draft", {"text": "edit"}, False),
            ("paper-draft", {"text": "edit"}, "draft", "paper-plan", {"text": "edit"}, False),
            ("paper-plan", {"text": "edit"}, "plan", "paper-plan", {"text": "edit"}, True),
            ("paper-plan", {}, "plan", "paper-plan", {"text": "edit"}, False),
            # A field that the parent does not have.
            ("paper-draft", {}, "claims", "paper-review", {}, True),
            ("paper-draft", {}, "claims", "paper-review", {"compare": "yes"}, False),
            ("paper-draft", {}, "claims", "paper-review", {"session": "yes"}, False),
            ("paper-draft", {"text": "edit"}, "draft", "paper-revision", {"manuscript": "propose"}, False),
            ("paper-review", {}, "review", "paper-revision", {"reply": "check"}, False),
            ("paper-review", {}, "review", "prose-polish", {}, True),
            ("paper-review", {}, "review", "prose-polish", feedback, True),
            ("paper-figures", {"figures": "design"}, "design", "paper-draft", {"layout": "yes"}, False),
            # The figure audit of a review has a step and no field.
            ("paper-review", {}, "figures", "paper-figures", {"figures": "audit"}, True),
            ("paper-review", {}, "figures", "paper-figures", {"figures": "propose"}, False),
            ("paper-review", {}, "review", "paper-figures", {"figures": "audit"}, False),
        ):
            with self.subTest(parent=above, says=said, step=step, child=kind, asks=changes):
                parent = self.task(above, **said)
                code, task, error = self.child(parent, step, kind, **changes)
                self.assertEqual(code, 0 if allowed else 2, error)
                if not allowed:
                    self.assertRegex(error, "The child says|would edit files")

    def test_a_child_names_only_the_skills_that_its_parent_names(self):
        # Nobody asked for yomiyasu here, and it runs only on request.
        parent = self.task(language="ja", text="edit")
        code, _, error = self.child(parent, "polish", request="Polish line 1", language="ja", text="edit", use=["yomiyasu"])
        self.assertEqual(code, 2)
        self.assertIn("The child says skills.use = yomiyasu, and the reading of its parent says none", error)
        child = self.child(parent, "polish", request="Polish line 1", language="ja", text="edit")[1]
        self.assertEqual(self.replace(child, "Polish line 1", language="ja", text="edit", use=["yomiyasu"])[0], 2)
        self.assertEqual(self.saved(child, "polish")["owner"], "builtin.write")
        parent = self.task(language="ja", text="edit", use=["yomiyasu", "humanizer"])
        for use, owner in ((["yomiyasu"], "wstack.yomiyasu"), ([], "builtin.write")):
            with self.subTest(use=use):
                code, child, error = self.child(parent, "polish", language="ja", text="edit", use=use)
                self.assertEqual((code, error, self.saved(child, "polish")["owner"]), (0, "", owner))
                state.close(child, "next case")

    def test_a_child_names_only_the_reviewers_that_its_parent_names(self):
        names = ("claude", "codex", "gemini")
        for above, below in itertools.product([list(some) for count in range(1, 4) for some in itertools.combinations(names, count)], repeat=2):
            with self.subTest(parent=above, child=below):
                parent = self.task("paper-improve", panel=above)
                code, task, error = self.child(parent, "panel", "paper-review", panel=below)
                self.assertEqual(code, 0 if set(below) <= set(above) else 2, error)
                if code:
                    more = ", ".join(name for name in below if name not in above)
                    self.assertIn(f"The child says panel = {more}, and the reading of its parent says {', '.join(above)}. Take it out of panel.", error)
                state.close(parent, "next case")

    def test_a_plan_that_replaces_a_child_is_compared_with_the_same_parent(self):
        parent = self.task("paper-review", request="Review draft. Do not compare with other papers.", limits=["Do not compare with other papers."])
        child = self.child(parent, "rubric", "paper-review", request="Check the first part")[1]
        for changes in ({"layout": "yes"}, {"compare": "yes"}, {"layout": "yes", "compare": "yes"}, {"session": "yes"}):
            for options in ((), ("--no-save",)):
                with self.subTest(reading=changes, options=options):
                    code, _, error = self.replace(child, "Check the first part", *options, kind="paper-review", **changes)
                    self.assertEqual(code, 2)
                    self.assertIn(f"The child says {next(iter(changes))} = yes", error)
        self.assertEqual(state.get(child)["status"], "active")
        self.assertEqual(self.replace(child, "Check the first part", kind="paper-review")[0], 0)


class SaveTests(RuleCase):
    """A caller of the Python functions gets the answer of the command line."""

    REQUEST = "Polish line 1"

    def built(self, parent=None, **changes):
        return router.build_plan(self.REQUEST, None, self.found, "claude", {"type": "prose-polish", "reading": least("prose-polish", **changes), "state_root": self.state, "parent": parent})

    def test_a_plan_that_was_built_without_its_parent_is_not_saved(self):
        for label, said, changes in (("a limit", {"request": "Polish my text. Keep the title.", "limits": ["Keep the title."]}, {}), ("a refused skill", {"refuse": ["humanizer"]}, {"language": "en"}), ("every skill", {"refuse": "all"}, {"language": "en"}),
                                     ("the text around a limit", {"request": "Polish my text. Keep the title. And the names.", "limits": ["Keep the title."]}, {})):
            parent = self.task(**said)
            child = self.child(parent, "polish", request=self.REQUEST, **changes)[1]
            before = state.every()
            for named in ((), (parent, "polish")):
                with self.subTest(parent=label, named=bool(named)), self.assertRaisesRegex(policy.PolicyConflict, "Step polish does not keep the limits and the refused skills of its parent"):
                    state.save({**self.built(**changes), "supersedes": child}, self.REQUEST, *named)
            self.assertEqual(state.every(), before)
            with self.subTest(parent=label, built="with it"):
                item = state.save({**self.built(state.get(parent), **changes), "supersedes": child}, self.REQUEST)
                self.assertEqual((item["parent_task"], item["parent_step"]), (parent, "polish"))
                self.assertEqual(self.cli("step", "start", item["task_id"], "polish"), (0, ""))
            state.close(item["task_id"], "next case")

    def test_a_skill_that_the_parent_refuses_is_ruled_out_in_every_step_of_the_child_also_when_nothing_is_installed(self):
        nothing = {"providers": {"builtin": True}}
        for kind, step, skill, changes, name in (("paper-review", "review", "paper-writing", {}, "packet"), ("paper-figures", "design", "figures4papers", {"figures": "design"}, "draw")):
            parent = self.task(kind, refuse=[skill], **changes)
            alone, below = (router.build_plan(self.REQUEST, None, nothing, "claude", {"type": kind, "reading": least(kind, **changes), "state_root": self.state, "parent": above}) for above in (None, state.get(parent)))
            with self.subTest(refused=skill):
                # No step of either plan has the refused skill as its owner, so only the invocations tell them apart.
                self.assertEqual({item["provider"] for item in (*self.active(alone).values(), *self.active(below).values())}, {"builtin"})
                with self.assertRaisesRegex(policy.PolicyConflict, "does not keep the limits and the refused skills of its parent"):
                    state.save(alone, self.REQUEST, parent, step)
                task = state.save(below, self.REQUEST, parent, step)["task_id"]
                self.assertIn(reading.RULED_OUT[skill], self.saved(task, name)["invoke"])
                self.assertNotIn("packet command", self.saved(task, name)["invoke"])
            state.close(parent, "next case")
            state.close(task, "next case")

    def test_a_reading_that_its_caller_changes_after_the_plan_was_built_changes_no_plan(self):
        parent = self.task("paper-improve", target="ours.tex", panel=["claude"])
        given = least("paper-improve", target="other.tex", panel=["gemini"], refuse=["humanizer"])
        plan = router.build_plan(self.REQUEST, None, self.found, "claude", {"type": "paper-improve", "reading": given, "state_root": self.state})
        built = copy.deepcopy(plan)
        given.update(target="ours.tex", panel=["claude"])
        given["skills"]["refuse"].clear()
        self.assertEqual(plan, built)
        with self.assertRaisesRegex(policy.PolicyConflict, "works on the target of its parent"):
            state.save(plan, self.REQUEST, parent, "panel")
        # The same change in the plan itself leaves the brief and the command of the panel as they were rendered.
        plan["reading"].update(target="ours.tex", panel=["claude"])
        self.assertIn("--reviewer gemini", self.step(plan, "panel")["invoke"])
        with self.assertRaisesRegex(policy.PolicyConflict, "This plan was changed after it was built"):
            state.save(plan, self.REQUEST, parent, "panel")
        self.assertEqual(list(state.every()), [parent])

    def test_a_writing_plan_is_saved_only_as_this_version_built_it(self):
        def step(**changes): return lambda plan: self.step(plan, "panel").update(changes)
        def built():
            return self.plan("paper-review", self.REQUEST, found=self.found, panel=["claude"])

        def earlier(plan):
            with patch.object(reading, "RULES", reading.RULES - 1):
                plan.update(built())

        changed, other_rules = "This plan was changed after it was built, or it was built for another request", f"This plan was built by other rules for writing plans than the ones of this version, number {reading.RULES}"
        for label, change, says in (
            ("a preview without a stamp", lambda plan: plan.pop("stamp"), other_rules), ("a preview of an earlier number", earlier, other_rules),
            ("a plan without a reading", lambda plan: plan.pop("stamp") and plan.pop("reading"), other_rules), ("another reviewer in the reading", lambda plan: plan["reading"].update(panel=["gemini"]), changed),
            ("another command", step(invoke="Send it"), changed), ("another brief", step(brief=""), changed), ("no gate", step(gates=[]), changed), ("a step that is skipped", step(status="skipped"), changed), ("another host", lambda plan: plan.update(host="codex"), changed),
        ):
            for way in (state.save, state.create):
                plan = built()
                change(plan)
                with self.subTest(change=label, way=way.__name__), self.assertRaisesRegex(policy.PolicyConflict, says):
                    way(plan, self.REQUEST)
        with self.assertRaisesRegex(policy.PolicyConflict, changed):
            state.save(built(), "Polish line 2")
        self.assertEqual(state.every(), {})
        # A plan that was printed and read again is the same plan, and what the caller adds is no change of it.
        for way in (state.save, state.create):
            item = way({**json.loads(json.dumps(built())), "supersedes": None, "task_id": None}, self.REQUEST)
            self.assertEqual((item["rules"], item["reading"]["panel"]), (reading.RULES, ["claude"]))
        # An engineering plan has no reading and no stamp.
        plan = router.build_plan("Look at the pipeline", None, self.found, "claude", {"type": "feature", "state_root": self.state})
        self.assertNotIn("stamp", plan)
        self.assertIsNone(state.save(plan, "Look at the pipeline")["rules"])

    def test_a_plan_without_a_stamp_is_not_saved_when_a_step_names_its_side_effects(self):
        for way in (state.save, state.create):
            plan = router.build_plan("Look at the pipeline", None, self.found, "claude", {"type": "feature", "state_root": self.state})
            self.step(plan, "implement")["side_effects"] = []
            with self.subTest(way=way.__name__), self.assertRaisesRegex(policy.PolicyConflict, "names its side effects"):
                way(plan, "Look at the pipeline")
        self.assertEqual(state.every(), {})

    def test_the_other_checks_of_a_child_hold_here_too(self):
        parent = self.task(text="edit", target="abstract.tex")
        for label, plan in (("another target", self.built(text="edit", target="appendix.tex")), ("more work", self.built(text="rebuild", use=["humanizer_academic"], target="abstract.tex")),
                            ("no reading", router.build_plan(self.REQUEST, None, self.found, "claude", {"type": "feature", "state_root": self.state}))):
            with self.subTest(child=label), self.assertRaises(policy.PolicyConflict):
                state.save(plan, self.REQUEST, parent, "polish")
        with self.assertRaisesRegex(ValueError, "cannot replace the parent of the new task"):
            state.save({**self.built(text="edit", target="abstract.tex"), "supersedes": parent}, self.REQUEST, parent, "polish")
        self.assertEqual(list(state.every()), [parent])

    def test_a_task_that_is_saved_next_to_the_others_replaces_none(self):
        parent = self.task(refuse="all")
        child = self.child(parent, "polish", request=self.REQUEST)[1]
        self.assertIsNone(state.create({**self.built(), "supersedes": child}, self.REQUEST)["supersedes"])
        self.assertEqual(self.cli("step", "start", child, "polish"), (0, ""))


if __name__ == "__main__":
    unittest.main()
