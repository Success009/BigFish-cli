import os, sys, unittest

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", "..", "core", "interface")]
import visual_cursor as v


class TestVisualCursor(unittest.TestCase):
    def test_wrapped_line_moves_one_row(self):
        text = "a" * 100
        up = v.move_vertical(text, 95, 40, 10, -1)
        self.assertIsNotNone(up)
        self.assertEqual(up, 55)  # row 2 starts at 30+40=70... col 25 -> row 1 start 30 + 25
        self.assertEqual(v.move_vertical(text, up, 40, 10, -1), 15)

    def test_first_row_returns_none(self):
        self.assertIsNone(v.move_vertical("a" * 100, 5, 40, 10, -1))

    def test_last_row_returns_none(self):
        self.assertIsNone(v.move_vertical("a" * 100, 99, 40, 10, 1))

    def test_newlines(self):
        text = "abc\ndefgh\nij"
        self.assertEqual(v.move_vertical(text, 7, 80, 0, -1), 3)
        self.assertEqual(v.move_vertical(text, 7, 80, 0, 1), 12)
        self.assertIsNone(v.move_vertical(text, 1, 80, 0, -1))

    def test_down_then_up_same_column(self):
        text = "a" * 100
        d = v.move_vertical(text, 40, 40, 10, 1)
        self.assertIsNotNone(d)
        self.assertEqual(v.move_vertical(text, d, 40, 10, -1), 40)


if __name__ == "__main__":
    unittest.main()
