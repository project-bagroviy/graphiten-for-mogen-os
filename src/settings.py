#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only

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

CHOICES = {
    "theme": THEME_CHOICES,
    "sidebar_position": (("left", "Слева"), ("right", "Справа")),
    "toolbar_size": (("normal", "Обычная"), ("compact", "Компактная"), ("small", "Малая")),
    "editor_width": (("narrow", "Узкая"), ("medium", "Средняя"), ("wide", "Широкая")),
}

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
SETTING_FIELDS = (
    "theme", "font_family", "font_size", "sidebar_position", "sidebar_width",
    "sidebar_collapsed", "sidebar_animation_duration",
    "detach_settings_window", "last_note", "show_toolbar", "toolbar_size",
    "editor_width", "editor_margins", "highlight_current_line",
)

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
    if isinstance(field, int) and 0 <= field < len(SETTING_FIELDS):
        return SETTING_FIELDS[field]
    return field


def spec_for(field):
    name = field_name(field)
    for spec in SETTING_SPECS:
        if spec["field"] == name:
            return spec
    raise KeyError(field)


def choices_for(field):
    name = spec_for(field).get("choices")
    return CHOICES[name] if name else ()


def coerce(field, value):
    spec = spec_for(field)
    kind = spec["type"]
    if kind is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        return None
    if kind is int:
        if isinstance(value, bool):
            return None
        if isinstance(value, float) and (
                not math.isfinite(value) or value != int(value)):
            return None
        try:
            number = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        low, high = spec["range"]
        return max(low, min(high, number))
    text = value if isinstance(value, str) else None
    if text is None:
        return None
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
        return None
    text = text.strip()
    if field == "font_family":
        if (not text or len(text) > FONT_FAMILY_MAX
                or any(ch in '";{}<>\\' or ord(ch) < 0x20 for ch in text)):
            return None
    if spec.get("choices"):
        valid = {ident for ident, _ in CHOICES[spec["choices"]]}
        if text not in valid:
            return None
    return text


class Settings(GObject.Object):
    __gtype_name__ = "GraphitenSettings"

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
            data = {}
        if not isinstance(data, dict):
            data = {}

        for spec in SETTING_SPECS:
            field = spec["field"]
            value = coerce(field, data[field]) if field in data else None
            try:
                setattr(self, field, spec["default"] if value is None else value)
            except (TypeError, RecursionError):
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
            try:
                os.unlink(tmp)
            except OSError:
                pass
            print(f"Не удалось сохранить настройки: {exc}", file=sys.stderr)


def list_fonts():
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
