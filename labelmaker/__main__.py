"""Entry point: ``python3 -m labelmaker`` or the ``labelmaker`` command."""

from __future__ import annotations

import argparse
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="labelmaker",
        description="Print labels on a USB Brother P-touch.")
    parser.add_argument(
        "text", nargs="*",
        help="text to start with, so the window opens ready to print")
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])

    # Without this the process is called __main__.py, because that is what
    # `python3 -m labelmaker` runs, and GTK derives WM_CLASS from it. The
    # window then matches no .desktop file, so the panel treats it as a
    # separate unpinnable entry rather than the launcher's own window.
    GLib.set_prgname("labelmaker")
    GLib.set_application_name("Label Maker")

    from .ui import LabelApp
    # GTK gets an empty argv: our arguments are already consumed.
    return LabelApp(initial_text=" ".join(args.text)).run([])


if __name__ == "__main__":
    raise SystemExit(main())
