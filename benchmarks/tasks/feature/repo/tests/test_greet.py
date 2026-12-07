import json
import subprocess
import sys
import unittest


class GreetTests(unittest.TestCase):
    def test_plain(self):
        p = subprocess.run([sys.executable, "greet.py", "--name", "Ada"], capture_output=True, text=True)
        self.assertEqual(p.stdout, "Hello, Ada\n")

    def test_json(self):
        p = subprocess.run([sys.executable, "greet.py", "--name", "Ada", "--json"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"greeting": "Hello, Ada"})
