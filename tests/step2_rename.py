#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 2: headless-проверка A2 (rename_note: TextIter вместо TextMark) + диалог переименования.

Окно НЕ показывается: register(None)+build_window на невидимом окне; present()
только чтобы Gtk разложил невидимое окно, затем set_visible(False).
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


def make_note(app, filename, text):
    note = M.Note(filename, text)
    app.notes.insert(0, note)
    return note


def cursor_offset(app):
    it = app.buffer.get_iter_at_mark(app.buffer.get_insert())
    return it.get_offset()


def main():
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present()
    pump(20)
    win.set_visible(False)
    pump(250)
    notes_dir = app.notes_dir if hasattr(app, "notes_dir") else None
    import info as info_mod
    # do_startup не вызывался → load_notes не читал; подключим те же сигналы,
    # нужные для переименования (settings.save пишется в isolated HOME).
    print("notes_dir:", info_mod.notes_dir())
    os.makedirs(info_mod.notes_dir(), exist_ok=True)

    # --- 1. rename текущей заметки, курсор в конце ---
    n1 = make_note(app, "a.md", "# Старый заголовок\nвторая строка\nтретья")
    app.switch_to(n1)
    app.buffer.place_cursor(app.buffer.get_end_iter())
    off_before = cursor_offset(app)
    app.rename_note(n1, "Новый заголовок")
    check("1. первая строка заменена", n1.text.split("\n")[0] == "Новый заголовок", repr(n1.text))
    check("1. прочие строки сохранены", n1.text.endswith("вторая строка\nтретья"), repr(n1.text))
    check("1. title/snippet пересчитаны", n1.title == "Новый заголовок", f"title={n1.title!r} snippet={n1.snippet!r}")
    check("1. modified=False после save", n1.modified is False)
    disk = open(os.path.join(info_mod.notes_dir(), "a.md"), encoding="utf-8").read()
    check("1. файл на диске обновлён", disk == n1.text, repr(disk[:40]))
    off_after = cursor_offset(app)
    check("1. курсор на том же offset (текст короче — клампится, не падает)",
          off_after <= app.buffer.get_char_count(), f"{off_before}→{off_after} char_count={app.buffer.get_char_count()}")
    check("1. буфер совпадает с note.text",
          app.buffer.get_text(app.buffer.get_start_iter(), app.buffer.get_end_iter(), True) == n1.text)

    # --- 2. rename текущей заметки, курсор в середине (offset 5) ---
    n2 = make_note(app, "b.md", "Привет, мир\nвторая строка")
    app.switch_to(n2)
    app.buffer.place_cursor(app.buffer.get_iter_at_offset(5))
    check("2. курсор до: 5", cursor_offset(app) == 5)
    app.rename_note(n2, "ПРИВЕТ")
    check("2. первая строка заменена", n2.text.split("\n")[0] == "ПРИВЕТ", repr(n2.text[:30]))
    check("2. курсор остался на offset 5", cursor_offset(app) == 5, f"offset={cursor_offset(app)}")
    check("2. loading сброшен", app.loading is False)

    # --- 3. rename не-текущей заметки: буфер и текущая не затронуты ---
    app.switch_to(n2)
    n3 = make_note(app, "c.md", "Третья\nещё")
    cur_text_before = app.buffer.get_text(app.buffer.get_start_iter(), app.buffer.get_end_iter(), True)
    app.rename_note(n3, "Третья новая")
    check("3. не-текущая заметка переименована", n3.text == "Третья новая\nещё", repr(n3.text))
    check("3. текущая не изменилась", app.current is n2 and app.buffer.get_text(
        app.buffer.get_start_iter(), app.buffer.get_end_iter(), True) == cur_text_before)
    check("3. файл c.md создан", os.path.exists(os.path.join(info_mod.notes_dir(), "c.md")))

    # --- 4. rename активной заметки (она же текущая) через меню ---
    n4 = make_note(app, "d.md", "Четвёртая заметка\nс телом")
    app.switch_to(n4)
    app._menu_note = n4
    app._menu_rename()
    pump(100)
    dlg = getattr(app, "rename_dialog", None)
    check("4. диалог переименования создан", dlg is not None)
    entry = None
    stack = [dlg]
    while stack:
        w = stack.pop()
        if hasattr(w, "get_text") and type(w).__name__ == "Entry":
            entry = w
            break
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    check("4. в диалоге есть entry с текущим заголовком", entry is not None and entry.get_text() == "Четвёртая заметка",
          f"entry={entry.get_text() if entry else None!r}")
    check("4. диалог открыт (present → child set)", dlg.get_child() is not None)
    # Закрытие после показа: dialog.close() ДО present() в headless ничего не делает.
    from gi.repository import Adw as _Adw
    can_close = _Adw.Dialog.get_property is not None
    check("4. Adw.Dialog: can-close по умолчанию (Esc закрывает)", dlg.get_can_close() if hasattr(dlg, "get_can_close") else True,
          f"can_close={dlg.get_can_close() if hasattr(dlg, 'get_can_close') else 'n/a'}")
    if entry is not None:
        entry.set_text("   Переименовано из диалога   ")
        entry.emit("activate")
        pump(100)
        check("4. Enter (activate) → заголовок изменён и strip", n4.text.split("\n")[0] == "Переименовано из диалога",
              repr(n4.text[:40]))
        pump(400)
        check("4. диалог закрыт после Enter (get_root() is None / невидим)",
              dlg.get_root() is None or not dlg.get_visible(), f"root={dlg.get_root()} visible={dlg.get_visible()}")
    # --- 5. пустой ввод в диалоге ---
    n5 = make_note(app, "e.md", "Пятая заметка")
    app.switch_to(n5)
    app._menu_note = n5
    app._menu_rename()
    pump(100)
    dlg5 = app.rename_dialog
    entry5 = None
    stack = [dlg5]
    while stack:
        w = stack.pop()
        if hasattr(w, "get_text") and type(w).__name__ == "Entry":
            entry5 = w
            break
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    def find_button(dialog, label):
        st = [dialog]
        while st:
            w = st.pop()
            if type(w).__name__ == "Button" and getattr(w, "get_label", None) and w.get_label() == label:
                return w
            c = w.get_first_child()
            while c is not None:
                st.append(c)
                c = c.get_next_sibling()
        return None

    entry5.set_text("   ")
    pump(50)
    save5 = find_button(dlg5, "Сохранить")
    check("5. пустой ввод: кнопка «Сохранить» неактивна",
          save5 is not None and not save5.get_sensitive())
    check("5. непустой ввод: кнопка снова активна",
          (entry5.set_text("Имя"), pump(50), save5.get_sensitive())[2] is True)
    entry5.set_text("   ")
    pump(50)
    entry5.emit("activate")  # Enter при пустом вводе — no-op
    pump(100)
    check("5. пустой ввод: заметка не переименована", n5.text == "Пятая заметка", repr(n5.text))
    check("5. пустой ввод: заметка не помечена modified", n5.modified is False)
    check("5. пустой ввод: диалог НЕ закрывается (шаг 12)",
          dlg5.get_root() is not None and dlg5.get_visible(), f"root={dlg5.get_root()} visible={dlg5.get_visible()}")
    check("5. пустой ввод: кнопка «Сохранить» остаётся неактивной", not save5.get_sensitive())
    # закрываем вручную, чтобы не мешать следующим сценариям
    close5 = find_button(dlg5, "Отмена")
    if close5 is not None:
        close5.emit("clicked")
    pump(300)
    check("5. после Отмены диалог закрыт и rename_dialog сброшен",
          dlg5.get_root() is None or not dlg5.get_visible(), f"root={dlg5.get_root()}")
    check("5. rename_dialog сброшен по closed (шаг 12)", app.rename_dialog is None,
          str(app.rename_dialog))

    # --- 5b. Отмена (кнопка) ---
    n5b = make_note(app, "e2.md", "Шестая до отмены")
    app.switch_to(n5b)
    app._menu_note = n5b
    app._menu_rename()
    pump(100)
    dlg5b = app.rename_dialog
    # ищем кнопку «Отмена»
    cancel = None
    stack = [dlg5b]
    while stack:
        w = stack.pop()
        if type(w).__name__ == "Button" and getattr(w, "get_label", None) and w.get_label() == "Отмена":
            cancel = w
            break
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    check("5b. кнопка «Отмена» найдена", cancel is not None)
    cancel.emit("clicked")
    pump(400)
    check("5b. Отмена: текст не изменён", n5b.text == "Шестая до отмены", repr(n5b.text))
    check("5b. Отмена: диалог закрыт", dlg5b.get_root() is None or not dlg5b.get_visible(),
          f"root={dlg5b.get_root()} visible={dlg5b.get_visible()}")

    # --- 5c. длинный текст в entry (ввод не обрезается полем) ---
    n5c = make_note(app, "e3.md", "Седьмая")
    app.switch_to(n5c)
    app._menu_note = n5c
    app._menu_rename()
    pump(100)
    dlg5c = app.rename_dialog
    entry5c = None
    stack = [dlg5c]
    while stack:
        w = stack.pop()
        if hasattr(w, "get_text") and type(w).__name__ == "Entry":
            entry5c = w
            break
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    big = "Ж" * 200
    entry5c.set_text(big)
    entry5c.emit("activate")
    pump(400)
    check("5c. длинный ввод: заметка сохранена целиком", n5c.text == big, f"len={len(n5c.text)}")
    check("5c. длинный ввод: title обрезан", len(n5c.title) <= info_mod.MAX_TITLE + 1, f"len(title)={len(n5c.title)}")

    # --- 6. длинный заголовок и «#» ---
    n6 = make_note(app, "f.md", "шестая")
    app.switch_to(n6)
    long_title = "Очень длинный заголовок " * 10
    app.rename_note(n6, long_title)
    check("6. длинный заголовок обрезан в title (<= MAX_TITLE+1)", len(n6.title) <= info_mod.MAX_TITLE + 1,
          f"len={len(n6.title)} title={n6.title[-15:]!r}")
    check("6. в тексте строка — полная (не обрезана)", n6.text.split("\n")[0] == long_title)
    n7 = make_note(app, "g.md", "текст")
    app.switch_to(n7)
    app.rename_note(n7, "# с решёткой")
    check("6. «#» в начале: derive_title убирает маркер", n7.title == "с решёткой", repr(n7.title))

    # --- 7. многострочный? (entry однострочный; прямой rename_note с \n) ---
    n8 = make_note(app, "h.md", "восьмая")
    app.switch_to(n8)
    app.rename_note(n8, "строка1\nстрока2")
    check("7. rename_note с \\n в заголовке не падает", "\n" in n8.text, repr(n8.text))

    # --- 8. rename_note при пустом буфере ---
    n9 = make_note(app, "i.md", "")
    app.switch_to(n9)
    app.rename_note(n9, "Имя пустой")
    check("8. пустая заметка → текст = имя", n9.text == "Имя пустой", repr(n9.text))
    check("8. курсор валиден (на offset 0..len)", 0 <= cursor_offset(app) <= app.buffer.get_char_count(),
          f"offset={cursor_offset(app)}")

    # --- 9. окно не показано ---
    check("9. окно не показано (visible=False, mapped=False)",
          not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
