#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 25: находки приёмки-4 (отказоустойчивость, критик №5).

  Б-1: ошибка сохранения из ДЕЙСТВИЯ (F9/Ctrl+S/Ctrl+N/удаление/экспорт) —
       «Повторить» (успех) НЕ закрывает главное окно; «Закрыть без
       сохранения» тоже не закрывает окно (и не выставляет _force_close).
       Закрытие окна/выход по-прежнему работают (window/quitting переданы).
  Б-2: settings.coerce отклоняет lone surrogate (JSON "\\ud800") — старт не
       падает; load() устойчив (try/except вокруг setattr).
  Б-3: Ctrl+N / Delete при закрытом главном окне (открыто только окно
       настроек) — не падают, окно создаётся и заметка открывается.
  Б-4: после CLI-запуска (_opened_from_cli=True) do_activate при закрытом
       окне пересоздаёт окно (флаг не «залипает»).
  Б-5: смена «Ширины сайдбара» во время анимации разворота — анимация
       перецеливается на новую полную ширину (final == new full, не старая).
  Б-6: печать — layout в draw-page строится только из строк своей страницы
       (print_line_ranges/print_text_bytes), а не всего текста.
  Б-8: _write_file отклоняет путь с `..`/NUL/каталог-в-конце.
  Б-9: _file_path не падает на битом file:// URI.
