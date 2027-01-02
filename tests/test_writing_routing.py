"""How a writing plan depends on the host, the settings and the installed skills, and what its steps ask for."""
import json
import re
import subprocess
import unittest
from unittest.mock import patch

from nstack import cli, policy, reading, registry, router, state
from nstack.classify import TYPES, WRITING_TYPES
from tests.writing_fixtures import ROOT, WRITING, WritingCase, least, put_skill

# A reading for each type that puts as many steps as it can into the plan.
FULL = {
    "paper-draft": {"text": "edit", "polish": "edit", "figures": "design", "layout": "yes", "language": "ja", "use": ["yomiyasu"]},
    "paper-improve": {"text": "edit", "layout": "yes", "panel": ["claude", "codex", "gemini"]},
    "paper-review": {"layout": "yes", "compare": "yes", "session": "yes", "panel": ["claude", "codex", "gemini"]},
    "paper-figures": {"figures": "design"},
    "paper-revision": {"manuscript": "revise", "figures": "design", "reply": "draft"},
    "paper-plan": {"text": "edit"},
    "prose-polish": {"text": "edit", "document": "paper", "language": "ja", "use": ["yomiyasu"]},
}


class OwnerTests(WritingCase):
    def test_invariants_for_every_host_profile_and_set_of_installed_skills(self):
        installed = {"none": (), "paper-writing only": ("paper-writing",), "all": WRITING}
        for label, names in installed.items():
            for host in registry.HOSTS:
                self.install(*names, host=host)
                found = self.detect(host)
                for profile in ("minimal", "product", "engineering", "research", "autonomous"):
                    for kind in WRITING_TYPES:
                        plan = self.plan(kind, host=host, profile=profile, found=found, **FULL[kind])
                        for step in plan["steps"]:
                            with self.subTest(installed=label, host=host, profile=profile, kind=kind, step=step["id"]):
                                spec = registry.capabilities()[step["capability"]]
                                self.assertFalse(registry.by_id(step["owner"])["orchestrator"])
                                self.assertNotEqual(step["status"], "blocked")
                                if step["status"] == "skipped":
                                    continue
                                self.assertGreaterEqual(len(step["done_when"]), 3)
                                self.assertEqual("edits_files" in step["side_effects"], spec["manuscript"] == "edit")
                                self.assertEqual("Report only" in step["brief"], spec["manuscript"] == "report")
                                if profile == "minimal" or not names:
                                    self.assertEqual(step["provider"], "builtin")
                        self.assertEqual(policy.check_conflicts(plan), [])

    def test_a_check_names_the_installed_script_and_a_mode_the_call_of_the_host(self):
        self.install("paper-writing")
        steps = self.active(self.plan("paper-draft", text="edit"))
        self.assertIn(f'python3 "{self.home / ".claude/skills/paper-writing/scripts/rubric.py"}"', steps["rubric"]["invoke"])
        self.assertTrue(steps["draft"]["invoke"].startswith("/paper-writing "))
        self.install("paper-writing", host="codex")
        self.assertTrue(self.active(self.plan("paper-review", host="codex"))["review"]["invoke"].startswith("$paper-writing "))

    def test_plugin_name_reaches_the_plan(self):
        put_skill(self.home / ".claude/plugins/cache/yomiyasu/yomiyasu/3.6.1/skills/yomiyasu", "yomiyasu")
        self.assertTrue(self.step(self.plan("prose-polish", language="ja", use=["yomiyasu"]), "polish")["invoke"].startswith("/yomiyasu:yomiyasu "))

    def test_the_fallback_works_to_the_criteria_of_the_skill_it_replaces(self):
        before = {kind: self.plan(kind, **FULL[kind]) for kind in WRITING_TYPES}
        self.install(*WRITING)
        for kind, plan in before.items():
            for fallback, skill in zip(plan["steps"], self.plan(kind, **FULL[kind])["steps"], strict=True):
                with self.subTest(kind=kind, step=skill["id"]):
                    self.assertEqual(fallback["done_when"], skill["done_when"])

    def test_missing_skill_is_named_with_the_upstream_install_command(self):
        plan = self.plan("paper-review", layout="yes")
        missing, = plan["missing_skills"]
        self.assertEqual((missing["skill"], missing["steps"]), ("paper-writing", ["rubric", "claims", "questions", "preflight", "layout", "figures", "packet", "review"]))
        self.assertIn("tools/install.py --target claude", missing["install"])
        review = self.step(plan, "review")
        self.assertEqual((review["owner"], review["status"], review["fallback_used"]), ("builtin.review", "degraded", True))
        self.assertIn("wstack.paper-writing.review not used: not installed", review["reason"])

    def test_a_mode_without_its_reference_file_falls_back_like_a_check_without_its_script(self):
        for lost, entry, step, kind, changes in (
            ("references/review.md", "wstack.paper-writing.review", "review", "paper-review", {}),
            ("references/writing.md", "wstack.paper-writing.write", "draft", "paper-draft", {"text": "edit"}),
            ("references/figures.md", "wstack.paper-writing.figures", "design", "paper-figures", {"figures": "design"}),
            ("scripts/preflight.py", "wstack.paper-writing.preflight", "preflight", "paper-review", {}),
            ("scripts/questions.py", "wstack.paper-writing.questions", "questions", "paper-review", {}),
            ("references/questions.json", "wstack.paper-writing.questions", "questions", "paper-draft", {}),
        ):
            with self.subTest(lost=lost):
                self.install("paper-writing", "figures4papers")
                (self.home / ".claude/skills/paper-writing" / lost).unlink()
                plan = self.plan(kind, **changes)
                found = self.step(plan, step)
                self.assertEqual((found["provider"], found["status"], found["fallback_used"]), ("builtin", "degraded", True))
                self.assertIn(f"{entry} not used: the installed copy has no skills/paper-writing/{lost}", found["reason"])
                self.assertEqual(self.step(plan, "rubric")["owner"], "wstack.paper-writing.rubric")
                missing, = plan["missing_skills"]
                self.assertEqual((missing["skill"], missing["missing_files"]), ("paper-writing", [f"skills/paper-writing/{lost}"]))
                self.assertIn(step, missing["steps"])
                self.assertIn("tools/install.py", missing["install"])

    def test_a_plan_without_the_skill_for_plots_says_so_and_how_to_install_it(self):
        # Cursor comes first, because it also reads the folder in which the test puts the skills of Codex.
        for host, call, folder, stand_in in (("cursor", "/", "~/.cursor/skills", "builtin.write"), ("claude", "/", "~/.claude/skills", "wstack.paper-writing.figure-drawing"), ("codex", "$", "~/.codex/skills", "wstack.paper-writing.figure-drawing")):
            if host != "cursor":
                self.install("paper-writing", host=host)
            for kind, name in (("paper-figures", "draw"), ("paper-draft", "figure_drawing"), ("paper-revision", "figure_drawing")):
                with self.subTest(host=host, kind=kind):
                    plan = self.plan(kind, host=host, figures="design")
                    step, missing = self.step(plan, name), {item["skill"]: item for item in plan["missing_skills"]}
                    self.assertEqual((step["owner"], step["status"], step["fallback_used"]), (stand_in, "degraded", True))
                    self.assertIn("wstack.figures4papers not used: not installed", step["reason"])
                    self.assertEqual((missing["figures4papers"]["steps"], missing["figures4papers"]["repo"]), ([name], "https://github.com/ChenLiu-1996/figures4papers"))
                    self.assertIn(f'ln -s "$(pwd)/scientific-figure-making" {folder}/scientific-figure-making', missing["figures4papers"]["install"])
                    # A plan that draws nothing does not miss it, and neither does a user who ruled it out.
                    for changes in ({"figures": "propose"}, {"figures": "audit"}, {}, {"figures": "design", "refuse": ["figures4papers"]}):
                        other = self.plan(kind, host=host, **changes)
                        self.assertNotIn("figures4papers", [item["skill"] for item in other.get("missing_skills", [])])
            self.install("figures4papers", host=host)
            with self.subTest(host=host, installed=True):
                step = self.step(self.plan("paper-figures", host=host, figures="design"), "draw")
                self.assertEqual((step["owner"], step["status"], step["fallback_used"]), ("wstack.figures4papers", "available", False))
                self.assertTrue(step["invoke"].startswith(f"{call}scientific-figure-making Draw the plots that the design step decided on."))

    def test_disabled_provider_falls_back_without_suggesting_an_install(self):
        self.install(*WRITING)
        (self.state / "config.toml").write_text("[providers.wstack]\nenabled = false\n")
        for kind in WRITING_TYPES:
            with self.subTest(kind=kind):
                plan = self.plan(kind, **FULL[kind])
                self.assertEqual({step["provider"] for step in self.active(plan).values()}, {"builtin"})
                self.assertNotIn("missing_skills", plan)
                self.assertIn("providers.wstack is turned off", plan["steps"][0]["reason"])

    def test_layout_step_says_when_pymupdf_is_missing(self):
        self.install("paper-writing")
        found = self.detect()
        self.assertEqual(self.step(self.plan("paper-review", found=found, layout="yes"), "layout")["status"], "available")
        found["wstack"]["python_modules"] = {"pymupdf": False}
        step = self.step(self.plan("paper-review", found=found, layout="yes"), "layout")
        self.assertEqual((step["owner"], step["status"]), ("wstack.paper-writing.layout", "degraded"))
        self.assertIn("pip install pymupdf", step["reason"])


