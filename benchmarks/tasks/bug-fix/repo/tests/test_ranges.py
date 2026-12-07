import unittest
from ranges import inclusive_sum


class RangeTests(unittest.TestCase):
    def test_inclusive_end(self):
        self.assertEqual(inclusive_sum([2, 3, 5], 0, 2), 10)
