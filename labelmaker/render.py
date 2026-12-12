"""Turn text into a bitmap the P-touch can print.

The printer is a 180 dpi raster device with a fixed-height printhead, so a
label is simply a 1-bit image whose height is the printable width of the
tape. The image is rendered *landscape* (length x across) and CUPS rotates
it onto the portrait tape page.
"""

from __future__ import annotations

import functools
import subprocess
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

from . import tape

DEFAULT_FAMILY = "DejaVu Sans"
LINE_SPACING = 2
#: Fraction of the tape width left blank, so ink does not touch the edge.
EDGE_PADDING = 0.08
MIN_FONT_PX = 6
MAX_FONT_PX = 400


class RenderError(Exception):
    """The label could not be rendered as asked."""


@functools.lru_cache(maxsize=64)
def resolve_font(family: str = DEFAULT_FAMILY, bold: bool = True) -> str:
    """Ask fontconfig for the file backing a family name."""
    pattern = f"{family}:bold" if bold else family
    try:
        out = subprocess.run(
            ["fc-match", "-f", "%{file}", pattern],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise RenderError(f"could not query fonts: {exc}") from exc
    if not out:
        raise RenderError(f"no font matched {pattern!r}")
    return out


@functools.lru_cache(maxsize=256)
def _load(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


@functools.lru_cache(maxsize=16)
def available_families() -> tuple[str, ...]:
    """Installed font families, for the UI's font picker."""
    try:
        out = subprocess.run(
            ["fc-list", ":", "family"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return (DEFAULT_FAMILY,)
    seen = {name.strip() for line in out.splitlines()
            for name in line.split(",") if name.strip()}
    return tuple(sorted(seen, key=str.casefold))


@dataclass(frozen=True)
class LabelSpec:
    """What the user asked for."""

    text: str
    width_mm: int = 12
    font_family: str = DEFAULT_FAMILY
    bold: bool = True
    font_size: int | None = None      # None -> fit to the tape
    margin_px: int = 20               # blank leader and trailer
    align: str = "center"             # center | left | right

    def lines(self) -> list[str]:
        return self.text.replace("\\n", "\n").split("\n")


@dataclass
class RenderedLabel:
    """The bitmap, plus what the UI needs to describe it."""

    image: Image.Image
    spec: LabelSpec = field(repr=False)
    font_size: int
    shrunk_to_fit: bool = False

    @property
    def length_mm(self) -> float:
        return tape.px_to_mm(self.image.width)

    @property
    def across_mm(self) -> float:
        return tape.px_to_mm(self.image.height)


def _measure(text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int, int, int]:
    probe = ImageDraw.Draw(Image.new("1", (1, 1)))
    return probe.multiline_textbbox((0, 0), text, font=font, spacing=LINE_SPACING)


def _best_size(text: str, font_path: str, avail_h: int, avail_w: int) -> tuple[int, bool]:
    """Largest font size fitting the tape height, then the page length.

    Returns the size and whether it had to come down to respect the length.
    """
    def fits_height(size: int) -> bool:
        l, t, r, b = _measure(text, _load(font_path, size))
        return (b - t) <= avail_h

    lo, hi = MIN_FONT_PX, MAX_FONT_PX
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits_height(mid):
            lo = mid
        else:
            hi = mid - 1
    by_height = lo

    l, t, r, b = _measure(text, _load(font_path, by_height))
    if (r - l) <= avail_w:
        return by_height, False

    # Too long for one page: shrink until the length fits too.
    lo, hi = MIN_FONT_PX, by_height
    while lo < hi:
        mid = (lo + hi + 1) // 2
        l, t, r, b = _measure(text, _load(font_path, mid))
        if (r - l) <= avail_w:
            lo = mid
        else:
            hi = mid - 1
    return lo, True


def render(spec: LabelSpec) -> RenderedLabel:
    """Render ``spec`` into a 1-bit image ready for CUPS."""
    text = "\n".join(spec.lines())
    if not text.strip():
        raise RenderError("nothing to print")

    height = tape.across_px(spec.width_mm)
    padding = max(1, round(height * EDGE_PADDING))
    avail_h = height - 2 * padding
    if avail_h < MIN_FONT_PX:
        raise RenderError(f"{spec.width_mm}mm tape is too narrow to print on")

    avail_w = tape.max_length_px() - 2 * spec.margin_px
    font_path = resolve_font(spec.font_family, spec.bold)

    if spec.font_size:
        size, shrunk = spec.font_size, False
    else:
        size, shrunk = _best_size(text, font_path, avail_h, avail_w)

    font = _load(font_path, size)
    l, t, r, b = _measure(text, font)
    text_w, text_h = r - l, b - t
    if text_h > height:
        raise RenderError(
            f"text is {text_h}px tall but {spec.width_mm}mm tape fits only "
            f"{height}px - reduce the font size"
        )

    image = Image.new("1", (text_w + 2 * spec.margin_px, height), 1)
    draw = ImageDraw.Draw(image)
    draw.multiline_text(
        (spec.margin_px - l, (height - text_h) // 2 - t),
        text, font=font, fill=0, spacing=LINE_SPACING, align=spec.align,
    )
    return RenderedLabel(image=image, spec=spec, font_size=size,
                         shrunk_to_fit=shrunk)
