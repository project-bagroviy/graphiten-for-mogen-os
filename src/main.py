#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only

import os
import re
import shutil
import sys
import time

from functools import partial

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango, PangoCairo

import info
import installer
from settings import (
    ANIMATION_MAX,
    ANIMATION_MIN,
    DEFAULTS,
    FONT_MAX,
    FONT_MIN,
    SETTING_DETACH_SETTINGS_WINDOW,
    SETTING_EDITOR_MARGINS,
    SETTING_EDITOR_WIDTH,
    SETTING_FONT_FAMILY,
    SETTING_FONT_SIZE,
    SETTING_HIGHLIGHT_CURRENT_LINE,
    SETTING_SIDEBAR_ANIMATION_DURATION,
    SETTING_SIDEBAR_COLLAPSED,
    SETTING_SIDEBAR_POSITION,
    SETTING_SIDEBAR_WIDTH,
    SETTING_SHOW_TOOLBAR,
    SETTING_THEME,
    SETTING_TOOLBAR_SIZE,
    Settings,
    choices_for,
    field_name,
    list_fonts,
    spec_for,
)
from themes import ThemeManager, line_highlight_rgba


APP_CLASS_WINDOW = "app-window"
APP_CLASS_SIDEBAR = "app-sidebar"
APP_CLASS_EDITOR = "app-editor"
APP_CLASS_IDLE = "app-idle"
APP_CLASS_FULLSCREEN = "is-fullscreen"
APP_CLASS_FULLSCREEN_EXIT = "fullscreen-exit"
ICON_FULLSCREEN = "view-fullscreen-symbolic"
ICON_FULLSCREEN_RESTORE = "view-restore-symbolic"
APP_CLASS_PREFS_WINDOW = "prefs-window"
APP_CLASS_REFERENCE = "app-reference"
APP_CLASS_MONO = "app-mono"
APP_CLASS_DIALOG_CONTENT = "dialog-content"
APP_CLASS_DIALOG_ENTRY = "dialog-entry"
APP_CLASS_DIALOG_FIXED = "dialog-fixed"
APP_CLASS_DIALOG_ANIMATED = "dialog-animated"
APP_CLASS_DIALOG_SAVE = "dialog-save-button"
APP_CLASS_MAIN_HEADER = "app-main-header"
APP_CLASS_INFO_COPY = "info-copy-button"

SIDEBAR_TITLE = "Мои заметки"


EDITOR_WIDTH_FRACTIONS = {"narrow": 0.5, "medium": 0.7, "wide": 1.0}


def editor_column_margins(width, preset, margins):
    if width <= 0:
        return 0
    fraction = EDITOR_WIDTH_FRACTIONS.get(preset, 1.0)
    filler = info.EDITOR_MARGIN_INNER if margins else 0
    span = max(0, width - 2 * filler)
    return max(0, int(round((1.0 - fraction) / 2.0 * span)))


TEXT_VIEWER_EXTS = (
    ".md", ".txt", ".sh", ".py", ".js", ".ts", ".rs", ".c", ".cpp", ".h",
    ".hpp", ".json", ".xml", ".html", ".css", ".toml", ".yaml", ".yml",
)
MONOSPACE_EXTS = (
    ".sh", ".py", ".js", ".ts", ".rs", ".c", ".cpp", ".h", ".hpp",
    ".json", ".toml", ".yaml", ".yml",
)


