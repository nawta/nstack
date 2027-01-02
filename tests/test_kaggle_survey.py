"""The type `kaggle-survey`: how a request gets it, and its plan with the skills installed, missing, damaged and turned off."""
import json
import re
import unittest
from unittest.mock import patch

from nstack import install, policy, registry, router, state
from nstack.classify import classify
from tests.test_kaggle_skills import BLOCKED, CHANGED, DETACHED, ENTRY, PLAIN, SKILLS, KaggleCase, git, make_clone
from tests.writing_fixtures import ROOT, least

REQUEST = "name-that-llm コンペのディスカッションと上位解法を集めて"
STEPS = {"discussions": "kaggle-discussion-sync", "writeups": "kaggle-writeup-fetch", "models": "kaggle-model-sync", "leak_scan": "kaggle-model-leak-scan"}
# What only the brief of a step for the built-in agent holds.
BY_HAND = ("do it by hand", "Write no file.", "For Kaggle, use only its official API, command line or MCP endpoint, and fetch no Kaggle page with a browser, a scraper or any other tool, also not one that a search finds, because section 4 of Kaggle's Terms forbids scraping.",
           "For Hugging Face, use only the Hub API.", "Search the web only where this brief tells you to.")
# What the invocation of each skill says of its options.
OPTIONS = "Use the options that the page of the skill tells you to use in the case at hand and those that the request asks for, and name each one in the finding."
# What a finding has to hold, and when the step is not done, for a step that the skill did and for one that was done by hand.
RAN = ("The run ended with exit code 0, also when nothing was new, nothing was found or everything was unchanged, and the finding gives the counts. Or it ended with exit code 1 and a result of this run, which it saved or checked and found unchanged, and the finding says what failed. "
       "After exit code 1 and no result of this run, after exit code 2 or 3, and after a run that ended without one of the exit codes 0 to 3, for example because a time limit or a signal ended it, run `nstack step fail` for this step with the exit code, if there is one, and the reason in the note. Then append no finding of that run, use no file that it left, and use no report that lies in the folder. There is no result of this run if the output has a line with [FATAL] or a traceback, or if every item failed. If the output says that the skill `needs Python`, show the user that message and run the command in its last line only after a yes, because it installs libraries.",
       "The finding holds the command with its options, the exit code, the commit of the copy of the skill, the path of the report, the time that the report gives for itself if it gives one, and what is incomplete. The commit is the answer of `git -C <folder> rev-parse HEAD` for the folder of the skill, or \"unknown\" if that folder has no .git of its own. "
       "The finding also names each item of this run that succeeded: the topics, the write-ups or the report file. A file that only an earlier run left in the folder is no such item.")
