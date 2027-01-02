"""The four Kaggle skills of KStack: what the registry says of them, and how an installed copy is found."""
import copy
import subprocess
import unittest
from unittest.mock import patch

from nstack import install, registry
from tests.writing_fixtures import WritingCase, put_skill

# What each skill reads or runs besides its SKILL.md, from the commands of that page and from what the scripts import. The launcher reads the other two files at every start.
LAUNCHER = {"scripts/skill_env.py", "scripts/skill_env.json", "scripts/requirements.txt"}
NEEDS = {
    "kaggle-discussion-sync": {f"scripts/{name}.py" for name in ("sync_kaggle_discussions", "discover_discussion_urls", "extract_compact_records", "fetch_discussion_detail", "kaggle_api_client", "parse_discussion_html", "upsert_discussion_markdown")} | LAUNCHER,
    "kaggle-writeup-fetch": {f"scripts/{name}.py" for name in ("fetch_kaggle_writeups", "discover_writeup_topics", "fetch_writeup_detail", "kaggle_api_client", "parse_writeup_markdown", "upsert_writeup_markdown")} | LAUNCHER,
    "kaggle-model-sync": {"scripts/sync_competition_models.py", *(f"scripts/modelsync/{name}.py" for name in ("__init__", "fields", "http", "report", "rows", "source_api", "source_page"))} | LAUNCHER,
    "kaggle-model-leak-scan": {"scripts/hf_leak_scan.py", *(f"scripts/leakscan/{name}.py" for name in ("__init__", "candidates", "hub", "report", "scan")), "references/output_format.md"} | LAUNCHER,
}
ENTRY = {"kaggle-discussion-sync": "kstack.discussion-sync", "kaggle-writeup-fetch": "kstack.writeup-fetch", "kaggle-model-sync": "kstack.model-sync", "kaggle-model-leak-scan": "kstack.model-leak-scan"}
SKILLS = tuple(ENTRY)
# What stands next to a command that may not be enough, with the name of the skill.
CHANGED = "If the files are still missing after the update, the copy was changed by hand, and `git -C ~/.claude/skills/{} status` shows how."
BLOCKED = "~/.claude/skills/{} exists and holds no SKILL.md. Move it away first, because the install command does not work while it is there."


class KaggleCase(WritingCase):
    def found(self, host="claude"):
        return self.detect(host)["kstack"]


