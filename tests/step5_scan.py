#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 5: headless-проверка A3+A4+A25+A26+A27.

Сценарий 1 (load_notes через do_startup, окно не создаётся):
  битая кодировка не валит старт; заметка видна (U+FFFD); предупреждение
  в _load_warnings; симлинки/скрытые/каталог *.md/.json пропускаются;
  UPPER.MD + upper.md оба на месте; chmod 000 папки — не падает.
Сценарий 2 (окно: register(None)+build_window+_apply_window_state): тост
  о кодировке один раз; повторный — нет; окно скрыто.
Сценарий 3 (_backup_notes): только regular .md/.txt без скрытых/симлинков;
  битый файл копируется байт-в-байт; chmod 000 — без исключения.
Сценарий 4 (_safe_export_name).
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
import info  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))


def run_loop(ms):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def pump(ms):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.002)


def prepare_notes():
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    open(os.path.join(notes, "good.md"), "w", encoding="utf-8").write("# Хорошая\nтекст")
    open(os.path.join(notes, "bad-utf8.md"), "wb").write(b"bad \xff\xfe bytes")
    open(os.path.join(notes, ".hidden.md"), "w", encoding="utf-8").write("hidden")
    open(os.path.join(notes, "UPPER.MD"), "w", encoding="utf-8").write("upper")
    open(os.path.join(notes, "upper.md"), "w", encoding="utf-8").write("lower")
    open(os.path.join(notes, "note.txt"), "w", encoding="utf-8").write("txt note")
    open(os.path.join(notes, "ignore.json"), "w", encoding="utf-8").write("{}")
    os.makedirs(os.path.join(notes, "subdir.md"), exist_ok=True)
    os.symlink("/etc/hostname", os.path.join(notes, "link.md"))
    os.symlink(os.path.join(notes, "does-not-exist.md"), os.path.join(notes, "broken.md"))
    os.symlink(os.path.join(notes, "good.md"), os.path.join(notes, "goodlink.md"))
    ext = os.path.join(os.path.expanduser("~"), "external-target.txt")
    open(ext, "w", encoding="utf-8").write("external")
    os.symlink(ext, os.path.join(notes, "ext.md"))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "startup":
        prepare_notes()
        app = M.NotesApplication()
        # register() сам эмитит startup → do_startup (load_notes + бэкап).
        t0 = time.monotonic()
        app.register(None)
        dt = time.monotonic() - t0
        names = sorted(app.notes.get_item(i).filename for i in range(app.notes.get_n_items()))
        check("do_startup не падает на битом файле (A3)", True, f"за {dt*1000:.0f} мс")
        check("загружены: good.md, bad-utf8.md, UPPER.MD, upper.md, note.txt (без дублей)",
              names == sorted(["good.md", "bad-utf8.md", "UPPER.MD", "upper.md", "note.txt"]), str(names))
        check("симлинки не попали: link/goodlink/ext/broken",
              not any(n in names for n in ("link.md", "goodlink.md", "ext.md", "broken.md")), str(names))
        check("скрытый .hidden.md не попал", ".hidden.md" not in names)
        check("каталог subdir.md не попал", "subdir.md" not in names)
        check("не-.md/.txt (ignore.json) не попал", "ignore.json" not in names)
        bad = next((app.notes.get_item(i) for i in range(app.notes.get_n_items())
                    if app.notes.get_item(i).filename == "bad-utf8.md"), None)
        check("bad-utf8.md видим и текст с U+FFFD",
              bad is not None and "\ufffd" in bad.text, repr(bad.text if bad else None))
        check("_load_warnings = ['bad-utf8.md']", app._load_warnings == ["bad-utf8.md"], str(app._load_warnings))
        # chmod 000 папки: load_notes и _backup_notes не бросают.
        # Второй GApplication с тем же id в одном процессе зарегистрировать
        # нельзя, поэтому работаем на том же app (новый экземпляр не создаём).
        notes = info.notes_dir()
        os.chmod(notes, 0o000)
        err = None
        app.notes.remove_all()
        try:
            app.load_notes()
            app._backup_notes()
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc}"
        finally:
            os.chmod(notes, 0o755)
        check("chmod 000 папки: load_notes/_backup_notes не бросают исключение", err is None, str(err))
        check("chmod 000: список пуст", app.notes.get_n_items() == 0, str(app.notes.get_n_items()))
        # ШАГ 10 (A16): бэкап ушёл из do_startup в idle после первого кадра.
        # register(None) был выше; на диске копий после него быть не должно.
        backup = info.backup_dir()
        started_copies = sorted(os.listdir(backup)) if os.path.isdir(backup) else []
        check("бэкап НЕ выполняется в do_startup (A16)",
              started_copies == [], str(started_copies))
        # Бэкап после _apply_window_state()+pump: копии на месте.
        app.build_window()
        app.window.set_default_size(1000, 640)
        app.toast = lambda *a, **k: None
        app._apply_window_state()
        pump(1500)
        check("бэкап выполнен после _apply_window_state (idle)",
              app._backup_started and app._backup_source == 0,
              f"started={app._backup_started} source={app._backup_source}")
        copied = sorted(os.listdir(backup)) if os.path.isdir(backup) else []
        check("бэкап: только regular .md/.txt, без скрытых/симлинков/каталога",
              copied == sorted(["good.md", "bad-utf8.md", "UPPER.MD", "upper.md", "note.txt"]),
              str(copied))
        check("бэкап bad-utf8.md байт-в-байт",
              open(os.path.join(backup, "bad-utf8.md"), "rb").read() == b"bad \xff\xfe bytes")
        check("бэкап не скопировал ext.md", "ext.md" not in copied)
        # Двойной _apply_window_state (do_open + do_activate) — бэкап один раз.
        calls = []
        orig_backup = app._backup_notes
        app._backup_notes = lambda: (calls.append(1), orig_backup())[1]
        app._apply_window_state()
        pump(40)
        app._apply_window_state()
        pump(40)
        check("повторный _apply_window_state не запускает бэкап второй раз",
              calls == [], f"вызовов бэкапа после сброса guard: {len(calls)}")
        app._backup_notes = orig_backup
        app.window.set_visible(False)
        app.window.close()
        pump(40)
        # _safe_export_name
        f = app._safe_export_name
        cases = {
            'a/b:c*d?e"f<g>h|i': "a_b_c_d_e_f_g_h_i",
            "..": "заметка",
            " . ": "заметка",
            ".": "заметка",
            "имя.": "имя",
            "a\nb": "a b",
            "a\tb": "a b",
            "  много   пробелов  ": "много пробелов",
            "   ": "заметка",
            "": "заметка",
            "x" * 100: "x" * 80,
            "x" * 79 + ".": "x" * 79,
        }
        for raw, expected in cases.items():
            got = f(raw)
            check(f"_safe_export_name({raw[:20]!r}…) =", got == expected, f"{got!r} != {expected!r}")
    elif mode == "window":
        # папка с битым файлом: тост после _apply_window_state один раз
        notes = info.notes_dir()
        os.makedirs(notes, exist_ok=True)
        open(os.path.join(notes, "clean.md"), "w", encoding="utf-8").write("чистая")
        open(os.path.join(notes, "broken.md"), "wb").write(b"\xff\xfe bad")
        app = M.NotesApplication()
        app.register(None)  # startup → load_notes (битый файл в списке, предупреждение)
        app.build_window()
        win = app.window
        win.set_default_size(1000, 640)
        toasts = []
        orig_toast = app.toast
        app.toast = lambda text: (toasts.append(text), orig_toast(text))[0]
        check("_load_warnings заполнен до показа окна (broken.md)", app._load_warnings == ["broken.md"],
              str(app._load_warnings))
        app._apply_window_state()
        pump(400)
        check("после _apply_window_state: тост о кодировке показан один раз",
              len([t for t in toasts if "кодировк" in t]) == 1, str(toasts))
        # idle-бэкап под GTK в headless может отложиться на ~1 с — ждём.
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline and not (
            app._backup_source == 0
            and os.path.exists(os.path.join(info.backup_dir(), "broken.md"))
        ):
            pump(20)
        check("бэкап запущен один раз (idle), копия broken.md на месте",
              app._backup_started and app._backup_source == 0
              and os.path.exists(os.path.join(info.backup_dir(), "broken.md")),
              f"started={app._backup_started} source={app._backup_source}")
        check("тост: имя файла + «с заменой»",
              any("broken.md" in t and "заменой" in t for t in toasts), str(toasts))
        check("_load_warnings очищен после показа", app._load_warnings == [])
        toasts.clear()
        app._apply_window_state()
        run_loop(30)
        check("второй _apply_window_state: повторного тоста нет",
              not any("кодировк" in t for t in toasts), str(toasts))
        win.set_visible(False)
        run_loop(100)
        check("окно скрыто: visible=False/mapped=False",
              not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\n{mode}: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
