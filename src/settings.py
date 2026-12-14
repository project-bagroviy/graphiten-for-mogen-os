#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Настройки приложения. Хранятся в ~/.config/mogged_notes/settings.json.

Все настройки описаны одной таблицей SETTING_SPECS: имя поля, тип, значение
по умолчанию и допустимые значения. Из неё выводятся свойства GObject, которым
можно передавать значения по умолчанию в C, словарь DEFAULTS и проверка того,
что пришло из файла. Второго списка дефолтов в проекте быть не должно.

В C это будет `static const SettingSpec g_setting_specs[]` плюс
`GParamSpec g_object_class_install_property()`, и те же проверки на тех же
значениях из таблицы.
"""

import json
import math
import os
import sys

import gi

gi.require_version("PangoCairo", "1.0")

from gi.repository import GLib, GObject, PangoCairo

from info import (
    ANIMATION_MAX,
    ANIMATION_MIN,
    FONT_FAMILY_MAX,
    FONT_MAX,
    FONT_MIN,
    SIDEBAR_MAX,
    SIDEBAR_MIN,
    settings_path,
)
from themes import THEME_CHOICES

# Варианты выбора для ComboRow: (id, подпись). Порядок = порядок в выпадающем
# списке; единственный источник — THEMES в themes.py. Идентификаторы из этих
# же таблиц проверяет валидация, отдельных списков нет.
CHOICES = {
    "theme": THEME_CHOICES,
    "sidebar_position": (("left", "Слева"), ("right", "Справа")),
    "toolbar_size": (("normal", "Обычная"), ("compact", "Компактная"), ("small", "Малая")),
    "editor_width": (("narrow", "Узкая"), ("medium", "Средняя"), ("wide", "Широкая")),
}

# Идентификаторы настроек (в C — enum SettingId): int-константы для передачи
# в сигналы (userdata) и в set_setting/спецификации, без строк-ключей в коде.
# Строковое имя поля ("theme", ...) остаётся только именем в JSON.
SETTING_THEME = 0
SETTING_FONT_FAMILY = 1
SETTING_FONT_SIZE = 2
SETTING_SIDEBAR_POSITION = 3
SETTING_SIDEBAR_WIDTH = 4
SETTING_SIDEBAR_COLLAPSED = 5
SETTING_SIDEBAR_ANIMATION_DURATION = 6
SETTING_DETACH_SETTINGS_WINDOW = 7
SETTING_LAST_NOTE = 8
SETTING_SHOW_TOOLBAR = 9
SETTING_TOOLBAR_SIZE = 10
SETTING_EDITOR_WIDTH = 11
SETTING_EDITOR_MARGINS = 12
SETTING_HIGHLIGHT_CURRENT_LINE = 13
# Порядок id == порядок SETTING_SPECS (id → имя поля).
SETTING_FIELDS = (
    "theme", "font_family", "font_size", "sidebar_position", "sidebar_width",
    "sidebar_collapsed", "sidebar_animation_duration",
    "detach_settings_window", "last_note", "show_toolbar", "toolbar_size",
    "editor_width", "editor_margins", "highlight_current_line",
)

# Описание полей. `range` обязателен для int, `choices` — для полей с CHOICES,
# `step` — шаг спин-кнопки (для int).
SETTING_SPECS = (
    {"field": "theme", "prop": "theme", "type": str, "default": "system", "choices": "theme", "step": 1},
    {"field": "font_family", "prop": "font-family", "type": str, "default": "Sans"},
    {"field": "font_size", "prop": "font-size", "type": int, "default": 13, "range": (FONT_MIN, FONT_MAX), "step": 1},
    {"field": "sidebar_position", "prop": "sidebar-position", "type": str, "default": "left", "choices": "sidebar_position"},
    {"field": "sidebar_width", "prop": "sidebar-width", "type": int, "default": 315, "range": (SIDEBAR_MIN, SIDEBAR_MAX), "step": 10},
    {"field": "sidebar_collapsed", "prop": "sidebar-collapsed", "type": bool, "default": False},
    {"field": "sidebar_animation_duration", "prop": "sidebar-animation-duration", "type": int, "default": 300, "range": (ANIMATION_MIN, ANIMATION_MAX), "step": 50},
    {"field": "detach_settings_window", "prop": "detach-settings-window", "type": bool, "default": False},
    {"field": "last_note", "prop": "last-note", "type": str, "default": ""},
    {"field": "show_toolbar", "prop": "show-toolbar", "type": bool, "default": True},
    {"field": "toolbar_size", "prop": "toolbar-size", "type": str, "default": "normal", "choices": "toolbar_size"},
    {"field": "editor_width", "prop": "editor-width", "type": str, "default": "wide", "choices": "editor_width"},
    {"field": "editor_margins", "prop": "editor-margins", "type": bool, "default": True},
    {"field": "highlight_current_line", "prop": "highlight-current-line", "type": bool, "default": False},
)

DEFAULTS = {spec["field"]: spec["default"] for spec in SETTING_SPECS}
SETTINGS_PATH = settings_path()


def field_name(field):
    """Имя поля из счёта/строки: int-id (enum SettingId) → строковое имя."""
    if isinstance(field, int) and 0 <= field < len(SETTING_FIELDS):
        return SETTING_FIELDS[field]
    return field


def spec_for(field):
    """Спецификация поля по имя-строке или int-id (SettingId)."""
    name = field_name(field)
    for spec in SETTING_SPECS:
        if spec["field"] == name:
            return spec
    raise KeyError(field)


def choices_for(field):
    """Список (id, подпись) для поля-выбора, либо () для прочих полей."""
    name = spec_for(field).get("choices")
    return CHOICES[name] if name else ()


def coerce(field, value):
    """Приводит значение из файла к типу поля и обрезает его до допустимого.

    Возвращает None, если значение испорчено и брать его нельзя — тогда
    используется значение по умолчанию. В C — та же функция валидатора.
    """
    spec = spec_for(field)
    kind = spec["type"]
    if kind is bool:
        if isinstance(value, bool):
            return value
        # JSON из других инструментов может хранить bool как 0/1.
        # bool уже обработан выше и сюда не попадает.
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        return None
    if kind is int:
        if isinstance(value, bool):
            return None
        if isinstance(value, float) and (
                not math.isfinite(value) or value != int(value)):
            # float в int-поле: NaN/∞/дробное (1.5) — значение испорчено,
            # берём значение по умолчанию, а не зажимаем к минимуму.
            return None
        try:
            number = int(value)
        except (TypeError, ValueError, OverflowError):
            # OverflowError — float('inf') из JSON (`1e999`).
            return None
        low, high = spec["range"]
        return max(low, min(high, number))
    text = value if isinstance(value, str) else None
    if text is None:
        return None
    # Одиночные surrogate-коды (например, "\ud800" из JSON) нельзя
    # преобразовать в UTF-8 для gchararray-свойства — setattr упал бы
    # TypeError и уронил старт. Считаем значение испорченным.
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        return None
    text = text.strip()
    if field == "font_family":
        # Имя семейства шрифта: длина и печатные символы. Длинная строка
        # попадала бы в CSS-правило целиком (font_css) и валила парсер.
        if (not text or len(text) > FONT_FAMILY_MAX
                or any(ch in '";{}<>\\' or ord(ch) < 0x20 for ch in text)):
            return None
    if spec.get("choices"):
        valid = {ident for ident, _ in CHOICES[spec["choices"]]}
        if text not in valid:
            return None
    return text


class Settings(GObject.Object):
    __gtype_name__ = "MoggedSettings"

    theme = GObject.Property(type=str, default=DEFAULTS["theme"])
    font_family = GObject.Property(type=str, default=DEFAULTS["font_family"])
    font_size = GObject.Property(type=int, default=DEFAULTS["font_size"])
    sidebar_position = GObject.Property(type=str, default=DEFAULTS["sidebar_position"])
    sidebar_width = GObject.Property(type=int, default=DEFAULTS["sidebar_width"])
    sidebar_collapsed = GObject.Property(type=bool, default=DEFAULTS["sidebar_collapsed"])
    sidebar_animation_duration = GObject.Property(
        type=int, default=DEFAULTS["sidebar_animation_duration"]
    )
    detach_settings_window = GObject.Property(
        type=bool, default=DEFAULTS["detach_settings_window"]
    )
    last_note = GObject.Property(type=str, default=DEFAULTS["last_note"])
    show_toolbar = GObject.Property(type=bool, default=DEFAULTS["show_toolbar"])
    toolbar_size = GObject.Property(type=str, default=DEFAULTS["toolbar_size"])
    editor_width = GObject.Property(type=str, default=DEFAULTS["editor_width"])
    editor_margins = GObject.Property(type=bool, default=DEFAULTS["editor_margins"])
    highlight_current_line = GObject.Property(
        type=bool, default=DEFAULTS["highlight_current_line"]
    )

    def __init__(self):
        super().__init__()
        self.path = SETTINGS_PATH
        self.load()

    def load(self):
        data = {}
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError, RecursionError):
            # RecursionError — экстремально вложенный JSON (`[[[[…]]]]`):
            # json.load уходит в рекурсию и роняет старт приложения.
            data = {}
        if not isinstance(data, dict):
            data = {}

        for spec in SETTING_SPECS:
            field = spec["field"]
            value = coerce(field, data[field]) if field in data else None
            try:
                setattr(self, field, spec["default"] if value is None else value)
            except (TypeError, RecursionError):
                # Страховка: даже если coerce что-то пропустил (несовместимый
                # тип/кодировка для gchararray), настройка берёт дефолт, а не
                # роняет старт приложения.
                setattr(self, field, spec["default"])

    def save(self):
        data = {spec["field"]: getattr(self, spec["field"]) for spec in SETTING_SPECS}
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError as exc:
            # Временный файл не должен оставаться после сбоя (иначе мусор в
            # ~/.config и путаница при следующей ручной правке).
            try:
                os.unlink(tmp)
            except OSError:
                pass
            print(f"Не удалось сохранить настройки: {exc}", file=sys.stderr)


def list_fonts():
    """Список имён системных шрифтов (семейства Pango), отсортированный."""
    families = set()
    try:
        font_map = PangoCairo.FontMap.get_default()
        for family in font_map.list_families():
            name = family.get_name()
            if name:
                families.add(name)
    except GLib.Error:
        pass
    return sorted(families, key=str.lower)