"""
import os
import shutil
import sys
import time

sys.path.insert(0, os.environ.get("GRAPHITEN_TEST_SRC", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")))
os.environ["GRAPHITEN_UNIQUE"] = "0"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402
import settings as S  # noqa: E402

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


def press(dialog, label, pump_ms=150):
    for w in walk(dialog):
        if type(w).__name__ == "Button" and w.get_label() == label:
            w.emit("clicked")
            pump(pump_ms)
            return True
    raise AssertionError(f"кнопка {label!r} не найдена")


def new_main_window(app):
    """Создать (если нужно) главное окно и выдать его."""
    if app.window is not None:
        return app.window
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False)
    win.present()
    pump(30)
    win.set_visible(False)
    pump(80)
    return win


def main():
    notes = info.notes_dir()
    shutil.rmtree(notes, ignore_errors=True)
    os.makedirs(notes, exist_ok=True)
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    app.settings.sidebar_collapsed = False
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); pump(30); win.set_visible(False); pump(80)

    def make_note(name, text):
        app.notes.remove_all()
        n = M.Note(name, text)
        app.notes.append(n)
        app.switch_to(n)
        app.save_note(n)
        pump(40)
        return n

    # ============ Б-1: ошибка сохранения из действия НЕ закрывает окно ============
    # F9 (toggle_sidebar): ошибка записи → «Повторить» при успехе → окно на месте.
    n = make_note("b1a.md", "# B1A\nоригинал")
    n.text = "# B1A\nправка B1A"
    n.modified = True
    orig_write = app._write_file
    app._write_file = lambda path, text: (False, "I/O error")
    app.toggle_sidebar()
    pump(80)
    dlg = app._save_error_dialog
    check("Б1-F9 диалог показан, окно на месте", dlg is not None and app.window is win)
    app._write_file = orig_write
    press(dlg, "Повторить", pump_ms=250)
    check("Б1-F9 «Повторить» (успех): главное окно НЕ закрыто, правка записана",
          app.window is win and app._force_close is False
          and open(os.path.join(notes, "b1a.md"), encoding="utf-8").read() == "# B1A\nправка B1A",
          f"window={app.window is win} force={app._force_close}")

    # F9: discard — окно остаётся (правки не записаны, но окно живо).
    n = make_note("b1b.md", "# B1B\nоригинал")
    n.text = "# B1B\nправка B1B"
    n.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    app.toggle_sidebar()
    pump(80)
    dlg = app._save_error_dialog
    press(dlg, "Закрыть без сохранения", pump_ms=200)
    app._write_file = orig_write
    check("Б1-F9 «Закрыть без сохранения»: главное окно НЕ закрыто, _force_close=False",
          app.window is win and app._force_close is False
          and open(os.path.join(notes, "b1b.md"), encoding="utf-8").read() == "# B1B\nоригинал",
          f"window={app.window is win} force={app._force_close}")

    # Ctrl+S (on_save_note) при ошибке: «Повторить» → окно на месте.
    n = make_note("b1c.md", "# B1C\nоригинал")
    n.text = "# B1C\nправка B1C"
    n.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    # сначала save_current вызовется внутри on_save_note → ошибка → диалог
    app.on_save_note(None, None)
    pump(80)
    dlg = app._save_error_dialog
    check("Б1-Ctrl+S диалог показан", dlg is not None and app.window is win)
    app._write_file = orig_write
    press(dlg, "Повторить", pump_ms=250)
    check("Б1-Ctrl+S «Повторить» (успех): окно НЕ закрыто",
          app.window is win, f"window={app.window is win}")

    # delete_note (удаление не-текущей) при ошибке сохранения текущей:
    n = make_note("b1d.md", "# B1D\nоригинал")
    b_note = M.Note("b1d_del.md", "# Del")
    app.notes.append(b_note)
    app.save_note(b_note)
    n.text = "# B1D\nправка B1D"
    n.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    app._menu_note = b_note
    app._menu_delete()
    pump(80)
    dlg = app._save_error_dialog
    check("Б1-delete диалог показан, удаляемая не удалена",
          dlg is not None and app.window is win
          and os.path.isfile(os.path.join(notes, "b1d_del.md")))
    app._write_file = orig_write
    press(dlg, "Повторить", pump_ms=250)
    # «Повторить» записывает текущую заметку (успех) и закрывает диалог;
    # само действие (удаление) не возобновляется — пользователь повторит его,
    # главное — окно не закрылось и правка записана.
    check("Б1-delete «Повторить» (успех): окно НЕ закрыто, правка текущей записана",
          app.window is win
          and open(os.path.join(notes, "b1d.md"), encoding="utf-8").read() == "# B1D\nправка B1D",
          f"window={app.window is win} text={open(os.path.join(notes, 'b1d.md'), encoding='utf-8').read()!r}")
    # удаление при нажатой «Отмене» — B остаётся
    app._menu_note = b_note
    app._menu_delete()
    pump(80)
    check("Б1-delete повторно (после успешного повтора): B удалена, окно на месте",
          app.window is win and not os.path.isfile(os.path.join(notes, "b1d_del.md")),
          f"window={app.window is win} del_file={os.path.isfile(os.path.join(notes, 'b1d_del.md'))}")

    # А сценарий ЗАКРЫТИЯ по-прежнему закрывает окно (on_close_request передаёт
    # window): discard → окно закрыто.
    n = make_note("b1e.md", "# B1E\nоригинал")
    n.text = "# B1E\nправка B1E"
    n.modified = True
    win.set_visible(False); win.present(); pump(150)
    app._write_file = lambda path, text: (False, "I/O error")
    res = app.on_close_request(win)
    app._write_file = orig_write
    dlg = app._save_error_dialog
    check("Б1-close: on_close_request при ошибке → True + диалог", res is True and dlg is not None)
    press(dlg, "Закрыть без сохранения", pump_ms=250)
    pump(200)
    check("Б1-close: «Закрыть без сохранения» по-прежнему закрывает окно",
          app.window is None and app._force_close is False,
          f"window={app.window is None} force={app._force_close}")
    win = new_main_window(app)

    # ============ Б-2: lone surrogate в settings ============
    for field in ("font_family", "last_note"):
        check(f"Б2 coerce({field}, '\\ud800') → None (surrogate отклонён)",
              S.coerce(field, "\ud800") is None)
    sp_path = info.settings_path()
    os.makedirs(os.path.dirname(sp_path), exist_ok=True)
    with open(sp_path, "w", encoding="utf-8") as fh:
        fh.write('{"font_family": "\\ud800", "last_note": "\\ud801", "font_size": 14}')
    err = None
    try:
        s2 = S.Settings()
        s2.load()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("Б2 settings.json с \\ud800: load() без TypeError (старт не падает)", err is None, str(err))
    check("Б2 после загрузки: дефолты (Sans, last_note=''), font_size=14 принят",
          err is None and s2.font_family == "Sans" and s2.last_note == ""
          and s2.font_size == 14,
          f"{getattr(s2, 'font_family', None)!r} {getattr(s2, 'last_note', None)!r} {getattr(s2, 'font_size', None)}")
    try:
        os.remove(sp_path)
    except OSError:
        pass

    # ============ Б-3: Ctrl+N / Delete при закрытом главном окне ============
    # Закрываем главное окно, оставляем только окно настроек.
    win.set_visible(False); win.present(); pump(100)
    app.on_close_request(win)
    pump(100)
    app.build_preferences_window()
    pump(100)
    check("Б3 подготовка: главного окна нет, окно настроек открыто",
          app.window is None and app.prefs_window is not None)
    app.notes.remove_all()
    err = None
    try:
        app.on_new_note(None, None)
        pump(200)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("Б3 Ctrl+N при закрытом главном окне: без AttributeError, окно создано",
          err is None and app.window is not None,
          f"err={err} window={app.window is not None}")
    win3 = app.window
    if win3 is not None:
        win3.set_default_size(1000, 640)
        pump(100)
        check("Б3 после Ctrl+N: заметка открыта (current не None, в списке)",
              app.current is not None and app.notes.get_n_items() >= 1,
              f"current={app.current is not None} n={app.notes.get_n_items()}")
    if app.prefs_window is not None:
        app.on_prefs_close(app.prefs_window)
        pump(50)
    # Delete при закрытом главном окне — тоже без AttributeError
    if app.window is not None:
        app.on_close_request(app.window)
        pump(100)
    app.build_preferences_window()
    pump(100)
    app.notes.remove_all()
    app.notes.append(M.Note("del-only.md", "x"))
    err = None
    try:
        app.on_delete_note(None, None)
        pump(150)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("Б3 Delete при закрытом главном окне: без ошибки (окно создано)", err is None, str(err))
    if app.prefs_window is not None:
        app.on_prefs_close(app.prefs_window)
        pump(50)
    win = new_main_window(app)

    # ============ Б-4: _opened_from_cli не мешает do_activate ============
    app._opened_from_cli = True
    # окно закрыто, но приложение живо (окно настроек)
    if app.window is not None:
        w_b = app.window
        w_b.set_visible(False); w_b.present(); pump(100)
        app.on_close_request(w_b)
        pump(100)
    check("Б4 подготовка: окно закрыто, _opened_from_cli=True",
          app.window is None and app._opened_from_cli is True)
    app.do_activate()
    pump(150)
    check("Б4 do_activate после CLI при закрытом окне: окно пересоздано, флаг сброшен",
          app.window is not None and app._opened_from_cli is False,
          f"window={app.window is not None} cli={app._opened_from_cli}")
    win = app.window
    win.set_default_size(1000, 640)

    # ============ Б-5: ширина сайдбара во время анимации ============
    app.settings.sidebar_collapsed = False
    app.settings.sidebar_width = 315
    win.set_visible(False); win.present(); pump(200)
    win.set_visible(False); pump(50)
    win.present(); pump(200)
    sp = app.sidebar_paned
    sp.set_reveal(False, animate=False)
    pump(100)
    sp.set_reveal_duration(300)
    sp.set_reveal(True, animate=True)   # разворот 0 → 315 за 450 мс
    pump(120)
    check("Б5 подготовка: анимация разворота идёт", sp._animating is True, f"cur={sp._anim_current}")
    app.settings.sidebar_width = 200
    app.apply_sidebar_width()
    pump(50)
    check("Б5 смена ширины в полёте: анимация перецелена на новую цель (≤200)",
          sp._animating and sp._anim_to <= 200.5,
          f"anim={sp._animating} to={sp._anim_to}")
    pump(700)
    check("Б5 финал: панель = новая полная ширина (200), не старая 315",
          not sp._animating and abs(sp._anim_current - 200.0) <= 2
          and abs(sp._clip.get_width() - 200) <= 2,
          f"cur={sp._anim_current} clip={sp._clip.get_width()} full={sp.full_width()}")
    app.settings.sidebar_width = 315
    app.apply_sidebar_width()
    pump(150)

    # ============ Б-6: печать — только строки страницы ============
    big_text = "\n".join(f"Строка {i} — немного текста для переноса" for i in range(400))
    nb = make_note("print.md", big_text)
    op = Gtk.PrintOperation()
    try:
        op.set_n_pages(1)
    except Exception:  # noqa: BLE001
        pass
    # Проверяем через прямые методы: on_begin_print наполняет print_* поля
    # (в т.ч. line_ranges/bytes), а on_draw_page не строит layout по всему
    # тексту (по коду — только строки страницы).
    src = open(os.path.join(os.environ.get("GRAPHITEN_TEST_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"), "main.py"), encoding="utf-8").read()
    check("Б6 on_draw_page: layout только по строке (print_text_bytes/print_line_ranges), не set_text(print_text)",
          "print_text_bytes" in src and "print_line_ranges" in src
          and "layout.set_text(self.print_text)" not in src)
    check("Б6 on_begin_print заполняет диапазоны строк (text_bytes)", "text_bytes = text.encode(\"utf-8\")" in src)

    # ============ полный экран при скрытой панели: Esc + плавающая кнопка ============
    # broadway не умеет настоящий fullscreen — эмулируем is_fullscreen().
    fs_win = new_main_window(app)
    fs_win.set_visible(False); fs_win.present(); pump(120)
    orig_is_fs = fs_win.is_fullscreen
    fs_win.is_fullscreen = lambda: True
    orig_unfs = fs_win.unfullscreen
    unfulled = []
    def _fake_unfs():
        unfulled.append(1)
        fs_win.is_fullscreen = lambda: False
    fs_win.unfullscreen = _fake_unfs
    app.on_main_key_pressed(None, Gdk.KEY_Escape, 0, 0)  # не в fullscreen? сейчас эмулирован full
    # (первый вызов выше уже сэмулировал fullscreen → должен был выйти)
    pump(50)
    check("ФС1 Esc в полноэкранном режиме выходит из него (unfullscreen вызван)",
          bool(unfulled) and fs_win.is_fullscreen() is False,
          f"unfulled={len(unfulled)} fs={fs_win.is_fullscreen()}")
    # в обычном режиме Esc не обрабатывается и окно не закрывается
    r_esc = app.on_main_key_pressed(None, Gdk.KEY_Escape, 0, 0)
    pump(50)
    check("ФС2 Esc в обычном режиме: не обрабатывается, окно живо",
          r_esc is False and app.window is fs_win)
    # плавающая кнопка: видима только при fullscreen + скрытой панели
    fs_win.is_fullscreen = lambda: True
    app.settings.show_toolbar = False
    app.update_controls()
    pump(60)
    check("ФС3 fullscreen + панель скрыта: плавающая кнопка выхода видима",
          app.fullscreen_exit_button is not None
          and app.fullscreen_exit_button.get_visible()
          and not app.header.get_visible(),
          f"exit={app.fullscreen_exit_button.get_visible() if app.fullscreen_exit_button else None} header={app.header.get_visible()}")
    app.fullscreen_exit_button.emit("clicked")
    pump(60)
    check("ФС4 клик по плавающей кнопке выходит из fullscreen и прячет её",
          fs_win.is_fullscreen() is False and not app.fullscreen_exit_button.get_visible())
    # с видимой панелью кнопка не показывается (кнопка есть в шапке)
    fs_win.is_fullscreen = lambda: True
    app.settings.show_toolbar = True
    app.update_controls()
    app._on_fullscreen_icon_changed(fs_win, None)
    pump(60)
    check("ФС5 fullscreen + панель видима: плавающая кнопка скрыта (кнопка в шапке)",
          not app.fullscreen_exit_button.get_visible())
    fs_win.is_fullscreen = orig_is_fs
    fs_win.unfullscreen = orig_unfs
    app.settings.show_toolbar = True
    app.update_controls()
    pump(50)

    # ============ скругление листа Adw.Dialog («Сведения»/«Переименовать») ============
    import themes as TH
    check("ДИ1 BASE_CSS: floating-sheet > sheet радиус 16px (перебивает window.csd .background)",
          "floating-sheet > sheet" in TH.BASE_CSS
          and "border-radius: 16px" in TH.BASE_CSS
          and "window.csd floating-sheet > sheet" in TH.BASE_CSS)
    css_ok = True
    _p = Gtk.CssProvider()
    _errs = []
    _p.connect("parsing-error", lambda prov, sec, err: _errs.append(err.message))
    _p.load_from_data(TH.BASE_CSS.encode(), -1)
    check("ДИ2 BASE_CSS парсится без ошибок (GTK CSS)", not _errs, str(_errs[:2]))
    # реальное дерево: у листа Adw.Dialog класс background в floating-sheet;
    # наше правило с весом (0,2,1) должно матчить sheet
    dlg = app._build_info_dialog(app.notes.get_item(0) if app.notes.get_n_items() else M.Note("i.md", "x"))
    dlg.present(app.window)
    pump(200)
    sheet = None
    host = None
    for w in walk(app.window):
        t = type(w).__name__
        if t == "AdwFloatingSheet":
            sheet = w
        if t == "AdwDialogHost":
            host = w
    check("ДИ3 Adw.Dialog: хост в окне, лист жив (floating-sheet) — правило применяется к его sheet",
          host is not None and sheet is not None)
    check("ДИ4 правило для листа идёт ПОСЛЕ window.csd .background (перебивает)",
          TH.BASE_CSS.index("floating-sheet > sheet") > TH.BASE_CSS.index("window.csd .background"))
    dlg.close()
    pump(120)

    # ============ Б-8: _write_file валидация пути ============
    for bad in (os.path.join(notes, "..", "escape.md"), notes + "/../x.md",
                os.path.join(notes, "a\x00b.md"), notes + "/", "",
                "relative/path.md", "plain.md"):
        ok_bad, err_bad = app._write_file(bad, "x")
        check(f"Б8 _write_file отклоняет недопустимый путь {bad!r}",
              ok_bad is False and bool(err_bad), f"{ok_bad} {err_bad!r}")
    ok_good, err_good = app._write_file(os.path.join(notes, "ok_w.md"), "текст")
    check("Б8 _write_file нормальный путь пишет", ok_good is True
          and open(os.path.join(notes, "ok_w.md"), encoding="utf-8").read() == "текст")
    try:
        os.remove(os.path.join(notes, "ok_w.md"))
    except OSError:
        pass

    # ============ Б-9: _file_path на битом URI ============
    err = None
    try:
        p = app._file_path("file:///%zz")
        p2 = app._file_path(None)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("Б9 _file_path(bad file://) и None не бросают", err is None, str(err))

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep25_accept4b: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
