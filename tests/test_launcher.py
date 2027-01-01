import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Starts the launcher as an older Python would, because a test machine may have none.
OLD = "import runpy, sys; sys.version_info = type('V', (tuple,), {'major': 3, 'minor': 9})((3, 9)); sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bin = Path(temp.name)

    def command(self, name, body):
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def run_old(self, *args):
        return subprocess.run([sys.executable, "-c", OLD, str(ROOT / "bin/nstack"), *args],
                              env={**os.environ, "PATH": str(self.bin)}, capture_output=True, text=True)

    def test_an_old_python_hands_over_to_a_newer_one_that_starts(self):
        self.command("python3.14", "exit 127")
        self.command("python3.12", f'echo "$0" >> "{self.bin}/used"; exec "{sys.executable}" "$@"')
        result = self.run_old("classify", "fix the login bug; echo $HOME")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("bug-fix", result.stdout)
        self.assertTrue((self.bin / "used").exists())

    def test_exit_code_passes_through(self):
        self.command("python3.12", f'exec "{sys.executable}" "$@"')
        self.assertEqual(self.run_old("no-such-command").returncode, 2)

    def test_an_old_python_alone_says_what_is_needed(self):
        result = self.run_old("classify", "fix the login bug")
        self.assertEqual(result.returncode, 1)
        self.assertIn("needs Python 3.11 or later, and this python3 is 3.9", result.stderr)


if __name__ == "__main__":
    unittest.main()
