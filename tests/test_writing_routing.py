import contextlib
import copy
import io
import itertools
import json
import re
import subprocess
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import cli, policy, registry, router, state
from nstack.classify import TYPES, WRITING_TYPES, classify
from tests.test_upstream_paths import upstream_of
from tests.writing_fixtures import WRITING, WritingCase, put_skill

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
JAPANESE = re.compile("[ぁ-んァ-ヶ一-龠]")


def requests(name):
    return [line.split("|", 1) for line in (FIXTURES / f"{name}_requests.txt").read_text().splitlines()]


class ClassificationTests(unittest.TestCase):
    def test_writing_requests(self):
        covered = set()
        for expected, request in requests("writing"):
            with self.subTest(request=request):
                self.assertEqual(classify(request)["task_type"], expected)
                self.assertEqual(classify(request)["confidence"], "high")
                covered.add((expected, bool(JAPANESE.search(request))))
        self.assertEqual(covered, {(kind, japanese) for kind in WRITING_TYPES for japanese in (True, False)})

    def test_engineering_requests_keep_the_type_they_had_before_wstack(self):
        for expected, request in requests("engineering"):
            with self.subTest(request=request):
                result = classify(request)
                self.assertEqual(result["task_type"], expected)
                self.assertNotIn("manuscript", result["flags"])

    def test_software_work_that_names_a_paper_or_a_writing_skill_is_not_writing(self):
        # Type and confidence at 9574a9b, the last commit without writing rules.
        for request, expected in {
            "論文の図を描くコードをレビューして": ("review-only", "high"), "このPRを査読して": ("review-only", "high"), "review the PR for the CHI paper": ("review-only", "high"),
            "add a feature to polish English prose": ("feature", "high"), "write a function that parses an abstract": ("feature", "high"),
            "Fix the crash in pre-submission review": ("bug-fix", "high"), "Fix a bug in yomiyasu": ("bug-fix", "high"),
            "design a database table for paper submissions": ("investigation", "none"),
        }.items():
            with self.subTest(request=request):
                result = classify(request)
                self.assertEqual((result["task_type"], result["confidence"]), expected)
                self.assertFalse({rule["type"] for rule in result["matched_rules"]} & set(WRITING_TYPES))

    def test_a_paper_about_software_is_still_a_paper(self):
        for request, expected in {
            "Review my paper about bug report analysis": "paper-review", "Review my paper on pull requests in open source": "paper-review", "Write the introduction of my paper about code generation": "paper-draft",
            "Rewrite the methods section to describe our database": "paper-draft", "Write a rebuttal for my paper about a fitness app": "paper-revision", "Draw the pipeline figure for our UIST paper": "paper-figures",
            "Review my paper. Do not touch the code.": "paper-review", "コード生成に関する論文のイントロを推敲して": "paper-draft", "データベースの論文を査読して": "paper-review", "論文のアプリの図を直して": "paper-figures",
            "論文のシステムの節を書いて": "paper-draft", "査読者がアプリの新規性を疑っているので回答を書いて": "paper-revision",
        }.items():
            with self.subTest(request=request):
                self.assertEqual(classify(request)["task_type"], expected)

    def test_requests_that_name_the_part_or_the_check_in_other_words(self):
        for request, expected in {
            "ティザー図が What/How/Why を伝えているか確認して": "paper-figures", "ティーザー図が What/How/Why を伝えているか確認して": "paper-figures", "Revise section 4 of the manuscript": "paper-draft",
            "ブログ記事を読みやすく推敲して": "prose-polish", "論文の実験結果の節を書いて": "paper-draft", "Draft replies to the reviewers": "paper-revision", "Write a methods section": "paper-draft", "Review my rebuttal": "paper-revision",
        }.items():
            with self.subTest(request=request):
                result = classify(request)
                self.assertEqual((result["task_type"], result["confidence"]), (expected, "high"))

    def test_full_width_letters_and_digits_read_as_ascii(self):
        self.assertEqual(classify("ＣＨＩ論文の図２のキャプションを直して")["task_type"], "paper-figures")

    def test_a_request_for_two_kinds_of_writing_is_reported_as_uncertain(self):
        result = classify("Review my paper and rewrite the introduction")
        self.assertEqual((result["task_type"], result["confidence"]), ("paper-draft", "low"))

    def test_language_comes_from_what_the_request_says_about_the_text(self):
        cases = {"この論文のイントロを推敲して": (False, False), "論文の英語を推敲して": (True, False), "この日本語の文章を推敲して": (False, True),
                 "Polish my abstract": (True, False), "Polish this Japanese paragraph": (False, True),
                 "この文章を推敲して": (False, True), "この英文を自然にして。説明は日本語でして": (True, False), "Polish my abstract and explain the edits in Japanese": (True, False)}
        for request, (english, japanese) in cases.items():
            with self.subTest(request=request):
                flags = classify(request, "prose-polish")["flags"]
                self.assertEqual((flags["english"], flags["japanese"]), (english, japanese))


