import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import cli, install, registry, research, state
from nstack.adapters import gbrain


class Run5Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {"NSTACK_STATE_ROOT": str(self.root / "state")})
        env.start(); self.addCleanup(env.stop)
        self.plan = {"task_type": "feature", "profile": "engineering", "host": "claude", "steps": [
            {"id": "work", "status": "available", "capability": "implementation", "requires": []},
            {"id": "verify", "status": "available", "capability": "verification", "requires": ["work"]},
            {"id": "review", "status": "available", "capability": "independent_review", "requires": ["work"]}]}

    def task(self):
        return state.create(self.plan, "task")["task_id"]

    def test_c1_sensitive_dictionary_keys_and_nested_values(self):
        names = ("password", "passwd", "secret", "token", "api_key", "apikey", "access_key", "authorization", "private_key", "credential")
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(gbrain.redact({"outer": {name.upper(): "DEMO_VALUE"}})["outer"][name.upper()], "[REDACTED]")

    def test_c1_email_case_and_full_private_key(self):
        self.assertNotIn("person@example.com", gbrain.redact("person@example.com"))
        key = "-----BEGIN PRIVATE KEY-----\nDEMO_VALUE\n-----END PRIVATE KEY-----"
        self.assertNotIn("DEMO_VALUE", gbrain.redact(key))

    def test_only_the_address_of_a_clone_stays_in_the_output(self):
        # It names a repository and no person, and without it an install command does not run.
        commands = [pin["hosts"]["claude"]["install"] for pin in registry.load("upstreams").values() if pin.get("provider") == "kstack"]
        self.assertEqual(len(commands), 4)
        for text in (*commands, "git clone git@github.com:owner/repo.git, then run it"):
            with self.subTest(text=text):
                self.assertIn("git@github.com:", text)
                self.assertEqual(gbrain.redact(text), text)
                # A memory candidate lasts across projects, and scan refuses it for any address, also for one of a clone.
                self.assertEqual(gbrain.scan(text), "email_address")
        for text, redacted in (
            ("alice@example.com%2Cbob@example.org", "[REDACTED][REDACTED]"),
            ("alice@example.com_bob@example.org", "[REDACTED][REDACTED]"),
            ("write to git@github.com: please write", "write to [REDACTED]: please write"),
            ("write to git@github.com today", "write to [REDACTED] today"),
            ("git@example.com:owner/repo.git", "[REDACTED]:owner/repo.git"),
            ("git@github.com.example.org:owner/repo", "[REDACTED]:owner/repo"),
            ("legit@github.com:owner/repo", "[REDACTED]:owner/repo"),
            ("git@github.com:bob@example.org", "[REDACTED]:[REDACTED]"),
            ("git@github.com:owner/bob@example.org", "[REDACTED]:owner/[REDACTED]"),
            ("git@github.com:owner/repo%2Cbob@example.org", "[REDACTED]:owner/[REDACTED]"),
            ("git@github.com:owner/repo bob@example.org", "git@github.com:owner/repo [REDACTED]"),
        ):
            with self.subTest(text=text):
                self.assertEqual(gbrain.redact(text), redacted)

    def test_c2_all_state_persistence_is_redacted(self):
        task = self.task()
        state.step_transition(task, "start", "work", note="password=DEMO_VALUE")
        state.dotted_update(task, "modified_files", "api_key=DEMO_VALUE", append=True)
        state.mutate(task, lambda s: s.setdefault("memory_candidates", []).append({"result": {"token": "DEMO_VALUE"}}), data={"reason": "secret=DEMO_VALUE"})
        state.checkpoint(task, "credential=DEMO_VALUE")
        for path in state.task_dir(task).rglob("*.json*"):
            with self.subTest(path=path):
                self.assertNotIn("DEMO_VALUE", path.read_text())

    def test_c2_memory_commit_response_is_redacted_on_disk(self):
        task = self.task()
        state.mutate(task, lambda s: s.setdefault("memory_candidates", []).append({"id": "c1", "kind": "finding", "title": "Safe", "body": "body", "source": "test", "origin": "user_said", "status": "proposed"}))
        gbrain.approve(task, "c1", "user")
        def response(tool, params):
            if tool == "get_page": return {"available": False, "error_code": "page_not_found"}
            return {"available": True, "data": {"token": "DEMO_VALUE"}}
        cfg = {"memory": {"enabled": True, "write_policy": "explicit", "project": "test"}}
        with patch.object(gbrain, "call", side_effect=response):
            self.assertTrue(gbrain.commit(task, "c1", cfg=cfg)["available"])
        self.assertNotIn("DEMO_VALUE", (state.task_dir(task) / "state.json").read_text())

    def test_c3_argparse_stderr_redacted(self):
        for argv in (("plan", "x", "--host", "api_key=DEMO_VALUE"),
                     ("memory", "recall", "q", "--limit", "password=DEMO_VALUE"),
                     ("plan", "x", "--unknown=token=DEMO_VALUE")):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit): cli.main(list(argv))
                self.assertNotIn("DEMO_VALUE", err.getvalue())

    def test_c4_reinstall_keeps_user_edit_backup(self):
        home = self.root / "home"; home.mkdir()
        install.install("claude", "user", home)
        path = home / ".claude/skills/nstack/SKILL.md"
        path.write_text(path.read_text() + "\nUSER_EDIT\n")
        result = install.install("claude", "user", home)
        self.assertTrue(result.get("protected_backups"))
        backup = Path(result["protected_backups"][0])
        self.assertIn("USER_EDIT", backup.read_text())
        removed = install.uninstall("claude", "user", home)
        self.assertTrue(backup.exists())
        self.assertIn(str(backup), json.dumps(removed))

    def test_w2_requires_and_step_evidence(self):
        task = self.task()
        with self.assertRaises(ValueError): state.step_transition(task, "start", "verify")
        self.assertEqual(cli.main(["step", "start", task, "verify"]), 2)
        state.step_transition(task, "start", "verify", note="override", force=True)
        state.step_transition(task, "start", "work")
        with self.assertRaises(ValueError): state.dotted_update(task, "test_results", "x", append=True)
        state.dotted_update(task, "test_results", "x", append=True, step="work")
        with self.assertRaises(state.EvidenceError): state.step_transition(task, "done", "verify")
        state.dotted_update(task, "test_results", "x", append=True, step="verify")
        state.step_transition(task, "done", "verify")

    def test_w3_confirm_recovery_from_journal(self):
        task = self.task(); folder = research.directory(task); folder.mkdir(parents=True)
        (folder / "freeze.json").write_text(json.dumps({"generation": 1, "files": {}}))
        state.approve(task, "final_test_set", "user")
        with patch.object(state, "_write", side_effect=OSError("crash")):
            with self.assertRaises(OSError): research.confirm(task, 1.0)
        with self.assertRaises(research.ResearchError): research.confirm(task, 1.0)
        self.assertEqual(len((folder / "trials.jsonl").read_text().splitlines()), 1)
        self.assertEqual(len(state.get(task)["experiment_results"]), 1)


