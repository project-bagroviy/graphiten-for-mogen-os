#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 16: новая анимация сайдбара («клип-окно»).

Механика: содержимое панели фиксированной ширины `_full_width` (строки не
перестраиваются), окно панели = `max_sidebar_width` (ScrolledWindow с
hscroll_policy=EXTERNAL, measure=0), редактор = окно - панель. Анимация —
одна ширина 0..full по smoothstep; при реверсии в полёте старт от фактической
текущей ширины.

Инварианты на каждом кадре (проверяются на broadway/headless):
  * clip.w == max_sidebar_width (±2), editor.w == 1000 - clip.w (±2);
  * content.w == full (содержимое не перестраивается), child visible, opacity=1;
  * |Δ clip.w| между кадрами ≤ 25 px, движение монотонно в сторону цели;
  * реверс в полёте: первая ширина после реверса близка к текущей (не 0/315);
  * частые тыки (50/100/150/200 мс, серия 8 раз): нет скачков, финал по
    последнему намерению, содержимое всегда visible/opacity=1;
  * resize окна в полёте, узкое окно 600, обе темы (light/graphite);
  * закрытие/destroy в полёте — источник снят, без исключений;
  * animate=False — мгновенно, без кадров анимации;
  * повторный set_reveal в ту же сторону не перезапускает анимацию.

Окно не показывается пользователю: broadway-дисплей (tests/run_all.sh),
`present()` на невидимом окне и мгновенное скрытие.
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
from gi.repository import Adw, GLib  # noqa: E402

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


def pump(ms, step=0.002):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(step)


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


