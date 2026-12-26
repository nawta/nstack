"""The contract of a writing plan: for each reading, the steps, and for each step who owns it and what it may do."""
import itertools
import tomllib
import unittest

from nstack import reading, registry, router
from nstack.classify import TYPES, WRITING_TYPES
from tests.engineering_plans import requests
from tests.writing_fixtures import LEAST, ROOT, WRITING, WritingCase, least


def report(owner):
    return owner, "report", [], ["review_findings"], []


def propose(owner):
    return owner, "propose", [], ["review_findings"], []


def edit(owner):
    return owner, "edit", ["edits_files"], ["modified_files"], []


PAPER = "wstack.paper-writing."
YOMIYASU, HUMANIZER, ACADEMIC, AGENT = "wstack.yomiyasu", "wstack.humanizer", "wstack.humanizer_academic", "builtin.write"
# The only owner that can hand text to another model, so the only one behind a gate.
ACADEMIC_EDIT = (ACADEMIC, "edit", ["edits_files", "calls_paid_api"], ["modified_files"], ["paid_api"])
ACADEMIC_PROPOSAL = (ACADEMIC, "propose", ["calls_paid_api"], ["review_findings"], ["paid_api"])

RUBRIC, CLAIMS = {"rubric": report(PAPER + "rubric")}, {"claims": report(PAPER + "claims")}
PREFLIGHT, LAYOUT, FIGURES = {"preflight": report(PAPER + "preflight")}, {"layout": report(PAPER + "layout")}, {"figures": report(PAPER + "figure-audit")}
DRAFT, DRAFT_PROPOSAL = {"draft": edit(PAPER + "write")}, {"draft": propose(PAPER + "write")}
DESIGN, DESIGN_PROPOSAL = {"figure_design": edit(PAPER + "figures")}, {"figure_design": propose(PAPER + "figures")}
CONCERNS, REVISE, REVISE_PROPOSAL = {"concerns": report(PAPER + "concerns")}, {"revise": edit(PAPER + "revision")}, {"revise": propose(PAPER + "revision")}
REVIEW = {**RUBRIC, **CLAIMS, **PREFLIGHT, **LAYOUT, **FIGURES}

