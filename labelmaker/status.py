"""Ask the printer what tape is actually loaded.

The ptouch CUPS driver never asks, so CUPS cannot tell us: its
``marker-change-time`` stays 0 and ``media-default`` only echoes whatever
``PageSize`` the queue was configured with.  The printer itself does know,
and will say so: Brother's raster protocol has a status request, and the
PT-2430PC answers it with a 32-byte reply that includes the cassette width
in millimetres.

The exchange is three commands - invalidate, initialise, status request -
and none of them feed or cut tape.  Only the reply's media width, media
type and two error bytes are decoded here; the rest of the frame is kept
raw for troubleshooting.

Two things the caller must respect:

* Only probe an idle printer.  The initialise command would truncate a
  raster job in flight, so :func:`read_status` is for use when the CUPS
  queue is idle, not during a print.
* The device node is ``root:lp``, so reading it needs group ``lp`` or an
  ACL.  Without one, :class:`StatusUnavailable` explains that rather than
  pretending no printer is there - see README, "Reading the tape width".
"""

from __future__ import annotations

import errno
import glob
import os
import select
import time
from dataclasses import dataclass
from pathlib import Path

from . import tape

USB_VENDOR = "04f9"
USB_PRODUCT = "202d"

#: Invalidate a half-sent raster job, then reset to a known state.  Neither
#: command moves tape.
_INVALIDATE = b"\x00" * 100
_INITIALISE = b"\x1b\x40"
#: ESC i S - "request status information".
_STATUS_REQUEST = b"\x1b\x69\x53"

STATUS_LENGTH = 32
_HEAD_MARK = 0x80

# Offsets within the reply, from Brother's raster command reference.
_OFF_MEDIA_WIDTH = 10
_OFF_MEDIA_TYPE = 11
_OFF_ERROR_1 = 8
_OFF_ERROR_2 = 9
_OFF_STATUS_TYPE = 18

#: Status type 0x00 is the direct answer to a status request.  Other values
#: are unsolicited notifications (phase changes, job completion) that may be
#: sitting in the pipe from an earlier job, so we read past them.
_STATUS_TYPE_REPLY = 0x00

MEDIA_TYPES: dict[int, str] = {
    0x00: "no tape",
    0x01: "laminated tape",
    0x03: "non-laminated tape",
    0x11: "heat-shrink tube",
    0xFF: "incompatible tape",
}

# Bit flags in the two error bytes.  Only the all-clear (both bytes 0x00)
# has ever been seen on this hardware - an empty printer says nothing at all
# rather than setting "no media".  The rest are from Brother's reference and
# are reported verbatim rather than acted on.
_ERRORS_1: tuple[tuple[int, str], ...] = (
    (0x01, "no tape cassette"),
    (0x02, "end of tape"),
    (0x04, "cutter jam"),
    (0x08, "weak batteries"),
    (0x40, "printer in use"),
    (0x80, "printer turned off"),
)
_ERRORS_2: tuple[tuple[int, str], ...] = (
    (0x01, "wrong tape for this job"),
    (0x04, "cover open"),
    (0x08, "overheated"),
)


class StatusUnavailable(Exception):
    """The printer could not be asked, or did not answer.

    Always carries a message fit to show the user: the reason matters,
    because "you lack permission on the device node" and "no printer is
    plugged in" need different responses from them.
    """


@dataclass(frozen=True)
class PrinterStatus:
    """What the printer said about itself."""

    media_width_mm: int
    media_type_code: int
    errors: tuple[str, ...]
    raw: bytes

    @property
    def media_type(self) -> str:
        return MEDIA_TYPES.get(self.media_type_code, f"unknown (0x{self.media_type_code:02x})")

    @property
    def has_tape(self) -> bool:
        return self.media_width_mm > 0 and self.media_type_code not in (0x00, 0xFF)

    @property
    def supported(self) -> bool:
        """True if the driver has a page size for this cassette.

        The PT-2430PC takes 3.5 mm tape, but the ptouch PPD declares no
        page size for it, so a width outside :data:`tape.WIDTHS` is
        reported to the user rather than silently selected.
        """
        return self.media_width_mm in tape.WIDTHS

    def describe(self) -> str:
        if self.errors:
            return ", ".join(self.errors)
        if not self.has_tape:
            return "no tape loaded"
        if not self.supported:
            return f"{self.media_width_mm} mm tape (no page size for it)"
        return f"{self.media_width_mm} mm {self.media_type}"


