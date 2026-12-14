#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 10 (A16): отложенный блокирующий I/O — headless-проверка.

Бэкап: не в do_startup, а в idle после первого кадра (_apply_window_state),
один раз за процесс; источники снимаются в on_shutdown.
Просмотрщик: Gio.File.load_contents_async; «побеждает последний запрос»;
закрытие сбрасывает viewer_dialog; ошибки → тост.
Печать: on_export_pdf синхронная (документировано), без заметки → тост.

Окна не показываются на экране (register(None)+build_window, виджет скрывается).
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
from gi.repository import Gio, GLib, Pango  # noqa: E402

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
    """Ждать условия (idle под GTK в headless может откладываться на ~1 с)."""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < end:
        if pred():
            return True
        ctx.iteration(False)
        time.sleep(0.002)
    return pred()


def make_app():
    """Один зарегистрированный экземпляр на процесс (GApplication ID один)."""
    app = M.NotesApplication()
    app.register(None)
    build_window(app)
    return app


def build_window(app):
    app.build_window()
    app.window.set_default_size(1000, 640)
    app.toast = lambda text: None
    return app


def close_app(app):
    try:
        app.window.set_visible(False)
        app.window.close()
    except Exception:  # noqa: BLE001
        pass


def drop_window(app):
    """Закрыть окно (как закрытие главного окна): приложение живёт."""
    app.window.set_visible(False)
    app.window.close()


def viewer_parts(app):
    dialog = app.viewer_dialog
    if dialog is None:
        return None, None, None
    return dialog, app.viewer_title_label, app.viewer_text_view


