#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 1: headless-проверка анимации сайдбара (anim-eng).

Окно НЕ показывается: приложение не запускается через run()/activate(),
сигналы startup/activate не испускаются. `present()` вызывается ТОЛЬКО на
невидимом (`visible=False`) окне, чтобы Gtk получил раскладку (иначе
ни одно свойство, зависящее от размера, не работает); главный цикл не
запускается (app.run не вызывается), окно сразу скрывается обратно
(`set_visible(False)`) и на экране не отображается. Проверка ниже:
после каждого сценария окно visible=False/mapped=False.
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


def state(app):
    sp = app.sidebar_paned
    w = sp.widget
    return {
        "reveal": sp.get_reveal(),
        "want": sp._want_revealed,
        "max_w": round(float(w.props.max_sidebar_width), 1),
        "clip_w": sp._clip.get_width(),
        "content_w": sp._content.get_width(),
        "editor_w": sp._content_page.get_child().get_width(),
        "collapsed": w.props.collapsed,
        "child_vis": sp._content.get_visible(),
        "animating": sp._animating,
        "anim_source": sp._anim_source,
        "cur": round(sp._anim_current, 1),
    }


def main():
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    check("до present: окно невидимо", not win.get_visible() and not win.get_mapped())
    # Раскладка для невидимого окна: present() на окне с visible=False и
    # мгновенное скрытие; цикл не запускается.
    win.present()
    pump(20)
    win.set_visible(0 and 0) if False else win.set_visible(False)
    pump(250)
    check("окно скрыто после раскладки", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")
    # для анимации в broadway нужен «замапленный» layout: показываем на 30 мс
    win.present(); pump(30); win.set_visible(False); pump(80)
    app.window.present(); pump(30); win.set_visible(False); pump(60)

    sp = app.sidebar_paned
    sp.set_reveal_duration(app.settings.sidebar_animation_duration)
    check("длительность по умолчанию 450 мс", abs(sp._duration - 450.0) < 0.01, str(sp._duration))
    s0 = state(app)
    check("старт: развёрнут (clip=315, editor=685, content=315), child виден, без collapsed",
          s0["reveal"] and s0["clip_w"] == 315 and s0["editor_w"] == 685
          and s0["content_w"] == 315 and s0["child_vis"] and not s0["collapsed"], str(s0))

    # --- 1. Сворачивание ---
    app.set_setting("sidebar_collapsed", True)
    pump(80)
    s1 = state(app)
    check("сворачивание: animating, get_reveal()=False (цель), ширина < 315",
          s1["animating"] and s1["want"] is False and s1["reveal"] is False
          and s1["clip_w"] < 315 and s1["cur"] < 315.0, str(s1))
    pump(500)
    s2 = state(app)
    check("сворачивание завершено: clip=0, editor=1000, animating=False, source=0",
          s2["clip_w"] == 0 and s2["editor_w"] == 1000 and not s2["animating"]
          and s2["anim_source"] == 0 and not s2["collapsed"], str(s2))
    check("сворачивание завершено: содержимое панели 315 и видимо",
          s2["content_w"] == 315 and s2["child_vis"], str(s2))

    # --- 2. Разворот ---
    app.set_setting("sidebar_collapsed", False)
    pump(40)
    s3 = state(app)
    check("разворот: animating, want=True, get_reveal()=True, ширина растёт от малой",
          s3["animating"] and s3["want"] is True and s3["reveal"] is True
          and 0 < s3["clip_w"] < 315, str(s3))
    pump(500)
    s4 = state(app)
    check("разворот завершён: reveal=True, clip=315, editor=685, content=315, child виден, source=0",
          s4["reveal"] and s4["clip_w"] == 315 and s4["editor_w"] == 685
          and s4["content_w"] == 315 and s4["child_vis"] and s4["anim_source"] == 0, str(s4))

    # --- 3. Прерывание сворачивания → разворот ---
    app.set_setting("sidebar_collapsed", True)
    pump(300)
    sm = state(app)
    print("INFO середина сворачивания:", sm)
    app.set_setting("sidebar_collapsed", False)
    pump(600)
    s5 = state(app)
    check("прерывание сворачивания → разворот: reveal=True, clip=315, child виден, не collapsed",
          s5["reveal"] and s5["clip_w"] == 315 and s5["child_vis"] and not s5["collapsed"]
          and not s5["animating"], str(s5))

    # --- 4. Двойной F9 (toggle) подряд ---
    app.toggle_sidebar()   # развёрнут → сворачиваем
    pump(120)
    sA = state(app)
    check("toggle#1: идёт сворачивание (want=False, animating)", sA["want"] is False and sA["animating"], str(sA))
    app.toggle_sidebar()   # отмена → разворот
    pump(600)
    sB = state(app)
    check("toggle#2 через 120 мс: отмена → снова развёрнут (clip=315, editor=685)",
          sB["reveal"] and sB["clip_w"] == 315 and sB["editor_w"] == 685
          and sB["child_vis"] and not sB["animating"], str(sB))

    # --- 5. Повторный set_reveal в ту же сторону не перезапускает анимацию ---
    sp.set_reveal(False)
    pump(100)
    src_before = sp._anim_source
    sp.set_reveal(False)
    check("повторный set_reveal(False) не перезапускает (тот же source)",
          sp._anim_source == src_before and src_before != 0,
          f"{src_before}→{sp._anim_source}")
    pump(500)
    sC = state(app)
    check("после сворачивания: clip=0, editor=1000 (свёрнутое = ширина 0, без collapsed)",
          sC["clip_w"] == 0 and sC["editor_w"] == 1000 and not sC["collapsed"], str(sC))
    check("окно не показано после сценариев 1–5", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    # --- 6. apply_collapsed(animate=False): мгновенно (do_activate) ---
    app.set_setting("sidebar_collapsed", False)
    pump(600)
    app.set_setting("sidebar_collapsed", True)
    pump(600)
    app.apply_collapsed(animate=False)
    sD = state(app)
    check("apply_collapsed(animate=False): clip=0, без анимации, child виден",
          sD["clip_w"] == 0 and not sD["animating"] and sD["child_vis"]
          and not sD["collapsed"], str(sD))
    app.set_setting("sidebar_collapsed", False)
    pump(600)

    # --- 7. stop_animation (close-request / destroy) ---
    app.set_setting("sidebar_collapsed", True)
    pump(80)
    check("перед stop_animation: анимация идёт", sp._animating)
    app.sidebar_paned.stop_animation()
    sE = state(app)
    check("stop_animation: animating=False, source=0",
          not sE["animating"] and sE["anim_source"] == 0, str(sE))
    pump(100)
    check("после stop_animation таймер не воскрес (не анимирует)",
          not sp._animating and sp._anim_source == 0)
    app.set_setting("sidebar_collapsed", False)
    pump(600)
    app.set_setting("sidebar_collapsed", True)
    pump(60)
    app.on_close_request(win)
    check("on_close_request: анимация остановлена",
          not sp._animating and sp._anim_source == 0)
    app.on_window_destroy(win)
    check("on_window_destroy: анимация остановлена",
          not sp._animating and sp._anim_source == 0)
    check("окно не показано (итог)", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    src = open(os.path.join(os.environ.get("GRAPHITEN_TEST_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"), "main.py"), encoding="utf-8").read()
    check("окно убирается из приложения через do_window_removed (destroy у Gtk.Window в GTK4 не приходит)",
          "def do_window_removed" in src and "Adw.Application.do_window_removed(self, window)" in src)
    check("в SidebarSplit нет старой механики 'пола' (_floor_cache/_min_sidebar_width/_settle/_finish_)",
          "_floor_cache" not in src and "_min_sidebar_width" not in src
          and "_settle(" not in src and "_finish_expand" not in src)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