def parse_status(data: bytes) -> PrinterStatus:
    """Decode one 32-byte status reply.

    Raises :class:`StatusUnavailable` if the frame is not one.
    """
    if len(data) < STATUS_LENGTH:
        raise StatusUnavailable(f"short status reply ({len(data)} of {STATUS_LENGTH} bytes)")
    if data[0] != _HEAD_MARK:
        raise StatusUnavailable(f"unexpected status reply (starts 0x{data[0]:02x})")
    errors = tuple(
        [name for bit, name in _ERRORS_1 if data[_OFF_ERROR_1] & bit]
        + [name for bit, name in _ERRORS_2 if data[_OFF_ERROR_2] & bit]
    )
    return PrinterStatus(
        media_width_mm=data[_OFF_MEDIA_WIDTH],
        media_type_code=data[_OFF_MEDIA_TYPE],
        errors=errors,
        raw=bytes(data[:STATUS_LENGTH]),
    )


def find_device() -> Path:
    """Locate the PT-2430PC's usblp node, without assuming it is lp2.

    ``/sys/class/usbmisc/lpN/device`` is the USB *interface*; its parent
    carries the ids, so the node number can move between plug-ins without
    breaking this.
    """
    for link in sorted(glob.glob("/sys/class/usbmisc/lp*")):
        usb_device = Path(os.path.realpath(os.path.join(link, "device"))).parent
        try:
            vendor = (usb_device / "idVendor").read_text().strip()
            product = (usb_device / "idProduct").read_text().strip()
        except OSError:
            continue
        if (vendor, product) == (USB_VENDOR, USB_PRODUCT):
            node = Path("/dev/usb") / os.path.basename(link)
            if node.exists():
                return node
    raise StatusUnavailable("no PT-2430PC found on the USB bus")


def _write_all(fd: int, data: bytes, deadline: float) -> None:
    while data:
        try:
            data = data[os.write(fd, data) :]
        except BlockingIOError:
            if time.monotonic() > deadline:
                raise StatusUnavailable("the printer stopped accepting data") from None
            select.select([], [fd], [], 0.05)


def read_status(device: Path | str | None = None, timeout: float = 1.5) -> PrinterStatus:
    """Ask the printer for its status and decode the answer.

    Only call this with the queue idle; see the module docstring.
    """
    node = Path(device) if device is not None else find_device()
    deadline = time.monotonic() + timeout
    try:
        fd = os.open(node, os.O_RDWR | os.O_NONBLOCK)
    except PermissionError:
        raise StatusUnavailable(
            f"no permission to read {node}; the tape width can be read once "
            f"your account has access to that device"
        ) from None
    except OSError as exc:
        if exc.errno == errno.ENODEV:
            raise StatusUnavailable("the printer is not switched on") from None
        raise StatusUnavailable(f"cannot open {node}: {exc.strerror}") from None

    try:
        _drain(fd)
        _write_all(fd, _INVALIDATE + _INITIALISE, deadline)
        _write_all(fd, _STATUS_REQUEST, deadline)
        return _read_reply(fd, deadline)
    finally:
        os.close(fd)


def _drain(fd: int) -> None:
    """Discard anything already waiting, so we read *this* answer."""
    while select.select([fd], [], [], 0)[0]:
        try:
            if not os.read(fd, STATUS_LENGTH):
                return
        except (BlockingIOError, OSError):
            return


def _read_reply(fd: int, deadline: float) -> PrinterStatus:
    """Collect 32-byte frames until one is a reply to our request."""
    buf = b""
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            # Measured on a PT-2430PC: with no cassette in it, it does not
            # answer a status request at all - cover open or shut, 300s of
            # silence - and starts answering again within a second of tape
            # going back in, with no power cycle and no error flags.  So a
            # timeout is the only signal for "no tape" on this printer; the
            # no-media flag below is decoded but has never been seen.
            raise StatusUnavailable(
                "the printer did not answer - it may have no tape cassette, "
                "or be busy printing"
            )
        if not select.select([fd], [], [], min(remaining, 0.1))[0]:
            continue
        try:
            chunk = os.read(fd, STATUS_LENGTH - len(buf))
        except BlockingIOError:
            continue
        except OSError as exc:
            raise StatusUnavailable(f"error reading the printer: {exc.strerror}") from None
        if not chunk:
            continue
        buf += chunk
        if len(buf) < STATUS_LENGTH:
            continue
        status = parse_status(buf)
        if status.raw[_OFF_STATUS_TYPE] == _STATUS_TYPE_REPLY:
            return status
        buf = b""  # an older notification; keep waiting for our reply
