#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 3: headless-проверка A1+A9 (HANDLES_OPEN, do_open, нормализация Gio.File→путь).

Окно НЕ показывается: register(None)+build_window; present() только на
невидимом окне для раскладки и сразу set_visible(False); app.run не
вызывается. Проверки:
- flags содержат HANDLES_OPEN (unique и NON_UNIQUE);
- do_open(Gio.File) → возвращает True, окно показано (visible + _apply_window_state),
  viewer создан, _opened_from_cli=True;
- несколько файлов → viewer последнего, окно не пересоздано;
- несуществующий файл → тост, viewer не создан;
- file:// URI → нормализуется в путь;
- .png → системное приложение (open_file_external вызывается с путём);
- _on_open_signal при не-remote (is_remote()==False) — no-op (не дублирует);
- do_activate после do_open не пересоздаёт окно и не открывает последнюю заметку.
"""
import os
import sys
import time

import os as _os
# Защита от случайного показа окон на реальном дисплее пользователя:
# тесты вызывают present(), поэтому работают только на broadway-дисплее
# (tests/run_all.sh поднимает свой gtk4-broadwayd). Если GDK_BACKEND не
# broadway — тест отказывается запускаться.
if _os.environ.get("GDK_BACKEND") != "broadway":
    raise SystemExit(
        "ОТКАЗ: тесты запускаются только с GDK_BACKEND=broadway "
        "(используйте tests/run_all.sh; окна на реальном дисплее недопустимы)"
    )
sys.path.insert(0, os.environ.get("GRAPHITEN_TEST_SRC", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")))
os.environ["GRAPHITEN_UNIQUE"] = "0"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gio, GLib  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))


def run_loop(ms):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def pump(ms):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.002)


def main():
    base = os.path.expanduser("~")
    docs = os.path.join(base, "docs")
    os.makedirs(docs, exist_ok=True)
    md1 = os.path.join(docs, "a.md")
    py2 = os.path.join(docs, "b.py")
    png3 = os.path.join(docs, "pic.png")
    open(md1, "w", encoding="utf-8").write("# Привет\nтело")
    open(py2, "w", encoding="utf-8").write("def f():\n    pass\n")
    open(png3, "wb").write(b"\x89PNG\r\n\x1a\n")
    missing = os.path.join(docs, "nope.md")

    app = M.NotesApplication()
    check("flags: HANDLES_OPEN выставлен (NON_UNIQUE)",
          bool(app.get_flags() & Gio.ApplicationFlags.HANDLES_OPEN), str(app.get_flags()))
    app.register(None)
    # Заметка на диске (как будто приложение уже работало)
    os.makedirs(info.notes_dir(), exist_ok=True)
    open(os.path.join(info.notes_dir(), "zametka-1.md"), "w", encoding="utf-8").write("заметка на диске\n")
    app.load_notes()
    check("load_notes: заметка загружена", app.notes.get_n_items() == 1, str(app.notes.get_n_items()))

    ext_calls = []
    orig_external = app.open_file_external
    app.open_file_external = lambda t: (ext_calls.append(t), None)[1]

    # --- (a) один .md через Gio.File ---
    res = app.do_open([Gio.File.new_for_path(md1)], 1, "")
    check("(a) do_open вернул True", res is True, repr(res))
    check("(a) окно создано и показано (visible=True)", app.window is not None and app.window.get_visible(),
          f"win={app.window is not None} visible={app.window.get_visible() if app.window else None}")
    check("(a) _opened_from_cli=True", app._opened_from_cli is True)
    # ШАГ 10: чтение файла для просмотрщика асинхронное — даём колбэку отработать.
    pump(200)
    check("(a) viewer_dialog создан", getattr(app, "viewer_dialog", None) is not None)
    check("(a) тема применена (CSS-провайдеры темы есть)", app.themes is not None)
    check("(a) стек редактора: открыта последняя заметка (ensure_note_open)",
          app.current is not None and app.stack.get_visible_child_name() == "editor",
          f"current={getattr(app.current, 'filename', None)} stack={app.stack.get_visible_child_name()}")
    # скрываем окно (как «не показывать на экране»)
    app.window.set_visible(False)
    run_loop(100)
    check("(a) окно скрыто: visible=False/mapped=False",
          not app.window.get_visible() and not app.window.get_mapped())
    first_win = app.window

    # --- (b) несколько файлов: .md и .py ---
    res2 = app.do_open([Gio.File.new_for_path(md1), Gio.File.new_for_path(py2)], 2, "")
    check("(b) do_open(2 файла) вернул True и окно не пересоздано",
          res2 is True and app.window is first_win, f"res={res2} same_win={app.window is first_win}")
    pump(300)
    viewer = getattr(app, "viewer_dialog", None)
    check("(b) viewer создан для последнего файла (.py)", viewer is not None)
    if viewer is not None and app.viewer_title_label is not None and app.viewer_text_view is not None:
        title_label = app.viewer_title_label
        text_view = app.viewer_text_view
        check("(b) viewer показывает последний файл (b.py): заголовок и текст",
              title_label.get_text() == "b.py" and "def f()" in text_view.get_buffer().props.text,
              f"title={title_label.get_text()!r}")
    app.window.set_visible(False)
    run_loop(80)

    # --- (c) несуществующий файл ---
    before = getattr(app, "viewer_dialog", None)
    toasts = []
    orig_toast = app.toast
    app.toast = lambda text: (toasts.append(text), orig_toast(text))[0]
    app.do_open([Gio.File.new_for_path(missing)], 1, "")
    check("(c) несуществующий: тост «Файл не найден…»", any("не найден" in t.lower() for t in toasts), str(toasts))
    check("(c) несуществующий: viewer не пересоздан", getattr(app, "viewer_dialog", None) is before)
    app.window.set_visible(False)
    run_loop(80)

    # --- (d) .png → системное приложение (open_file_external с путём) ---
    ext_calls.clear()
    app.open_file_in_viewer(Gio.File.new_for_path(png3))
    check("(d) .png → open_file_external(путь)", ext_calls == [png3], str(ext_calls))
    app.window.set_visible(False)

    # --- (e) file:// URI ---
    app.viewer_dialog = None
    app._viewer_request = None
    app.open_file_in_viewer("file://" + md1)
    pump(200)
    check("(e) file:// URI → путь нормализован, viewer создан", app.viewer_dialog is not None)
    app.viewer_dialog = None
    app._viewer_request = None
    app.open_file_in_viewer(md1)  # и просто путь
    pump(200)
    check("(e2) путь-строка → viewer создан", app.viewer_dialog is not None)
    app.window.set_visible(False)

    # --- (f) _on_open_signal при не-remote: no-op ---
    app.viewer_dialog = None
    app._viewer_request = None
    check("(f) get_is_remote() == False в локальном запуске", app.get_is_remote() is False)
    app._on_open_signal(app, [Gio.File.new_for_path(md1)], 1, "")
    check("(f) _on_open_signal (не remote): viewer не создан (без дублей)", app.viewer_dialog is None)

    # --- (g) do_activate после do_open: окно не пересоздано ---
    app.window.set_visible(False)
    run_loop(80)
    win_before = app.window
    app.do_activate()
    check("(g) do_activate после do_open: окно то же и показано",
          app.window is win_before and app.window.get_visible())
    app.window.set_visible(False)
    run_loop(80)

    # --- (h) HANDLES_OPEN + DEFAULT_FLAGS (unique) ---
    os.environ["GRAPHITEN_UNIQUE"] = "1"
    app2 = M.NotesApplication()
    # DEFAULT_FLAGS == 0 (это набор флагов «по умолчанию»), поэтому проверяем:
    # HANDLES_OPEN есть, а NON_UNIQUE и IS_SERVICE — нет.
    f = app2.get_flags()
    check("(h) unique: HANDLES_OPEN есть, NON_UNIQUE/IS_SERVICE нет",
          bool(f & Gio.ApplicationFlags.HANDLES_OPEN)
          and not (f & Gio.ApplicationFlags.NON_UNIQUE)
          and not (f & Gio.ApplicationFlags.IS_SERVICE),
          str(f))
    os.environ["GRAPHITEN_UNIQUE"] = "0"

    # --- (i) _file_path ---
    check("(i) _file_path(Gio.File) → путь", M.NotesApplication._file_path(Gio.File.new_for_path(md1)) == md1)
    check("(i) _file_path('file://…') → путь", M.NotesApplication._file_path("file://" + md1) == md1)
    check("(i) _file_path(путь) → путь", M.NotesApplication._file_path(md1) == md1)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
