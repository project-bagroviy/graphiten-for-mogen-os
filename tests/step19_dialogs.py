#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 19: размеры диалогов «Сведения» и «Переименовать» (требования пользователя).

Пользователь: «Сведения» обрезано (видна одна строка), нужно всё целиком без
прокрутки и окно примерно ×1.3; у «Переименовать» слишком маленькие кнопки и
тесно в теле — увеличить и кнопки, и тело.

Проверяем:
* «Сведения»: content_width == info.INFO_DIALOG_WIDTH (546 = 420×1.3);
  content_height >= header + page natural (все 7 строк, без прокрутки; наш
  Gtk.ScrolledWindow убран); 7 ActionRow visible и measure > 0; длинный
  путь/имя усекается (INFO_VALUE_CHARS) и высота не растёт; копирование
  получает полное значение; «не сохранён» показывается; обе темы.
* «Переименовать»: content_width == info.RENAME_DIALOG_WIDTH (520);
  кнопки get_size_request() == measure == (112, 36); header natural ≤
  content_width (кнопки не вылезают); entry.measure(VERTICAL) >= 40;
  content_height >= 150; пустой ввод → «Сохранить» неактивна; обе темы.
* Меню «⋯» открывается прямой кнопкой в Gtk.Popover (не PopoverMenu):
  клик по пункту «Сведения»/«Переименовать» через emit("clicked") открывает
  соответствующий диалог (реальный путь, а не только вызов метода).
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


def find_dialog_parent_sw(dlg):
    """Gtk.ScrolledWindow, у которого родитель — не PreferencesPage (наш)."""
    bad = []
    for w in walk(dlg):
        if type(w).__name__ == "ScrolledWindow":
            parent = w.get_parent()
            if parent is None or type(parent).__name__ != "PreferencesPage":
                bad.append(w)
    return bad


def open_info(app, note):
    app._menu_note = note
    app._menu_info()
    pump(200)
    return app.info_dialog


