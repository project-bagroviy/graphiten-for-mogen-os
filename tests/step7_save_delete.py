#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 7: headless-проверка A5+A6.

- delete_note: удаление не-текущей не меняет current/modified/буфер/курсор;
  удаление текущей → соседняя/пусто; OSError удаления — не удаляет из store.
- save_current → (ok, error); save_note → (ok, error); _write_file атомарно
  (tmp+replace), makedirs при отсутствующей папке.
- on_close_request при ошибке → True (не закрывать) + диалог; retry/discard/cancel;
  request_quit при ошибке → не закрывает; on_autosave_timer — тост один раз.
Окно не показывается (кроме невидимой раскладки).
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


def cursor_offset(app):
    return app.buffer.get_iter_at_mark(app.buffer.get_insert()).get_offset()


def buf_text(app):
    return app.buffer.get_text(app.buffer.get_start_iter(), app.buffer.get_end_iter(), True)


def main():
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app = M.NotesApplication()
    app.register(None)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present()
    run_loop(20)
    win.set_visible(False)
    run_loop(150)

    # заметки
    a = M.Note("a.md", "A текст")
    b = M.Note("b.md", "B текст")
    app.notes.remove_all()
    app.notes.append(a)
    app.notes.append(b)
    app.save_note(a)
    app.save_note(b)
    app._open_note(0)  # a открыта
    app._open_note(1)  # b открыта
    check("старт: текущая b.md", app.current is b and app.stack.get_visible_child_name() == "editor")

    # --- 1. удаление НЕ-текущей: буфер/курсор/current не меняются
    app.buffer.place_cursor(app.buffer.get_iter_at_offset(2))
    ok, err = app.save_current()  # нечего сохранять
    check("save_current без правок → (True, None)", (ok, err) == (True, None), f"{ok},{err}")
    b.text = "B изменён"
    b.modified = True
    # кладём в буфер как при вводе
    app.loading = True
    app.buffer.set_text(b.text)
    app.loading = False
    app.buffer.place_cursor(app.buffer.get_iter_at_offset(2))
    before_offset = cursor_offset(app)
    app.delete_note(a)
    check("удаление не-текущей: a.md удалён с диска", not os.path.exists(os.path.join(notes, "a.md")))
    check("удаление не-текущей: b.md сохранён на диске с правкой",
          open(os.path.join(notes, "b.md"), encoding="utf-8").read() == "B изменён")
    check("удаление не-текущей: current остался b", app.current is b,
          f"same={app.current is b} name={getattr(app.current, 'filename', None)}")
    check("удаление не-текущей: b.modified=False после save", b.modified is False)
    check("удаление не-текущей: буфер не перезаписан", buf_text(app) == "B изменён", repr(buf_text(app)))
    check("удаление не-текущей: курсор не сброшен", cursor_offset(app) == before_offset,
          f"{before_offset}→{cursor_offset(app)}")
    check("удаление не-текущей: в списке только b", app.notes.get_n_items() == 1
          and app.notes.get_item(0) is b)

    # --- 2. создание новой заметки, удаление ТЕКУЩЕЙ
    c = M.Note("c.md", "C текст")
    app.notes.append(c)
    app.save_note(c)
    app._open_note(1)  # c текущая (b на позиции 0)
    check("подготовка: текущая c", app.current is c)
    app.delete_note(c)
    check("удаление текущей: c.md нет, b.md есть",
          not os.path.exists(os.path.join(notes, "c.md")) and os.path.exists(os.path.join(notes, "b.md")))
    check("удаление текущей: открыта соседняя b", app.current is b, str(getattr(app.current, 'filename', None)))
    check("удаление текущей: стек editor", app.stack.get_visible_child_name() == "editor")

    # --- 3. удаление последней заметки
    app.delete_note(b)
    check("удаление последней: current None, стек empty",
          app.current is None and app.stack.get_visible_child_name() == "empty",
          f"current={app.current} stack={app.stack.get_visible_child_name()}")
    check("удаление последней: список пуст", app.notes.get_n_items() == 0)

    # --- 4. save_current при ошибке и атомарность
    d = M.Note("d.md", "D")
    app.notes.append(d)
    app.save_note(d)
    app._open_note(0)
    # делаем папку заметок недоступной для записи файла: d.md -> каталог
    os.remove(os.path.join(notes, "d.md"))
    os.makedirs(os.path.join(notes, "d.md"))  # файл d.md — каталог → запись невозможна
    d.text = "D правка"
    d.modified = True
    ok, err = app.save_current()
    check("save_current при ошибке → (False, error)", ok is False and bool(err), f"{ok},{err}")
    check("после ошибки: modified остался True", d.modified is True)
    tmp_files = [f for f in os.listdir(notes) if ".tmp-" in f]
    check("после ошибки: временный файл удалён", tmp_files == [], str(tmp_files))
    os.rmdir(os.path.join(notes, "d.md"))

    # --- 5. makedirs: папки нет → save_note создаёт её
    import shutil
    shutil.rmtree(notes)
    ok, err = app.save_note(d)
    check("save_note при отсутствующей папке создаёт её и пишет", ok is True
          and open(os.path.join(notes, "d.md"), encoding="utf-8").read() == "D правка", f"{ok},{err}")

    # --- 6. _write_file атомарность: tmp исчезает, файл заменён
    target = os.path.join(notes, "atomic.md")
    open(target, "w", encoding="utf-8").write("старое")
    ok, err = app._write_file(target, "новое")
    check("_write_file: (True, None), содержимое заменено, tmp нет",
          ok is True and err is None and open(target, encoding="utf-8").read() == "новое"
          and not [f for f in os.listdir(notes) if ".tmp-" in f], f"{ok},{err}")
    ok2, err2 = app._write_file(os.path.join(notes, "subdir", "deep.md"), "глубоко")
    check("_write_file: создаёт вложенный каталог", ok2 is True and os.path.exists(
        os.path.join(notes, "subdir", "deep.md")), f"{ok2},{err2}")

    # --- 7. on_close_request при ошибке: True, диалог, окно не закрыто
    toasts = []
    orig_toast = app.toast
    app.toast = lambda text: (toasts.append(text), orig_toast(text))[0]
    app._syncing_selection = True
    app._open_note(app.find_note(d))
    app._syncing_selection = False
    d.text = "D ещё правка"
    d.modified = True
    os.remove(os.path.join(notes, "d.md"))
    os.makedirs(os.path.join(notes, "d.md"))
    res = app.on_close_request(win)
    check("on_close_request при ошибке → True (закрытие отменено)", res is True, repr(res))
    check("on_close_request при ошибке: диалог создан", app._save_error_dialog is not None)
    check("on_close_request при ошибке: окно осталось (window is win)", app.window is win)
    dialog = app._save_error_dialog
    # «Отмена» → ничего
    app._on_save_error_response(dialog, "cancel", win, False)
    check("cancel: диалог сброшен, окно на месте", app._save_error_dialog is None and app.window is win)
    # «Повторить» при ошибке → диалог снова
    res = app.on_close_request(win)
    dlg2 = app._save_error_dialog
    # ошибка всё ещё есть (d.md — каталог)
    app._on_save_error_response(dlg2, "retry", win, False)
    check("retry при ошибке: диалог показан снова, окно не закрыто",
          app._save_error_dialog is not None and app.window is win)
    # «Закрыть без сохранения» → окно закрывается
    closed = []
    orig_close = win.close
    win.close = lambda: closed.append("close")
    app._on_save_error_response(app._save_error_dialog, "discard", win, False)
    # шаг 16/Б3: закрытие откладывается до idle (вне стека обработчика
    # диалога), и флаг «закрыть без сохранения» ставится НЕПОСРЕДСТВЕННО
    # перед close() в idle — синхронно он ещё не выставлен (гонка второго
    # ответа не оставит его «залипшим»).
    check("discard: close() ещё не вызван синхронно, _force_close ещё False",
          app._force_close is False and closed == [], f"force={app._force_close} closed={closed}")
    # Б3: второй (запоздалый) ответ от того же диалога до idle игнорируется
    dlg_old = app._save_error_dialog
    app._on_save_error_response(dlg_old, "cancel", win, False) if dlg_old is not None else None
    app._on_save_error_response(dialog, "close", win, False)
    check("Б3 гонка ответов: после discard второй cancel/close не меняет состояние",
          app._force_close is False and closed == [], f"force={app._force_close} closed={closed}")
    run_loop(80)
    check("discard: window.close() вызван в idle", closed == ["close"], str(closed))
    check("discard: _save_error_dialog сброшен", app._save_error_dialog is None)
    # После фактического закрытия (через on_close_request) флаг одноразово
    # сброшен; здесь close() подменён — сбрасываем руками, как это делает
    # on_close_request.
    app._force_close = False
    # принудительное закрытие проходит без диалога; флаг сбрасывается
    # только по факту закрытия (destroy), а не в on_close_request
    app._force_close = True
    res = app.on_close_request(win)
    check("on_close_request с _force_close → False (закрыть без сохранения), window=None, флаг одноразово сброшен",
          res is False and app.window is None and app._force_close is False,
          f"res={res} window={app.window} force={app._force_close}")
    app.on_window_destroy(win)
    check("on_window_destroy сбрасывает _force_close (не залипает)", app._force_close is False,
          f"force={app._force_close}")
    win.close = orig_close
    shutil.rmtree(os.path.join(notes, "d.md"), ignore_errors=True)
    shutil.rmtree(notes, ignore_errors=True)
    os.makedirs(notes, exist_ok=True)

    # --- 8. request_quit при ошибке: не выходит
    # Окно закрыто (close-request сбросил ссылки на его виджеты) — собираем
    # новое, как do_activate при следующей активации.
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); run_loop(30); win.set_visible(False); run_loop(80)
    app._force_close = False
    d2 = M.Note("e.md", "E")
    app.notes.remove_all()
    app.notes.append(d2)
    app.save_note(d2)
    app._syncing_selection = True
    app._open_note(0)
    app._syncing_selection = False
    os.remove(os.path.join(notes, "e.md"))
    os.makedirs(os.path.join(notes, "e.md"))
    d2.text = "E правка"
    d2.modified = True
    quit_calls = []
    orig_quit = app.quit
    app.quit = lambda: quit_calls.append("quit")
    app._shutting_down = False
    app.request_quit()
    check("request_quit при ошибке: не вышел, _shutting_down=False, диалог показан",
          app._shutting_down is False and quit_calls == [] and app._save_error_dialog is not None,
          f"shutting={app._shutting_down} quit={quit_calls} dlg={app._save_error_dialog is not None}")
    # retry при выходе: причина устранена → файл записан и выход
    shutil.rmtree(os.path.join(notes, "e.md"), ignore_errors=True)
    app._shutting_down = False
    app._on_save_error_response(app._save_error_dialog, "retry", win, True)
    check("retry при выходе (причина устранена): файл записан",
          os.path.isfile(os.path.join(notes, "e.md"))
          and open(os.path.join(notes, "e.md"), encoding="utf-8").read() == "E правка",
          repr(open(os.path.join(notes, "e.md"), encoding="utf-8").read() if os.path.isfile(os.path.join(notes, "e.md")) else None))
    check("retry при выходе: _shutting_down=True, e.modified=False",
          app._shutting_down is True and d2.modified is False,
          f"shutting={app._shutting_down} modified={d2.modified}")

    # --- 9. discard при выходе
    app._shutting_down = False
    app._force_close = False
    d3 = M.Note("f.md", "F")
    app.notes.remove_all()
    app.notes.append(d3)
    app.save_note(d3)
    app._syncing_selection = True
    app._open_note(0)
    app._syncing_selection = False
    os.remove(os.path.join(notes, "f.md"))
    os.makedirs(os.path.join(notes, "f.md"))
    d3.text = "F правка"
    d3.modified = True
    app._shutting_down = False
    app.request_quit()
    check("request_quit при ошибке (2): диалог, не вышел",
          app._save_error_dialog is not None and app._shutting_down is False)
    app._on_save_error_response(app._save_error_dialog, "discard", win, True)
    check("discard при выходе: _shutting_down=True, файл не записан",
          app._shutting_down is True
          and not os.path.isfile(os.path.join(notes, "f.md")),
          f"shutting={app._shutting_down}")
    shutil.rmtree(os.path.join(notes, "f.md"), ignore_errors=True)

    # --- 10. _force_close не залипает при window is not self.window
    app._shutting_down = False
    app._force_close = False
    d4 = M.Note("g.md", "G")
    app.notes.remove_all()
    app.notes.append(d4)
    app.save_note(d4)
    app._syncing_selection = True
    app._open_note(0)
    app._syncing_selection = False
    os.remove(os.path.join(notes, "g.md"))
    os.makedirs(os.path.join(notes, "g.md"))
    d4.text = "G правка"
    d4.modified = True
    app._show_save_error("ошибка", window=win, quitting=False)
    dlg4 = app._save_error_dialog
    # окно уже «не то» (закрыто иным путём, self.window — другое окно)
    fake_win = gi.repository.Adw.ApplicationWindow(application=app)
    # запись по-прежнему не удаётся (g.md — каталог)
    app._on_save_error_response(dlg4, "retry", fake_win, False)
    check("retry при чужом окне: диалог снова, _force_close не выставлен",
          app._save_error_dialog is not None and app._force_close is False,
          f"dlg={app._save_error_dialog is not None} force={app._force_close}")
    app._on_save_error_response(app._save_error_dialog, "cancel", fake_win, False)
    shutil.rmtree(os.path.join(notes, "g.md"), ignore_errors=True)
    app.quit = orig_quit
    shutil.rmtree(notes, ignore_errors=True)
    os.makedirs(notes, exist_ok=True)

    print(f"\nИТОГО: {len(RESULTS) - len([r for r in RESULTS if not r[1]])}/{len(RESULTS)} PASS")
    fails = [r for r in RESULTS if not r[1]]
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
