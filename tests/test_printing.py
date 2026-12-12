import unittest

from labelmaker.printing import PrintError, PrintOptions


class TestPrintOptions(unittest.TestCase):
    def test_defaults_map_to_driver_values(self):
        options = PrintOptions().to_cups(12)
        self.assertEqual(options["PageSize"], "tz-12")
        self.assertEqual(options["copies"], "1")
        self.assertEqual(options["AutoCut"], "True")
        self.assertEqual(options["MirrorPrint"], "False")
        self.assertEqual(options["ExtraMargin"], "0mm")

    def test_every_value_is_a_string_for_cups(self):
        for value in PrintOptions(copies=3).to_cups(24).values():
            self.assertIsInstance(value, str)

    def test_mirror_and_chain_printing(self):
        options = PrintOptions(mirror=True, auto_cut=False).to_cups(12)
        self.assertEqual(options["MirrorPrint"], "True")
        self.assertEqual(options["AutoCut"], "False")

    def test_extra_margin_carries_its_unit(self):
        self.assertEqual(PrintOptions(extra_margin_mm=5).to_cups(12)
                         ["ExtraMargin"], "5mm")

    def test_copies_out_of_range_is_refused(self):
        for copies in (0, -1, 100):
            with self.subTest(copies=copies):
                with self.assertRaises(PrintError):
                    PrintOptions(copies=copies).to_cups(12)

    def test_margin_out_of_range_is_refused(self):
        for margin in (-1, 8):
            with self.subTest(margin=margin):
                with self.assertRaises(PrintError):
                    PrintOptions(extra_margin_mm=margin).to_cups(12)

    def test_unknown_tape_width_is_refused(self):
        with self.assertRaises(ValueError):
            PrintOptions().to_cups(15)


if __name__ == "__main__":
    unittest.main()