class ChosenSkillTests(WritingCase):
    def test_a_refused_skill_owns_no_step_and_is_not_offered_for_install(self):
        for installed in ((), WRITING):
            self.install(*installed)
            for kind in WRITING_TYPES:
                # Without paper-writing there is no panel to ask for.
                changes = {**FULL[kind], "use": [], **({"panel": []} if "panel" in FULL[kind] else {})}
                with self.subTest(kind=kind, installed=installed):
                    refused = self.plan(kind, refuse="all", **changes)
                    self.assertEqual({step["provider"] for step in refused["steps"]}, {"builtin"})
                    self.assertNotIn("missing_skills", refused)
                    without = self.plan(kind, refuse=["paper-writing"], **changes)
                    self.assertNotIn("paper-writing", json.dumps([without["steps"], without.get("missing_skills", [])]).replace(".paper-writing.json", "").replace("Do not use the paper-writing skill or its scripts.", ""))

    def test_a_plan_without_paper_writing_runs_none_of_its_scripts_and_looks_by_hand(self):
        for installed in ((), WRITING):
            self.install(*installed)
            for kind in WRITING_TYPES:
                changes = {**FULL[kind], "use": [], **({"panel": []} if "panel" in FULL[kind] else {})}
                for refuse in ("all", ["paper-writing"]):
                    for name, step in self.active(self.plan(kind, refuse=refuse, **changes)).items():
                        with self.subTest(kind=kind, installed=installed, refuse=refuse, step=name):
                            for sentence in ("Do not use the paper-writing skill or its scripts.", "Do not run panel.py."):
                                self.assertIn(sentence, step["invoke"])
                            # What is left after the prohibitions names no script. The step that draws writes one of its own.
                            rest = re.sub(r"Do not (?:run layout\.py, and give validate\.py no --pdf|run panel\.py|use the paper-writing skill or its scripts)\.", "", f"{step['invoke']} {step['brief']}")
                            self.assertNotRegex(rest, r"\w\.py\b" if name in ("draw", "figure_drawing") else r"\w\.py\b|(?i:\bscripts?\b)|packet command")
            packet = self.step(self.plan("paper-review", refuse=["paper-writing"]), "packet")
            with self.subTest(installed=installed):
                self.assertEqual((packet["owner"], packet["status"]), ("builtin.paper-check", "available"))
                self.assertIn("Look by hand for what in the paper could give the authors away, and send nothing.", packet["brief"])
                self.assertIn("Make no packet, and label the result manual.", packet["brief"])
                self.assertIn("If someone gave the user this paper to review, skip this step", packet["brief"])

    def test_yomiyasu_is_in_no_plan_unless_the_reading_asks_for_it(self):
        self.install(*WRITING)
        for kind in WRITING_TYPES:
            plan = self.plan(kind, **{**FULL[kind], "use": []})
            self.assertNotIn("wstack.yomiyasu", [step["owner"] for step in self.active(plan).values()], kind)
        for kind in TYPES:
            plan = router.build_plan("yomiyasuで日本語の論文を直して", None, self.detect(), "claude", {"type": kind, "state_root": self.state})
            self.assertNotIn("wstack.yomiyasu", [step["owner"] for step in plan["steps"]], kind)

    def test_a_plan_that_could_use_yomiyasu_says_how_to_ask_and_not_to_install_it(self):
        for installed in ((), WRITING):
            self.install(*installed)
            plan = self.plan("prose-polish", text="edit", language="ja")
            step = self.step(plan, "polish")
            with self.subTest(installed=installed):
                self.assertEqual((step["owner"], step["status"], step["fallback_used"]), ("builtin.write", "available", False))
                self.assertIn("name yomiyasu to use it", step["reason"])
                self.assertNotIn("missing_skills", plan)

    def test_a_skill_that_was_asked_for_and_is_missing_is_reported(self):
        plan = self.plan("prose-polish", host="codex", use=["yomiyasu"], language="ja")
        self.assertEqual((self.step(plan, "polish")["owner"], plan["warnings"]), ("builtin.write", []))
        self.assertEqual([(x["skill"], x["install"]) for x in plan["missing_skills"]], [("yomiyasu", "npx skills add nanaism/yomiyasu")])

    def test_yomiyasu_on_cursor_is_degraded_and_says_why(self):
        self.install("yomiyasu", host="cursor")
        plan = self.plan("prose-polish", host="cursor", use=["yomiyasu"], language="ja")
        step = self.step(plan, "polish")
        self.assertEqual((step["owner"], step["status"], step["fallback_used"]), ("wstack.yomiyasu", "degraded", False))
        self.assertIn("has not tested", step["reason"])
        self.assertNotIn("missing_skills", plan)

    def test_the_brief_of_a_paid_step_says_what_to_do_after_a_no(self):
        self.install(*WRITING)
        step = self.step(self.plan("prose-polish", text="edit", document="paper", language="en", use=["humanizer_academic"]), "polish")
        self.assertIn("If the user says no, plan the request again with `--supersedes` and this task, and put humanizer_academic in `skills.refuse`.", step["brief"])


