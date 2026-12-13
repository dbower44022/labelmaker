# Label Maker

A small GTK3 app for printing labels on a USB **Brother PT-2430PC**, with a
live preview so you see the label before it costs you tape.


## Why it exists

The PT-2430PC is a "PC-only" P-touch: no keyboard, no screen, no onboard
layout. It is a 180 dpi raster device, so a label is just a 1-bit bitmap
whose height is the printable width of the tape. Everything here is built
around that one fact.

## Requirements

All of these ship with Linux Mint 22 / Ubuntu 24.04:

| Need | Package |
|---|---|
| GTK3 bindings | `python3-gi`, `gir1.2-gtk-3.0` |
| Rendering | `python3-pil` |
| CUPS API | `python3-cups` |
| Printer driver | `printer-driver-ptouch` |

You also need a CUPS queue for the printer. If `lpstat -a` does not list one:

```
lpadmin -p PT2430 -E -v "usb://Brother/PT-2430PC?serial=YOURSERIAL" \
  -m ptouch:0/ppd/ptouch-driver/Brother-PT-2430PC-ptouch-pt.ppd
```

Find the exact device URI with `lpinfo -v`. The app discovers any queue whose
name, URI or model mentions a P-touch, so the queue name does not matter.

## Install

```
./install.sh
```

That writes a `labelmaker` wrapper into `~/.local/bin` and a desktop entry
into `~/.local/share/applications`, both pointing at this checkout — so
`git pull` is all an update takes. Run it from the menu, or:

```
labelmaker
```

## Using it

Type the label text, watch the preview, press **Print** (or `Ctrl+Enter`).
Press Enter inside the text box for a two-line label.

- **Tape width** — must match the TZe cassette actually loaded. Getting this
  wrong is the main cause of clipped or undersized labels. It is remembered
  between runs, because cassettes are changed rarely.
- **Font** — any installed family; the button shows weight too.
- **Fit to tape** — picks the largest type that fills the tape height. Untick
  to set the size by hand.
- **Extra margin** — blank tape before and after the text, 0-7 mm.
- **Mirror** — for clear tape applied to the inside of glass.
- **Cut after printing** — untick to chain several labels on one strip.

The status line reports the finished label's length, the type size chosen,
and warns when text had to be shrunk to fit.

### Limits

One page is 100 mm of tape (284 pt, from the PPD). Text longer than that is
scaled down rather than truncated, and the status line says so. On 24 mm tape
this bites early: type tall enough to fill the tape makes eight characters
longer than one page.

A label *shorter* than the page costs only its own length: a 67 mm label
feeds 67 mm of tape, not a padded-out 100 mm. This was measured on a real
PT-2430PC, because it cannot be settled offline - `cupsfilter` reports a
full-page raster, and the ptouch PPD declares no `Resolution`, so running
the chain by hand falls back to 300 dpi and tells you nothing useful.

## Reading the tape width

The printer knows which cassette is in it, and will say so. Brother's raster
protocol has a status request (`ESC i S`); the PT-2430PC answers with a
32-byte frame whose eleventh byte is the cassette width in millimetres, plus
the media type and two bytes of error flags. The exchange writes only
invalidate, initialise and status-request, none of which feed or cut tape.

With **Detect** ticked, the app asks every four seconds and follows the
answer: swap a 24 mm cassette for a 6 mm one and the tape width changes
under you, and because the type size is already fitted to the tape, the text
resizes with it. Untick it to set the width by hand.

CUPS cannot supply this. The ptouch driver never asks the printer, so the
queue reports `marker-change-time = 0` and its `media-default` only echoes
whatever `PageSize` the queue was configured with - a number from
`lpadmin`, not from the hardware.

Two things it needs, and one it cannot do:

* **Access to the device node.** `/dev/usb/lpN` is `root:lp`, so an app
  running as you cannot open it. Either install
  `data/65-ptouch-tape-status.rules` into `/etc/udev/rules.d/`, which hands
  this one printer to the logged-in user via an ACL, or add yourself to
  group `lp` (wider - every printer - and needs a fresh login). Without
  either, the app says so in its status line and leaves the width under
  manual control rather than guessing.
* **An idle printer.** The status request starts with an initialise command,
  which would truncate a raster job in flight, so the app does not probe
  while a job is going out.
* **An empty printer says nothing at all.** The reply has a no-media flag
  and a "no tape" media type, and this printer uses neither: with no
  cassette in it, it does not answer a status request at all. Measured -
  300 seconds of silence with the cover shut and the cassette out, while
  the printer stayed powered and enumerated on USB - and it answered again
  within a second of tape going back in, no power cycle and no error flags,
  so an open cover latches nothing. A timeout is therefore the only signal
  for "no tape" here, and the app says so. The flags are still decoded,
  because the reference defines them and other P-touch models may well set
  them, but on this printer that code is covered by tests and not by any
  measurement.
* **3.5 mm tape is reported but not selected.** The PT-2430PC takes it; the
  ptouch PPD declares no page size for it. A width outside 6/9/12/18/24 is
  shown in the status line and the width is left alone.

## Layout

| File | Role |
|---|---|
| `labelmaker/tape.py` | Tape geometry, read from the printer's PPD |
| `labelmaker/render.py` | Text to 1-bit bitmap (Pillow). No GTK, no CUPS |
| `labelmaker/printing.py` | Job submission and printer state (pycups) |
| `labelmaker/config.py` | Remembers settings in `~/.config/labelmaker` |
| `labelmaker/ui.py` | The GTK3 window |

`render.py` and `tape.py` are deliberately free of GTK and CUPS, which is
why they are the parts under test.

## Tests

```
python3 -m unittest discover -s tests -t .
```

No pytest needed. The suite covers tape geometry against the PPD's own
numbers, the renderer's fitting rules, CUPS option mapping and settings
persistence. It does not print.

## Troubleshooting

**"the PT-2430PC is not on the USB bus"** — the printer is off. Its mains
adapter powers it, not the USB cable.

**A duplicate queue appears** — plugging the printer in makes udev run
`udev-configure-printer`, which adds its own queue. Harmless; remove it with
`lpadmin -x <name>`.

**Labels come out blank** — wrong tape width selected, or the cassette is
out of tape.

## Licence

Apache-2.0; see [LICENSE](LICENSE).

One wrinkle worth knowing: this imports pycups, which is GPL-2.0-or-later.
Apache-2.0 is incompatible with GPL-2.0-*only*, but pycups' "or later"
permits GPL-3.0, and Apache-2.0 is compatible with that. So this source is
Apache-2.0 and reusable on those terms, while anyone shipping it together
with pycups as a single work should do so under GPL-3.0.
