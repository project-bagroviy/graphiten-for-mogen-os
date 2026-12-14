#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Единый источник идентичности приложения и мест хранения данных.

В C этот модуль — один заголовок (`app-info.h`) с определёнными константами
`#define` и функцией `app_paths_get(AppPath)`. Никаких других мест, где
записаны APP_ID, имя папки заметок или путь к настройкам, быть не должно.
"""

import os

from gi.repository import GLib

# --- Идентичность -----------------------------------------------------------
APP_ID = "io.mogged.notes"
APP_NAME = "Graphiten"
APP_VERSION = "1.2.3"
APP_DESKTOP_NAME = APP_ID + ".desktop"

# Системная папка ярлыков (deb-пакет кладёт .desktop сюда).
SYSTEM_APPS_DIR = "/usr/share/applications"

# Папка в XDG_DATA_HOME и XDG_CONFIG_HOME. Не переводить: это часть пути к
# данным пользователя, и переименование потеряет существующие заметки.
DATA_DIRNAME = "mogged_notes"
BACKUP_DIRNAME = "graphiten_notes"

# --- Пределы и размеры ------------------------------------------------------
MAX_TITLE = 37
MAX_SNIPPET = 60
AUTOSAVE_SECONDS = 5
PRINT_MARGIN = 40
# Максимальная длина имени семейства шрифта из настроек.
FONT_FAMILY_MAX = 128
# Разметка Markdown в просмотрщике — только для файлов не больше этого
# размера (иначе регулярные выражения заметно тормозят на больших файлах).
MARKDOWN_MAX_BYTES = 256 * 1024
# И суммарное число накладываемых тегов: apply_tag дорог (O(буфер)), и тысячи
# совпадений на длинной строке дают квадратичное время. 800 — компромисс:
# обычная заметка упирается в единицы–десятки тегов, а плотная разметка
# (`a`×16000) укладывается в доли секунды.
MARKDOWN_MAX_TAGS = 800
# Имя файла экспорта (PDF/Сохранить как) без расширения.
EXPORT_NAME_MAX = 80

FONT_MIN, FONT_MAX = 10, 24
SIDEBAR_MIN, SIDEBAR_MAX = 160, 620
ANIMATION_MIN, ANIMATION_MAX = 100, 1000
SIDEBAR_WIDTH_DEFAULT = 315
# Минимальная ширина редактора: сайдбар не может быть шире, чем
# «ширина окна минус это значение» (иначе редактору не останется места).
EDITOR_MIN_WIDTH = 360

# Диалоги. Размеры подобраны так, чтобы содержимое помещалось без прокрутки
# (высота «Сведений» — natural высота 7 строк ≈ 478 px).
RENAME_DIALOG_WIDTH = 520
INFO_DIALOG_WIDTH = 546
# Поля тела диалога переименования: тело «дышит», поле ввода на всю ширину.
RENAME_DIALOG_PADDING_V = 24
RENAME_DIALOG_PADDING_H = 22
# Сверху — больше воздуха: под шапкой нужно «тело» (padding-top), иначе
# содержимое выглядит прижатым к заголовку.
RENAME_DIALOG_TOP_PADDING = 36
# «Сведения»: у Adw.PreferencesPage сверху уже 24 px из CSS libadwaita;
# добавляем ещё 16 px телом (итого 40), чтобы между шапкой и строками была
# та же «воздушная» пауза, что у диалога переименования. Высота окна растёт
# на эти 16 px (478 → 494) и по-прежнему помещается в окно 640.
INFO_DIALOG_TOP_PADDING = 16
# Кнопки «Отмена»/«Сохранить» диалога переименования (CSS держит те же
# значения: min-height 24px + padding 6px = 36; ширина задаётся здесь).
DIALOG_BUTTON_WIDTH = 112
DIALOG_BUTTON_HEIGHT = 36
# Кнопка «Копировать имя файла» в «Сведениях»: размер icon-кнопки (px).
INFO_COPY_BUTTON_SIZE = 34
# «Сведения»: значения длиннее этого (путь, имя файла) усекаются с
# многоточием (полный текст — в тултипе и при копировании). Длина подобрана
# так, чтобы строка-значение гарантированно помещалась в ОДНУ строку при
# ширине диалога 546 (иначе перенос на 2 строки увеличивает высоту окна).
INFO_VALUE_CHARS = 48
# Длительность анимации сайдбара = настройка (мс) × множитель.
ANIM_DURATION_FACTOR = 1.5
# Интервал кадра анимации сайдбара, мс (в C — g_timeout_add). Период 60 Гц
# (16.7 мс): таймер — основной драйвер кадров (работает и в broadway/headless,
# где у GdkBroadwayDisplay нет кадрового клока и тик-колбэк не вызывается);
# в обычном окне дополнительно тикает gtk_widget_add_tick_callback (синхрон с
# vblank), но он лишь ускоряет кадры — повтор в том же кадре безопасен.
# 16 мс вместо 15: таймер больше не «бежит впереди» 60-Гц сетки.
ANIM_FRAME_MS = 16
# Поля текста редактора: внутренние (между текстом и краем колонки) и
# внешние — вертикальные (сверху/снизу от края окна; по бокам внешних полей
# нет: скроллбар и счётчик должны оставаться у самого правого края окна).
EDITOR_MARGIN_INNER = 12
EDITOR_MARGIN_OUTER = 8
# Поля текста во встроенном просмотрщике файлов.
VIEWER_MARGIN_X = 24
VIEWER_MARGIN_Y = 16
# Размер окна встроенного просмотрщика (Adw.Dialog, content_width/height).
VIEWER_DIALOG_WIDTH = 900
VIEWER_DIALOG_HEIGHT = 700

# Размеры окон по умолчанию.
WINDOW_DEFAULT_WIDTH = 1000
WINDOW_DEFAULT_HEIGHT = 640
PREFS_WINDOW_WIDTH = 680
PREFS_WINDOW_HEIGHT = 640

# Печатные документы: всегда чёрное на белом — PDF не зависит от темы.
PRINT_FG = (0.0, 0.0, 0.0)
PRINT_BG = (1.0, 1.0, 1.0)
# Цвет подсветки текущей строки, когда тема не задаёт свой (System и
# неизвестная тема): полупрозрачный серый читается на обоих фонах.
LINE_HIGHLIGHT_FALLBACK = "rgba(128, 128, 128, 0.15)"

# --- Пути -------------------------------------------------------------------
_notes_dir = None


def notes_dir():
    """Папка заметок (создаётся в load_notes())."""
    global _notes_dir
    if _notes_dir is None:
        _notes_dir = os.path.join(GLib.get_user_data_dir(), DATA_DIRNAME)
    return _notes_dir


def settings_path():
    return os.path.join(GLib.get_user_config_dir(), DATA_DIRNAME, "settings.json")


def backup_dir():
    return os.path.join(GLib.get_user_cache_dir(), BACKUP_DIRNAME)


def shortcut_marker():
    return os.path.join(
        GLib.get_user_config_dir(), DATA_DIRNAME, ".desktop_shortcut_done"
    )