class PlanTests(WritingCase):
    def plan(self, request, host="claude", profile=None, kind=None, modules=True):
        found = self.detect(host)
        found["wstack"]["python_modules"] = {"pymupdf": modules}
        return router.build_plan(request, profile, found, host, {"type": kind, "state_root": self.state})

    def step(self, plan, name):
        return next(s for s in plan["steps"] if s["id"] == name)

    def active(self, plan):
        return {s["id"]: s["owner"] for s in plan["steps"] if s["status"] != "skipped"}

    def test_draft_plan_for_the_japanese_example(self):
        self.install("paper-writing", "yomiyasu")
        plan = self.plan("この論文のイントロを推敲して")
        self.assertEqual(self.active(plan), {"rubric": "wstack.paper-writing.rubric", "claims": "wstack.paper-writing.claims",
                                             "draft": "wstack.paper-writing.write", "preflight": "wstack.paper-writing.preflight"})
        self.assertEqual(self.step(plan, "draft")["side_effects"], ["edits_files"])
        self.assertTrue(self.step(plan, "draft")["invoke"].startswith("/paper-writing "))
        script = self.home / ".claude/skills/paper-writing/scripts/rubric.py"
        self.assertIn(f'python3 "{script}"', self.step(plan, "rubric")["invoke"])
        self.assertNotIn("missing_skills", plan)

    def test_review_plan_for_the_english_example(self):
        self.install("paper-writing", host="codex")
        plan = self.plan("review my CHI draft before submission", "codex")
        self.assertEqual(list(self.active(plan)), ["rubric", "claims", "preflight", "layout", "figures", "review"])
        self.assertTrue(all(s["status"] == "available" for s in plan["steps"] if s["status"] != "skipped"))
        self.assertEqual(self.step(plan, "review")["requires"], ["claims", "preflight", "layout", "figures", "compare"])
        self.assertTrue(self.step(plan, "review")["invoke"].startswith("$paper-writing "))
        self.assertIn("P0", self.step(plan, "review")["done_when"][0])

    def test_optional_steps_appear_only_when_asked_for(self):
        self.assertIn("compare", self.active(self.plan("Compare my draft with award papers at CHI")))
        self.assertIn("peer_session", self.active(self.plan("論文の読み合わせの準備をして")))
        self.assertEqual(list(self.active(self.plan("review the figures in my paper"))), ["rubric", "audit"])
        self.assertEqual(list(self.active(self.plan("Design the teaser figure for my CHI paper"))), ["rubric", "design", "audit"])
        self.assertIn("layout", self.active(self.plan("Please revise this manuscript for clarity")))

    def test_a_check_of_the_teaser_or_of_a_reply_edits_nothing(self):
        self.install("paper-writing")
        for request, steps in {"ティザー図が What/How/Why を伝えているか確認して": ["rubric", "audit"], "ティーザー図が何をどう伝えているか確認して": ["rubric", "audit"], "Review my rebuttal": ["concerns", "response"]}.items():
            with self.subTest(request=request):
                plan = self.plan(request)
                self.assertEqual(list(self.active(plan)), steps)
                self.assertFalse(any(s["side_effects"] for s in plan["steps"]))

    def test_a_rebuttal_does_not_edit_the_manuscript_and_a_resubmission_does(self):
        rebuttal = self.plan("Write a rebuttal for my NeurIPS paper")
        self.assertEqual(list(self.active(rebuttal)), ["concerns", "response"])
        self.assertFalse(any(s["side_effects"] for s in rebuttal["steps"]))
        self.assertIn("revise", self.active(self.plan("査読コメントに対応して論文を修正して")))

    def test_invariants_for_every_host_profile_and_set_of_installed_skills(self):
        installed = {"none": (), "paper-writing only": ("paper-writing",), "all": WRITING}
        for label, names in installed.items():
            for host in registry.HOSTS:
                self.install(*names, host=host)
                for profile in ("minimal", "product", "engineering", "research", "autonomous"):
                    for kind in WRITING_TYPES:
                        plan = self.plan("yomiyasuと図も使って、論文全体を直して査読に回答して", host, profile, kind)
                        for step in plan["steps"]:
                            with self.subTest(installed=label, host=host, profile=profile, kind=kind, step=step["id"]):
                                owner = registry.by_id(step["owner"])
                                spec = registry.capabilities()[step["capability"]]
                                self.assertFalse(owner["orchestrator"])
                                self.assertNotEqual(step["status"], "blocked")
                                self.assertTrue(step["done_when"])
                                if step["status"] == "skipped":
                                    continue
                                self.assertEqual("edits_files" in step["side_effects"], spec["manuscript"] == "edit")
                                self.assertEqual("Report only" in step["brief"], spec["manuscript"] == "report")
                                if profile == "minimal" or not names:
                                    self.assertEqual(step["provider"], "builtin")
                        self.assertEqual(policy.check_conflicts(plan), [])
                        if kind == "paper-review":
                            self.assertFalse([s["id"] for s in plan["steps"] if s["side_effects"]])

    def test_teaser_check_is_in_every_figure_step(self):
        for kind, name in (("paper-figures", "design"), ("paper-figures", "audit"), ("paper-review", "figures"), ("paper-draft", "figures")):
            with self.subTest(kind=kind, step=name):
                step = self.step(self.plan("Design Figure 1 for my whole paper", kind=kind), name)
                self.assertNotEqual(step["status"], "skipped")
                check, = [x for x in step["done_when"] if x.startswith("Teaser check")]
                for part in ("what the work is and how it works", "Why it matters", "unless the motivation is already evident", "not a finding", "which of the three"):
                    self.assertIn(part, check)

    def test_a_request_that_rules_out_edits_gets_no_editing_step(self):
        self.install(*WRITING)
        requests = {"Review my manuscript for resubmission. Do not edit it.": None, "Revise my manuscript for resubmission. Do not edit the file.": "revise", "Draft a response to reviewers. Do not edit the paper.": None,
                    "この論文のイントロを推敲して。ファイルは変更しないで": "draft", "Revise the abstract of my paper, suggestions only": "draft",
                    "Redesign the teaser figure for my CHI paper, but leave the manuscript unchanged": "design", "論文の図1を見やすくして。原稿は書き換えないで": "design",
                    "Polish the English in my paper without editing the file": "polish", "yomiyasuで推敲して。元のファイルは変えないで": "polish"}
        for host in ("claude", "cursor"):
            for request, proposal in requests.items():
                with self.subTest(request=request, host=host):
                    plan = self.plan(request, host)
                    active = [s for s in plan["steps"] if s["status"] != "skipped"]
                    self.assertFalse([s["id"] for s in active if "edits_files" in s["side_effects"]])
                    self.assertTrue(all(s["evidence"] == ["review_findings"] for s in active))
                    proposals = [s for s in active if registry.capabilities()[s["capability"]]["manuscript"] == "edit"]
                    self.assertEqual([s["id"] for s in proposals], [proposal] if proposal else [])
                    for step in proposals:
                        self.assertIn("leave every file unchanged", step["brief"])
                        self.assertNotIn("This step edits files", step["brief"])
                        self.assertTrue(step["invoke"].endswith("Return the result in the reply and change no file."))
                        self.assertIn("No file was changed", step["done_when"][0])
        self.assertEqual(list(self.active(self.plan("Draft a response to reviewers. Do not edit the paper."))), ["concerns", "response"])

    def test_a_proposal_replaces_every_editing_step_of_every_writing_workflow(self):
        self.install(*WRITING)
        for kind in WRITING_TYPES:
            for ending, edits in (("", True), ("。原稿は変更しないで", False)):
                plan = self.plan("論文の図1を直して、yomiyasuで全文を推敲して" + ending, kind=kind)
                editing = [s for s in plan["steps"] if s["status"] != "skipped" and registry.capabilities()[s["capability"]]["manuscript"] == "edit"]
                with self.subTest(kind=kind, edits=edits):
                    self.assertEqual(bool(editing), kind != "paper-review")
                    self.assertTrue(all(("edits_files" in s["side_effects"]) == edits for s in editing))

    def test_a_limit_on_the_edit_is_not_a_ban_on_edits(self):
        for request in ("Polish my abstract without changing the meaning", "Polish the English in my paper but do not change the numbers", "Revise the introduction. Do not change anything else.",
                        "Rewrite my abstract, don't change it to passive voice", "Do not change the paper's structure, tighten the related work section", "Revise the paper to address the comments only",
                        "意味を変えずに論文のイントロを推敲して", "論文のイントロを推敲して。数値は変更しないで", "論文のイントロを直して。他は変更しないで", "査読者の指摘だけ直して論文を改稿して"):
            with self.subTest(request=request):
                self.assertTrue([s["id"] for s in self.plan(request)["steps"] if s["side_effects"]])

    def test_work_that_the_request_rules_out_does_not_choose_the_task_type(self):
        for request, kind in {"Review my paper. Do not rewrite the introduction.": "paper-review", "Review my manuscript, don't polish the English": "paper-review",
                              "この論文をレビューして。イントロは書き直さないで": "paper-review", "Draft the introduction of my paper without polishing the English": "paper-draft"}.items():
            with self.subTest(request=request):
                result = classify(request)
                self.assertEqual((result["task_type"], result["confidence"]), (kind, "high"))

    def test_done_criteria_keep_the_limits_of_each_check(self):
        needed = {"claim_evidence": ("evidence", "condition", "comparison", "limitation", "gap"),
                  "latex_preflight": ("0 means no candidates", "1 means", "2 means a wrong call", "labelled manual", "Word hints are suggestions, not defects", "unavailable"),
                  "layout_comparison": ("confirmed on the page", "PyMuPDF", "unavailable"),
                  "paper_review": ("P0", "P1", "P2", "The manuscript is unchanged."),
                  "field_rubric": ("weights", "five axes", "unverified")}
        for capability, phrases in needed.items():
            text = " ".join(registry.capabilities()[capability]["done_when"])
            for phrase in phrases:
                with self.subTest(capability=capability, phrase=phrase):
                    self.assertIn(phrase, text)

    def test_the_fallback_works_to_the_criteria_of_the_skill_it_replaces(self):
        plans = [self.plan("Design Figure 1 for my whole paper", kind=kind) for kind in WRITING_TYPES]
        self.install(*WRITING)
        for before in plans:
            after = self.plan("Design Figure 1 for my whole paper", kind=before["task_type"])
            for fallback, skill in zip(before["steps"], after["steps"], strict=True):
                with self.subTest(kind=before["task_type"], step=skill["id"]):
                    self.assertEqual(fallback["done_when"], skill["done_when"])
                    self.assertGreaterEqual(len(skill["done_when"]), 3)

    def test_missing_skill_is_named_with_the_upstream_install_command(self):
        plan = self.plan("review my CHI draft before submission")
        missing, = plan["missing_skills"]
        self.assertEqual(missing["skill"], "paper-writing")
        self.assertEqual(missing["steps"], ["rubric", "claims", "preflight", "layout", "figures", "review"])
        self.assertIn("tools/install.py --target claude", missing["install"])
        review = self.step(plan, "review")
        self.assertEqual((review["owner"], review["status"], review["fallback_used"]), ("builtin.review", "degraded", True))
        self.assertIn("wstack.paper-writing.review not used: not installed", review["reason"])

    def test_a_mode_without_its_reference_file_falls_back_like_a_check_without_its_script(self):
        for lost, entry, step, request in (
            ("references/review.md", "wstack.paper-writing.review", "review", "Review my paper"),
            ("references/writing.md", "wstack.paper-writing.write", "draft", "この論文のイントロを推敲して"),
            ("references/figures.md", "wstack.paper-writing.figures", "design", "Design the teaser figure for my CHI paper"),
            ("scripts/preflight.py", "wstack.paper-writing.preflight", "preflight", "Review my paper"),
        ):
            with self.subTest(lost=lost):
                self.install("paper-writing")
                (self.home / ".claude/skills/paper-writing" / lost).unlink()
                plan = self.plan(request)
                found = self.step(plan, step)
                self.assertEqual((found["provider"], found["status"], found["fallback_used"]), ("builtin", "degraded", True))
                self.assertIn(f"{entry} not used: the installed copy has no skills/paper-writing/{lost}", found["reason"])
                self.assertEqual(self.step(plan, "rubric")["owner"], "wstack.paper-writing.rubric")
                missing, = plan["missing_skills"]
                self.assertEqual((missing["skill"], missing["missing_files"]), ("paper-writing", [f"skills/paper-writing/{lost}"]))
                self.assertIn(step, missing["steps"])
                self.assertIn("tools/install.py", missing["install"])

    def test_disabled_provider_falls_back_without_suggesting_an_install(self):
        self.install(*WRITING)
        (self.state / "config.toml").write_text("[providers.wstack]\nenabled = false\n")
        for request in ("この論文のイントロを推敲して", "review my CHI draft before submission", "yomiyasuで推敲して"):
            with self.subTest(request=request):
                plan = self.plan(request)
                self.assertEqual({s["provider"] for s in plan["steps"] if s["status"] != "skipped"}, {"builtin"})
                self.assertNotIn("missing_skills", plan)
                self.assertIn("providers.wstack is turned off", plan["steps"][0]["reason"])

    def test_layout_step_says_when_pymupdf_is_missing(self):
        self.install("paper-writing")
        step = self.step(self.plan("Review my paper", modules=False), "layout")
        self.assertEqual((step["owner"], step["status"]), ("wstack.paper-writing.layout", "degraded"))
        self.assertIn("pip install pymupdf", step["reason"])
        self.assertEqual(self.step(self.plan("Review my paper"), "layout")["status"], "available")

    def test_engineering_plans_are_unchanged(self):
        self.install(*WRITING)
        for key, expected in json.loads((FIXTURES / "engineering_plans.json").read_text()).items():
            host, installed, kind = key.split()
            providers = {name: installed == "all" for name in ("gstack", "pstack", "gbrain", "rstack")}
            plan = router.build_plan("Implement a small change", "engineering", {"providers": {**providers, "wstack": True, "builtin": True}}, host, {"type": kind, "state_root": self.state})
            with self.subTest(plan=key):
                self.assertEqual([f"{s['id']} {s['owner']} {s['status']}" for s in plan["steps"] if s["id"] != "paper_review"], expected)
                self.assertNotIn("missing_skills", plan)