# How a run can end, as an exit code and whether there is a result of this run, and whether the step is done then. Every text that decides about a run names these ends and no other one.
ENDS = {("0", None): "done", ("1", "a"): "done", ("1", "no"): "failed", ("2 or 3", None): "failed", ("without one of the exit codes 0 to 3", None): "failed"}
END = r"(?:exit code (\d(?: or \d)?)|(without one of the exit codes 0 to 3))(?:,? (?:with|and) (a|no) result of this run)?"
# The words with which a text may explain an end, and words that would name another one.
EXPLAINED = r"no file that it left|nothing (?:was )?(?:new|found)|everything (?:was )?unchanged|saved or checked and (?:found )?unchanged|\[FATAL\]|a traceback|every item failed|what failed"
OTHER_END = r"(?i)exit code \d|\bnothing\b|\bsaved?\b|\bwr[io]te|\bwritten\b|\bfiles?\b|\bcrash|\btraceback|\bFATAL\b|\bmissing\b|\bpartial|\bincomplete\b|\bcomplete\b|\bstopped\b"
# What the invocation of each skill says of the end that its launcher gives.
NO_PYTHON = "If the output then says that the skill `needs Python`, it found no Python that can run it, and it requested and wrote nothing."
# What every text about the end of a run has the host agent do then.
ONLY_AFTER_A_YES = r"`needs Python`.*that message,? and runs? the command in its last line only after a yes, because it installs libraries\."
FOUND_BY_HAND = ("The finding says that the step was done by hand, and holds what was found, the address of each source, the time and what is incomplete. It has no exit code, because no skill ran. No file was written.",)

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
        self.assertNotRegex(step["brief"], r"(?i)\bsave\b|exit code")
        self.assertTrue(set(FOUND_BY_HAND) <= set(step["done_when"]) and not set(RAN) & set(step["done_when"]), step["done_when"])
        self.assertTrue(registry.by_id(step["owner"])["read_only"])

    def assertSkill(self, step):
        entry = ENTRY[STEPS[step["id"]]]
        self.assertEqual((step["owner"], step["provider"], step["status"], step["fallback_used"], step["reason"]), (entry, "kstack", "available", False, ""))
        self.assertTrue(step["invoke"].startswith(f"/{STEPS[step['id']]} --competition <slug>, where <slug> is the slug of the competition that the request names."), step["invoke"])
        for words in BY_HAND:
            self.assertNotIn(words, step["brief"])
        self.assertTrue(set(RAN) <= set(step["done_when"]) and not set(FOUND_BY_HAND) & set(step["done_when"]), step["done_when"])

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

    def test_every_owner_is_told_to_take_the_competition_from_the_request_and_to_ask_when_it_names_none(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey(), self.survey("codex")):
            for step in self.collecting(plan).values():
                with self.subTest(host=plan["host"], step=step["id"], owner=step["owner"]):
                    self.assertIn("The competition is the one that the request names. If the request names none, ask the user which one it is before you start.", step["brief"])

    def test_the_invocation_says_what_each_exit_code_of_the_skill_means(self):
        self.install(*SKILLS)
        steps = self.collecting(self.survey())
        for step, *meanings in (
            ("discussions", "0 means that every chosen topic was saved or is unchanged, or that the competition has none. Comments can still be missing.", "1 means that topics are missing. If the output then has a line with [FATAL] or `No discussions found`, or if every topic failed, there is no result of this run, so the step failed.", "2 means a wrong argument", "3 means a crash, which can come after topics were saved, or that the skill did not start. The files may be older than the run.", NO_PYTHON),
            ("writeups", "0 means that the run ended, also when some write-ups failed and when it found none", "1 means that write-ups failed and no file is new or changed. The write-ups that are unchanged are then the result of this run. If the output has a line with [FATAL] or a Python traceback, or if every write-up failed, there is no result of this run, so the step failed.", "2 means a wrong argument", "3 means that the skill did not start.", NO_PYTHON),
            ("models", "0 means a complete run, also when it found nothing", "1 means an incomplete run, whose report gives the reason in its first line", "2 means a wrong argument, and no file is of this run", "3 means that no file is of this run, also when this run found nothing and an earlier one in the same folder found something, and when the skill did not start.", NO_PYTHON),
            ("leak_scan", "0 means that no request failed, also when there is no candidate", "1 means that some requests failed and the results are partial. 2 means", "2 means a wrong argument", "3 means that the files are not of this run, also when the skill did not start.", NO_PYTHON),
        ):
            for words in meanings:
                with self.subTest(step=step, words=words):
                    self.assertIn(words, steps[step]["invoke"].split("Exit codes: ")[1])

    def test_every_text_decides_in_the_same_way_whether_a_run_is_done_or_failed(self):
        self.install(*SKILLS)
        procedure, readme, changelog = ((ROOT / file).read_text(encoding="utf-8") for file in ("skills/nstack/SKILL.md.tmpl", "README.md", "CHANGELOG.md"))
        texts = {f"the step {step['id']}": step["done_when"][0] for step in self.collecting(self.survey()).values()}
        texts["the skill"] = "\n".join(line for line in procedure.splitlines() if line.startswith("   - **A run "))
        texts["the README"] = readme.split("**After a run.**")[1].split("\n\n")[1]
        texts["the changelog"] = next(line for line in changelog.splitlines() if "the exit codes of its skill" in line)
        for name, text in texts.items():
            with self.subTest(text=name):
                found = {end: "failed" if re.search(r"(?i)step fail|\b(?:run|it) failed after|\| failed", sentence) else "done"
                         for sentence in re.split(r"(?<=\.)\s|\n", text) for end in ((match[1] or match[2], match[3]) for match in re.finditer(END, sentence))}
                self.assertEqual({(code, result or None): end for (code, result), end in found.items()}, ENDS)
                self.assertNotRegex(re.sub(f"{END}|{EXPLAINED}", "", text), OTHER_END)
                self.assertRegex(text, r"saved or checked and (?:found )?unchanged")
                for example in ("new", "found", "unchanged", "[FATAL]", "a traceback", "every item failed", "the counts", "what failed", "a time limit or a signal", "no file that it left"):
                    self.assertIn(example, text)

    def test_every_text_leaves_the_command_that_installs_libraries_to_the_user(self):
        self.install(*SKILLS)
        procedure, readme, changelog = ((ROOT / file).read_text(encoding="utf-8") for file in ("skills/nstack/SKILL.md.tmpl", "README.md", "CHANGELOG.md"))
        texts = {f"the step {step['id']}": step["done_when"][0] for step in self.collecting(self.survey()).values()}
        texts["the skill"] = procedure.split("\n4. ")[1].split("\n5. ")[0]
        texts["the README"] = readme.split("## Kaggle competitions (KStack)")[1].split("\n## ")[0]
        texts["the changelog"] = next(line for line in changelog.splitlines() if "the exit codes of its skill" in line)
        for name, text in texts.items():
            with self.subTest(text=name):
                self.assertEqual(len(re.findall(ONLY_AFTER_A_YES, text)), 1)
        # What a person has to know before the yes, and what follows the command.
        for words in ("the command can empty the environment that all Kaggle skills share, and that the other skills then need their own setup again", "If the command ends with exit code 0, start the step again. If it ends in any other way, tell the user what it printed. Then, or after a no, run `step skip` as above.", "Remove no folder yourself, also when a message says to."):
            with self.subTest(words=words):
                self.assertIn(words, texts["the skill"])

    def test_the_invocation_says_when_a_run_with_exit_code_1_has_no_result(self):
        self.install(*SKILLS)
        for step in self.collecting(self.survey()).values():
            with self.subTest(step=step["id"]):
                codes = step["invoke"].split("Exit codes: ")[1]
                # kaggle-model-sync and kaggle-model-leak-scan end with 1 only after they wrote their report.
                self.assertEqual([bool(re.search("no result of this run", sentence)) for sentence in codes.split(". ") if "the step failed" in sentence], [] if step["id"] in ("models", "leak_scan") else [True])
                self.assertNotIn("saved nothing", step["invoke"])

    def test_the_step_for_the_write_ups_says_why_its_command_needs_time(self):
        self.install(*SKILLS)
        self.assertIn("Give the command a long time limit, or run it in the background. It waits about a second between two write-ups, so a long list takes minutes, and its output can stay empty until it ends. A run that is cut off can leave files without a line of output, and then the step failed.", self.step(self.survey(), "writeups")["invoke"])

    def test_the_finding_names_what_this_run_gave_and_the_summary_reads_nothing_else(self):
        self.install(*SKILLS)
        plan = self.survey()
        steps = self.collecting(plan)
        for step, words in (("discussions", "name the folder and the id and the title of each topic of this run that succeeded. Below such a topic, the output has `-> new`, `-> updated` or `-> unchanged`."),
                            ("discussions", "The folder also keeps topics of earlier runs and of other competitions, and it can hold an older file of a topic that failed."),
                            ("writeups", "name the folder, the counts of the run, the write-ups that failed, and the id and the title of each write-up of this run that succeeded. Below such a write-up, the output has `-> new`, `-> updated` or `-> unchanged`."),
                            ("writeups", "The folder can hold an older file of a write-up that failed or that this run did not take."),
                            ("models", "The report gives its time in the line `Run`."), ("leak_scan", "The report gives its time in the line `Generated`.")):
            with self.subTest(step=step, words=words):
                self.assertIn(words, steps[step]["invoke"])
        summary = self.step(plan, "summary")
        for words in ("Read only the items that the findings of this task name as the result of their run, and the findings themselves.",
                      "Read no other file, also when one lies in the same folder and also when a run partly failed, because it can be of an earlier run or of another competition.",
                      "Before you use a report that gives a time for itself, compare that time with the one in the finding. If they differ, another run wrote the report, so do not use it and say so."):
            with self.subTest(words=words):
                self.assertIn(words, summary["brief"])
        for words in ("It read only the findings of this task and the items that they name as the result of their run, and each of these is about the competition of this task. It read no file that an earlier run left in the same folder, also when a run partly failed.",
                      "Each report that it used and that gives a time for itself has the time that the finding names."):
            with self.subTest(words=words):
                self.assertIn(words, summary["done_when"])

    def test_the_step_for_the_models_needs_the_metric_and_calls_no_model_used(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            models = self.step(plan, "models")
            text = " ".join((models["brief"], *models["done_when"]))
            for words in ("find the metric of the competition and which direction of it is better, in the files of the project or through Kaggle's official API. Ask the user if neither tells you.",
                          "attached to the public notebooks that were inspected",
                          "It names the metric of the competition, which direction of it is better, where that came from, and the options or the choice of notebooks.",
                          "an attachment does not prove that a notebook uses the model"):
                with self.subTest(owner=models["owner"], words=words):
                    self.assertIn(words, text)
            for step in (models, self.step(plan, "summary")):
                with self.subTest(owner=models["owner"], step=step["id"]):
                    self.assertNotRegex(" ".join((step["brief"], *step["done_when"])), r"(?:people|notebooks|competition) use\b|most used|used most")

    def test_the_leak_step_fetches_no_data_copies_no_value_and_runs_no_other_kaggle_skill(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            leak = self.step(plan, "leak_scan")
            for words in ("Judge each one by its card and the list of its file names.", "Download no weights, fetch no file of a dataset, run no code of a candidate and attach no model to a notebook.",
                          "If test data or labels seem to be published, report that and where, and copy no value of them into a finding or a file."):
                with self.subTest(owner=leak["owner"], words=words):
                    self.assertIn(words, leak["brief"])
            self.assertIn("If test data or labels seem to be published, it says so and where. It copies no value of them.", leak["done_when"])
        self.assertIn("Run no other Kaggle skill in this step, also where the page of the skill names kaggle-model-sync and kaggle-discussion-sync, because the plan has a step for each.", leak["invoke"])

    def test_only_the_leak_step_searches_the_web_and_every_owner_gets_one_rule_about_kaggle_pages(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            leak = self.step(plan, "leak_scan")
            with self.subTest(owner=leak["owner"]):
                self.assertEqual(len(re.findall(r"(?i)fetch no Kaggle page", f"{leak['brief']} {leak['invoke']}")), 1)
                self.assertIn("No Kaggle page was fetched.", " ".join(leak["done_when"]))
                self.assertEqual([step["id"] for step in plan["steps"] if "Search the web for places other than Kaggle and the Hugging Face Hub, and name every place that you searched in the finding." in step["brief"]], ["leak_scan"])
        self.assertIn("The page of the skill also has you search the web for other places. Fetch no Kaggle page for that with any tool, neither one that a search finds nor the rules of the competition.", leak["invoke"])

    def test_no_leak_candidate_is_not_reported_as_no_leak(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            leak, summary = self.step(plan, "leak_scan"), self.step(plan, "summary")
            with self.subTest(owner=leak["owner"]):
                self.assertIn("It names the search terms, the options if a script ran, every place that was searched, and the number of candidates. If there is none, it says that none was found there, and that this does not show that nothing is leaked.", leak["done_when"])
                self.assertIn("If you find no candidate, say where you looked, and do not say that nothing is leaked.", leak["brief"])
                self.assertIn("If there is no leak candidate, it says what was searched, that none was found there, and that this does not show that nothing is leaked.", summary["done_when"])
                self.assertIn("If no leak candidate was found, say what was searched and that this does not show that nothing is leaked.", summary["brief"])
        # The general rule of the skill would have a host record that there is no issue.
        rule, = (line for line in (ROOT / "skills/nstack/SKILL.md.tmpl").read_text(encoding="utf-8").splitlines() if "no issues were found" in line)
        self.assertIn("If nothing was found, record what was checked and that no issues were found, except in the step `leak_scan` of a `kaggle-survey`. Record there what its `done_when` asks for, because no candidate does not show that nothing is leaked.", rule)

    def test_labels_in_the_files_of_the_leak_scan_are_named_and_not_copied_and_no_text_calls_that_solved(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            for step in (self.step(plan, "leak_scan"), self.step(plan, "summary")):
                with self.subTest(owner=step["owner"], step=step["id"]):
                    self.assertIn("If the excerpt of a card or a score line in a report seems to hold test data or labels, it names the report and the candidate and copies no value further, and the user was told before the report was used or committed.", step["done_when"])
        kept = ("the first 2,000 characters of each card", "up to 20 score lines of at most 300 characters")
        for file in ("README.md", "docs/security.md"):
            text = (ROOT / file).read_text(encoding="utf-8")
            for words in (*kept, "NStack cannot change the script", "does not keep them out of the files"):
                with self.subTest(file=file, words=words):
                    self.assertIn(words, text)
        for words in kept:
            self.assertIn(words, self.step(plan, "leak_scan")["invoke"])

    def test_the_start_date_is_given_as_a_signal_that_drops_nothing(self):
        self.install(*SKILLS)
        invoke = self.step(self.survey(), "leak_scan")["invoke"]
        self.assertIn("--since drops no older repository. It gives 2 points to one that was created on that day or later, so an older one stands lower, and by default the script reads the cards of the first 40 only.", invoke)
        self.assertIn("Data that was public before the competition is a usual source of a leak, so look at the older candidates too.", invoke)

    def test_the_write_ups_come_in_the_order_of_their_votes_for_every_owner_and_keep_their_rank(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            step = self.step(plan, "writeups")
            with self.subTest(owner=step["owner"]):
                self.assertIn("The most votes come first, and the top N of a request are the N with the most votes, which need not have the best ranks.", step["brief"])
                self.assertIn("rank of each one in the competition where it is known", step["brief"])
                self.assertNotIn("best ranks first", step["brief"])
                self.assertIn("It gives the rank of each write-up in the competition where it is known, and says that the order and a top N go by votes and not by rank.", step["done_when"])
        for words in ("--top-n N takes the N write-ups with the most votes.", "The rank is `competition_ranking` in the head of each file, or null if Kaggle gives none."):
            with self.subTest(words=words):
                self.assertIn(words, step["invoke"])

    def test_the_step_for_the_models_gives_two_counts_under_their_names(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey()):
            step = self.step(plan, "models")
            with self.subTest(owner=step["owner"]):
                self.assertIn("report two counts for each of them, under their names: how many of these notebooks attach it, and how many distinct authors the notebooks that attach it have", step["brief"])
                self.assertIn("It gives two counts for each model and dataset that it names, and says which is which: the inspected notebooks that attach it, and the distinct authors of the notebooks that attach it.", step["done_when"])
                self.assertNotIn("most often", step["brief"])
        self.assertIn("The report has both counts: `Notebooks` is the number of inspected notebooks that attach a model or a dataset, and `Users` is the number of distinct authors of those notebooks. By default `Users` decides the order, so the first row need not have the most notebooks.", step["invoke"])

    def test_the_criteria_name_the_limits_of_the_skills(self):
        for step, words in (("discussions", "all topics after the first 10 by votes, where pinned topics count among the 10, and all comments"), ("writeups", "If the listing stopped at a limit, which is 50 pages for the skill, it says that the result is partial and that there may be more write-ups.")):
            with self.subTest(step=step):
                self.assertIn(words, " ".join(self.step(self.survey(), step)["done_when"]))

    def test_the_summary_is_built_in_work_that_only_reads(self):
        for installed in ((), SKILLS):
            self.install(*installed)
            summary = self.step(self.survey(), "summary")
            with self.subTest(installed=installed):
                self.assertEqual((summary["owner"], summary["status"], summary["fallback_used"]), ("builtin.investigate", "available", False))
                self.assertTrue(registry.by_id(summary["owner"])["read_only"])
                self.assertIn("Fetch no Kaggle page with any tool.", summary["brief"])
                self.assertIn("Change no file.", summary["brief"])
                self.assertIn("whether the step failed, was not asked for or was done by hand. No older file stands in for such a step.", " ".join(summary["done_when"]))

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
                self.assertNotIn("note", item)

    def test_one_missing_skill_leaves_the_other_steps_as_they_are(self):
        for gone, missing in STEPS.items():
            self.install(*SKILLS)
            (self.home / ".claude/skills" / missing / "SKILL.md").unlink()
            plan = self.survey()
            with self.subTest(missing=missing):
                item, = plan["missing_skills"]
                self.assertEqual((item["skill"], "install" in item, "update" in item), (missing, True, False))
                self.assertEqual(item["note"], BLOCKED.format(missing))
                for name, step in self.collecting(plan).items():
                    (self.assertByHand if name == gone else self.assertSkill)(step)

    def test_a_copy_without_a_needed_file_owns_nothing_and_the_plan_names_the_file(self):
        self.install(*SKILLS)
        folder = self.home / ".claude/skills/kaggle-model-sync"
        make_clone(folder)
        (folder / "scripts/modelsync/rows.py").unlink()
        plan = self.survey()
        models, (missing,) = self.step(plan, "models"), plan["missing_skills"]
        self.assertByHand(models)
        self.assertEqual(models["reason"], "kstack.model-sync not used: the installed copy has no scripts/modelsync/rows.py")
        self.assertEqual((missing["skill"], missing["steps"], missing["missing_files"]), ("kaggle-model-sync", ["models"], ["scripts/modelsync/rows.py"]))
        # A second git clone into the folder of the copy fails, and git pull does not bring back a file that was deleted there.
        self.assertEqual((missing["update"], "install" in missing, missing["note"]), ("git -C ~/.claude/skills/kaggle-model-sync pull --ff-only", False, CHANGED.format("kaggle-model-sync")))
        # A pull fails at a detached commit, and in a plain copy it would act on the repository around it.
        git(folder, "checkout", "-q", "--detach")
        missing, = self.survey()["missing_skills"]
        self.assertEqual(("update" in missing, "install" in missing, missing["note"]), (False, False, DETACHED.format("kaggle-model-sync")))
        (folder / ".git").rename(self.root / "no-clone-any-more")
        missing, = self.survey()["missing_skills"]
        self.assertEqual(("update" in missing, missing["install"], missing["note"]), (False, registry.load("upstreams")["kaggle-model-sync"]["hosts"]["claude"]["install"], PLAIN.format("kaggle-model-sync")))

    def test_a_step_passes_over_a_skill_that_is_not_installed_one_by_one(self):
        capabilities = registry.capabilities()
        capabilities["kaggle_models"]["owners"].insert(1, "gstack.review")
        with patch.object(registry, "capabilities", return_value=capabilities):
            plan = self.survey()
        models = self.step(plan, "models")
        self.assertByHand(models)
        self.assertEqual(models["reason"], "kstack.model-sync not used: not installed; gstack.review not used: not installed")
        self.assertEqual([(item["skill"], item["steps"]) for item in plan["missing_skills"]], [(name, [step]) for step, name in STEPS.items()])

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

    def test_no_step_installs_anything_without_a_yes_whoever_owns_it(self):
        by_hand = self.survey()
        self.install(*SKILLS)
        for plan in (by_hand, self.survey(), self.survey("codex")):
            for step in plan["steps"]:
                with self.subTest(host=plan["host"], step=step["id"], owner=step["owner"]):
                    self.assertIn("Install no library and no command-line tool without a yes of the user.", step["brief"])
        self.assertNotIn("Install no library", self.step(router.build_plan(REQUEST, None, self.detect(), "claude", {"state_root": self.state}), "investigate")["brief"])

    def test_a_skill_gets_the_options_that_its_page_asks_for(self):
        self.install(*SKILLS)
        for step in self.collecting(self.survey()).values():
            with self.subTest(step=step["id"]):
                self.assertIn(OPTIONS, step["invoke"])
                self.assertNotIn("only if the request asks for it", step["invoke"])

    def test_the_step_for_the_models_rules_out_the_page_source(self):
        self.install(*SKILLS)
        for request in (REQUEST, "Kaggle の name-that-llm コンペで使われているモデルを --source page で調べて"):
            plan = router.build_plan(request, None, self.detect(), "claude", {"type": "kaggle-survey", "state_root": self.state})
            with self.subTest(request=request):
                self.assertEqual(plan["task_type"], "kaggle-survey")
                invoke = self.step(plan, "models")["invoke"]
                self.assertIn("Never pass --source page", invoke)
                self.assertEqual(invoke.count("--source page"), 1)

    def test_every_owner_works_to_the_same_criteria_for_the_result(self):
        before = self.survey()
        self.install(*SKILLS)
        for by_hand, skill in zip(before["steps"], self.survey()["steps"], strict=True):
            with self.subTest(step=skill["id"]):
                common = [item for item in by_hand["done_when"] if item not in FOUND_BY_HAND]
                self.assertEqual(common, [item for item in skill["done_when"] if item not in RAN])
                self.assertEqual(common, registry.capabilities()[skill["capability"]]["done_when"])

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
        self.assertEqual([self.cli("step", action, task, "summary")[0] for action in ("start", "done")], [0, 2], "the summary needs a finding of its own")
        self.assertEqual(self.cli("state", "append", task, "review_findings", json.dumps({"summary": "what the four reports say"}))[0], 0)
        self.assertEqual(self.cli("step", "done", task, "summary")[0], 0)
        self.assertEqual(set(state.get(task)["step_status"].values()), {"done"})

    def test_a_failed_step_and_steps_that_nobody_asked_for_let_the_summary_go_on_and_stay_on_record(self):
        self.install(*SKILLS)
        _, out, _ = self.cli("plan", REQUEST, "--type", "kaggle-survey", "--json")
        task = json.loads(out)["task_id"]
        for step in ("models", "leak_scan"):
            self.assertEqual(self.cli("step", "skip", task, step, "--note", "not asked for")[0], 0)
        for command in (("step", "start", task, "discussions"), ("state", "append", task, "review_findings", '{"exit_code": 0}'), ("step", "done", task, "discussions"),
                        ("step", "start", task, "writeups"), ("step", "fail", task, "writeups", "--note", "exit code 3")):
            self.assertEqual(self.cli(*command)[0], 0, command)
        self.assertEqual(self.cli("step", "start", task, "summary")[0], 2, "a failed step is not over")
        self.assertEqual(self.cli("step", "skip", task, "writeups", "--note", "the run failed with exit code 3")[0], 0)
        self.assertEqual(self.cli("step", "start", task, "summary")[0], 0)
        found = state.get(task)
        self.assertEqual(found["step_status"], {"discussions": "done", "writeups": "skipped", "models": "skipped", "leak_scan": "skipped", "summary": "running"})
        self.assertEqual([(item["step"], item["note"]) for item in found["known_failures"]], [("writeups", "exit code 3")])

    def test_after_a_second_failure_only_reopen_lets_the_step_be_skipped_and_every_text_says_so(self):
        self.install(*SKILLS)
        _, out, _ = self.cli("plan", REQUEST, "--type", "kaggle-survey", "--json")
        task = json.loads(out)["task_id"]
        for _ in range(2):
            self.assertEqual([self.cli("step", action, task, "writeups")[0] for action in ("start", "fail")], [0, 0])
        skip = ("step", "skip", task, "writeups", "--note", "the run was cut off twice")
        self.assertNotEqual(self.cli("step", "start", task, "models")[0], 0)
        self.assertNotEqual(self.cli(*skip)[0], 0)
        self.assertEqual([self.cli(*command)[0] for command in (("reopen", task, "--reason", "go on without the write-ups"), skip, ("step", "start", task, "models"))], [0, 0, 0])
        procedure, readme = ((ROOT / file).read_text(encoding="utf-8") for file in ("skills/nstack/SKILL.md.tmpl", "README.md"))
        for name, text in (("the skill", procedure.split("\n4. ")[1].split("\n5. ")[0]), ("the README", readme.split("**After a run.**")[1].split("**No Python that fits.**")[0])):
            with self.subTest(text=name):
                self.assertRegex(text, r"(?s)Before a second attempt,.* decides? whether the cause is gone\..*second failure of the same step.*`(?:nstack )?reopen TASK --reason \"<why>\"`.*skip")
        self.assertIn("a collecting step of a `kaggle-survey` goes on as item 4 says", procedure.split("\n9. ")[1])

    def test_a_reading_is_refused_because_the_plan_cannot_keep_to_one(self):
        with self.assertRaisesRegex(ValueError, "a kaggle-survey plan cannot keep to a reading"):
            self.survey(reading=least("paper-draft"))

    def test_the_skill_tells_the_host_when_to_choose_the_type_and_how_to_run_its_steps(self):
        procedure = (ROOT / "skills/nstack/SKILL.md.tmpl").read_text(encoding="utf-8")
        for item, words in ((1, "asks only to collect or check what is public about a Kaggle competition, the type is `kaggle-survey`, whether or not `classification.kaggle_hint` names it, and you choose it"),
                            (1, "It is not `kaggle-survey` if the request asks to change code, to fix something, or to check the user's own model, data split, features or scores, also when it mentions a leak"),
                            (1, "If a request asks for both, ask the user which plan to make first, and do not choose"), (1, "list each skill, the steps that wanted it, its `install` or `update` command and its `note`, where it has them"), (1, "Never run one of these commands yourself."), (4, "the slug of the competition in place of `<slug>`"), (4, "Meet every item in `done_when`, which says what the finding holds"),
                            (4, 'run `step skip TASK STEP --note "not asked for"` for each of them that the request rules out or does not ask for'),
                            (4, "Run `step fail TASK STEP --note \"<the command, the exit code or how the run ended, and the reason>\"`"), (4, "Append no finding of that run, use no file that it left, and use no report that lies in the folder."),
                            (4, "because the summary waits for every step"), (4, "In every step, install no library and no command-line tool without a yes of the user"),
                            (4, "It reads only the items that the findings of this task name as the result of their run, and the findings themselves.")):
            with self.subTest(words=words):
                self.assertIn(words, procedure.split(f"\n{item}. ")[1].split(f"\n{item + 1}. ")[0])

    def test_doctor_validates_a_project_that_turns_the_provider_off(self):
        (self.project / ".nstack").mkdir()
        (self.project / ".nstack/config.toml").write_text("[providers.kstack]\nenabled = false\n")
        self.assertEqual(install.doctor(self.home, self.project)["config_validation"], {"valid": True})


if __name__ == "__main__":
    unittest.main()
