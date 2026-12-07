import unittest
from unique import unique_items


class UniqueTests(unittest.TestCase):
    def test_order(self):
        self.assertEqual(unique_items([3, 1, 3, 2, 1]), [3, 1, 2])
