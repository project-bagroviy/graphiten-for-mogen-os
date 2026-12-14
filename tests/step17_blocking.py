#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 17: блокирующие находки приёмки (фаза 3).

  * №5 B1: разметка Markdown не вешает UI на "<b"×N (лимит + короткие паттерны);
  * №5 B2: NoteRow.unbind не падает на отключённом обработчике;
  * №5 B4: font_family из настроек валидируется (длина/символы);
  * №5 B3: delete_note при ошибке сохранения текущей не трогает удаляемую
    (B остаётся и в списке, и на диске);
  * №4 B11: _open_files/on_export_pdf при ошибке сохранения — диалог, файлы не
    открываются / печать не начинается;
  * №3: toolbar_size меняет CSS-сигнатуру/провайдер; ширина сайдбара из
    настроек применяется сразу (clip=200, editor=800).
"""
import os
import sys
import time
import tempfile as _tf_tempfile

sys.path.insert(0, os.environ.get("GRAPHITEN_TEST_SRC", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")))
os.environ["GRAPHITEN_UNIQUE"] = "0"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib  # noqa: E402

import main as M  # noqa: E402
import info  # noqa: E402
import settings as S  # noqa: E402
import themes  # noqa: E402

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


def main():
    # ---------- №5 B1: markdown на "<b"*N ----------
    app = M.NotesApplication()
    app.register(None)
    app.toast = lambda text: None
    notes = info.notes_dir()
    os.makedirs(notes, exist_ok=True)
    app.settings.sidebar_collapsed = False
    app.build_window()
    win = app.window
    win.set_default_size(1000, 640)
    win.set_visible(False); win.present(); pump(30); win.set_visible(False); pump(100)

    # большой текст (> лимита) — разметка не применяется и не тормозит
    big = "<b" * 5000
    buf = app.buffer
    t0 = time.monotonic()
    app._apply_markdown_tags(buf, big)
    dt = (time.monotonic() - t0) * 1000
    check("1a markdown на '<b'×5000: быстро (< 100 мс)", dt < 100, f"{dt:.0f} мс")
    # после большого текста разметка не применялась: ни один текстовый тег не
    # назначен (проверяем, что на первом символе нет тегов)
    check("1b большой текст (> лимита): без разметки (нет тегов на тексте)",
          buf.get_char_count() == len(big) and not buf.get_start_iter().get_tags())
    # небольшой текст с разметкой — работает как раньше
    small = "# Заголовок\n**жирный** и *курсив* и `код`\n"
    app._apply_markdown_tags(buf, small)
    tags_found = set()
    it = buf.get_start_iter()
    while True:
        for tag in it.get_tags():
            tags_found.add(tag.props.name)
        if it.is_end():
            break
        it.forward_to_tag_toggle(None)
        if it.is_end():
            for tag in it.get_tags():
                tags_found.add(tag.props.name)
            break
    check("1c небольшой Markdown: теги применены (md-h1, md-bold, md-italic, md-code)",
          {"md-h1", "md-bold", "md-italic", "md-code"} <= tags_found, str(sorted(tags_found)))
    # pathological размер (100k) — тоже быстро
    t0 = time.monotonic()
    app._apply_markdown_tags(buf, "<b" * 50000)
    dt = (time.monotonic() - t0) * 1000
    check("1d markdown на '<b'×50000: быстро (< 500 мс)", dt < 500, f"{dt:.0f} мс")

    # ---------- №5 B2: unbind без падения ----------
    note = M.Note("u.md", "Текст")
    row = M.NoteRow(lambda *a: None)
    row.bind(note)
    note.title = "Изменено"
    row.unbind()                       # первый раз — отключает обработчики
    row.bind(note)
    row._handlers = row._handlers + [999999]   # несуществующий id
    err = None
    try:
        row.unbind()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("2  NoteRow.unbind: несуществующий обработчик не роняет (ValueError глотается)",
          err is None, str(err))

    # ---------- №5 B4: font_family ----------
    check("3a coerce font_family: 'x'*100000 → None",
          S.coerce("font_family", "x" * 100000) is None)
    check("3b coerce font_family: 'Sans' → Sans", S.coerce("font_family", "Sans") == "Sans")
    check("3c coerce font_family: с кавычкой/скобкой → None",
          S.coerce("font_family", 'Sa"ns') is None and S.coerce("font_family", "a{b}") is None)
    check("3d coerce font_family: пустая строка → None", S.coerce("font_family", "  ") is None)

    # ---------- №3: toolbar_size / ширина сайдбара ----------
    app.set_setting("toolbar_size", "compact")
    pump(80)
    check("4a toolbar_size: signature обновлён на compact",
          app.themes._signature == ("system", "Sans", 13, "compact"), str(app.themes._signature))
    css = themes.toolbar_css("compact")
    check("4b toolbar_css('compact'): min-height 34, кнопка 22",
          "min-height: 34px" in css and "min-height: 22px" in css, css[:80])
    check("4c toolbar_css('small'): height 28", "min-height: 28px" in themes.toolbar_css("small"))
    check("4d toolbar_css('normal'): height 46", "min-height: 46px" in themes.toolbar_css("normal"))
    app.set_setting("toolbar_size", "normal")
    pump(60)
    # ширина сайдбара из настроек применяется сразу
    app.set_setting("sidebar_width", 200)
    pump(120)
    sp = app.sidebar_paned
    clip = sp._clip
    editor = sp._content_page.get_child()
    check("4e sidebar_width=200: панель 200, редактор 800",
          clip.get_width() == 200 and editor.get_width() == 800,
          f"clip={clip.get_width()} editor={editor.get_width()}")
    app.set_setting("sidebar_width", 315)
    pump(120)
    check("4f sidebar_width=315: панель 315, редактор 685",
          clip.get_width() == 315 and editor.get_width() == 685,
          f"clip={clip.get_width()} editor={editor.get_width()}")

    # ---------- №5 B3: delete_note при ошибке сохранения не удаляет B ----------
    app.notes.remove_all()
    na = M.Note("a.md", "# A\norig A")
    nb = M.Note("b.md", "# B\norig B")
    app.notes.append(na)
    app.notes.append(nb)
    app.switch_to(na)
    app.save_note(na)
    app.save_note(nb)
    pump(50)
    na.text = "# A\norig A + UNSAVED"
    na.modified = True
    # ломаем запись A: делаем notes_dir? Проще: подменяем _write_file на отказ
    orig_write = app._write_file
    app._write_file = lambda path, text: (False, "I/O error")
    app._menu_note = nb
    app._menu_delete()
    app._write_file = orig_write
    pump(50)
    check("5a delete_note: ошибка сохранения текущей → B осталась на диске и в списке",
          os.path.isfile(os.path.join(notes, "b.md"))
          and any(app.notes.get_item(i) is nb for i in range(app.notes.get_n_items())),
          f"b_on_disk={os.path.isfile(os.path.join(notes, 'b.md'))} n={app.notes.get_n_items()}")
    check("5b delete_note: A осталась текущей с несохранённой правкой в памяти",
          app.current is na and "UNSAVED" in na.text)
    # убираем диалог
    if app._save_error_dialog is not None:
        dlg = app._save_error_dialog
        app._save_error_dialog = None
        try:
            dlg.close()
        except Exception:  # noqa: BLE001
            pass
        pump(50)

    # ---------- №1 P2-6: _safe_export_name по UTF-8 байтам ----------
    f = app._safe_export_name
    long_cyr = f("Ж" * 80)
    check("7a _safe_export_name: 80 кириллических символов → ≤ 80 байт UTF-8",
          len(long_cyr.encode("utf-8")) <= info.EXPORT_NAME_MAX and long_cyr
          and len(long_cyr + ".pdf") <= 255,
          f"bytes={len(long_cyr.encode('utf-8'))} chars={len(long_cyr)}")
    check("7b _safe_export_name: латиница длиннее лимита → 80 байт (без обрезки символов)",
          f("x" * 200) == "x" * info.EXPORT_NAME_MAX and len(f("x" * 200).encode()) == info.EXPORT_NAME_MAX)
    check("7c _safe_export_name: имя + .pdf/.md ≤ 255 байт",
          len(f("Ж" * 80).encode("utf-8")) + 4 <= 255)

    # ---------- №1 P2-3/4: load_notes при недоступной папке ----------
    import shutil as _sh
    _bad_parent = _tf_tempfile.mkdtemp(prefix="c2_badnotes_step17_")
    bad_dir = os.path.join(_bad_parent, "notdir")
    open(bad_dir, "w").write("не каталог")  # файл на месте папки → makedirs/scandir падает
    old_notes_dir = info.notes_dir
    info.notes_dir = lambda: bad_dir
    err = None
    try:
        app.notes.remove_all()
        app.load_notes()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    info.notes_dir = old_notes_dir
    check("7d load_notes: недоступная папка (файл вместо каталога) не бросает исключение",
          err is None, str(err))
    check("7e load_notes: _load_error заполнен (тост покажет после окна)",
          isinstance(app._load_error, str) and bool(app._load_error), str(app._load_error))
    app._show_load_warnings()
    check("7f после _show_load_warnings: _load_error сброшен", app._load_error is None)

    # ---------- №1 P2-5: installer.uninstall при симлинк-папке ----------
    import tempfile as _tf
    import installer as installer_mod
    tmpd = _tf.mkdtemp(prefix="c2_inst_")
    real_data = os.path.join(tmpd, "real_data")
    os.makedirs(real_data, exist_ok=True)
    link_data = os.path.join(tmpd, "data_link")
    os.symlink(real_data, link_data)
    saved = (installer_mod.DATA_DIR, installer_mod.BIN_PATH, installer_mod.DESKTOP_PATH)
    installer_mod.DATA_DIR = link_data
    installer_mod.BIN_PATH = os.path.join(tmpd, "bin_graphiten")
    installer_mod.DESKTOP_PATH = os.path.join(tmpd, "app.desktop")
    ok_u, msg_u = installer_mod.uninstall()
    installer_mod.DATA_DIR, installer_mod.BIN_PATH, installer_mod.DESKTOP_PATH = saved
    check("7g installer.uninstall: симлинк-папка данных → (True, сообщение), цель цела",
          ok_u is True and isinstance(msg_u, str) and msg_u
          and not os.path.lexists(link_data) and os.path.isdir(real_data),
          f"ok={ok_u} msg={msg_u!r} link={os.path.lexists(link_data)} real={os.path.isdir(real_data)}")
    _sh.rmtree(tmpd, ignore_errors=True)
    try:
        os.remove(bad_dir)
        os.rmdir(_bad_parent)
    except OSError:
        pass

    # ---------- НОВЫЙ-1: лимит числа тегов Markdown ----------
    tags_text = "`a`" * 3000
    t0 = time.monotonic()
    app._apply_markdown_tags(app.buffer, tags_text)
    dt = (time.monotonic() - t0) * 1000
    check("7h markdown `a`×3000 (9 КБ): быстро (< 1500 мс, лимит тегов)",
          dt < 1500, f"{dt:.0f} мс")
    big = "`a`" * 16000
    t0 = time.monotonic()
    app._apply_markdown_tags(app.buffer, big)
    dt = (time.monotonic() - t0) * 1000
    check("7i markdown `a`×16000 (48 КБ): быстро (< 1000 мс, было ~53 с без лимита)",
          dt < 1000, f"{dt:.0f} мс")

    # ---------- НОВЫЙ-2: settings с 1e999/Infinity не роняет старт ----------
    import json as _json
    from pathlib import Path as _Path
    sp = _Path(info.settings_path())
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text('{"font_size": 1e999, "sidebar_width": Infinity, '
                  '"sidebar_animation_duration": NaN, "theme": "light"}',
                  encoding="utf-8")
    err = None
    try:
        S2 = S.Settings()
        S2.load()
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    check("7j settings.json с 1e999/Infinity/NaN: load() не падает", err is None, str(err))
    check("7k после загрузки битых значений — дефолты (font_size=13, width=315, duration=300)",
          err is None and S2.font_size == 13 and S2.sidebar_width == 315
          and S2.sidebar_animation_duration == 300,
          f"font={getattr(S2,'font_size',None)} w={getattr(S2,'sidebar_width',None)} d={getattr(S2,'sidebar_animation_duration',None)}")
    sp.unlink()
    # НОВЫЙ-7: float в int-поле (1.5) → None (дефолт), а не зажим к минимуму
    check("7l coerce(int-поле, 1.5) → None (дефолт, не минимум)", S.coerce("font_size", 1.5) is None)
    check("7m coerce(int-поле, 13.0) → 13", S.coerce("font_size", 13.0) == 13)
    check("7n coerce(int-поле, float('inf')) → None",
          S.coerce("font_size", float("inf")) is None)

    # ---------- НОВЫЙ-3: toggle_sidebar при ошибке сохранения — диалог, состояние не меняется ----------
    app.notes.remove_all()
    n_t = M.Note("t.md", "Заметка T")
    app.notes.append(n_t)
    app.switch_to(n_t)
    app.save_note(n_t)
    pump(30)
    n_t.text = "Заметка T правка"
    n_t.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    before = app.settings.sidebar_collapsed
    app._save_error_dialog = None
    app.toggle_sidebar()
    check("7o toggle_sidebar при ошибке сохранения: диалог, sidebar_collapsed не изменён",
          app._save_error_dialog is not None and app.settings.sidebar_collapsed == before,
          f"dlg={app._save_error_dialog is not None} before={before} after={app.settings.sidebar_collapsed}")
    if app._save_error_dialog is not None:
        app._save_error_dialog = None
    app._write_file = orig_write
    n_t.modified = False

    # ---------- НОВЫЙ-5: _backup_notes не следует симлинку назначения ----------
    import tempfile as _tf2
    bdir = _Path(_tf2.mkdtemp(prefix="c2_bk_"))
    ndir = _Path(_tf2.mkdtemp(prefix="c2_nd_"))
    target_file = bdir / "victim.txt"
    target_file.write_text("ЦЕЛЬ", encoding="utf-8")
    # цель симлинка заведомо старше исходника (иначе бэкап её пропустит по mtime)
    os.utime(target_file, (1_000_000, 1_000_000))
    (ndir / "x.md").write_text("заметка", encoding="utf-8")
    os.symlink(target_file, bdir / "x.md")
    old_notes_dir, old_backup_dir = info.notes_dir, info.backup_dir
    info.notes_dir = lambda: str(ndir)
    info.backup_dir = lambda: str(bdir)
    app._backup_notes()
    info.notes_dir, info.backup_dir = old_notes_dir, old_backup_dir
    check("7p бэкап не перезаписывает цель симлинка-назначения",
          target_file.read_text(encoding="utf-8") == "ЦЕЛЬ"
          and (bdir / "x.md").read_text(encoding="utf-8") == "заметка"
          and not (bdir / "x.md").is_symlink(),
          f"victim={target_file.read_text(encoding='utf-8')!r} dest_link={(bdir / 'x.md').is_symlink()}")
    _sh.rmtree(str(bdir), ignore_errors=True)
    _sh.rmtree(str(ndir), ignore_errors=True)

    # ---------- НОВЫЙ-6: путь с «://» — файл, а не URI ----------
    check("7r URI_SCHEME: схема URI распознаётся ('http://x', 'file:///tmp/x')",
          app.URI_SCHEME.match("http://x") is not None
          and app.URI_SCHEME.match("file:///tmp/x") is not None
          and app.URI_SCHEME.match("/tmp/a.md") is None)
    # существующий путь, похожий на URI (каталог с двоеточием в имени) —
    # открывается как ФАЙЛ, а не как URI-схема
    weird_dir = os.path.join(notes, "a:")
    os.makedirs(weird_dir, exist_ok=True)
    weird = os.path.join(weird_dir, "b.md")
    with open(weird, "w", encoding="utf-8") as fh:
        fh.write("x")
    launched = []
    orig_launch = M.Gio.AppInfo.launch_default_for_uri
    M.Gio.AppInfo.launch_default_for_uri = staticmethod(lambda uri, ctx: launched.append(uri))
    app.open_file_external(weird)
    M.Gio.AppInfo.launch_default_for_uri = orig_launch
    check("7s существующий путь с двоеточием открывается как файл (file://), не как URI-схема",
          bool(launched) and launched[0].startswith("file://"),
          str(launched))
    try:
        os.remove(weird)
        os.rmdir(weird_dir)
    except OSError:
        pass

    # ---------- пустое состояние сайдбара при старте с пустой папкой ----------
    # (проверяется отдельным запуском в step19_dialogs/step20 — см. ниже)

    # ---------- rename_note: при ошибке записи modified остаётся True ----------
    app.notes.remove_all()
    rn = M.Note("rn.md", "# Старое\nтекст")
    app.notes.append(rn)
    app.switch_to(rn)
    app.save_note(rn)
    pump(30)
    app._write_file = lambda path, text: (False, "I/O error")
    app.rename_note(rn, "Новое название")
    app._write_file = orig_write
    check("7t rename_note при ошибке записи: modified остался True (правка не потеряна)",
          rn.modified is True and rn.text.startswith("Новое название"),
          f"modified={rn.modified} text={rn.text[:30]!r}")
    # и следующее сохранение записывает
    ok2, _e2 = app.save_note(rn)
    check("7u следующее сохранение после rename-ошибки записывает новое название",
          ok2 and open(os.path.join(notes, "rn.md"), encoding="utf-8").read().startswith("Новое название"))
    check("7v после успешного сохранения modified=False", rn.modified is False)

    # ---------- on_close_request сбрасывает виджеты окна ----------
    win2 = app.window
    r = app.on_close_request(win2)
    check("7w on_close_request: ссылки на виджеты сброшены (window=None, selection=None, stack=None)",
          r is False and app.window is None and app.selection is None and app.stack is None,
          f"window={app.window is None} selection={app.selection}")

    # ---------- №4 B11: _open_files/on_export_pdf при ошибке сохранения — диалог ----------
    # вернуть текущую заметку (7d очистила список)
    app.notes.remove_all()
    app.notes.append(na)
    app.switch_to(na)
    na.text = "# A\nещё правка"
    na.modified = True
    app._write_file = lambda path, text: (False, "I/O error")
    app._save_error_dialog = None
    app._open_files([])
    check("6a _open_files при ошибке сохранения: диалог показан, окно не открыто файлов",
          app._save_error_dialog is not None, str(app._save_error_dialog))
    if app._save_error_dialog is not None:
        app._save_error_dialog = None
    app._save_error_dialog = None
    app.on_export_pdf(None, None)
    check("6b on_export_pdf при ошибке сохранения: диалог показан",
          app._save_error_dialog is not None)
    app._write_file = orig_write
    if app._save_error_dialog is not None:
        app._save_error_dialog = None

    win.set_visible(False)
    pump(80)
    check("7  главное окно скрыто", not win.get_visible() and not win.get_mapped())

    fails = [r for r in RESULTS if not r[1]]
    print(f"\nstep17_blocking: ИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
