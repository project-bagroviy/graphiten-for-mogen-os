#!/usr/bin/env python3
"""ШАГ 8: headless-проверка FSM сайдбара (A10+A11): _want_revealed + _settle.

Окно не показывается: present() на невидимом окне для раскладки и сразу
set_visible(False).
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


def st(app):
    sp = app.sidebar_paned
    w = sp.widget
    page = sp._sidebar_page
    return {
        "reveal": sp.get_reveal(), "want": sp._want_revealed,
        "collapsed": w.props.collapsed, "show_content": w.props.show_content,
        "max_w": round(float(w.props.max_sidebar_width), 1),
        "opacity": round(page.get_opacity(), 3),
        "child_vis": page.get_child().get_visible(),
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

    # E1: libadwaita сама свернула (свойства поменялись без set_reveal)
    sp.widget.props.show_content = False
    sp.widget.props.collapsed = True
    sp.widget.props.show_content = True
    check("E1 libadwaita collapse: get_reveal()=False (читает свойства)", sp.get_reveal() is False, str(st(app)))
    sp.set_reveal(True)
    pump(600)
    s = st(app)
    check("E1 set_reveal(True) после внешнего collapse → развёрнут",
          s["reveal"] and not s["collapsed"] and not s["show_content"] and s["child_vis"]
          and s["opacity"] == 1.0 and s["max_w"] == 315.0 and not s["animating"], str(s))

    # E2: повторный set_reveal(False), когда уже свёрнуто
    sp.set_reveal(False)
    pump(600)
    src_before = sp._anim_source
    sp.set_reveal(False)
    s = st(app)
    check("E2 повторный set_reveal(False) в свёрнутом: без анимации, source не создан",
          not s["animating"] and s["src"] == 0 and s["collapsed"] and not s["want"], str(s))

    # E3: animate=False в обе стороны
    sp.set_reveal(True, animate=False)
    s = st(app)
    check("E3 animate=False развернуть: want=True, reveal=True, child_vis",
          s["want"] and s["reveal"] and not s["collapsed"] and s["child_vis"] and s["opacity"] == 1.0, str(s))
    sp.set_reveal(False, animate=False)
    s = st(app)
    check("E3 animate=False свернуть: want=False, collapsed, child_vis",
          not s["want"] and s["collapsed"] and s["show_content"] and s["child_vis"] and s["opacity"] == 1.0, str(s))

    # E4: прерывание сворачивания на 100 мс (фаза A) через toggle
    sp.set_reveal(True, animate=False)
    app.set_setting("sidebar_collapsed", True)
    pump(100)
    sA = st(app)
    check("E4 прерывание фазы A: animating, want=False", sA["animating"] and sA["want"] is False, str(sA))
    app.toggle_sidebar()
    pump(650)
    s = st(app)
    check("E4 toggle на фазе A → снова развёрнут, setting=False",
          s["reveal"] and not s["collapsed"] and s["child_vis"] and s["opacity"] == 1.0
          and app.settings.sidebar_collapsed is False, str(s))

    # E5: прерывание на 300 мс (ниже пола, child скрыт) → разворот
    app.set_setting("sidebar_collapsed", True)
    pump(300)
    sB = st(app)
    check("E5 на 300 мс: ниже пола, child скрыт, want=False, animating",
          sB["child_vis"] is False and sB["animating"] and sB["want"] is False, str(sB))
    app.set_setting("sidebar_collapsed", False)
    pump(650)
    s = st(app)
    check("E5 разворот после фазы B: reveal=True, child_vis, opacity=1, max_w=315",
          s["reveal"] and not s["collapsed"] and s["child_vis"] and s["opacity"] == 1.0
          and s["max_w"] == 315.0 and not s["animating"], str(s))

    # E6: _settle восстанавливает child после stop_animation
    app.set_setting("sidebar_collapsed", True)
    pump(300)
    sp.stop_animation()
    check("после stop_animation: child скрыт (анимация прервана ниже пола)",
          sp._sidebar_page.get_child().get_visible() is False, str(st(app)))
    sp._want_revealed = True
    sp._finish_expand()
    check("_finish_expand → _settle: child виден, reveal=True, want=True",
          sp._sidebar_page.get_child().get_visible() and sp.get_reveal() and sp._want_revealed, str(st(app)))

    # want не отстаёт после раннего выхода «уже в этом состоянии»
    sp.set_reveal(False, animate=False)  # свёрнут, want=False
    sp._want_revealed = True  # сымитируем отставшую цель
    sp.set_reveal(False)  # уже свёрнуто → ранний return
    check("ранний return set_reveal(False) при свёрнутом фиксирует want=False",
          sp._want_revealed is False, str(sp._want_revealed))

    # старт со свёрнутым из настроек (то же приложение: свёрнутое состоян + apply_collapsed)
    win.set_visible(False)
    pump(100)
    check("окно не показано (итог)", not win.get_visible() and not win.get_mapped())
    app.set_setting("sidebar_collapsed", True)
    app.apply_collapsed(animate=False)
    s2 = st(app)
    check("свёрнутое состояние + apply_collapsed(animate=False): collapsed=True, reveal=False, want=False, child_vis=True",
          s2["collapsed"] and s2["show_content"] and s2["reveal"] is False
          and s2["want"] is False and s2["child_vis"], str(s2))

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
