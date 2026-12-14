#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 6: headless-проверка A7 — уникальные имена новых заметок.

Окно не показывается: register(None)+build_window; present только для
раскладки невидимого окна, затем set_visible(False).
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
from gi.repository import GLib  # noqa: E402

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


def main():
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    # существующий на диске файл с именем «второго» кандидата (не в notes)
    open(os.path.join(notes, "zametka-20260101-000000-2.md"), "w", encoding="utf-8").write("на диске\n")

    app = M.NotesApplication()
    app.register(None)  # startup → load_notes (0 заметок; файл на диске подхватится? нет: попадает в notes!
    # На старте файл на диске загрузится в notes — проверим сценарий «файл есть, но не в notes»:
    # уберём его из notes, имитируя «файл появился на диске после загрузки».
    for i in range(app.notes.get_n_items() - 1, -1, -1):
        if app.notes.get_item(i).filename == "zametka-20260101-000000-2.md":
            app.notes.remove(i)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present()
    run_loop(20)
    win.set_visible(False)
    run_loop(150)
    check("старт: notes пуст, окно скрыто",
          app.notes.get_n_items() == 0 and not win.get_visible() and not win.get_mapped())

    # --- 1. Три Ctrl+N в одну «секунду» (strftime замокан)
    real_strftime = time.strftime
    time.strftime = lambda fmt, *a: "20260101-000000"
    try:
        for i in range(3):
            app.on_new_note(None, None)
    finally:
        time.strftime = real_strftime
    names = [app.notes.get_item(i).filename for i in range(app.notes.get_n_items())]
    check("3 Ctrl+N в одну секунду: имена уникальны",
          len(names) == len(set(names)) == 3, str(names))
    # Ожидание: файл zametka-20260101-000000-2.md на диске занят → первая заметка -2? 
    # Проверяем: 1-я = -3 (т.к. -2 занят на диске), 2-я = -4?, 3-я = -5?
    # На самом деле: кандидат -2 занят exists → -3; потом -3 занят в notes → -4; потом -4 в notes → -5.
    check("учтён файл на диске (-2 занят) и уже созданные заметки: базовое, -3, -4",
          sorted(names) == sorted([
              "zametka-20260101-000000.md",
              "zametka-20260101-000000-3.md",
              "zametka-20260101-000000-4.md",
          ]), str(sorted(names)))
    check("в notes нет дублей filename",
          len(names) == len(set(names)), str(names))

    # --- 2. Сохранение не теряет заметки (разные файлы на диске)
    for i, note in enumerate([app.notes.get_item(k) for k in range(app.notes.get_n_items())]):
        note.text = f"заметка {i}"
        app.save_note(note)
    disk = [f for f in sorted(os.listdir(notes)) if f.startswith("zametka-20260101")]
    check("на диске 4 файла (включая бывший -2) — без потерь", len(disk) == 4, str(disk))
    contents = {f: open(os.path.join(notes, f), encoding="utf-8").read() for f in disk}
    check("содержимое файлов разное (не перезаписаны)", len(set(contents.values())) == 4, str(contents))
    check("бывший -2.md не перезаписан", contents["zametka-20260101-000000-2.md"] == "на диске\n")

    # --- 3. Обычная (не замоканная) секунда даёт базовое имя
    time.strftime = lambda fmt, *a: "20260102-120000"
    try:
        app.on_new_note(None, None)
    finally:
        time.strftime = real_strftime
    newest = app.notes.get_item(0)
    check("новая секунда → базовое имя без суффикса",
          newest.filename == "zametka-20260102-120000.md", newest.filename)

    # --- 4. Повторная проверка _unique_note_filename напрямую
    app.notes.insert(0, M.Note("x.md", ""))
    check("_unique_note_filename: занятое в notes → -2",
          app._unique_note_filename("x.md") == "x-2.md", app._unique_note_filename("x.md"))
    check("_unique_note_filename: свободное → как есть",
          app._unique_note_filename("y.md") == "y.md", app._unique_note_filename("y.md"))

    check("окно не показано (итог)", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