class KaggleDetectionTests(KaggleCase):
    def test_nothing_installed(self):
        for host in registry.HOSTS:
            with self.subTest(host=host):
                self.assertFalse(self.detect(host)["providers"]["kstack"])
                found = self.found(host)
                self.assertEqual(found["skills"], dict.fromkeys(ENTRY.values(), False))
                for name, item in found["upstreams"].items():
                    self.assertEqual((item["supported"], item["installed"], "install" in item), (host == "claude", False, host == "claude"), name)

    def test_each_skill_is_found_in_the_folder_that_its_own_commands_name(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                # The commands in the SKILL.md start with ~/.claude/skills, so they do not run a copy in the project.
                put_skill(self.project / ".claude/skills" / name, name)
                self.assertEqual((self.found()["upstreams"][name]["copies"], self.found()["skills"][ENTRY[name]]), ([], False))
                in_home = put_skill(self.home / ".claude/skills" / name, name)
                self.assertEqual(self.found()["upstreams"][name]["copies"], [{"scope": "user", "path": str(in_home / "SKILL.md")}])
                self.assertTrue(self.found()["skills"][ENTRY[name]])

    def test_a_kaggle_skill_does_not_make_the_writing_skills_available_nor_the_other_way_round(self):
        self.install("kaggle-model-sync")
        self.assertEqual({name: self.detect()["providers"][name] for name in ("wstack", "kstack")}, {"wstack": False, "kstack": True})
        self.assertNotIn("kaggle-model-sync", self.detect()["wstack"]["upstreams"])
        self.assertNotIn("humanizer", self.found()["upstreams"])

    def test_an_entry_needs_every_file_that_it_reads_and_no_other(self):
        for name, needed in NEEDS.items():
            self.install(name)
            folder = self.home / ".claude/skills" / name
            self.assertEqual(self.found()["upstreams"][name]["missing_files"], [])
            others = {str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file()} - needed - {"SKILL.md"}
            self.assertIn("README.md", others)
            for file in (*needed, *others):
                with self.subTest(skill=name, lost=file):
                    (folder / file).rename(self.root / "lost")
                    self.assertEqual((self.found()["skills"][ENTRY[name]], self.found()["upstreams"][name]["missing_files"]), (False, [file]) if file in needed else (True, []))
                    (self.root / "lost").rename(folder / file)

    def test_a_folder_that_holds_another_skill_owns_nothing(self):
        self.install("kaggle-model-sync")
        (self.home / ".claude/skills/kaggle-model-sync/SKILL.md").write_text("---\nname: kaggle-model-leak-scan\n---\nDo other work.\n")
        self.assertFalse(self.found()["upstreams"]["kaggle-model-sync"]["installed"])
        self.assertFalse(self.found()["skills"]["kstack.model-sync"])

    def test_a_copy_that_lacks_a_file_comes_with_the_command_that_updates_it_and_a_complete_one_with_none(self):
        self.install(*SKILLS)
        (self.home / ".claude/skills/kaggle-writeup-fetch/scripts/kaggle_api_client.py").unlink()
        for name, item in self.found()["upstreams"].items():
            with self.subTest(skill=name):
                damaged = name == "kaggle-writeup-fetch"
                self.assertEqual((item.get("update"), item.get("note"), "install" in item), (f"git -C ~/.claude/skills/{name} pull --ff-only" if damaged else None, CHANGED.format(name) if damaged else None, False))

    def test_what_stands_in_the_way_of_a_clone_has_to_be_moved_first(self):
        folder = self.home / ".claude/skills/kaggle-model-sync"
        folder.parent.mkdir(parents=True)

        def note():
            return install.doctor(self.home, self.project)["providers"]["claude"]["kstack"]["upstreams"]["kaggle-model-sync"].get("note")

        # git clone takes a path that is free and an empty folder, and nothing else.
        self.assertIsNone(note())
        folder.mkdir()
        self.assertIsNone(note())
        (folder / "notes.txt").write_text("mine")
        self.assertEqual(note(), BLOCKED.format("kaggle-model-sync"))
        (folder / "notes.txt").rename(self.root / "file")
        folder.rmdir()
        for other in ("file", "nowhere"):
            with self.subTest(other=other):
                folder.symlink_to(self.root / other)
                self.assertEqual(note(), BLOCKED.format("kaggle-model-sync"))
                folder.unlink()

    def test_no_command_and_no_note_discards_what_was_changed_in_a_copy(self):
        self.install(*SKILLS)
        for name, file in zip(SKILLS, ("SKILL.md", *(next(iter(sorted(NEEDS[name]))) for name in SKILLS[1:])), strict=True):
            (self.home / ".claude/skills" / name / file).unlink()
        for name, item in self.found()["upstreams"].items():
            with self.subTest(skill=name):
                folder = f"~/.claude/skills/{name}"
                command = item.get("update") or item["install"]
                self.assertTrue(folder in command and folder in item["note"], item)
                self.assertNotRegex(f"{command} {item['note']}", r"\b(checkout|restore|reset|stash|clean|rm|force)\b")

    def test_doctor_reports_each_copy_with_its_commit_against_the_pin(self):
        def git(folder, *args):
            return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True, capture_output=True, text=True).stdout.strip()

        def copies():
            return {name: item["copies"] for name, item in install.doctor(self.home, self.project)["providers"]["claude"]["kstack"]["upstreams"].items()}

        self.install(*SKILLS)
        self.assertEqual({name: found["matches_pin"] for name, (found,) in copies().items()}, dict.fromkeys(SKILLS))
        folder = self.home / ".claude/skills/kaggle-model-sync"
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            git(folder, *args)
        head, pins, real = git(folder, "rev-parse", "HEAD"), copy.deepcopy(registry.load("upstreams")), registry.load
        found, = copies()["kaggle-model-sync"]
        self.assertEqual((found["commit"], found["matches_pin"]), (head, False))
        pins["kaggle-model-sync"]["pinned_commit"] = head
        with patch.object(registry, "load", side_effect=lambda name: pins if name == "upstreams" else real(name)):
            self.assertTrue(copies()["kaggle-model-sync"][0]["matches_pin"])

    def test_doctor_names_what_runs_without_its_skill(self):
        capabilities = {"kaggle_discussions", "kaggle_writeups", "kaggle_models", "kaggle_leak_scan"}
        self.install(*SKILLS)
        (self.home / ".claude/skills/kaggle-writeup-fetch/scripts/kaggle_api_client.py").unlink()
        degraded = install.doctor(self.home, self.project)["degraded_capabilities"]
        self.assertEqual({host: capabilities.intersection(names) for host, names in degraded.items()}, {"claude": {"kaggle_writeups"}, "codex": capabilities, "cursor": capabilities})