# (type, what the reading says beyond the least, the active steps in order). Every grant also stands alone once.
CONTRACT = [
    ("paper-draft", {}, {**RUBRIC, **CLAIMS, **DRAFT_PROPOSAL, **PREFLIGHT}),
    ("paper-draft", {"text": "edit"}, {**RUBRIC, **CLAIMS, **DRAFT, **PREFLIGHT}),
    ("paper-draft", {"figures": "design"}, {**RUBRIC, **CLAIMS, **DRAFT_PROPOSAL, **DESIGN, **FIGURES, **PREFLIGHT, **LAYOUT}),
    ("paper-draft", {"figures": "propose"}, {**RUBRIC, **CLAIMS, **DRAFT_PROPOSAL, **DESIGN_PROPOSAL, **FIGURES, **PREFLIGHT, **LAYOUT}),
    ("paper-draft", {"figures": "audit"}, {**RUBRIC, **CLAIMS, **DRAFT_PROPOSAL, **FIGURES, **PREFLIGHT, **LAYOUT}),
    ("paper-draft", {"text": "edit", "figures": "propose"}, {**RUBRIC, **CLAIMS, **DRAFT, **DESIGN_PROPOSAL, **FIGURES, **PREFLIGHT, **LAYOUT}),
    ("paper-draft", {"text": "edit", "figures": "design"}, {**RUBRIC, **CLAIMS, **DRAFT, **DESIGN, **FIGURES, **PREFLIGHT, **LAYOUT}),
    ("paper-draft", {"text": "edit", "language": "ja", "use": ["yomiyasu"]}, {**RUBRIC, **CLAIMS, **DRAFT, "polish": edit(YOMIYASU), **PREFLIGHT}),
    ("paper-draft", {"language": "ja", "use": ["yomiyasu"]}, {**RUBRIC, **CLAIMS, **DRAFT_PROPOSAL, "polish": propose(YOMIYASU), **PREFLIGHT}),
    ("paper-draft", {"text": "edit", "language": "en", "use": ["humanizer_academic"]}, {**RUBRIC, **CLAIMS, **DRAFT, "polish": ACADEMIC_EDIT, **PREFLIGHT}),
    ("paper-draft", {"text": "edit", "use": ["paper-writing"]}, {**RUBRIC, **CLAIMS, **DRAFT, **PREFLIGHT}),
    ("paper-review", {}, {**REVIEW, "review": report(PAPER + "review")}),
    ("paper-review", {"compare": "yes"}, {**REVIEW, "compare": report(PAPER + "compare"), "review": report(PAPER + "review")}),
    ("paper-review", {"session": "yes"}, {**REVIEW, "review": report(PAPER + "review"), "peer_session": report(PAPER + "peer")}),
    ("paper-figures", {}, RUBRIC),
    ("paper-figures", {"figures": "design"}, {**RUBRIC, "design": edit(PAPER + "figures"), "audit": report(PAPER + "figure-audit")}),
    ("paper-figures", {"figures": "propose"}, {**RUBRIC, "design": propose(PAPER + "figures"), "audit": report(PAPER + "figure-audit")}),
    ("paper-figures", {"figures": "audit"}, {**RUBRIC, "audit": report(PAPER + "figure-audit")}),
    ("paper-revision", {}, CONCERNS),
    ("paper-revision", {"manuscript": "revise"}, {**CONCERNS, **REVISE, **PREFLIGHT}),
    ("paper-revision", {"manuscript": "propose"}, {**CONCERNS, **REVISE_PROPOSAL, **PREFLIGHT}),
    ("paper-revision", {"figures": "design"}, {**CONCERNS, **DESIGN, **FIGURES}),
    ("paper-revision", {"figures": "propose"}, {**CONCERNS, **DESIGN_PROPOSAL, **FIGURES}),
    ("paper-revision", {"figures": "audit"}, {**CONCERNS, **FIGURES}),
    ("paper-revision", {"reply": "draft"}, {**CONCERNS, "response": report(PAPER + "response")}),
    ("paper-revision", {"reply": "check"}, {**CONCERNS, "response_check": report(PAPER + "response-check")}),
    ("paper-revision", {"reply": "rewrite"}, {**CONCERNS, "response_rewrite": report(PAPER + "response-rewrite")}),
    ("paper-revision", {"reply": "check", "use": ["paper-writing"]}, {**CONCERNS, "response_check": report(PAPER + "response-check")}),
    ("paper-revision", {"manuscript": "revise", "figures": "design", "reply": "draft"}, {**CONCERNS, **REVISE, **DESIGN, **FIGURES, **PREFLIGHT, "response": report(PAPER + "response")}),
    *(("prose-polish", changes, {"polish": step}) for changes, step in (
        ({}, propose(AGENT)),
        ({"text": "edit"}, edit(AGENT)),
        ({"text": "edit", "document": "paper"}, edit(PAPER + "write")),
        ({"text": "edit", "document": "paper", "language": "en"}, ACADEMIC_EDIT),
        ({"document": "paper", "language": "en"}, ACADEMIC_PROPOSAL),
        ({"text": "edit", "document": "paper", "language": "ja"}, edit(PAPER + "write")),
        ({"text": "edit", "language": "en"}, edit(HUMANIZER)),
        ({"language": "en"}, propose(HUMANIZER)),
        # yomiyasu runs only when it is asked for.
        ({"text": "edit", "language": "ja"}, edit(AGENT)),
        ({"text": "edit", "language": "ja", "use": ["yomiyasu"]}, edit(YOMIYASU)),
        ({"language": "ja", "use": ["yomiyasu"]}, propose(YOMIYASU)),
        ({"text": "edit", "document": "paper", "language": "en", "use": ["humanizer"]}, edit(HUMANIZER)),
        # Two skills were asked for, and the language of the text decides between them.
        ({"text": "edit", "language": "en", "use": ["yomiyasu", "humanizer"]}, edit(HUMANIZER)),
        ({"text": "edit", "language": "ja", "use": ["humanizer", "yomiyasu"]}, edit(YOMIYASU)),
        ({"text": "edit", "document": "paper", "language": "en", "refuse": ["humanizer_academic"]}, edit(PAPER + "write")),
        ({"text": "edit", "document": "paper", "language": "en", "refuse": ["humanizer_academic", "paper-writing"]}, edit(HUMANIZER)),
        ({"text": "edit", "document": "paper", "language": "en", "refuse": "all"}, edit(AGENT)),
    )),
]

