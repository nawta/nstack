"""The type `kaggle-survey`: how a request gets it, and its plan with the skills installed, missing, damaged and turned off."""
import json
import unittest

from nstack import install, policy, registry, router, state
from nstack.classify import classify
from tests.test_kaggle_skills import ENTRY, SKILLS, KaggleCase
from tests.writing_fixtures import ROOT, least

REQUEST = "name-that-llm コンペのディスカッションと上位解法を集めて"
STEPS = {"discussions": "kaggle-discussion-sync", "writeups": "kaggle-writeup-fetch", "models": "kaggle-model-sync", "leak_scan": "kaggle-model-leak-scan"}
# What only the words of a step for the built-in agent hold.
BY_HAND = ("by hand", "only Kaggle's official API, command line or MCP endpoint and the Hugging Face Hub API", "no browser, no scraper and no fetch of a Kaggle page", "section 4 of Kaggle's Terms forbids scraping")

# What each request gets without --type: the type and the confidence that 736dc17 gave it, the last version without the Kaggle skills.
SURVEYS = {
    REQUEST: ("investigation", "none"),
    "Kaggle の name-that-llm で公開モデルがリークしていないか調べて": ("investigation", "none"),
    "Collect the discussions and the top write-ups of the Kaggle competition name-that-llm": ("investigation", "none"),
    "Which public models do people use in this Kaggle competition, and is any of them leaked?": ("investigation", "none"),
}
# Each of these has words of a survey and asks for other work, or for more than a survey. A survey in their place would leave that work out and look complete.
OTHERS = {
    "Kaggle コンペの公開モデルをアンサンブルして、CV と LB の差を確認して": ("investigation", "none"),
    "Kaggle コンペの公開モデルを読み込むとエラーになる。原因を調べて": ("bug-fix", "high"),
    "Benchmark the public models of this Kaggle competition and show the latency": ("performance", "high"),
    "Kaggle の speech-to-text の公開データセットを調べて": ("investigation", "none"),
    "このコンペで自分のモデルがリークしていないか確認して": ("investigation", "none"),
    "このコンペの現在の解法にリークがないか確認して": ("investigation", "none"),
    "このコンペの推論コードで使われているモデルが学習時と同じか確認して": ("investigation", "none"),
    "Check whether my XGBoost model leaked the label in this Kaggle competition": ("investigation", "none"),
    "Check my best solution for this Kaggle competition for leakage": ("investigation", "none"),
    "コンペの上位解法を調べて、特徴量を追加してもらえますか": ("feature", "high"),
    "コンペの上位解法を調べて、特徴量を追加していただけますか": ("feature", "high"),
    "コンペの上位解法を確認して、CVの分割を変更して": ("investigation", "none"),
    "コンペの上位解法を調べて、実装したいです": ("feature", "high"),
    "Collect the public models of this Kaggle competition, then ensemble them with my model": ("investigation", "none"),
    "Kaggleコンペの自分のモデルのリークを調べて": ("investigation", "none"),
    "このコンペの公開モデルを使うコードをレビューして。データリークがないか確認して": ("review-only", "high"),
    "このコンペのディスカッションを取得するAPIを追加したい": ("feature", "high"),
    "Kaggle コンペでモデルのリークがないか、交差検証の分割を確認して": ("investigation", "none"),
    "Kaggle コンペの公開モデルを使った自分の OOF スコアを確認して": ("investigation", "none"),
    "asl-signs のディスカッションだけ集めて。モデルの調査はしないで": ("investigation", "high"),
    "Kaggle コンペのスコアを上げるために特徴量を追加して": ("feature", "high"),
    "Fix the bug in my Kaggle submission script": ("bug-fix", "high"),
}