class CriteriaTests(WritingCase):
    def test_teaser_check_is_in_every_figure_step(self):
        for kind, name in (("paper-figures", "design"), ("paper-figures", "audit"), ("paper-review", "figures"), ("paper-draft", "figure_design"), ("paper-draft", "figures"), ("paper-revision", "figure_design"), ("paper-revision", "figures")):
            with self.subTest(kind=kind, step=name):
                step = self.active(self.plan(kind, **FULL[kind]))[name]
                check, = [x for x in step["done_when"] if x.startswith("Teaser check")]
                for part in ("what the work is and how it works", "Why it matters", "unless the motivation is already evident", "not a finding", "which of the three"):
                    self.assertIn(part, check)

    def test_done_criteria_tell_a_result_from_the_setting_where_it_holds_and_hide_nothing(self):
        kept = "Every result inside the claimed scope stays, and so does the boundary with its numbers."
        needed = {"manuscript_writing": ("with both numbers, and not as a failure", "neither the abstract nor the conclusion ends on it",
                                         "is written only where the request or the authors' material names the constraint and its reason, and is otherwise a question to the authors",
                                         "Every result inside the claimed scope is reported", "no sentence tells an order of the work that did not happen"),
                  "prose_polish": ("unfortunately or 残念ながら", "is a proposal for the authors and no edit", kept),
                  "draft_improvement": ("unfortunately or 残念ながら", "is a proposal for the authors and no edit", kept),
                  "manuscript_revision": ("is a proposal in the report, because the thesis stays", kept),
                  "manuscript_review": ("is a finding on presentation", "no weakness of the result")}
        for capability, phrases in needed.items():
            text = " ".join(registry.capabilities()[capability]["done_when"])
            for phrase in phrases:
                with self.subTest(capability=capability, phrase=phrase):
                    self.assertIn(phrase, text)
        self.assertEqual(registry.capabilities()["manuscript_review"]["done_when"][-1], "The manuscript is unchanged.")

    def test_done_criteria_keep_the_limits_of_each_check(self):
        needed = {"claim_evidence": ("evidence", "condition", "comparison", "limitation", "gap"),
                  "question_check": ("0 means that the script found no fault in the sheet", "1 means faults in the sheet", "2 means a wrong call", "a question to the authors","makes up no questions", "unavailable"),
                  "draft_record": ("0 means that every check with its input ran", "1 means", "2 means a wrong call", "before anything is changed", "no count is called a score", "unavailable"),
                  "draft_improvement": ("At most three rounds", "a question to the authors", "calls no count a score", "to please a model"),
                  "review_packet": ("0 means no sign of the authors", "1 means a sign or a comment in a Markdown draft", "2 means that there is no packet", "labelled manual", "of names the script knows only those that the PDF gives as its authors", "Nothing was sent"),
                  "blind_panel": ("The paper is the user's own", "every co-author agrees", "was not sent", "Two packets of the same paper were built first", "no text for models", "one model's answer", "no forecast", "unavailable", "no other review stands in its place"),
                  "latex_preflight": ("0 means no candidates", "1 means", "2 means a wrong call", "labelled manual", "Hints are suggestions, not defects", "unavailable"),
                  "layout_comparison": ("confirmed on the page", "PyMuPDF", "unavailable"),
                  "manuscript_review": ("P0", "P1", "P2", "its p-value and for a named effect size", "A missing confidence interval is a finding only when", "no adjusted value of its own", "The manuscript is unchanged."),
                  "study_planning": ("what is assessed for normality", "the criterion for the p-value", "a named effect size", "A confidence interval is planned only when", "gets no hypothesis test"),
                  "field_rubric": ("weights", "five axes", "unverified")}
        for capability, phrases in needed.items():
            text = " ".join(registry.capabilities()[capability]["done_when"])
            for phrase in phrases:
                with self.subTest(capability=capability, phrase=phrase):
                    self.assertIn(phrase, text)