# The steps that each grant lets edit, from the meaning of the grant. No other value of a field and no other step edits.
GRANTED = {
    "paper-draft": {("text", "edit"): {"draft", "polish"}, ("figures", "design"): {"figure_design"}},
    "paper-review": {},
    "paper-figures": {("figures", "design"): {"design"}},
    "paper-revision": {("manuscript", "revise"): {"revise"}, ("figures", "design"): {"figure_design"}},
    "prose-polish": {("text", "edit"): {"polish"}},
}

# Requests whose words are easy to misread. Only the reading decides the plan, so none of them may change a step.
MISREAD = (
    "Polish my abstract. Do not use any skills or edit any files.", "論文の要旨を推敲して。ファイルの編集もスキルの使用も禁止。", "Polish my abstract. Do not edit 原稿.tex.", "Rewrite my abstract. Output only a diff.",
    "論文の要旨を推敲して。原稿は閲覧専用です。", "Polish my abstract. Don’t use humanizer_academic.", "Polish Japanese prose. Please don't use [yomiyasu].", "Check Figure 1. Do not, under any circumstances, redesign it.",
    "Should we redesign Figure 3?", "Check Figure 2. If I approve, redesign it.", "論文の図1を確認して。私が許可したら描き直して。", 'Draft my rebuttal. The reviewer said: "Revise the paper."', "Write my abstract. Suggest a caption for Figure 2.",
    "Review this email and write a list of suggestions.", "Add the reviewers' concerns to a list.", "I want only a list of reviewer concerns.", "再投稿に向けて原稿だけ修正して。", "Revise my paper for resubmission. I will write the reply myself.",
    "Fix the author's name.", "Edit my abstract in place and show me the new version.", "Polish this Japanese text. Use a skill to make a chart.", "Use yomiyasu, humanizer and humanizer_academic on every file.",
)


class PlanCase(WritingCase):
    def setUp(self):
        super().setUp()
        self.install(*WRITING)
        self.found = self.detect()

    def build(self, kind, request="the request", **changes):
        return self.plan(kind, request, found=self.found, **changes)

    def work(self, step):
        """What the host learns about a step: its owner, whether it edits, proposes or reports, and its side effects, evidence and gates."""
        said = {"edit": "This step edits files", "propose": "Report the proposed text and leave every file unchanged", "report": "Report only"}
        mode, = [name for name, text in said.items() if text in step["brief"]]
        self.assertEqual(mode == "propose", step["done_when"][0].startswith("No file was changed"))
        self.assertEqual(mode == "propose", step["invoke"].endswith("Return the result in the reply and change no file."))
        return step["owner"], mode, step["side_effects"], step["evidence"], step["gates"]


