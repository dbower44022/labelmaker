"""GTK3 interface for the P-touch label printer.

GTK3 rather than GTK4 deliberately: this runs on Cinnamon with the Mint-Y
theme, which styles GTK3 natively. A GTK4 app would need libadwaita and
would look foreign on this desktop.
"""

from __future__ import annotations

import io

import gi

# Pin every namespace: importing Gdk unpinned picks the newest installed
# (4.0 here), which then collides with Gtk 3.0's own Gdk dependency.
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import config, printing, tape  # noqa: E402
from .render import LabelSpec, RenderError, render  # noqa: E402

RENDER_DEBOUNCE_MS = 120
USB_POLL_MS = 2000
PREVIEW_HEIGHT = 150
PREVIEW_MAX_SCALE = 2.0


def _pixbuf_from_pil(image) -> GdkPixbuf.Pixbuf:
    """Hand a Pillow image to GdkPixbuf, via PNG bytes in memory."""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "PNG")
    stream = Gio.MemoryInputStream.new_from_bytes(
        GLib.Bytes.new(buffer.getvalue()))
    return GdkPixbuf.Pixbuf.new_from_stream(stream, None)


class LabelWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, initial_text: str = ""):
        super().__init__(application=app, title="Label Maker")
        self.set_default_size(620, 560)
        self.set_icon_name("printer")

        self.settings = config.load()
        self._render_timer = 0
        self._preview = None          # GdkPixbuf of the current label
        self._rendered = None         # RenderedLabel, or None if invalid
        self._queue = None

        self._build_header()
        self._build_body()
        self._load_settings_into_widgets()
        if initial_text:
            self.text_view.get_buffer().set_text(initial_text)

        self.connect("destroy", self._on_destroy)
        GLib.timeout_add(USB_POLL_MS, self._poll_usb)
        self._refresh_queue()
        self._render_now()

    # ---------------------------------------------------------------- layout

    def _build_header(self) -> None:
        header = Gtk.HeaderBar(show_close_button=True, title="Label Maker")
        self.print_button = Gtk.Button(label="Print")
        self.print_button.get_style_context().add_class("suggested-action")
        self.print_button.set_tooltip_text("Print this label  (Ctrl+Enter)")
        self.print_button.connect("clicked", lambda _b: self.do_print())
        header.pack_end(self.print_button)

        self.printer_label = Gtk.Label()
        self.printer_label.get_style_context().add_class("dim-label")
        header.pack_start(self.printer_label)
        self.set_titlebar(header)

    def _build_body(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin=14)
        self.add(box)

        # --- text entry
        frame = Gtk.Frame(label="Label text")
        scroller = Gtk.ScrolledWindow(min_content_height=72, margin=6)
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.text_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                      accepts_tab=False)
        self.text_view.set_tooltip_text(
            "Press Enter for a second line; Ctrl+Enter prints")
        self.text_view.get_buffer().connect("changed",
                                            lambda _b: self._schedule_render())
        scroller.add(self.text_view)
        frame.add(scroller)
        box.pack_start(frame, False, False, 0)

        # --- preview
        preview_frame = Gtk.Frame(label="Preview")
        self.preview_area = Gtk.DrawingArea(height_request=PREVIEW_HEIGHT,
                                            margin=6)
        self.preview_area.connect("draw", self._on_draw_preview)
        preview_frame.add(self.preview_area)
        box.pack_start(preview_frame, True, True, 0)

        # --- controls
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        box.pack_start(grid, False, False, 0)
        row = 0

        self.width_combo = Gtk.ComboBoxText()
        for width in tape.WIDTHS:
            self.width_combo.append(str(width), f"{width} mm")
        self.width_combo.set_tooltip_text(
            "Width of the TZe cassette loaded in the printer")
        self.width_combo.connect("changed", lambda _w: self._schedule_render())
        row = self._add_row(grid, row, "Tape width", self.width_combo)

        self.font_button = Gtk.FontButton()
        self.font_button.set_show_size(False)
        self.font_button.set_use_font(True)
        self.font_button.connect("font-set", lambda _b: self._schedule_render())
        row = self._add_row(grid, row, "Font", self.font_button)

        size_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.fit_check = Gtk.CheckButton(label="Fit to tape")
        self.fit_check.set_tooltip_text(
            "Pick the largest size that fills the tape height")
        self.fit_check.connect("toggled", self._on_fit_toggled)
        self.size_spin = Gtk.SpinButton.new_with_range(6, 400, 1)
        self.size_spin.connect("value-changed",
                               lambda _s: self._schedule_render())
        size_box.pack_start(self.fit_check, False, False, 0)
        size_box.pack_start(self.size_spin, False, False, 0)
        row = self._add_row(grid, row, "Font size", size_box)

        self.copies_spin = Gtk.SpinButton.new_with_range(1, 99, 1)
        row = self._add_row(grid, row, "Copies", self.copies_spin)

        self.margin_spin = Gtk.SpinButton.new_with_range(0, 7, 1)
        self.margin_spin.set_tooltip_text(
            "Extra blank tape before and after the label")
        row = self._add_row(grid, row, "Extra margin (mm)", self.margin_spin)

        options = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.cut_check = Gtk.CheckButton(label="Cut after printing")
        self.mirror_check = Gtk.CheckButton(label="Mirror")
        self.mirror_check.set_tooltip_text(
            "For clear tape applied to the inside of glass")
        options.pack_start(self.cut_check, False, False, 0)
        options.pack_start(self.mirror_check, False, False, 0)
        row = self._add_row(grid, row, "Options", options)

        # --- status line
        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_icon = Gtk.Image()
        self.status_label = Gtk.Label(xalign=0.0, wrap=True)
        status.pack_start(self.status_icon, False, False, 0)
        status.pack_start(self.status_label, True, True, 0)
        box.pack_start(status, False, False, 0)

    @staticmethod
    def _add_row(grid: Gtk.Grid, row: int, text: str, widget: Gtk.Widget) -> int:
        label = Gtk.Label(label=text, xalign=1.0)
        label.get_style_context().add_class("dim-label")
        grid.attach(label, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)
        return row + 1

    # -------------------------------------------------------------- settings

    def _load_settings_into_widgets(self) -> None:
        s = self.settings
        self.width_combo.set_active_id(str(s["width_mm"]))
        if self.width_combo.get_active_id() is None:
            self.width_combo.set_active_id("12")

        desc = Pango.FontDescription()
        desc.set_family(s["font_family"])
        desc.set_weight(Pango.Weight.BOLD if s["bold"] else Pango.Weight.NORMAL)
        self.font_button.set_font_desc(desc)

        self.fit_check.set_active(s["fit_to_tape"])
        self.size_spin.set_value(s["font_size"])
        self.size_spin.set_sensitive(not s["fit_to_tape"])
        self.copies_spin.set_value(s["copies"])
        self.margin_spin.set_value(s["extra_margin_mm"])
        self.cut_check.set_active(s["auto_cut"])
        self.mirror_check.set_active(s["mirror"])

    def _collect_settings(self) -> dict:
        desc = self.font_button.get_font_desc()
        return {
            "width_mm": int(self.width_combo.get_active_id() or 12),
            "font_family": desc.get_family() or "DejaVu Sans",
            "bold": desc.get_weight() >= Pango.Weight.BOLD,
            "fit_to_tape": self.fit_check.get_active(),
            "font_size": int(self.size_spin.get_value()),
            "copies": int(self.copies_spin.get_value()),
            "mirror": self.mirror_check.get_active(),
            "auto_cut": self.cut_check.get_active(),
            "extra_margin_mm": int(self.margin_spin.get_value()),
        }

    def _on_destroy(self, _widget) -> None:
        config.save(self._collect_settings())

    def _on_fit_toggled(self, check: Gtk.CheckButton) -> None:
        self.size_spin.set_sensitive(not check.get_active())
        self._schedule_render()

    # ------------------------------------------------------------- rendering

    def _current_text(self) -> str:
        buffer = self.text_view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(),
                               buffer.get_end_iter(), False)

    def _schedule_render(self) -> None:
        if self._render_timer:
            GLib.source_remove(self._render_timer)
        self._render_timer = GLib.timeout_add(
            RENDER_DEBOUNCE_MS, self._render_now)

    def _render_now(self) -> bool:
        self._render_timer = 0
        s = self._collect_settings()
        text = self._current_text()

        if not text.strip():
            self._rendered = self._preview = None
            self.print_button.set_sensitive(False)
            self._set_status("dialog-information-symbolic",
                             "Type something to print.")
            self.preview_area.queue_draw()
            return False

        try:
            self._rendered = render(LabelSpec(
                text=text,
                width_mm=s["width_mm"],
                font_family=s["font_family"],
                bold=s["bold"],
                font_size=None if s["fit_to_tape"] else s["font_size"],
                margin_px=20,
            ))
        except (RenderError, ValueError) as exc:
            self._rendered = self._preview = None
            self.print_button.set_sensitive(False)
            self._set_status("dialog-error-symbolic", str(exc))
            self.preview_area.queue_draw()
            return False

        self._preview = _pixbuf_from_pil(self._rendered.image)
        self.print_button.set_sensitive(True)
        self._describe_label()
        self.preview_area.queue_draw()
        return False

    def _describe_label(self) -> None:
        r = self._rendered
        summary = (f"{r.length_mm:.0f} mm long on {r.spec.width_mm} mm tape, "
                   f"{r.font_size} px type")
        if r.shrunk_to_fit:
            self._set_status(
                "dialog-warning-symbolic",
                f"{summary} - text was shrunk to fit the "
                f"{tape.px_to_mm(tape.max_length_px()):.0f} mm maximum "
                f"label length.")
        else:
            self._set_status("object-select-symbolic", summary)

    def _set_status(self, icon_name: str, message: str) -> None:
        self.status_icon.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        self.status_label.set_text(message)

    def _on_draw_preview(self, area: Gtk.DrawingArea, cr) -> None:
        alloc = area.get_allocation()
        style = area.get_style_context()
        Gtk.render_background(style, cr, 0, 0, alloc.width, alloc.height)

        if self._preview is None:
            return

        pw, ph = self._preview.get_width(), self._preview.get_height()
        scale = min(alloc.width / pw, alloc.height / ph, PREVIEW_MAX_SCALE)
        w, h = pw * scale, ph * scale
        x, y = (alloc.width - w) / 2, (alloc.height - h) / 2

        # the tape itself, running the full width to suggest a continuous roll
        cr.set_source_rgb(0.98, 0.98, 0.96)
        cr.rectangle(0, y, alloc.width, h)
        cr.fill()

        cr.save()
        cr.translate(x, y)
        cr.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(cr, self._preview, 0, 0)
        cr.paint()
        cr.restore()

        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.set_line_width(1)
        cr.rectangle(x + 0.5, y + 0.5, w - 1, h - 1)
        cr.stroke()

    # -------------------------------------------------------------- printing

    def _refresh_queue(self) -> None:
        try:
            self._queue = printing.default_queue()
            self.printer_label.set_text(
                f"{self._queue.name} - {self._queue.describe_state()}")
        except printing.PrintError as exc:
            self._queue = None
            self.printer_label.set_text("no printer")
            self._set_status("dialog-error-symbolic", str(exc))

    def _poll_usb(self) -> bool:
        if not printing.usb_connected():
            self.printer_label.set_text("printer off")
        elif self._queue is not None:
            self.printer_label.set_text(
                f"{self._queue.name} - {self._queue.describe_state()}")
        return True  # keep polling

    def do_print(self) -> None:
        if self._rendered is None:
            return
        s = self._collect_settings()
        options = printing.PrintOptions(
            copies=s["copies"],
            mirror=s["mirror"],
            auto_cut=s["auto_cut"],
            extra_margin_mm=s["extra_margin_mm"],
        )
        try:
            job = printing.send(self._rendered, options, queue=self._queue)
        except printing.PrintError as exc:
            self._set_status("dialog-error-symbolic", str(exc))
            return
        copies = s["copies"]
        self._set_status(
            "object-select-symbolic",
            f"Sent to {self._queue.name if self._queue else 'printer'} "
            f"as job {job}"
            f"{f' ({copies} copies)' if copies > 1 else ''}.")
        config.save(s)


class LabelApp(Gtk.Application):
    def __init__(self, initial_text: str = ""):
        super().__init__(application_id="org.dougbower.LabelMaker",
                         flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.window = None
        self.initial_text = initial_text

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        for name, callback, accels in (
            ("print", lambda *_: self.window and self.window.do_print(),
             ["<Primary>Return"]),
            ("quit", lambda *_: self.quit(), ["<Primary>q"]),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)
            self.set_accels_for_action(f"app.{name}", accels)

    def do_activate(self) -> None:
        if self.window is None:
            self.window = LabelWindow(self, self.initial_text)
        self.window.show_all()
        self.window.present()
