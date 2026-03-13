import unittest

from app.math_ops import add


class RegressionMathTests(unittest.TestCase):
    def test_add_balanced_numbers(self) -> None:
        self.assertEqual(add(-1, 1), 0)


if __name__ == "__main__":
    unittest.main()