if __name__ == "__main__": unittest.main()


class ThirdReviewTests(unittest.TestCase):
    def test_secret_in_dict_key_and_hyphenated_field(self):
        from nstack.adapters.gbrain import redact
        out = json.dumps(redact({"user@example.com": 1, "api-key": "DEMO_VALUE_123", "nested": {"OpenAI_API_Key": "x" * 12}, "max_tokens": 5}))
        self.assertNotIn("user@example.com", out)
        self.assertNotIn("DEMO_VALUE_123", out)
        self.assertNotIn("x" * 12, out)
        self.assertIn('"max_tokens": 5', out)

    def test_legacy_state_rebuilds_failure_count(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"NSTACK_STATE_ROOT": tmp}):
            plan = {"task_type": "feature", "profile": "engineering", "host": "claude", "steps": [
                {"id": "work", "status": "available", "capability": "implementation", "requires": []}]}
            task = state.create(plan, "task")["task_id"]
            state.step_transition(task, "start", "work")
            state.step_transition(task, "fail", "work", "first")
            state.mutate(task, lambda s: s.pop("failures_since_reopen", None))
            state.step_transition(task, "start", "work")
            self.assertEqual(state.step_transition(task, "fail", "work", "second")["status"], "blocked")


class FourthReviewTests(unittest.TestCase):
    def test_redacted_keys_do_not_collide(self):
        from nstack.adapters.gbrain import redact
        data = {"a@example.com": {"result": "first"}, "b@example.com": {"result": "second"}, "[REDACTED]": "kept"}
        out = redact(data)
        self.assertEqual(len(out), 3)
        self.assertEqual(sorted(json.dumps(v) for v in out.values()), sorted(json.dumps(v) for v in data.values()))
        self.assertNotIn("example.com", json.dumps(out))
        self.assertEqual(redact(out), out)
