import copy
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import install, registry
from tests.writing_fixtures import WRITING, WritingCase, put_skill


class DetectionTests(WritingCase):
    def upstream(self, name, host="claude"):
        return self.detect(host)["wstack"]["upstreams"][name]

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
                    in_project = put_skill(self.project / project / name, name)
                    self.assertEqual(self.upstream(name, host)["copies"], [{"scope": "project", "path": str(in_project / "SKILL.md")}])
                    in_home = put_skill(self.home / user / name, name)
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
        self.assertNotIn("claim_evidence", report["degraded_capabilities"]["claude"])
        self.assertIn("prose_polish", report["degraded_capabilities"]["claude"])
        self.assertIn("claim_evidence", report["degraded_capabilities"]["codex"])


class RegistryValidationTests(unittest.TestCase):
    def broken(self, name, change):
        data = {key: registry.load(key) for key in ("skills", "capabilities", "upstreams")}
        data[name] = copy.deepcopy(data[name])
        change(data[name])
        with patch.object(registry, "load", side_effect=data.__getitem__):
            with self.assertRaises(ValueError):
                registry.validate()

    @staticmethod
    def entry(skills, name):
        return next(x for x in skills if x["id"] == name)

    def test_registry_is_valid(self):
        self.assertTrue(registry.validate()["valid"])

    def test_a_report_capability_refuses_an_owner_that_edits(self):
        self.broken("capabilities", lambda c: c["paper_review"]["owners"].insert(0, "wstack.paper-writing.write"))

    def test_an_edit_capability_refuses_an_owner_that_hides_its_edits(self):
        self.broken("skills", lambda s: self.entry(s, "wstack.humanizer")["side_effects"].update(edits_files=False))

    def test_writing_capability_needs_a_builtin_owner_and_done_criteria(self):
        self.broken("capabilities", lambda c: c["prose_polish"]["owners"].remove("builtin.write"))
        self.broken("capabilities", lambda c: c["figure_audit"].update(done_when=[]))

    def test_writing_skill_needs_a_pin_a_path_and_an_install_command(self):
        self.broken("skills", lambda s: self.entry(s, "wstack.yomiyasu").update(upstream="unknown"))
        self.broken("skills", lambda s: self.entry(s, "wstack.yomiyasu").update(upstream_path=None))
        self.broken("upstreams", lambda u: u["yomiyasu"]["hosts"]["codex"].pop("install"))

    def test_host_status_must_match_the_upstream_record(self):
        self.broken("skills", lambda s: self.entry(s, "wstack.paper-writing.write")["status"].update(claude="unsupported"))

    def test_side_effects_follow_the_upstream_text(self):
        edits = {x["id"] for x in registry.query(provider="wstack") if x["side_effects"]["edits_files"]}
        self.assertEqual(edits, {"wstack.paper-writing.write", "wstack.paper-writing.figures", "wstack.paper-writing.revision", "wstack.yomiyasu", "wstack.humanizer", "wstack.humanizer_academic"})
        for entry in registry.query(provider="wstack"):
            with self.subTest(entry=entry["id"]):
                self.assertFalse(entry["orchestrator"])
                self.assertFalse(any(entry["side_effects"][x] for x in ("commits", "pushes", "opens_pr", "merges", "deploys", "writes_memory")))


if __name__ == "__main__":
    unittest.main()
