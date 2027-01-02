import shutil
import subprocess
import unittest
from copy import deepcopy as copy_of
from pathlib import Path
from unittest.mock import patch

from nstack import install, registry
from tests.writing_fixtures import CALLED, WRITING, WritingCase, put_skill

BRUSH_UP = {"polish", "polish-feedback"}
WRITES = {"write", "claims"}
REVISES = {"revision", "concerns", "response", "response-check", "response-rewrite"}
MODES = {"plan", "plain", "improve", "panel", *WRITES, *BRUSH_UP, "figures", "figure-drawing", "figure-audit", "review", *REVISES, "compare", "peer"}
# The entries that work with the questions that a paper answers.
ASKS = {*WRITES, "review", "questions", "improve", *BRUSH_UP}
# The entries that run validate.py, which imports the scripts of all its checks.
MEASURES = {"record", "improve", *BRUSH_UP}
# The entries whose pages account for every change to a draft that a person has read. changes.py imports facts.py, files.py and hiding.py,
# reads the wording with wording.py, and takes a function each from questions.py, outline.py and preflight.py.
ACCOUNTS = {*WRITES, "plain", "improve", *BRUSH_UP, *REVISES}
# The entries that run wording.py, or a script that imports it. It takes the fields from layout.py and rubric.py, and the prose from outline.py.
WORDS = {"review", *MEASURES, *ACCOUNTS}
# The entries that run panel.py, which takes PyMuPDF from layout.py and nothing from another script.
PACKS = {"packet", "panel"}
# The entries that work with the concern sheet.
CONCERNS = {"improve", "review", "panel", "record", *REVISES}
# The entries that import concerns.py, which imports panel.py and questions.py.
IMPORTS_CONCERNS = CONCERNS | MEASURES
# The entries that run questions.py, or a script that imports it. It reads a LaTeX draft with outline.py and preflight.py, and a PDF with layout.py.
IMPORTS_QUESTIONS = ASKS | IMPORTS_CONCERNS | ACCOUNTS
# The entries whose page sends the host to the database of trends: for a sentence on how an area grows, for the terms of a title and for the closest work.
TRENDS = {*WRITES, "review", "improve"}
PROFILES = ("cv", "general", "hci", "ml", "nlp", "robotics", "sensing", "speech")
# The entries that stop working without each script or reference file, from the text and code of the pinned upstreams:
# the mode table and the commands in SKILL.md, the links between the reference files, and what each script opens.
USED_BY = {
    "paper-writing": {
        "scripts/rubric.py": MODES | {"rubric", "record"}, "scripts/preflight.py": {"preflight", *IMPORTS_QUESTIONS}, "scripts/layout.py": {"layout", *IMPORTS_QUESTIONS, *PACKS}, "scripts/upstream.py": MODES,
        "scripts/questions.py": IMPORTS_QUESTIONS, "scripts/outline.py": IMPORTS_QUESTIONS, "scripts/validate.py": MEASURES, "scripts/panel.py": {*PACKS, *IMPORTS_CONCERNS},
        "scripts/concerns.py": IMPORTS_CONCERNS, **{f"references/concerns.{kind}": CONCERNS for kind in ("md", "json")},
        "references/changes.md": ACCOUNTS, **{f"scripts/{name}.py": ACCOUNTS for name in ("changes", "facts", "hiding")}, "scripts/files.py": {"record", *ACCOUNTS},
        **{file: WORDS for file in ("scripts/wording.py", "references/wording.json")}, "references/plain.md": {*WRITES, "plain", "review", "improve", *BRUSH_UP},
        **{file: TRENDS for file in ("scripts/trends.py", "references/trends.md", "references/trends.json")},
        # rubric.py prints the checklist of the stage, and the text that every mode reads first names the statistics policy.
        **{f"references/{stage}.md": MODES | {"rubric"} for stage in ("plan", "draft", "submit")}, "references/statistics.md": MODES,
        "references/improve.md": {"improve"}, "references/panel.md": {"improve", *PACKS},
        "references/upstream.lock.json": MODES, "references/exemplars.json": {"layout", "record", "improve"},
        "references/questions.md": ASKS, "references/questions.json": {*ASKS, "record"}, "references/reporting.md": {*WRITES, "plain", "review", "improve", "panel", *BRUSH_UP}, "references/polish.md": {"improve", *BRUSH_UP},
        "references/exemplars.md": {*WRITES, "figures", "figure-drawing", "figure-audit", "review", "compare"},
        "references/writing.md": {*WRITES, "plain", "review", "improve", "panel", *BRUSH_UP, *REVISES}, "references/figures.md": {"figures", "figure-drawing", "figure-audit", "review", "improve", *BRUSH_UP}, "references/review.md": {"review"},
        "references/revision.md": REVISES, "references/framing.md": {*WRITES, "review", "improve", *BRUSH_UP, *REVISES}, "references/comparison.md": {"compare"}, "references/peer.md": {"peer"},
        # validate.py looks the field of a venue up.
        **{f"references/profiles/{field}.json": MODES | {"rubric", "record"} for field in PROFILES},
    },
    "yomiyasu": {
        # The check script has its own word lists for when references/lists/ is missing, and the hook is an option that the user sets up.
        "scripts/yomiyasu_hook.py": set(),
        **{f"references/lists/{name}.txt": set() for name in ("fact-gaps", "feelings", "hedges", "intensifiers", "katakana-terms", "nominalization", "renyo-nouns", "thin-evaluation")},
        **{f"scripts/{name}.py": {"yomiyasu"} for name in ("markdown_visibility", "yomiyasu_check", "yomiyasu_diff", "yomiyasu_lint")},
        **{f"references/{name}.md": {"yomiyasu"} for name in ("audience", "calques", "fact-recovery", "fact-recovery-details", "gemini-syntax", "persona", "rephrase-test", "review-points", "slop-catalog")},
        **{f"references/doc-types/{name}.md": {"yomiyasu"} for name in ("article", "essay", "formal", "incident", "mail", "manual", "minutes", "paper", "pr", "promo", "proposal", "script", "slides")},
        **{f"references/domains/{name}.md": {"yomiyasu"} for name in ("business", "essay", "tech")},
    },
    "humanizer": {"scripts/validate-package.py": set()},
    "humanizer_academic": {
        **{name: {"humanizer_academic", "rebuild"} for name in ("references/reader-clarity.md", "scripts/humanizer_check.py")},
        **{name: {"rebuild"} for name in ("references/rebuild-mode.md", "references/writing-rules.md", "scripts/build_writer_prompt.py")},
    },
    "figures4papers": {f"references/{name}.md": {"figures4papers"} for name in ("api", "common-patterns", "demos", "design-theory", "tutorials")},
}


