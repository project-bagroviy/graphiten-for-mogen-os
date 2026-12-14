#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 18: пункт «Длительность анимации сайдбара» в окне настроек.

Пользователь попросил разместить его ПОД «Ширина сайдбара» (группа «Макет»),
диапазон 100 мс–1 с, применение на лету и сохранение; проверка в светлой и
тёмной теме.

* строка «Длительность анимации сайдбара» с SpinButton существует;
* она в группе «Макет» и идёт после строки «Ширина сайдбара» (по порядку y);
* в «Дополнительно» её больше нет;
* диапазон 100..1000, шаг 50; значение из настроек;
* смена значения: settings обновляется, _duration = value * 1.5, следующая
  анимация идёт с новой длительностью (проверяем по времени кадров);
* значение сохраняется в settings.json (после таймера дебаунса);
* обе темы: окно настроек строится, строка на месте.
"""
import json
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


def find_row(prefs, title):
    for w in walk(prefs):
        if type(w).__name__ == "ActionRow" and w.get_title() == title:
            return w
    return None


def group_of(prefs, row):
    """Группа (PreferencesGroup), содержащая row (подъём по родителям)."""
    node = row
    while node is not None:
        if type(node).__name__ == "PreferencesGroup":
            return node
        node = node.get_parent()
    return None


def ordered_walk(root):
    """Обход дерева в порядке детей (слева-направо, сверху-вниз)."""
    out = []
    def rec(w):
        out.append(w)
        c = w.get_first_child()
        while c is not None:
            rec(c)
            c = c.get_next_sibling()
    rec(root)
    return out


def row_index(group, row):
    """Порядок строки внутри PreferencesGroup (по порядку детей)."""
    rows = [w for w in ordered_walk(group) if type(w).__name__ == "ActionRow"]
    try:
        return rows.index(row)
    except ValueError:
        return -1


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app.settings.sidebar_collapsed = False
    app.settings.sidebar_animation_duration = 300
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False)
    win.present(); pump(30); win.set_visible(False); pump(80)
    win.present(); pump(30); win.set_visible(False); pump(60)

    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(60)
        app.build_preferences_window()
        prefs = app.prefs_window
        check(f"[{theme}] окно настроек создано", prefs is not None)
        width_row = find_row(prefs, "Ширина сайдбара")
        anim_row = find_row(prefs, "Длительность анимации сайдбара")
        check(f"[{theme}] строка «Длительность анимации сайдбара» есть", anim_row is not None)
        check(f"[{theme}] строка «Ширина сайдбара» есть", width_row is not None)
        if width_row is not None and anim_row is not None:
            gw = group_of(prefs, width_row)
            ga = group_of(prefs, anim_row)
            check(f"[{theme}] обе строки в группе «Макет»",
                  gw is not None and ga is gw and gw.get_title() == "Макет",
                  f"width={gw.get_title() if gw else None} anim={ga.get_title() if ga else None}")
            wi = row_index(gw, width_row)
            ai = row_index(ga, anim_row)
            check(f"[{theme}] длительность идёт ПОСЛЕ ширины сайдбара (в списке группы)",
                  ai > wi >= 0, f"index(width)={wi} index(anim)={ai}")
            # в «Дополнительно» её нет
            adv = [g for g in walk(prefs) if type(g).__name__ == "PreferencesGroup"
                   and g.get_title() == "Дополнительно"]
            check(f"[{theme}] в «Дополнительно» строки нет",
                  bool(adv) and group_of(prefs, anim_row) is not adv[0])
            # спин и диапазон
            spin = None
            for w in walk(anim_row):
                if type(w).__name__ == "SpinButton":
                    spin = w
            check(f"[{theme}] спин: диапазон 100..1000, шаг 50",
                  spin is not None and abs(spin.get_adjustment().get_lower() - 100) < 0.01
                  and abs(spin.get_adjustment().get_upper() - 1000) < 0.01
                  and abs(spin.get_adjustment().get_step_increment() - 50) < 0.01,
                  f"lower={spin.get_adjustment().get_lower() if spin else None} upper={spin.get_adjustment().get_upper() if spin else None}")
            check(f"[{theme}] спин показывает значение из настроек (300)",
                  spin is not None and int(spin.get_value()) == 300, str(int(spin.get_value()) if spin else None))
            if theme == "light":
                # применение на лету и сохранение
                spin.set_value(150)
                pump(400)
                check("50 смена спина: settings=150, *_duration=225 (×1.5), settings.json=150",
                      app.settings.sidebar_animation_duration == 150
                      and abs(app.sidebar_paned._duration - 225.0) < 0.01
                      and json.load(open(info.settings_path(), encoding="utf-8")).get("sidebar_animation_duration") == 150,
                      f"duration={app.sidebar_paned._duration} json={json.load(open(info.settings_path(), encoding='utf-8')).get('sidebar_animation_duration')}")
                # следующая анимация идёт с новой длительностью: замер кадров
                sp = app.sidebar_paned
                calls = []
                orig = sp._set_display_width
                sp._set_display_width = lambda w: (calls.append(time.monotonic()), orig(w))[1]
                t0 = time.monotonic()
                sp.set_reveal(False, animate=True)
                while time.monotonic() - t0 < 0.6:
                    pump(8)
                sp._set_display_width = orig
                span = (calls[-1] - t0) * 1000 if calls else 0
                check("51 следующая анимация использует новую длительность (~225 мс)",
                      180 <= span <= 320 and sp._clip.get_width() == 0,
                      f"span={span:.0f} мс frames={len(calls)} clip={sp._clip.get_width()}")
                sp.set_reveal(True, animate=False)
                pump(60)
                # вернём 300
                spin.set_value(300)
                pump(400)
        app.on_prefs_close(prefs)
        pump(60)
        check(f"[{theme}] после закрытия настроек prefs_window=None", app.prefs_window is None)

    win.set_visible(False)
    pump(80)
    check("главное окно скрыто", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep18_prefs_anim: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