class ProsePolishTests(WritingCase):
    def polish(self, request, host="claude"):
        plan = router.build_plan(request, None, self.detect(host), host, {"state_root": self.state})
        self.assertEqual(plan["task_type"], "prose-polish")
        return plan["steps"][0], plan

    def test_yomiyasu_runs_only_when_asked(self):
        self.install(*WRITING)
        for request in ("yomiyasuで推敲して", "/yomiyasu この文章を読みやすくして", "Polish this Japanese paragraph with yomiyasu",
                        "日本語の推敲スキルを使ってこの文章を直して", "Polish this Japanese paragraph using a skill"):
            with self.subTest(request=request):
                self.assertEqual(self.polish(request)[0]["owner"], "wstack.yomiyasu")
        for request in ("この日本語の文章を推敲して", "Polish this Japanese paragraph", "yomiyasuは使わずに日本語の文章を推敲して",
                        "Polish this Japanese paragraph without yomiyasu", "論文の英語を推敲して",
                        "スキルを使わずに日本語の文章を推敲して", "Polish this Japanese paragraph without using a skill"):
            with self.subTest(request=request):
                self.assertNotEqual(self.polish(request)[0]["owner"], "wstack.yomiyasu")

    def test_a_refused_skill_is_never_attached(self):
        self.install(*WRITING)
        for request in (
            "Polish Japanese prose without using yomiyasu", "Polish this Japanese paragraph; do not use yomiyasu", "Don't use yomiyasu. Polish this Japanese paragraph",
            "Polish this Japanese paragraph, but not with yomiyasu", "Polish this Japanese paragraph with anything but yomiyasu", "Polish this Japanese text rather than running yomiyasu",
            "Polish this Japanese paragraph. yomiyasu is not allowed", "Polish this Japanese paragraph. yomiyasu must not be used.", "Polish this Japanese paragraph (no yomiyasu)",
            "Polish this Japanese paragraph. I do not want you to use yomiyasu.",
            "日本語の文章を推敲して。yomiyasuは禁止です", "日本語の文章を推敲して。スキルは使わないで", "日本語の文章を推敲して。yomiyasuは使ってはいけません", "yomiyasuを使うな。日本語の文章を推敲して",
            "日本語の文章をyomiyasuを使わずに推敲して", "yomiyasu以外のスキルで日本語の文章を推敲して", "yomiyasuじゃなくて普通に日本語の文章を推敲して", "yomiyasuとhumanizerは使わずに日本語の文章を推敲して",
            "日本語の文章を推敲して。yomiyasuの使用は禁止", "日本語の文章を推敲して、yomiyasu抜きで", "日本語の文章を推敲して。yomiyasuは要りません", "日本語の文章を推敲して。yomiyasuは使いたくない",
        ):
            with self.subTest(request=request):
                step, plan = self.polish(request)
                self.assertEqual((step["owner"], step["status"]), ("builtin.write", "available"))
                self.assertNotIn("missing_skills", plan)

    def test_a_refusal_next_to_an_asked_skill_does_not_cancel_it(self):
        self.install(*WRITING)
        for request, owner in {
            "スキルを使って日本語の文章を推敲して": "wstack.yomiyasu", "yomiyasuで推敲して。意味は変えないで": "wstack.yomiyasu", "日本語の文章をyomiyasuで推敲して。他のスキルは使わないで": "wstack.yomiyasu",
            "yomiyasu以外は使わないで日本語の文章を推敲して": "wstack.yomiyasu", "humanizerではなくyomiyasuで日本語の文章を推敲して": "wstack.yomiyasu",
            "Polish this Japanese paragraph with yomiyasu, not humanizer": "wstack.yomiyasu", "Do not use any skill except humanizer. Polish my abstract": "wstack.humanizer",
            "Polish my paper without humanizer_academic or humanizer": "wstack.paper-writing.write",
        }.items():
            with self.subTest(request=request):
                self.assertEqual(self.polish(request)[0]["owner"], owner)

    def test_a_request_for_no_skills_gives_every_step_to_the_builtin_agent(self):
        self.install(*WRITING)
        for request in ("この論文のイントロを推敲して。スキルは使わないで", "Review my paper without paper-writing", "Review my paper. Do not use any skills."):
            plan = router.build_plan(request, None, self.detect(), "claude", {"state_root": self.state})
            with self.subTest(request=request):
                self.assertEqual({s["provider"] for s in plan["steps"] if s["status"] != "skipped"}, {"builtin"})
                self.assertNotIn("missing_skills", plan)

    def test_an_unasked_request_is_told_how_to_ask_and_not_to_install(self):
        for request in ("この日本語の文章を推敲して", "ブログ記事を読みやすく推敲して"):
            for installed in ((), WRITING):
                self.install(*installed)
                step, plan = self.polish(request)
                with self.subTest(request=request, installed=installed):
                    self.assertEqual((step["owner"], step["status"], step["fallback_used"]), ("builtin.write", "available", False))
                    self.assertIn("name yomiyasu to use it", step["reason"])
                    self.assertNotIn("missing_skills", plan)

    def test_no_other_plan_uses_yomiyasu_unasked(self):
        self.install(*WRITING)
        for kind in TYPES:
            plan = router.build_plan("日本語の論文を直して", None, self.detect(), "claude", {"type": kind, "state_root": self.state})
            used = [s["id"] for s in plan["steps"] if s["owner"] == "wstack.yomiyasu" and s["status"] != "skipped"]
            self.assertEqual(used, [], kind)

    def test_owner_follows_language_and_kind_of_text(self):
        self.install(*WRITING)
        cases = {"Polish the English in my paper": "wstack.humanizer_academic", "Proofread this email": "wstack.humanizer",
                 "この日本語論文の文章を校正して": "wstack.paper-writing.write", "この論文の文章を校正して": "wstack.paper-writing.write",
                 "この文章を校正して": "builtin.write", "Polish my paper without humanizer_academic": "wstack.paper-writing.write"}
        for request, owner in cases.items():
            with self.subTest(request=request):
                self.assertEqual(self.polish(request)[0]["owner"], owner)

    def test_a_skill_that_can_send_text_to_another_model_waits_for_consent(self):
        self.install(*WRITING)
        with contextlib.redirect_stdout(io.StringIO()):
            for request in ("Polish the English in my paper", "Polish the English in my paper. Do not edit the file."):
                step, plan = self.polish(request)
                self.assertEqual((step["owner"], step["gates"]), ("wstack.humanizer_academic", ["paid_api"]))
                self.assertIn("without humanizer_academic", step["brief"])
                task = state.create(plan, request)["task_id"]
                self.assertEqual(cli.main(["gate", "check", task, "polish"]), 3)
                self.assertEqual(state.get(task)["block_reason"], {"kind": "gate", "step": "polish"})
                self.assertEqual(cli.main(["approve", task, "paid_api", "--by", "user"]), 0)
                self.assertEqual(cli.main(["gate", "check", task, "polish"]), 0)
                self.assertEqual(cli.main(["step", "start", task, "polish"]), 0)

    def test_only_an_owner_that_can_send_text_out_carries_the_gate(self):
        self.install(*WRITING)
        for request in ("Polish my paper without humanizer_academic", "Proofread this email", "yomiyasuで推敲して", "Review my paper", "この論文のイントロを推敲して"):
            plan = router.build_plan(request, None, self.detect(), "claude", {"state_root": self.state})
            with self.subTest(request=request):
                self.assertEqual([s["gates"] for s in plan["steps"]], [[] for _ in plan["steps"]])
        skipped = router.build_plan("Write the introduction of my paper", None, self.detect(), "claude", {"state_root": self.state})
        self.assertEqual([s["gates"] for s in skipped["steps"] if s["id"] == "polish"], [[]])

    def test_a_named_skill_comes_first(self):
        self.install(*WRITING)
        self.assertEqual(self.polish("Use humanizer on my paper abstract")[0]["owner"], "wstack.humanizer")
        self.assertEqual(self.polish("humanizerを使ってこの文章を直して")[0]["owner"], "wstack.humanizer")

    def test_yomiyasu_on_cursor_is_degraded_and_says_why(self):
        self.install("yomiyasu", host="cursor")
        step, plan = self.polish("yomiyasuで推敲して", "cursor")
        self.assertEqual((step["owner"], step["status"], step["fallback_used"]), ("wstack.yomiyasu", "degraded", False))
        self.assertIn("has not tested", step["reason"])
        self.assertNotIn("missing_skills", plan)

    def test_plugin_name_reaches_the_plan(self):
        put_skill(self.home / ".claude/plugins/cache/yomiyasu/yomiyasu/3.6.1/skills/yomiyasu", "yomiyasu")
        self.assertTrue(self.polish("yomiyasuで推敲して")[0]["invoke"].startswith("/yomiyasu:yomiyasu "))

    def test_named_skill_that_is_missing_is_reported(self):
        step, plan = self.polish("yomiyasuで推敲して", "codex")
        self.assertEqual(step["owner"], "builtin.write")
        self.assertEqual([(x["skill"], x["install"]) for x in plan["missing_skills"]], [("yomiyasu", "npx skills add nanaism/yomiyasu")])

    def test_writing_then_polishing_is_one_draft_plan(self):
        self.install(*WRITING)
        plan = router.build_plan("論文のイントロを書いて、最後にyomiyasuで推敲して", None, self.detect(), "claude", {"state_root": self.state})
        self.assertEqual({s["id"]: s["owner"] for s in plan["steps"] if s["status"] != "skipped"},
                         {"rubric": "wstack.paper-writing.rubric", "claims": "wstack.paper-writing.claims", "draft": "wstack.paper-writing.write",
                          "polish": "wstack.yomiyasu", "preflight": "wstack.paper-writing.preflight"})


