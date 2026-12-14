#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 8/16: headless-проверка состояний сайдбара (новая клип-модель).

Целевое состояние — `_want_revealed`; `get_reveal()` во время анимации
отвечает целью; в wide-режиме свёрнуто = `max_sidebar_width = 0` (без
`collapsed`, который пересобирает дерево). Содержимое панели всегда видимо
(opacity 1), «пола» больше нет. Окно не показывается: present() на невидимом
окне и сразу set_visible(False), broadway-дисплей (tests/run_all.sh).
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


def st(app):
    sp = app.sidebar_paned
    w = sp.widget
    clip = sp._clip
    return {
        "reveal": sp.get_reveal(), "want": sp._want_revealed,
        "collapsed": w.props.collapsed, "show_content": w.props.show_content,
        "max_w": round(float(w.props.max_sidebar_width), 1),
        "clip_w": clip.get_width(),
        "child_vis": sp._content.get_visible(),
        "animating": sp._animating, "src": sp._anim_source,
    }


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
    sp = app.sidebar_paned
    sp.set_reveal_duration(app.settings.sidebar_animation_duration)
    check("старт: want=True, reveal=True, collapsed=False", sp._want_revealed and sp.get_reveal() and not sp.widget.props.collapsed, str(st(app)))

    # E1: повторный set_reveal(False), когда уже свёрнуто
    sp.set_reveal(False)
    pump(600)
    sp.set_reveal(False)
    s = st(app)
    check("E2 повторный set_reveal(False) в свёрнутом: без анимации, source не создан",
          not s["animating"] and s["src"] == 0 and not s["want"] and s["clip_w"] == 0, str(s))

    # E3: animate=False в обе стороны
    sp.set_reveal(True, animate=False)
    s = st(app)
    check("E3 animate=False развернуть: want=True, reveal=True, clip=315, child_vis",
          s["want"] and s["reveal"] and s["clip_w"] == 315 and s["child_vis"], str(s))
    sp.set_reveal(False, animate=False)
    s = st(app)
    check("E3 animate=False свернуть: want=False, clip=0, child_vis (без collapsed)",
          not s["want"] and s["clip_w"] == 0 and s["child_vis"] and not s["collapsed"], str(s))

    # E4: прерывание сворачивания на 100 мс через toggle → разворот
    sp.set_reveal(True, animate=False)
    app.set_setting("sidebar_collapsed", True)
    pump(100)
    sA = st(app)
    check("E4 прерывание: animating, want=False, панель частично свёрнута",
          sA["animating"] and sA["want"] is False and 0 < sA["clip_w"] < 315, str(sA))
    app.toggle_sidebar()
    pump(650)
    s = st(app)
    check("E4 toggle в полёте → снова развёрнут, setting=False",
          s["reveal"] and s["clip_w"] == 315 and s["child_vis"]
          and app.settings.sidebar_collapsed is False, str(s))

    # E5: прерывание на 300 мс (панель уже почти свёрнута) → разворот
    app.set_setting("sidebar_collapsed", True)
    pump(300)
    sB = st(app)
    check("E5 на 300 мс: animating, want=False, child виден (без скрытия)",
          sB["animating"] and sB["want"] is False and sB["child_vis"], str(sB))
    app.set_setting("sidebar_collapsed", False)
    pump(650)
    s = st(app)
    check("E5 разворот после прерывания: reveal=True, clip=315, child_vis, не animating",
          s["reveal"] and s["clip_w"] == 315 and s["child_vis"] and not s["animating"], str(s))

    # E6: stop_animation посреди полёта: источник снят, панель на текущей ширине,
    # содержимое видимо (никакого «скрытого» состояния)
    app.set_setting("sidebar_collapsed", True)
    pump(120)
    mid = sp._clip.get_width()
    sp.stop_animation()
    s6 = st(app)
    check("stop_animation в полёте: источник снят, панель на текущей ширине, child виден",
          not s6["animating"] and s6["src"] == 0 and s6["clip_w"] == mid and s6["child_vis"], str(s6))
    # состояние остаётся согласованным: get_reveal() отвечает намерением
    check("после stop_animation: want=False (намерение сохранено)", sp._want_revealed is False)
    sp.set_reveal(False, animate=False)
    pump(30)

    # want не отстаёт после раннего выхода «уже в этом состоянии»
    sp.set_reveal(False, animate=False)
    sp._want_revealed = True  # сымитируем отставшую цель
    sp.set_reveal(False)  # уже свёрнуто → ранний return
    check("ранний return set_reveal(False) при свёрнутом фиксирует want=False",
          sp._want_revealed is False, str(sp._want_revealed))

    # старт со свёрнутым из настроек
    win.set_visible(False)
    pump(100)
    check("окно не показано (итог)", not win.get_visible() and not win.get_mapped())
    app.set_setting("sidebar_collapsed", True)
    app.apply_collapsed(animate=False)
    s2 = st(app)
    check("свёрнутое состояние + apply_collapsed(animate=False): reveal=False, want=False, clip=0, child_vis",
          s2["reveal"] is False and s2["want"] is False and s2["clip_w"] == 0
          and s2["child_vis"] and not s2["collapsed"], str(s2))

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