class SurveyTypeTests(unittest.TestCase):
    def test_no_request_gets_the_type_without_asking_for_it_by_name(self):
        for request, before in {**SURVEYS, **OTHERS}.items():
            with self.subTest(request=request):
                found = classify(request)
                self.assertEqual((found["task_type"], found["confidence"]), before)

    def test_a_request_that_looks_like_a_survey_gets_a_hint(self):
        for request in (*SURVEYS, "Kaggle competitionのdiscussionを集めて", "I want to enter a Kaggle competition.\nCollect its discussions."):
            with self.subTest(request=request):
                self.assertEqual(classify(request)["kaggle_hint"], ["kaggle-survey"])
        for request in ("Summarize the discussion section of this paper", "Which public models support tool use?", "Kaggle コンペのスコアを上げるために特徴量を追加して"):
            with self.subTest(request=request):
                self.assertNotIn("kaggle_hint", classify(request))

    def test_the_type_is_reached_by_its_name_and_then_needs_no_hint(self):
        for request in (REQUEST, "the request"):
            with self.subTest(request=request):
                found = classify(request, "kaggle-survey")
                self.assertEqual((found["task_type"], found["confidence"]), ("kaggle-survey", "override"))
                self.assertNotIn("kaggle_hint", found)
        self.assertNotIn("kaggle_hint", classify(REQUEST, "investigation"))


