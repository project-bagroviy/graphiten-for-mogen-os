#!/usr/bin/env python3
"""ШАГ 20: пустой старт и ширина редактора (регрессия критиков №3).

* окно, собранное при пустой папке заметок, сразу показывает «Пока пусто»
  (on_store_changed для пустого стора не вызывается);
* текст пустого состояния не ссылается на несуществующую кнопку «+»;
* ширина редактора ловится через do_size_allocate (notify::width у Gtk.Widget
  в GTK4 нет — сигнал мёртвый);
* иконка сворачивания различается по состоянию и стороне панели.
"""
import os
import sys
import time

sys.path.insert(0, os.environ.get("GRAPHITEN_TEST_SRC", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")))
os.environ["GRAPHITEN_UNIQUE"] = "0"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402

if os.environ.get("GDK_BACKEND") != "broadway":
    raise SystemExit(
        "ОТКАЗ: тесты запускаются только с GDK_BACKEND=broadway (tests/run_all.sh)"
    )

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))


def pump(ms):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.002)


def walk(root):
    out, stack = [], [root]
    while stack:
        w = stack.pop()
        out.append(w)
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    return out


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    # пустая папка заметок: убедиться, что заметок нет
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    for name in os.listdir(notes):
        if name.lower().endswith((".md", ".txt")):
            os.remove(os.path.join(notes, name))
    app.load_notes()
    app.notes.remove_all()
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); pump(30); win.set_visible(False); pump(80)
    # Пожелание пользователя: подсказки в сайдбаре нет — при 0 заметках
    # сайдбар просто пуст (страница "list" без элементов); приглашение
    # «Нет заметок / Создать заметку» — только в центре редактора.
    check("1 старт с пустой папкой: сайдбар — пустой список (list), без «Пока пусто»",
          app.sidebar_stack.get_visible_child_name() == "list"
          and not any(type(w).__name__ == "StatusPage" for w in walk(app.sidebar_toolbar)),
          str(app.sidebar_stack.get_visible_child_name()))
    pages = [w for w in walk(app.stack) if type(w).__name__ == "StatusPage"]
    titles = [p.get_title() for p in pages]
    descs = [p.get_description() for p in pages]
    check("2 центр: «Нет заметок» / «Создайте новую заметку…» (приглашение только здесь)",
          "Нет заметок" in titles and any("Создайте" in d for d in descs),
          f"{titles} / {descs}")
    src_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "main.py")
    if os.environ.get("GRAPHITEN_TEST_SRC"):
        src_path = os.path.join(os.environ["GRAPHITEN_TEST_SRC"], "main.py")
    src = open(src_path, encoding="utf-8").read()
    check("3 в коде нет connect('notify::width') — мёртвый сигнал",
          'connect("notify::width"' not in src)
    check("4 EditorPane: ширина ловится через hadjustment page-size (не do_size_allocate/notify::width)",
          "def track_scrolled" in src and 'connect("notify::width"' not in src
          and "def do_size_allocate" not in src)
    # добавить заметку → сайдбар становится list, ширина редактора пересчитывается
    n = M.Note("w.md", "# Заголовок\nтекст")
    app.notes.append(n)
    app.switch_to(n)
    pump(80)
    check("5 после добавления заметки сайдбар показывает list",
          app.sidebar_stack.get_visible_child_name() == "list")
    check("6 do_window_removed подключён (уборка окна при закрытии)",
          "def do_window_removed" in src)
    # иконка сворачивания по состоянию и стороне
    for side in ("left", "right"):
        app.set_setting("sidebar_position", side)
        app.set_setting("sidebar_collapsed", False)
        app.apply_collapsed(animate=False)
        pump(20)
        revealed_icon = app.collapse_button.get_icon_name()
        app.set_setting("sidebar_collapsed", True)
        app.apply_collapsed(animate=False)
        pump(20)
        collapsed_icon = app.collapse_button.get_icon_name()
        check(f"7[{side}] иконка сворачивания различается по состоянию",
              revealed_icon != collapsed_icon, f"{revealed_icon} / {collapsed_icon}")
    # ширина редактора: после сворачивания сайдбара поля колонки пересчитаны
    app.set_setting("sidebar_collapsed", False)
    app.apply_collapsed(animate=False)
    pump(120)
    win.present(); pump(200)
    app.set_setting("editor_width", "narrow")
    pump(100)
    app.set_setting("sidebar_collapsed", True)
    app.apply_collapsed(animate=False)
    pump(200)
    # Поля КОЛОНКИ — у TextView (слева/справа); рамка редактора остаётся на
    # всю ширину (скроллбар/счётчик у правого края окна).
    check("8 после сворачивания сайдбара поле колонки пересчитано (narrow → text left margin > inner)",
          app._editor_margin > 0
          and app.text_view.get_left_margin() == app._editor_margin + info.EDITOR_MARGIN_INNER
          and app.text_view.get_right_margin() == app._editor_margin + info.EDITOR_MARGIN_INNER
          and app.editor_box.get_margin_start() == 0,
          f"_editor_margin={app._editor_margin} left={app.text_view.get_left_margin()} frame_margin={app.editor_box.get_margin_start()}")
    win.set_visible(False)
    pump(80)
    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep20_empty_startup: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
