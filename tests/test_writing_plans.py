"""What a plan says for a request: its type, its active steps, what they may edit and who owns them.

Each line of fixtures/writing_plans.tsv is topic, request, expected types and checks, with tabs between them.
Types are joined by |, and a type with a slash also fixes the confidence. That is the result of 9574a9b, the
last commit without writing rules. The checks are:

    edit, noedit    some active step may edit files, or none may
    +step, -step    the step is active, or it is not
    =name, !name    the owner of an active step has this name in it, or no owner has
"""
import unittest
from pathlib import Path

from nstack import cli, request, router
from nstack.classify import WRITING_TYPES
from tests.writing_fixtures import WRITING, WritingCase

ROWS = [(line.split("\t") + [""])[:4] for line in (Path(__file__).parent / "fixtures/writing_plans.tsv").read_text(encoding="utf-8").splitlines()]


class PlanCase(WritingCase):
    def setUp(self):
        super().setUp()
        self.install(*WRITING)
        self.found = self.detect()

    def plan(self, request, **overrides):
        return router.build_plan(request, None, self.found, "claude", {"state_root": self.state, **overrides})

    def active(self, plan):
        return {step["id"]: step for step in plan["steps"] if step["status"] not in ("skipped", "blocked")}

    def edits(self, plan):
        return [name for name, step in self.active(plan).items() if "edits_files" in step.get("side_effects", [])]


class RequestTests(PlanCase):
    def holds(self, check, steps):
        owners, edits = " ".join(step["owner"] for step in steps.values()), any("edits_files" in step.get("side_effects", []) for step in steps.values())
        if check in ("edit", "noedit"):
            return edits == (check == "edit")
        sign, name = check[0], check[1:]
        return {"+": name in steps, "-": name not in steps, "=": name in owners, "!": name not in owners}[sign]

    def check(self, topic):
        rows = [row for row in ROWS if row[0] == topic]
        self.assertGreater(len(rows), 20)
        for _, text, types, checks in rows:
            with self.subTest(request=text):
                plan = self.plan(text)
                found, confidence = plan["task_type"], plan["classification"]["confidence"]
                self.assertIn(f"{found}/{confidence}" if "/" in types else found, types.split("|"))
                for check in checks.split():
                    self.assertTrue(self.holds(check, self.active(plan)), f"{check}: {[(name, step['owner'], step.get('side_effects')) for name, step in self.active(plan).items()]}")

    def test_a_ban_on_edits_leaves_no_step_that_edits(self):
        self.check("ban")

    def test_a_fact_about_a_file_or_a_permission_is_no_ban(self):
        self.check("allowed")

    def test_a_limit_on_the_edit_keeps_the_edit(self):
        self.check("limit")

    def test_a_question_about_a_figure_is_an_audit_and_a_change_is_a_design(self):
        self.check("figure")

    def test_a_refused_skill_owns_no_step(self):
        self.check("refused")

    def test_yomiyasu_runs_when_the_request_names_it_or_polishes_with_a_skill(self):
        self.check("asked")

    def test_a_reply_a_check_of_a_reply_and_a_revision_have_different_steps(self):
        self.check("reply")

    def test_software_work_keeps_its_type_and_confidence_whatever_it_is_about(self):
        self.check("software")

    def test_a_paper_about_software_is_a_paper(self):
        self.check("topic")

    def test_the_language_of_the_text_picks_the_editor(self):
        self.check("language")

    def test_plain_writing_requests(self):
        self.check("plain")


