import unittest

from labelmaker import tape


class TestTapeGeometry(unittest.TestCase):
    def test_points_match_the_ppd(self):
        # Straight from Brother-PT-2430PC-ptouch-pt.ppd ImageableArea.
        self.assertEqual(tape.TAPE_POINTS,
                         {6: 17, 9: 26, 12: 34, 18: 51, 24: 68})

    def test_twelve_mm_is_the_width_that_printed(self):
        # The first successful label was an 85px-tall bitmap.
        self.assertEqual(tape.across_px(12), 85)

    def test_widths_round_trip_to_their_nominal_millimetres(self):
        for width in tape.WIDTHS:
            with self.subTest(width=width):
                actual = tape.px_to_mm(tape.across_px(width))
                self.assertAlmostEqual(actual, width, delta=0.9)

    def test_wider_tape_is_always_taller(self):
        heights = [tape.across_px(w) for w in tape.WIDTHS]
        self.assertEqual(heights, sorted(heights))

    def test_page_length_is_one_hundred_millimetres(self):
        self.assertEqual(tape.max_length_px(), 710)
        self.assertAlmostEqual(tape.px_to_mm(tape.max_length_px()), 100,
                               delta=0.5)

    def test_unknown_width_is_rejected(self):
        with self.assertRaises(ValueError):
            tape.across_px(15)
        with self.assertRaises(ValueError):
            tape.page_size_name(15)

    def test_page_size_names_match_the_driver(self):
        self.assertEqual(tape.page_size_name(12), "tz-12")


if __name__ == "__main__":
    unittest.main()
