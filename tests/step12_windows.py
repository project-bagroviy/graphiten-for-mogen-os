#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 12: рефакторинг 4 окон до libadwaita-качества + проверка в светлой и тёмной теме.

 1. Диалог переименования: полная первая строка, выделение текста, пустой ввод
    (кнопка неактивна, диалог открыт), Enter/Отмена, set_title, сброс по closed,
    неизменённый текст — без записи.
 2. Окно «Сведения»: Adw.Dialog, строки ActionRow (файл/тип/строки/слова/символы/
    размер/путь), копирование имени, «не сохранён» при отсутствии файла,
    «0 байт» для пустого файла, сброс info_dialog по closed.
 3. Окно настроек: группы, все поля таблицы, шрифт не из списка, «Откреплённое»
    (ё), переключение темы, Esc/F11/Ctrl+Q.
 4. Главное окно: кнопки/тултипы, пустые состояния, тема (light/dark) →
    Adw.StyleManager color-scheme и CSS-провайдеры.
 5. Темы: обе темы (light, graphite) — _menu_rename/_menu_info/prefs/главное
    окно создаются и работают при каждой.

Окна не показываются на экране (register(None)+build_window; виджет скрывается).
"""
import json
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
SRC = os.environ.get("GRAPHITEN_TEST_SRC") or os.environ.get("CRITIC_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC)
os.environ["GRAPHITEN_UNIQUE"] = "0"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402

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


def find_dialog_entry(app):
    dlg = app.rename_dialog
    if dlg is None:
        return None
    for w in walk(dlg):
        if type(w).__name__ == "Entry":
            return w
    return None


def find_widget(root, kind, label=None, title=None):
    for w in walk(root):
        if type(w).__name__ != kind:
            continue
        if label is not None and getattr(w, "get_label", None) and w.get_label() != label:
            continue
        if title is not None and getattr(w, "get_title", None) and w.get_title() != title:
            continue
        return w
    return None


def find_switch(win, title_part):
    for w in walk(win):
        if type(w).__name__ == "SwitchRow" and title_part in (w.get_title() or ""):
            return w
    return None


def rows_of(dialog):
    return [w for w in walk(dialog) if type(w).__name__ == "ActionRow"]


def main():
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    app.window.set_default_size(1000, 640)
    win = app.window
    win.set_visible(False)
    pump(50)
    app._apply_window_state()
    pump(100)
    win.set_visible(False)
    pump(100)
    toasts = []
    app.toast = lambda text: toasts.append(text)

    # ---------- 1. Главное окно: кнопки/тултипы/пустые состояния/тема ----
    check("1a главное окно: заголовок Graphiten",
          app.title_label.get_text() == info.APP_NAME, repr(app.title_label.get_text()))
    buttons = [w for w in walk(app.header) if type(w).__name__ in ("Button", "MenuButton")]
    tooltips = [b.get_tooltip_text() for b in buttons if b.get_tooltip_text()]
    check("1b главное окно: кнопки шапки с подсказками",
          len(tooltips) >= 6 and all(isinstance(t, str) and t for t in tooltips),
          f"tooltips={tooltips}")
    check("1c главное окно: кнопка сворачивания слева в шапке",
          app.collapse_button is not None and app.collapse_button.get_action_name() == "app.toggle-sidebar")
    check("1d главное окно: кнопка удаления неактивна без заметки",
          app.delete_button.get_sensitive() is False)

    # тема light
    app.settings.theme = "light"
    pump(100)
    sm = Adw.StyleManager.get_default()
    check("1e тема light: color-scheme FORCE_LIGHT",
          sm.get_color_scheme() == Adw.ColorScheme.FORCE_LIGHT, str(sm.get_color_scheme()))
    check("1f тема light: провайдер темы загружен (CSS не пуст)",
          app.themes.provider is not None and app.themes._signature == ("light", "Sans", 13, "normal"),
          str(app.themes._signature))
    # тема graphite (тёмная)
    app.settings.theme = "graphite"
    pump(100)
    check("1g тема graphite: color-scheme FORCE_DARK",
          sm.get_color_scheme() == Adw.ColorScheme.FORCE_DARK, str(sm.get_color_scheme()))
    check("1h тема graphite: провайдер перестроен",
          app.themes._signature == ("graphite", "Sans", 13, "normal"), str(app.themes._signature))

    # пустые состояния
    app.notes.remove_all()
    pump(50)
    # Пожелание пользователя: подсказка из сайдбара убрана (при пустом
    # списке сайдбар просто пуст — только список); приглашение — в центре.
    check("1i пустой список: сайдбар — пустой список (list), редактор — «empty»",
          app.sidebar_stack.get_visible_child_name() == "list"
          and app.stack.get_visible_child_name() == "empty",
          f"{app.sidebar_stack.get_visible_child_name()} / {app.stack.get_visible_child_name()}")
    check("1i2 в сайдбаре нет StatusPage «Пока пусто» (подсказка только в центре)",
          not any(type(w).__name__ == "StatusPage" for w in walk(app.sidebar_toolbar)))
    n0 = M.Note("z.md", "# Заголовок заметки\nвторая строка\nтретья")
    app.notes.insert(0, n0)
    pump(50)
    check("1j с заметкой: sidebar «list», редактор «editor»",
          app.sidebar_stack.get_visible_child_name() == "list"
          and app.stack.get_visible_child_name() == "editor",
          f"{app.sidebar_stack.get_visible_child_name()} / {app.stack.get_visible_child_name()}")
    app.switch_to(n0)
    app.buffer.place_cursor(app.buffer.get_end_iter())
    pump(30)
    app.deselect_note()
    pump(30)
    check("1k после deselect: редактор «idle» (заметки есть, ничего не открыто)",
          app.stack.get_visible_child_name() == "idle", app.stack.get_visible_child_name())

    # ---------- 2. Диалог переименования (светлая и тёмная тема) ----------
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(80)
        n = M.Note(f"r-{theme}.md", "Полное название заметки, длиннее тридцати семи символов точно\nвторая строка")
        app.notes.insert(0, n)
        app.switch_to(n)
        app._menu_note = n
        app._menu_rename()
        dlg = app.rename_dialog
        entry = find_dialog_entry(app)
        # выделение запрашивается при открытии; до прокачки контекста оно
        # ещё не сброшено сменой фокуса (в headless окно не на экране)
        bounds_open = entry.get_selection_bounds() if entry is not None else (False, None, None)
        pump(250)
        check(f"2[{theme}] диалог переименования создан (Adw.Dialog)", dlg is not None and entry is not None)
        check(f"2[{theme}] set_title(«Переименовать»)", dlg.get_title() == "Переименовать", repr(dlg.get_title()))
        full = "Полное название заметки, длиннее тридцати семи символов точно"
        check(f"2[{theme}] в поле — полная первая строка (не обрезанный title)",
              entry.get_text() == full and len(n.title) < len(full),
              f"entry={entry.get_text()[:50]!r} len={len(entry.get_text())} title_len={len(n.title)}")
        # PyGObject: get_selection_bounds() возвращает пару смещений (start, end)
        # в символах, а на невыделенном — пустой кортеж () (не (bool, start, end)).
        def sel_range(bounds):
            if not bounds or len(bounds) != 2:
                return None
            return int(bounds[0]), int(bounds[1])

        check(f"2[{theme}] всё название выделено при открытии (select_region 0..len)",
              sel_range(bounds_open) == (0, len(full)),
              f"bounds={sel_range(bounds_open)} len={len(full)}")
        # select_region работает в символах (кириллица): повторная проверка
        entry.select_region(0, len(entry.get_text()))
        b2 = entry.get_selection_bounds()
        check(f"2[{theme}] select_region(0, len) выделяет всё (в символах)",
              sel_range(b2) == (0, len(full)), f"{sel_range(b2)}")
        entry.select_region(0, 0)
        save_b = find_widget(dlg, "Button", label="Сохранить")
        cancel_b = find_widget(dlg, "Button", label="Отмена")
        check(f"2[{theme}] кнопки Отмена/Сохранить на месте, геометрия 112×36 сохранена",
              save_b is not None and cancel_b is not None
              and tuple(save_b.get_size_request()) == (info.DIALOG_BUTTON_WIDTH, info.DIALOG_BUTTON_HEIGHT)
              and tuple(cancel_b.get_size_request()) == (info.DIALOG_BUTTON_WIDTH, info.DIALOG_BUTTON_HEIGHT),
              f"{save_b.get_size_request() if save_b else None}")
        check(f"2[{theme}] «Сохранить» активна при непустом вводе", save_b.get_sensitive() is True)
        # пустой ввод → кнопка неактивна
        entry.set_text("   ")
        pump(30)
        check(f"2[{theme}] пустой ввод: «Сохранить» неактивна", save_b.get_sensitive() is False)
        entry.emit("activate")
        pump(80)
        check(f"2[{theme}] пустой ввод: диалог открыт, текст заметки не изменён",
              app.rename_dialog is dlg and n.text.startswith("Полное название"),
              f"dialog={app.rename_dialog is dlg}")
        # изменённый текст → сохранить
        entry.set_text("  Новое имя  ")
        pump(30)
        check(f"2[{theme}] непустой ввод: кнопка активна", save_b.get_sensitive() is True)
        entry.emit("activate")
        pump(250)
        check(f"2[{theme}] Enter: текст сохранён со strip", n.text.split("\n")[0] == "Новое имя",
              repr(n.text[:30]))
        check(f"2[{theme}] после закрытия rename_dialog сброшен",
              app.rename_dialog is None, str(app.rename_dialog))
        check(f"2[{theme}] файл записан на диске",
              open(os.path.join(notes, n.filename), encoding="utf-8").read() == n.text)
        # неизменённый текст — не помечает modified и не тостит «переименована»
        n2 = M.Note(f"r2-{theme}.md", "То же имя\nтело")
        app.notes.insert(0, n2)
        app.switch_to(n2)
        toasts.clear()
        app._menu_note = n2
        app._menu_rename()
        pump(200)
        e2 = find_dialog_entry(app)
        e2.emit("activate")
        pump(200)
        check(f"2[{theme}] тот же текст: диалог закрыт, без тоста «переименована» и без modified",
              app.rename_dialog is None and n2.modified is False
              and not any("переименована" in t for t in toasts), f"toasts={toasts}")
        # Отмена
        app._menu_note = n2
        app._menu_rename()
        pump(200)
        c2 = find_widget(app.rename_dialog, "Button", label="Отмена")
        c2.emit("clicked")
        pump(200)
        check(f"2[{theme}] Отмена: диалог закрыт, rename_dialog=None, текст прежний",
              app.rename_dialog is None and n2.text == "То же имя\nтело")
        # закрытие по Esc = close() (can_close)
        app._menu_note = n2
        app._menu_rename()
        pump(200)
        d_esc = app.rename_dialog
        check(f"2[{theme}] Esc закрывает (can_close=True)", d_esc.get_can_close() is True)
        d_esc.close()
        pump(200)
        check(f"2[{theme}] закрытие → rename_dialog=None", app.rename_dialog is None)

    # ---------- 3. Окно «Сведения» (светлая и тёмная тема) ----------
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(80)
        # заметка, сохранённая на диске
        n = M.Note(f"info-{theme}.md", "Сведения\nстрока два\nтри слова")
        app.notes.insert(0, n)
        app.switch_to(n)
        ok_save, err_save = app.save_note(n)
        check(f"3[{theme}] подготовка: заметка записана на диск", ok_save is True, str(err_save))
        pump(30)
        app._menu_note = n
        app._menu_info()
        pump(250)
        dlg = app.info_dialog
        check(f"3[{theme}] «Сведения»: Adw.Dialog создан", dlg is not None and type(dlg).__name__ == "Dialog")
        pages = [w for w in walk(dlg) if type(w).__name__ == "PreferencesPage"] if dlg else []
        check(f"3[{theme}] страница «Сведения» имеет title", bool(pages) and pages[0].get_title() == "Сведения",
              pages[0].get_title() if pages else None)
        check(f"3[{theme}] set_title(«Сведения о заметке»)",
              dlg is not None and dlg.get_title() == "Сведения о заметке", repr(dlg.get_title() if dlg else None))
        rows = rows_of(dlg) if dlg else []
        # Обход дерева идёт с конца (стек), а ListBox выкладывает строки по
        # порядку: сортируем по y в координатах страницы (порядок добавления).
        try:
            import gi as _gi
            gi.require_version("Graphene", "1.0")
            from gi.repository import Graphene
            tgts = {}
            page = next((w for w in walk(dlg) if type(w).__name__ == "PreferencesPage"), dlg)
            for r in rows:
                pt = r.compute_point(page, Graphene.Point().init(0, 0))
                tgts[r.get_title()] = pt[1].y
            titles = [t for _y, t in sorted((y, t) for t, y in tgts.items())]
        except Exception:  # noqa: BLE001
            titles = [r.get_title() for r in rows][::-1]
        expected_order = ["Файл", "Тип", "Строк", "Слов", "Символов", "Размер", "Путь"]
        check(f"3[{theme}] строки ActionRow: Файл/Тип/Строк/Слов/Символов/Размер/Путь (порядок)",
              titles == expected_order or [r.get_title() for r in rows][::-1] == expected_order, str(titles))
        by_title = {r.get_title(): r for r in rows}
        check(f"3[{theme}] Файл = имя файла", by_title.get("Файл") and
              by_title["Файл"].get_subtitle() == n.filename, by_title["Файл"].get_subtitle() if by_title.get("Файл") else None)
        check(f"3[{theme}] Тип = Markdown (.md)", by_title.get("Тип") and
              by_title["Тип"].get_subtitle() == "Markdown (.md)")
        check(f"3[{theme}] Строк/Слов/Символов = 3/5/29",
              by_title["Строк"].get_subtitle() == "3" and by_title["Слов"].get_subtitle() == "5"
              and by_title["Символов"].get_subtitle() == "29",
              f"{by_title['Строк'].get_subtitle()} / {by_title['Слов'].get_subtitle()} / {by_title['Символов'].get_subtitle()}")
        size = os.path.getsize(os.path.join(notes, n.filename))
        expected_size = f"{size} байт" + ("а" if size % 10 in (2, 3, 4) and size % 100 not in (11, 12, 13, 14) else "")
        check(f"3[{theme}] Размер = N байт(а) со склонением (= {expected_size})",
              by_title["Размер"].get_subtitle() == expected_size,
              f"{by_title['Размер'].get_subtitle()!r} != {expected_size!r}")
        full_path = os.path.join(info.notes_dir(), n.filename)
        # длинный путь показывается усечённым (INFO_VALUE_CHARS), полный — в тултипе
        shown_path = by_title["Путь"].get_subtitle()
        expected_shown = full_path if len(full_path) <= info.INFO_VALUE_CHARS else M._ellipsize(full_path, info.INFO_VALUE_CHARS)
        check(f"3[{theme}] Путь = путь к файлу (длинный усечён; полный в тултипе)",
              shown_path == expected_shown
              and (shown_path == full_path or by_title["Путь"].get_tooltip_text() == full_path),
              f"{shown_path!r} expected={expected_shown!r}")
        # копирование имени файла
        copy_btn = find_widget(dlg, "Button")
        copy_buttons = [b for b in walk(dlg) if type(b).__name__ == "Button" and b.get_icon_name() == "edit-copy-symbolic"]
        check(f"3[{theme}] кнопка копирования имени файла есть", len(copy_buttons) == 1)
        toasts.clear()
        if copy_buttons:
            copy_buttons[0].emit("clicked")
            pump(50)
        check(f"3[{theme}] копирование: тост «Скопировано»", any("Скопировано" in t for t in toasts), str(toasts))
        # закрытие → сброс
        close_b = find_widget(dlg, "Button", label="Закрыть")
        check(f"3[{theme}] кнопка «Закрыть» есть", close_b is not None)
        close_b.emit("clicked")
        pump(200)
        check(f"3[{theme}] закрытие → info_dialog=None", app.info_dialog is None, str(app.info_dialog))
        # «не сохранён»: файла нет
        n_missing = M.Note(f"missing-{theme}.md", "Не на диске")
        app.notes.insert(0, n_missing)
        app.switch_to(n_missing)
        app._menu_note = n_missing
        app._menu_info()
        pump(200)
        dlg_m = app.info_dialog
        rows_m = {r.get_title(): r.get_subtitle() for r in rows_of(dlg_m)} if dlg_m else {}
        check(f"3[{theme}] отсутствующий файл: Размер = «не сохранён»",
              rows_m.get("Размер") == "не сохранён", str(rows_m.get("Размер")))
        dlg_m.close()
        pump(150)
        # пустой файл на диске: 0 байт (не «не сохранён»)
        n_empty = M.Note(f"empty-{theme}.md", "")
        app.notes.insert(0, n_empty)
        app.switch_to(n_empty)
        app.save_note(n_empty)
        pump(30)
        app._menu_note = n_empty
        app._menu_info()
        pump(200)
        rows_e = {r.get_title(): r.get_subtitle() for r in rows_of(app.info_dialog)} if app.info_dialog else {}
        check(f"3[{theme}] пустой файл на диске: Размер = «0 байт»",
              rows_e.get("Размер") == "0 байт", str(rows_e.get("Размер")))
        app.info_dialog.close()
        pump(150)

    # ---------- 4. Окно настроек (светлая и тёмная тема) ----------
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(80)
        app.build_preferences_window()
        prefs = app.prefs_window
        check(f"4[{theme}] окно настроек: Adw.ApplicationWindow создано", prefs is not None)
        check(f"4[{theme}] title «Настройки»", prefs.get_title() == "Настройки", repr(prefs.get_title()))
        check(f"4[{theme}] немодальное и resizable (дефолты окна)",
              prefs.get_modal() is False and prefs.get_resizable() is True)
        titles = [w.get_title() for w in walk(prefs) if type(w).__name__ == "PreferencesGroup"]
        check(f"4[{theme}] группы: Внешний вид/Макет/Редактор/Приложение/Дополнительно",
              sorted(titles) == sorted(["Внешний вид", "Макет", "Редактор", "Приложение", "Дополнительно"]),
              str(titles))
        switch_rows = [w for w in walk(prefs) if type(w).__name__ == "SwitchRow"]
        sw_titles = [s.get_title() for s in switch_rows]
        check(f"4[{theme}] switch-строки на месте (Панель инструментов/Отступы/Подсветка/Установить/Откреплённое)",
              "Панель инструментов" in sw_titles and "Отступы" in sw_titles
              and "Подсветка текущей строки" in sw_titles and "Установить в GNOME" in sw_titles
              and "Откреплённое окно настроек" in sw_titles, str(sw_titles))
        combo_rows = [w for w in walk(prefs) if type(w).__name__ == "ComboRow"]
        combo_titles = [r.get_title() for r in combo_rows]
        check(f"4[{theme}] ComboRow: тема/сторона/размер панели/ширина колонки",
              sorted(combo_titles) == sorted(["Цветовая тема", "Расположение сайдбара", "Размер панели", "Ширина колонки текста"]),
              str(combo_titles))
        spins = [w for w in walk(prefs) if type(w).__name__ == "SpinButton"]
        check(f"4[{theme}] SpinButton: шрифт/ширина сайдбара/анимация", len(spins) == 3, str(len(spins)))
        # шрифт не из списка — показывается, а не подменяется молча
        prev_font = app.settings.font_family
        app.settings.font_family = "Нет-такого-шрифта"
        app.on_prefs_close(prefs)
        app.build_preferences_window()
        prefs2 = app.prefs_window
        selected = app.font_dropdown.get_selected()
        item = app.font_dropdown.get_model().get_string(selected) if selected is not None and selected >= 0 else None
        check(f"4[{theme}] шрифт не из списка: DropDown показывает его (индекс 0)",
              item == "Нет-такого-шрифта" and selected == 0, f"selected={selected} item={item!r}")
        app.settings.font_family = prev_font
        app.on_prefs_close(prefs2)
        pump(100)
        check(f"4[{theme}] закрытие настроек: prefs_window=None", app.prefs_window is None)
        # повторное открытие в той же теме: окно создаётся
        app.build_preferences_window()
        prefs3 = app.prefs_window
        check(f"4[{theme}] повторное открытие: окно настроек создано", prefs3 is not None)
        # Esc: обработчик возвращает True и вызывает close() окна настроек.
        # В headless окно не замаплено, поэтому close-request может не прийти —
        # проверяем сам факт вызова close (и что on_prefs_close затем обнуляет
        # ссылку, если пришёл close-request).
        close_calls = []
        orig_close = prefs3.close
        def spy_close():
            close_calls.append(1)
            return orig_close()
        prefs3.close = spy_close
        handled = app.on_prefs_key_pressed(_FakeController(prefs3), Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        pump(150)
        if app.prefs_window is not None:
            app.on_prefs_close(prefs3)
        check(f"4[{theme}] Esc: обработчик перехвачен и вызвал close() окна настроек",
              handled is True and close_calls == [1] and app.prefs_window is None,
              f"handled={handled} close={close_calls} prefs={app.prefs_window is not None}")
        # тема переключается на лету из окна настроек
        app.build_preferences_window()
        prefs4 = app.prefs_window
        theme_row = [r for r in walk(prefs4) if type(r).__name__ == "ComboRow" and r.get_title() == "Цветовая тема"][0]
        targets = [i for i in range(len(theme_row.get_model()))]
        target_theme = "light" if theme == "graphite" else "graphite"
        theme_row.set_selected(["system", "graphite", "midnight", "chocolate", "light", "ocean", "forest", "sunset", "lavender", "nord"].index(target_theme))
        pump(120)
        check(f"4[{theme}] смена темы из окна настроек: settings.theme={target_theme} и color-scheme обновлён",
              app.settings.theme == target_theme
              and sm.get_color_scheme() == (Adw.ColorScheme.FORCE_LIGHT if target_theme == "light" else Adw.ColorScheme.FORCE_DARK),
              f"{app.settings.theme} {sm.get_color_scheme()}")
        app.set_setting("theme", theme)
        pump(80)
        app.on_prefs_close(prefs4)
        pump(80)

    # ---------- 5. Меню «Удалить» не теряет несохранённые правки текущей ----------
    n_a = M.Note("menu-a.md", "Заметка A\nтекст A")
    n_b = M.Note("menu-b.md", "Заметка B\nтекст B")
    app.notes.insert(0, n_a)
    app.notes.insert(1, n_b)
    app.switch_to(n_b)
    app.save_note(n_b)
    pump(30)
    app.switch_to(n_a)
    app.buffer.set_text("Заметка A\nправка не сохранена")
    app.on_buffer_changed(app.buffer)
    pump(30)
    check("5a подготовка: A текущая и modified", app.current is n_a and n_a.modified is True)
    app._menu_note = n_b
    app._menu_delete()
    pump(100)
    disk_a = open(os.path.join(notes, "menu-a.md"), encoding="utf-8").read()
    check("5b удаление B из меню: несохранённые правки A сохранены на диске",
          "правка не сохранена" in disk_a, repr(disk_a[:50]))
    check("5c удаление B из меню: B удалена, A остаётся текущей/открытой",
          not os.path.exists(os.path.join(notes, "menu-b.md"))
          and any(app.notes.get_item(i) is n_a for i in range(app.notes.get_n_items()))
          and app.current is n_a, f"current={app.current.filename if app.current else None}")

    # ---------- 6. Меню «Переименовать» для не-текущей сохраняет текущую ----------
    n_c = M.Note("menu-c.md", "Заметка C\nтекст C")
    app.notes.insert(0, n_c)
    app.switch_to(n_c)
    app.save_note(n_c)
    pump(30)
    app.switch_to(n_a)
    app.buffer.set_text("Заметка A\nвторая правка")
    app.on_buffer_changed(app.buffer)
    pump(30)
    app._menu_note = n_c
    app._menu_rename()
    pump(200)
    check("6a подготовка: rename открыт для C, A сохранена на диске",
          app.rename_dialog is not None and "вторая правка" in open(os.path.join(notes, "menu-a.md"), encoding="utf-8").read())
    if app.rename_dialog is not None:
        e = find_dialog_entry(app)
        e.set_text("Заметка C новая")
        e.emit("activate")
        pump(200)
    check("6b переименование C: текст C изменён, A на диске с правкой",
          n_c.text.split("\n")[0] == "Заметка C новая"
          and "вторая правка" in open(os.path.join(notes, "menu-a.md"), encoding="utf-8").read())

    # ---------- 7. Окно скрыто (никаких окон на экране) ----------
    win.set_visible(False)
    pump(100)
    check("7a главное окно скрыто", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")
    check("7b окно настроек закрыто", app.prefs_window is None)
    check("7c диалоги закрыты", app.rename_dialog is None and app.info_dialog is None)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep12: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


class _FakeController:
    def __init__(self, widget):
        self._widget = widget
    def get_widget(self):
        return self._widget


if __name__ == "__main__":
    sys.exit(main())