class CommandLineTests(WritingCase):
    REQUEST = "この論文のイントロを推敲して。主張は変えないで。"

    def reading(self, **changes):
        return least("paper-draft", text="edit", language="ja", limits=["主張は変えないで"], **changes)

    def test_a_writing_type_without_a_reading_prints_the_form_and_saves_nothing(self):
        code, out, error = self.cli("plan", self.REQUEST, "--type", "paper-draft", "--json")
        self.assertEqual((code, out, state.list_tasks()), (1, "", []))
        for field in self.reading():
            self.assertIn(f'\n  "{field}": ', error)

    def test_a_reading_gives_a_saved_plan_that_records_it(self):
        self.install("paper-writing")
        given = self.root / "reading.json"
        given.write_text(json.dumps(self.reading(), ensure_ascii=False), encoding="utf-8")
        for argument in (json.dumps(self.reading()), f"@{given}"):
            with self.subTest(argument=argument[:1]):
                code, out, error = self.cli("plan", self.REQUEST, "--type", "paper-draft", "--reading", argument, "--json")
                self.assertEqual((code, error), (0, ""))
                plan = json.loads(out)
                saved = state.get(plan["task_id"])
                self.assertEqual((plan["reading"], saved["reading"], saved["user_intent"]), (self.reading(), self.reading(), self.REQUEST))
                self.assertEqual(saved["step_status"]["draft"], "pending")
                state.close(plan["task_id"], "next case")

    def test_a_bad_reading_is_refused_and_saves_nothing(self):
        for kind, argument, said in (("paper-draft", "{", "is not JSON"), ("paper-draft", "@/no/such/file", "no/such/file"), ("paper-draft", "@.", "--reading cannot read .: "), ("paper-draft", json.dumps({**self.reading(), "limits": []}), "may restrict the work"),
                                     ("prose-polish", json.dumps(self.reading()), '"figures" is not a field of prose-polish'), ("bug-fix", json.dumps(self.reading()), "--reading needs --type with one of"),
                                     ("bug-fix", "null", "--reading must be a JSON object")):
            with self.subTest(kind=kind, argument=argument[:20]):
                code, _, error = self.cli("plan", self.REQUEST, "--type", kind, "--reading", argument)
                self.assertEqual((code, state.list_tasks()), (1, []))
                self.assertIn(said, error)

    def test_a_folder_in_the_place_of_a_file_is_an_error_message_for_any_command(self):
        task = state.create(self.plan("prose-polish", "x"), "x")["task_id"]
        code, _, error = self.cli("memory", "propose", task, "--kind", "lesson", "--title", "x", "--source", "x", "--body-file", str(self.root))
        self.assertEqual((code, error.startswith("nstack: ")), (1, True))

    def test_planning_runs_no_upstream_file(self):
        self.install(*WRITING)
        before = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        ran = []
        real = subprocess.run
        with patch.object(subprocess, "run", side_effect=lambda args, **options: ran.append(args) or real(args, **options)):
            self.plan("paper-review")
        self.assertFalse([args for args in ran if str(self.home) in " ".join(map(str, args))])
        self.assertEqual({p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}, before)


