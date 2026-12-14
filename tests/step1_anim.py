#!/usr/bin/env python3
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
    page = sp._sidebar_page
    child = page.get_child()
    return {
        "reveal": sp.get_reveal(),
        "collapsed": w.props.collapsed,
        "show_content": w.props.show_content,
        "max_w": round(float(w.props.max_sidebar_width), 1),
        "opacity": round(page.get_opacity(), 3),
        "child_vis": child.get_visible(),
        "animating": sp._animating,
        "anim_source": sp._anim_source,
        "target": sp._want_revealed,
        "floor_cache": sp._floor_cache,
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
    win.set_visible(False)
    pump(250)
    check("окно скрыто после раскладки", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    sp = app.sidebar_paned
    sp.set_reveal_duration(app.settings.sidebar_animation_duration)
    check("длительность по умолчанию 450 мс", abs(sp._duration - 450.0) < 0.01, str(sp._duration))
    floor = sp._min_sidebar_width()
    check("пол (measure minimum) > 0", floor > 0, f"floor={floor}")
    s0 = state(app)
    check("старт: развёрнут (collapsed=False, show_content=False), child виден, opacity=1",
          s0["reveal"] and not s0["collapsed"] and not s0["show_content"]
          and s0["child_vis"] and s0["opacity"] == 1.0 and s0["max_w"] == 315.0, str(s0))

    # --- 1. Сворачивание ---
    app.set_setting("sidebar_collapsed", True)
    pump(80)
    s1 = state(app)
    check("сворачивание: animating, target=False, get_reveal()=False (цель)",
          s1["animating"] and s1["target"] is False and s1["reveal"] is False, str(s1))
    check("сворачивание: ширина уменьшилась ниже 315", s1["max_w"] < 315.0,
          f"315→{s1['max_w']}")
    pump(500)
    s2 = state(app)
    check("сворачивание завершено: collapsed+show_content, animating=False, source=0",
          s2["collapsed"] and s2["show_content"] and not s2["animating"]
          and s2["anim_source"] == 0, str(s2))
    check("сворачивание завершено: max_w=315, opacity=1, child виден",
          s2["max_w"] == 315.0 and s2["opacity"] == 1.0 and s2["child_vis"], str(s2))

    # --- 2. Разворот ---
    app.set_setting("sidebar_collapsed", False)
    pump(40)
    s3 = state(app)
    check("разворот: animating, target=True, get_reveal()=True, collapsed снят",
          s3["animating"] and s3["target"] is True and s3["reveal"] is True
          and not (s3["collapsed"] and s3["show_content"]), str(s3))
    check("разворот: ширина растёт от малой (<315)", s3["max_w"] < 315.0, str(s3["max_w"]))
    pump(500)
    s4 = state(app)
    check("разворот завершён: reveal=True, collapsed=False, show_content=False, max_w=315, "
          "child виден, opacity=1, source=0",
          s4["reveal"] and not s4["collapsed"] and not s4["show_content"]
          and s4["max_w"] == 315.0 and s4["child_vis"] and s4["opacity"] == 1.0
          and s4["anim_source"] == 0, str(s4))

    # --- 3. Прерывание сворачивания ниже пола → разворот (A10-сценарий) ---
    app.set_setting("sidebar_collapsed", True)
    pump(300)
    sm = state(app)
    print("INFO середина сворачивания:", sm)
    app.set_setting("sidebar_collapsed", False)
    pump(600)
    s5 = state(app)
    check("прерывание сворачивания (ниже пола) → разворот: reveal=True, child виден, "
          "opacity=1, max_w=315",
          s5["reveal"] and not s5["collapsed"] and not s5["show_content"]
          and s5["child_vis"] and s5["opacity"] == 1.0 and s5["max_w"] == 315.0, str(s5))

    # --- 4. Двойной F9 (toggle) подряд ---
    app.toggle_sidebar()   # развёрнут → сворачиваем
    pump(120)
    sA = state(app)
    check("toggle#1: идёт сворачивание (target=False)", sA["target"] is False and sA["animating"], str(sA))
    app.toggle_sidebar()   # отмена → разворот
    pump(600)
    sB = state(app)
    check("toggle#2 через 120 мс: отмена → снова развёрнут",
          sB["reveal"] and not sB["collapsed"] and sB["child_vis"]
          and sB["opacity"] == 1.0 and sB["max_w"] == 315.0, str(sB))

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
    check("после сворачивания: collapsed=True", sC["collapsed"] and sC["show_content"], str(sC))
    check("окно не показано после сценариев 1–5", not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    # --- 6. apply_collapsed(animate=False): мгновенно (do_activate) ---
    app.set_setting("sidebar_collapsed", False)
    pump(600)
    app.set_setting("sidebar_collapsed", True)
    pump(600)
    app.apply_collapsed(animate=False)
    sD = state(app)
    check("apply_collapsed(animate=False): collapsed=True, без анимации, child виден",
          sD["collapsed"] and sD["show_content"] and not sD["animating"]
          and sD["child_vis"] and sD["opacity"] == 1.0, str(sD))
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


    # --- 8. stop_animation ниже пола → _finish_expand возвращает child ---
    app.set_setting("sidebar_collapsed", True)
    pump(600)  # свёрнут
    app.set_setting("sidebar_collapsed", False)
    pump(60)   # разворот идёт, ширина ниже пола, child скрыт
    mid = state(app)
    check("разворот до stop: child скрыт ниже пола", mid["child_vis"] is False and mid["animating"], str(mid))
    sp.stop_animation()
    sp._finish_expand()
    sF = state(app)
    check("_finish_expand после stop: child виден, reveal=True, collapsed=False",
          sF["child_vis"] and sF["reveal"] and not sF["collapsed"] and not sF["show_content"], str(sF))

    src = open(os.path.join(os.environ.get("GRAPHITEN_TEST_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"), "main.py"), encoding="utf-8").read()
    check("connect('destroy') есть в build_window",
          'win.connect("destroy", self.on_window_destroy)' in src)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
