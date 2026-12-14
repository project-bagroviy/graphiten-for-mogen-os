#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 24: баги данных приёмки-3 (Б3/Б6) — delete_note, Ctrl+N, save-as,
_force_close-гонка, дубли load_notes, surrogate-имена, _load_error.

Проверяется:
  B1 delete_note сохраняет текущую заметку перед удалением (и при ошибке
     записи удаление не делается; удаляемая остаётся на диске);
  B2 Ctrl+N создаёт файл на диске сразу (пустой), даже без первого символа;
  B3 гонка ответов диалога ошибки: после «Закрыть без сохранения» флаг
     _force_close не выставляется синхронно, ставится в idle перед close(),
     второй (запоздалый) ответ диалога игнорируется; следующее закрытие
     сохраняет правки (флаг не залип);
  B4 повторный load_notes() не плодит дубли (модель очищается); delete_note
     при дубле filename не удаляет файл;
  B5/P1 on_save_note: _write_file → кортеж (ok, error) — при ошибке тост, а не
     «Сохранено»; сначала save_current; P2 target.get_path() is None → тост;
  P3 load_notes пропускает файл с нечитаемым (surrogateescape) именем, не
     роняя остальные;
  P4 _load_error сбрасывается при успешной загрузке;
  _finish_save_error_close(quitting=True, discard=True) работает (через
     _finish_quit(discard=True) → окно закрывается без записи).
