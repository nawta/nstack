"""The type `kaggle-survey`: which requests get it, and its plan with the skills installed, missing, damaged and turned off."""
import json
import unittest

from nstack import install, policy, registry, router, state
from nstack.classify import classify
from tests.engineering_plans import requests
from tests.test_kaggle_skills import ENTRY, SKILLS, KaggleCase
from tests.writing_fixtures import ROOT

REQUEST = "name-that-llm コンペのディスカッションと上位解法を集めて"
STEPS = {"discussions": "kaggle-discussion-sync", "writeups": "kaggle-writeup-fetch", "models": "kaggle-model-sync", "leak_scan": "kaggle-model-leak-scan"}
# What only the words of a step for the built-in agent hold.
BY_HAND = ("by hand", "only Kaggle's official API, command line or MCP endpoint and the Hugging Face Hub API", "no browser, no scraper and no fetch of a Kaggle page", "section 4 of Kaggle's Terms forbids scraping")

SURVEYS = (
    REQUEST,
    "Kaggle の name-that-llm で公開モデルがリークしていないか調べて",
    "Collect the discussions and the top write-ups of the Kaggle competition name-that-llm",
    "Which public models do people use in this Kaggle competition, and is any of them leaked?",
    # The requests that the four skills give as their own examples, with a competition.
    "name-that-llm コンペの discussion を取ってきて",
    "Kaggle コンペの上位 vote の議論を Markdown に保存して",
    "asl-signs コンペの writeup を取ってきて",
    "kaggle の asl-signs コンペの上位解法を全部 markdown で保存して",
    "このコンペで使われているモデルを調べて",
    "name-that-llm コンペで人気のモデルを教えて",
    "このコンペの公開ノートブックが使っている重みを一覧にして",
    "name-that-llm コンペの重みが公開されていないか確認して",
    "Kaggle コンペのテストデータが出回っていないか確認して",
    "このコンペのモデルが Hugging Face にリークしていないか見て",
    # Other words for the same work, also where they make another type score.
    "Kaggle competitionのdiscussionを集めて",
    "コンペのディスカッションを調査してまとめて",
    "このコンペのディスカッションのまとめを作成して",
    "コンペで公開されているデータセットの一覧を作って",
    "スコアを上げたいので、コンペの上位解法を調べて",
    "Fetch all write-ups of https://www.kaggle.com/competitions/asl-signs",
    "Collect the discussions of name-that-llm on Kaggle",
    "Collect the discussions and write-ups of this competition",
    "Find leaked models for the Kaggle competition name-that-llm",
    "Check whether the weights of this Kaggle competition have been leaked",
    "Make a list of the public datasets that people use in this Kaggle competition",
    "Summarize the winning solutions of the Kaggle competition asl-signs",
    "What public models are used in the name-that-llm competition?",
    "Collect the discussions on how to speed up inference in this Kaggle competition",
    "Collect the forum discussions about submission errors in this Kaggle competition",
    "他の参加者が使っているモデルを教えて。コンペは name-that-llm です",
    "銀メダル以上の解法を集めて。対象は birdclef-2026 コンペ",
    "Scan Hugging Face for models leaked from this Kaggle competition",
    "Research the top solutions of past Kaggle competitions on bird sounds",
    "Collect what is public about the Kaggle competition name-that-llm: discussions, write-ups, models and leaks",
)
# Requests about Kaggle or about a competition, or with the words for what the survey collects, each with the type that it had before this one.
OTHERS = {
    "Kaggle コンペのスコアを上げるために特徴量を追加して": "feature",
    "Fix the bug in my Kaggle submission script": "bug-fix",
    "Kaggle コンペのベースラインを実装して": "feature",
    "Train a model for the Kaggle competition name-that-llm": "investigation",
    "Kaggle コンペの学習データにリークがないか確認して": "investigation",
    "Check my features for target leakage in this Kaggle competition": "investigation",
    "Check whether my model leaked the label in this Kaggle competition": "investigation",
    "この Kaggle コンペの評価指標を教えて": "investigation",
    "What is the evaluation metric of this Kaggle competition?": "investigation",
    "Kaggle コンペの提出ファイルを確認して": "investigation",
    "Run an ablation on the learning rate for the Kaggle competition": "research",
    "Check whether public models are allowed by the rules of this Kaggle competition": "investigation",
    "このコンペで公開モデルが使えるか確認して": "investigation",
    "Kaggle コンペの公開 LB のスコアを確認して": "investigation",
    "Download the Kaggle competition data": "investigation",
    "Find a solution for the OOM error in the Kaggle competition notebook": "bug-fix",
    # Code that works with the same things is a change to code.
    "Add a script that downloads the discussions of a Kaggle competition": "feature",
    "Write code that collects the discussions of a Kaggle competition": "investigation",
    "I want a script that collects the write-ups of a Kaggle competition": "investigation",
    "Fix the script that collects the discussions of a Kaggle competition": "bug-fix",
    "Check the PR that collects the discussions of the Kaggle competition": "investigation",
    "コンペのディスカッションを集めるスクリプトを書いて": "investigation",
    "コンペのディスカッションを取得する機能を追加して": "feature",
    "コンペのディスカッションを取得するスクリプトが動かないので直して": "bug-fix",
    "コンペの上位解法を調べて、特徴量を追加して": "feature",
    "Read the top solutions of the Kaggle competition and implement the best one": "feature",
    "How does this repository fetch the discussions of a Kaggle competition?": "investigation",
    "Improve my Kaggle competition model using the top solutions": "investigation",
    "Reproduce the 1st place solution of the Kaggle competition asl-signs": "investigation",
    "Check why the discussion sync fails for this Kaggle competition": "bug-fix",
    # The user's own work in a competition is not what the survey collects.
    "Write a discussion post for the Kaggle competition": "feature",
    "Kaggle コンペのチームメイトとの議論をまとめて": "investigation",
    "コンペの write-up を書いて": "investigation",
    "Check my write-up for the Kaggle competition": "investigation",
    "Write up my solution for the Kaggle competition": "investigation",
    "コンペの自分の解法をまとめて": "investigation",
    "Explain the 1st place solution of this Kaggle competition": "investigation",
    # Kaggle without a competition, and discussions and models without Kaggle.
    "Find public datasets on Kaggle for sentiment analysis": "investigation",
    "Kaggle の公開データセットを調べて": "investigation",
    "Kaggle のディスカッションを集めて": "investigation",
    "Find public datasets for speech-to-text on Kaggle": "investigation",
    "Summarize the discussion section of this paper": "investigation",
    "Collect the discussions about the release from Slack": "investigation",
    "Which public models support tool use?": "feature",
    "Check for leaked credentials in the repository": "investigation",
    "デザインコンペの応募ページを確認して": "investigation",
}


