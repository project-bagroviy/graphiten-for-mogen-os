# Тесты Graphiten (headless)

Регрессия без показа окон на экране пользователя.

```bash
tests/run_all.sh            # все тесты
tests/run_all.sh step12     # только тесты с «step12» в имени
```

Что делает раннер:

- копирует `src/` в `/tmp` и подставляет тестам `GRAPHITEN_TEST_SRC` — сам
  репозиторий не изменяется;
- изолирует `HOME`/`XDG_*` в `/tmp`, выставляет `GRAPHITEN_UNIQUE=0` и
  `GSETTINGS_BACKEND=memory`;
- **обязательно** поднимает собственный `gtk4-broadwayd` (на свободном порту)
  и экспортирует `GDK_BACKEND=broadway` / `BROADWAY_DISPLAY`; после прогона
  снимает его. Без `gtk4-broadwayd` раннер отказывается запускаться;
- после прогона удаляет временные каталоги.

> **Безопасность:** тесты вызывают `present()` на невидимом окне (иначе GTK не
> даёт раскладку). На реальном дисплее (`WAYLAND_DISPLAY`/`DISPLAY`) такое окно
> могло бы на мгновение показаться пользователю. Поэтому **каждый step-тест сам
> проверяет `GDK_BACKEND=broadway` и без него выходит с отказом** (smoke_bundle.py окно
> не создаёт и работает без guard) — запускать
> тесты можно только через `tests/run_all.sh` (или вручную с
> `GDK_BACKEND=broadway BROADWAY_DISPLAY=:N` против своего
> `gtk4-broadwayd`). Установка: `sudo apt install libgtk-4-1` (несёт
> `gtk4-broadwayd`).

Один тест можно запустить и напрямую:

```bash
H=/tmp/gt; rm -rf $H; mkdir -p $H
HOME=$H XDG_DATA_HOME=$H/.local/share XDG_CONFIG_HOME=$H/.config \
XDG_CACHE_HOME=$H/.cache GSETTINGS_BACKEND=memory GRAPHITEN_UNIQUE=0 \
GRAPHITEN_TEST_SRC=/path/to/copy/src python3 tests/step12_windows.py
```

| файл | что проверяет |
|---|---|
| step1_anim.py | анимация сайдбара (старые сценарии; заменяется step16_anim) |
| step2_rename.py | переименование заметки (TextIter), диалог переименования |
| step2_dialog_layout.py | раскладка диалога переименования |
| step3_open.py | открытие файлов из командной строки (HANDLES_OPEN) |
| step4_lint.py | линт сборки (дубли определений) |
| step5_scan.py startup / window | скан заметок, бэкап, кодировка, отчёт о предупреждениях |
| step6_unique.py | уникальные имена новых заметок |
| step7_save_delete.py | сохранение/удаление, диалог ошибки |
| step8_fsm.py | состояния сайдбара (целевое намерение) |
| step9_detach.py | откреплённое окно настроек |
| step10_async.py | отложенный I/O: бэкап в idle, просмотрщик async |
| step11b_hygiene.py | мёртвый код, иконка сворачивания, remote open |
| step11c_hardening.py | A28/A13/A30/A20/A21, установка |
| step12_windows.py | 4 окна в светлой и тёмной теме |
| step13_themes.py | контраст WCAG, переключение тем, рендер |
| step16_close.py | закрытие окна после диалога ошибки (B1/B2/B10) |
| step17_blocking.py | лимит Markdown, unbind, font_family, диалоги сохранения, ширина/вид |
| step18_prefs_anim.py | пункт «Длительность анимации» под «Шириной сайдбара», на лету |
| step19_dialogs.py | размеры/отступы диалогов «Сведения» и «Переименовать», меню |
| step20_empty_startup.py | пустой старт (сайдбар без подсказки), ширина редактора, иконка сворачивания |
| step21_anim_perf.py | производительность и устойчивость анимации (стресс 20×); пороги таймингов (p50/mean) под нагрузкой могут «плыть» |
| step22_layout_marks.py | А1: счётчик/скроллбар у правого края; А2: полоса под шапкой (обе темы) |
| step23_toolbar_mapped.py | «Размер панели» на mapped-окне (поллинг до 2.5 с), только главная шапка |
| step24_datafixes.py | Б3/Б6: delete_note save_current, Ctrl+N файл, save-as кортеж, гонка _force_close, дубли load_notes, surrogate-имена |
| step25_accept4b.py | приёмка-4: ошибка сохранения из действия не закрывает окно, surrogate в settings, Ctrl+N/Delete без окна, печать, _write_file |
| smoke_bundle.py | импорт монолита `Graphiten` (окно не создаёт — broadway-guard не нужен) |