class SurveyPlanTests(KaggleCase):
    def survey(self, host="claude", profile=None, **overrides):
        return router.build_plan(REQUEST, profile, self.detect(host), host, {"type": "kaggle-survey", "state_root": self.state, **overrides})

    def collecting(self, plan):
        return {step["id"]: step for step in plan["steps"] if step["id"] in STEPS}

    def assertByHand(self, step):
        self.assertEqual((step["owner"], step["status"], step["fallback_used"]), ("builtin.investigate", "degraded", True))
        for words in BY_HAND:
            self.assertIn(words, step["brief"])

    def assertSkill(self, step):
        entry = ENTRY[STEPS[step["id"]]]
        self.assertEqual((step["owner"], step["provider"], step["status"], step["fallback_used"], step["reason"]), (entry, "kstack", "available", False, ""))
        self.assertTrue(step["invoke"].startswith(f"/{STEPS[step['id']]} --competition <slug>, where <slug> is the slug of the competition that the request names."), step["invoke"])
        for words in BY_HAND:
            self.assertNotIn(words, step["brief"])

    def test_each_skill_owns_a_step_and_the_summary_waits_for_all_of_them(self):
        self.install(*SKILLS)
        plan = self.survey()
        self.assertEqual(plan["task_type"], "kaggle-survey")
        self.assertEqual({step["id"]: step["requires"] for step in plan["steps"]}, {**dict.fromkeys(STEPS, []), "summary": list(STEPS)})
        for step in self.collecting(plan).values():
            with self.subTest(step=step["id"]):
                self.assertSkill(step)
        self.assertEqual((plan["skipped_steps"], plan["warnings"]), ([], []))
        self.assertNotIn("missing_skills", plan)

    def test_the_summary_is_built_in_work_that_only_reads(self):
        for installed in ((), SKILLS):
            self.install(*installed)
            summary = self.step(self.survey(), "summary")
            with self.subTest(installed=installed):
                self.assertEqual((summary["owner"], summary["status"], summary["fallback_used"]), ("builtin.investigate", "available", False))
                self.assertTrue(registry.by_id(summary["owner"])["read_only"])
                self.assertIn("Change no file.", summary["brief"])

    def test_without_a_skill_each_step_goes_to_the_built_in_agent_and_the_plan_says_how_to_install_it(self):
        plan = self.survey()
        for step in self.collecting(plan).values():
            with self.subTest(step=step["id"]):
                self.assertByHand(step)
                self.assertEqual(step["reason"], f"{ENTRY[STEPS[step['id']]]} not used: not installed")
        self.assertEqual([(item["skill"], item["steps"]) for item in plan["missing_skills"]], [(name, [step]) for step, name in STEPS.items()])
        for item in plan["missing_skills"]:
            with self.subTest(skill=item["skill"]):
                self.assertEqual(item["install"], registry.load("upstreams")[item["skill"]]["hosts"]["claude"]["install"])
                self.assertIn(f"~/.claude/skills/{item['skill']}", item["install"])

    def test_one_missing_skill_leaves_the_other_steps_as_they_are(self):
        for gone, missing in STEPS.items():
            self.install(*SKILLS)
            (self.home / ".claude/skills" / missing / "SKILL.md").unlink()
            plan = self.survey()
            with self.subTest(missing=missing):
                self.assertEqual([item["skill"] for item in plan["missing_skills"]], [missing])
                for name, step in self.collecting(plan).items():
                    (self.assertByHand if name == gone else self.assertSkill)(step)

    def test_a_copy_without_a_needed_file_owns_nothing_and_the_plan_names_the_file(self):
        self.install(*SKILLS)
        (self.home / ".claude/skills/kaggle-model-sync/scripts/modelsync/rows.py").unlink()
        plan = self.survey()
        models, (missing,) = self.step(plan, "models"), plan["missing_skills"]
        self.assertByHand(models)
        self.assertEqual(models["reason"], "kstack.model-sync not used: the installed copy has no scripts/modelsync/rows.py")
        self.assertEqual((missing["skill"], missing["steps"], missing["missing_files"]), ("kaggle-model-sync", ["models"], ["scripts/modelsync/rows.py"]))
        self.assertIn("git clone", missing["install"])

    def test_a_host_that_no_skill_documents_gets_built_in_steps_and_no_install_command(self):
        for host in ("codex", "cursor"):
            self.install(*SKILLS, host=host)
            plan = self.survey(host)
            with self.subTest(host=host):
                for step in self.collecting(plan).values():
                    self.assertByHand(step)
                    self.assertEqual(step["reason"], f"{ENTRY[STEPS[step['id']]]} not used: unsupported on {host}")
                self.assertNotIn("missing_skills", plan)

    def test_a_provider_that_is_turned_off_is_not_used_and_not_offered_for_install(self):
        # As in a writing plan: nobody misses a skill that the user turned off.
        for profile, config in ((None, "[providers.kstack]\nenabled = false\n"), ("minimal", "")):
            (self.state / "config.toml").write_text(config)
            for installed in ((), SKILLS):
                self.install(*installed)
                plan = self.survey(profile=profile)
                with self.subTest(profile=profile, installed=installed):
                    for step in self.collecting(plan).values():
                        self.assertByHand(step)
                        self.assertEqual(step["reason"], f"{ENTRY[STEPS[step['id']]]} not used: providers.kstack is turned off")
                    self.assertNotIn("missing_skills", plan)

    def test_turning_off_the_writing_skills_leaves_the_kaggle_skills_on(self):
        self.install(*SKILLS)
        (self.state / "config.toml").write_text("[providers.wstack]\nenabled = false\n")
        for step in self.collecting(self.survey()).values():
            self.assertSkill(step)

    def test_no_step_can_publish_pay_or_write_memory(self):
        publishing = {"commit", "open_pr", "push", "merge", "release", "deploy", "memory_read", "memory_write"}
        self.install(*SKILLS)
        for host in registry.HOSTS:
            for profile in ("minimal", "product", "engineering", "research", "autonomous"):
                plan = self.survey(host, profile)
                with self.subTest(host=host, profile=profile):
                    self.assertEqual([step["id"] for step in plan["steps"]], [*STEPS, "summary"])
                    self.assertEqual(plan["warnings"], [])
                    for step in plan["steps"]:
                        owner = registry.by_id(step["owner"])
                        self.assertLessEqual({effect for effect, present in owner["side_effects"].items() if present}, {"edits_files"})
                        self.assertEqual((policy.gates(step), publishing.intersection([step["capability"]])), ([], set()))

    def test_the_step_for_the_models_rules_out_the_page_source(self):
        self.install(*SKILLS)
        for request in (REQUEST, "Kaggle の name-that-llm コンペで使われているモデルを --source page で調べて"):
            plan = router.build_plan(request, None, self.detect(), "claude", {"type": "kaggle-survey", "state_root": self.state})
            with self.subTest(request=request):
                self.assertEqual(plan["task_type"], "kaggle-survey")
                invoke = self.step(plan, "models")["invoke"]
                self.assertIn("Never pass --source page", invoke)
                self.assertEqual(invoke.count("--source page"), 1)

    def test_every_owner_works_to_the_same_criteria(self):
        before = self.survey()
        self.install(*SKILLS)
        for by_hand, skill in zip(before["steps"], self.survey()["steps"], strict=True):
            with self.subTest(step=skill["id"]):
                self.assertEqual(by_hand["done_when"], skill["done_when"])
                if skill["id"] in STEPS:
                    self.assertIn("The run ended with exit code 0, or the report of the step says what is incomplete and why.", skill["done_when"])

    def test_the_command_line_prints_an_install_command_that_runs(self):
        code, out, _ = self.cli("plan", REQUEST, "--type", "kaggle-survey", "--host", "claude", "--no-save", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["missing_skills"][0]["install"], registry.load("upstreams")["kaggle-discussion-sync"]["hosts"]["claude"]["install"])

    def test_the_steps_run_in_any_order_and_the_summary_comes_last(self):
        self.install(*SKILLS)
        _, out, _ = self.cli("plan", REQUEST, "--type", "kaggle-survey", "--json")
        task = json.loads(out)["task_id"]
        for step in reversed(STEPS):
            self.assertEqual(self.cli("step", "start", task, step)[0], 0)
        self.assertEqual(self.cli("step", "start", task, "summary")[0], 2)
        for step in STEPS:
            self.assertEqual(self.cli("step", "done", task, step)[0], 2, "a step needs a finding before it is done")
            self.assertEqual(self.cli("state", "append", task, "review_findings", json.dumps({"report": step, "exit_code": 0}), "--step", step)[0], 0)
            self.assertEqual(self.cli("step", "done", task, step)[0], 0)
        self.assertEqual([self.cli("step", action, task, "summary")[0] for action in ("start", "done")], [0, 0])
        self.assertEqual(set(state.get(task)["step_status"].values()), {"done"})

    def test_a_reading_is_refused_because_the_plan_cannot_keep_to_one(self):
        with self.assertRaisesRegex(ValueError, "a kaggle-survey plan cannot keep to a reading"):
            self.survey(reading=least("paper-draft"))

    def test_the_skill_tells_the_host_when_to_choose_the_type_and_how_to_run_its_steps(self):
        procedure = (ROOT / "skills/nstack/SKILL.md.tmpl").read_text(encoding="utf-8")
        for item, words in ((1, "asks only to collect or check what is public about a Kaggle competition, the type is `kaggle-survey`, whether or not `classification.kaggle_hint` names it, and you choose it"),
                            (1, "It is not `kaggle-survey` if the request asks to change code, to fix something, or to check the user's own model, data split, features or scores, also when it mentions a leak"),
                            (1, "If a request asks for both, ask the user which plan to make first, and do not choose"), (4, "the slug of the competition in place of `<slug>`"), (4, "append the exit code of the run, the path of its report and what is incomplete to `review_findings`")):
            with self.subTest(words=words):
                self.assertIn(words, procedure.split(f"\n{item}. ")[1].split(f"\n{item + 1}. ")[0])

    def test_doctor_validates_a_project_that_turns_the_provider_off(self):
        (self.project / ".nstack").mkdir()
        (self.project / ".nstack/config.toml").write_text("[providers.kstack]\nenabled = false\n")
        self.assertEqual(install.doctor(self.home, self.project)["config_validation"], {"valid": True})


if __name__ == "__main__":
    unittest.main()