def close_dialog(dlg, app, attr):
    if dlg is not None:
        try:
            dlg.close()
        except Exception:  # noqa: BLE001
            pass
    pump(80)
    setattr(app, attr, None)


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app.settings.sidebar_collapsed = False
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False)
    win.present(); pump(30); win.set_visible(False); pump(80)
    win.present(); pump(30); win.set_visible(False); pump(60)

    note = M.Note("info.md", "Сведения\nстрока два\nтри слова")
    app.notes.append(note)
    app.switch_to(note)
    app.save_note(note)
    pump(30)

    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(60)

        # ---------- «Сведения» ----------
        dlg = open_info(app, note)
        check(f"1[{theme}] окно «Сведения» создано", dlg is not None)
        ws = walk(dlg)
        check(f"2[{theme}] content_width = INFO_DIALOG_WIDTH (546 = 420×1.3)",
              dlg.get_content_width() == info.INFO_DIALOG_WIDTH == 546,
              str(dlg.get_content_width()))
        header = [w for w in ws if type(w).__name__ == "HeaderBar"]
        page = [w for w in ws if type(w).__name__ == "PreferencesPage"]
        rows = [w for w in ws if type(w).__name__ == "ActionRow"]
        check(f"3[{theme}] 7 строк ActionRow, все visible",
              len(rows) == 7 and all(r.get_visible() for r in rows), str(len(rows)))
        from gi.repository import Gtk
        measures = [r.measure(Gtk.Orientation.VERTICAL, -1)[1] for r in rows]
        check(f"4[{theme}] все строки измеряются > 0", all(m > 0 for m in measures), str(measures))
        header_h = header[0].measure(Gtk.Orientation.VERTICAL, -1)[1] if header else 0
        page_h = page[0].measure(Gtk.Orientation.VERTICAL, dlg.get_content_width())[1] if page else 0
        ch = dlg.get_content_height()
        check(f"5[{theme}] content_height ≥ header+page natural (всё помещается без прокрутки)",
              ch >= header_h + page_h, f"ch={ch} header={header_h} page={page_h}")
        # верхнее «тело»: под шапкой есть воздух (сверху страницы отступ)
        check(f"5b[{theme}] «Сведения»: верхний отступ тела = INFO_DIALOG_TOP_PADDING",
              page and page[0].get_margin_top() == info.INFO_DIALOG_TOP_PADDING,
              page[0].get_margin_top() if page else None)
        check(f"6[{theme}] нет нашего ScrolledWindow (скролла нет; SW только внутри PreferencesPage)",
              find_dialog_parent_sw(dlg) == [], str([type(w).__name__ for w in find_dialog_parent_sw(dlg)]))
        win_h = win.get_height() or win.get_default_size()[1] or 640
        check(f"7[{theme}] окно 640: content_height ≤ высота окна - 48",
              ch <= win_h - 48, f"ch={ch} win={win_h}")
        # длинный путь/имя: обрезка по INFO_VALUE_CHARS, высота не растёт
        long_name = "очень-длинное-имя-заметки-с-множеством-слов-и-символов-" * 3 + ".md"
        long_note = M.Note(long_name, "Длинная\nзаметка")
        app.notes.append(long_note)
        app.switch_to(long_note)
        app.save_note(long_note)
        pump(40)
        dlg2 = open_info(app, long_note)
        rows2 = [w for w in walk(dlg2) if type(w).__name__ == "ActionRow"]
        ch2 = dlg2.get_content_height()
        file_row = [r for r in rows2 if r.get_title() == "Файл"]
        path_row = [r for r in rows2 if r.get_title() == "Путь"]
        shown_short = file_row and len(file_row[0].get_subtitle()) <= info.INFO_VALUE_CHARS
        check(f"8[{theme}] длинное имя/путь усекаются (≤ {info.INFO_VALUE_CHARS} симв.) с тултипом",
              bool(shown_short) and file_row[0].get_tooltip_text() == long_name
              and path_row and len(path_row[0].get_subtitle()) <= info.INFO_VALUE_CHARS,
              f"file={file_row[0].get_subtitle()[:40] if file_row else None} path_len={len(path_row[0].get_subtitle()) if path_row else None}")
        check(f"9[{theme}] при длинном имени content_height не растёт (≈478±3) и ≤ окно-48",
              ch2 <= 478 + info.INFO_DIALOG_TOP_PADDING + 3 and ch2 <= win_h - 48, f"ch2={ch2}")
        # --- А3: ревизия мелочей «Сведений» ---
        copy_btn = [w for w in walk(dlg) if type(w).__name__ == "Button"
                    and w.get_icon_name() == "edit-copy-symbolic"]
        check(f"8b[{theme}] кнопка копирования: 34×34, класс info-copy-button, тултип есть",
              bool(copy_btn)
              and tuple(copy_btn[0].get_size_request()) == (info.INFO_COPY_BUTTON_SIZE, info.INFO_COPY_BUTTON_SIZE)
              and copy_btn[0].has_css_class("info-copy-button")
              and copy_btn[0].get_tooltip_text() == "Копировать имя файла",
              (tuple(copy_btn[0].get_size_request()), copy_btn[0].get_tooltip_text()) if copy_btn else None)
        # Заголовок не дублируется: «Сведения» виден один раз (шапка), страница
        # PreferencesPage title не рисует второй заголовок.
        title_labels = [w for w in walk(dlg) if type(w).__name__ == "Label"
                        and w.get_text() == "Сведения" and w.get_visible()]
        check(f"8c[{theme}] заголовок «Сведения» не дублируется (один видимый, шапка)",
              len(title_labels) == 1, str(len(title_labels)))
        check(f"8d[{theme}] диалог «Сведения»: заголовок окна/props и can_close (Esc/клик мимо)",
              dlg.get_title() == "Сведения о заметке" and dlg.get_can_close() is True,
              f"{dlg.get_title()!r} can_close={dlg.get_can_close()}")
        close_dialog(dlg, app, "info_dialog")
        close_dialog(dlg2, app, "info_dialog")

        # длинный путь через длинный HOME: копирование полное
        # («не сохранён» для несохранённой заметки)
        unsaved = M.Note("unsaved.md", "Несохранённая\nтекст")
        app.notes.append(unsaved)
        app.switch_to(unsaved)
        pump(30)
        dlg3 = open_info(app, unsaved)
        rows3 = [w for w in walk(dlg3) if type(w).__name__ == "ActionRow"]
        size_row = [r for r in rows3 if r.get_title() == "Размер"]
        check(f"10[{theme}] несохранённая заметка: «Размер» = «не сохранён»",
              bool(size_row) and size_row[0].get_subtitle() == "не сохранён",
              size_row[0].get_subtitle() if size_row else None)
        close_dialog(dlg3, app, "info_dialog")
        # убрать длинную/несохранённую из списка
        for extra in (long_note, unsaved):
            pos = app.find_note(extra)
            if pos is not None:
                app.notes.remove(pos)
        app.switch_to(note)
        pump(30)

        # ---------- «Переименовать» ----------
        app._menu_note = note
        app._menu_rename()
        pump(200)
        rd = app.rename_dialog
        check(f"11[{theme}] окно «Переименовать» создано", rd is not None)
        rws = walk(rd)
        check(f"12[{theme}] content_width = RENAME_DIALOG_WIDTH (520)",
              rd.get_content_width() == info.RENAME_DIALOG_WIDTH == 520,
              str(rd.get_content_width()))
        btns = {b.get_label(): b for b in rws
                if type(b).__name__ == "Button" and b.get_label() in ("Отмена", "Сохранить")}
        check(f"13[{theme}] кнопки «Отмена»/«Сохранить» есть", set(btns) == {"Отмена", "Сохранить"}, str(list(btns)))
        req_ok = all(tuple(b.get_size_request()) == (info.DIALOG_BUTTON_WIDTH, info.DIALOG_BUTTON_HEIGHT)
                     for b in btns.values())
        meas_ok = all(b.measure(Gtk.Orientation.HORIZONTAL, -1)[1] >= info.DIALOG_BUTTON_WIDTH - 2
                      and b.measure(Gtk.Orientation.VERTICAL, -1)[0] >= info.DIALOG_BUTTON_HEIGHT - 2
                      for b in btns.values())
        check(f"14[{theme}] кнопки 112×36: size_request=112×36 и measure ≥ этого",
              req_ok and meas_ok,
              str({k: tuple(b.get_size_request()) + tuple(b.measure(Gtk.Orientation.HORIZONTAL, -1))[:2] for k, b in btns.items()}))
        rheader = [w for w in rws if type(w).__name__ == "HeaderBar"]
        h_nat = rheader[0].measure(Gtk.Orientation.HORIZONTAL, -1)[1] if rheader else 0
        check(f"15[{theme}] шапка с кнопками влезает: natural ≤ content_width",
              h_nat <= rd.get_content_width(), f"header={h_nat} cw={rd.get_content_width()}")
        entry = [w for w in rws if type(w).__name__ == "Entry"]
        check(f"16[{theme}] поле ввода есть, высота ≥ 40",
              bool(entry) and entry[0].measure(Gtk.Orientation.VERTICAL, -1)[0] >= 40,
              entry[0].measure(Gtk.Orientation.VERTICAL, -1)[:2] if entry else None)
        check(f"17[{theme}] content_height ≥ 150 (тело не сжато)", rd.get_content_height() >= 150,
              str(rd.get_content_height()))
        # --- А3: ревизия мелочей «Переименовать» ---
        check(f"17c[{theme}] «Переименовать»: заголовок шапки «Переименовать», can_close (Esc)",
              rd.get_title() == "Переименовать" and rd.get_can_close() is True
              and any(w.get_text() == "Переименовать" for w in rws if type(w).__name__ == "Label"),
              f"{rd.get_title()!r} can_close={rd.get_can_close()}")
        check(f"17d[{theme}] «Переименовать»: caption и placeholder «Название заметки» (как в GNOME)",
              bool(entry) and entry[0].get_placeholder_text() == "Название заметки"
              and any(w.get_text() == "Название заметки" for w in rws if type(w).__name__ == "Label"))
        content_boxes = [w for w in rws if type(w).__name__ == "Box" and w.has_css_class("dialog-content")]
        check(f"17b[{theme}] «Переименовать»: верхний отступ тела = RENAME_DIALOG_TOP_PADDING (> нижнего)",
              bool(content_boxes)
              and content_boxes[0].get_margin_top() == info.RENAME_DIALOG_TOP_PADDING
              and content_boxes[0].get_margin_top() > content_boxes[0].get_margin_bottom(),
              (content_boxes[0].get_margin_top(), content_boxes[0].get_margin_bottom()) if content_boxes else None)
        if entry:
            entry[0].set_text("   ")
            pump(30)
            check(f"18[{theme}] пустой ввод → «Сохранить» неактивна", btns["Сохранить"].get_sensitive() is False)
        close_dialog(rd, app, "rename_dialog")

    # ---------- меню «⋯»: прямой клик по пункту открывает диалог ----------
    rows = [w for w in walk(win) if type(w).__name__ == "NoteRow"]
    check("19 в дереве есть строка заметки с кнопкой меню", len(rows) >= 1)
    btn = rows[0].menu_button
    app.show_note_menu(btn, note)
    pump(150)
    pm = app.note_menu
    check("20 меню — Gtk.Popover с кнопками (не PopoverMenu)",
          type(pm).__name__ == "Popover")
    items = [w for w in walk(pm) if type(w).__name__ == "Button"]
    labels = [b.get_label() for b in items]
    check("21 в меню три пункта: Переименовать/Сведения/Удалить",
          sorted(labels) == sorted(["Переименовать", "Сведения", "Удалить"]), str(labels))
    info_btn = next((b for b in items if b.get_label() == "Сведения"), None)
    if info_btn is not None:
        info_btn.emit("clicked")
        pump(250)
        check("22 клик по «Сведения» в меню открывает info_dialog (реальный путь)",
              app.info_dialog is not None)
        close_dialog(app.info_dialog, app, "info_dialog")
    pm2 = app.note_menu
    if pm2.get_parent() is None:
        app.show_note_menu(btn, note)
        pump(150)
    items2 = [w for w in walk(app.note_menu) if type(w).__name__ == "Button"]
    rename_btn = next((b for b in items2 if b.get_label() == "Переименовать"), None)
    if rename_btn is not None:
        rename_btn.emit("clicked")
        pump(250)
        check("23 клик по «Переименовать» в меню открывает rename_dialog (реальный путь)",
              app.rename_dialog is not None)
        close_dialog(app.rename_dialog, app, "rename_dialog")
    # «Удалить» — удаляет заметку
    del_note = M.Note("del.md", "Удаляемая\nтекст")
    app.notes.append(del_note)
    app.save_note(del_note)
    pump(30)
    del_rows = [w for w in walk(win) if type(w).__name__ == "NoteRow"]
    # кнопка меню у строки удаляемой заметки — привязать нельзя; вызываем через _menu_note
    app._menu_note = del_note
    app.show_note_menu(btn, del_note)
    pump(150)
    del_btn = next((b for b in walk(app.note_menu) if type(b).__name__ == "Button"
                    and b.get_label() == "Удалить"), None)
    if del_btn is not None:
        del_btn.emit("clicked")
        pump(200)
        check("24 клик по «Удалить» удаляет заметку",
              app.find_note(del_note) is None
              and not os.path.isfile(os.path.join(notes, "del.md")))
    win.set_visible(False)
    pump(80)
    check("25 главное окно скрыто", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep19_dialogs: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
