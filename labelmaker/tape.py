"""Tape geometry for the Brother PT-2430PC.

Every number here is read from the printer's own PPD
(``Brother-PT-2430PC-ptouch-pt.ppd``, shipped by ``printer-driver-ptouch``),
not guessed:

    *ImageableArea tz-6:  "0 0 17 284"
    *ImageableArea tz-9:  "0 0 26 284"
    *ImageableArea tz-12: "0 0 34 284"
    *ImageableArea tz-18: "0 0 51 284"
    *ImageableArea tz-24: "0 0 68 284"

The first pair is the origin, then width (across the tape) and height
(along the tape), in PostScript points. The printer is 180 dpi.
"""

from __future__ import annotations

DPI = 180
POINTS_PER_INCH = 72

#: Printable width across each TZe tape, in PostScript points.
TAPE_POINTS: dict[int, int] = {6: 17, 9: 26, 12: 34, 18: 51, 24: 68}

#: Length of one page along the tape, in points (284 pt = 100 mm).
PAGE_LENGTH_POINTS = 284

WIDTHS = tuple(sorted(TAPE_POINTS))


def _px(points: float) -> int:
    return round(points / POINTS_PER_INCH * DPI)


def across_px(width_mm: int) -> int:
    """Printable height of the bitmap, in pixels, for the given tape."""
    try:
        return _px(TAPE_POINTS[width_mm])
    except KeyError:
        raise ValueError(
            f"unsupported tape width {width_mm}mm; "
            f"this printer takes {', '.join(f'{w}mm' for w in WIDTHS)}"
        ) from None


def max_length_px() -> int:
    """Longest label one page can hold, in pixels."""
    return _px(PAGE_LENGTH_POINTS)


def px_to_mm(px: int) -> float:
    return px / DPI * 25.4


def page_size_name(width_mm: int) -> str:
    """The CUPS ``PageSize`` value for this tape."""
    if width_mm not in TAPE_POINTS:
        raise ValueError(f"unsupported tape width {width_mm}mm")
    return f"tz-{width_mm}"