class EvidenceTests(WritingCase):
    def test_edit_steps_need_changed_files_and_report_steps_need_findings(self):
        plan = router.build_plan("この論文のイントロを推敲して", None, self.detect(), "claude", {"state_root": self.state})
        task = state.create(plan, "x")["task_id"]

        def finish(step, field):
            state.step_transition(task, "start", step)
            with self.assertRaises(state.EvidenceError):
                state.step_transition(task, "done", step)
            state.dotted_update(task, field, {"ok": True}, append=True)
            state.step_transition(task, "done", step)

        finish("rubric", "review_findings")
        finish("claims", "review_findings")
        finish("draft", "modified_files")

    def test_a_proposal_needs_findings_and_cannot_close_as_an_edit(self):
        plan = router.build_plan("Polish my abstract. Do not edit the file.", None, self.detect(), "claude", {"state_root": self.state})
        task = state.create(plan, "x")["task_id"]
        state.step_transition(task, "start", "polish")
        state.dotted_update(task, "modified_files", "abstract.tex", append=True)
        with self.assertRaises(state.EvidenceError):
            state.step_transition(task, "done", "polish")
        with self.assertRaises(state.EvidenceError):
            state.step_transition(task, "done", "polish", "nothing to change", no_changes=True)
        state.dotted_update(task, "review_findings", {"proposed": "..."}, append=True)
        state.step_transition(task, "done", "polish")

    def test_a_skipped_step_never_lets_a_later_step_start_early(self):
        checked = 0
        for kind in WRITING_TYPES:
            steps = tomllib.loads((ROOT / f"workflows/{kind}.toml").read_text())["steps"]
            requires = {s["id"]: s["requires"] for s in steps}

            def ancestors(step):
                return {step for parent in requires[step] for step in {parent} | ancestors(parent)}

            names = sorted({s["when"].removeprefix("not ") for s in steps if "when" in s})
            for values in itertools.product((False, True), repeat=len(names)):
                classification = classify("Revise my paper", kind)
                classification["flags"].update(zip(names, values))
                with patch.object(router, "classify", return_value=classification):
                    plan = router.build_plan("Revise my paper", None, self.detect(), "claude", {"state_root": self.state})
                active = [s["id"] for s in plan["steps"] if s["status"] != "skipped"]
                for step in active:
                    for earlier in ancestors(step) & set(active):
                        task = state.create(plan, "x")["task_id"]
                        # Steps that need the earlier one stay open too, because they could not have finished before it.
                        state.mutate(task, lambda s: s["step_status"].update({x: "done" for x in active if x not in (step, earlier) and earlier not in ancestors(x)}))
                        with self.subTest(kind=kind, flags=dict(zip(names, values)), step=step, earlier=earlier), self.assertRaises(state.StepDependencyError):
                            state.step_transition(task, "start", step)
                        checked += 1
        self.assertGreater(checked, 100)

    def test_the_resume_order_of_a_writing_task_is_the_plan_order(self):
        self.install(*WRITING)
        for request in ("この論文のイントロを推敲して", "Write the introduction and design Figure 1 for my CHI paper", "論文を書いて、最後にyomiyasuで推敲して", "査読コメントに対応して論文を修正して", "review my CHI draft before submission"):
            plan = router.build_plan(request, None, self.detect(), "claude", {"state_root": self.state})
            task = state.create(plan, request)["task_id"]
            order = []
            while (step := state.next_step(state.get(task))):
                order.append(step)
                state.step_transition(task, "start", step)
                state.step_transition(task, "done", step, "test", unverified=True)
            with self.subTest(request=request):
                self.assertEqual(order, [s["id"] for s in plan["steps"] if s["status"] != "skipped"])

    def test_text_delivered_in_chat_closes_an_edit_step_with_a_note(self):
        plan = router.build_plan("Polish my abstract", None, self.detect(), "claude", {"state_root": self.state})
        task = state.create(plan, "x")["task_id"]
        state.step_transition(task, "start", "polish")
        state.step_transition(task, "done", "polish", "text returned in chat", no_changes=True)
        self.assertEqual(state.get(task)["step_status"]["polish"], "done")


