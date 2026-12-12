"""Entry point: ``python3 -m labelmaker`` or the ``labelmaker`` command."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="labelmaker",
        description="Print labels on a USB Brother P-touch.")
    parser.add_argument(
        "text", nargs="*",
        help="text to start with, so the window opens ready to print")
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])

    from .ui import LabelApp
    # GTK gets an empty argv: our arguments are already consumed.
    return LabelApp(initial_text=" ".join(args.text)).run([])


if __name__ == "__main__":
    raise SystemExit(main())
