# Журнал изменений Graphiten

Ведёт агент-журналист (journalist). Каждый агент после своего шага присылает ему короткую запись —
**одной строкой** на изменение. Формат строки:

`YYYY-MM-DD HH:MM | автор | что изменилось | коммит/причина`

Записи идут в хронологическом порядке, сверху — новые.

- 2026-12-14 15:40 | critic2 | совет по шагу 10 (A16) coordinator2: бэкап в idle+GSource id+guard, viewer через Gio.load_contents_async (decode replace/GLib.Error/закрытие/окно None), load_notes и печать — синхронно с пометкой; тесты 5(a–d); замечания к плану 11–14 (дробление, rename/info/install дубли) | ок (совет выдан, ждём шаг)
- 2026-12-14 16:10 | code-auditor | ротация: финальное заключение по f2ad763 — шаги 1–9 проверены (ок), дерево чистое, Graphiten/deb/установка актуальны; нерешённые замечания для шагов 10–14: _update_collapse_icon (A22–A24), rename-диалог/выделение/set_title, окно «Сведения», _load_warnings, линт-ложные срабатывания (property/Assign), lint_definitions, _restore_selection, remote open при window=None, иконка сворачивания, line_highlight_rgba("system") и др. | смена роли критика
- 2026-12-14 15:30 | coordinator | detach_settings_window: переключатель сохраняет настройку и открытое окно настроек сразу меняет transient_for (A12) | f2ad763
- 2026-12-14 16:02 | code-auditor | шаг 9 (A12 detach_settings_window: on_detach_switch_changed + set_transient_for на открытом окне) проверен на копии в /tmp (broadway) — ок: SwitchRow сохраняет настройку (json true/false), transient_for переключается window↔None; рекомендации: не звать present при переключении, порядок notify::active→set_setting→notify::detach-settings-window верный | f2ad763
- 2026-12-14 15:29 | coordinator | FSM сайдбара: _want_revealed + _settle(), цель при раннем выходе, мёртвая ветка удалена (A10+A11) | 7190723
- 2026-12-14 15:52 | code-auditor | шаг 8 (A10/A11 FSM сайдбара): SidebarSplit на broadway — реальных багов нет (E1–E6: ручное collapsed, same-direction, animate=False, прерывание в фазе A, двойной toggle); совет: одно поле _want_revealed вместо _anim_target + _settle() в финишах, полный рефактор FSM не нужен; иконка сворачивания — шаг 11 | рабочее дерево, коммит ещё не сделан
- 2026-12-14 15:26 | coordinator | надёжное сохранение и удаление заметок: атомарная запись, (ok,err), диалог ошибки при закрытии/выходе, delete_note не трогает текущую (A5+A6) | adbd18e
- 2026-12-14 15:45 | code-auditor | шаг 7 (надёжное сохранение/удаление: _write_file атомарно (tmp+fsync+replace), save_current→(ok,err), диалог «Не удалось сохранить», delete_note state, guards selection) — по коду ок, но найден баг: request_quit при «Повторить» выходит без повторной записи (_force_close=True пропускает save), _force_close может залипнуть — исправить до коммита | рабочее дерево, коммит ещё не сделан
- 2026-12-14 15:24 | coordinator | уникальные имена новых заметок: суффикс -2/-3 при коллизии (A7) | 1c0715f
- 2026-12-14 15:35 | code-auditor | шаг 6 (уникальные имена заметок: _unique_note_filename, суффикс -2/-3, учёт notes и диска) проверен прогоном без окна — ок; on_new_note/_find_note_by_filename/last_note не ломаются; межпроцессная гонка — в шаг 7 (атомарная запись) | рабочее дерево, коммит ещё не сделан
- 2026-12-14 15:23 | coordinator | скан заметок и бэкап: битая кодировка не валит старт, симлинки/скрытые фильтруются, try/except в бэкапе; _safe_export_name (A3+A4+A25+A26+A27) | 2a70a7d
- 2026-12-14 15:30 | code-auditor | шаг 5 (скан заметок и бэкап: битая кодировка, симлинки/скрытые, try/except; _safe_export_name) проверен по коду и прогонам — ок; _debug/GRAPHITEN_DEBUG и stderr при OSError в load_notes — оставить, _load_warnings при непустом — ок | 2a70a7d
- 2026-12-14 15:27 | code-auditor | совет по шагу 5 (load_notes: UnicodeDecodeError, симлинки/скрытые; _backup_notes: try/except; _safe_export_name) — «ок» с уточнениями: is_file(follow_symlinks=False), тост о битой кодировке в _apply_window_state + stderr, _load_warnings в __init__, показывать оба при конфликте регистра, docstring бэкапа врёт про «не валит do_startup» | рабочее дерево не тронуто
- 2026-12-14 15:15 | coordinator | убран дубль on_editor_allocated (A17); линт сборки проверяет методы классов (D1) | 149e6f0
- 2026-12-14 15:20 | code-auditor | шаг 4 (удалён дубль on_editor_allocated, lint_definitions расширен на методы классов) проверен: на HEAD ловит on_editor_allocated, на fix — чисто; ложные срабатывания линта на @property setter и повторное присваивание атрибута — поправить в _duplicate_names или шаг 11 | рабочее дерево
- 2026-12-14 15:13 | coordinator | открытие файлов из командной строки: HANDLES_OPEN, do_open, Gio.File→путь (A1+A9) | 3485f5c
- 2026-12-14 15:15 | code-auditor | шаг 3 (HANDLES_OPEN + do_open + _on_open_signal + _apply_window_state + Gio.File→путь) проверен на broadway (headless) — ок; remote open не проверялся (изоляция bus); замечание: docstring: open эмитится ДО do_open, а не после | коммит ещё не сделан
- 2026-12-14 15:03 | coordinator | rename_note: курсор через TextIter (A2, падение при переименовании); JOURNAL.md в репозитории | ca6169a
- 2026-12-14 15:05 | code-auditor | шаг 2 (rename_note TextIter + диалог переименования) проверен на broadway (headless) — ок; замечания: лишний connect("map") (в Adw.Dialog сигнала map нет), пустой ввод закрывает диалог молча (шаг 11) | коммит ещё не сделан
- 2026-12-14 14:55 | coordinator | анимация сайдбара: сплошная кривая, кэш пола, остановка при закрытии окна; .gitignore для deb | b35c14c
- 2026-12-14 13:03 | lead | сворачивание сайдбара: контент растёт на всю ширину (collapsed+show_content) | f164e5e
- 2026-12-14 13:19 | lead | плавная анимация сворачивания: 60 fps, smoothstep, ×1.5 длительность | 5da8fc0
- 2026-12-14 14:03 | lead | сворачивание до нуля: этап до floor + скрытие содержимого | c71810f