class SurveyClassifierTests(unittest.TestCase):
    def test_a_request_to_collect_or_check_what_is_public_about_a_competition_is_a_survey(self):
        for request in SURVEYS:
            with self.subTest(request=request):
                found = classify(request)
                self.assertEqual((found["task_type"], found["confidence"]), ("kaggle-survey", "high"))

    def test_any_other_request_keeps_its_type(self):
        for request, kind in OTHERS.items():
            with self.subTest(request=request):
                self.assertEqual(classify(request)["task_type"], kind)

    def test_no_request_of_the_two_lists_matches_the_rule(self):
        for _, request in (*requests("engineering"), *requests("writing")):
            with self.subTest(request=request):
                self.assertNotIn("kaggle-survey", [rule["type"] for rule in classify(request)["matched_rules"]])


class SurveyPlanTests(KaggleCase):
    def survey(self, host="claude", profile=None, **overrides):
        return router.build_plan(REQUEST, profile, self.detect(host), host, {"state_root": self.state, **overrides})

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
            plan = router.build_plan(request, None, self.detect(), "claude", {"state_root": self.state})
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
        code, out, _ = self.cli("plan", REQUEST, "--host", "claude", "--no-save", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["missing_skills"][0]["install"], registry.load("upstreams")["kaggle-discussion-sync"]["hosts"]["claude"]["install"])

    def test_the_steps_run_in_any_order_and_the_summary_comes_last(self):
        self.install(*SKILLS)
        _, out, _ = self.cli("plan", REQUEST, "--json")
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

    def test_the_skill_tells_the_host_when_to_choose_the_type_and_how_to_run_its_steps(self):
        procedure = (ROOT / "skills/nstack/SKILL.md.tmpl").read_text(encoding="utf-8")
        for item, words in ((1, "plan it with `--type kaggle-survey`"), (4, "the slug of the competition in place of `<slug>`"), (4, "append the exit code of the run, the path of its report and what is incomplete to `review_findings`")):
            with self.subTest(words=words):
                self.assertIn(words, procedure.split(f"\n{item}. ")[1].split(f"\n{item + 1}. ")[0])

    def test_doctor_validates_a_project_that_turns_the_provider_off(self):
        (self.project / ".nstack").mkdir()
        (self.project / ".nstack/config.toml").write_text("[providers.kstack]\nenabled = false\n")
        self.assertEqual(install.doctor(self.home, self.project)["config_validation"], {"valid": True})


if __name__ == "__main__":
    unittest.main()
