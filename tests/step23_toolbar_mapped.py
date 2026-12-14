#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 23: toolbar_size на ПОКАЗАННОМ (mapped) окне (Б1, приёмка-3).

Приёмка-3 сообщила, что «Размер панели» не применяется на показанном окне
(шапка всегда 46). Проверка показала: это артефакт broadway — при отсутствии
кадрового клока (frame-clock) пересчёт CSS приходит с задержкой 0.3–1.2 с
(на реальном Wayland стиль применяется на следующем кадре). Здесь проверяем
на mapped-окне с ПОЛЛИНГОМ до 2.5 с:

  * normal → 46, compact → 34, small → 28 (TOOLBAR_SIZES: height);
  * кнопки шапки меняются по TOOLBAR_SIZES (button: normal 32, compact 22,
    small 20; windowcontrols — своим padding);
  * обратные переходы (small → compact → normal → small → normal);
  * «Размер панели» меняет ТОЛЬКО главную шапку (класс app-main-header):
    шапка сайдбара («Мои заметки») остаётся прежней высоты; пресеты
    настроек/диалоги не затронуты (селектор toolbarview > .top-bar
    headerbar.app-main-header);
  * обе темы (light/graphite): после смены темы высота шапки соответствует
    текущему toolbar_size;
  * в light/graphite measure − height ≤ 1 (прозрачный border палитры из-за
    полосы А2 не добавляет высоты).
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
from gi.repository import GLib, Gtk  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402
import themes as TH  # noqa: E402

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


def wait_height(widget, want, timeout=2.5):
    """Ждать, пока высота виджета станет want (в broadway CSS с задержкой)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if widget.get_height() == want:
            return True, round((time.monotonic() - t0) * 1000)
        pump(50)
    return False, round((time.monotonic() - t0) * 1000)


def icon_buttons(header):
    return [b for b in walk(header)
            if type(b).__name__ == "Button" and b.get_icon_name()]


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app.settings.sidebar_collapsed = False
    app.settings.toolbar_size = "normal"
    app.build_window()
    win = app.window
    win.set_default_size(1000, 800)
    win.present()
    pump(400)

    hdr = app.header
    ok, ms = wait_height(hdr, TH.TOOLBAR_SIZES["normal"]["height"])
    check("1  mapped-окно: normal → шапка 46 (TOOLBAR_SIZES normal)", ok and hdr.get_height() == 46,
          f"h={hdr.get_height()} за {ms} мс")
    check("2  класс app-main-header на главной шапке (селектор toolbar_css)",
          hdr.has_css_class("app-main-header"))
    sidebar_hdr = [w for w in walk(app.sidebar_toolbar) if type(w).__name__ == "HeaderBar"][0]
    sb0 = sidebar_hdr.get_height()

    def btn_measure():
        ib = icon_buttons(hdr)
        return ib[0].measure(Gtk.Orientation.HORIZONTAL, -1)[0] if ib else 0

    for ts in ("small", "compact", "normal", "small", "compact", "normal"):
        want = TH.TOOLBAR_SIZES[ts]["height"]
        app.set_setting("toolbar_size", ts)
        ok, ms = wait_height(hdr, want)
        check(f"3[{ts}] mapped: шапка = {want} (применилось за {ms} мс, поллинг ≤ 2.5 с)",
              ok and hdr.get_height() == want, f"h={hdr.get_height()}")
        # кнопка (icon) не меньше запрошенного button из TOOLBAR_SIZES
        want_btn = TH.TOOLBAR_SIZES[ts]["button"]
        check(f"3[{ts}] кнопка шапки ≥ {want_btn} px (TOOLBAR_SIZES button)",
              btn_measure() >= want_btn, f"btn={btn_measure()}")
        check(f"3[{ts}] шапка сайдбара не меняется (остаётся {sb0})",
              sidebar_hdr.get_height() == sb0, f"sidebar={sidebar_hdr.get_height()}")
        # measure − height ≤ 1 (полоса А2 — inset, не добавляет высоты)
        m = hdr.measure(Gtk.Orientation.VERTICAL, -1)[0]
        check(f"3[{ts}] measure − height ≤ 1 (полоса не раздувает шапку)",
              m - hdr.get_height() <= 1, f"measure={m} height={hdr.get_height()}")

    # обе темы: после смены темы высота — по текущему toolbar_size
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(300)
        hdr_now = hdr.get_height()
        check(f"4[{theme}] после смены темы высота шапки соответствует toolbar_size",
              hdr_now == TH.TOOLBAR_SIZES["normal"]["height"], f"h={hdr_now}")
        app.set_setting("toolbar_size", "small")
        ok, ms = wait_height(hdr, 28)
        check(f"4[{theme}] в теме {theme} small → 28 на mapped", ok, f"h={hdr.get_height()} за {ms} мс")
        app.set_setting("toolbar_size", "normal")
        ok, ms = wait_height(hdr, 46)
        check(f"4[{theme}] в теме {theme} обратно normal → 46", ok, f"h={hdr.get_height()} за {ms} мс")
    app.set_setting("theme", "system")
    pump(200)

    # Настройки/диалог переименования: их шапки не app-main-header
    app._menu_note = M.Note("t.md", "Заметка")
    app.notes.append(app._menu_note)
    app._menu_rename()
    pump(200)
    rd = app.rename_dialog
    if rd is not None:
        rdh = [w for w in walk(rd) if type(w).__name__ == "HeaderBar"]
        check("5  шапка диалога переименования без app-main-header (toolbar_size не влияет)",
              bool(rdh) and not rdh[0].has_css_class("app-main-header"))
        rd.close()
        pump(100)

    win.set_visible(False)
    pump(80)
    check("6  главное окно скрыто", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep23_toolbar_mapped: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