class FifthSkillTests(WritingCase):
    """Adding a writing skill takes edits to registry/ only."""

    def test_registry_edit_is_enough(self):
        data = {name: copy.deepcopy(registry.load(name)) for name in ("skills", "capabilities", "upstreams")}
        host = {"install": "npx skills add someone/plain-english", "invocation": "/plain-english", "locations": [{"scope": "user", "path": ".claude/skills/plain-english", "source": "host"}]}
        data["upstreams"]["plain-english"] = {**data["upstreams"]["humanizer"], "repo": "https://example.com/plain-english", "hosts": {"claude": host, "codex": host, "cursor": host}}
        entry = copy.deepcopy(next(x for x in data["skills"] if x["id"] == "wstack.humanizer"))
        entry.update(id="wstack.plain-english", upstream="plain-english")
        data["skills"].append(entry)
        data["capabilities"]["prose_polish"]["owners"].insert(0, entry["id"])
        with patch.object(registry, "load", side_effect=data.__getitem__):
            self.assertTrue(registry.validate()["valid"])
            self.assertEqual(upstream_of(entry), "plain-english")
            missing = router.build_plan("Proofread this email", None, self.detect(), "claude", {"state_root": self.state})
            self.assertIn("plain-english", [x["skill"] for x in missing["missing_skills"]])
            folder = self.home / ".claude/skills/plain-english"
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text("fake")
            for request in ("Proofread this email", "Use plain-english on this paragraph"):
                plan = router.build_plan(request, None, self.detect(), "claude", {"state_root": self.state})
                self.assertEqual(plan["steps"][0]["owner"], "wstack.plain-english")
                self.assertTrue(plan["steps"][0]["invoke"].startswith("/plain-english "))


class CommandLineTests(WritingCase):
    def test_plan_command_prints_the_writing_plan(self):
        self.install("paper-writing")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["plan", "この論文をレビューして", "--json"]), 0)
        plan = json.loads(out.getvalue())
        self.assertEqual(plan["task_type"], "paper-review")
        self.assertEqual(state.get(plan["task_id"])["step_status"]["review"], "pending")

    def test_planning_runs_no_upstream_file(self):
        self.install(*WRITING)
        before = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        ran = []
        real = subprocess.run
        with patch.object(subprocess, "run", side_effect=lambda args, **options: ran.append(args) or real(args, **options)):
            router.build_plan("Review my paper", None, self.detect(), "claude", {"state_root": self.state})
        self.assertFalse([args for args in ran if str(self.home) in " ".join(map(str, args))])
        self.assertEqual({p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}, before)


if __name__ == "__main__":
    unittest.main()