class BriefTests(PlanCase):
    def test_every_step_quotes_the_limits_of_the_request(self):
        plan = self.plan("Tighten the introduction of my paper; do not touch the citations. Never change the author names.")
        self.assertEqual(self.edits(plan), ["draft"])
        for step in self.active(plan).values():
            self.assertIn('"do not touch the citations"; "Never change the author names"', step["brief"])
        self.assertNotIn("limits", self.active(self.plan("Tighten the introduction of my paper"))["draft"]["brief"])

    def test_an_edit_that_nobody_asked_for_becomes_a_proposal(self):
        for text in ("Suggest a shorter title for my paper", "論文のタイトル案を出して"):
            with self.subTest(request=text):
                step = self.active(self.plan(text))["draft"]
                self.assertEqual((step["side_effects"], step["evidence"]), ([], ["review_findings"]))
                self.assertIn("leave every file unchanged", step["brief"])

    def test_the_concern_table_and_the_reply_have_their_own_instructions(self):
        drafted, checked = self.active(self.plan("Draft a response to the reviewers")), self.active(self.plan("Check our response to the reviewers"))
        for steps in (drafted, checked):
            self.assertIn("concern table only. Write no reply text", steps["concerns"]["invoke"])
        self.assertIn("write the reply text", drafted["response"]["invoke"])
        self.assertIn("Write the reply", drafted["response"]["brief"])
        self.assertIn("check the user's existing reply", checked["response"]["invoke"])
        self.assertIn("Do not write a new reply", checked["response"]["brief"])
        self.found = self.detect("cursor")
        fallback = self.active(self.plan("Check our response to the reviewers"))["response"]
        self.assertEqual(fallback["owner"], "builtin.paper-check")
        self.assertIn("Do not write a new reply", fallback["brief"])


class ConfidenceTests(PlanCase):
    def confidence(self, text):
        found = self.plan(text)["classification"]
        return found["task_type"], found["confidence"]

    def test_a_request_with_a_writing_part_and_a_software_part_is_uncertain(self):
        for text, kind in {"Review my paper and fix the crash in the parser": "paper-review", "論文のイントロを直して、ビルドスクリプトのバグも直して": "paper-draft",
                           "My paper's intro has a broken argument, can you help?": "bug-fix"}.items():
            with self.subTest(request=text):
                self.assertEqual(self.confidence(text), (kind, "low"))
        self.assertEqual(self.confidence("Review my paper and list the typos"), ("paper-review", "high"))


class HostRestrictionTests(PlanCase):
    TEXT = "Polish the English in my paper"

    def test_no_edit_turns_every_editing_step_into_a_proposal(self):
        self.assertEqual(self.edits(self.plan(self.TEXT)), ["polish"])
        for kind in WRITING_TYPES:
            with self.subTest(kind=kind):
                self.assertEqual(self.edits(self.plan("Fix Figure 1 and polish the whole paper with yomiyasu", type=kind, no_edit=True)), [])

    def test_without_keeps_a_skill_out(self):
        for without, owner in (([], "wstack.humanizer_academic"), (["humanizer_academic"], "wstack.paper-writing.write"), (["humanizer_academic", "paper-writing", "humanizer"], "builtin.write")):
            with self.subTest(without=without):
                self.assertEqual(self.active(self.plan(self.TEXT, without=without))["polish"]["owner"], owner)

    def test_the_flags_never_lift_a_restriction_of_the_request(self):
        plan = self.plan(self.TEXT + ". Do not edit the file and do not use humanizer_academic.", no_edit=False, without=["humanizer"])
        self.assertEqual(self.edits(plan), [])
        self.assertEqual(self.active(plan)["polish"]["owner"], "wstack.paper-writing.write")
        self.assertEqual(request.restrict(request.read("Polish my abstract without any skills"), without=["yomiyasu"])["forbids"]["skills"], "all")

    def test_the_command_line_takes_both_flags(self):
        args = cli.parser().parse_args(["plan", self.TEXT, "--no-save", "--no-edit", "--without", "humanizer_academic", "--without", "paper-writing"])
        plan, code = cli.run(args)
        self.assertEqual((code, self.edits(plan), self.active(plan)["polish"]["owner"]), (0, [], "wstack.humanizer"))
        with self.assertRaisesRegex(ValueError, "Unknown writing skill: nope"):
            self.plan(self.TEXT, without=["nope"])

    def test_no_edit_says_when_it_cannot_help(self):
        self.assertIn("--no-edit has no effect on a bug-fix plan", self.plan("Fix the parser bug", no_edit=True)["warnings"][-1])
        self.assertEqual(self.plan("Fix the parser bug")["warnings"], [])

    def test_the_skill_tells_the_host_to_compare_the_plan_with_the_request(self):
        first = next(line for line in (Path(__file__).resolve().parents[1] / "skills/nstack/SKILL.md.tmpl").read_text(encoding="utf-8").splitlines() if line.startswith("1. "))
        for words in ("compare the plan", "--no-edit", "--without <skill>", "--type <type>"):
            self.assertIn(words, first)


if __name__ == "__main__":
    unittest.main()
