"""Submit labels to CUPS, and report whether the printer is really there.

Uses pycups (the CUPS C API) rather than shelling out to ``lp``, so job
submission and printer state come back as data instead of parsed text.
"""

from __future__ import annotations

import glob
import os
import tempfile
from dataclasses import dataclass

import cups

from . import tape
from .render import RenderedLabel

#: USB ids of the PT-2430PC, as the kernel reports them.
USB_VENDOR = "04f9"
USB_PRODUCT = "202d"

#: Marks a queue as driven by the ptouch raster driver.
_PTOUCH_HINTS = ("pt-2430", "pt2430", "ptouch")


class PrintError(Exception):
    """A label could not be sent."""


@dataclass(frozen=True)
class Queue:
    """A CUPS destination that drives a P-touch."""

    name: str
    device_uri: str
    model: str
    state: int                       # IPP printer-state: 3 idle, 4 busy, 5 stopped
    state_reasons: tuple[str, ...]

    @property
    def idle(self) -> bool:
        return self.state == cups.IPP_PRINTER_IDLE

    @property
    def stopped(self) -> bool:
        return self.state == cups.IPP_PRINTER_STOPPED

    def describe_state(self) -> str:
        label = {3: "idle", 4: "printing", 5: "stopped"}.get(self.state, "unknown")
        noise = {"none", ""}
        reasons = [r for r in self.state_reasons if r not in noise]
        return f"{label} ({', '.join(reasons)})" if reasons else label


def usb_connected() -> bool:
    """True if a PT-2430PC is physically on the USB bus.

    CUPS cannot tell us this reliably until it tries to print, but the
    kernel can, and the printer is dark until its mains adapter is on.
    """
    for vendor_file in glob.glob("/sys/bus/usb/devices/*/idVendor"):
        try:
            with open(vendor_file) as fh:
                if fh.read().strip().lower() != USB_VENDOR:
                    continue
            product_file = os.path.join(os.path.dirname(vendor_file), "idProduct")
            with open(product_file) as fh:
                if fh.read().strip().lower() == USB_PRODUCT:
                    return True
        except OSError:
            continue
    return False


def _connect() -> cups.Connection:
    try:
        return cups.Connection()
    except RuntimeError as exc:
        raise PrintError(
            "cannot reach the CUPS server - is the cups service running?"
        ) from exc


def find_queues() -> list[Queue]:
    """Every CUPS destination that looks like a P-touch, best first."""
    conn = _connect()
    try:
        printers = conn.getPrinters()
    except cups.IPPError as exc:
        raise PrintError(f"CUPS refused to list printers: {exc}") from exc

    found = []
    for name, attrs in printers.items():
        haystack = " ".join([
            name,
            attrs.get("device-uri", ""),
            attrs.get("printer-make-and-model", ""),
        ]).lower()
        if not any(hint in haystack for hint in _PTOUCH_HINTS):
            continue
        reasons = attrs.get("printer-state-reasons", [])
        if isinstance(reasons, str):
            reasons = [reasons]
        found.append(Queue(
            name=name,
            device_uri=attrs.get("device-uri", ""),
            model=attrs.get("printer-make-and-model", ""),
            state=attrs.get("printer-state", 0),
            state_reasons=tuple(reasons),
        ))
    # Prefer a queue that is idle and on USB.
    found.sort(key=lambda q: (not q.idle, "usb://" not in q.device_uri, q.name))
    return found


def default_queue() -> Queue:
    queues = find_queues()
    if not queues:
        raise PrintError(
            "no P-touch queue found in CUPS. Add one with:\n"
            "  lpadmin -p PT2430 -E -v usb://Brother/PT-2430PC "
            "-m ptouch:0/ppd/ptouch-driver/Brother-PT-2430PC-ptouch-pt.ppd"
        )
    return queues[0]


@dataclass(frozen=True)
class PrintOptions:
    """Driver options the PT-2430PC actually understands."""

    copies: int = 1
    mirror: bool = False             # MirrorPrint, for clear tape behind glass
    auto_cut: bool = True            # AutoCut vs ContinuousPrinting
    extra_margin_mm: int = 0         # ExtraMargin, 0-7

    def to_cups(self, width_mm: int) -> dict[str, str]:
        if not 1 <= self.copies <= 99:
            raise PrintError("copies must be between 1 and 99")
        if not 0 <= self.extra_margin_mm <= 7:
            raise PrintError("extra margin must be between 0 and 7 mm")
        return {
            "PageSize": tape.page_size_name(width_mm),
            "copies": str(self.copies),
            "MirrorPrint": "True" if self.mirror else "False",
            "AutoCut": "True" if self.auto_cut else "False",
            "ExtraMargin": f"{self.extra_margin_mm}mm",
            # Scales the bitmap onto the tape without padding it out: a
            # label shorter than the 100mm page feeds only its own length.
            # Measured on hardware - see README, "Limits".
            "fit-to-page": "true",
        }


def send(label: RenderedLabel, options: PrintOptions | None = None,
         queue: Queue | None = None, title: str | None = None) -> int:
    """Print ``label``. Returns the CUPS job id."""
    options = options or PrintOptions()
    queue = queue or default_queue()

    if not usb_connected():
        raise PrintError(
            "the PT-2430PC is not on the USB bus. Check that it is switched "
            "on - its mains adapter powers it, not the USB cable."
        )
    if queue.stopped:
        raise PrintError(
            f"queue {queue.name} is stopped ({queue.describe_state()}). "
            f"Resume it with: cupsenable {queue.name}"
        )

    fd, path = tempfile.mkstemp(prefix="labelmaker-", suffix=".png")
    os.close(fd)
    try:
        label.image.save(path, "PNG")
        conn = _connect()
        try:
            return conn.printFile(
                queue.name, path,
                title or (label.spec.text.splitlines() or ["label"])[0][:64],
                options.to_cups(label.spec.width_mm),
            )
        except cups.IPPError as exc:
            raise PrintError(f"CUPS rejected the job: {exc}") from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
