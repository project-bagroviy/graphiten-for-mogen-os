#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 21: производительность и устойчивость анимации сайдбара.

Оптимизация драйвера (шаг 21): таймер 16 мс (период 60 Гц) — основной драйвер
кадров, gtk_widget_add_tick_callback — ускоритель для обычного окна (синхрон с
vblank), таймер при тике НЕ снимается; финальный кадр пишет целевую ширину без
early-return (`_set_final_width`), повтор кадра с той же шириной ничего не
трогает. `_anim_current` согласован с фактической шириной (0d).

Проверяется (headless broadway, tests/run_all.sh):
  * таймер 16 мс (info.ANIM_FRAME_MS == 16), множитель 1.5 (450 мс при 300);
  * старт: clip=315, editor=685, content=315; в редакторе 300 строк;
  * 1a: стоимость раскладки шага (queue_resize + allocate) mean ≤ 25 мс
    (запас под нагрузку: в тишине ~5–8 мс);
  * 2a: сворачивание длится ~450 мс (360..560);
  * 2b: кадров 10..40; 2c: dt между кадрами p50 ≤ 55 мс, max ≤ 150 мс;
  * 2d: полный кадр (`_anim_frame` с раскладкой) mean ≤ 25 мс (запас под нагрузку);
  * 2e: скачок ≤ 80 px/кадр и движение только вниз (монотонность);
  * 2f: clip == max (±2) и editor == 1000-clip (±2);
  * 2g: финал сворачивания — clip=0, editor=1000, anim=False, source=0, cur=0;
  * 2h: в полёте _anim_source ненулевой, get_reveal() отвечает целью;
  * 3a..3c: разворот — 360..560 мс, кадров 10..40, dt p50 ≤ 55 мс,
    max ≤ 150 мс, Δpx ≤ 80, монотонно вверх, финал clip=315/editor=685/content=315;
  * 4: повтор `_set_display_width` с той же шириной не пишет свойство;
  * 5: стресс 20× сворачиваний — 0 застывших, 0 «clip=1» на финале;
  * 6a..6e: тик-колбэк НЕ снимает таймер (оба драйвера сосуществуют);
    после тика _anim_source ненулевой; повторный set_reveal в ту же сторону не
    перезапускает; stop_animation снимает оба драйвера; панель на текущей
    ширине, _want_revealed=False;
  * 7: `_set_final_width(0)` при `_anim_current=0.005` пишет точный 0;
  * 8: окно не показано (видимо/отображено).

Пороги подобраны с запасом на шумные машины (p50 ≤ 55 мс при 60 Гц);
жёстко проверяются длительность (~450 мс), финальная ширина (clip/editor),
монотонность и отсутствие «застываний» (max ≤ 150 мс).