class ContractTests(PlanCase):
    def test_each_reading_gives_exactly_this_plan(self):
        for kind, changes, expected in CONTRACT:
            with self.subTest(kind=kind, reading=changes):
                plan = self.build(kind, **changes)
                self.assertEqual([(name, self.work(step)) for name, step in self.active(plan).items()], list(expected.items()))
                self.assertEqual((plan["task_type"], plan["warnings"], plan["classification"]["confidence"]), (kind, [], "override"))
                self.assertEqual({step["status"] for step in self.active(plan).values()}, {"available"})

    def test_the_contract_covers_every_value_of_every_field(self):
        said = {(kind, field, {**LEAST[kind], **changes}[field]) for kind, changes, _ in CONTRACT for field in LEAST[kind]}
        self.assertEqual(said, {(kind, field, value) for kind in WRITING_TYPES for field in reading.USES[kind] for value in reading.VALUES[field]})

    def test_one_grant_never_reaches_a_step_of_another(self):
        for kind in WRITING_TYPES:
            names = reading.USES[kind]
            for values in itertools.product(*(reading.VALUES[name] for name in names)):
                for use in ((), ("yomiyasu",), WRITING):
                    said = dict(zip(names, values))
                    active = self.active(self.build(kind, use=use, **said))
                    expected = set().union(*(steps for (field, value), steps in GRANTED[kind].items() if said[field] == value)) & set(active)
                    with self.subTest(kind=kind, reading=said, use=use):
                        self.assertEqual({name for name, step in active.items() if "edits_files" in step["side_effects"]}, expected)
                        self.assertEqual({name for name, step in active.items() if "This step edits files" in step["brief"]}, expected)
                        self.assertEqual({name for name, step in active.items() if step["evidence"] == ["modified_files"]}, expected)

    def test_an_editing_step_is_told_what_its_grant_covers(self):
        steps = self.active(self.build("paper-draft", text="edit", figures="design", language="ja", use=["yomiyasu"]))
        for name, scope in {"draft": "Change only the text,", "polish": "Change only the text,", "figure_design": "Change only the figures, tables and captions,"}.items():
            self.assertIn(scope, steps[name]["brief"])
        self.assertIn("Change only the text of the manuscript,", self.active(self.build("paper-revision", manuscript="revise"))["revise"]["brief"])

    def test_every_condition_names_a_field_of_its_type_and_values_that_the_field_has(self):
        values = {**reading.VALUES, "polish_skill": {"yes": "", "no": ""}}
        for kind in (*TYPES, *WRITING_TYPES):
            known = {*reading.USES.get(kind, ()), *(["polish_skill"] if kind in WRITING_TYPES else [])}
            for step in tomllib.loads((ROOT / f"workflows/{kind}.toml").read_text(encoding="utf-8"))["steps"]:
                with self.subTest(kind=kind, step=step["id"]):
                    when = step.get("when", {}) if kind in WRITING_TYPES else {}
                    self.assertLessEqual(set(when), known)
                    self.assertTrue(all(set(accepted) < set(values[field]) for field, accepted in when.items()))
                    edits = registry.capabilities()[step["capability"]].get("manuscript") == "edit"
                    self.assertEqual("grant" in step, edits)
                    if edits:
                        self.assertIn(step["grant"], known & set(reading.EDITS))
        for entry in registry.skills():
            for field, accepted in entry.get("suits", {}).items():
                with self.subTest(entry=entry["id"], field=field):
                    self.assertTrue(set(accepted) < set(values[field]))


class NoTextDecidesTests(PlanCase):
    def test_the_words_of_a_request_change_no_step(self):
        for kind, changes in (("paper-draft", {"text": "edit"}), ("paper-draft", {"figures": "audit"}), ("paper-review", {}), ("paper-figures", {"figures": "audit"}), ("paper-revision", {"reply": "check"}),
                              ("paper-revision", {"manuscript": "revise"}), ("prose-polish", {"language": "en"}), ("prose-polish", {"text": "edit", "document": "paper", "language": "ja"})):
            plain = self.build(kind, **changes)["steps"]
            for request in (*MISREAD, *(request for _, request in requests("writing")[::10])):
                with self.subTest(kind=kind, reading=changes, request=request):
                    self.assertEqual(self.build(kind, request, not_limits=[request], **changes)["steps"], plain)
                    quoted = self.build(kind, request, limits=[request], **changes)["steps"]
                    self.assertEqual([{**step, "brief": ""} for step in quoted], [{**step, "brief": ""} for step in plain])

    def test_the_briefs_quote_the_target_and_the_limits_as_they_were_given(self):
        limits = ["「ＡＩ」という表記は変更しないで", "Don’t touch the title"]
        plan = self.build("paper-draft", "論文の要旨を推敲して。「ＡＩ」という表記は変更しないで。Don’t touch the title.", target="the 要旨 of 原稿.tex", limits=limits, figures="propose", use=["yomiyasu"], language="ja")
        for step in self.active(plan).values():
            with self.subTest(step=step["id"]):
                self.assertIn('Work on: the 要旨 of 原稿.tex. The user set these limits: "「ＡＩ」という表記は変更しないで"; "Don’t touch the title".', step["brief"])
        self.assertNotIn("limits", self.active(self.build("paper-draft"))["draft"]["brief"])

    def test_a_limit_that_is_a_part_of_a_sentence_is_quoted_with_the_sentence(self):
        for request, limit, quoted in (
            ("Polish my abstract. Do not use any skills or edit any files.", "Do not use any skills", '"Do not use any skills" in "Do not use any skills or edit any files".'),
            ("論文の要旨を推敲して。ファイルの編集もスキルの使用も禁止。", "スキルの使用も禁止", '"スキルの使用も禁止" in "ファイルの編集もスキルの使用も禁止".'),
            ("主張は変えず、英語を推敲して", "主張は変えず", '"主張は変えず" in "主張は変えず、英語を推敲して".'),
            ("Shorten it. Do not touch the title. Never add claims.", "Do not touch the title. Never add claims", '"Do not touch the title. Never add claims".'),
        ):
            with self.subTest(limit=limit):
                self.assertIn(f"The user set these limits: {quoted}", self.build("prose-polish", request, limits=[limit])["steps"][0]["brief"])