"""
import os
import shutil
import sys
import tempfile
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


def press(dialog, label, pump_ms=150):
    """Нажать кнопку-ответ Adw.AlertDialog (штатный путь, как пользователь)."""
    for w in walk(dialog):
        if type(w).__name__ == "Button" and w.get_label() == label:
            w.emit("clicked")
            pump(pump_ms)
            return True
    raise AssertionError(f"кнопка {label!r} не найдена")


def main():
    notes = info.notes_dir()
    shutil.rmtree(notes, ignore_errors=True)
    os.makedirs(notes, exist_ok=True)
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    app.settings.sidebar_collapsed = False
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); pump(30); win.set_visible(False); pump(80)
    win.present(); pump(30); win.set_visible(False); pump(60)

    # ---------- B2: Ctrl+N — файл создаётся сразу ----------
    app.notes.remove_all()
    app.on_new_note(None, None)
    pump(100)
    created = app.current
    path = os.path.join(notes, created.filename) if created else None
    check("B2 Ctrl+N: заметка создана и файл на диске сразу (без ввода)",
          created is not None and path is not None and os.path.isfile(path)
          and open(path, encoding="utf-8").read() == "" and app.current is created,
          f"file={path} exists={os.path.isfile(path) if path else None}")
    check("B2b Ctrl+N: после создания modified=False (файл уже записан)",
          created is not None and created.modified is False)
    app.on_new_note(None, None)
    pump(100)
    created2 = app.current
    check("B2c второй Ctrl+N: свой файл (уникальное имя)", created2 is not created
          and os.path.isfile(os.path.join(notes, created2.filename)))

    # ---------- B1: delete_note сохраняет текущую перед удалением ----------
    app.notes.remove_all()
    a = M.Note("a1.md", "# A\nоригинал A")
    b = M.Note("b1.md", "# B\nоригинал B")
    app.notes.append(a)
    app.notes.append(b)
    app.switch_to(a)
    app.save_note(a)
    app.save_note(b)
    pump(30)
    a.text = "# A\nправка A (не сохранена)"
    a.modified = True
    # ломаем запись (write возвращает ошибку)
    orig_write = app._write_file
    app._write_file = lambda path, text: (False, "I/O error")
    app._menu_note = b
    app._menu_delete()
    app._write_file = orig_write
    pump(50)
    check("B1 delete_note: при ошибке сохранения текущей удаляемая не удалена",
          os.path.isfile(os.path.join(notes, "b1.md"))
          and app.find_note(b) is not None, f"b={os.path.isfile(os.path.join(notes, 'b1.md'))}")
    if app._save_error_dialog is not None:
        # закрываем диалог штатно («Отмена»), иначе он остаётся модальным
        # поверх окна и мешает дальнейшим close() в broadway
        press(app._save_error_dialog, "Отмена")
    check("B1d0 диалог ошибки закрыт «Отменой», окно на месте",
          app._save_error_dialog is None and app.window is not None)
    # теперь ошибки нет: правка A сохраняется, B удаляется
    app._menu_note = b
    app._menu_delete()
    pump(80)
    check("B1b delete_note: правка текущей A сохранена на диск при удалении B",
          open(os.path.join(notes, "a1.md"), encoding="utf-8").read() == "# A\nправка A (не сохранена)",
          open(os.path.join(notes, "a1.md"), encoding="utf-8").read()[:40])
    check("B1c B удалена (файл и запись)", not os.path.isfile(os.path.join(notes, "b1.md"))
          and app.find_note(b) is None)
    # удаление ТЕКУЩЕЙ заметки при ошибке os.remove: save_current сделан,
    # файл остаётся (ошибка удаления)
    app.notes.remove_all()
    c = M.Note("c1.md", "# C\nоригинал C")
    app.notes.append(c)
    app.switch_to(c)
    app.save_note(c)
    c.text = "# C\nправка C"
    c.modified = True
    # делаем c1.md каталогом? нет — ломаем os.remove через подмену
    orig_remove = os.remove
    called = []

    def fake_remove(p):
        called.append(p)
        raise OSError(13, "Permission denied")

    os.remove = fake_remove
    app.delete_note(c)
    os.remove = orig_remove
    pump(50)
    check("B1d delete_note текущей при ошибке remove: правка C записана на диск",
          open(os.path.join(notes, "c1.md"), encoding="utf-8").read() == "# C\nправка C"
          and app.find_note(c) is not None,
          f"file={open(os.path.join(notes, 'c1.md'), encoding='utf-8').read()!r}")

    # ---------- B4: повторный load_notes не плодит дубли ----------
    app.notes.remove_all()
    app.load_notes()
    n1 = app.notes.get_n_items()
    app.load_notes()
    n2 = app.notes.get_n_items()
    check("B4 повторный load_notes: нет дублей (число записей не растёт)",
          n1 == n2 and n1 > 0, f"first={n1} second={n2}")
    # delete_note при дубле: в модель добавляем дубль вручную
    if n2 > 0:
        orig = app.notes.get_item(0)
        dup = M.Note(orig.filename, orig.text)
        app.notes.append(dup)
        path0 = os.path.join(notes, orig.filename)
        app._syncing_selection = True
        try:
            app.delete_note(dup)
        finally:
            app._syncing_selection = False
        pump(50)
        check("B4b delete_note дубля: файл не удалён (на него ссылается другая запись)",
              os.path.isfile(path0) and app.find_note(orig) is not None,
              f"file={os.path.isfile(path0)}")
        # убираем оригинал — теперь удаляется и файл
        app._syncing_selection = True
        try:
            app.delete_note(orig)
        finally:
            app._syncing_selection = False
        pump(50)
        check("B4c удаление последней записи: файл удалён", not os.path.isfile(path0))

    # ---------- P3: load_notes с нечитаемым именем файла ----------
    shutil.rmtree(notes, ignore_errors=True)
    os.makedirs(notes, exist_ok=True)
    with open(os.path.join(notes, "ok1.md"), "w", encoding="utf-8") as fh:
        fh.write("ok")
    bad_created = False
    try:
        with open(os.path.join(os.fsencode(notes), b"bad\xff\xfe.md"), "wb") as fh:
            fh.write(b"bad")
        bad_created = True
    except OSError:
        pass
    err = None
    try:
        app.notes.remove_all()
        app.load_notes()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("P3 load_notes с файлом нечитаемого имени: без исключения, ok1.md загружен",
          err is None and any(app.notes.get_item(i).filename == "ok1.md"
                              for i in range(app.notes.get_n_items())),
          f"err={err} n={app.notes.get_n_items()}")
    check("P3b файл с surrogate-именем пропущен (все имена представимы в UTF-8)",
          all(app.notes.get_item(i).filename.encode("utf-8") is not None
              and "\ufffd" not in app.notes.get_item(i).filename
              for i in range(app.notes.get_n_items())))
    for name in os.listdir(os.fsencode(notes)):
        try:
            os.remove(os.path.join(os.fsencode(notes), name))
        except OSError:
            pass

    # ---------- P4: _load_error сбрасывается при успешной загрузке ----------
    with open(os.path.join(notes, "ok2.md"), "w", encoding="utf-8") as fh:
        fh.write("ok2")
    app._load_error = "старая ошибка"
    app.load_notes()
    check("P4 _load_error сбрасывается при успешной загрузке", app._load_error is None,
          str(app._load_error))

    # ---------- B3: гонка ответов не залипает ----------
    app.notes.remove_all()
    dnote = M.Note("d1.md", "# D\nоригинал D")
    app.notes.append(dnote)
    app.switch_to(dnote)
    app.save_note(dnote)
    pump(30)
    dnote.text = "# D\nправка D"
    dnote.modified = True
    # Окно должно быть показано (mapped): close() на скрытом окне в broadway не
    # эмитит close-request, и закрытие в idle не сработает.
    win.set_visible(False)
    win.present()
    pump(150)
    app._write_file = lambda path, text: (False, "I/O error")
    res = app.on_close_request(win)
    app._write_file = orig_write
    dlg = app._save_error_dialog
    check("B3 on_close_request при ошибке: True, диалог создан", res is True and dlg is not None)
    orig_fd = M.Gtk.FileDialog
    # Запоздалый второй ответ от того же диалога ДО нажатия игнорируется
    # (dialog is not self._save_error_dialog после первого ответа).
    press(dlg, "Закрыть без сохранения")
    # запоздалый ответ того же (уже обработанного) диалога:
    app._on_save_error_response(dlg, "cancel", win, False)
    pump(250)
    check("B3 «Закрыть без сохранения»+запоздалый cancel: окно закрыто, флаг сброшен, правка не записана",
          app.window is None and app._force_close is False
          and open(os.path.join(notes, "d1.md"), encoding="utf-8").read() == "# D\nоригинал D",
          f"window={app.window} force={app._force_close} file={open(os.path.join(notes, 'd1.md'), encoding='utf-8').read()!r}")
    # флаг не залип на следующем окне: закрытие нового окна с правкой сохраняет её
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present(); pump(200)
    d2 = app.notes.get_item(0) if app.notes.get_n_items() else None
    if d2 is None:
        d2 = M.Note("d2.md", "# D2\nоригинал D2")
        app.notes.append(d2)
    app.switch_to(d2)
    app.save_note(d2)
    pump(30)
    d2.text = "# D2\nправка D2"
    d2.modified = True
    check("B3c на новом окне _force_close=False (флаг не залип)", app._force_close is False)
    res2 = app.on_close_request(win)
    check("B3d новое окно закрывается с сохранением (не «без сохранения»)",
          res2 is False and open(os.path.join(notes, d2.filename), encoding="utf-8").read() == "# D2\nправка D2",
          f"res={res2} file={open(os.path.join(notes, d2.filename), encoding='utf-8').read()!r}")
    if app.window is None:
        app.build_window()
        win = app.window
        win.set_default_size(1000, 640)
        win.present(); pump(200)

    # ---------- B5/P1/P2: on_save_note ----------
    # P1: ошибка _write_file → тост об ошибке, а не «Сохранено»
    app.notes.remove_all()
    sn = M.Note("s1.md", "# S\nтекст")
    app.notes.append(sn)
    app.switch_to(sn)
    app.save_note(sn)
    pump(30)
    toasts = []
    app.toast = lambda text: toasts.append(text)
    # Эмулируем on_saved: FileDialog.save сразу вызывает колбэк (как при
    # сохранении файла в диалоге).
    class ImmediateSaveDialog:
        def __init__(self, **kw):
            pass

        def set_initial_name(self, *a):
            pass

        def set_initial_folder(self, *a):
            pass

        def save(self, parent, cancellable, cb):
            class SavedFile:
                def get_path(self):
                    return os.path.join(notes, "saved.md")

            class Dlg:
                def save_finish(self, result):
                    return SavedFile()
            cb(Dlg(), None)

    app._write_file = lambda path, text: (False, "disk full")
    M.Gtk.FileDialog = ImmediateSaveDialog
    toasts.clear()
    app.on_save_note(None, None)
    M.Gtk.FileDialog = orig_fd
    app._write_file = orig_write
    check("P1 on_save_note при ошибке _write_file: тост об ошибке (не «Сохранено»)",
          any("Не удалось сохранить" in t for t in toasts)
          and not any(t.startswith("Сохранено") for t in toasts), str(toasts))

    # P2: target.get_path() None → тост, без исключения
    class NoPathFile:
        def get_path(self):
            return None

    class NoPathDialog:
        def __init__(self, **kw):
            pass

        def set_initial_name(self, *a):
            pass

        def set_initial_folder(self, *a):
            pass

        def save(self, parent, cancellable, cb):
            class Dlg:
                def save_finish(self, result):
                    return NoPathFile()
            cb(Dlg(), None)

    M.Gtk.FileDialog = NoPathDialog
    toasts.clear()
    err = None
    try:
        app.on_save_note(None, None)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    M.Gtk.FileDialog = orig_fd
    check("P2 on_save_note при target.get_path() is None: тост, без TypeError",
          err is None and any("Не удалось сохранить" in t for t in toasts),
          f"err={err} toasts={toasts}")

    # B5: on_save_note вызывает save_current до диалога
    called = []
    sn2 = M.Note("s2.md", "# S2\nтекст")
    app.notes.append(sn2)
    app.switch_to(sn2)
    sn2.text = "# S2\nновая правка"
    sn2.modified = True
    orig_sc = app.save_current

    def spy():
        called.append(1)
        return orig_sc()

    app.save_current = spy
    class OkDialog:
        def __init__(self, **kw):
            pass
        def set_initial_name(self, *a):
            pass
        def set_initial_folder(self, *a):
            pass
        def save(self, parent, cancellable, cb):
            pass  # дальше не надо
    M.Gtk.FileDialog = OkDialog
    app.on_save_note(None, None)
    M.Gtk.FileDialog = orig_fd
    app.save_current = orig_sc
    check("B5 on_save_note вызывает save_current перед диалогом",
          len(called) >= 1, str(called))

    # ---------- _finish_save_error_close(quitting=True, discard=True) ----------
    # Подтверждаем: путь работает — _finish_quit(discard=True) → окно закрывается
    # без повторной записи.
    app.notes.remove_all()
    q = M.Note("q1.md", "# Q\nоригинал Q")
    app.notes.append(q)
    app.switch_to(q)
    app.save_note(q)
    pump(30)
    q.text = "# Q\nправка Q (не должна записаться)"
    q.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    app._shutting_down = False
    app.request_quit()
    app._write_file = orig_write
    dlgq = app._save_error_dialog
    check("quit: диалог ошибки при Ctrl+Q создан", dlgq is not None)
    # пользователь: «Закрыть без сохранения» (quitting=True, discard=True)
    # через реальное нажатие кнопки диалога.
    press(dlgq, "Закрыть без сохранения", pump_ms=250)
    check("quit+discard: окно закрыто, выход без записи правки",
          app.window is None and app.get_windows() == []
          and open(os.path.join(notes, "q1.md"), encoding="utf-8").read() == "# Q\nоригинал Q",
          f"win={app.window} windows={len(app.get_windows())}")
    app._shutting_down = False
    # и _finish_save_error_close(quitting=True, discard=True) напрямую (без диалога)
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.present(); pump(200)
    q2 = M.Note("q2.md", "# Q2\nоригинал Q2")
    app.notes.append(q2)
    app.switch_to(q2)
    app.save_note(q2)
    q2.text = "# Q2\nправка Q2 (не пишется)"
    q2.modified = True
    app._shutting_down = False
    app._finish_save_error_close(win, True, discard=True)
    pump(250)
    check("quit+discard напрямую (_finish_save_error_close(quitting=True, discard=True)): окно закрыто, файл не записан",
          app.window is None and app.get_windows() == []
          and open(os.path.join(notes, "q2.md"), encoding="utf-8").read() == "# Q2\nоригинал Q2",
          f"win={app.window} windows={len(app.get_windows())}")
    app._shutting_down = False

    # ---------- приёмка-4: _force_close не залипает на скрытом окне ----------
    if app.window is None:
        app.build_window()
        _w = app.window
        _w.set_default_size(1000, 640)
        _w.set_visible(False); _w.present(); pump(30); _w.set_visible(False); pump(80)
    # Сценарий критика №1: скрытое окно, ошибка записи, «Закрыть без
    # сохранения» (прямой вызов _on_save_error_response, как в тестах) →
    # close() на скрытом окне не шлёт close-request → окно остаётся в
    # get_windows(), флаг не должен залипнуть, а новое окно/закрытие с
    # правкой обязано сохранять.
    app.notes.remove_all()
    hs = M.Note("h1.md", "# H\nоригинал")
    app.notes.append(hs)
    app.switch_to(hs)
    app.save_note(hs)
    pump(50)
    win_h = app.window
    win_h.set_visible(False)
    win_h.present(); pump(30); win_h.set_visible(False); pump(100)
    hs.text = "# H\nправка H"
    hs.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    res = app.on_close_request(win_h)
    app._write_file = orig_write
    dlg = app._save_error_dialog
    check("G1 скрытое окно + ошибка: диалог создан, закрытие отменено", res is True and dlg is not None)
    app._on_save_error_response(dlg, "discard", win_h, False)
    pump(250)
    check("G2 discard на скрытом окне: _force_close НЕ залип (False)",
          app._force_close is False, f"force={app._force_close}")
    check("G3 окно закрыто/забыто или остаётся живым без залипшего флага",
          app._force_close is False
          and (app.window is None or app.window is win_h),
          f"window={app.window is None} force={app._force_close}")
    # если окно осталось живым (headless: close() на скрытом окне — no-op),
    # новое закрытие с правкой обязано сохранить (флаг не залит)
    if app.window is not None:
        app.notes.remove_all()
        hs2 = M.Note("h2.md", "# H2\nоригинал H2")
        app.notes.append(hs2)
        app.switch_to(hs2)
        app.save_note(hs2)
        pump(50)
        hs2.text = "# H2\nправка H2"
        hs2.modified = True
        res2 = app.on_close_request(app.window)
        pump(50)
        check("G4 закрытие после discard-скрытого: правка СОХРАНЕНА (не потеряна)",
              res2 is False
              and open(os.path.join(notes, "h2.md"), encoding="utf-8").read() == "# H2\nправка H2",
              f"res={res2} file={open(os.path.join(notes, 'h2.md'), encoding='utf-8').read()!r}")
        app._force_close = False
    else:
        check("G4 (окно закрылось) — повторное сохранение не требуется", True)

    # ---------- приёмка-4: settings.json рекурсивно вложенный (RecursionError) ----------
    import settings as S
    sp_path = info.settings_path()
    os.makedirs(os.path.dirname(sp_path), exist_ok=True)
    with open(sp_path, "w", encoding="utf-8") as fh:
        fh.write("[" * 100000 + "]" * 100000)
    err = None
    try:
        s_obj = S.Settings()
        s_obj.load()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("H1 settings.json вложенность 100000: load() без RecursionError", err is None, str(err))
    check("H2 после битого JSON — дефолты", err is None and s_obj.font_size == 13
          and s_obj.sidebar_width == 315, f"{getattr(s_obj, 'font_size', None)}")
    try:
        os.remove(sp_path)
    except OSError:
        pass

    # ---------- приёмка-4: .md с битым байтом сохраняет разметку ----------
    if app.window is None:
        app.build_window()
        _w = app.window
        _w.set_default_size(1000, 640)
        _w.set_visible(False); _w.present(); pump(30); _w.set_visible(False); pump(80)
    md_bad = os.path.join(notes, "bad_md.md")
    with open(md_bad, "wb") as fh:
        fh.write(b"# Header\n**bold** \xff and *italic*")
    app.open_file_in_viewer(md_bad)
    pump(300)
    tv = app.viewer_text_view
    if tv is not None:
        buf = tv.get_buffer()
        tags = set()
        it = buf.get_start_iter()
        while True:
            for t in it.get_tags():
                tags.add(t.props.name)
            if not it.forward_to_tag_toggle(None):
                break
        check("I1 .md с битым байтом: разметка наложена (md-h1/md-bold/md-italic)",
              {"md-h1", "md-bold", "md-italic"} <= tags, str(sorted(tags)))
        check("I2 в тексте U+FFFD на месте битого байта (не пусто/не сбой)",
              "\ufffd" in buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True))
    else:
        check("I1 .md с битым байтом: просмотрщик открылся", False)
    if app.viewer_dialog is not None:
        app.viewer_dialog.close()
        pump(100)

    # ---------- Б5: C-чистка — SettingId (int-константы) и сбросы ----------
    import settings as S
    check("C1 SettingId: SETTING_THEME=0 → field_name 'theme'; spec_for(id) находит поле",
          S.SETTING_THEME == 0 and S.field_name(S.SETTING_THEME) == "theme"
          and S.spec_for(S.SETTING_FONT_SIZE)["field"] == "font_size"
          and S.spec_for("theme")["field"] == "theme")
    check("C2 SETTING_FIELDS в том же порядке, что SETTING_SPECS",
          tuple(spec["field"] for spec in S.SETTING_SPECS) == tuple(S.SETTING_FIELDS))
    # Второй NotesApplication в том же процессе нельзя (один APP_ID/D-Bus) —
    # используем текущий экземпляр с новым окном.
    app.toast = lambda text: None
    app.build_window()
    w2 = app.window
    w2.set_default_size(900, 600)
    app.settings.font_size = 13
    app.set_setting(S.SETTING_FONT_SIZE, 15)
    pump(30)
    check("C3 set_setting(int-id) меняет настройку (font_size 15)",
          app.settings.font_size == 15, str(app.settings.font_size))
    app.set_setting("font_size", 14)
    pump(30)
    check("C4 set_setting строка-имя тоже работает (совместимость тестов)", app.settings.font_size == 14)
    check("C5 fullscreen_button есть и сбрасывается в _reset_window_state",
          app.fullscreen_button is not None)
    app._reset_window_state()
    check("C6 _reset_window_state сбрасывает fullscreen_button/prefs_fullscreen_button",
          app.fullscreen_button is None and app.prefs_fullscreen_button is None)
    app.on_close_request(w2)
    pump(30)

    # ---------- уборка ----------
    win = app.window
    if win is not None:
        win.set_visible(False)
        pump(30)
    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep24_datafixes: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