class HostProcedureTests(unittest.TestCase):
    """The skill template is all that a host reads, so it has to match the command line."""

    TEXT = (ROOT / "skills/nstack/SKILL.md.tmpl").read_text(encoding="utf-8")

    def options(self, parser):
        found = {option for action in parser._actions for option in action.option_strings}
        for action in parser._actions:
            for child in action.choices.values() if isinstance(action.choices, dict) else ():
                found |= self.options(child)
        return found

    def test_every_option_in_the_procedure_exists(self):
        named = set(re.findall(r"--[a-z][a-z-]+", self.TEXT))
        self.assertLessEqual({"--type", "--reading", "--supersedes", "--no-save", "--no-changes"}, named)
        self.assertLessEqual(named, self.options(cli.parser()))

    def test_planning_asks_for_the_type_the_reading_and_the_replacement(self):
        planning = self.TEXT.split("\n1. ")[1].split("\n2. ")[0]
        for words in (*WRITING_TYPES, "word for word", "whether or not `classification.writing_hint` names it", "Fill it in from the user's own words", "Allow an edit only if the user asked for a change to a file or a text in place",
                      "ask the user or take the value that changes nothing", "add `--supersedes TASK`", "Leave out the `/nstack` or `$nstack` that calls this skill", '`"text": "edit"` with `"polish": "propose"`',
                      "Name in `ruled_out` every edit that a limit rules out", "To brush up or polish text that exists is `prose-polish`, also for a whole paper, and so is to make it read less like a model wrote it",
                      "A request to polish the new text too, or to make it read less like a model wrote it, stays `paper-draft`, because a `prose-polish` plan has no step that drafts", "To rewrite a text only so that it reads less like a model wrote it is `prose-polish`", "To validate a draft and improve it, in up to three rounds that measure it and change it, is `paper-improve`", "`scientific-figure-making` has the name of its repository, `figures4papers`"):
            with self.subTest(words=words):
                self.assertIn(words, planning)
        self.assertIn("Before a writing step changes a file, read the request once more", self.TEXT)
        self.assertIn("A sheet of questions, a record of the checks, the folder of a panel or another working file of your own goes outside the folder of the paper", self.TEXT)
        self.assertIn("In a step that draws a plot, run only the scripts that you wrote or changed for it", self.TEXT)

    def test_plain_is_stated_only_in_the_fields_that_take_it(self):
        fields = " and ".join(f"`{field}` in a `{kind}`" for kind, given in reading.FIELDS.items() for field, values in given.items() if "plain" in values)
        self.assertIn(f"asks for no other polishing, state `plain` in place of `edit` in the field for the polish, which is {fields}. For such wording in chat only, state `propose` in that field.", self.TEXT)

    def test_consent_comes_in_the_order_that_the_command_line_accepts(self):
        gate = self.TEXT.split("\n5. ")[1].split("\n6. ")[0]
        yes = gate.split("**After an explicit yes,**")[1].split("\n")[0]
        order = [yes.index(words) for words in ("`approve TASK ACTION --by user`", "then `gate check TASK STEP` again", "then start the step")]
        self.assertEqual(order, sorted(order))
        self.assertIn("move the skill from `skills.use` to `skills.refuse`", gate)
        self.assertIn('**After a no to the panel,** plan again with `--supersedes TASK` and `"panel": []`, or with the reviewers that the user agrees to.', gate)

    def test_a_yes_from_before_the_plan_is_recorded_only_for_exactly_the_sending_of_the_panel(self):
        gate = self.TEXT.split("\n5. ")[1].split("\n6. ")[0]
        early, = [line for line in gate.splitlines() if "**A yes from before the plan counts once, and only for the panel.**" in line]
        for words in ("if the user said yes in this conversation, before the plan, to exactly what the panel step sends",
                      "That is a yes to a question of yours that named all of these, or words of the user that name them: the reviewers of this plan and the services behind them, this version of the paper, the prompts, that every co-author agrees, and that no employer, sponsor, data agreement or venue forbids it.",
                      "A plain yes to the offer of item 1 is such a yes, because that question names all of these and tells the user to say yes only when they hold.",
                      "It takes both prompts unless the user took one of the two, and the reviewers that the user chose.",
                      "Record that yes with `approve TASK paid_api --by user --note", "although the commands tell you to ask, because NStack cannot see it",
                      "Nothing else is such a yes: not a name in `panel`, not a request for such reviews by itself, not a yes with a condition or a doubt in it, not silence, and not your own judgement.",
                      "Ask in every other case: if the request asked for the panel and the user never got the whole question, if the paper changed since, if you cannot quote the yes, for a child task, and wherever the next point has you ask again."):
            with self.subTest(words=words):
                self.assertIn(words, early)
        # The rules that have the host ask, and ask again, stand as before, and the point after this one is the one on attempts.
        self.assertIn("**Ask the user.** Never approve on your own.", gate)
        self.assertTrue(gate.split(early)[1].lstrip().startswith("- **A yes to `paid_api` is for one attempt.**"))

    def test_the_procedure_says_what_asks_for_a_panel_and_what_does_not(self):
        planning = self.TEXT.split("\n1. ")[1].split("\n2. ")[0]
        for words in ("Name a reviewer in `panel` only if the user is an author of the paper, and asked for reviews by other models and named this one or said yes to an offer that named it, because that sends the paper to its service",
                      "If the user asked for such reviews and named no reviewer, ask which of `claude`, `codex` and `gemini` get the paper", "Naming paper-writing does not ask for it", "a paper that someone gave the user to review is never sent"):
            with self.subTest(words=words):
                self.assertIn(words, planning)

    def test_the_host_offers_a_panel_once_before_its_reading_and_only_for_a_review(self):
        offer = self.TEXT.split("   - **Offer the panel once, for a `paper-review`.**")[1].split("   - **State your reading")[0]
        for words in ("If the user wrote the paper and the request says nothing about reviews by other models, ask this question before you state your reading", "`claude`, `codex`, and `agy` for Gemini",
                      "After a yes, `panel` lists the reviewers in the question, or those of them that the user chose. After a no, without an answer, or without a person to ask, it is `[]`. Do not ask again. Make this offer for no other type."):
            with self.subTest(words=words):
                self.assertIn(words, offer)
        # What the gate of the panel step asks is in the question too, so that one yes can answer both.
        question, = re.findall(r"^ +> (.+)$", offer, re.M)
        for words in (*reading.REVIEWERS.values(), "Anthropic, OpenAI and Google", "your paper and nothing else", "Each reviewer gets it twice, once with a review form and once with the single line", "You can take one of the two, and choose the reviewers.",
                      "Say yes only when every co-author agrees that this version goes to them, and no employer, sponsor, data agreement or venue forbids it.", "Nothing is sent without your yes."):
            with self.subTest(question=words):
                self.assertIn(words, question)


if __name__ == "__main__":
    unittest.main()