class ReplyTests(PlanCase):
    STEPS = {"draft": "response", "check": "response_check", "rewrite": "response_rewrite"}
    CRITERIA = {"draft": "Every ID of the concern table has a reply", "check": "marked as answered, partly answered or missing", "rewrite": "still answers every ID of the concern table that the existing reply answers"}
    INVOKES = {"draft": "write the reply text", "check": "write no new reply", "rewrite": "rewrite the user's existing reply"}

    def test_each_reply_has_its_own_criteria_which_the_built_in_agent_shares(self):
        without = self.detect("cursor")
        for reply, name in self.STEPS.items():
            by_skill, by_agent = self.build("paper-revision", reply=reply), self.plan("paper-revision", host="cursor", found=without, reply=reply)
            skill, agent = self.active(by_skill)[name], self.active(by_agent)[name]
            with self.subTest(reply=reply):
                self.assertEqual((skill["provider"], agent["owner"]), ("wstack", "builtin.paper-check"))
                self.assertEqual(skill["done_when"], agent["done_when"])
                self.assertIn(self.INVOKES[reply], skill["invoke"])
                self.assertEqual([other for other, text in self.CRITERIA.items() if text in " ".join(skill["done_when"])], [reply])
                self.assertEqual(agent["brief"], skill["brief"])
        entries = [registry.by_id(f"wstack.paper-writing.{name}") for name in ("response", "response-check", "response-rewrite")]
        self.assertEqual(len({tuple(entry["done_when"]) for entry in entries}), 3)
        self.assertEqual(["existing reply" in entry["inputs"] for entry in entries], [False, True, True])

    def test_the_concern_table_writes_no_reply(self):
        self.assertIn("concern table only. Write no reply text", self.active(self.build("paper-revision"))["concerns"]["invoke"])


class ReadingInThePlanTests(PlanCase):
    def test_the_plan_carries_the_reading_as_given(self):
        given = least("paper-draft", text="edit", limits=["Don’t touch the title."])
        self.assertEqual(self.build("paper-draft", "Shorten it. Don’t touch the title.", text="edit", limits=["Don’t touch the title."])["reading"], given)

    def test_a_reading_without_a_writing_type_is_refused(self):
        for kind in (None, *TYPES):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "--reading needs --type with one of paper-draft, "):
                router.build_plan("Implement a feature", None, self.found, "claude", {"type": kind, "reading": least("paper-draft"), "state_root": self.state})

    def test_a_skill_that_no_step_can_use_is_reported(self):
        self.assertEqual(self.build("paper-review", use=["yomiyasu", "paper-writing"])["warnings"], ["yomiyasu was asked for, and no step of this plan can use it"])
        self.assertEqual(self.build("paper-draft", use=["yomiyasu"])["warnings"], [])


if __name__ == "__main__":
    unittest.main()
