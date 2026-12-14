#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 11C: A28/A13/A30/A20/A21, единый путь установки, доки/control.

Окна не показываются на экране (register(None)+build_window, виджет скрывается).
"""
import json
import os
import subprocess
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
from gi.repository import Gio, GLib  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402
import installer  # noqa: E402
import settings as S  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def main():
    # --- 1. A28: проверки скриптов (PangoCairo, set -eu, экранирование).
    for rel in ("install.sh", "run.sh", "build/deb_build/graphiten"):
        text = open(os.path.join(REPO, rel), encoding="utf-8").read()
        check(f"1  {rel}: проверяет PangoCairo", "PangoCairo" in text)
    inst = open(os.path.join(REPO, "install.sh"), encoding="utf-8").read()
    check("1  install.sh: set -eu", "set -eu" in inst)
    check("1  install.sh: путь LIB_DIR экранируется (%q/shlex)",
          "printf" in inst and "%q" in inst or "shlex" in inst)
    runsh = open(os.path.join(REPO, "run.sh"), encoding="utf-8").read()
    check("1  run.sh: set -eu", "set -eu" in runsh)
    for rel in ("install.sh", "run.sh", "build/deb_build/graphiten"):
        r = subprocess.run(["bash", "-n", os.path.join(REPO, rel)],
                           capture_output=True, text=True)
        check(f"1  {rel}: bash -n OK", r.returncode == 0, r.stderr.strip()[:80])

    # install.sh с PREFIX в /tmp: не трогаем ~/.local пользователя.
    import tempfile as _tf
    _base11c = _tf.mkdtemp(prefix="c2_home11c_")
    prefix = os.path.join(_base11c, "prefix")
    env = dict(os.environ, PREFIX=prefix)
    r = subprocess.run(["bash", os.path.join(REPO, "install.sh")],
                       capture_output=True, text=True, env=env, timeout=60)
    check("1  install.sh с PREFIX=/tmp: успешно", r.returncode == 0, (r.stderr or r.stdout)[-120:])
    wrapper = open(os.path.join(prefix, "bin", "graphiten"), encoding="utf-8").read()
    check("1  обёртка: main.py указывает на PREFIX/lib/graphiten",
          f"{prefix}/lib/graphiten/main.py" in wrapper and "exec python3" in wrapper,
          wrapper.strip().replace("\n", " | ")[:120])
    check("1  обёртка: все 5 файлов установлены",
          all(os.path.exists(os.path.join(prefix, "lib", "graphiten", n))
              for n in ("info.py", "settings.py", "themes.py", "installer.py", "main.py")))

    # installer.available()/install() — все файлы.
    check("1  installer.APP_FILES — все 5", len(installer.APP_FILES) == 5)
    avail_src = os.path.join(REPO, "src")
    orig_src = installer._source_dir
    tmp_src = os.path.join(_base11c, "partial_src")
    os.makedirs(tmp_src, exist_ok=True)
    open(os.path.join(tmp_src, "main.py"), "w").write("x")
    # partial_src: только main.py — available() должен быть False;
    # install() обязан отказать с «не найден файл приложения» (а не
    # «системная установка»).
    installer._source_dir = lambda: tmp_src
    check("1a available() = False при неполном наборе файлов (all, не any)",
          installer.available() is False)
    # available() для install() проверен отдельно: имитируем «не системная»
    # через отсутствие всех файлов, но не через SYSTEM_DATA_DIR.
    avail_full = installer.available
    installer.available = lambda: True
    ok_i, msg_i = installer.install()
    installer.available = avail_full
    check("1b install() не «успешен» при неполном наборе",
          ok_i is False and "не найден" in msg_i, f"{ok_i} {msg_i}")
    installer._source_dir = orig_src
    check("1  available() = True на полном src/", installer.available() is True)

    # --- 2. A21: coerce bool 0/1.
    check("2a coerce bool: 1 → True", S.coerce("sidebar_collapsed", 1) is True)
    check("2b coerce bool: 0 → False", S.coerce("sidebar_collapsed", 0) is False)
    check("2c coerce bool: True/False как есть", S.coerce("sidebar_collapsed", True) is True
          and S.coerce("sidebar_collapsed", False) is False)
    check("2d coerce bool: 2/\"1\" → None", S.coerce("sidebar_collapsed", 2) is None
          and S.coerce("sidebar_collapsed", "1") is None)

    # --- 3. control / doc.
    control = open(os.path.join(REPO, "build/deb_build/control"), encoding="utf-8").read()
    check("3  control: Description — Graphiten (не Graphite)", "Description: Graphiten" in control
          and "Graphite note" not in control)
    import re as _re
    m = _re.search(r"^Version:\s*(\S+)", control, _re.M)
    check("3  control: Version в репозитории == APP_VERSION (не 1.2.1)",
          m is not None and m.group(1) == info.APP_VERSION, m.group(1) if m else None)

    # --- 4. A30: горизонтальный скролл не зумит.
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    app.window.set_default_size(1000, 640)
    app.window.set_visible(False)
    app._apply_window_state()
    pump(100)

    class FakeController:
        def __init__(self, state):
            self._state = state
        def get_current_event_state(self):
            return self._state

    from gi.repository import Gdk
    zoom_calls = []
    app.zoom_by = lambda d: zoom_calls.append(d)
    res = app.on_text_scroll(FakeController(Gdk.ModifierType.CONTROL_MASK), 5.0, 0.0)
    check("4a Ctrl + горизонтальный скролл (dy=0): не зум, событие не перехвачено",
          res is False and zoom_calls == [], f"res={res} calls={zoom_calls}")
    res = app.on_text_scroll(FakeController(Gdk.ModifierType.CONTROL_MASK), 0.0, -1.0)
    check("4b Ctrl + вертикальный скролл вверх: зум +1", res is True and zoom_calls == [1],
          f"res={res} calls={zoom_calls}")
    res = app.on_text_scroll(FakeController(Gdk.ModifierType.CONTROL_MASK), 0.0, 1.0)
    check("4c Ctrl + вертикальный скролл вниз: зум -1", zoom_calls == [1, -1], str(zoom_calls))
    res = app.on_text_scroll(FakeController(Gdk.ModifierType(0)), 0.0, 1.0)
    check("4d без Ctrl: не перехвачено, зума нет", res is False and zoom_calls == [1, -1])

    # --- 5. A20: дебаунс записи настроек.
    settings_file = info.settings_path()
    if os.path.exists(settings_file):
        os.remove(settings_file)
    app._settings_source = 0
    saves = []
    orig_save = app.settings.save
    app.settings.save = lambda: (saves.append(time.monotonic()), orig_save())[1]
    app.set_setting("font_size", 15)
    app.set_setting("font_size", 16)
    app.set_setting("font_size", 17)
    check("5a три set_setting подряд: значение в GObject сразу", app.settings.font_size == 17)
    check("5b три set_setting подряд: в файл ещё не писали (отложено)",
          saves == [] and not os.path.exists(settings_file), f"saves={len(saves)}")
    check("5c таймер записи запущен (_settings_source > 0)", app._settings_source > 0)
    pump(600)
    check("5d после таймера: одна запись, в файле последнее значение",
          len(saves) == 1 and json.load(open(settings_file, encoding="utf-8")).get("font_size") == 17,
          f"saves={len(saves)} json={json.load(open(settings_file, encoding='utf-8')).get('font_size') if os.path.exists(settings_file) else None}")
    check("5e после записи: _settings_source обнулён", app._settings_source == 0)

    # критичные поля — сразу
    saves.clear()
    app.set_setting("detach_settings_window", True)
    check("5f detach_settings_window пишется сразу (без таймера)",
          len(saves) == 1 and app._settings_source == 0
          and json.load(open(settings_file, encoding="utf-8")).get("detach_settings_window") is True)
    saves.clear()
    app.set_setting("theme", "light")
    check("5g theme пишется сразу", len(saves) == 1 and app._settings_source == 0)
    saves.clear()
    app.set_setting("sidebar_collapsed", False)
    check("5h sidebar_collapsed пишется сразу", len(saves) == 1 and app._settings_source == 0)

    # flush_settings / shutdown
    saves.clear()
    app.set_setting("font_size", 14)
    check("5i отложено: _settings_source>0, в файле ещё 17",
          app._settings_source > 0
          and json.load(open(settings_file, encoding="utf-8")).get("font_size") == 17)
    app.flush_settings()
    check("5j flush_settings: записывает сразу и снимает таймер",
          len(saves) == 1 and app._settings_source == 0
          and json.load(open(settings_file, encoding="utf-8")).get("font_size") == 14)
    app.set_setting("font_size", 13)
    app.on_shutdown(app)
    check("5k on_shutdown: отложенная запись сброшена в файл, источник снят",
          app._settings_source == 0
          and json.load(open(settings_file, encoding="utf-8")).get("font_size") == 13)
    app.settings.save = orig_save

    # --- 6. A13: маркер ярлыка только при успехе/отказе.
    marker = os.path.join(os.path.expanduser("~"), "marker_test")
    toasts = []
    app.toast = lambda text: toasts.append(text)
    missing_source = os.path.join(os.path.expanduser("~"), "no-such.desktop")
    if os.path.exists(marker):
        os.remove(marker)
    app._on_desktop_shortcut_response(None, "create", missing_source, marker + ".target", marker)
    check("6a ошибка копирования: маркера нет (предложим снова)",
          not os.path.exists(marker) and any("Не удалось создать ярлык" in t for t in toasts),
          str(toasts[-1] if toasts else None))
    src_desktop = os.path.join(REPO, "io.graphiten.notes.desktop")
    target_desktop = marker + ".target"
    app._on_desktop_shortcut_response(None, "create", src_desktop, target_desktop, marker)
    check("6b create+успех: маркер поставлен, файл ярлыка создан",
          os.path.exists(marker) and os.path.exists(target_desktop))
    os.remove(marker)
    app._on_desktop_shortcut_response(None, "later", src_desktop, target_desktop, marker)
    check("6c отказ «Не сейчас»: маркер поставлен (больше не спрашиваем)", os.path.exists(marker))
    if os.path.exists(marker):
        os.remove(marker)

    # --- 7. Единый путь установки: switch → activate → on_install_toggled.
    install_calls = []
    orig_install, orig_uninstall = installer.install, installer.uninstall
    installer.install = lambda: (install_calls.append("install"), (True, "установлено"))[1]
    installer.uninstall = lambda: (install_calls.append("uninstall"), (True, "удалено"))[1]

    app.build_preferences_window()
    prefs = app.prefs_window
    switch = None
    stack = [prefs]
    while stack:
        w = stack.pop()
        if type(w).__name__ == "SwitchRow" and "Установить" in (w.get_title() or ""):
            switch = w
            break
        c = w.get_first_child()
        while c is not None:
            stack.append(c)
            c = c.get_next_sibling()
    check("7a SwitchRow «Установить в GNOME» найден", switch is not None)
    state0 = app.install_action.get_state().get_boolean()
    check("7b начальное состояние switch == состояние действия (сборка окна не запускает установку)",
          switch is not None and switch.get_active() == state0 and install_calls == [],
          f"state={state0} active={switch.get_active() if switch else None} calls={install_calls}")
    toasts.clear()
    if state0 is False:
        switch.set_active(True)
        pump(30)
        check("7c switch ON при state=False → install, state=True, toast",
              install_calls == ["install"] and app.install_action.get_state().get_boolean() is True
              and any("установлено" in t for t in toasts), f"{install_calls} {toasts}")
        install_calls.clear(); toasts.clear()
        switch.set_active(False)
        pump(30)
        check("7d switch OFF при state=True → uninstall, state=False, toast",
              install_calls == ["uninstall"] and app.install_action.get_state().get_boolean() is False
              and any("удалено" in t for t in toasts), f"{install_calls} {toasts}")
    else:
        switch.set_active(False)
        pump(30)
        check("7c switch OFF при state=True → uninstall",
              install_calls == ["uninstall"] and app.install_action.get_state().get_boolean() is False)
        install_calls.clear(); toasts.clear()
        switch.set_active(True)
        pump(30)
        check("7d switch ON при state=False → install",
              install_calls == ["install"] and app.install_action.get_state().get_boolean() is True)

    # ошибка установки: state не меняется, switch откатывается, toast «Ошибка: …»
    install_calls.clear(); toasts.clear()
    installer.install = lambda: (install_calls.append("install"), (False, "не удалось"))[1]
    state_before = app.install_action.get_state().get_boolean()
    switch.set_active(not state_before)
    pump(30)
    check("7e ошибка install: состояние не изменилось, switch откатился, тост «Ошибка: …»",
          app.install_action.get_state().get_boolean() == state_before
          and switch.get_active() == state_before
          and any(t.startswith("Ошибка:") for t in toasts),
          f"state={app.install_action.get_state().get_boolean()} active={switch.get_active()} toasts={toasts}")
    installer.install, installer.uninstall = orig_install, orig_uninstall

    # действие напрямую (меню/клавиатура) идёт через тот же путь
    app.build_window = app.build_window  # no-op
    installer.install = lambda: (True, "ок")
    toasts.clear()
    app.install_action.activate(None)
    pump(20)
    check("7f действие install-state напрямую: toast и синхронизация switch",
          any("ок" in t for t in toasts) and app.install_switch is not None
          and app.install_switch.get_active() == app.install_action.get_state().get_boolean(),
          f"{toasts} state={app.install_action.get_state().get_boolean()}")
    installer.install = orig_install

    app.on_prefs_close(prefs)
    app.window.set_visible(False)
    app.window.close()
    pump(50)

    fails = [r for r in RESULTS if not r[1]]
    # Уборка временного каталога, созданного install.sh-проверкой.
    try:
        import shutil as _sh
        _sh.rmtree(_base11c, ignore_errors=True)
    except Exception:
        pass
    print(f"\nstep11c: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
