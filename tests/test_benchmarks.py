import importlib.util
import subprocess
import sys
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("benchmark_run", ROOT / "benchmarks/run.py")
RUN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUN)


class BenchmarkTests(unittest.TestCase):
    def test_all_fixtures_start_failing(self):
        for name, spec, folder in RUN.tasks():
            with self.subTest(name=name):
                self.assertFalse(RUN.acceptance(folder, spec)["success"])

    def test_dry_run_and_quota_gate(self):
        cmd = [sys.executable, str(ROOT / "benchmarks/run.py")]
        dry = subprocess.run(cmd + ["--dry-run"], capture_output=True, text=True)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(len(dry.stdout.splitlines()), len(RUN.tasks()) * len(RUN.CONDITIONS))
        self.assertIn("codex exec", dry.stdout)
        denied = subprocess.run(cmd + ["--execute"], capture_output=True)
        self.assertNotEqual(denied.returncode, 0)
        self.assertEqual(RUN.usage('total_tokens: 123 cost_usd: 0.42'), (123, 0.42))

    def test_same_initial_fixture_commit(self):
        _, _, source = RUN.tasks()[0]
        with tempfile.TemporaryDirectory() as root:
            commits = []
            for index in (1, 2):
                target = Path(root) / str(index)
                shutil.copytree(source, target)
                commits.append(RUN.initial_commit(target, RUN.snapshot(target)))
            self.assertEqual(commits[0], commits[1])


if __name__ == "__main__": unittest.main()
