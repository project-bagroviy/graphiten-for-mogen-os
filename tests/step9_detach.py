#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 9: headless-проверка A12 — detach_settings_window применяется сразу.

Окна не показываются на экране: register(None)+build_window (невидимое),
окно настроек создаётся без present (только build_preferences_window).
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


def find_switch(win, title_part):
    for w in walk(win):
        if type(w).__name__ == "SwitchRow" and title_part in (w.get_title() or ""):
            return w
    return None


def main():
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present()
    pump(20)
    win.set_visible(False)
    pump(150)

    # --- 1. окно настроек с detach=False: transient_for == главное окно
    app.build_preferences_window()
    prefs = app.prefs_window
    check("окно настроек создано и не показано (без present)",
          prefs is not None and not prefs.get_visible() and not prefs.get_mapped())
    check("detach=False: transient_for == главное окно", prefs.get_transient_for() is win,
          str(prefs.get_transient_for()))

    # --- 2. переключение SwitchRow «Открепленное окно настроек»
    switch = find_switch(prefs, "ткрепл")
    check("SwitchRow «Открепленное окно настроек» найден", switch is not None)
    # notify вызывает сохранённый в сигнале обработчик; перехватываем
    # через set_transient_for (который делает on_detach_settings_changed).
    calls = []
    orig_set_transient = prefs.set_transient_for
    def _spy_transient(parent):
        calls.append(parent)
        return orig_set_transient(parent)
    prefs.set_transient_for = _spy_transient
    switch.set_active(True)
    pump(30)
    check("SwitchRow → settings.detach_settings_window=True", app.settings.detach_settings_window is True)
    check("settings.json записан с detach_settings_window=true",
          json.load(open(info.settings_path(), encoding="utf-8")).get("detach_settings_window") is True,
          str(json.load(open(info.settings_path(), encoding="utf-8")).get("detach_settings_window")))
    check("открытое окно настроек сразу откреплено: transient_for is None",
          prefs.get_transient_for() is None, str(prefs.get_transient_for()))
    check("set_transient_for(None) вызван один раз (без рекурсии)", calls == [None], str(calls))

    # --- 3. обратно в откреплённое → transient снова главное окно
    switch.set_active(False)
    pump(30)
    check("обратно: settings=False, settings.json false",
          app.settings.detach_settings_window is False
          and json.load(open(info.settings_path(), encoding="utf-8")).get("detach_settings_window") is False)
    check("обратно: transient_for == главное окно", prefs.get_transient_for() is win)
    check("обратно: set_transient_for(win) вызван один раз",
          len(calls) == 2 and calls[0] is None and calls[-1] is win, str(calls))
    prefs.set_transient_for = orig_set_transient

    # --- 4. закрытие/повторное открытие при detach=True
    app.on_prefs_close(prefs)
    check("on_prefs_close: prefs_window=None", app.prefs_window is None)
    app.set_setting("detach_settings_window", True)  # откреплённое окно
    app.build_preferences_window()
    prefs2 = app.prefs_window
    check("новое окно при detach=True: transient_for is None", prefs2.get_transient_for() is None,
          str(prefs2.get_transient_for()))
    check("новое окно настроек не показано", not prefs2.get_visible() and not prefs2.get_mapped())
    # переключение обратно на этом окне
    sw2 = find_switch(prefs2, "ткрепл")
    check("во втором окне SwitchRow активен (detach=True)", sw2 is not None and sw2.get_active() is True)
    sw2.set_active(False)
    pump(30)
    check("переключение в откреплённое→main: transient_for == win", prefs2.get_transient_for() is win)
    check("главное окно не показано (итог)", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
