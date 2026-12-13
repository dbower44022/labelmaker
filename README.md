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
