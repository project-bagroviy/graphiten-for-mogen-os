#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 11B: гигиена — мёртвый код, импорты, иконка сворачивания, remote open, guard.

Окна не показываются на экране (register(None)+build_window, виджет скрывается).
"""
import ast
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
from gi.repository import Gio, GLib  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402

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


def pump_until(pred, timeout_ms=3000):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < end:
        if pred():
            return True
        ctx.iteration(False)
        time.sleep(0.002)
    return pred()


def main():
    src_dir = os.environ.get("GRAPHITEN_TEST_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    src_main = open(os.path.join(src_dir, "main.py"), encoding="utf-8").read()
    tree = ast.parse(src_main)

    # --- 1. Неиспользуемые импорты main.py: каждый импорт встречается в коде >1 раза.
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in ("settings", "themes"):
            for alias in node.names:
                imported.append(alias.asname or alias.name)
    counts = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            counts[node.id] = counts.get(node.id, 0) + 1
    dead = [name for name in imported if counts.get(name, 0) == 0]
    check("1a нет неиспользуемых импортов из settings/themes", dead == [], f"мёртвые: {dead}")
    check("1b нет пометки noqa: F401 в импортах", "noqa: F401" not in src_main)

    # --- 2. Мёртвые методы/классы удалены из SidebarSplit.
    split_methods = {n.name for n in ast.walk(ast.parse(src_main))
                     if isinstance(n, ast.FunctionDef)}
    for dead_name in ("get_displayed_width", "is_collapsed", "set_css_classes",
                      "add_css_class"):
        check(f"2  мёртвый метод SidebarSplit.{dead_name} удалён",
              dead_name not in split_methods)
    # get_first_child: у SidebarSplit его нет (у виджетов Gtk — есть, это не он)
    check("2  SidebarSplit без get_first_child (прокси)",
          "    def get_first_child(self):\n        return self.widget.get_first_child()" not in src_main)

    # --- 3. Иконка сворачивания: одна функция, по состоянию и стороне.
    check("3a _collapse_icon_name есть, _collapse_icon удалён",
          "_collapse_icon_name" in src_main and "def _collapse_icon(" not in src_main)
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    app.window.set_default_size(1000, 640)
    app.window.set_visible(False)
    app._apply_window_state()
    pump(100)
    try:
        app.window.set_visible(False)
    except Exception:  # noqa: BLE001
        pass

    # Иконка зависит от состояния и стороны: развёрнут — стрелка по стороне
    # (левая панель go-previous, правая go-next); свёрнут — sidebar-show[-right]
    # (если икона есть в теме) или зеркальная стрелка.
    from gi.repository import Gdk, Gtk
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    has_icon = theme.has_icon("sidebar-show-symbolic")
    got = app._collapse_icon_name(True)
    check("3b _collapse_icon_name(True): стрелка по стороне (левая панель → go-previous)",
          got == "go-previous-symbolic", f"got={got}")
    got_collapsed = app._collapse_icon_name(False)
    expected_collapsed = "sidebar-show-symbolic" if has_icon else "go-next-symbolic"
    check("3c _collapse_icon_name(False): sidebar-show-symbolic (если есть) или go-next",
          got_collapsed == expected_collapsed,
          f"got={got_collapsed} has_icon={has_icon}")
    # правая панель: стрелка зеркалится
    app.set_setting("sidebar_position", "right")
    pump(30)
    check("3c2 правая панель: развёрнут → go-next-symbolic",
          app._collapse_icon_name(True) == "go-next-symbolic",
          app._collapse_icon_name(True))
    check("3c3 правая панель: свёрнут → sidebar-show-right (если есть) или sidebar-show",
          app._collapse_icon_name(False) in (
              "sidebar-show-right-symbolic", "sidebar-show-symbolic", "go-previous-symbolic"),
          app._collapse_icon_name(False))
    app.set_setting("sidebar_position", "left")
    pump(30)
    # Состояние берётся из get_reveal(), а не из настройки: разворачиваем
    # сайдбар без анимации, настройку НЕ трогаем (рассинхрон) — иконка
    # должна следовать за реальным состоянием.
    app.sidebar_paned.set_reveal(False, animate=False)
    app._update_collapse_icon()
    icon_collapsed = app.collapse_button.get_icon_name()
    app.settings.sidebar_collapsed = False  # настройка говорит «развёрнут»
    app._update_collapse_icon()
    icon_after = app.collapse_button.get_icon_name()
    check("3d _update_collapse_icon следует за get_reveal(), а не за настройкой",
          icon_collapsed == app._collapse_icon_name(False)
          and icon_after == app._collapse_icon_name(app.sidebar_paned.get_reveal()),
          f"collapsed={icon_collapsed} after={icon_after} reveal={app.sidebar_paned.get_reveal()}")
    app.sidebar_paned.set_reveal(True, animate=False)
    app.settings.sidebar_collapsed = False
    app._update_collapse_icon()
    check("3e после разворота иконка = развёрнутое состояние",
          app.collapse_button.get_icon_name() == app._collapse_icon_name(True))

    # --- 4. _apply_window_state при window=None не падает (guard).
    saved_window = app.window
    app.settings.sidebar_collapsed = False
    app.window = None
    err = None
    try:
        app._apply_window_state()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("4  _apply_window_state при window=None: без исключения (guard)", err is None, str(err))
    app.window = saved_window

    # --- 5. remote open при закрытом главном окне: окно пересоздаётся, файл открывается.
    docs = os.path.join(os.path.expanduser("~"), "docs")
    os.makedirs(docs, exist_ok=True)
    md = os.path.join(docs, "remote.md")
    open(md, "w", encoding="utf-8").write("# Удалённый\nтекст")
    app.window.set_visible(False)
    app.window.close()
    pump(100)
    check("5a главное окно закрыто (window=None)", app.window is None, str(app.window))
    app.get_is_remote = lambda: True  # подмена remote-ветки (в тесте нельзя взвести)
    app.toast = lambda text: None
    app._on_open_signal(app, [Gio.File.new_for_path(md)], 1, "")
    pump_until(lambda: app.window is not None, 2000)
    check("5b remote open при window=None: окно пересоздано и показано",
          app.window is not None and app.window.get_visible(),
          f"win={app.window is not None} vis={app.window.get_visible() if app.window else None}")
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    check("5c remote open при window=None: viewer открыт для файла",
          ok and app.viewer_dialog is not None and app.viewer_title_label is not None
          and app.viewer_title_label.get_text() == "remote.md",
          f"title={app.viewer_title_label.get_text() if app.viewer_title_label else None!r}")
    if app.viewer_dialog is not None:
        app.viewer_dialog.close()
    pump(50)
    app.window.set_visible(False)
    app.window.close()
    pump(50)

    app.get_is_remote = lambda: False
    app._on_open_signal(app, [Gio.File.new_for_path(md)], 1, "")
    pump(50)
    check("5d локальный open (не remote): ничего не происходит (без дублей)",
          app.window is None and app.viewer_dialog is None)

    # --- 6. Мёртвые CSS-классы убраны.
    themes_src = open(os.path.join(src_dir, "themes.py"), encoding="utf-8").read()
    check("6a .app-status/.app-proposed-action удалены из CSS",
          ".app-status" not in themes_src and ".app-proposed-action" not in themes_src)
    check("6b dialog-root удалён из main.py", "dialog-root" not in src_main
          and "APP_CLASS_DIALOG_ROOT" not in src_main)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep11b: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
