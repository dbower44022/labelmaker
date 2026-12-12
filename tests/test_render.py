import unittest

from labelmaker import tape
from labelmaker.render import LabelSpec, RenderError, render


class TestRender(unittest.TestCase):
    def test_image_height_is_the_tape_height(self):
        for width in tape.WIDTHS:
            with self.subTest(width=width):
                result = render(LabelSpec(text="Hi", width_mm=width))
                self.assertEqual(result.image.height, tape.across_px(width))

    def test_bitmap_is_one_bit(self):
        self.assertEqual(render(LabelSpec(text="Hi")).image.mode, "1")

    def test_label_actually_has_ink_on_it(self):
        image = render(LabelSpec(text="Hi")).image
        # mode "1": 0 is black. Something must be inked.
        self.assertIn(0, set(image.getdata()))

    def test_blank_text_is_refused(self):
        for text in ("", "   ", "\n\n"):
            with self.subTest(text=text):
                with self.assertRaises(RenderError):
                    render(LabelSpec(text=text))

    def test_autofit_never_exceeds_the_tape_height(self):
        for width in tape.WIDTHS:
            with self.subTest(width=width):
                result = render(LabelSpec(text="Shelf B4", width_mm=width))
                self.assertLessEqual(result.image.height,
                                     tape.across_px(width))

    def test_autofit_never_exceeds_the_page_length(self):
        for width in tape.WIDTHS:
            with self.subTest(width=width):
                result = render(LabelSpec(text="Shelf B4", width_mm=width))
                self.assertLessEqual(result.image.width,
                                     tape.max_length_px())

    def test_wide_tape_is_length_bound_not_height_bound(self):
        """On 24mm tape even a short label hits the 100mm length cap first.

        Type tall enough to fill 24mm tape makes eight characters longer
        than one page, so the renderer trades height for length and says so.
        """
        narrow = render(LabelSpec(text="Shelf B4", width_mm=12))
        wide = render(LabelSpec(text="Shelf B4", width_mm=24))
        self.assertFalse(narrow.shrunk_to_fit)
        self.assertTrue(wide.shrunk_to_fit)

    def test_wider_tape_chooses_bigger_type(self):
        small = render(LabelSpec(text="Shelf B4", width_mm=6)).font_size
        large = render(LabelSpec(text="Shelf B4", width_mm=24)).font_size
        self.assertGreater(large, small)

    def test_overlong_text_is_shrunk_not_overflowed(self):
        result = render(LabelSpec(text="a very long label " * 6, width_mm=12))
        self.assertTrue(result.shrunk_to_fit)
        self.assertLessEqual(result.image.width, tape.max_length_px())

    def test_explicit_size_is_honoured(self):
        result = render(LabelSpec(text="Hi", width_mm=24, font_size=40))
        self.assertEqual(result.font_size, 40)

    def test_explicit_size_too_tall_is_refused(self):
        with self.assertRaises(RenderError):
            render(LabelSpec(text="Hi", width_mm=6, font_size=200))

    def test_two_lines_are_longer_than_one_is_tall(self):
        one = render(LabelSpec(text="Rack 3", width_mm=24))
        two = render(LabelSpec(text="Rack 3\nPort 14", width_mm=24))
        # Same tape, so same height; two lines means smaller type.
        self.assertEqual(one.image.height, two.image.height)
        self.assertLess(two.font_size, one.font_size)

    def test_escaped_newline_is_treated_as_a_line_break(self):
        literal = render(LabelSpec(text="a\\nb", width_mm=24))
        real = render(LabelSpec(text="a\nb", width_mm=24))
        self.assertEqual(literal.image.size, real.image.size)

    def test_margin_adds_blank_tape_at_both_ends(self):
        narrow = render(LabelSpec(text="Hi", margin_px=0))
        wide = render(LabelSpec(text="Hi", margin_px=30))
        self.assertEqual(wide.image.width - narrow.image.width, 60)

    def test_length_is_reported_in_millimetres(self):
        result = render(LabelSpec(text="Hi"))
        self.assertAlmostEqual(result.length_mm,
                               tape.px_to_mm(result.image.width), places=6)


if __name__ == "__main__":
    unittest.main()
