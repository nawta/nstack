import unittest

from nstack.classify import classify

CASES = [
    ("Add a CSV export button to the settings page", "feature"),
    ("ユーザー一覧にページネーションを追加して", "feature"),
    ("Write a script that downloads the dataset", "feature"),
    ("Add a prefix option", "feature"),
    ("Clean up the utils module and remove dead code", "refactoring"),
    ("Make the API respond faster", "performance"),
    ("Why is the build so slow?", "investigation"),
    ("Fix the flaky test in test_api.py", "bug-fix"),
]


class ClassifierCaseTests(unittest.TestCase):
    def test_everyday_requests(self):
        for request, expected in CASES:
            with self.subTest(request=request):
                self.assertEqual(classify(request)["task_type"], expected)

    def test_word_boundaries(self):
        # "prefix" must not count as "fix".
        self.assertNotIn("bug-fix", [r["type"] for r in classify("Add a prefix option")["matched_rules"]])

    def test_confidence(self):
        self.assertEqual(classify("Please tidy things")["confidence"], "none")
        self.assertEqual(classify("Please tidy things")["task_type"], "investigation")
        self.assertEqual(classify("Fix the crash", override="feature")["confidence"], "override")


if __name__ == "__main__":
    unittest.main()