def main():
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    open(os.path.join(notes, "note1.md"), "w", encoding="utf-8").write("# Заголовок\n**жирный** и *курсив*\n")
    docs = os.path.join(os.path.expanduser("~"), "docs")
    os.makedirs(docs, exist_ok=True)
    md = os.path.join(docs, "a.md")
    py = os.path.join(docs, "b.py")
    bad = os.path.join(docs, "bad.txt")
    empty = os.path.join(docs, "empty.txt")
    big = os.path.join(docs, "big.md")
    open(md, "w", encoding="utf-8").write("# Привет\n**жирный** [ссылка](http://x.y/a)\n")
    open(py, "w", encoding="utf-8").write("def f():\n    return 1\n")
    open(bad, "wb").write(b"bad \xff\xfe bytes")
    open(empty, "w", encoding="utf-8").write("")
    open(big, "w", encoding="utf-8").write("# Большой\n" + ("строка текста\n" * 20000))

    app = make_app()
    toasts = []
    app.toast = lambda text: (toasts.append(text), None)[1]

    # --- 1. Бэкап: в do_startup не вызывается; после _apply_window_state — idle.
    backup = info.backup_dir()
    check("1a do_startup: бэкап не запущен (_backup_started=False до окна)",
          app._backup_started is False and app._backup_source == 0,
          f"started={app._backup_started} source={app._backup_source}")
    check("1b do_startup: копий на диске нет", not os.path.isdir(backup) or not os.listdir(backup),
          str(os.listdir(backup) if os.path.isdir(backup) else None))
    check("1c автосейв: id источника сохранён (A24)",
          isinstance(app._autosave_source, int) and app._autosave_source > 0, str(app._autosave_source))

    t0 = time.monotonic()
    app._apply_window_state()
    dt = (time.monotonic() - t0) * 1000
    # Порог большой: в headless `_apply_window_state` включает present(),
    # построение CSS-провайдеров и раскладку — на нагруженной машине это
    # сотни мс. Важно не время, а то, что бэкап отложен (1e/1f ниже);
    # синхронный бэкап дал бы секунды при большом числе файлов.
    check("1d _apply_window_state не ждёт бэкап (успевает до idle, < 2000 мс)", dt < 2000, f"{dt:.0f} мс")
    check("1e бэкап поставлен в idle: _backup_started=True, _backup_source>0",
          app._backup_started is True and app._backup_source > 0,
          f"started={app._backup_started} source={app._backup_source}")
    ok = pump_until(lambda: app._backup_source == 0, 4000)
    check("1f idle-бэкап выполнен: источник снят", ok and app._backup_source == 0,
          f"source={app._backup_source}")
    check("1g копия заметки появилась на диске",
          os.path.exists(os.path.join(backup, "note1.md")), str(os.listdir(backup) if os.path.isdir(backup) else None))

    # --- 2. Повторный _apply_window_state не запускает бэкап второй раз.
    calls = []
    orig_backup = app._backup_notes
    app._backup_notes = lambda: (calls.append(1), orig_backup())[1]
    app._apply_window_state()
    pump(1500)
    check("2  повторный _apply_window_state: бэкап не запускается снова",
          calls == [] and app._backup_source == 0, f"вызовов: {len(calls)}")
    app._backup_notes = orig_backup

    # --- 3. on_shutdown снимает источники (idle и автосейв).
    backup_ids = (app._backup_source, app._autosave_source)
    app.on_shutdown(app)
    check("3a on_shutdown: _autosave_source снят и обнулён",
          backup_ids[1] > 0 and app._autosave_source == 0)
    check("3b on_shutdown: _backup_source обнулён", app._backup_source == 0)
    check("3c on_shutdown: _force_close сброшен", app._force_close is False)
    # on_shutdown снова поднимает автосейв? Нет — но для продолжения теста
    # выставляем id обратно вручную не нужно: создадим новый app ниже.

    # on_shutdown выше снял автосейв; для дальнейших сцен заводим новый
    # источник (как после рестарта) и пересоздаём окно.
    app._autosave_source = GLib.timeout_add_seconds(info.AUTOSAVE_SECONDS, app.on_autosave_timer)
    drop_window(app)
    pump(30)
    build_window(app)
    app._backup_started = True  # бэкап уже был в этом процессе
    app._apply_window_state()

    # --- 4. Просмотрщик: .md через async (теги Markdown).
    toasts = []
    app.toast = lambda text: (toasts.append(text), None)[1]
    app.open_text_file_viewer(md)
    check("4a сразу после вызова: диалога ещё нет (чтение асинхронное)",
          app.viewer_dialog is None and app._viewer_request == md,
          f"dialog={app.viewer_dialog is not None} req={app._viewer_request}")
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    check("4b после колбэка: viewer_dialog создан", ok and app.viewer_dialog is not None)
    dialog, title_label, text_view = viewer_parts(app)
    text = text_view.get_buffer().props.text if text_view is not None else None
    check("4c заголовок = имя файла", title_label is not None and title_label.get_text() == "a.md",
          repr(title_label.get_text() if title_label else None))
    check("4d текст загружен", text is not None and "# Привет" in text and "жирный" in text, repr(text))
    table = text_view.get_buffer().get_tag_table()
    tags = [n for n in ("md-h1", "md-bold", "md-link", "md-code", "md-italic", "md-quote", "md-h2", "md-h3")
            if table.lookup(n) is not None]
    check("4e markdown-теги созданы (md-h1, md-bold, md-link, …)",
          all(n in tags for n in ("md-h1", "md-bold", "md-link")), str(tags))
    buf = text_view.get_buffer()
    found = {n: False for n in ("md-h1", "md-bold", "md-link")}
    it = buf.get_start_iter()
    while True:
        for tag in it.get_tags():
            if tag.props.name in found:
                found[tag.props.name] = True
        if it.is_end():
            break
        ok_next = it.forward_to_tag_toggle(None)
        if not ok_next:
            break
    check("4f теги реально назначены на текст", all(found.values()), str(found))
    check("4g .md не получает моно-класс", not text_view.has_css_class(M.APP_CLASS_MONO))
    check("4h _viewer_request сброшен после показа", app._viewer_request is None)

    # --- 5. Закрытие viewer сбрасывает ссылку; повторное открытие работает.
    dialog.close()
    pump(100)
    check("5a закрытие: viewer_dialog=None (по сигналу closed)", app.viewer_dialog is None)
    app.open_text_file_viewer(py)
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    dialog, title_label, text_view = viewer_parts(app)
    check("5b повторное открытие: новый диалог для b.py", ok and app.viewer_dialog is not None
          and title_label.get_text() == "b.py")
    check("5c .py получает моно-класс", text_view.has_css_class(M.APP_CLASS_MONO))
    check("5d текст .py загружен", "def f()" in text_view.get_buffer().props.text)

    # --- 6. Замена при открытом(viewer): последний файл побеждает.
    app.open_text_file_viewer(md)
    ok = pump_until(lambda: app.viewer_dialog is not None and app.viewer_title_label is not None and app.viewer_title_label.get_text() == "a.md", 3000)
    dialog2, title_label, text_view = viewer_parts(app)
    check("6a при открытом viewer новый файл заменяет содержимое (диалог тот же)",
          ok and dialog2 is dialog and "Привет" in text_view.get_buffer().props.text,
          f"same={dialog2 is dialog} title={title_label.get_text()!r}")
    check("6b после замены на .md моно-класс снят", not text_view.has_css_class(M.APP_CLASS_MONO))
    dialog.close()
    pump(100)

    # --- 7. Два быстрых запроса подряд (do_open a.md, b.py): побеждает b.py.
    app.do_open([Gio.File.new_for_path(md), Gio.File.new_for_path(py)], 2, "")
    ok = pump_until(lambda: app.viewer_dialog is not None and app.viewer_title_label is not None and app.viewer_title_label.get_text() == "b.py", 3000)
    dialog, title_label, text_view = viewer_parts(app)
    check("7a do_open([a.md, b.py]): viewer показывает последний файл (b.py)",
          ok and title_label.get_text() == "b.py" and "def f()" in text_view.get_buffer().props.text,
          f"ok={ok} title={title_label.get_text() if title_label else None!r}")
    check("7b .py-режим: моно-класс", text_view.has_css_class(M.APP_CLASS_MONO))
    app.window.set_visible(False)
    dialog.close()
    pump(100)

    # --- 8. Битый UTF-8: текст с U+FFFD, без падения.
    app.open_text_file_viewer(bad)
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    dialog, title_label, text_view = viewer_parts(app)
    text = text_view.get_buffer().props.text if text_view is not None else None
    check("8a битый UTF-8: содержимое с заменой U+FFFD",
          ok and text is not None and "\ufffd" in text and "bad" in text, repr(text))
    check("8b битый UTF-8: тоста об ошибке нет", not any("прочитать" in t for t in toasts), str(toasts))
    dialog.close()
    pump(100)

    # --- 9. Пустой файл.
    app.open_text_file_viewer(empty)
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    dialog, title_label, text_view = viewer_parts(app)
    check("9  пустой файл открывается (пустой буфер)",
          ok and text_view.get_buffer().get_char_count() == 0 and title_label.get_text() == "empty.txt")
    dialog.close()
    pump(100)

    # --- 10. Несуществующий файл → тост, viewer не создан.
    toasts.clear()
    app.open_text_file_viewer(os.path.join(docs, "nope.md"))
    pump(200)
    check("10a отсутствующий файл: тост «Файл не найден»",
          any("не найден" in t.lower() for t in toasts), str(toasts))
    check("10b отсутствующий файл: viewer не создан, запроса нет",
          app.viewer_dialog is None and app._viewer_request is None)

    # --- 11. Файл исчез между проверкой и чтением (ошибка GIO) → тост; следующий вызов работает.
    gone = os.path.join(docs, "gone.md")
    open(gone, "w", encoding="utf-8").write("временно")
    toasts.clear()
    app._viewer_request = gone
    os.remove(gone)
    app._read_text_file_async(gone, app._on_viewer_loaded)
    ok = pump_until(lambda: app._viewer_request is None, 3000)
    check("11a ошибка чтения: тост «Не удалось прочитать файл»",
          ok and any("прочитать" in t for t in toasts), str(toasts))
    check("11b ошибка чтения: viewer не создан, запрос сброшен",
          app.viewer_dialog is None and app._viewer_request is None)
    app.open_text_file_viewer(md)
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    check("11c после ошибки следующий запрос открывается", ok and app.viewer_dialog is not None)
    app.viewer_dialog.close()
    pump(100)

    # --- 12. Окно закрыто до прихода колбэка: диалог не создаётся.
    app.open_text_file_viewer(big)
    app.window.set_visible(False)
    app.window.close()
    pump_until(lambda: app._viewer_request is None, 3000)
    check("12 окно закрыто до колбэка: viewer не создан, запрос сброшен",
          app.window is None and app.viewer_dialog is None and app._viewer_request is None,
          f"win={app.window} dialog={app.viewer_dialog} req={app._viewer_request}")

    # --- 13. Большой файл (400 КБ): чтение не в момент вызова, текст доходит.
    build_window(app)  # окно было закрыто в шаге 12
    toasts = []
    app.toast = lambda text: (toasts.append(text), None)[1]
    app._backup_started = True
    app._apply_window_state()
    t0 = time.monotonic()
    app.open_text_file_viewer(big)
    dt = (time.monotonic() - t0) * 1000
    check("13a большой файл: вызов возвращается сразу (< 200 мс)", dt < 200, f"{dt:.0f} мс")
    ok = pump_until(lambda: app.viewer_dialog is not None, 4000)
    dialog, title_label, text_view = viewer_parts(app)
    check("13b большой файл: текст дочитан",
          ok and len(text_view.get_buffer().props.text) > 200000,
          str(len(text_view.get_buffer().props.text) if text_view is not None else 0))
    if dialog is not None:
        dialog.close()
    pump(50)

    # --- 14. Печать: без заметки → тост; с заметкой не падает (проверка docstring-контракта).
    toasts.clear()
    app.current = None
    app.on_export_pdf(None, None)
    check("14a on_export_pdf без заметки: тост «Нет открытой заметки»",
          any("Нет открытой заметки" in t for t in toasts), str(toasts))

    # --- 15. Заголовок просмотрщика: длинное имя обрезается по середине.
    long_name = os.path.join(docs, "очень-длинное-имя-файла-для-проверки-обрезки-посередине-заголовка.md")
    open(long_name, "w", encoding="utf-8").write("# x")
    app.open_text_file_viewer(long_name)
    ok = pump_until(lambda: app.viewer_dialog is not None, 3000)
    dialog, title_label, text_view = viewer_parts(app)
    check("15 длинное имя: полный текст в label (обрезка — свойством ellipsize)",
          ok and title_label.get_text() == os.path.basename(long_name)
          and title_label.get_ellipsize() == Pango.EllipsizeMode.MIDDLE,
          f"ellipsize={title_label.get_ellipsize() if title_label else None}")
    if dialog is not None:
        app.viewer_dialog.close()
    pump(50)
    close_app(app)
    pump(30)

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep10: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