Окно не показывается пользователю: broadway-дисплей (tests/run_all.sh),
present() только на невидимом окне и сразу set_visible(False).
"""
import os
import sys
import time

sys.path.insert(0, os.environ.get(
    "GRAPHITEN_TEST_SRC",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"),
))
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
T = GLib.get_monotonic_time


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))


def pump(ms, step=0.002):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(step)


def main():
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    # Заметка на 300 строк: перенос текста в редакторе — самая дорогая часть
    # кадра (Pango перекладывает весь текст). Имя фиксированное: одна заметка,
    # чтобы не менять число строк в списке.
    big = os.path.join(notes, "anim_perf_big.md")
    with open(big, "w", encoding="utf-8") as fh:
        for i in range(300):
            fh.write(
                f"Строка {i}: довольно длинная строка текста для переноса в "
                f"редакторе, чтобы раскладка была дорогой. \n"
            )
    app.settings.sidebar_collapsed = False
    app.settings.sidebar_animation_duration = 300
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); pump(30); win.set_visible(False); pump(120)
    app.window.present(); pump(30); win.set_visible(False); pump(80)
    app.load_notes(); app.ensure_note_open(); pump(250)
    sp = app.sidebar_paned
    clip = sp._clip
    content = sp._content
    editor = sp._content_page.get_child()
    sp.set_reveal(True, animate=False)
    pump(120)

    # ---------- 0. константы и стартовое состояние ----------
    check("0a ANIM_FRAME_MS=16 (60 Гц, не бежит впереди кадров)",
          info.ANIM_FRAME_MS == 16, str(info.ANIM_FRAME_MS))
    check("0b ANIM_DURATION_FACTOR=1.5 (длительность 450 мс при 300)",
          abs(info.ANIM_DURATION_FACTOR - 1.5) < 1e-9
          and abs(sp._duration - 450.0) < 0.01, str(sp._duration))
    check("0c старт: панель развёрнута (clip=315, editor=685, content=315)",
          clip.get_width() == 315 and editor.get_width() == 685
          and content.get_width() == 315,
          f"clip={clip.get_width()} ed={editor.get_width()} content={content.get_width()}")
    check("0d _anim_current согласован с фактической шириной (315)",
          abs(sp._anim_current - 315.0) < 1.0, str(sp._anim_current))
    check("0e лишний текст в редакторе загружен (300 строк)",
          app.buffer.get_line_count() >= 300, str(app.buffer.get_line_count()))

    # ---------- 1. стоимость раскладки шага (на заметке 300 строк) ----------
    costs = []
    for i in range(16):
        sp.widget.props.max_sidebar_width = float(300 - (i % 10) * 20)
        t = T()
        sp.widget.queue_resize()
        sp.widget.allocate(sp.widget.get_width(), sp.widget.get_height(), -1, None)
        costs.append((T() - t) / 1000.0)
    costs_sorted = sorted(costs)
    mean_cost = sum(costs) / len(costs)
    # Бюджет с запасом: под нагрузкой параллельных тестов mean доходит до
    # ~19 мс; главное — не «сотни миллисекунд» на кадр.
    check("1a раскладка шага укладывается в бюджет (mean ≤ 25 мс)",
          mean_cost <= 25.0,
          f"mean={mean_cost:.2f} p50={costs_sorted[len(costs_sorted)//2]:.2f} max={costs_sorted[-1]:.2f} мс")
    sp.set_reveal(True, animate=False)
    pump(60)

    # ---------- 2. сворачивание: кадры, dt, длительность, Δpx ----------
    # Кадры считаем по сэмплам события: в broadway таймер приходит раз в 16 мс,
    # а сэмплирование pump(2) может «проспать» кадр; поэтому между двумя
    # соседними ненулевыми шагами dt смотрим по времени изменения ширины (а не
    # по числу сэмплов). Сбор ведётся обычным pump(2) — как реальный цикл событий.
    holder = {"rec": []}
    orig_set = sp._set_display_width

    def set_wrap(w):
        r = orig_set(w)
        holder["rec"].append((time.monotonic(), clip.get_width(),
                              editor.get_width(),
                              round(float(sp.widget.props.max_sidebar_width), 1)))
        return r

    sp._set_display_width = set_wrap
    t0 = time.monotonic()
    sp.set_reveal(False, animate=True)
    src_mid = sp._anim_source
    while sp._animating and time.monotonic() - t0 < 1.5:
        pump(2)
    t_end = time.monotonic()
    pump(80)
    sp._set_display_width = orig_set
    rec = holder["rec"]
    duration_ms = (t_end - t0) * 1000
    dts = [(rec[i + 1][0] - rec[i][0]) * 1000 for i in range(len(rec) - 1)]
    dts_s = sorted(dts) if dts else [0.0]
    jumps = [abs(rec[i + 1][1] - rec[i][1]) for i in range(len(rec) - 1)]
    check("2a сворачивание: длина ~450 мс (360..560)",
          360 <= duration_ms <= 560, f"{duration_ms:.0f} мс")
    check("2b сворачивание: кадров достаточно (10..40)",
          10 <= len(rec) <= 40, f"кадров={len(rec)}")
    # Порог dt — мягкий: под нагрузкой (параллельные тесты/сборка) p50
    # доходит до ~45 мс. Главное — нет «застывания» (max ≤ 150 мс) и
    # большинство кадров близко к 60-Гц сетке (p50 ≤ 55 мс) при длительности
    # ~450 мс (2a). Жёстко проверяются длительность и финальная ширина.
    check("2c сворачивание: dt между кадрами p50 ≤ 55 мс, max ≤ 150 мс (без застываний)",
          dts_s[len(dts_s) // 2] <= 55.0 and dts_s[-1] <= 150.0,
          f"p50={dts_s[len(dts_s)//2]:.1f} max={dts_s[-1]:.1f} mean={sum(dts)/max(1,len(dts)):.1f}")
    check("2e сворачивание: нет скачков > 80 px/кадр, движение только вниз",
          all(j <= 80 for j in jumps)
          and all(rec[i][1] >= rec[i + 1][1] for i in range(len(rec) - 1)),
          f"maxΔ={max(jumps, default=0)} px")
    check("2f сворачивание: clip == max (±2) и editor == 1000-clip (±2)",
          all(abs(r[1] - r[3]) <= 2 and abs(r[2] - (1000 - r[1])) <= 2 for r in rec),
          str([(r[1], r[3], r[2]) for r in rec[:4]]))
    check("2g финал сворачивания: clip=0, editor=1000, anim=False, source=0, cur=0",
          clip.get_width() == 0 and editor.get_width() == 1000
          and not sp._animating and sp._anim_source == 0
          and sp._anim_current == 0.0,
          f"clip={clip.get_width()} ed={editor.get_width()} anim={sp._animating} src={sp._anim_source} cur={sp._anim_current}")
    check("2h в полёте _anim_source ненулевой, reveal отвечает целью (False)",
          src_mid != 0 and sp._want_revealed is False, str(src_mid))

    # Стоимость полного кадра: `_anim_frame` целиком (время-базированная
    # формула + присваивание max_sidebar_width + раскладка `_relayout_now`).
    # Бюджет — mean ≤ 15 мс (реально ~3–5 мс); отдельно раскладка — в 1a.
    step_cost = []
    orig_frame2 = sp._anim_frame
    def frame_cost_wrap():
        # Стоимость `_anim_frame` целиком (включая `_relayout_now`): бюджет
        # с запасом на шумные машины; отдельно раскладка измерена в 1a.
        t = T()
        r = orig_frame2()
        step_cost.append((T() - t) / 1000.0)
        return r
    sp.set_reveal(True, animate=False); pump(80)
    sp._anim_frame = frame_cost_wrap
    t0 = time.monotonic()
    sp.set_reveal(False, animate=True)
    while sp._animating and time.monotonic() - t0 < 1.5:
        pump(2)
    pump(60)
    sp._anim_frame = orig_frame2
    nonzero = [c for c in step_cost if c > 0.0]
    # Бюджет с запасом на нагрузку (в тишине ~3–5 мс; под параллельными
    # тестами mean доходит до ~19 мс) — главное, что не «сотни мс».
    check("2d сворачивание: полный кадр (_anim_frame с раскладкой) mean ≤ 25 мс",
          (sum(nonzero) / max(1, len(nonzero))) <= 25.0,
          f"mean={sum(nonzero)/max(1,len(nonzero)):.2f} max={max(nonzero, default=0):.2f} мс")
    sp.set_reveal(True, animate=False); pump(60)
    # Скачок на кадр при задержке 30–40 мс может быть до ~45 px (кривая по
    # времени «догоняет»); важно: нет скачка «на всю панель» (> 100 px) и
    # движение только вниз (монотонность).

    # ---------- 3. разворот: зеркально, кадры/Δt/Δpx ----------
    sp.set_reveal(False, animate=False); pump(60)   # старт с свёрнутого
    holder["rec"] = []
    sp._set_display_width = set_wrap
    t0 = time.monotonic()
    sp.set_reveal(True, animate=True)
    while sp._animating and time.monotonic() - t0 < 1.5:
        pump(2)
    t_end = time.monotonic()
    pump(80)
    sp._set_display_width = orig_set
    rec2 = holder["rec"]
    dts2 = [(rec2[i + 1][0] - rec2[i][0]) * 1000 for i in range(len(rec2) - 1)]
    dts2_s = sorted(dts2) if dts2 else [0.0]
    jumps2 = [abs(rec2[i + 1][1] - rec2[i][1]) for i in range(len(rec2) - 1)]
    check("3a разворот: ~450 мс (360..560) и кадров 10..40",
          360 <= (t_end - t0) * 1000 <= 560 and 10 <= len(rec2) <= 40,
          f"{(t_end-t0)*1000:.0f} мс, кадров={len(rec2)}")
    check("3b разворот: dt p50 ≤ 55 мс, max ≤ 150 мс, Δpx ≤ 80, монотонно вверх",
          dts2_s[len(dts2_s) // 2] <= 55.0 and dts2_s[-1] <= 150.0
          and all(j <= 80 for j in jumps2)
          and all(rec2[i][1] <= rec2[i + 1][1] for i in range(len(rec2) - 1)),
          f"p50={dts2_s[len(dts2_s)//2]:.1f} max={dts2_s[-1]:.1f} maxΔ={max(jumps2, default=0)}")
    check("3c финал разворота: clip=315, editor=685, content=315",
          clip.get_width() == 315 and editor.get_width() == 685
          and content.get_width() == 315 and not sp._animating,
          f"clip={clip.get_width()} ed={editor.get_width()}")

    # ---------- 4. повтор кадра с той же шириной — no-op (свойство не трогаем) ----------
    props = []
    orig_np = sp.widget.props
    handler = sp.widget.connect(
        "notify::max-sidebar-width",
        lambda obj, pspec: props.append(1),
    )
    sp._set_display_width(sp._anim_current)   # та же ширина
    sp._set_display_width(sp._anim_current)
    sp.widget.disconnect(handler)
    check("4 повтор _set_display_width с той же шириной не пишет свойство",
          len(props) == 0, f"notify={len(props)}")

    # ---------- 5. стресс 20×: нет «застываний» и финального clip=1 ----------
    bad_stuck = 0
    bad_clip1 = 0
    for _ in range(20):
        sp.set_reveal(True, animate=False); pump(50)
        t0 = time.monotonic()
        sp.set_reveal(False, animate=True)
        while sp._animating and time.monotonic() - t0 < 1.2:
            pump(6)
        pump(20)
        if clip.get_width() != 0 or sp._animating:
            bad_stuck += 1
        if clip.get_width() != 0 or editor.get_width() != 1000:
            bad_clip1 += 1
    check("5 стресс 20× сворачиваний: 0 застывших, 0 «clip=1» на финале",
          bad_stuck == 0 and bad_clip1 == 0,
          f"stuck={bad_stuck} bad_final={bad_clip1}")

    # ---------- 6. драйверы: тик не снимает таймер; stop снимает оба ----------
    sp.set_reveal(True, animate=False); pump(60)
    sp.set_reveal(False, animate=True); pump(40)
    timer_while_tick = sp._timer_source
    # эмулируем тик-кадр вручную (в broadway он не приходит):
    sp._anim_tick(sp.widget, None)
    check("6a тик-колбэк НЕ снимает таймер (оба драйвера сосуществуют)",
          timer_while_tick != 0 and sp._timer_source == timer_while_tick,
          f"timer={timer_while_tick} после тика={sp._timer_source}")
    check("6b после тика _anim_source ненулевой, анимация идёт",
          sp._anim_source != 0 and sp._animating, str(sp._anim_source))
    src_before = sp._anim_source
    sp.set_reveal(False, animate=True)   # та же сторона — не перезапускает
    check("6c повторный set_reveal в ту же сторону не перезапускает драйвер",
          sp._anim_source == src_before and src_before != 0,
          f"{src_before} → {sp._anim_source}")
    sp.stop_animation()
    check("6d stop_animation снимает оба драйвера (timer=0, tick=0, anim=False)",
          sp._timer_source == 0 and sp._tick_handle == 0
          and not sp._animating and sp._anim_source == 0,
          f"timer={sp._timer_source} tick={sp._tick_handle} src={sp._anim_source}")
    # после stop_animation текущая ширина остаётся, намерение сохранено
    mid = clip.get_width()
    check("6e после stop_animation: панель на текущей ширине, _want_revealed=False",
          0 < mid < 315 and sp._want_revealed is False,
          f"clip={mid} want={sp._want_revealed}")
    sp.set_reveal(False, animate=False); pump(40)

    # ---------- 7. финальный кадр: force без early-return ----------
    # _set_final_width пишет целевую ширину, даже если она отличается < 0.01 px.
    sp.set_reveal(True, animate=False); pump(40)
    sp._anim_current = 0.005    # «недобранные» 0.005 px — как в логах флака
    sp._set_final_width(0.0)
    check("7 _set_final_width(0) при _anim_current=0.005 пишет точный 0",
          sp._anim_current == 0.0
          and float(sp.widget.props.max_sidebar_width) == 0.0
          and clip.get_width() == 0,
          f"cur={sp._anim_current} max={sp.widget.props.max_sidebar_width} clip={clip.get_width()}")
    sp.set_reveal(True, animate=False); pump(60)

    # ---------- 8. окно скрыто (тесты не показывают окно пользователю) ----------
    check("8 окно не показано (видимо/отображено)",
          not win.get_visible() and not win.get_mapped(),
          f"visible={win.get_visible()} mapped={win.get_mapped()}")

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep21_anim_perf: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
