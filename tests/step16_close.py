#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 16/B1: закрытие окна после диалога «Не удалось сохранить» (P1-баг).

Сценарии (окно headless: register(None)+build_window; present() только на
невидимом окне для раскладки):
 A. ошибка записи → close-request → диалог; «Отмена» → окно живо; диск
    починен → close → save OK → окно закрыто (окон 0), флаг не залип;
 B. ошибка → «Повторить» при исправленной причине → окно закрыто;
 C. ошибка → «Закрыть без сохранения» → окно закрыто без записи;
 D. Ctrl+Q (request_quit) → «Повторить» при успехе → выход (окон 0,
    _shutting_down=True);
 E. после destroy окна _force_close не залипает: новое окно, правка,
    закрытие — сохраняется (не «без сохранения»).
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


def pump(ms):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.002)


def make_window(app):
    """Создать окно, дать Gtk раскладку (present на невидимом окне) и скрыть.

    После present()+set_visible(False) окно остаётся в списке окон
    приложения и корректно закрывается по GtkWindow.close() (в headless,
    без показа на экране — окно скрывается сразу же).
    """
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False)
    win.present()
    pump(30)
    win.set_visible(False)
    pump(120)
    return win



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


def press(dialog, label, pump_ms=120):
    """Нажать кнопку-ответ Adw.AlertDialog (как пользователь).

    `dialog.emit("response", ...)` напрямую нельзя: Adw.AlertDialog
    ожидает, что закрытие инициирует сам хост диалога — ручной emit
    оставляет хост в рассогласованном состоянии. Нажатие кнопки — штатный
    путь (dialog response → close → сигнал response).
    """
    for w in walk(dialog):
        if type(w).__name__ == "Button" and w.get_label() == label:
            w.emit("clicked")
            pump(pump_ms)
            return True
    raise AssertionError(f"кнопка {label!r} не найдена")


def break_note(notes, name="c.md"):
    import shutil
    path = os.path.join(notes, name)
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        os.remove(path)
    os.makedirs(path)  # каталог на месте файла → запись падает
    return path


def fix_note(path):
    import shutil
    shutil.rmtree(path, ignore_errors=True)


def main():
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    app.window = None
    app._force_close = False

    # ---------- A: «Отмена» → причина устранена → close() закрывает окно
    win = make_window(app)
    n = M.Note("c.md", "Заметка C")
    app.notes.append(n)
    app.switch_to(n)
    app.save_note(n)
    path = break_note(notes)
    n.text = "C правка"
    n.modified = True
    res = app.on_close_request(win)
    check("A1 ошибка записи: close-request отменён, диалог показан",
          res is True and app._save_error_dialog is not None and app.window is win)
    dlg = app._save_error_dialog
    press(dlg, "Отмена")
    check("A2 «Отмена»: диалог закрыт, окно живо, _force_close=False",
          app._save_error_dialog is None and app.window is win and app._force_close is False,
          f"dlg={app._save_error_dialog is not None} window={app.window is win} force={app._force_close}")
    fix_note(path)
    win.close()
    pump(200)
    check("A3 причина устранена → close(): окно закрыто (окон 0), файл записан",
          app.window is None and app.get_windows() == []
          and os.path.isfile(path)
          and open(path, encoding="utf-8").read() == "C правка",
          f"window={app.window} windows={len(app.get_windows())} file={os.path.isfile(path)}")
    check("A4 после фактического закрытия _force_close сброшен (destroy)",
          app._force_close is False, f"force={app._force_close}")

    # ---------- B: «Повторить» при успехе → окно закрывается
    win = make_window(app)
    app.notes.remove_all()
    n = M.Note("c.md", "Заметка C")
    app.notes.append(n)
    app.switch_to(n)
    app.save_note(n)
    path = break_note(notes)
    n.text = "C правка 2"
    n.modified = True
    res = app.on_close_request(win)
    dlg = app._save_error_dialog
    fix_note(path)
    press(dlg, "Повторить")
    pump(300)
    check("B1 «Повторить» при успехе: окно закрыто (окон 0), файл записан",
          app.window is None and app.get_windows() == []
          and open(path, encoding="utf-8").read() == "C правка 2",
          f"window={app.window} windows={len(app.get_windows())}")
    check("B2 после retry-закрытия _force_close=False", app._force_close is False,
          f"force={app._force_close}")
    app.on_window_destroy(win)

    # ---------- C: «Закрыть без сохранения» → окно закрыто, файл не записан
    win = make_window(app)
    app.notes.remove_all()
    n = M.Note("c.md", "Заметка C")
    app.notes.append(n)
    app.switch_to(n)
    app.save_note(n)
    path = break_note(notes)
    n.text = "C правка 3"
    n.modified = True
    app.on_close_request(win)
    dlg = app._save_error_dialog
    press(dlg, "Закрыть без сохранения")
    pump(300)
    check("C1 «Закрыть без сохранения»: окно закрыто (окон 0), файл не записан",
          app.window is None and app.get_windows() == [] and not os.path.isfile(path))
    # В headless destroy-сигнал может прийти чуть позже; при реальном закрытии
    # он сбрасывает _force_close. Дожидаемся или вызываем обработчик напрямую.
    if app._force_close:
        app.on_window_destroy(win)
    check("C2 после discard-закрытия _force_close сброшен (destroy)", app._force_close is False,
          f"force={app._force_close}")

    # ---------- D: Ctrl+Q → «Повторить» при успехе → выход
    win = make_window(app)
    app.notes.remove_all()
    n = M.Note("c.md", "Заметка C")
    app.notes.append(n)
    app.switch_to(n)
    app.save_note(n)
    path = break_note(notes)
    n.text = "C правка 4"
    n.modified = True
    quit_calls = []
    orig_quit = app.quit
    app.quit = lambda: quit_calls.append("quit")
    app._shutting_down = False
    app.request_quit()
    check("D1 Ctrl+Q при ошибке: не вышли, диалог показан",
          app._shutting_down is False and app.window is win and app._save_error_dialog is not None)
    fix_note(path)
    press(app._save_error_dialog, "Повторить")
    pump(300)
    check("D2 Ctrl+Q + «Повторить» при успехе: выход (окон 0, _shutting_down=True)",
          app._shutting_down is True and app.get_windows() == [] and app.window is None,
          f"shutting={app._shutting_down} windows={len(app.get_windows())}")
    check("D3 файл записан при retry-выходе",
          open(path, encoding="utf-8").read() == "C правка 4")
    app.quit = orig_quit
    app._shutting_down = False
    app.on_window_destroy(win) if app.window is not None else None

    # ---------- E: после destroy флаг не залипает на новом окне
    app._force_close = True  # имитируем «остался» после старого окна
    win = make_window(app)
    check("E1 build_window сбрасывает _force_close", app._force_close is False,
          f"force={app._force_close}")
    app.notes.remove_all()
    n = M.Note("e.md", "Заметка E")
    app.notes.append(n)
    app.switch_to(n)
    n.text = "E правка"
    n.modified = True
    res = app.on_close_request(win)
    pump(100)
    check("E2 новое окно: правка сохраняется при закрытии (не «без сохранения»)",
          res is False and app.window is None
          and open(os.path.join(notes, "e.md"), encoding="utf-8").read() == "E правка",
          f"res={res} window={app.window}")
    app.on_window_destroy(win)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep16_close: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