def _ellipsize(line, limit):
    if len(line) <= limit:
        return line
    cut = line[: limit - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + "…"


def derive_title(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            line = re.sub(r"^#{1,6}\s*", "", line).strip()
            return _ellipsize(line, info.MAX_TITLE) or "Без названия"
    return "Без названия"


def derive_snippet(text: str) -> str:
    seen = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        seen += 1
        if seen >= 2:
            return _ellipsize(line, info.MAX_SNIPPET)
    return ""


class Note(GObject.Object):
    __gtype_name__ = "GraphitenNote"

    filename = GObject.Property(type=str, default="")
    title = GObject.Property(type=str, default="Без названия")
    snippet = GObject.Property(type=str, default="")
    modified = GObject.Property(type=bool, default=False)
    text = GObject.Property(type=str, default="")

    def __init__(self, filename="", text=""):
        super().__init__()
        self.filename = filename
        self.text = text
        self.title = derive_title(text)
        self.snippet = derive_snippet(text)


class EditorPane(Gtk.Box):

    def __init__(self, on_width=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._on_width = on_width
        self._adjusting = False
        self._last_width = -1

    def track_scrolled(self, scrolled):
        if self._on_width is not None and scrolled is not None:
            scrolled.get_hadjustment().connect(
                "notify::page-size", self._page_size_changed
            )

    def _page_size_changed(self, adjustment, _pspec):
        width = int(round(adjustment.get_page_size()))
        if self._adjusting or width == self._last_width or width <= 0:
            return
        self._last_width = width
        self._adjusting = True
        try:
            self._on_width(width)
        finally:
            self._adjusting = False


class SidebarSplit:

    def __init__(self, animation_duration=300):
        self.widget = Adw.NavigationSplitView()
        self._sidebar_page = None
        self._content_page = None
        self._clip = None
        self._content = None
        self._sidebar_width = info.SIDEBAR_WIDTH_DEFAULT
        self._full_width = float(info.SIDEBAR_WIDTH_DEFAULT)
        self._window_width = 0
        self._position = "left"
        self._duration = (
            max(0, int(animation_duration)) * info.ANIM_DURATION_FACTOR
        )
        self._animating = False
        self._anim_source = 0
        self._tick_handle = 0
        self._timer_source = 0
        self._tick_frames = 0
        self._want_revealed = True
        self._anim_from = 0.0
        self._anim_to = 0.0
        self._anim_t0 = 0
        self._anim_current = 0.0


    def set_sidebar_widget(self, widget):
        clip = Gtk.ScrolledWindow()
        clip.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
        clip.set_propagate_natural_width(False)
        clip.set_child(widget)
        widget.set_halign(Gtk.Align.START)
        widget.set_size_request(int(self._sidebar_width), -1)
        self._clip = clip
        self._content = widget
        self._sidebar_page = Adw.NavigationPage(child=clip, title="Заметки")
        self.widget.props.sidebar = self._sidebar_page
        self._apply_state(animate=False)

    def set_content_widget(self, widget):
        self._content_page = Adw.NavigationPage(child=widget, title="Редактор")
        self.widget.props.content = self._content_page
        self._apply_state(animate=False)


    def set_sidebar_position(self, position):
        self._position = "right" if position == "right" else "left"
        right = self._position == "right"
        self.widget.props.sidebar_position = (
            Gtk.PackType.END if right else Gtk.PackType.START
        )
        if self._content is not None:
            self._content.set_halign(Gtk.Align.END if right else Gtk.Align.START)

    def editor_width_for(self, window_width, sidebar_width, collapsed):
        if collapsed:
            return max(0, window_width)
        return max(0, window_width - sidebar_width)

    def actual_editor_width(self):
        widget = self._content_page.get_child() if self._content_page else None
        if widget is not None and widget.get_width() > 0 and widget.get_mapped():
            return widget.get_width()
        return 0

    def set_sidebar_width(self, width):
        self._sidebar_width = max(0, int(width))
        self._apply_state(animate=False)

    def full_width(self):
        width = self.widget.get_width()
        if width <= 0:
            width = self._window_width
        if width <= 0:
            return float(self._sidebar_width)
        return float(
            max(0, min(self._sidebar_width, width - info.EDITOR_MIN_WIDTH))
        )

    def set_window_width(self, width):
        width = max(0, int(width))
        if width == self._window_width:
            return
        self._window_width = width
        if not self._animating:
            self._apply_state(animate=False)


    def set_reveal(self, revealed, animate=True):
        if self._sidebar_page is None:
            return
        revealed = bool(revealed)
        if not animate or self._duration <= 0:
            self._want_revealed = revealed
            self._stop_animation()
            self._apply_state(animate=False)
            return
        current = self.get_reveal()
        if self._animating and current == revealed:
            return
        if not self._animating and current == revealed:
            self._want_revealed = revealed
            return
        self._want_revealed = revealed
        target = self._full_width_value() if revealed else 0.0
        start = self._current_display_width()
        if abs(target - start) < 0.5:
            self._stop_animation()
            self._apply_state(animate=False)
            return
        self._start_animation(start, target)

    def get_reveal(self):
        if self._sidebar_page is None:
            return False
        return self._want_revealed

    def set_reveal_duration(self, duration):
        self._duration = (
            max(0, int(duration)) * info.ANIM_DURATION_FACTOR
        )


    def _full_width_value(self):
        self._full_width = self.full_width()
        return self._full_width

    def _current_display_width(self):
        if self._animating:
            return self._anim_current
        clip = self._clip
        if clip is not None and clip.get_width() > 0:
            return float(clip.get_width())
        return max(0.0, float(self.widget.props.max_sidebar_width))

    def _apply_state(self, animate=False):
        self.widget.props.min_sidebar_width = 0
        self.widget.props.sidebar_width_fraction = 1.0
        full = self._full_width_value()
        if self._content is not None and self._content.get_width() != int(full):
            self._content.set_size_request(int(full), -1)
        visible = full if self._want_revealed else 0.0
        if self._animating:
            if not animate:
                start = self._current_display_width()
                if abs(visible - start) < 0.5:
                    self._stop_animation()
                    self._set_final_width(visible)
                else:
                    self._start_animation(start, visible)
                return
        self._set_display_width(visible)

    def _set_display_width(self, width):
        width = max(0.0, float(width))
        if abs(width - self._anim_current) >= 0.01:
            self._anim_current = width
            self.widget.props.max_sidebar_width = self._anim_current
        self._relayout_now()

    def _set_final_width(self, width):
        self._anim_current = max(0.0, float(width))
        self.widget.props.max_sidebar_width = self._anim_current
        self._relayout_now()

    def _relayout_now(self):
        if self.widget.get_root() is None or self.widget.get_width() <= 0:
            return
        self.widget.queue_resize()
        self.widget.allocate(
            self.widget.get_width(), self.widget.get_height(), -1, None
        )

    def _start_animation(self, from_width, to_width):
        self._stop_animation()
        self._animating = True
        self._anim_from = float(from_width)
        self._anim_to = float(to_width)
        self._anim_current = float(from_width)
        self._anim_t0 = GLib.get_monotonic_time()
        self._tick_frames = 0
        self._set_display_width(self._anim_from)
        self._timer_source = GLib.timeout_add(
            info.ANIM_FRAME_MS, self._anim_step
        )
        self._anim_source = self._timer_source
        # The periodic timer always drives frames (broadway/headless has no frame clock, the tick callback never fires); the tick coexists harmlessly.
        self._tick_handle = self.widget.add_tick_callback(self._anim_tick)

    @staticmethod
    def _ease(x):
        return x * x * (3.0 - 2.0 * x)

    def _anim_tick(self, widget, frame_clock):
        if not self._animating:
            return False
        self._tick_frames += 1
        self._anim_frame()
        return self._animating

    def _anim_frame(self):
        if self.widget is None or self.widget.get_root() is None:
            self._stop_animation()
            return False
        elapsed_ms = (GLib.get_monotonic_time() - self._anim_t0) / 1000.0
        u = min(1.0, max(0.0, elapsed_ms / max(1.0, float(self._duration))))
        if u >= 1.0:
            self._stop_animation()
            self._set_final_width(self._anim_to)
            # Adw.NavigationSplitView animates its own final allocate via AdwTimedAnimation; without a frame clock it can land after our last frame and leave clip=1. A final relayout pass at the target width pins it to 0/full.
            self._final_relayout()
            GLib.idle_add(self._final_relayout_idle)
            return False
        width = self._anim_from + (self._anim_to - self._anim_from) * self._ease(u)
        self._set_display_width(width)
        return True

    def _final_relayout(self):
        if self.widget is not None and self.widget.get_root() is not None \
                and self.widget.get_width() > 0:
            self.widget.queue_resize()
            self.widget.allocate(
                self.widget.get_width(), self.widget.get_height(), -1, None
            )

    def _final_relayout_idle(self):
        self._final_relayout()
        return GLib.SOURCE_REMOVE

    def _anim_step(self):
        if not self._animating:
            self._timer_source = 0
            return GLib.SOURCE_REMOVE
        if not self._anim_frame():
            self._timer_source = 0
            self._anim_source = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _stop_animation(self):
        if self._tick_handle:
            if self.widget.get_root() is not None:
                self.widget.remove_tick_callback(self._tick_handle)
            self._tick_handle = 0
        if self._timer_source:
            GLib.source_remove(self._timer_source)
            self._timer_source = 0
        self._anim_source = 0
        self._animating = False

    def stop_animation(self):
        self._stop_animation()


    def invalidate_floor(self):
        if self.widget.get_width() > 0:
            self._window_width = self.widget.get_width()
        self._apply_state(animate=False)


class NoteRow(Gtk.Box):

    def __init__(self, on_menu):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._on_menu = on_menu
        self.set_margin_top(6)
        self.set_margin_bottom(6)
        self.set_margin_start(8)
        self.set_margin_end(4)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        self.title_label = Gtk.Label(
            xalign=0,
            ellipsize=Pango.EllipsizeMode.END,
            max_width_chars=info.MAX_TITLE,
            css_classes=["note-title"],
        )
        self.snippet_label = Gtk.Label(
            xalign=0,
            ellipsize=Pango.EllipsizeMode.END,
            css_classes=["note-snippet", "dim-label"],
        )
        text_box.append(self.title_label)
        text_box.append(self.snippet_label)

        self.menu_button = Gtk.Button(
            icon_name="view-more-symbolic",
            tooltip_text="Действия с заметкой",
            valign=Gtk.Align.CENTER,
            css_classes=["flat"],
        )
        self.menu_button.connect("clicked", self._menu_clicked)

        self.append(text_box)
        self.append(self.menu_button)
        self.note = None
        self._handlers = []

    def _menu_clicked(self, button):
        note = self.note
        if note is not None:
            self._on_menu(button, note)

    def bind(self, note):
        self.unbind()
        self.note = note
        self._sync_title()
        self._sync_snippet()
        self._handlers = [
            note.connect("notify::title", self._on_title),
            note.connect("notify::snippet", self._on_snippet),
        ]

    def unbind(self):
        if self.note is not None:
            for handler_id in self._handlers:
                try:
                    self.note.disconnect(handler_id)
                except (ValueError, ImportError):
                    pass
        self._handlers = []
        self.note = None

    def _on_title(self, note, _pspec):
        self._sync_title()

    def _on_snippet(self, note, _pspec):
        self._sync_snippet()

    def _sync_title(self):
        if self.note is not None:
            self.title_label.set_text(self.note.title)

    def _sync_snippet(self):
        if self.note is None:
            return
        self.snippet_label.set_text(self.note.snippet)
        self.snippet_label.set_visible(bool(self.note.snippet))


class NotesApplication(Adw.Application):
    def __init__(self):
        # Keep single-instance off for folder launches: a second launch while the first instance is alive becomes a remote and exits 0 without showing a window.
        unique = os.environ.get("GRAPHITEN_UNIQUE", "1") == "1"
        flags = (
            Gio.ApplicationFlags.DEFAULT_FLAGS
            if unique
            else Gio.ApplicationFlags.NON_UNIQUE
        )
        flags |= Gio.ApplicationFlags.HANDLES_OPEN
        super().__init__(application_id=info.APP_ID, flags=flags)
        self.settings = Settings()
        self.themes = ThemeManager()

        self.window = None
        self.prefs_window = None
        self.prefs_fullscreen_button = None
        self.notes = Gio.ListStore.new(Note)
        self.current = None
        self.loading = False
        self.last_edit = time.monotonic()
        self._load_warnings = []
        self._load_error = None

        self.buffer = None
        self.text_view = None
        self.editor_box = None
        self.status_label = None
        self.stack = None
        self.selection = None
        self.sidebar_stack = None
        self.sidebar_toolbar = None
        self.content_area = None
        self.sidebar_paned = None
        self.header = None
        self.delete_button = None
        self.fullscreen_button = None
        self.fullscreen_exit_button = None
        self.title_label = None
        self.collapse_button = None
        self.toast_overlay = None
        self.font_dropdown = None
        self.font_list = []
        self.install_switch = None
        self._install_guard = False

        self.note_menu = None
        self._menu_note = None
        self.rename_dialog = None
        self.info_dialog = None

        self._opened_from_cli = False
        self._shutting_down = False
        self._force_close = False
        self._save_error_dialog = None
        self._syncing_selection = False
        self._autosave_error_shown = False
        self._settings_source = 0
        self._store_handler = 0
        self._open_idle_source = 0
        self._width_resync_source = 0
        self._loading_notes = False
        self._autosave_source = 0
        self._backup_source = 0
        self._backup_started = False
        self.viewer_dialog = None
        self.viewer_title_label = None
        self.viewer_text_view = None
        self._viewer_request = None

        self.line_tag = None
        self._hl_active = False
        self._hl_start_line = -1
        self._editor_margin = -1

        self.print_pages = []
        self.print_text = None
        self.print_text_bytes = b""
        self.print_line_ranges = []
        self.print_font = None
        self.print_width = 0
        self.print_line_height = 16

        self.create_action("new-note", self.on_new_note, ["<primary>n"])
        self.create_action("delete-note", self.on_delete_note)
        self.create_action("quit", self.on_quit, ["<primary>q"])
        self.create_action("preferences", self.on_preferences, ["<primary>comma"])
        self.create_action("export-pdf", self.on_export_pdf, ["<primary>p"])
        self.create_action(
            "save-note", self.on_save_note, ["<primary>s"]
        )
        self.create_action("open-file", self.on_open_file, ["<primary>o"])
        self.create_action("open-notes-dir", self.on_open_notes_dir)
        self.create_action("fullscreen", self.on_toggle_fullscreen, ["F11"])
        self.create_action("toggle-sidebar", self.on_toggle_sidebar, ["F9"])
        self.create_action(
            "zoom-in", self.on_zoom_in, ["<primary>plus", "<primary>equal"]
        )
        self.create_action("zoom-out", self.on_zoom_out, ["<primary>minus"])
        self.create_action("zoom-reset", self.on_zoom_reset, ["<primary>0"])

        self.install_action = Gio.SimpleAction.new_stateful(
            "install-state", None, GLib.Variant.new_boolean(installer.is_installed())
        )
        self.install_action.connect("activate", self.on_install_toggled)
        self.add_action(self.install_action)
        self.connect("open", self._on_open_signal)


    def create_action(self, name, callback, shortcuts=None):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)
        if shortcuts:
            self.set_accels_for_action(f"app.{name}", shortcuts)

    def _unique_note_filename(self, base):
        taken = {
            self.notes.get_item(i).filename
            for i in range(self.notes.get_n_items())
        }
        root, ext = os.path.splitext(base)
        candidate = base
        suffix = 2
        while candidate in taken or os.path.exists(
            os.path.join(info.notes_dir(), candidate)
        ):
            candidate = f"{root}-{suffix}{ext}"
            suffix += 1
        return candidate

    def on_new_note(self, action, param):
        self._ensure_window()
        if self.window is None:
            return
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        stamp = time.strftime("%Y%m%d-%H%M%S")
        note = Note(self._unique_note_filename(f"zametka-{stamp}.md"), "")
        self.notes.insert(0, note)
        ok, error = self.save_note(note)
        if not ok:
            note.modified = True
            self.toast(f"Не удалось создать файл заметки: {error or 'ошибка записи'}")
        self._open_note(0)
        self.text_view.grab_focus()

    def on_save_note(self, action, param):
        note = self.current
        if note is None:
            self.toast("Нет открытой заметки")
            return
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        dialog = Gtk.FileDialog(title="Сохранить заметку как файл")
        documents = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DOCUMENTS
        ) or os.path.expanduser("~")
        suggested = os.path.join(
            documents, f"{self._safe_export_name(note.title)}.md"
        )
        dialog.set_initial_name(os.path.basename(suggested))
        dialog.set_initial_folder(Gio.File.new_for_path(documents))

        dialog.save(self.window, None, partial(self._on_save_as_ready, note=note))

    def _on_save_as_ready(self, dialog, result, note):
        try:
            target = dialog.save_finish(result)
        except GLib.Error:
            return
        if target is None:
            return
        path = target.get_path()
        if path is None:
            self.toast("Не удалось сохранить: нельзя определить путь файла")
            return
        ok, error = self._write_file(path, note.text)
        if not ok:
            self.toast(f"Не удалось сохранить: {error or 'ошибка записи'}")
            return
        self.update_status()
        self.toast(f"Сохранено: {os.path.basename(path)}")

    def on_delete_note(self, action, param):
        self._ensure_window()
        if self.window is None:
            return
        if self.current is not None:
            self.delete_note(self.current)

    def delete_note(self, note):
        was_current = note is self.current
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        position = self.find_note(note)
        path = os.path.join(info.notes_dir(), note.filename)
        duplicate = any(
            other is not note and other.filename == note.filename
            for other in self.notes
        )
        if not duplicate:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                print(f"Не удалось удалить {path}: {exc}", file=sys.stderr)
                self.toast(f"Не удалось удалить заметку: {exc.strerror or exc}")
                return
        self._syncing_selection = True
        try:
            if position is not None:
                self.notes.remove(position)
            if not was_current:
                if self.current is not None:
                    current_position = self.find_note(self.current)
                    if current_position is not None:
                        self.selection.unselect_all()
                        self.selection.select_item(current_position, True)
                return
            self.current = None
        finally:
            self._syncing_selection = False
        count = self.notes.get_n_items()
        if count > 0:
            target = position if position is not None else 0
            target = max(0, min(target, count - 1))
            self._open_note(target)
        else:
            self.switch_to(None)


    def zoom_by(self, delta):
        size = max(FONT_MIN, min(FONT_MAX, int(self.settings.font_size) + delta))
        if size != self.settings.font_size:
            self.set_setting(SETTING_FONT_SIZE, size)
        self.toast(f"Масштаб: {size} pt")

    def on_zoom_in(self, action, param):
        self.zoom_by(1)

    def on_zoom_out(self, action, param):
        self.zoom_by(-1)

    def on_zoom_reset(self, action, param):
        self.set_setting(SETTING_FONT_SIZE, DEFAULTS["font_size"])
        self.toast(f"Масштаб: {DEFAULTS['font_size']} pt")

    def on_text_scroll(self, controller, dx, dy):
        if dy == 0:
            return False
        state = controller.get_current_event_state()
        if state & Gdk.ModifierType.CONTROL_MASK:
            self.zoom_by(-1 if dy > 0 else 1)
            return True
        return False


    def on_install_toggled(self, action, param):
        current = action.get_state().get_boolean()
        if current:
            ok, message = installer.uninstall()
        else:
            ok, message = installer.install()
        if ok:
            action.set_state(GLib.Variant.new_boolean(not current))
            self._sync_install_switch(not current)
            self.toast(message)
        else:
            self._sync_install_switch(current)
            self.toast(f"Ошибка: {message}")

    def _sync_install_switch(self, active):
        if self.install_switch is None:
            return
        self._install_guard = True
        try:
            self.install_switch.set_active(bool(active))
        finally:
            self._install_guard = False

    def toggle_fullscreen(self):
        if self.window is None:
            return
        if self.window.is_fullscreen():
            self.window.unfullscreen()
        else:
            self.window.fullscreen()
        self._update_fullscreen_exit_button()

    def on_toggle_fullscreen(self, action, param):
        self.toggle_fullscreen()

    def on_open_file(self, action, param):
        dialog = Gtk.FileDialog(title="Открыть файл")
        dialog.set_initial_folder(Gio.File.new_for_path(info.notes_dir()))

        dialog.open(self.window, None, self._on_open_file_chosen)

    def _on_open_file_chosen(self, dialog, result):
        try:
            chosen = dialog.open_finish(result)
        except GLib.Error:
            return
        if chosen is not None:
            self.open_file_in_viewer(chosen)

    def do_open(self, files, n_files, hint):
        files = list(files)[:n_files]
        if self.window is None:
            self.build_window()
        self._opened_from_cli = True
        self._apply_window_state()
        self._open_files(files)
        return True

    def _on_open_signal(self, _app, files, n_files, _hint):
        if not self.get_is_remote():
            return
        files = list(files)[:n_files]
        if self.window is None:
            self.build_window()
            self._opened_from_cli = True
            self._apply_window_state()
        self._open_files(files)

    def _open_files(self, files):
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        if self.window is not None and not self.window.get_visible():
            self.window.present()
        for file in files:
            self.open_file_in_viewer(file)

    def on_preferences(self, action, param):
        if self.prefs_window is None:
            self.build_preferences_window()
        if self.prefs_window is not None:
            self.prefs_window.present()

    def on_export_pdf(self, action, param):
        note = self.current
        if note is None:
            self.toast("Нет открытой заметки")
            return
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        self.print_pages = []
        self.print_text = None
        operation = Gtk.PrintOperation.new()
        operation.set_job_name(note.title)
        documents = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DOCUMENTS
        )
        directory = documents if documents else os.path.expanduser("~")
        operation.set_export_filename(
            os.path.join(directory, f"{self._safe_export_name(note.title)}.pdf")
        )
        operation.connect("begin-print", self.on_begin_print, note)
        operation.connect("draw-page", self.on_draw_page, note)
        result = operation.run(
            Gtk.PrintOperationAction.EXPORT, self.window
        )
        if result == Gtk.PrintOperationResult.APPLY:
            self.toast("Заметка экспортирована в PDF")
        elif result == Gtk.PrintOperationResult.ERROR:
            self.toast("Не удалось экспортировать в PDF")

    def _debug(self, message):
        if os.environ.get("GRAPHITEN_DEBUG"):
            print(message, file=sys.stderr)

    def _show_load_warnings(self):
        if self._load_error:
            self.toast(f"Не удалось прочитать папку заметок: {self._load_error}")
            self._load_error = None
        if not self._load_warnings:
            return
        count = len(self._load_warnings)
        names = ", ".join(self._load_warnings[:2])
        suffix = f" и ещё {count - 2}" if count > 2 else ""
        self.toast(
            f"Повреждённая кодировка: {names}{suffix} — текст показан с заменой"
        )
        self._load_warnings = []

    def _safe_export_name(self, title):
        name = re.sub(r'[\\/:*?"<>|]', "_", title)
        name = re.sub(r"[\x00-\x1f]+", " ", name)
        name = " ".join(name.split()).strip(" .")
        encoded = name.encode("utf-8")
        if len(encoded) > info.EXPORT_NAME_MAX:
            name = encoded[: info.EXPORT_NAME_MAX].decode("utf-8", "ignore")
        name = name.rstrip(" .")
        return name or "заметка"


    def do_startup(self):
        Adw.Application.do_startup(self)
        self.connect("shutdown", self.on_shutdown)
        self._store_handler = self.notes.connect(
            "items-changed", self.on_store_changed
        )
        self.load_notes()
        self._autosave_source = GLib.timeout_add_seconds(
            info.AUTOSAVE_SECONDS, self.on_autosave_timer
        )

        self.settings.connect("notify::theme", self._on_look_changed)
        self.settings.connect("notify::font-family", self._on_look_changed)
        self.settings.connect("notify::font-size", self._on_look_changed)
        self.settings.connect(
            "notify::sidebar-position", self._on_sidebar_position_changed
        )
        self.settings.connect(
            "notify::sidebar-width", self._on_sidebar_width_changed
        )
        self.settings.connect(
            "notify::sidebar-collapsed", self._on_sidebar_collapsed_changed
        )
        self.settings.connect("notify::show-toolbar", self._on_toolbar_changed)
        self.settings.connect("notify::toolbar-size", self._on_look_changed)
        self.settings.connect("notify::editor-width", self._on_editor_width_changed)
        self.settings.connect(
            "notify::editor-margins", self._on_editor_margins_changed
        )
        self.settings.connect(
            "notify::highlight-current-line", self._on_highlight_changed
        )
        self.settings.connect(
            "notify::sidebar-animation-duration", self._on_anim_duration_changed
        )
        self.settings.connect(
            "notify::detach-settings-window", self._on_detach_settings_changed
        )

    def on_shutdown(self, _app):
        self.flush_settings()
        self._stop_sources()
        self._force_close = False

    def _stop_sources(self):
        if self._autosave_source:
            GLib.source_remove(self._autosave_source)
            self._autosave_source = 0
        if self._backup_source:
            GLib.source_remove(self._backup_source)
            self._backup_source = 0
        if self._settings_source:
            GLib.source_remove(self._settings_source)
            self._settings_source = 0
        if self._open_idle_source:
            GLib.source_remove(self._open_idle_source)
            self._open_idle_source = 0

    def flush_settings(self):
        if self._settings_source:
            GLib.source_remove(self._settings_source)
            self._settings_source = 0
        if self._open_idle_source:
            GLib.source_remove(self._open_idle_source)
            self._open_idle_source = 0
        self.settings.save()

    def _flush_settings_idle(self):
        self._settings_source = 0
        self.settings.save()
        return GLib.SOURCE_REMOVE

    def on_quit(self, action, param):
        self.request_quit()

    def request_quit(self):
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error, quitting=True)
            return
        self._finish_quit()

    def _finish_quit(self, discard=False):
        self._shutting_down = True
        self.flush_settings()
        self._close_modal_dialogs()
        self._force_close = bool(discard)
        for window in list(self.get_windows()):
            window.close()
        if not self.get_windows():
            self.quit()

    def _close_modal_dialogs(self):
        if self.viewer_dialog is not None:
            dialog = self.viewer_dialog
            self.viewer_dialog = None
            dialog.close()
        if self.rename_dialog is not None:
            dialog = self.rename_dialog
            self.rename_dialog = None
            dialog.close()
        if self.info_dialog is not None:
            dialog = self.info_dialog
            self.info_dialog = None
            dialog.close()
        if self._save_error_dialog is not None:
            dialog = self._save_error_dialog
            self._save_error_dialog = None
            dialog.close()

    def do_window_removed(self, window):
        Adw.Application.do_window_removed(self, window)
        self.on_window_destroy(window)

    def do_activate(self):
        if self._shutting_down:
            return
        if self._opened_from_cli and self.window is not None:
            if not self.window.get_visible():
                self.window.present()
            return
        self._opened_from_cli = False
        self._ensure_window()

    def _ensure_window(self):
        if self.window is not None:
            return
        self.build_window()
        if self.window is not None:
            self._apply_window_state()

    def _apply_window_state(self):
        if self.window is None:
            return
        if not self.window.get_visible():
            self.window.present()
        self.themes.apply(
            self.settings.theme,
            self.settings.font_family,
            self.settings.font_size,
            self.settings.toolbar_size,
        )
        self.apply_editor_width()
        self.update_line_highlight()
        self.apply_collapsed(animate=False)
        self.apply_sidebar_width()
        self._maybe_offer_desktop_shortcut()
        self.ensure_note_open()
        self._show_load_warnings()
        if not self._backup_started:
            self._backup_started = True
            self._backup_source = GLib.idle_add(
                self._backup_notes_idle, priority=GLib.PRIORITY_DEFAULT_IDLE
            )


    def _maybe_offer_desktop_shortcut(self):
        if not os.environ.get("GRAPHITEN_INSTALLED"):
            return
        marker = info.shortcut_marker()
        if os.path.exists(marker):
            return
        desktop_dir = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DESKTOP
        )
        if not desktop_dir or not os.path.isdir(desktop_dir):
            return
        target = os.path.join(desktop_dir, info.APP_DESKTOP_NAME)
        source = os.path.join(info.SYSTEM_APPS_DIR, info.APP_DESKTOP_NAME)
        if not os.path.exists(source):
            return
        if os.path.lexists(target):
            self._mark_desktop_shortcut_done(marker)
            return
        dialog = Adw.AlertDialog(
            heading="Создать ярлык на рабочем столе?",
            body="Graphiten будет доступен с рабочего стола в один клик.",
        )
        dialog.add_response("later", "Не сейчас")
        dialog.add_response("create", "Создать")
        dialog.set_response_appearance(
            "create", Adw.ResponseAppearance.SUGGESTED
        )
        dialog.set_default_response("create")
        dialog.set_close_response("later")
        dialog.connect(
            "response",
            self._on_desktop_shortcut_response,
            source,
            target,
            marker,
        )
        dialog.present(self.window)

    def _on_desktop_shortcut_response(
        self, dialog, response, source, target, marker
    ):
        if response == "create":
            tmp = f"{target}.tmp-{os.getpid()}"
            try:
                try:
                    with open(source, "rb") as src_fh, open(tmp, "wb") as dst_fh:
                        shutil.copyfileobj(src_fh, dst_fh)
                    os.chmod(tmp, 0o755)
                    os.replace(tmp, target)
                except OSError:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
                    raise
                self._trust_desktop_file(target)
                self.toast("Ярлык создан на рабочем столе")
            except OSError as exc:
                self.toast(f"Не удалось создать ярлык: {exc}")
                return
        self._mark_desktop_shortcut_done(marker)

    def _mark_desktop_shortcut_done(self, marker):
        try:
            os.makedirs(os.path.dirname(marker), exist_ok=True)
            with open(marker, "w", encoding="utf-8") as fh:
                fh.write("done\n")
        except OSError:
            pass

    def _trust_desktop_file(self, path):
        try:
            file = Gio.File.new_for_path(path)
            gio_info = Gio.FileInfo.new()
            gio_info.set_attribute_boolean("metadata::trusted", True)
            file.set_attributes_from_info(
                gio_info, Gio.FileQueryInfoFlags.NONE, None
            )
        except GLib.Error:
            pass

    def _backup_notes(self):
        source = info.notes_dir()
        if not os.path.isdir(source):
            return
        try:
            entries = list(os.scandir(source))
        except OSError as exc:
            self._debug(f"Резервная копия пропущена: {exc}")
            return
        candidates = []
        for entry in entries:
            name = entry.name
            if name.startswith(".") or not name.lower().endswith((".md", ".txt")):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                mtime = entry.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            candidates.append((mtime, name, entry.path))
        candidates.sort(key=lambda item: (-item[0], item[1]))
        failed = 0
        for _mtime, name, path in candidates:
            try:
                destination = os.path.join(info.backup_dir(), name)
                if (os.path.exists(destination)
                        and os.path.getmtime(destination) >= os.path.getmtime(path)):
                    continue
                os.makedirs(info.backup_dir(), exist_ok=True)
                temp = destination + ".tmp"
                with open(path, "rb") as src, open(temp, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.replace(temp, destination)
            except OSError:
                failed += 1
        if failed:
            self._debug(f"Резервная копия: не удалось скопировать файлов: {failed}")

    def _backup_notes_idle(self):
        self._backup_source = 0
        self._backup_notes()
        return GLib.SOURCE_REMOVE

    def on_autosave_timer(self):
        if self.current is not None and self.current.modified:
            if time.monotonic() - self.last_edit >= info.AUTOSAVE_SECONDS:
                ok, error = self.save_current()
                if not ok:
                    self._debug(f"Автосохранение не удалось: {error}")
                    if not self._autosave_error_shown:
                        self._autosave_error_shown = True
                        self.toast(
                            f"Не удалось сохранить заметку: {error or 'ошибка записи'}"
                        )
                else:
                    self._autosave_error_shown = False
        return GLib.SOURCE_CONTINUE

    def on_close_request(self, window):
        if window is not self.window:
            self._force_close = False
        if window is self.window:
            if self._force_close:
                self._force_close = False
            else:
                ok, error = self.save_current()
                if not ok:
                    self._show_save_error(error, window=window)
                    return True
        if self.sidebar_paned is not None:
            self.sidebar_paned.stop_animation()
        self.flush_settings()
        if window is self.window:
            # In GTK4 close() need not deliver destroy: the Gtk.Window 'destroy' signal does not fire on close, so references are dropped in on_window_destroy.
            self._reset_window_state()
            self.window = None
        return False

    def _show_save_error(self, error, window=None, quitting=False):
        if self._save_error_dialog is not None:
            return
        body = "Правки не записаны на диск. Проверьте доступ к папке заметок."
        if error:
            body = f"{body}\n{error}"
        dialog = Adw.AlertDialog(
            heading="Не удалось сохранить заметку", body=body
        )
        dialog.add_response("discard", "Закрыть без сохранения")
        dialog.add_response("cancel", "Отмена")
        dialog.add_response("retry", "Повторить")
        dialog.set_response_appearance(
            "discard", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_response_appearance(
            "retry", Adw.ResponseAppearance.SUGGESTED
        )
        dialog.set_close_response("cancel")
        dialog.set_default_response("retry")
        closing = quitting or window is not None
        dialog.connect(
            "response", self._on_save_error_response, window, quitting, closing
        )
        dialog.present(window or self.window)
        self._save_error_dialog = dialog

    def _on_save_error_response(self, dialog, response, window, quitting,
                                closing=None):
        if dialog is not self._save_error_dialog:
            return
        self._save_error_dialog = None
        if closing is None:
            closing = quitting or window is not None
        if response == "retry":
            ok, error = self.save_current()
            if ok:
                if closing:
                    self._finish_save_error_close(window, quitting)
            else:
                self._show_save_error(error, window=window, quitting=quitting)
        elif response == "discard":
            if closing:
                self._finish_save_error_close(window, quitting, discard=True)

    def _finish_save_error_close(self, window, quitting, discard=False):
        if quitting:
            if not discard:
                self._finish_quit()
            else:
                self._finish_quit(discard=True)
            return
        if window is None:
            return
        GLib.idle_add(self._close_window_idle, window, discard)

    def _close_window_idle(self, window, discard=False):
        if window is None:
            self._force_close = False
            return GLib.SOURCE_REMOVE
        if window not in self.get_windows():
            if window is self.window:
                self._reset_window_state()
                self.window = None
            self._force_close = False
            return GLib.SOURCE_REMOVE
        self._force_close = bool(discard)
        window.close()
        if self._force_close:
            self._force_close = False
            if window not in self.get_windows():
                if window is self.window:
                    self._reset_window_state()
                    self.window = None
        return GLib.SOURCE_REMOVE

    def _reset_window_state(self):
        if self.sidebar_paned is not None:
            self.sidebar_paned.stop_animation()
        if self._open_idle_source:
            GLib.source_remove(self._open_idle_source)
            self._open_idle_source = 0
        if self._width_resync_source:
            GLib.source_remove(self._width_resync_source)
            self._width_resync_source = 0
        self.buffer = None
        self.text_view = None
        self.editor_box = None
        self.status_label = None
        self.stack = None
        self.selection = None
        self.sidebar_stack = None
        self.sidebar_toolbar = None
        self.content_area = None
        self.sidebar_paned = None
        self.header = None
        self.delete_button = None
        self.fullscreen_button = None
        self.fullscreen_exit_button = None
        self.title_label = None
        self.collapse_button = None
        self.toast_overlay = None
        self.font_dropdown = None
        self.line_tag = None
        self._hl_active = False
        self._hl_start_line = -1
        self._editor_margin = -1
        self.loading = False
        self._menu_note = None
        self.note_menu = None
        self.viewer_dialog = None
        self.viewer_title_label = None
        self.viewer_text_view = None
        self.rename_dialog = None
        self.info_dialog = None
        self._viewer_request = None
        self._save_error_dialog = None
        self._force_close = False

    def on_window_destroy(self, window):
        if window is self.window:
            self._reset_window_state()
            self.window = None
            self._force_close = False
            self._save_error_dialog = None
        elif window is self.prefs_window:
            self.prefs_window = None
            self.prefs_fullscreen_button = None


    def _on_look_changed(self, obj, pspec):
        if Gdk.Display.get_default() is None:
            return
        self.themes.apply(
            self.settings.theme,
            self.settings.font_family,
            self.settings.font_size,
            self.settings.toolbar_size,
        )
        self.apply_line_tag_color()
        if self.sidebar_paned is not None:
            self.sidebar_paned.invalidate_floor()
        if self.window is not None and self.window.get_width() > 0:
            self.window.queue_resize()
            self.window.allocate(
                self.window.get_width(), self.window.get_height(), -1, None
            )

    def _on_sidebar_position_changed(self, obj, pspec):
        if self.sidebar_paned is not None:
            self.sidebar_paned.invalidate_floor()
        self.apply_sidebar_position()
        self._update_collapse_icon()

    def _on_window_width_changed(self, window, _pspec):
        if self.sidebar_paned is not None and window is self.window:
            self.sidebar_paned.set_window_width(window.get_width())
            self.apply_editor_width()
            self._schedule_width_resync()
        self._update_collapse_icon()

    def _schedule_width_resync(self):
        if self._width_resync_source:
            return
        self._width_resync_source = GLib.idle_add(self._width_resync_idle)

    def _width_resync_idle(self):
        self._width_resync_source = 0
        if self.window is None or self.sidebar_paned is None:
            return GLib.SOURCE_REMOVE
        width = self.window.get_width()
        if width > 0:
            self.sidebar_paned.set_window_width(width)
            self.apply_editor_width()
        self._update_collapse_icon()
        return GLib.SOURCE_REMOVE

    def _on_sidebar_width_changed(self, obj, pspec):
        self.apply_sidebar_width()
        self.apply_editor_width()

    def _on_sidebar_collapsed_changed(self, obj, pspec):
        self.apply_collapsed()
        self.apply_editor_width()

    def _on_toolbar_changed(self, obj, pspec):
        if self.header is not None:
            self.update_controls()

    def _on_editor_width_changed(self, obj, pspec):
        self.apply_editor_width()

    def _on_editor_margins_changed(self, obj, pspec):
        self.apply_editor_margins()

    def _on_highlight_changed(self, obj, pspec):
        self.update_line_highlight()

    def _on_anim_duration_changed(self, obj, pspec):
        if self.sidebar_paned is not None:
            self.sidebar_paned.set_reveal_duration(
                self.settings.sidebar_animation_duration
            )

    def _on_detach_settings_changed(self, obj, pspec):
        if self.prefs_window is None:
            return
        self.prefs_window.set_transient_for(
            None if self.settings.detach_settings_window else self.window
        )

    def _on_detach_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_DETACH_SETTINGS_WINDOW, bool(row.get_active()))

    SETTINGS_IMMEDIATE = (
        "theme",
        "sidebar_collapsed",
        "detach_settings_window",
        "last_note",
    )
    SETTINGS_SAVE_DELAY_MS = 250

    def set_setting(self, key, value):
        key = field_name(key)
        setattr(self.settings, key, value)
        if key in self.SETTINGS_IMMEDIATE:
            self.flush_settings()
        elif not self._settings_source:
            self._settings_source = GLib.timeout_add(
                self.SETTINGS_SAVE_DELAY_MS, self._flush_settings_idle
            )


    def apply_sidebar_position(self):
        if self.sidebar_paned is not None:
            self.sidebar_paned.set_sidebar_position(
                self.settings.sidebar_position
            )

    def apply_sidebar_width(self):
        if self.sidebar_paned is not None:
            self.sidebar_paned.set_sidebar_width(self.settings.sidebar_width)

    def on_toggle_sidebar(self, action, param):
        self.toggle_sidebar()

    def toggle_sidebar(self):
        if self.sidebar_paned is None:
            return
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        self.set_setting(
            SETTING_SIDEBAR_COLLAPSED, self.sidebar_paned.get_reveal()
        )
        self.sidebar_paned.set_reveal_duration(
            self.settings.sidebar_animation_duration
        )

    def _collapse_icon_name(self, revealed):
        right_side = self.settings.sidebar_position == "right"
        display = Gdk.Display.get_default()
        if display is not None:
            try:
                theme = Gtk.IconTheme.get_for_display(display)
                if revealed:
                    icon = ("go-next-symbolic" if right_side
                            else "go-previous-symbolic")
                else:
                    icon = "sidebar-show-symbolic"
                    if right_side and theme.has_icon(
                            "sidebar-show-right-symbolic"):
                        icon = "sidebar-show-right-symbolic"
                return icon
            except GLib.Error:
                pass
        if revealed:
            return "go-next-symbolic" if right_side else "go-previous-symbolic"
        return "go-previous-symbolic" if right_side else "go-next-symbolic"

    def _update_collapse_icon(self):
        if self.collapse_button is None:
            return
        revealed = (
            self.sidebar_paned.get_reveal()
            if self.sidebar_paned is not None
            else not self.settings.sidebar_collapsed
        )
        self.collapse_button.set_icon_name(self._collapse_icon_name(revealed))

    def apply_collapsed(self, animate=True):
        if self.sidebar_paned is None:
            return
        self.sidebar_paned.set_reveal(
            not self.settings.sidebar_collapsed, animate=animate
        )
        self._update_collapse_icon()

    def update_controls(self):
        if self.header is None:
            return
        self.header.set_visible(bool(self.settings.show_toolbar))
        self._update_fullscreen_exit_button()

    def apply_editor_width(self):
        if self.editor_box is None or self.sidebar_paned is None:
            return
        width = self.sidebar_paned.actual_editor_width()
        if width <= 0:
            window = self.window.get_width() if self.window is not None else 0
            width = self.sidebar_paned.editor_width_for(
                window,
                self.settings.sidebar_width,
                self.settings.sidebar_collapsed,
            )
        self.set_editor_margin(
            editor_column_margins(
                width, self.settings.editor_width, self.settings.editor_margins
            )
        )

    def on_editor_allocated(self, width):
        self.set_editor_margin(editor_column_margins(
            width, self.settings.editor_width, self.settings.editor_margins
        ))

    def set_editor_margin(self, margin):
        if margin != self._editor_margin:
            self._editor_margin = margin
            self.apply_editor_text_margins()

    def apply_editor_text_margins(self):
        if self.text_view is None:
            return
        inner = info.EDITOR_MARGIN_INNER if self.settings.editor_margins else 0
        outer = info.EDITOR_MARGIN_OUTER if self.settings.editor_margins else 0
        column = max(0, self._editor_margin)
        self.text_view.set_left_margin(column + inner)
        self.text_view.set_right_margin(column + inner)
        self.text_view.set_top_margin(inner + outer)
        self.text_view.set_bottom_margin(inner + outer)

    def apply_editor_margins(self):
        if self.text_view is None or self.editor_box is None:
            return
        self.apply_editor_width()
        self.apply_editor_text_margins()

    def on_main_key_pressed(self, controller, keyval, keycode, state):
        if keyval == Gdk.KEY_Escape and self.window is not None:
            if self.window.is_fullscreen():
                self.window.unfullscreen()
                self._update_fullscreen_exit_button()
                return True
        return False

    def on_fullscreen_exit_clicked(self, *_args):
        if self.window is not None and self.window.is_fullscreen():
            self.window.unfullscreen()
            self._update_fullscreen_exit_button()

    def _update_fullscreen_exit_button(self):
        button = self.fullscreen_exit_button
        if button is None:
            return
        window = self.window
        hidden_toolbar = not bool(self.settings.show_toolbar)
        visible = (
            window is not None
            and window.is_fullscreen()
            and hidden_toolbar
        )
        button.set_visible(visible)

    def on_fullscreen_clicked(self, *_args):
        self.toggle_fullscreen()

    def _on_fullscreen_icon_changed(self, window, _pspec):
        if self.fullscreen_button is not None:
            self.fullscreen_button.set_icon_name(
                ICON_FULLSCREEN_RESTORE if window.is_fullscreen() else ICON_FULLSCREEN
            )
        self._update_fullscreen_exit_button()

    def on_title_clicked(self, *_args):
        self.deselect_note()

    def _on_dialog_close_clicked(self, _button, dialog):
        dialog.close()

    def toast(self, text):
        if self.toast_overlay is not None:
            self.toast_overlay.add_toast(Adw.Toast.new(text))


    def apply_line_tag_color(self):
        if self.line_tag is None:
            return
        self.line_tag.props.background_rgba = line_highlight_rgba(self.settings.theme)

    def _on_cursor_changed(self, buf, pspec):
        self.update_line_highlight()

    def update_line_highlight(self):
        buf = self.buffer
        if buf is None:
            return
        if (
            not self.settings.highlight_current_line
            or self.current is None
            or self.loading
        ):
            self.clear_line_highlight()
            return
        it = buf.get_iter_at_mark(buf.get_insert())
        start = it.copy()
        start.set_line_offset(0)
        end = it.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        if self._hl_active and self._hl_start_line == start.get_line():
            return
        self.clear_line_highlight()
        buf.apply_tag(self.line_tag, start, end)
        self._hl_active = True
        self._hl_start_line = start.get_line()

    def clear_line_highlight(self):
        if not self._hl_active:
            return
        self._hl_active = False
        if self.buffer is not None and self.line_tag is not None:
            start = self.buffer.get_start_iter()
            end = self.buffer.get_end_iter()
            self.buffer.remove_tag(self.line_tag, start, end)


    def build_window(self):
        if self.window is not None:
            return
        self._force_close = False
        self._reset_window_state()
        win = Adw.ApplicationWindow(
            application=self,
            title=info.APP_NAME,
            default_width=info.WINDOW_DEFAULT_WIDTH,
            default_height=info.WINDOW_DEFAULT_HEIGHT,
        )
        win.add_css_class(APP_CLASS_WINDOW)
        win.connect("close-request", self.on_close_request)
        win.connect("notify::fullscreened", self._update_window_shape)
        win.connect("notify::maximized", self._update_window_shape)
        win.connect("notify::default-width", self._on_window_width_changed)
        self.window = win

        self.title_label = Gtk.Label(label=info.APP_NAME, css_classes=["title-3"])

        new_button = Gtk.Button(
            icon_name="document-new-symbolic",
            tooltip_text="Новая заметка (Ctrl+N)",
            action_name="app.new-note",
        )
        self.delete_button = Gtk.Button(
            icon_name="user-trash-symbolic",
            tooltip_text="Удалить заметку",
            action_name="app.delete-note",
            sensitive=False,
        )
        export_button = Gtk.Button(
            icon_name="document-print-symbolic",
            tooltip_text="Экспорт в PDF (Ctrl+P)",
            action_name="app.export-pdf",
        )
        prefs_button = Gtk.Button(
            icon_name="preferences-system-symbolic",
            tooltip_text="Настройки (Ctrl+,)",
            action_name="app.preferences",
        )
        fullscreen_button = Gtk.Button(
            icon_name=ICON_FULLSCREEN,
            tooltip_text="На весь экран (F11)",
        )
        open_button = Gtk.MenuButton(
            icon_name="document-open-symbolic",
            tooltip_text="Открыть файл (Ctrl+O)",
        )
        open_menu = Gio.Menu()
        open_menu.append("Открыть файл…", "app.open-file")
        open_menu.append("Папка заметок", "app.open-notes-dir")
        open_button.set_menu_model(open_menu)
        fullscreen_button.connect("clicked", self.on_fullscreen_clicked)
        self.fullscreen_button = fullscreen_button
        win.connect("notify::fullscreened", self._on_fullscreen_icon_changed)

        self.collapse_button = Gtk.Button(
            icon_name=self._collapse_icon_name(
                not self.settings.sidebar_collapsed
            ),
            tooltip_text="Показать/скрыть список заметок",
            action_name="app.toggle-sidebar",
        )

        self.header = Adw.HeaderBar()
        self.header.add_css_class(APP_CLASS_MAIN_HEADER)
        self.header.props.show_back_button = False
        self.header.props.show_start_title_buttons = False
        self.header.props.show_end_title_buttons = True
        self.header.set_title_widget(self.title_label)
        self.header.pack_start(self.collapse_button)
        self.header.pack_end(prefs_button)
        self.header.pack_end(open_button)
        self.header.pack_end(export_button)
        self.header.pack_end(fullscreen_button)
        self.header.pack_end(self.delete_button)
        self.header.pack_end(new_button)

        self.sidebar_toolbar = self.build_sidebar()
        self.content_area = self.build_content()

        self.sidebar_paned = SidebarSplit(
            animation_duration=self.settings.sidebar_animation_duration
        )
        self.sidebar_paned.set_window_width(
            win.get_width() or info.WINDOW_DEFAULT_WIDTH
        )
        self.sidebar_paned.set_sidebar_widget(self.sidebar_toolbar)
        self.sidebar_paned.set_content_widget(self.content_area)
        self.apply_sidebar_position()
        self.apply_sidebar_width()
        self.apply_collapsed(animate=False)

        root = Adw.ToolbarView()
        root.add_top_bar(self.header)
        content_overlay = Gtk.Overlay()
        content_overlay.set_child(self.sidebar_paned.widget)
        self.fullscreen_exit_button = Gtk.Button(
            icon_name=ICON_FULLSCREEN_RESTORE,
            tooltip_text="Выйти из полноэкранного режима (Esc / F11)",
            css_classes=[APP_CLASS_FULLSCREEN_EXIT],
            halign=Gtk.Align.END,
            valign=Gtk.Align.START,
            margin_end=14,
            margin_top=14,
            visible=False,
        )
        self.fullscreen_exit_button.connect(
            "clicked", self.on_fullscreen_exit_clicked
        )
        content_overlay.add_overlay(self.fullscreen_exit_button)
        root.set_content(content_overlay)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(root)
        win.set_content(self.toast_overlay)

        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self.on_main_key_pressed)
        win.add_controller(key_controller)

        self.update_controls()
        self.apply_editor_margins()
        self.apply_line_tag_color()

    def build_sidebar(self):
        self.selection = Gtk.MultiSelection(model=self.notes)
        self.selection.connect("selection-changed", self.on_selection_changed)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self.on_item_setup)
        factory.connect("bind", self.on_item_bind)
        factory.connect("unbind", self.on_item_unbind)

        list_view = Gtk.ListView(model=self.selection, factory=factory)

        scrolled = Gtk.ScrolledWindow(
            vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER
        )
        scrolled.set_margin_start(4)
        scrolled.set_margin_end(4)
        scrolled.set_child(list_view)

        self.sidebar_stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE
        )
        self.sidebar_stack.add_named(scrolled, "list")

        sidebar_header = Adw.HeaderBar()
        sidebar_header.props.show_back_button = False
        sidebar_header.props.show_start_title_buttons = False
        sidebar_header.props.show_end_title_buttons = False
        title_button = Gtk.Button(css_classes=["flat"])
        title_button.set_cursor_from_name("pointer")
        title_button.set_tooltip_text("Закрыть открытую заметку")
        title_button.set_child(
            Gtk.Label(label=SIDEBAR_TITLE, css_classes=["title-3"])
        )
        title_button.connect("clicked", self.on_title_clicked)
        sidebar_header.set_title_widget(title_button)

        toolbar = Adw.ToolbarView()
        toolbar.add_css_class(APP_CLASS_SIDEBAR)
        sidebar_header.set_hexpand(False)
        sidebar_header.set_size_request(-1, -1)
        toolbar.add_top_bar(sidebar_header)
        toolbar.set_content(self.sidebar_stack)
        return toolbar

    def build_content(self):
        self.buffer = Gtk.TextBuffer()
        self.buffer.connect("changed", self.on_buffer_changed)

        self.line_tag = self.buffer.create_tag("current-line-highlight")
        self.buffer.connect("notify::cursor-position", self._on_cursor_changed)

        self.text_view = Gtk.TextView(
            buffer=self.buffer, wrap_mode=Gtk.WrapMode.WORD_CHAR
        )
        scroll_controller = Gtk.EventControllerScroll(
            flags=Gtk.EventControllerScrollFlags.VERTICAL
        )
        scroll_controller.connect("scroll", self.on_text_scroll)
        self.text_view.add_controller(scroll_controller)

        scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_child(self.text_view)

        self.status_label = Gtk.Label(
            xalign=1.0, halign=Gtk.Align.END,
            css_classes=["dim-label", "caption"],
        )
        self.status_label.set_margin_top(2)
        self.status_label.set_margin_bottom(4)
        self.status_label.set_margin_end(10)

        self.editor_box = EditorPane(on_width=self.on_editor_allocated)
        self.editor_box.add_css_class(APP_CLASS_EDITOR)
        self.editor_box.append(scrolled)
        self.editor_box.append(self.status_label)
        self.editor_box.track_scrolled(scrolled)

        empty_page = Adw.StatusPage(
            icon_name="document-new-symbolic",
            title="Нет заметок",
            description="Создайте новую заметку, чтобы начать писать",
        )
        new_button = Gtk.Button(
            label="Создать заметку",
            action_name="app.new-note",
            halign=Gtk.Align.CENTER,
            css_classes=["pill", "suggested-action"],
        )
        empty_page.set_child(new_button)

        idle_page = Gtk.Box()
        idle_page.add_css_class(APP_CLASS_IDLE)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(empty_page, "empty")
        self.stack.add_named(idle_page, "idle")
        self.stack.add_named(self.editor_box, "editor")
        self.stack.set_visible_child_name("empty")
        return self.stack


    def build_preferences_window(self):
        page = Adw.PreferencesPage(
            title="Общие", icon_name="preferences-system-symbolic"
        )

        group_looks = Adw.PreferencesGroup(title="Внешний вид")

        theme_row = self._combo_row(
            SETTING_THEME,
            "Цветовая тема",
            "Перекрашивает всё приложение на лету",
        )
        theme_row.connect("notify::selected", self.on_choice_row_changed, SETTING_THEME)
        group_looks.add(theme_row)

        self.font_list = list_fonts()
        if self.settings.font_family and self.settings.font_family not in self.font_list:
            self.font_list.insert(0, self.settings.font_family)
        font_model = Gtk.StringList()
        for name in self.font_list:
            font_model.append(name)
        self.font_dropdown = Gtk.DropDown(
            model=font_model, enable_search=True, hexpand=True
        )
        self.font_dropdown.set_selected(
            self.font_list.index(self.settings.font_family)
            if self.settings.font_family in self.font_list
            else 0
        )
        self.font_dropdown.connect("notify::selected", self._on_font_row_changed)
        font_row = Adw.ActionRow(
            title="Шрифт", subtitle="Шрифт области редактирования"
        )
        font_row.add_suffix(self.font_dropdown)
        font_row.set_activatable_widget(self.font_dropdown)
        group_looks.add(font_row)

        size_spin = self._spin(SETTING_FONT_SIZE)
        size_row = Adw.ActionRow(
            title="Размер шрифта",
            subtitle=f"От {FONT_MIN} до {FONT_MAX} pt",
        )
        size_row.add_suffix(size_spin)
        size_row.set_activatable_widget(size_spin)
        group_looks.add(size_row)

        group_layout = Adw.PreferencesGroup(title="Макет")

        sidebar_row = self._combo_row(
            SETTING_SIDEBAR_POSITION,
            "Расположение сайдбара",
            "Список заметок относительно редактора",
        )
        sidebar_row.connect("notify::selected", self.on_choice_row_changed,
                            SETTING_SIDEBAR_POSITION)
        group_layout.add(sidebar_row)

        sidebar_width_spin = self._spin(SETTING_SIDEBAR_WIDTH)
        sidebar_width_row = Adw.ActionRow(
            title="Ширина сайдбара",
            subtitle="Ширина списка заметок",
        )
        sidebar_width_row.add_suffix(sidebar_width_spin)
        sidebar_width_row.set_activatable_widget(sidebar_width_spin)
        group_layout.add(sidebar_width_row)

        anim_duration_spin = self._spin(SETTING_SIDEBAR_ANIMATION_DURATION)
        anim_duration_row = Adw.ActionRow(
            title="Длительность анимации сайдбара",
            subtitle=f"В миллисекундах ({ANIMATION_MIN}–{ANIMATION_MAX})",
        )
        anim_duration_row.add_suffix(anim_duration_spin)
        anim_duration_row.set_activatable_widget(anim_duration_spin)
        group_layout.add(anim_duration_row)

        toolbar_switch = Adw.SwitchRow(
            title="Панель инструментов",
            subtitle="Показывать верхнюю панель с кнопками",
        )
        toolbar_switch.set_active(self.settings.show_toolbar)
        toolbar_switch.connect(
            "notify::active", self._on_toolbar_switch_changed
        )
        group_layout.add(toolbar_switch)

        toolbar_size_row = self._combo_row(
            SETTING_TOOLBAR_SIZE,
            "Размер панели",
            "Толщина верхней панели инструментов",
        )
        toolbar_size_row.connect("notify::selected", self.on_choice_row_changed,
                                 SETTING_TOOLBAR_SIZE)
        group_layout.add(toolbar_size_row)

        group_editor = Adw.PreferencesGroup(title="Редактор")

        width_row = self._combo_row(
            SETTING_EDITOR_WIDTH,
            "Ширина колонки текста",
            "Доля ширины редактора, занятая текстом",
        )
        width_row.connect("notify::selected", self.on_choice_row_changed,
                          SETTING_EDITOR_WIDTH)
        group_editor.add(width_row)

        margins_switch = Adw.SwitchRow(
            title="Отступы",
            subtitle="Поля вокруг текста в редакторе",
        )
        margins_switch.set_active(self.settings.editor_margins)
        margins_switch.connect(
            "notify::active", self._on_margins_switch_changed
        )
        group_editor.add(margins_switch)

        highlight_switch = Adw.SwitchRow(
            title="Подсветка текущей строки",
            subtitle="Выделять строку, где стоит курсор",
        )
        highlight_switch.set_active(self.settings.highlight_current_line)
        highlight_switch.connect(
            "notify::active", self._on_highlight_switch_changed
        )
        group_editor.add(highlight_switch)

        group_app = Adw.PreferencesGroup(title="Приложение")

        install_switch = Adw.SwitchRow(
            title="Установить в GNOME",
            subtitle="Пункт меню и команда graphiten",
        )
        prev_install_switch = self.install_switch
        self.install_switch = install_switch
        self._sync_install_switch(
            self.install_action.get_state().get_boolean()
        )
        self.install_switch = prev_install_switch
        install_switch.set_sensitive(installer.available())
        install_switch.set_subtitle(
            "Пункт меню и команда graphiten"
            if installer.available()
            else "Доступно в версии, запущенной из папки проекта"
        )
        install_switch.connect(
            "notify::active", self.on_install_switch_changed
        )
        group_app.add(install_switch)
        self.install_switch = install_switch

        browse_button = Gtk.Button(
            label="Открыть папку заметок",
            valign=Gtk.Align.CENTER,
        )
        browse_button.connect("clicked", self.on_open_notes_dir)
        browse_row = Adw.ActionRow(
            title="Папка заметок",
            subtitle=info.notes_dir(),
        )
        browse_row.add_suffix(browse_button)
        browse_row.set_activatable_widget(browse_button)
        group_app.add(browse_row)

        page.add(group_looks)
        page.add(group_layout)
        page.add(group_editor)
        page.add(group_app)

        group_advanced = Adw.PreferencesGroup(title="Дополнительно")
        detach_switch = Adw.SwitchRow(
            title="Откреплённое окно настроек",
            subtitle="Открывать настройки в отдельном окне",
        )
        detach_switch.set_active(self.settings.detach_settings_window)
        detach_switch.connect("notify::active", self._on_detach_switch_changed)
        group_advanced.add(detach_switch)

        page.add(group_advanced)

        transient_for = None if self.settings.detach_settings_window else self.window
        win = Adw.ApplicationWindow(
            application=self,
            transient_for=transient_for,
            title="Настройки",
            default_width=info.PREFS_WINDOW_WIDTH,
            default_height=info.PREFS_WINDOW_HEIGHT,
        )
        win.add_css_class(APP_CLASS_PREFS_WINDOW)

        win.connect("close-request", self.on_prefs_close)
        win.connect("notify::fullscreened", self._update_window_shape)
        win.connect("notify::maximized", self._update_window_shape)
        self.prefs_window = win

        fullscreen_button = Gtk.Button(
            icon_name=ICON_FULLSCREEN,
            tooltip_text="На весь экран (F11)",
        )

        fullscreen_button.connect("clicked", self.on_prefs_fullscreen_clicked)
        win.connect("notify::fullscreened", self._on_prefs_fullscreened)
        self.prefs_fullscreen_button = fullscreen_button

        header = Adw.HeaderBar()
        header.props.show_back_button = False
        header.set_title_widget(
            Gtk.Label(label="Настройки", css_classes=["title-3"])
        )
        header.pack_end(fullscreen_button)

        scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scrolled.set_child(page)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(scrolled)
        win.set_content(toolbar)

        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self.on_prefs_key_pressed)
        win.add_controller(key_controller)


    def _combo_row(self, field, title, subtitle):
        options = choices_for(field)
        model = Gtk.StringList()
        for _ident, label in options:
            model.append(label)
        row = Adw.ComboRow(title=title, subtitle=subtitle, model=model)
        ids = [ident for ident, _label in options]
        current = getattr(self.settings, field_name(field))
        row.set_selected(ids.index(current) if current in ids else 0)
        return row

    def _spin(self, field):
        spec = spec_for(field)
        low, high = spec["range"]
        step = spec.get("step", 1)
        spin = Gtk.SpinButton.new_with_range(low, high, step)
        spin.set_value(getattr(self.settings, field_name(field)))
        spin.set_numeric(True)
        spin.set_width_chars(4)
        spin.connect("value-changed", self.on_spin_changed, field)
        return spin

    def on_choice_row_changed(self, row, _pspec, field):
        options = choices_for(field)
        index = row.get_selected()
        if 0 <= index < len(options):
            self.set_setting(field, options[index][0])

    def on_spin_changed(self, spin, field):
        self.set_setting(field, int(spin.get_value()))

    def _on_font_row_changed(self, dropdown, pspec):
        index = dropdown.get_selected()
        if 0 <= index < len(self.font_list):
            self.set_setting(SETTING_FONT_FAMILY, self.font_list[index])

    def _on_toolbar_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_SHOW_TOOLBAR, bool(row.get_active()))

    def _on_margins_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_EDITOR_MARGINS, bool(row.get_active()))

    def _on_highlight_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_HIGHLIGHT_CURRENT_LINE, bool(row.get_active()))

    def on_install_switch_changed(self, row, _pspec):
        if self._install_guard:
            return
        want = bool(row.get_active())
        if want != self.install_action.get_state().get_boolean():
            self.install_action.activate(None)

    def on_open_notes_dir(self, *_args):
        try:
            Gio.AppInfo.launch_default_for_uri(
                GLib.filename_to_uri(info.notes_dir(), None), None
            )
        except GLib.Error as exc:
            self.toast(f"Не удалось открыть папку: {exc.message}")

    URI_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")

    def open_file_external(self, target):
        try:
            is_uri = (
                isinstance(target, str)
                and self.URI_SCHEME.match(target) is not None
                and not os.path.exists(target)
            )
            uri = target if is_uri else GLib.filename_to_uri(target, None)
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error as exc:
            self.toast(f"Не удалось открыть файл: {exc.message}")

    @staticmethod
    def _file_path(source):
        if isinstance(source, Gio.File):
            try:
                return source.get_path()
            except (GLib.Error, ValueError, AttributeError):
                return None
        if isinstance(source, str) and source.startswith("file://"):
            try:
                return Gio.File.new_for_uri(source).get_path()
            except (GLib.Error, ValueError, AttributeError):
                return None
        return source

    def open_file_in_viewer(self, source):
        ok, error = self.save_current()
        if not ok:
            self.toast(f"Не удалось сохранить заметку: {error or 'ошибка записи'}")
        path = self._file_path(source)
        if path is None:
            uri = source.get_uri() if isinstance(source, Gio.File) else None
            if uri:
                self.open_file_external(uri)
            else:
                self.toast("Не удалось открыть файл")
            return
        if not os.path.isfile(path):
            self.toast(f"Файл не найден: {os.path.basename(path)}")
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in TEXT_VIEWER_EXTS:
            self.open_text_file_viewer(path)
        else:
            self.open_file_external(path)

    def open_text_file_viewer(self, file_path):
        if self.window is None:
            return
        if not os.path.isfile(file_path):
            self.toast(f"Файл не найден: {os.path.basename(file_path)}")
            return
        self._viewer_request = file_path
        self._read_text_file_async(file_path, self._on_viewer_loaded)

    def _read_text_file_async(self, file_path, callback):
        file = Gio.File.new_for_path(file_path)
        file.load_contents_async(
            None, partial(self._on_load_contents_ready,
                          file_path=file_path, callback=callback)
        )

    def _on_load_contents_ready(self, source, result, file_path, callback):
        try:
            ok, data, _etag = source.load_contents_finish(result)
        except GLib.Error as exc:
            callback(file_path, None)
            self.toast(f"Не удалось прочитать файл: {exc.message}")
            return
        if not ok:
            callback(file_path, None)
            return
        raw = bytes(data)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", "replace")
        callback(file_path, text)

    def _on_viewer_loaded(self, file_path, content):
        if file_path != self._viewer_request:
            return
        self._viewer_request = None
        if content is None or self.window is None:
            return
        if self.viewer_dialog is not None:
            self._fill_viewer_dialog(file_path, content)
        else:
            self._build_viewer_dialog(file_path, content)

    def _on_viewer_closed(self, dialog):
        if self.viewer_dialog is dialog:
            self.viewer_dialog = None
            self.viewer_title_label = None
            self.viewer_text_view = None

    def _build_viewer_dialog(self, file_path, content):
        dialog = Adw.Dialog(
            content_width=info.VIEWER_DIALOG_WIDTH,
            content_height=info.VIEWER_DIALOG_HEIGHT,
        )
        self.viewer_dialog = dialog
        dialog.connect("closed", self._on_viewer_closed)

        header_bar = Adw.HeaderBar()
        header_bar.props.show_start_title_buttons = False
        header_bar.props.show_end_title_buttons = False
        title_label = Gtk.Label(
            label=os.path.basename(file_path),
            css_classes=["title-3"],
            ellipsize=Pango.EllipsizeMode.MIDDLE,
        )
        header_bar.set_title_widget(title_label)
        close_button = Gtk.Button(label="Закрыть", css_classes=["flat"])
        close_button.connect("clicked", self._on_dialog_close_clicked, dialog)
        header_bar.pack_end(close_button)

        text_view = Gtk.TextView(editable=False, cursor_visible=False)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.add_css_class(APP_CLASS_REFERENCE)
        text_view.set_margin_start(info.VIEWER_MARGIN_X)
        text_view.set_margin_end(info.VIEWER_MARGIN_X)
        text_view.set_top_margin(info.VIEWER_MARGIN_Y)
        text_view.set_bottom_margin(info.VIEWER_MARGIN_Y)

        scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scrolled.set_child(text_view)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header_bar)
        toolbar.set_content(scrolled)
        dialog.set_child(toolbar)
        self.viewer_title_label = title_label
        self.viewer_text_view = text_view
        self._fill_viewer_dialog(file_path, content)
        dialog.present(self.window)

    def _fill_viewer_dialog(self, file_path, content):
        title_label = self.viewer_title_label
        text_view = self.viewer_text_view
        if title_label is None or text_view is None:
            return
        title_label.set_text(os.path.basename(file_path))
        ext = os.path.splitext(file_path)[1].lower()
        # GTK4 removed override_font(); monospace is applied via a CSS class on the widget.
        if ext in MONOSPACE_EXTS:
            text_view.add_css_class(APP_CLASS_MONO)
        else:
            text_view.remove_css_class(APP_CLASS_MONO)
        buffer = text_view.get_buffer()
        if ext == ".md":
            self._apply_markdown_tags(buffer, content)
        else:
            buffer.set_text(content)
        buffer.place_cursor(buffer.get_start_iter())

    @staticmethod
    def _markdown_tag(buffer, name, **props):
        table = buffer.get_tag_table()
        existing = table.lookup(name)
        if existing is not None:
            return existing
        return buffer.create_tag(name, **props)

    def _apply_markdown_tags(self, buffer, text):
        buffer.set_text(text)
        if len(text) > info.MARKDOWN_MAX_BYTES:
            return
        tags = {
            "bold": self._markdown_tag(
                buffer, "md-bold", weight=Pango.Weight.BOLD),
            "italic": self._markdown_tag(
                buffer, "md-italic", style=Pango.Style.ITALIC),
            "code": self._markdown_tag(
                buffer, "md-code", family="Monospace"),
            "h1": self._markdown_tag(
                buffer, "md-h1", scale=1.5, weight=Pango.Weight.BOLD),
            "h2": self._markdown_tag(
                buffer, "md-h2", scale=1.3, weight=Pango.Weight.BOLD),
            "h3": self._markdown_tag(
                buffer, "md-h3", scale=1.1, weight=Pango.Weight.BOLD),
            "link": self._markdown_tag(
                buffer, "md-link", underline=Pango.Underline.SINGLE),
            "quote": self._markdown_tag(
                buffer, "md-quote", style=Pango.Style.ITALIC),
        }
        patterns = (
            ("h1", r"^# (.+)$", re.MULTILINE),
            ("h2", r"^## (.+)$", re.MULTILINE),
            ("h3", r"^### (.+)$", re.MULTILINE),
            ("quote", r"^> (.+)$", re.MULTILINE),
            ("code", r"`([^`\n]{1,100})`", 0),
            ("bold", r"\*\*(.{1,200}?)\*\*", 0),
            ("link", r"\[[^\]]{1,200}\]\(([^)\n]{1,300})\)", 0),
            ("italic", r"(?<!\*)\*([^*\n]{1,200})\*(?!\*)", 0),
        )
        applied = 0
        for tag_name, pattern, flags in patterns:
            tag = tags[tag_name]
            for match in re.finditer(pattern, text, flags):
                if applied >= info.MARKDOWN_MAX_TAGS:
                    break
                start = buffer.get_iter_at_offset(match.start(1))
                end = buffer.get_iter_at_offset(match.end(1))
                buffer.apply_tag(tag, start, end)
                applied += 1
            if applied >= info.MARKDOWN_MAX_TAGS:
                break

    def on_prefs_key_pressed(self, controller, keyval, keycode, state):
        window = controller.get_widget()
        if keyval == Gdk.KEY_Escape:
            if window is not None:
                window.close()
            return True
        if keyval == Gdk.KEY_F11:
            self.toggle_prefs_fullscreen(window)
            return True
        if keyval in (Gdk.KEY_q, Gdk.KEY_Q) and state & Gdk.ModifierType.CONTROL_MASK:
            if window is not None:
                window.close()
            return True
        return False

    def _update_window_shape(self, window, _pspec=None):
        if window.is_fullscreen():
            window.add_css_class(APP_CLASS_FULLSCREEN)
        else:
            window.remove_css_class(APP_CLASS_FULLSCREEN)

    def toggle_prefs_fullscreen(self, win=None):
        win = win or self.prefs_window
        if win is None:
            return
        if win.is_fullscreen():
            win.unfullscreen()
        else:
            win.fullscreen()

    def on_prefs_fullscreen_clicked(self, *_args):
        window = self.prefs_window
        if window is None:
            return
        if window.is_fullscreen():
            window.unfullscreen()
        else:
            window.fullscreen()

    def _on_prefs_fullscreened(self, window, _pspec):
        if self.prefs_fullscreen_button is None:
            return
        self.prefs_fullscreen_button.set_icon_name(
            ICON_FULLSCREEN_RESTORE if window.is_fullscreen() else ICON_FULLSCREEN
        )

    def on_prefs_close(self, window):
        self.prefs_window = None
        self.prefs_fullscreen_button = None
        return False


    def on_item_setup(self, factory, item):
        item.set_child(NoteRow(self.show_note_menu))

    def on_item_bind(self, factory, item):
        row = item.get_child()
        note = item.get_item()
        if row is not None and note is not None:
            row.bind(note)

    def on_item_unbind(self, factory, item):
        row = item.get_child()
        if row is not None:
            row.unbind()

    def on_store_changed(self, store, position, removed, added):
        if self.sidebar_stack is None or self._loading_notes:
            return
        self.sidebar_stack.set_visible_child_name("list")
        if store.get_n_items() == 0:
            self.switch_to(None)
        elif self.current is None and added > 0:
            # select_item() straight from the items-changed handler (before the row is allocated) crashes GTK 4.18; defer to an idle (g_idle_add_once in C).
            if not self._open_idle_source:
                self._open_idle_source = GLib.idle_add(self._open_first_note_idle)

    def _open_first_note_idle(self):
        self._open_idle_source = 0
        if self.window is None or self.sidebar_stack is None:
            return GLib.SOURCE_REMOVE
        if self.notes.get_n_items() > 0 and self.current is None:
            self.ensure_note_open()
        return GLib.SOURCE_REMOVE

    # Gtk.Popover with plain buttons; Gtk.PopoverMenu + Gio.Menu + GAction was rolled back: the action-muxer path did not open dialogs in a real window, a direct button always works.

    NOTE_MENU_RENAME = 0
    NOTE_MENU_INFO = 1
    NOTE_MENU_DELETE = 2
    MENU_ITEMS = (
        ("Переименовать", NOTE_MENU_RENAME),
        ("Сведения", NOTE_MENU_INFO),
        ("Удалить", NOTE_MENU_DELETE),
    )

    def _build_note_menu(self):
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        for label, item in self.MENU_ITEMS:
            button = Gtk.Button(label=label, css_classes=["flat"])
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", self._on_note_menu_clicked, item)
            box.append(button)
        popover.set_child(box)
        popover.connect("closed", self._on_note_menu_closed)
        return popover

    def show_note_menu(self, button, note):
        if self.note_menu is None:
            self.note_menu = self._build_note_menu()
        self._menu_note = note
        self.note_menu.set_parent(button)
        self.note_menu.popup()

    def _close_note_menu(self):
        if self.note_menu is not None:
            self.note_menu.popdown()

    def _on_note_menu_clicked(self, _button, item):
        if item == self.NOTE_MENU_RENAME:
            self._menu_rename()
        elif item == self.NOTE_MENU_INFO:
            self._menu_info()
        elif item == self.NOTE_MENU_DELETE:
            self._menu_delete()
        self._close_note_menu()

    def _on_note_menu_closed(self, popover):
        if popover.get_parent() is not None:
            popover.unparent()

    def _full_first_line(self, note):
        for line in note.text.splitlines():
            text = line.strip()
            if text:
                return re.sub(r"^#{1,6}\s*", "", text).strip()
        return ""

    def _menu_rename(self):
        note = self._menu_note
        if note is None:
            return
        position = self.find_note(note)
        if position is not None and note is not self.current:
            ok, error = self.save_current()
            if not ok:
                self._show_save_error(error)
                return
            self._open_note(position)
        self._build_rename_dialog(note)

    def _build_rename_dialog(self, note):
        dialog = Adw.Dialog(content_width=info.RENAME_DIALOG_WIDTH)
        dialog.set_title("Переименовать")
        self.rename_dialog = dialog
        dialog.connect("closed", self._on_rename_closed)

        header = Adw.HeaderBar()
        header.props.show_back_button = False
        header.props.show_start_title_buttons = False
        header.props.show_end_title_buttons = False
        header.set_title_widget(
            Gtk.Label(label="Переименовать", css_classes=["title-3"])
        )
        cancel_button = Gtk.Button(label="Отмена", css_classes=["flat"])
        cancel_button.connect("clicked", self._on_dialog_close_clicked, dialog)
        save_button = Gtk.Button(label="Сохранить")
        save_button.add_css_class("suggested-action")
        save_button.add_css_class(APP_CLASS_DIALOG_SAVE)
        for button in (cancel_button, save_button):
            button.set_valign(Gtk.Align.CENTER)
            button.set_size_request(info.DIALOG_BUTTON_WIDTH, info.DIALOG_BUTTON_HEIGHT)
            button.add_css_class(APP_CLASS_DIALOG_FIXED)
            button.add_css_class(APP_CLASS_DIALOG_ANIMATED)
        header.pack_start(cancel_button)
        header.pack_end(save_button)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.add_css_class(APP_CLASS_DIALOG_CONTENT)
        content.set_margin_top(info.RENAME_DIALOG_TOP_PADDING)
        content.set_margin_bottom(info.RENAME_DIALOG_PADDING_V)
        content.set_margin_start(info.RENAME_DIALOG_PADDING_H)
        content.set_margin_end(info.RENAME_DIALOG_PADDING_H)

        caption = Gtk.Label(
            label="Название заметки",
            xalign=0,
            css_classes=["heading", "dialog-caption"],
        )
        full_title = self._full_first_line(note)
        entry = Gtk.Entry(text=full_title, activates_default=True)
        entry.add_css_class(APP_CLASS_DIALOG_ENTRY)
        entry.set_margin_top(10)
        entry.set_placeholder_text("Название заметки")
        content.append(caption)
        content.append(entry)
        toolbar.set_content(content)
        dialog.set_child(toolbar)

        save_button.set_sensitive(bool(entry.get_text().strip()))

        entry.connect("changed", self._on_rename_text_changed, save_button)
        save_button.connect("clicked", self._on_rename_save_clicked,
                            entry, note, dialog)
        entry.connect("activate", self._on_rename_save_clicked,
                      entry, note, dialog)
        dialog.present(self.window)
        entry.grab_focus()
        entry.select_region(0, len(entry.get_text()))

    def _on_rename_text_changed(self, entry, save_button):
        save_button.set_sensitive(bool(entry.get_text().strip()))

    def _on_rename_save_clicked(self, _widget, entry, note, dialog):
        title = entry.get_text().strip()
        if not title:
            return
        if title != self._full_first_line(note):
            self.rename_note(note, title)
        dialog.close()

    def _on_rename_closed(self, dialog):
        if self.rename_dialog is dialog:
            self.rename_dialog = None

    def rename_note(self, note, title):
        if note.text.strip():
            lines = note.text.split("\n")
            for index, line in enumerate(lines):
                if line.strip():
                    lines[index] = title
                    break
            note.text = "\n".join(lines)
        else:
            note.text = title
        note.modified = True
        if note is self.current:
            self.loading = True
            try:
                # The cursor is restored from a TextIter: create_mark()/place_cursor() in PyGObject need a TextIter, not a TextMark.
                insert = self.buffer.get_iter_at_mark(self.buffer.get_insert())
                offset = insert.get_offset()
                start = self.buffer.get_start_iter()
                end = self.buffer.get_end_iter()
                self.buffer.delete(start, end)
                self.buffer.insert(start, note.text)
                offset = min(offset, self.buffer.get_char_count())
                self.buffer.place_cursor(self.buffer.get_iter_at_offset(offset))
            finally:
                self.loading = False
        ok, error = self.save_note(note)
        self.update_status()
        if ok:
            self.toast("Заметка переименована")
        else:
            self.toast(f"Не удалось сохранить заметку: {error or 'ошибка записи'}")

    def _menu_info(self):
        note = self._menu_note
        if note is None:
            return
        dialog = self._build_info_dialog(note)
        dialog.present(self.window)

    def _build_info_dialog(self, note):
        path = os.path.join(info.notes_dir(), note.filename)
        lines, words, chars = self._counts(note.text)
        try:
            size = os.path.getsize(path)
        except OSError:
            size = None
        kind = "Markdown (.md)" if note.filename.endswith(".md") else "Текст (.txt)"

        dialog = Adw.Dialog(content_width=info.INFO_DIALOG_WIDTH)
        dialog.set_title("Сведения о заметке")
        self.info_dialog = dialog
        dialog.connect("closed", self._on_info_closed)

        header = Adw.HeaderBar()
        header.props.show_back_button = False
        header.props.show_start_title_buttons = False
        header.props.show_end_title_buttons = False
        header.set_title_widget(
            Gtk.Label(label="Сведения", css_classes=["title-3"])
        )
        close_button = Gtk.Button(label="Закрыть", css_classes=["flat"])
        close_button.connect("clicked", self._on_dialog_close_clicked, dialog)
        header.pack_end(close_button)

        group = Adw.PreferencesGroup()
        group.add(self._info_row("Файл", note.filename, copyable=True))
        group.add(self._info_row("Тип", kind))
        group.add(self._info_row("Строк", str(lines)))
        group.add(self._info_row("Слов", str(words)))
        group.add(self._info_row("Символов", str(chars)))
        if size is None:
            group.add(self._info_row("Размер", "не сохранён"))
        else:
            group.add(self._info_row("Размер", self._format_bytes(size)))
        group.add(self._info_row("Путь", path))

        page = Adw.PreferencesPage(title="Сведения")
        page.set_margin_top(info.INFO_DIALOG_TOP_PADDING)
        page.add(group)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(page)
        dialog.set_child(toolbar)
        return dialog

    @staticmethod
    def _format_bytes(size):
        size = int(size)
        tail = size % 100
        if 11 <= tail <= 14:
            word = "байт"
        else:
            word = {1: "байт", 2: "байта", 3: "байта", 4: "байта"}.get(tail % 10, "байт")
        return f"{size} {word}"

    def _info_row(self, title, value, copyable=False):
        shown = value
        if len(value) > info.INFO_VALUE_CHARS:
            shown = _ellipsize(value, info.INFO_VALUE_CHARS)
        row = Adw.ActionRow(title=title, subtitle=shown)
        row.set_subtitle_selectable(True)
        if shown != value:
            row.set_tooltip_text(value)
        if copyable:
            button = Gtk.Button(
                icon_name="edit-copy-symbolic",
                tooltip_text="Копировать имя файла",
                valign=Gtk.Align.CENTER,
                css_classes=["flat", APP_CLASS_INFO_COPY],
            )
            button.set_size_request(
                info.INFO_COPY_BUTTON_SIZE, info.INFO_COPY_BUTTON_SIZE
            )
            button.connect("clicked", self._copy_to_clipboard, value)
            row.add_suffix(button)
        return row

    def _copy_to_clipboard(self, _button, text):
        display = Gdk.Display.get_default()
        if display is None:
            return
        display.get_clipboard().set_content(
            Gdk.ContentProvider.new_for_value(text)
        )
        self.toast("Скопировано")

    def _on_info_closed(self, dialog):
        if self.info_dialog is dialog:
            self.info_dialog = None

    def _menu_delete(self):
        note = self._menu_note
        if note is None:
            return
        if self.find_note(note) is None:
            return
        self.delete_note(note)


    def on_selection_changed(self, model, position, n_items):
        if self._syncing_selection or self.buffer is None:
            return
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            self._restore_selection()
            return
        self.switch_to(self._selected_item())

    def _restore_selection(self):
        if self.current is None:
            return
        position = self.find_note(self.current)
        if position is None:
            return
        self._syncing_selection = True
        try:
            self.selection.unselect_all()
            self.selection.select_item(position, True)
        finally:
            self._syncing_selection = False

    def _open_note(self, position):
        note = self.notes.get_item(position)
        if note is None:
            return
        if not self.selection.is_selected(position):
            self.selection.unselect_all()
            self.selection.select_item(position, True)
        self.switch_to(note)

    def _selected_position(self):
        bitset = self.selection.get_selection()
        if bitset.is_empty():
            return Gtk.INVALID_LIST_POSITION
        return bitset.get_minimum()

    def _selected_item(self):
        position = self._selected_position()
        if position == Gtk.INVALID_LIST_POSITION:
            return None
        return self.notes.get_item(position)

    def deselect_note(self):
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        self._syncing_selection = True
        try:
            self.selection.unselect_all()
        finally:
            self._syncing_selection = False
        if self.current is not None:
            self.switch_to(None)

    def ensure_note_open(self):
        if self.notes.get_n_items() == 0:
            self.switch_to(None)
            return
        note = self._find_note_by_filename(self.settings.last_note)
        if note is None:
            note = self.notes.get_item(0)
        position = self.find_note(note)
        self._open_note(position)

    def _find_note_by_filename(self, filename):
        for i in range(self.notes.get_n_items()):
            note = self.notes.get_item(i)
            if note.filename == filename:
                return note
        return None

    def switch_to(self, note):
        self.current = note
        if self.buffer is None:
            return
        if note is not None and self.settings.last_note != note.filename:
            self.settings.last_note = note.filename
            self.flush_settings()
        self._hl_active = False
        self._hl_start_line = -1
        self.loading = True
        self.buffer.set_text(note.text if note else "")
        self.loading = False
        if note is not None:
            self.stack.set_visible_child_name("editor")
            self.delete_button.set_sensitive(True)
        else:
            self.delete_button.set_sensitive(False)
            if self.notes.get_n_items() == 0:
                self.stack.set_visible_child_name("empty")
            else:
                self.stack.set_visible_child_name("idle")
        self.update_status()
        self.update_line_highlight()

    @staticmethod
    def _counts(text):
        text = text or ""
        return (
            text.count("\n") + 1 if text else 0,
            len(text.split()),
            len(text),
        )

    def update_status(self):
        if self.status_label is None:
            return
        if self.current is None:
            self.status_label.set_text("")
            return
        lines, words, chars = self._counts(self.current.text)
        self.status_label.set_text(
            f"Строк: {lines} · Слов: {words} · Символов: {chars}"
        )

    def save_current(self):
        note = self.current
        if note is None or not note.modified:
            return True, None
        return self.save_note(note)

    def _write_file(self, path, text):
        if (not isinstance(path, str) or not path or "\x00" in path
                or not os.path.isabs(path)
                or ".." in path.split(os.sep)
                or os.path.basename(path) in ("", ".", "..")):
            return False, "недопустимый путь файла"
        if os.path.basename(path) != os.path.basename(os.path.normpath(path)):
            return False, "недопустимое имя файла"
        directory = os.path.dirname(path)
        tmp = f"{path}.tmp-{os.getpid()}"
        try:
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
            return True, None
        except (OSError, ValueError, UnicodeError) as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            print(f"Не удалось сохранить {path}: {exc}", file=sys.stderr)
            return False, str(exc)

    def save_note(self, note):
        ok, error = self._write_file(
            os.path.join(info.notes_dir(), note.filename), note.text
        )
        if not ok:
            return False, error
        note.title = derive_title(note.text)
        note.snippet = derive_snippet(note.text)
        note.modified = False
        return True, None

    def on_buffer_changed(self, buf):
        if self.loading or self.current is None:
            return
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        self.current.text = text
        self.current.modified = True
        self.last_edit = time.monotonic()
        self.update_status()


    def on_begin_print(self, operation, context, note):
        text = note.text or " "
        layout = context.create_pango_layout()
        description = Pango.FontDescription.from_string(
            f"{self.settings.font_family} {self.settings.font_size}"
        )
        layout.set_font_description(description)
        layout.set_text(text)
        layout.set_width(
            int((context.get_width() - 2 * info.PRINT_MARGIN) * Pango.SCALE)
        )
        usable = context.get_height() - 2 * info.PRINT_MARGIN
        fallback = max(10, int(self.settings.font_size * 1.4))

        pages = []
        current = []
        used = 0
        text_bytes = text.encode("utf-8")
        line_ranges = []
        for index, line in enumerate(layout.get_lines_readonly()):
            _, logical = line.get_pixel_extents()
            height = max(logical.height, fallback)
            line_ranges.append((line.start_index, line.length))
            if current and used + height > usable:
                pages.append(current)
                current = []
                used = 0
            current.append(index)
            used += height
        if current or not pages:
            pages.append(current)

        self.print_pages = pages
        self.print_line_height = fallback
        self.print_font = description.copy()
        self.print_text = text
        self.print_text_bytes = text_bytes
        self.print_line_ranges = line_ranges
        self.print_width = layout.get_width() / Pango.SCALE
        operation.set_n_pages(len(pages))

    def on_draw_page(self, operation, context, page_nr, note):
        if page_nr >= len(self.print_pages) or self.print_text is None:
            return
        cr = context.get_cairo_context()
        cr.set_source_rgb(*info.PRINT_BG)
        cr.rectangle(0, 0, context.get_width(), context.get_height())
        cr.fill()
        cr.set_source_rgb(*info.PRINT_FG)

        layout = context.create_pango_layout()
        layout.set_font_description(self.print_font)
        layout.set_width(int(self.print_width * Pango.SCALE))
        y = info.PRINT_MARGIN
        ranges = self.print_line_ranges
        data = self.print_text_bytes
        for index in self.print_pages[page_nr]:
            if index >= len(ranges):
                break
            start, length = ranges[index]
            layout.set_text(data[start:start + length].decode("utf-8", "replace"))
            lines = layout.get_lines_readonly()
            if not lines:
                continue
            line = lines[0]
            cr.move_to(info.PRINT_MARGIN, y)
            PangoCairo.show_layout_line(cr, line)
            _, logical = line.get_pixel_extents()
            y += max(logical.height, self.print_line_height)


    def find_note(self, note):
        for i in range(self.notes.get_n_items()):
            if self.notes.get_item(i) is note:
                return i
        return None

    def load_notes(self):
        directory = info.notes_dir()
        error = None
        entries = []
        try:
            os.makedirs(directory, exist_ok=True)
            entries = list(os.scandir(directory))
        except OSError as exc:
            error = f"{exc.strerror or exc}"
            print(f"Не удалось прочитать папку заметок: {exc}", file=sys.stderr)
        self._load_error = error
        bad_names = []
        found = []
        for entry in entries:
            fname = entry.name
            if fname.startswith(".") or not fname.lower().endswith((".md", ".txt")):
                continue
            try:
                fname.encode("utf-8")
            except UnicodeEncodeError:
                bad_names.append(fname)
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                with open(entry.path, "rb") as fh:
                    raw = fh.read()
                modified = entry.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            try:
                text = raw.decode("utf-8")
                damaged = False
            except UnicodeDecodeError:
                text = raw.decode("utf-8", "replace")
                damaged = True
            found.append((modified, fname, text, damaged))
        found.sort(key=lambda item: (-item[0], item[1]))
        warnings = []
        self._loading_notes = True
        try:
            self.notes.remove_all()
            for _modified, fname, text, damaged in found:
                if damaged:
                    warnings.append(fname)
                self.notes.append(Note(fname, text))
        finally:
            self._loading_notes = False
        self._load_warnings = warnings
        if self._load_warnings:
            self._debug("Повреждённая кодировка: " + ", ".join(self._load_warnings))
        if bad_names:
            self._debug(
                f"Пропущены файлы с нечитаемым именем: {len(bad_names)}"
            )


def main():
    app = NotesApplication()
    return app.run(sys.argv)


if __name__ == "__main__":
    main()