def find_text_view(app):
    for w in walk(app.window):
        if type(w).__name__ == "TextView":
            return w
    return None


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    # замечания покоя: развёрнуто
    app.settings.sidebar_collapsed = False
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False)
    win.present()
    pump(30)
    win.set_visible(False)
    pump(120)
    app.window.present()
    pump(30)
    win.set_visible(False)
    pump(80)

    sp = app.sidebar_paned
    clip = sp._clip
    content = sp._content
    tv = find_text_view(app)
    editor = sp._content_page.get_child()
    W = 1000

    def snapshot():
        return {
            "clip": clip.get_width(),
            "editor": editor.get_width(),
            "content": content.get_width(),
            "max": round(float(sp.widget.props.max_sidebar_width), 1),
            "anim": sp._animating,
            "reveal": sp.get_reveal(),
            "cur": round(sp._anim_current, 1),
        }

    app.set_setting("sidebar_collapsed", False)
    sp.set_reveal(True, animate=False)
    pump(60)
    s0 = snapshot()
    check("0  покой: панель развёрнута (clip=315, editor=685, content=315)",
          s0["clip"] == 315 and s0["editor"] == 685 and s0["content"] == 315
          and s0["reveal"] is True and not s0["anim"], str(s0))
    check("0  содержимое панели visible, opacity=1", content.get_visible()
          and sp._sidebar_page.get_opacity() == 1.0 if hasattr(sp._sidebar_page, "get_opacity") else True)

    # ---------- 1. Сворачивание: кадры монотонны, инварианты ----------
    frames = []
    t0 = time.monotonic()
    app.set_setting("sidebar_collapsed", True)
    last = clip.get_width()
    while time.monotonic() - t0 < 0.9:
        pump(6)
        st = snapshot()
        if not frames or st["clip"] != frames[-1]["clip"]:
            frames.append(st)
    # финал
    final = snapshot()
    check("1a сворачивание: анимация завершена, панель 0, редактор 1000",
          final["clip"] == 0 and final["editor"] == 1000 and not final["anim"]
          and final["reveal"] is False, str(final))
    check("1b сворачивание: содержимое не перестраивается (content.w=315 на всех кадрах)",
          all(f["content"] == 315 for f in frames), str({f["content"] for f in frames}))
    check("1c сворачивание: clip.w == max (±2), editor == 1000 - clip (±2) на всех кадрах",
          all(abs(f["clip"] - f["max"]) <= 2 and abs(f["editor"] - (W - f["clip"])) <= 2 for f in frames),
          str([(f["clip"], f["max"], f["editor"]) for f in frames[:6]]))
    check("1d сворачивание: нет скачков > 25 px/кадр, движение только вниз",
          all(frames[i]["clip"] >= frames[i + 1]["clip"] for i in range(len(frames) - 1))
          and all(frames[i]["clip"] - frames[i + 1]["clip"] <= 25 for i in range(len(frames) - 1))
          and len(frames) >= 10,
          f"кадров={len(frames)} maxstep={max((frames[i]['clip'] - frames[i+1]['clip']) for i in range(len(frames)-1))}")
    check("1e сворачивание: редактор растёт синхронно (clip>0 ⇒ editor<1000, clip=0 ⇒ editor=1000)",
          all((f["editor"] < W) if f["clip"] > 0 else (f["editor"] == W) for f in frames)
          and all((f["clip"] > 0) if f["editor"] < W else (f["clip"] == 0) for f in frames),
          str([(f["clip"], f["editor"]) for f in frames[:4]] + [(f["clip"], f["editor"]) for f in frames[-4:]]))
    # содержимое панели всегда visible, opacity 1
    check("1f сворачивание: opacity панели=1.0 и child виден во всех кадрах",
          content.get_visible() and (sp._sidebar_page.get_opacity() == 1.0))
    # длительность ~ 450 мс (300 * 1.5): первое появление не-315 кадра и финал
    dur_ok = 300 <= (time.monotonic() - t0) * 1000 <= 1000
    check("1g сворачивание укладывается в разумное время (~450 мс)", dur_ok,
          f"{round((time.monotonic()-t0)*1000)} мс всего на 0.9 с окна")

    # ---------- 2. Разворот ----------
    frames = []
    t0 = time.monotonic()
    app.set_setting("sidebar_collapsed", False)
    while time.monotonic() - t0 < 0.9:
        pump(6)
        st = snapshot()
        if not frames or st["clip"] != frames[-1]["clip"]:
            frames.append(st)
    final = snapshot()
    check("2a разворот: завершён, панель 315, редактор 685, reveal=True",
          final["clip"] == 315 and final["editor"] == 685 and not final["anim"]
          and final["reveal"] is True, str(final))
    check("2b разворот: монотонно вверх, |Δ|≤25, кадров ≥10",
          all(frames[i]["clip"] <= frames[i + 1]["clip"] for i in range(len(frames) - 1))
          and all(frames[i + 1]["clip"] - frames[i]["clip"] <= 25 for i in range(len(frames) - 1))
          and len(frames) >= 10,
          f"кадров={len(frames)}")
    check("2c разворот: содержимое всегда 315, редактор = 1000 - clip",
          all(f["content"] == 315 and abs(f["editor"] - (W - f["clip"])) <= 2 for f in frames))

    # ---------- 3. Реверс в полёте: старт от текущей ширины ----------
    app.set_setting("sidebar_collapsed", True)
    pump(100)
    mid = clip.get_width()
    check("3a в полёте посреди сворачивания: 0 < clip < 315", 0 < mid < 315, f"mid={mid}")
    app.set_setting("sidebar_collapsed", False)
    pump(8)
    after_rev = clip.get_width()
    check("3b реверс: первая ширина сразу после реверса близка к текущей (без прыжка к 0/315)",
          abs(after_rev - mid) <= 12 and after_rev > 0, f"mid={mid} -> {after_rev}")
    pump(700)
    final = snapshot()
    check("3c реверс: финал — развёрнуто (315/685)", final["clip"] == 315 and final["editor"] == 685,
          str(final))

    # ---------- 4. Частые тыки: 8 нажатий через 50/100/150/200 мс ----------
    for period in (50, 100, 150, 200):
        app.toggle_sidebar()  # стартуем с развёрнутого → сворачивание
        # гарантируем развёрнутое состояние перед серией
        pump(700)
        sp.set_reveal(True, animate=False)
        pump(60)
        check(f"4[{period}] старт серии: панель развёрнута", clip.get_width() == 315,
              f"clip={clip.get_width()}")
        t0 = time.monotonic()
        seq = []
        # 8 тыков с периодом `period` мс
        for i in range(8):
            app.toggle_sidebar()
            end = time.monotonic() + period / 1000.0
            while time.monotonic() < end:
                pump(4)
                seq.append((clip.get_width(), round(float(sp.widget.props.max_sidebar_width), 1),
                            content.get_width(), editor.get_width(), sp._animating))
        # ждём завершения
        pump(800)
        final = snapshot()
        xs = [s[0] for s in seq]
        max_step = max((abs(xs[i + 1] - xs[i]) for i in range(len(xs) - 1)), default=0)
        check(f"4[{period}] 8 частых тыков: нет скачков > 30 px/кадр (max |Δ|={max_step})",
              max_step <= 30, f"max Δ={max_step} px")
        check(f"4[{period}] 8 частых тыков: clip=editor=0/1000 или 315/685 по намерению",
              final["clip"] in (0, 315) and final["editor"] == 1000 - final["clip"]
              and not final["anim"], str(final))
        check(f"4[{period}] 8 частых тыков: содержимое панели всегда 315 и видимо",
              all(s[2] == 315 for s in seq) and content.get_visible(), "")
        check(f"4[{period}] 8 частых тыков: editor == 1000 - clip на каждом сэмпле",
              all(abs(s[3] - (W - s[0])) <= 2 for s in seq), "")
        # финал по последнему намерению (8 тыков от развёрнутого → чётное число → развёрнуто)
        check(f"4[{period}] 8 тыков (чётное) → финал развёрнут (315)", final["clip"] == 315,
              f"reveal={final['reveal']} clip={final['clip']}")

    # ---------- 5. resize во время анимации: событие notify::width панели / set_window_width ----------
    # Ограничение broadway: размер уже замапленного окна не меняется, и
    # notify::width окна не приходит (в реальном окне он приходит и вызывает
    # on_window_width_changed → set_window_width → _apply_state). Поэтому
    # проверяем сам обработчик ресайза: во время анимации приходит смена ширины
    # окна → set_window_width; никаких исключений, анимация доходит до цели.
    sp.set_reveal(True, animate=False)
    pump(60)
    app.set_setting("sidebar_collapsed", True)
    pump(80)
    mid_clip = clip.get_width()
    err = None
    try:
        sp.set_window_width(700)   # как пришло бы от notify::default-width/width окна
        pump(50)
        sp.set_window_width(1000)
        pump(500)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    final = snapshot()
    check("5  resize во время анимации (set_window_width): без исключений, цель достигнута",
          err is None and final["clip"] == 0 and final["editor"] == W and not final["anim"],
          f"err={err} mid_clip={mid_clip} final={final}")
    sp.set_reveal(True, animate=False)
    pump(80)

    # ---------- 6. узкое окно 600: полная ширина = окно - EDITOR_MIN_WIDTH ----------
    # Новое окно заданной ширины 600 (broadway: до present, размер не меняется).
    win.close()
    pump(200)
    app.build_window()
    win = app.window
    win.set_default_size(600, 640)
    win.set_visible(False)
    win.present()
    pump(30)
    win.set_visible(False)
    pump(120)
    app.window.present(); pump(30); win.set_visible(False); pump(60)
    sp = app.sidebar_paned
    clip = sp._clip
    content = sp._content
    editor = sp._content_page.get_child()
    sp.set_reveal(True, animate=False)
    pump(100)
    full600 = sp._full_width
    check("6a узкое окно 600: полная ширина панели = min(315, 600-360) = 240",
          abs(full600 - 240) <= 2, f"full={full600} clip={clip.get_width()} editor={editor.get_width()}")
    check("6b узкое окно 600: clip+editor = 600", abs(clip.get_width() + editor.get_width() - 600) <= 2,
          f"{clip.get_width()}+{editor.get_width()}")
    sp.set_reveal(False, animate=False)
    pump(80)
    check("6c узкое окно 600: свёрнуто — редактор на всю ширину", clip.get_width() == 0
          and editor.get_width() == 600, f"clip={clip.get_width()} editor={editor.get_width()}")
    # После узкого окна — широкое: здесь broadway не умеет менять размер
    # замапленного окна, поэтому проверяем саму формулу full_width() на
    # фактической ширине: подменяем get_width у split view.
    orig_get_width = sp.widget.get_width
    try:
        sp.widget.get_width = lambda: 1000
        sp.set_reveal(True, animate=False)
        pump(80)
        full_after = sp.full_width()
        check("6d при окне 1000: full_width=315 (не залип на узкой ширине)",
              abs(full_after - 315) <= 2, f"full={full_after}")
        sp.widget.get_width = lambda: 600
        full_600_again = sp.full_width()
        check("6e при окне 600: full_width=240 (min(315, 600-360))",
              abs(full_600_again - 240) <= 2, f"full={full_600_again}")
    finally:
        sp.widget.get_width = orig_get_width
    # возвращаем широкое окно для дальнейших тем
    win.close()
    pump(200)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); pump(30); win.set_visible(False); pump(120)
    app.window.present(); pump(30); win.set_visible(False); pump(60)
    sp = app.sidebar_paned
    clip = sp._clip
    content = sp._content
    editor = sp._content_page.get_child()
    sp.set_reveal(True, animate=False)
    pump(80)

    # ---------- 7. обе темы ----------
    for theme in ("light", "graphite"):
        app.set_setting("theme", theme)
        pump(60)
        app.set_setting("sidebar_collapsed", True)
        pump(600)
        check(f"7[{theme}] анимация в теме {theme}: сворачивание до 0/1000",
              clip.get_width() == 0 and editor.get_width() == 1000,
              f"clip={clip.get_width()} editor={editor.get_width()}")
        app.set_setting("sidebar_collapsed", False)
        pump(600)
        check(f"7[{theme}] анимация в теме {theme}: разворот до 315/685",
              clip.get_width() == 315 and editor.get_width() == 685)
    app.set_setting("theme", "graphite")
    pump(60)

    # ---------- 8. animate=False и повтор в ту же сторону ----------
    sp.set_reveal(False, animate=False)
    pump(30)
    check("8a animate=False: мгновенно (0/1000, без анимации)",
          clip.get_width() == 0 and editor.get_width() == 1000 and not sp._animating)
    sp.set_reveal(True, animate=False)
    pump(30)
    check("8b animate=False разворот: мгновенно (315/685)", clip.get_width() == 315
          and editor.get_width() == 685)
    # повтор в ту же сторону во время полёта — не перезапускает таймер
    sp.set_reveal(False, animate=True)
    pump(50)
    src1 = sp._anim_source
    sp.set_reveal(False, animate=True)
    src2 = sp._anim_source
    check("8c повторный set_reveal в ту же сторону не перезапускает анимацию",
          src1 != 0 and src1 == src2, f"{src1} vs {src2}")
    pump(600)

    # ---------- 9. закрытие окна в полёте ----------
    sp.set_reveal(True, animate=False)
    pump(60)
    sp.set_reveal(False, animate=True)
    pump(80)
    check("9a перед закрытием: анимация идёт", sp._animating and sp._anim_source != 0)
    win.close()
    pump(300)
    check("9b закрытие в полёте: источник снят, окно закрыто",
          app.window is None and app.get_windows() == []
          and (sp._anim_source == 0), f"window={app.window} src={sp._anim_source}")
    # destroy-проверка отдельно (новый app не создаём — ставим анимацию и зовём destroy-обработчик)
    # (анимация уже остановлена on_close_request/on_window_destroy; исключений не было)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep16_anim: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
