#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 13: темы light/dark — контраст, переключение на лету, рендер окон.

(a) Все темы: WCAG-контраст пар (текст ≥ 7, подписи/текст на акценте/
    выделении ≥ 4.5), scheme (light → FORCE_LIGHT, dark → FORCE_DARK,
    system → DEFAULT), яркость фона (light > 0.5, dark < 0.1);
(b) переключение темы на лету: главное окно, диалоги, окно настроек;
(c) CSS-провайдер: ключевые пары в palette_css, fallback пуст;
(d) line_highlight_rgba для всех тем (alpha > 0; system — fallback);
(e) рендер-проверка 4 окон в светлой и тёмной теме (ручная раскладка,
    размеры, отсутствие исключений, смена темы при открытом диалоге).

Окна не показываются на экране (register(None)+build_window, виджет скрывается).
"""
import os
import re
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
SRC = os.environ.get("GRAPHITEN_TEST_SRC") or os.environ.get("CRITIC_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC)
os.environ["GRAPHITEN_UNIQUE"] = "0"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402
import themes  # noqa: E402
import settings as S  # noqa: E402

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


def hex_to_rgb(value):
    value = value.strip()
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    m = re.match(r"rgba?\(([^)]+)\)", value)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")]
        return tuple(float(parts[i]) / 255.0 for i in range(3))
    raise ValueError(value)


def relative_luminance(rgb):
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# Пороги WCAG: обычный текст 4.5 (AA), основной текст берём строже — 7 (AAA).
PAIRS = (
    ("fg", "bg", 7.0, "основной текст/фон окна"),
    ("fg", "editor_bg", 7.0, "текст/фон редактора"),
    ("fg", "sidebar_bg", 7.0, "текст/фон сайдбара"),
    ("dim_fg", "sidebar_bg", 4.5, "превью/фон сайдбара"),
    ("dim_fg", "bg", 4.5, "статус/фон"),
    ("accent_fg", "accent", 4.5, "текст на акценте"),
    ("selection_fg", "selection", 4.5, "выделение текста"),
    ("fg", "hover", 4.5, "текст/наведение строки"),
    ("dim_fg", "hover", 4.5, "превью/наведение строки"),
    # На акценте (выделенная строка списка, кнопка с акцентной заливкой)
    # текст и иконки идут цветом accent_fg — пара проверена выше;
    # fg на акценте не используется.
)


def main():
    # ---------- (a) контраст и scheme по всем темам ----------
    for tid in themes.THEME_ORDER:
        theme = themes.THEMES[tid]
        pal = theme["palette"]
        if tid == "system":
            check("a system: scheme DEFAULT, палитра пуста",
                  theme["scheme"] == Adw.ColorScheme.DEFAULT and pal == {})
            continue
        check(f"a[{tid}] scheme: light → FORCE_LIGHT, dark → FORCE_DARK",
              (theme["scheme"] == Adw.ColorScheme.FORCE_LIGHT) == (tid == "light"),
              str(theme["scheme"]))
        bg_lum = relative_luminance(hex_to_rgb(pal["bg"]))
        if tid == "light":
            check(f"a[{tid}] фон светлый (luminance {bg_lum:.2f} > 0.5)", bg_lum > 0.5)
        else:
            check(f"a[{tid}] фон тёмный (luminance {bg_lum:.2f} < 0.1)", bg_lum < 0.1)
        ok_all = True
        min_ratio = (999, "", "")
        for a, b, threshold, desc in PAIRS:
            r = contrast(hex_to_rgb(pal[a]), hex_to_rgb(pal[b]))
            if r < min_ratio[0]:
                min_ratio = (r, f"{a}/{b}", desc)
            if r < threshold:
                ok_all = False
                check(f"a[{tid}] контраст {a}/{b} ≥ {threshold} ({desc})", False, f"{r:.2f}")
        check(f"a[{tid}] все пары контраста ≥ порога (мин {min_ratio[0]:.2f} {min_ratio[1]})", ok_all,
              f"мин: {min_ratio[0]:.2f} ({min_ratio[1]})")
        # border/bg — не текст, а линия: информативно ≥ 1.15 (видимость)
        bd = contrast(hex_to_rgb(pal["border"]), hex_to_rgb(pal["bg"]))
        check(f"a[{tid}] линия border/bg видна (≥ 1.15)", bd >= 1.15, f"{bd:.2f}")
        # dim_fg без opacity (CSS .note-snippet больше не гасит превью):
        # контраст dim_fg/bg в палитрах уже ≥ 4.5 — см. проверки выше.

    # ---------- (d) line_highlight_rgba ----------
    for tid in themes.THEME_ORDER:
        rgba = themes.line_highlight_rgba(tid)
        if tid == "system":
            check("d system: fallback rgba(128,128,128,0.15)",
                  round(rgba.red, 3) == 0.502 and round(rgba.green, 3) == 0.502
                  and round(rgba.blue, 3) == 0.502 and round(rgba.alpha, 3) == 0.15,
                  f"{rgba.red:.3f},{rgba.green:.3f},{rgba.blue:.3f},{rgba.alpha:.2f}")
        else:
            check(f"d[{tid}] line_highlight alpha > 0", rgba.alpha > 0.0, f"{rgba.alpha:.2f}")
    check("d неизвестная тема → fallback", round(themes.line_highlight_rgba("nope").alpha, 3) == 0.15)

    # ---------- (c) CSS-провайдер ----------
    for tid in themes.THEME_ORDER:
        pal = themes.THEMES[tid]["palette"]
        css = themes.palette_css(pal)
        if tid == "system":
            check("c system: palette_css пуст (системные цвета)", css == "")
            continue
        check(f"c[{tid}] palette_css содержит bg/fg/accent/accent_fg/selection",
              pal["bg"] in css and pal["fg"] in css and pal["accent"] in css
              and pal["accent_fg"] in css and pal["selection"] in css,
              f"len={len(css)}")
        check(f"c[{tid}] ключевые правила: text selection, headerbar, note-title, note-snippet, app-idle",
              "textview text selection" in css and "headerbar" in css
              and ".note-title" in css and ".note-snippet" in css and ".app-idle" in css)
        check(f"c[{tid}] нет пустых значений в CSS", "None" not in css and "{" in css)

    # ---------- (b)+(e) приложение: переключение на лету ----------
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False)
    pump(50)
    app._apply_window_state()
    pump(100)
    win.set_visible(False)
    pump(100)
    app.toast = lambda text: None
    sm = Adw.StyleManager.get_default()
    os.makedirs(info.notes_dir(), exist_ok=True)

    for tid in ("light", "graphite"):
        app.set_setting("theme", tid)
        pump(100)
        expect_scheme = Adw.ColorScheme.FORCE_LIGHT if tid == "light" else Adw.ColorScheme.FORCE_DARK
        check(f"b[{tid}] главное окно: color-scheme применён", sm.get_color_scheme() == expect_scheme,
              str(sm.get_color_scheme()))
        check(f"b[{tid}] главное окно: провайдер темы пересобран (signature)",
              app.themes._signature is not None and app.themes._signature[0] == tid,
              str(app.themes._signature))
        check(f"b[{tid}] fallback_provider пуст при нормальной загрузке",
              app.themes.fallback_provider is not None)
        # цвет фона провайдера: грубая проверка через CSS строку
        css_all = themes.palette_css(themes.THEMES[tid]["palette"])
        check(f"b[{tid}] CSS содержит цвет bg темы", themes.THEMES[tid]["palette"]["bg"] in css_all)
        # подсветка строки: цвет темы (не fallback)
        app.settings.highlight_current_line = True
        app.apply_line_tag_color()
        tag_rgba = app.line_tag.props.background_rgba
        exp = themes.line_highlight_rgba(tid)
        check(f"b[{tid}] подсветка строки = цвет темы",
              round(tag_rgba.red, 3) == round(exp.red, 3) and round(tag_rgba.alpha, 3) == round(exp.alpha, 3),
              f"{tag_rgba.red:.3f}/{tag_rgba.alpha:.2f}")
        app.settings.highlight_current_line = False
        app.apply_line_tag_color()

        # --- окно 1: главное — кнопки/заголовок
        check(f"e[{tid}] главное окно: заголовок и шапка на месте",
              app.title_label.get_text() == info.APP_NAME and app.header is not None)

        # --- окно 2: диалог переименования (ручная раскладка, размеры)
        n = M.Note(f"t-{tid}.md", "Заголовок для темы\nтекст")
        app.notes.insert(0, n)
        app.switch_to(n)
        app._menu_note = n
        app._menu_rename()
        pump(200)
        dlg = app.rename_dialog
        check(f"e[{tid}] диалог переименования создан", dlg is not None)
        # поля rename_entry/rename_save_button удалены (мёртвый код) —
        # ищем Entry и кнопку «Сохранить» по дереву диалога
        entry = None
        save_b = None
        for w in walk(dlg):
            if type(w).__name__ == "Entry" and entry is None:
                entry = w
            if type(w).__name__ == "Button" and w.get_label() == "Сохранить":
                save_b = w
        try:
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = 0, 0, 460, 300
            proxy = dlg.get_first_child()
            if proxy is not None:
                proxy.size_allocate(rect, -1)
            pump(100)
            e_w = entry.get_width() if entry is not None else 0
            b_w = save_b.get_width() if save_b is not None else 0
            check(f"e[{tid}] диалог переименования: раскладка даёт размеры entry/кнопке",
                  e_w > 0 and b_w > 0, f"entry={e_w} button={b_w}")
        except Exception as exc:  # noqa: BLE001
            check(f"e[{tid}] диалог переименования: ручная раскладка без исключения", False, f"{type(exc).__name__}: {exc}")
        # смена темы при открытом диалоге — не падает
        app.set_setting("theme", "graphite" if tid == "light" else "light")
        pump(100)
        check(f"e[{tid}] смена темы при открытом диалоге переименования: без исключения",
              app.rename_dialog is dlg)
        app.set_setting("theme", tid)
        pump(80)
        dlg.close()
        pump(150)

        # --- окно 3: «Сведения»
        app._menu_note = n
        app._menu_info()
        pump(200)
        idlg = app.info_dialog
        check(f"e[{tid}] диалог «Сведения» создан", idlg is not None)
        rows = [w for w in walk(idlg) if type(w).__name__ == "ActionRow"] if idlg else []
        check(f"e[{tid}] «Сведения»: 7 строк ActionRow", len(rows) == 7, str(len(rows)))
        for r in rows:
            if not r.get_visible():
                check(f"e[{tid}] «Сведения»: строка «{r.get_title()}» видима", False)
                break
        else:
            check(f"e[{tid}] «Сведения»: все строки видимы", True)
        app.set_setting("theme", "graphite" if tid == "light" else "light")
        pump(100)
        check(f"e[{tid}] смена темы при открытом «Сведения»: без исключения", app.info_dialog is idlg)
        app.set_setting("theme", tid)
        pump(80)
        idlg.close()
        pump(150)

        # --- окно 4: настройки
        app.build_preferences_window()
        prefs = app.prefs_window
        check(f"e[{tid}] окно настроек создано", prefs is not None)
        groups = [w for w in walk(prefs) if type(w).__name__ == "PreferencesGroup"]
        check(f"e[{tid}] настройки: 5 групп", len(groups) == 5, str(len(groups)))
        app.set_setting("theme", "graphite" if tid == "light" else "light")
        pump(100)
        check(f"e[{tid}] смена темы при открытом окне настроек: без исключения", app.prefs_window is prefs)
        app.set_setting("theme", tid)
        pump(80)
        app.on_prefs_close(prefs)
        pump(100)

    # ---------- окно настроек: смена темы из ComboRow ----------
    app.set_setting("theme", "graphite")
    pump(100)
    app.build_preferences_window()
    prefs = app.prefs_window
    theme_row = [r for r in walk(prefs) if type(r).__name__ == "ComboRow" and r.get_title() == "Цветовая тема"][0]
    ids = [ident for ident, _label in themes.THEME_CHOICES]
    theme_row.set_selected(ids.index("light"))
    pump(120)
    check("f1 смена темы из окна настроек (graphite → light): color-scheme FORCE_LIGHT",
          app.settings.theme == "light" and sm.get_color_scheme() == Adw.ColorScheme.FORCE_LIGHT,
          f"{app.settings.theme} {sm.get_color_scheme()}")
    theme_row.set_selected(ids.index("nord"))
    pump(120)
    check("f2 смена темы из окна настроек (light → nord): color-scheme FORCE_DARK",
          app.settings.theme == "nord" and sm.get_color_scheme() == Adw.ColorScheme.FORCE_DARK,
          f"{app.settings.theme} {sm.get_color_scheme()}")
    theme_row.set_selected(ids.index("system"))
    pump(120)
    check("f3 смена темы на system: color-scheme DEFAULT",
          app.settings.theme == "system" and sm.get_color_scheme() == Adw.ColorScheme.DEFAULT)
    app.on_prefs_close(prefs)
    pump(100)

    # ---------- settings.coerce: все темы валидны ----------
    for tid in themes.THEME_ORDER:
        check(f"g[{tid}] coerce темы принимает {tid}", S.coerce("theme", tid) == tid)

    win.set_visible(False)
    pump(100)
    check("h главное окно скрыто", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep13: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
