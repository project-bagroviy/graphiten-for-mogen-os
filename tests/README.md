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
- если установлен `gtk4-broadwayd`, поднимает собственный broadway-дисплей и
  снимает его после прогона (экран пользователя не затрагивается); без него
  тесты создают окна невидимыми (`register(None)` + `build_window`, без
  показа);
- после прогона удаляет временные каталоги.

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
| smoke_bundle.py | импорт монолита `Graphiten` |