class DetectionTests(WritingCase):
    def upstream(self, name, host="claude"):
        return self.detect(host)[registry.load("upstreams")[name]["provider"]]["upstreams"][name]

    def test_nothing_installed(self):
        for host in registry.HOSTS:
            with self.subTest(host=host):
                found = self.detect(host)
                self.assertFalse(found["providers"]["wstack"])
                self.assertFalse(any(found["wstack"]["skills"].values()))
                for name, item in found["wstack"]["upstreams"].items():
                    self.assertFalse(item["installed"])
                    self.assertEqual("install" in item, item["supported"], name)

    def test_user_and_project_scope_on_each_host(self):
        folders = {"claude": (".claude/skills", ".claude/skills"), "codex": (".agents/skills", ".agents/skills"), "cursor": (".cursor/skills", ".cursor/skills")}
        for host, (user, project) in folders.items():
            for name in WRITING:
                if not self.upstream(name, host)["supported"]:
                    continue
                with self.subTest(host=host, skill=name):
                    folder = CALLED.get(name, name)
                    in_project = put_skill(self.project / project / folder, name)
                    self.assertEqual(self.upstream(name, host)["copies"], [{"scope": "project", "path": str(in_project / "SKILL.md")}])
                    in_home = put_skill(self.home / user / folder, name)
                    self.assertEqual([c["scope"] for c in self.upstream(name, host)["copies"]], ["user", "project"])
                    self.assertEqual(self.upstream(name, host)["copies"][0]["path"], str(in_home / "SKILL.md"))
                    # Codex and Cursor share .agents/skills, so clear it before the next host.
                    shutil.rmtree(in_project)
                    shutil.rmtree(in_home)

    def test_codex_also_reads_its_own_skill_folder(self):
        put_skill(self.home / ".codex/skills/humanizer", "humanizer")
        self.assertTrue(self.upstream("humanizer", "codex")["installed"])
        self.assertFalse(self.upstream("humanizer", "claude")["installed"])

    def test_hosts_do_not_share_detection(self):
        self.install("paper-writing", host="claude")
        self.assertTrue(self.detect("claude")["wstack"]["skills"]["wstack.paper-writing.review"])
        self.assertFalse(self.detect("codex")["wstack"]["skills"]["wstack.paper-writing.review"])

    def test_link_into_a_clone_as_the_upstream_installer_makes(self):
        clone = put_skill(self.root / "clone/skills/paper-writing", "paper-writing")
        link = self.home / ".claude/skills/paper-writing"
        link.parent.mkdir(parents=True)
        link.symlink_to(clone, target_is_directory=True)
        self.assertTrue(self.upstream("paper-writing")["installed"])
        clone.rename(self.root / "moved")
        self.assertFalse(self.upstream("paper-writing")["installed"])

    def test_plugin_install_changes_the_name_and_uses_the_newest_version(self):
        cache = self.home / ".claude/plugins/cache"
        put_skill(cache / "yomiyasu/yomiyasu/3.9.0/skills/yomiyasu", "yomiyasu")
        put_skill(cache / "yomiyasu/yomiyasu/3.10.0/skills/yomiyasu", "yomiyasu")
        put_skill(cache / "humanizer/humanizer/5.0.2", "humanizer")
        found = self.upstream("yomiyasu")
        self.assertEqual(found["invocation"], "/yomiyasu:yomiyasu")
        self.assertIn("/3.10.0/", found["copies"][0]["path"])
        self.assertEqual(self.upstream("humanizer")["invocation"], "/humanizer:humanizer")
        self.install("yomiyasu")
        self.assertEqual(self.upstream("yomiyasu")["invocation"], "/yomiyasu")

    def test_install_without_layout_script_keeps_the_other_entries(self):
        self.install("paper-writing")
        (self.home / ".claude/skills/paper-writing/scripts/layout.py").unlink()
        found = self.detect()["wstack"]
        self.assertFalse(found["skills"]["wstack.paper-writing.layout"])
        self.assertTrue(found["skills"]["wstack.paper-writing.preflight"])
        self.assertEqual(found["upstreams"]["paper-writing"]["missing_files"], ["skills/paper-writing/scripts/layout.py"])

    def test_folder_with_only_a_skill_file_is_installed_but_owns_nothing(self):
        folder = self.home / ".claude/skills/paper-writing"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: paper-writing\n---\nRead the references.\n")
        found = self.detect()["wstack"]
        self.assertTrue(found["upstreams"]["paper-writing"]["installed"])
        self.assertFalse(any(found["skills"].values()))
        self.assertIn("skills/paper-writing/references/review.md", found["upstreams"]["paper-writing"]["missing_files"])
        self.assertIn("install", found["upstreams"]["paper-writing"])

    def entries(self, name):
        """The entries of one skill, by the last part of their id, and whether each is available."""
        return {x["id"].rsplit(".", 1)[-1]: self.detect()["wstack"]["skills"][x["id"]] for x in registry.query(provider="wstack") if x["upstream"] == name}

    def test_an_entry_needs_every_file_that_it_reads_and_no_other(self):
        for name, used_by in USED_BY.items():
            self.install(name)
            folder = self.home / ".claude/skills" / CALLED.get(name, name)
            self.assertTrue(all(self.entries(name).values()), name)
            self.assertEqual(self.upstream(name)["missing_files"], [])
            self.assertEqual({str(p.relative_to(folder)) for part in ("scripts", "references") for p in (folder / part).rglob("*") if p.is_file()}, set(used_by))
            for file, users in used_by.items():
                with self.subTest(skill=name, lost=file):
                    (folder / file).rename(self.root / "lost")
                    self.assertEqual({entry for entry, available in self.entries(name).items() if not available}, users)
                    self.assertEqual([Path(x).name for x in self.upstream(name)["missing_files"]], [Path(file).name] if users else [])
                    (self.root / "lost").rename(folder / file)

    def test_the_plan_leaves_a_damaged_copy_and_names_the_file(self):
        self.install("paper-writing")
        (self.home / ".claude/skills/paper-writing/references/profiles/general.json").unlink()
        plan = self.plan("paper-review")
        owners = {s["id"]: (s["provider"], s["reason"]) for s in plan["steps"]}
        for step in ("rubric", "review"):
            self.assertEqual(owners[step][0], "builtin")
            self.assertIn("the installed copy has no skills/paper-writing/references/profiles/general.json", owners[step][1])
        self.assertEqual(owners["preflight"][0], "wstack")

    def test_a_folder_that_holds_another_skill_or_a_part_of_one_owns_nothing(self):
        for text in ("---\nname: unrelated\n---\nWrite well.\n", "---\ndescription: x\n---\nname: humanizer\n", "---\nname: humanizer_academic\n---\nWrite well.\n", "name: humanizer\n", "",
                     # Cut off before the front matter ends, or before the first instruction.
                     "---\nname: humanizer\n", "---\nname: humanizer\nWrite well.\n", "---\nname: humanizer\n--- not the end\nWrite well.\n", "---\nname: humanizer\n---", "---\nname: humanizer\n---\n", "---\nname: humanizer\n---\n \n\t\n",
                     # Nothing that a person can see after the front matter, a front matter that ends before the name, and two names.
                     "---\nname: humanizer\n---\n\u200b\n\u3164\n", "---\n---\nname: humanizer\n---\nDo other work.\n", "---\ndescription: x\n---\nname: humanizer\n---\nDo other work.\n",
                     "---\nname: humanizer\nname: other\n---\nWrite well.\n", "---\nname: other\nname: humanizer\n---\nWrite well.\n", "---\nname: humanizer\nname: humanizer\n---\nWrite well.\n", '---\nname: humanizer\n"name": other\n---\nWrite well.\n'):
            with self.subTest(text=text):
                self.install("humanizer")
                (self.home / ".claude/skills/humanizer/SKILL.md").write_text(text)
                self.assertEqual(self.entries("humanizer"), {"humanizer": False, "feedback": False})
                self.assertFalse(self.upstream("humanizer")["installed"])
                step = self.step(self.plan("prose-polish", language="en", use=["humanizer"]), "polish")
                self.assertEqual(step["owner"], "builtin.write")
                self.assertIn("the installed copy has no complete SKILL.md that is named humanizer", step["reason"])
        for text in ('---\nname: "humanizer"\n---\nWrite well.\n', "---\nlicense: MIT\nname:   humanizer  \n---\n\nWrite well.", "---\r\nname: humanizer\r\n---\r\nWrite well.\r\n",
                     "---\nname: 'humanizer'\nmetadata:\n  name: inner\n---\nWrite well.\n\n---\n\nname: another\n"):
            with self.subTest(text=text):
                (self.home / ".claude/skills/humanizer/SKILL.md").write_text(text, newline="")
                self.assertEqual(self.entries("humanizer"), {"humanizer": True, "feedback": True})
                self.assertTrue(self.upstream("humanizer")["installed"])

    def test_every_listed_location_is_searched(self):
        for name, upstream in registry.load("upstreams").items():
            for host, settings in upstream.get("hosts", {}).items():
                for location in settings.get("locations", []):
                    with self.subTest(upstream=name, host=host, location=location["path"]):
                        base = self.home if location["scope"] == "user" else self.project
                        folder = put_skill(base / location["path"].replace("*", "1.0"), name)
                        found = self.upstream(name, host)
                        self.assertEqual(found["copies"], [{"scope": location["scope"], "path": str(folder / "SKILL.md")}])
                        self.assertEqual(found["invocation"], location.get("invocation", settings["invocation"]))
                        shutil.rmtree(folder)

    def test_unsupported_host_is_not_offered_an_install_command(self):
        put_skill(self.home / ".codex/skills/humanizer_academic", "humanizer_academic")
        self.assertEqual(self.upstream("humanizer_academic", "codex"), {"supported": False, "installed": False, "copies": []})

    def test_doctor_reports_each_host_and_changes_nothing(self):
        self.install("paper-writing")
        before = sorted(str(p) for p in self.root.rglob("*"))
        report = install.doctor(self.home, self.project)
        self.assertEqual(sorted(str(p) for p in self.root.rglob("*")), before)
        self.assertTrue(report["providers"]["claude"]["wstack"]["upstreams"]["paper-writing"]["installed"])
        codex = report["providers"]["codex"]["wstack"]["upstreams"]["paper-writing"]
        self.assertIn("tools/install.py --target codex", codex["install"])
        self.assertNotIn("manuscript_review", report["degraded_capabilities"]["claude"])
        self.assertIn("prose_polish", report["degraded_capabilities"]["claude"])
        self.assertIn("manuscript_review", report["degraded_capabilities"]["codex"])

    def test_doctor_and_plan_agree_about_a_missing_python_module(self):
        self.install("paper-writing")
        for found in (None, object()):
            with self.subTest(pymupdf=bool(found)), patch("importlib.util.find_spec", return_value=found):
                degraded = install.doctor(self.home, self.project)["degraded_capabilities"]["claude"]
                layout = self.step(self.plan("paper-review", found=registry.detect_availability(self.home, self.project), layout="yes"), "layout")
                self.assertEqual("layout_comparison" in degraded, found is None)
                self.assertEqual((layout["owner"], layout["status"]), ("wstack.paper-writing.layout", "degraded" if found is None else "available"))
                self.assertNotIn("latex_preflight", degraded)

    def doctor_copy(self, name, host="claude"):
        copy, = install.doctor(self.home, self.project)["providers"][host]["wstack"]["upstreams"][name]["copies"]
        return copy

    def test_doctor_compares_the_version_of_a_copy_with_the_pin(self):
        self.install("yomiyasu", "humanizer_academic")
        for name, version in (("yomiyasu", "3.6.1"), ("humanizer_academic", "3.2.0")):
            skill = self.home / f".claude/skills/{name}/SKILL.md"
            for text, expected in ((f'metadata:\n  version: "{version}"', (version, True)), ("version: 9.9.9", ("9.9.9", False)), ("license: MIT", (None, None))):
                with self.subTest(skill=name, text=text):
                    skill.write_text(f"---\nname: {name}\n{text}\n---\nversion: 1.2.3\n")
                    copy = self.doctor_copy(name)
                    self.assertEqual((copy["version"], copy["matches_pin"], copy["scope"], copy["path"]), (*expected, "user", str(skill)))

    def test_doctor_compares_the_commit_of_a_linked_clone_with_the_pin(self):
        def git(folder, *args):
            return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True, capture_output=True, text=True).stdout.strip()

        clone = self.root / "clone"
        skill = put_skill(clone / "skills/paper-writing", "paper-writing")
        git(clone, "init", "-q"); git(clone, "add", "."); git(clone, "commit", "-qm", "x")
        link = self.home / ".claude/skills/paper-writing"
        link.parent.mkdir(parents=True)
        link.symlink_to(skill, target_is_directory=True)
        head = git(clone, "rev-parse", "HEAD")
        copy = self.doctor_copy("paper-writing")
        self.assertEqual((copy["commit"], copy["matches_pin"]), (head, False))
        pins = copy_of(registry.load("upstreams"))
        pins["paper-writing"]["pinned_commit"] = head
        real = registry.load
        with patch.object(registry, "load", side_effect=lambda name: pins if name == "upstreams" else real(name)):
            self.assertTrue(self.doctor_copy("paper-writing")["matches_pin"])

    def test_doctor_does_not_take_the_commit_of_the_users_project_for_the_skill(self):
        put_skill(self.project / ".claude/skills/paper-writing", "paper-writing")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True)
        copy = self.doctor_copy("paper-writing")
        self.assertEqual((copy["scope"], copy["commit"], copy["matches_pin"]), ("project", None, None))


