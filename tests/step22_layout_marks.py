#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 22: А1 (счётчик и скроллбар у правого края) и А2 (полоса под шапкой).

А1 (пожелание пользователя): счётчик «Строк · Слов · Символов» — всегда внизу
СПРАВА у правого края окна, внутри области редактора, и не зависит от ширины
колонки (narrow/medium/wide) и отступов; вертикальный скроллбар — всегда у
правого края окна, не двигается с колонкой и появляется только когда есть что
прокручивать.

Проверяется (broadway, mapped-окно):
  * рамка редактора (EditorPane) занимает всю ширину редактора (x + width =
    правый край окна); полей колонки у рамки нет;
  * счётчик: halign END, его правый край = правый край окна − margin_end,
    и это НЕ зависит от пресета editor_width/narrow|medium|wide;
  * поля КОЛОНКИ — у TextView (left/right margin = колонка + inner) и
    меняются с пресетом;
  * скроллбар: у правого края окна, появляется только когда есть что
    прокручивать (короткий текст — нет, длинный — есть; проверяем по
    vadjustment.upper/page_size и get_vscrollbar());
  * счётчик не перекрывается скроллбаром (скроллбар кончается выше счётчика);
  * после сворачивания сайдбара рамка/счётчик/скроллбар по-прежнему у правого
    края; обе темы (light/graphite).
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


def bounds(widget, root):
    ok, rect = widget.compute_bounds(root)
    if not ok:
        return None
    return (rect.get_x(), rect.get_y(), rect.get_width(), rect.get_height())


def relayout(app):
    """Форсировать layout-проход окна (broadway не даёт кадровых тиков)."""
    win = app.window
    if win is not None and win.get_width() > 0:
        win.queue_resize()
        win.allocate(win.get_width(), win.get_height(), -1, None)
        pump(80)


def set_preset(app, preset):
    app.set_setting("editor_width", preset)
    pump(120)
    relayout(app)