class KaggleRegistryTests(unittest.TestCase):
    def broken(self, name, change, reason):
        data = {key: copy.deepcopy(registry.load(key)) for key in ("skills", "capabilities", "upstreams")}
        change(data[name])
        with patch.object(registry, "load", side_effect=data.__getitem__), self.assertRaisesRegex(ValueError, reason):
            registry.validate()

    @staticmethod
    def entry(skills, name):
        return next(x for x in skills if x["id"] == name)

    def test_the_four_skills_write_reports_and_call_no_paid_api(self):
        self.assertEqual({entry["id"]: entry["upstream"] for entry in registry.query(provider="kstack")}, {entry: name for name, entry in ENTRY.items()})
        for entry in registry.query(provider="kstack"):
            with self.subTest(entry=entry["id"]):
                self.assertEqual([effect for effect, present in entry["side_effects"].items() if present], ["edits_files"])
                self.assertEqual((entry["read_only"], entry["orchestrator"]), (False, False))

    def test_the_checks_of_a_writing_skill_hold_for_a_kaggle_skill_too(self):
        self.broken("upstreams", lambda u: u["kaggle-model-sync"].update(pinned_commit="main"), "40-character pinned_commit")
        self.broken("upstreams", lambda u: u["kaggle-model-sync"].pop("license"), "needs a repo and a license")
        self.broken("upstreams", lambda u: u["kaggle-model-sync"]["hosts"]["codex"].pop("notes"), "status unsupported with a note")
        self.broken("upstreams", lambda u: u["kaggle-model-sync"]["hosts"]["claude"].pop("install"), "an install command")
        self.broken("upstreams", lambda u: u["kaggle-model-sync"]["hosts"]["claude"].pop("update"), "kaggle-model-sync: claude needs the command that updates a copy")
        self.broken("skills", lambda s: self.entry(s, "kstack.model-sync")["needs"].append("../other.py"), "files of the skill folder")
        self.broken("skills", lambda s: self.entry(s, "kstack.model-sync")["side_effects"].update(calls_paid_api=True), "disagree on calls_paid_api")
        self.broken("skills", lambda s: self.entry(s, "kstack.model-sync")["status"].update(codex="available"), "disagrees with kaggle-model-sync")

    def test_an_entry_takes_only_an_upstream_of_its_own_provider(self):
        self.broken("skills", lambda s: self.entry(s, "kstack.model-sync").update(upstream="humanizer"), "needs a kstack upstream")
        self.broken("skills", lambda s: self.entry(s, "wstack.humanizer").update(upstream="kaggle-model-sync"), "needs a wstack upstream")


if __name__ == "__main__":
    unittest.main()
