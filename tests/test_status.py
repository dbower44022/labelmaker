"""Tests for decoding the printer's status reply.

The frames here are either captured from the PT-2430PC itself or built by
flipping single documented bits in a captured frame, so the offsets are
pinned to real hardware rather than to my reading of the reference.
"""

import unittest

from labelmaker import status, tape

# Captured from the PT-2430PC over /dev/usb/lp2 with a 12 mm TZe cassette
# loaded and no errors: media width 0x0c at offset 10, laminated tape 0x01
# at offset 11, status type 0x00 (reply to a status request) at offset 18.
REAL_12MM = bytes.fromhex(
    "80 20 42 30 5a 30 00 00"   # head mark, size, 'B', series, model, country
    "00 00 0c 01 00 00 00 00"   # error 1, error 2, width 12 mm, laminated
    "00 00 00 00 00 00 00 00"   # mode, density, length, status type, phase
    "00 00 00 00 00 00 00 00"   # reserved
)


def frame(width=12, media_type=0x01, error1=0x00, error2=0x00, status_type=0x00):
    """A status frame with one field changed, for the flags we cannot stage."""
    data = bytearray(REAL_12MM)
    data[8] = error1
    data[9] = error2
    data[10] = width
    data[11] = media_type
    data[18] = status_type
    return bytes(data)


class ParseStatus(unittest.TestCase):
    def test_captured_frame_is_the_right_length(self):
        self.assertEqual(len(REAL_12MM), status.STATUS_LENGTH)

    def test_reads_the_width_of_the_loaded_cassette(self):
        self.assertEqual(status.parse_status(REAL_12MM).media_width_mm, 12)

    def test_reads_the_media_type(self):
        self.assertEqual(status.parse_status(REAL_12MM).media_type, "laminated tape")

    def test_a_good_frame_reports_no_errors(self):
        parsed = status.parse_status(REAL_12MM)
        self.assertEqual(parsed.errors, ())
        self.assertTrue(parsed.has_tape)
        self.assertTrue(parsed.supported)

    def test_describes_itself_for_the_status_line(self):
        self.assertEqual(status.parse_status(REAL_12MM).describe(),
                         "12 mm laminated tape")

    def test_keeps_the_raw_frame(self):
        self.assertEqual(status.parse_status(REAL_12MM).raw, REAL_12MM)

    def test_refuses_a_short_frame(self):
        with self.assertRaises(status.StatusUnavailable):
            status.parse_status(REAL_12MM[:20])

    def test_refuses_a_frame_that_is_not_a_status_reply(self):
        with self.assertRaises(status.StatusUnavailable):
            status.parse_status(b"\x00" + REAL_12MM[1:])

    def test_every_driver_width_round_trips(self):
        for width in tape.WIDTHS:
            parsed = status.parse_status(frame(width=width))
            self.assertEqual(parsed.media_width_mm, width)
            self.assertTrue(parsed.supported, width)


class EmptyAndOddCassettes(unittest.TestCase):
    def test_no_tape_is_not_mistaken_for_a_zero_width_cassette(self):
        parsed = status.parse_status(frame(width=0, media_type=0x00, error1=0x01))
        self.assertFalse(parsed.has_tape)
        self.assertIn("no tape cassette", parsed.errors)

    def test_a_width_the_driver_cannot_print_is_reported_not_selected(self):
        # The PT-2430PC takes 3.5 mm tape; the ptouch PPD has no page size
        # for it, so it must not be chosen automatically.
        parsed = status.parse_status(frame(width=4))
        self.assertNotIn(4, tape.WIDTHS)
        self.assertFalse(parsed.supported)
        self.assertIn("no page size", parsed.describe())

    def test_incompatible_tape_is_not_usable(self):
        self.assertFalse(status.parse_status(frame(media_type=0xFF)).has_tape)

    def test_an_unknown_media_type_shows_its_code(self):
        self.assertEqual(status.parse_status(frame(media_type=0x42)).media_type,
                         "unknown (0x42)")


class ErrorFlags(unittest.TestCase):
    def test_reads_flags_from_both_error_bytes(self):
        parsed = status.parse_status(frame(error1=0x04, error2=0x04))
        self.assertEqual(set(parsed.errors), {"cutter jam", "cover open"})

    def test_several_flags_in_one_byte(self):
        parsed = status.parse_status(frame(error1=0x01 | 0x80))
        self.assertEqual(set(parsed.errors),
                         {"no tape cassette", "printer turned off"})

    def test_errors_lead_the_description(self):
        self.assertEqual(status.parse_status(frame(error2=0x08)).describe(),
                         "overheated")


class FindDevice(unittest.TestCase):
    def test_says_so_plainly_when_no_ptouch_is_attached(self):
        original = status.glob.glob
        status.glob.glob = lambda _pattern: []
        try:
            with self.assertRaises(status.StatusUnavailable) as caught:
                status.find_device()
        finally:
            status.glob.glob = original
        self.assertIn("no PT-2430PC", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