def open_note(app, name, text):
    for pos in range(app.notes.get_n_items()):
        if app.notes.get_item(pos).filename == name:
            break
    note = M.Note(name, text)
    app.notes.append(note)
    app.switch_to(note)
    app.save_note(note)
    pump(150)
    relayout(app)


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app.settings.sidebar_collapsed = False
    app.settings.editor_margins = True
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present()
    pump(400)

    short = M.Note("short.md", "Строка один\nСтрока два\nСтрока три")
    app.notes.append(short)
    app.switch_to(short)
    app.save_note(short)
    pump(200)
    relayout(app)

    frame = app.editor_box
    scrolled = frame.get_first_child()
    status = app.status_label
    win_w = win.get_width()
    fb = bounds(frame, win)
    sb = bounds(scrolled, win)
    stb = bounds(status, win)
    check("1  рамка редактора на всю ширину: x+width = правый край окна",
          fb is not None and abs(fb[0] + fb[2] - win_w) <= 2 and fb[2] > 300,
          f"frame={fb} win_w={win_w}")
    check("2  рамка редактора без боковых полей колонки (margin_start/end = 0)",
          frame.get_margin_start() == 0 and frame.get_margin_end() == 0,
          f"{frame.get_margin_start()}/{frame.get_margin_end()}")
    check("3  ScrolledWindow занимает рамку целиком (x,width совпадают с рамкой)",
          sb is not None and fb is not None
          and abs(sb[0] - fb[0]) <= 1 and abs((sb[0] + sb[2]) - (fb[0] + fb[2])) <= 1,
          f"frame={fb} scrolled={sb}")
    check("4  счётчик: halign END и правый край = правый край окна − margin_end",
          status.get_halign() == Gtk.Align.END and stb is not None
          and abs((stb[0] + stb[2]) - (win_w - status.get_margin_end())) <= 2,
          f"status={stb} halign={status.get_halign()} margin_end={status.get_margin_end()}")
    check("5  счётчик ниже области прокрутки (внизу, не перекрывает текст)",
          stb is not None and sb is not None and stb[1] >= sb[1] + sb[3] - 1,
          f"status_y={stb[1] if stb else None} scrolled_bottom={sb[1] + sb[3] if sb else None}")

    # --- А1: пресеты ширины колонки: счётчик и скроллбар не двигаются, колонка меняется
    for preset in ("narrow", "medium", "wide"):
        set_preset(app, preset)
        fb2 = bounds(frame, win)
        stb2 = bounds(status, win)
        tv_left = app.text_view.get_left_margin()
        tv_right = app.text_view.get_right_margin()
        expect_col = app._editor_margin
        check(f"6[{preset}] счётчик у правого края (не зависит от пресета)",
              stb2 is not None and abs((stb2[0] + stb2[2]) - (win_w - status.get_margin_end())) <= 2
              and abs(stb2[0] - stb[0]) <= 1,
              f"status={stb2}")
        check(f"6[{preset}] рамка/скролл занимают всю ширину редактора",
              fb2 is not None and abs(fb2[0] + fb2[2] - win_w) <= 2,
              f"frame={fb2}")
        check(f"6[{preset}] поля КОЛОНКИ у TextView (= колонка {expect_col} + inner) и > 0 для narrow",
              tv_left == expect_col + info.EDITOR_MARGIN_INNER
              and tv_right == expect_col + info.EDITOR_MARGIN_INNER
              and (preset == "wide" or expect_col > 0),
              f"left={tv_left} right={tv_right} col={expect_col}")

    # --- А1: скроллбар только когда есть что прокручивать
    adj = scrolled.get_vadjustment()
    vbar = scrolled.get_vscrollbar()
    check("7  короткий текст: прокрутки нет (upper <= page_size)",
          adj.get_upper() <= adj.get_page_size() + 1,
          f"upper={adj.get_upper():.0f} page={adj.get_page_size():.0f}")
    # В overlay-режиме скроллбар существует, но «не виден» (mapped=False ИЛИ
    # opacity 0 до наведения). Надёжный признак «нечего прокручивать» —
    # upper <= page_size; полосу проверяем по верхней грани.
    vb_short = bounds(vbar, win) if vbar is not None else None
    check("8  короткий текст: полосы прокрутки нет (опция: не mapped или zero-opacity)",
          vbar is not None and (not vbar.get_mapped() or vbar.get_opacity() == 0.0
                                or not vbar.get_visible()),
          f"mapped={vbar.get_mapped() if vbar else None} opacity={vbar.get_opacity() if vbar else None} vis={vbar.get_visible() if vbar else None} bounds={vb_short}")
    open_note(app, "long.md", "\n".join(f"Строка {i}" for i in range(200)))
    adj = scrolled.get_vadjustment()
    vbar = scrolled.get_vscrollbar()
    check("9  длинный текст: прокрутка есть (upper > page_size)",
          adj.get_upper() > adj.get_page_size() + 1,
          f"upper={adj.get_upper():.0f} page={adj.get_page_size():.0f}")
    vb = bounds(vbar, win) if vbar is not None else None
    check("10 длинный текст: скроллбар у правого края окна и mapped",
          vbar is not None and vbar.get_mapped() and vb is not None
          and abs((vb[0] + vb[2]) - win_w) <= 2,
          f"vbar={vb} mapped={vbar.get_mapped() if vbar else None}")
    check("11 скроллбар не перекрывает счётчик (заканчивается выше него)",
          vb is not None and stb is not None and vb[1] + vb[3] <= stb[1] + 1,
          f"vbar_bottom={vb[1] + vb[3] if vb else None} status_y={stb[1]}")
    # Свежий замер (под нагрузкой предыдущий vb мог быть снят до аллокации).
    relayout(app)
    vbar = scrolled.get_vscrollbar()
    vb = bounds(vbar, win) if vbar is not None else None
    set_preset(app, "narrow")
    relayout(app)
    vbar = scrolled.get_vscrollbar()
    vb2 = bounds(vbar, win) if vbar is not None else None
    # Ширина overlay-полосы в broadway может меняться (11/24 px — «наведение»/
    # анимация); главное — правый край всегда у правого края окна.
    check("12 скроллбар не двигается при смене пресета (правый край у правого края окна)",
          vb2 is not None and vb is not None
          and abs((vb2[0] + vb2[2]) - win_w) <= 2
          and abs((vb[0] + vb[2]) - win_w) <= 2,
          f"wide={vb} narrow={vb2}")

    # --- после сворачивания сайдбара счётчик/скроллбар у правого края
    app.set_setting("sidebar_collapsed", True)
    app.apply_collapsed(animate=False)
    pump(200)
    relayout(app)
    stb3 = bounds(status, win)
    vbar = scrolled.get_vscrollbar()
    vb3 = bounds(vbar, win) if vbar is not None else None
    check("13 после сворачивания сайдбара: счётчик у правого края",
          stb3 is not None and abs((stb3[0] + stb3[2]) - (win_w - status.get_margin_end())) <= 2,
          f"status={stb3}")
    check("14 после сворачивания: скроллбар у правого края",
          vb3 is not None and abs((vb3[0] + vb3[2]) - win_w) <= 2, f"vbar={vb3}")
    app.set_setting("sidebar_collapsed", False)
    app.apply_collapsed(animate=False)
    pump(200)
    relayout(app)

    # --- обе темы: раскладка та же
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(200)
        relayout(app)
        stb4 = bounds(status, win)
        fbt = bounds(frame, win)
        check(f"15[{theme}] счётчик у правого края, рамка на всю ширину",
              stb4 is not None and abs((stb4[0] + stb4[2]) - (win_w - status.get_margin_end())) <= 2
              and fbt is not None and abs(fbt[0] + fbt[2] - win_w) <= 2,
              f"status={stb4} frame={fbt}")
    app.set_setting("theme", "system")
    pump(100)

    # --- пустое состояние: редактор не выбран в stack (в broadway скрытые
    # дети стека остаются mapped без кадрового тика — проверяем по stack)
    app.notes.remove_all()
    app.switch_to(None)
    pump(150)
    relayout(app)
    check("16 без заметок: stack показывает «empty» (редактор не активен), счётчик пуст; сайдбар — пустой список",
          app.stack.get_visible_child_name() == "empty" and status.get_text() == ""
          and app.sidebar_stack.get_visible_child_name() == "list",
          f"stack={app.stack.get_visible_child_name()} sidebar={app.sidebar_stack.get_visible_child_name()} status={status.get_text()!r}")

    # ---------- А2: полоса под шапкой (1 px, чёрная, статичная) ----------
    # Линия — border-bottom главной шапки (CSS-класс app-main-header в
    # BASE_CSS, цвет #000000, не зависит от темы); шапки сайдбара/настроек/
    # диалогов не затрагиваются.
    import themes as _th
    check("A2-1 главная шапка имеет класс app-main-header",
          app.header.has_css_class("app-main-header"))
    sidebar_hdr = app.sidebar_toolbar.get_first_child() if app.sidebar_toolbar else None
    check("A2-2 шапка сайдбара без app-main-header (полоса — только у главной)",
          sidebar_hdr is not None and not sidebar_hdr.has_css_class("app-main-header"),
          str(sidebar_hdr.get_css_classes() if sidebar_hdr else None))
    base = _th.BASE_CSS
    check("A2-3 в BASE_CSS: headerbar.app-main-header — 1px чёрная линия (inset box-shadow, без роста высоты)",
          "headerbar.app-main-header" in base
          and "box-shadow: inset 0 -1px 0 #000000" in base)
    # палитры тем не переопределяют цвет полосы (их правило headerbar — слабее
    # по специфичности: headerbar.app-main-header (0,1,1) > headerbar (0,0,1))
    for tid in _th.THEME_ORDER:
        pal = _th.THEMES[tid]["palette"]
        css = _th.palette_css(pal)
        check(f"A2-4[{tid}] палитра не задаёт app-main-header (цвет полосы — всегда #000)",
              "app-main-header" not in css)
    # на mapped-окне после смены темы CSS применяется (в broadway с задержкой):
    # полоса — часть шапки (border-bottom), шапка заканчивается на границе контента.
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(400)
        relayout(app)
        hb = bounds(app.header, win)
        cb = bounds(app.content_area, win)
        check(f"A2-5[{theme}] шапка с полосой: низ шапки ≤ верх контента (полоса не перекрывает контент)",
              hb is not None and cb is not None and hb[1] + hb[3] <= cb[1] + 1,
              f"header={hb} content={cb}")
        # Линия — inset-тень, поэтому высота шапки (get_height) не растёт от
        # самой полосы: в светлой/графите есть 1px border палитры (measure 47),
        # в system — 46; главное, что measure − height ≤ 1.
        m = app.header.measure(Gtk.Orientation.VERTICAL, -1)
        check(f"A2-5b[{theme}] полоса не добавляет высоты сверх шапки (measure − height ≤ 1)",
              m[0] - app.header.get_height() <= 1 and m[0] >= app.header.get_height(),
              f"height={app.header.get_height()} measure={m[:2]}")
        check(f"A2-6[{theme}] полоса во всю ширину окна (шапка от левого до правого края)",
              hb is not None and hb[0] <= 1 and hb[0] + hb[2] >= win.get_width() - 1,
              f"header={hb} win_w={win.get_width()}")
        # при свёрнутом сайдбаре полоса на месте
        app.set_setting("sidebar_collapsed", True)
        app.apply_collapsed(animate=False)
        pump(200)
        relayout(app)
        hb2 = bounds(app.header, win)
        check(f"A2-7[{theme}] при свёрнутом сайдбаре шапка с полосой на месте (та же ширина/низ)",
              hb2 is not None and hb is not None and abs(hb2[3] - hb[3]) <= 1
              and hb2[0] <= 1 and hb2[0] + hb2[2] >= win.get_width() - 1,
              f"{hb2}")
        app.set_setting("sidebar_collapsed", False)
        app.apply_collapsed(animate=False)
        pump(150)
    app.set_setting("theme", "system")
    pump(300)

    win.set_visible(False)
    pump(80)
    check("17 главное окно скрыто", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep22_layout_marks: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
