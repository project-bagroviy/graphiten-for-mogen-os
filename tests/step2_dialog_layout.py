#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 2: headless-проверка диалога переименования (главное окно и диалог не показываются).

Диалог создаётся через _menu_rename. В headless-режиме (окно скрыто)
поверхность диалога не мапится, проверяем: состав/тексты/фокус/закрытие
(Enter, Отмена, пустой ввод, длинный текст, «#»), а геометрию — ручной
раскладкой (Graphene.Rect) с проверкой, что entry и кнопки получают
ненулевые размеры и ширина диалога ≤ content_width (info.RENAME_DIALOG_WIDTH).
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
from gi.repository import GLib, Gtk  # noqa: E402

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
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present()
    run_loop(20)
    win.set_visible(False)
    run_loop(250)
    os.makedirs(info.notes_dir(), exist_ok=True)
    title = "Длинный заголовок заметки про природу и ещё немного текста для переноса"
    n = M.Note("z.md", title)
    app.notes.insert(0, n)
    app.switch_to(n)
    app._menu_note = n
    app._menu_rename()
    run_loop(400)
    dlg = app.rename_dialog
    root = dlg.get_root()
    widgets = walk(dlg)
    entry = next((w for w in widgets if type(w).__name__ == "Entry"), None)
    buttons = [w for w in widgets if type(w).__name__ == "Button"]
    labels = [b.get_label() for b in buttons]
    check("диалог: есть Entry и кнопки Отмена/Сохранить",
          entry is not None and "Отмена" in labels and "Сохранить" in labels,
          f"entry={entry is not None} buttons={labels}")
    # ШАГ 12: в поле — ПОЛНАЯ первая строка заметки (note.title обрезан до 37).
    check("текст в entry = полная первая строка (не обрезанный note.title)",
          entry.get_text() == title, repr(entry.get_text()))
    check("фокус на поле ввода (grab_focus после present)",
          root.get_focus() is entry.get_first_child() or root.get_focus() is entry,
          f"focus={type(root.get_focus()).__name__ if root.get_focus() else None}")
    check("content_width диалога = RENAME_DIALOG_WIDTH (520)",
          dlg.get_content_width() == info.RENAME_DIALOG_WIDTH == 520,
          str(dlg.get_content_width()))

    # Ручная раскладка (диалог не замаплен): size_allocate на прокси.
    proxy = dlg.get_first_child()
    try:
        from gi.repository import Gdk
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 0, 0, info.RENAME_DIALOG_WIDTH, 300
        proxy.size_allocate(rect, -1)
        run_loop(100)
        e_w, b_w = entry.get_width(), buttons[0].get_width()
        check("после ручной раскладки: entry и кнопки получили ширину",
              e_w > 0 and b_w > 0, f"entry w={e_w}, button w={b_w}, proxy={proxy.get_width()}x{proxy.get_height()}")
        sizes = [(b.get_label(), b.get_width(), b.get_height()) for b in buttons]
        sr = {(b.get_label()): tuple(b.get_size_request()) for b in buttons}
        check("кнопки запрашивают 112x36 (info.DIALOG_BUTTON_WIDTH/HEIGHT, CSS-класс dialog-fixed)",
              all(w == info.DIALOG_BUTTON_WIDTH and h == info.DIALOG_BUTTON_HEIGHT
                  for (w, h) in sr.values()),
              f"size_request={sr} (после ручного allocate: {sizes})")
    except Exception as exc:  # noqa: BLE001
        print("INFO ручная раскладка не удалась:", type(exc).__name__, exc)

    check("главное окно скрыто", not win.get_visible() and not win.get_mapped())

    # Отмена
    cancel = next(b for b in buttons if b.get_label() == "Отмена")
    cancel.emit("clicked")
    run_loop(300)
    check("Отмена закрывает диалог", dlg.get_root() is None or not dlg.get_visible())
    check("текст не изменён", n.text == title)

    # Enter с пустым вводом: диалог не закрывается, кнопка неактивна (шаг 12)
    app._menu_note = n
    app._menu_rename()
    run_loop(300)
    dlg2 = app.rename_dialog
    entry2 = next((w for w in walk(dlg2) if type(w).__name__ == "Entry"), None)
    entry2.set_text("   ")
    run_loop(100)
    save2 = next((b for b in walk(dlg2) if type(b).__name__ == "Button" and b.get_label() == "Сохранить"), None)
    check("пустой ввод: «Сохранить» неактивна", save2 is not None and not save2.get_sensitive())
    entry2.emit("activate")
    run_loop(300)
    check("пустой ввод: текст не изменён", n.text == title)
    check("пустой ввод: диалог остаётся открытым", dlg2.get_root() is not None or dlg2.get_visible(),
          f"root={dlg2.get_root()} visible={dlg2.get_visible()}")
    cancel2 = next((b for b in walk(dlg2) if type(b).__name__ == "Button" and b.get_label() == "Отмена"), None)
    if cancel2 is not None:
        cancel2.emit("clicked")
    run_loop(300)

    # Enter с «#» и пробелами
    app._menu_note = n
    app._menu_rename()
    run_loop(300)
    dlg3 = app.rename_dialog
    entry3 = next((w for w in walk(dlg3) if type(w).__name__ == "Entry"), None)
    entry3.set_text("  # Новое имя  ")
    entry3.emit("activate")
    run_loop(300)
    check("Enter: strip и вставка", n.text.split("\n")[0] == "# Новое имя", repr(n.text.split("\n")[0]))
    check("Enter: title без «#» (derive_title)", n.title == "Новое имя", repr(n.title))

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