class RegistryValidationTests(unittest.TestCase):
    def broken(self, name, change, reason=""):
        data = {key: registry.load(key) for key in ("skills", "capabilities", "upstreams")}
        data[name] = copy_of(data[name])
        change(data[name])
        with patch.object(registry, "load", side_effect=data.__getitem__):
            with self.assertRaisesRegex(ValueError, reason):
                registry.validate()

    @staticmethod
    def entry(skills, name):
        return next(x for x in skills if x["id"] == name)

    def test_registry_is_valid(self):
        self.assertTrue(registry.validate()["valid"])

    def test_a_report_capability_refuses_an_owner_that_edits(self):
        def edits(skills):
            self.entry(skills, "wstack.paper-writing.review")["side_effects"].update(edits_files=True)
            self.entry(skills, "wstack.paper-writing.review")["permissions"].append("edits_files")

        self.broken("skills", edits, "does not match manuscript = report")

    def test_an_owner_must_declare_the_capability_that_it_owns(self):
        reason = "does not declare this capability"
        self.broken("capabilities", lambda c: c["figure_audit"]["owners"].__setitem__(0, "wstack.paper-writing.peer"), reason)
        self.broken("capabilities", lambda c: c["verification"]["owners"].append("builtin.write"), reason)
        self.broken("skills", lambda s: self.entry(s, "wstack.paper-writing.review")["capabilities"].remove("manuscript_review"), reason)

    def test_the_evidence_must_fit_a_report_or_an_edit(self):
        for capability, evidence in (("figure_audit", ["modified_files"]), ("figure_audit", ["review_findings", "modified_files"]), ("figure_audit", []), ("prose_polish", ["review_findings"])):
            with self.subTest(capability=capability, evidence=evidence):
                self.broken("capabilities", lambda c: c[capability].update(evidence=evidence), "needs the evidence")
        self.broken("capabilities", lambda c: c["figure_audit"].pop("evidence"), "needs the evidence")

    def test_an_edit_capability_refuses_an_owner_that_hides_its_edits(self):
        def hides(skills):
            self.entry(skills, "wstack.humanizer")["side_effects"].update(edits_files=False)
            self.entry(skills, "wstack.humanizer")["permissions"].remove("edits_files")

        self.broken("skills", hides, "does not match manuscript = edit")

    def test_writing_capability_needs_a_builtin_owner_and_done_criteria(self):
        self.broken("capabilities", lambda c: c["prose_polish"]["owners"].remove("builtin.write"))
        self.broken("capabilities", lambda c: c["figure_audit"].update(done_when=[]))

    def test_writing_skill_needs_a_pin_a_path_and_an_install_command(self):
        self.broken("skills", lambda s: self.entry(s, "wstack.yomiyasu").update(upstream="unknown"))
        self.broken("skills", lambda s: self.entry(s, "wstack.yomiyasu").update(upstream_path=None))
        self.broken("skills", lambda s: self.entry(s, "wstack.paper-writing.rubric").update(upstream_path="tools/install.py"))
        self.broken("skills", lambda s: self.entry(s, "wstack.paper-writing.rubric")["needs"].append("tools/install.py"))
        self.broken("upstreams", lambda u: u["paper-writing"]["mode_files"].append("../other/SKILL.md"))
        self.broken("upstreams", lambda u: u["yomiyasu"]["hosts"]["codex"].pop("install"))
        self.broken("upstreams", lambda u: u["yomiyasu"].pop("pinned_commit"))
        for pin in (None, "main", "c39bffb", "C39BFFBCAC7461F8D93C4F7C0C379D691AD947BC"):
            self.broken("upstreams", lambda u: u["yomiyasu"].update(pinned_commit=pin))

    def test_writing_upstream_needs_a_license_key_that_may_be_null(self):
        self.assertIsNone(registry.load("upstreams")["paper-writing"]["license"])
        self.broken("upstreams", lambda u: u["paper-writing"].pop("license"))

    def test_each_host_needs_locations_or_a_reason_for_having_none(self):
        def host(upstreams, name="yomiyasu"):
            return upstreams[name]["hosts"]["codex"]

        for change in (lambda u: host(u).pop("locations"), lambda u: host(u).update(locations=[]), lambda u: host(u, "humanizer_academic").pop("notes"),
                       lambda u: host(u, "humanizer_academic").pop("status"), lambda u: u["yomiyasu"]["hosts"].pop("codex"),
                       lambda u: host(u)["locations"][0].update(path="/etc/skills"), lambda u: host(u)["locations"][0].update(path="../skills"),
                       lambda u: host(u)["locations"][0].update(scope="plugin"), lambda u: host(u)["locations"][0].pop("source")):
            self.broken("upstreams", change)

    def test_host_status_must_match_the_upstream_record(self):
        self.broken("skills", lambda s: self.entry(s, "wstack.paper-writing.write")["status"].update(claude="unsupported"))

    # The tests that use this list state what the known skills do. A further skill does not have to be added to them.
    KNOWN = [x for x in registry.query(provider="wstack") if x["upstream"] in WRITING]

    def test_permissions_follow_the_upstream_text(self):
        holds = {name: {x["id"].removeprefix("wstack.") for x in self.KNOWN if name in x["permissions"]} for name in ("network_read", "writes_cache", "runs_bundled_script", "runs_written_script", "calls_paid_api")}
        modes = {f"paper-writing.{x}" for x in MODES}
        # The upstream plans a study from its own checklist, and the figure skill links to example scripts on GitHub.
        fetches = modes - {"paper-writing.plan"}
        self.assertEqual(holds["network_read"], fetches | {"figures4papers"})
        self.assertEqual(holds["runs_written_script"], {"figures4papers", "paper-writing.figure-drawing"})
        self.assertEqual(holds["writes_cache"], fetches)
        self.assertEqual(holds["runs_bundled_script"], modes | {"paper-writing.rubric", "paper-writing.preflight", "paper-writing.questions", "paper-writing.record", "paper-writing.packet", "paper-writing.layout", "yomiyasu", "humanizer_academic", "humanizer_academic.rebuild"})
        self.assertEqual(holds["calls_paid_api"], {"humanizer_academic", "humanizer_academic.rebuild", "paper-writing.panel"})

    def test_permissions_must_agree_with_the_kind_and_the_side_effects(self):
        self.broken("skills", lambda s: self.entry(s, "wstack.paper-writing.rubric").update(permissions=[]))
        self.broken("skills", lambda s: self.entry(s, "wstack.humanizer")["permissions"].remove("edits_files"))
        self.broken("skills", lambda s: self.entry(s, "wstack.humanizer_academic")["permissions"].remove("calls_paid_api"))

    def test_a_host_that_the_upstream_has_not_tested_is_not_available(self):
        self.assertEqual(registry.by_id("wstack.yomiyasu")["status"], {"claude": "available", "codex": "available", "cursor": "degraded"})
        self.broken("upstreams", lambda u: u["yomiyasu"]["hosts"]["cursor"].pop("notes"))

    def test_side_effects_follow_the_upstream_text(self):
        edits = {x["id"] for x in self.KNOWN if x["side_effects"]["edits_files"]}
        self.assertEqual(edits, {"wstack.paper-writing.plan", "wstack.paper-writing.improve", "wstack.paper-writing.write", "wstack.paper-writing.polish", "wstack.paper-writing.plain", "wstack.paper-writing.figures", "wstack.paper-writing.figure-drawing", "wstack.paper-writing.revision", "wstack.figures4papers", "wstack.yomiyasu", "wstack.humanizer", "wstack.humanizer_academic", "wstack.humanizer_academic.rebuild"})
        for entry in registry.query(provider="wstack"):
            with self.subTest(entry=entry["id"]):
                self.assertFalse(entry["orchestrator"])
                self.assertFalse(any(entry["side_effects"][x] for x in ("commits", "pushes", "opens_pr", "merges", "deploys", "writes_memory")))


if __name__ == "__main__":
    unittest.main()
