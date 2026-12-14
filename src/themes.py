#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Темы оформления.

Тема — это НАБОР ДАННЫХ (палитра + признак схемы), а не набор CSS-строк.
CSS собирается из палитры одной функцией `palette_css()`, поэтому любая правка
цвета — в одном месте таблицы, а не в десяти CSS-блоках.

Раскраска строится на CSS-классах, которые расставляет приложение
(`app-window`, `app-sidebar`, `app-editor`, ...). Фоны и текст таких блоков
берутся из палитры, а элементы внутри (кнопки, скроллбары, строки списка)
раскрашивает libadwaita по текущей цветовой схеме — поэтому перекрытие
штатных классов делается минимально и никогда для окна целиком: иначе в
светлой теме фон окна остаётся системным, а панели книзу — тёмные от темы.

В C это `static const Palette g_palettes[]` и `g_string_append_printf()`
вместо форматирования строк: структура палитры переносится один в один.
"""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GLib, Gtk

from info import LINE_HIGHLIGHT_FALLBACK

# --------------------------------------------------------------------------
# Палитра. None (или отсутствующий ключ) означает «не переопределять»:
# тогда цвет остаётся системным, из libadwaita. Пары цветов проверены по
# WCAG: текст/фон ≥ 7, подписи и текст на акценте/выделении ≥ 4.5
# (проверяется в регрессии контраста тем).
#
#   bg           — фон окна
#   sidebar_bg   — фон сайдбара
#   editor_bg    — фон поля заметки (None = как у окна)
#   fg           — основной текст
#   dim_fg       — превью и статус
#   border       — линии разделов
#   accent       — акцент: выбранная строка, кнопки предложенных действий
#   accent_fg    — текст/иконки на акценте
#   hover        — наведение на строку списка
#   selection    — выделение текста в заметке
#   selection_fg — текст в выделении
#   line_hl      — подсветка текущей строки редактора
# --------------------------------------------------------------------------
THEMES = {
    "system": {
        "name": "System",
        "scheme": Adw.ColorScheme.DEFAULT,
        "palette": {},  # целиком на усмотрение системы
    },
    "graphite": {
        "name": "Graphite",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#0f0f12",
            "sidebar_bg": "#181825",
            "editor_bg": "#11111b",
            "fg": "#cdd6f4",
            # dim_fg чуть светлее (#a0a6c0): на фоне наведения строки
            # (#313244) прежний #9399b2 давал 4.45 < 4.5 WCAG AA.
            "dim_fg": "#a0a6c0",
            "border": "#313244",
            "accent": "#89b4fa",
            "accent_fg": "#11111b",
            "hover": "#313244",
            "selection": "#89b4fa",
            "selection_fg": "#11111b",
            "line_hl": "rgba(148, 163, 184, 0.15)",
        },
    },
    "midnight": {
        "name": "Midnight",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#020617",
            "sidebar_bg": "#0f172a",
            "editor_bg": "#020617",
            "fg": "#f8fafc",
            "dim_fg": "#94a3b8",
            "border": "#1e293b",
            "accent": "#3b82f6",
            "accent_fg": "#020617",
            "hover": "#1e293b",
            "selection": "#0ea5e9",
            "selection_fg": "#020617",
            "line_hl": "rgba(96, 165, 250, 0.15)",
        },
    },
    "chocolate": {
        "name": "Chocolate",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#1a0d04",
            "sidebar_bg": "#261407",
            "editor_bg": "#140a03",
            "fg": "#f5e6cc",
            "dim_fg": "#c9a97c",
            "border": "#3d2410",
            "accent": "#d4a542",
            "accent_fg": "#1a0d04",
            "hover": "#3d2410",
            "selection": "#d4a542",
            "selection_fg": "#1a0d04",
            "line_hl": "rgba(210, 165, 110, 0.15)",
        },
    },
    "light": {
        "name": "Light",
        "scheme": Adw.ColorScheme.FORCE_LIGHT,
        "palette": {
            "bg": "#f8fafc",
            "sidebar_bg": "#f1f5f9",
            "editor_bg": "#f8fafc",
            "fg": "#1e293b",
            "dim_fg": "#475569",
            "border": "#e2e8f0",
            "accent": "#2563eb",
            "accent_fg": "#ffffff",
            "hover": "#e2e8f0",
            "selection": "#2563eb",
            "selection_fg": "#ffffff",
            "line_hl": "rgba(59, 130, 246, 0.12)",
        },
    },
    "ocean": {
        "name": "Ocean",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#061026",
            "sidebar_bg": "#0f172a",
            "editor_bg": "#061026",
            "fg": "#f0f9ff",
            "dim_fg": "#7dd3fc",
            "border": "#1e293b",
            "accent": "#0ea5e9",
            "accent_fg": "#020617",
            "hover": "#1e293b",
            "selection": "#0ea5e9",
            "selection_fg": "#020617",
            "line_hl": "rgba(56, 189, 248, 0.15)",
        },
    },
    "forest": {
        "name": "Forest",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#021508",
            "sidebar_bg": "#051f0c",
            "editor_bg": "#021508",
            "fg": "#ecfdf5",
            "dim_fg": "#86efac",
            "border": "#0a2e13",
            "accent": "#16a34a",
            "accent_fg": "#021508",
            "hover": "#051f0c",
            "selection": "#16a34a",
            "selection_fg": "#021508",
            "line_hl": "rgba(34, 197, 94, 0.15)",
        },
    },
    "sunset": {
        "name": "Sunset",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#1a0802",
            "sidebar_bg": "#3d1006",
            "editor_bg": "#1a0802",
            "fg": "#fff7ed",
            "dim_fg": "#fdba74",
            "border": "#7c2d12",
            "accent": "#f97316",
            "accent_fg": "#1a0802",
            "hover": "#3d1006",
            "selection": "#f97316",
            "selection_fg": "#1a0802",
            "line_hl": "rgba(249, 115, 22, 0.15)",
        },
    },
    "lavender": {
        "name": "Lavender",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#1a0a2e",
            "sidebar_bg": "#2e103d",
            "editor_bg": "#1a0a2e",
            "fg": "#f3e8ff",
            "dim_fg": "#c4b5fd",
            "border": "#4c1d95",
            "accent": "#a855f7",
            "accent_fg": "#1a0a2e",
            "hover": "#2e103d",
            "selection": "#a855f7",
            "selection_fg": "#1a0a2e",
            "line_hl": "rgba(168, 85, 247, 0.15)",
        },
    },
    "nord": {
        "name": "Nord",
        "scheme": Adw.ColorScheme.FORCE_DARK,
        "palette": {
            "bg": "#1e2a3a",
            "sidebar_bg": "#2d3a4f",
            "editor_bg": "#1e2a3a",
            "fg": "#eceff4",
            "dim_fg": "#aebaca",
            "border": "#3b4252",
            "accent": "#88c0d0",
            "accent_fg": "#1e2a3a",
            "hover": "#3b4252",
            "selection": "#88c0d0",
            "selection_fg": "#1e2a3a",
            "line_hl": "rgba(136, 192, 208, 0.15)",
        },
    },
}

THEME_ORDER = tuple(THEMES)
DEFAULT_THEME = "system"
# Варианты выбора темы для интерфейса: (id, подпись) в порядке списка.
THEME_CHOICES = tuple((tid, THEMES[tid]["name"]) for tid in THEME_ORDER)


def get_theme(theme_id):
    """Тема по идентификатору; неизвестная — системная. Единственный откат."""
    return THEMES.get(theme_id) or THEMES[DEFAULT_THEME]


# --------------------------------------------------------------------------
# Таблица толщины верхней панели: маленькая < компактная < обычная.
#   height     — высота шапки, px
#   button     — минимальный размер кнопки, px
#   wc_pad     — отступ кнопок управления окном, px
#   btn_pad    — горизонтальный отступ кнопок-иконок (только для узких шапок)
# --------------------------------------------------------------------------
TOOLBAR_SIZES = {
    "small": {"height": 28, "button": 20, "wc_pad": 2, "btn_pad": 6},
    "compact": {"height": 34, "button": 22, "wc_pad": 3, "btn_pad": 6},
    "normal": {"height": 46, "button": 32, "wc_pad": 5, "btn_pad": 6},
}

# Радиусы и отступы — единые значения интерфейса.
RADIUS_WINDOW = 12
RADIUS_ROW = 8


def palette_css(palette):
    """CSS для одного набора цветов. Пустая палитра (тема System) — ''."""
    if not palette:
        return ""
    rules = [
        # Фон окна и редактора.
        (".app-window {{ background-color: {bg}; color: {fg}; }}", ("bg", "fg")),
        (".app-window .app-editor, .app-editor {{ background-color: {bg}; color: {fg}; }}",
         ("bg", "fg")),
        (".app-editor textview, .app-window textview, textview.app-reference, "
         "textview.app-mono {{ background-color: transparent; color: {fg}; }}", ("fg",)),
        ("textview text selection {{ background-color: {selection}; color: {selection_fg}; }}",
         ("selection", "selection_fg")),
        # Сайдбар: фон и разделители.
        # Цвет наследуется вглубь и НЕ перекрывает собственные правила
        # libadwaita (кнопки, выделение) — иначе подсветки теряют акцент.
        (".app-sidebar {{ color: {fg}; background-color: {sidebar_bg}; }}",
         ("sidebar_bg", "fg")),
        (".app-sidebar headerbar {{ background-color: {sidebar_bg}; color: {fg}; "
         "border-bottom: 1px solid {border}; }}", ("sidebar_bg", "fg", "border")),
        # Верхняя панель.
        ("headerbar {{ background-color: {sidebar_bg}; color: {fg}; "
         "border-bottom: 1px solid {border}; }}", ("sidebar_bg", "fg", "border")),
        # Строки списка заметок.
        (".app-sidebar row:selected, .app-sidebar row:selected .note-title, "
         ".app-sidebar row:selected .note-snippet {{ background-color: {accent}; color: {accent_fg}; }}",
         ("accent", "accent_fg")),
        (".app-sidebar row:selected button {{ background-color: transparent; color: {accent_fg}; }}",
         ("accent_fg",)),
        (".app-sidebar row:hover:not(:selected) {{ background-color: {hover}; }}", ("hover",)),
        # Текст и служебные подписи.
        (".note-title {{ color: {fg}; }}", ("fg",)),
        (".note-snippet {{ color: {dim_fg}; }}", ("dim_fg",)),
        # Справочные элементы диалогов (листы libadwaita) — на системной палитре.
        (".app-reference, .app-reference textview {{ background-color: {editor_bg}; color: {fg}; }}",
         ("editor_bg", "fg")),
        # Пустые состояния: фон под текстом страницы состояния.
        (".app-idle {{ background-color: {bg}; }}", ("bg",)),
    ]
    out = []
    for template, keys in rules:
        values = {key: palette[key] for key in keys if key in palette}
        if not values:
            continue
        out.append(template.format(**{k: v for k, v in values.items()}))
    return "\n".join(out) + "\n"


# Общие правила, не зависящие от темы: скругления, кнопки, анимации.
BASE_CSS = f"""
/* Скругления углов окна и кнопок — остальное делает libadwaita. */
/* Моноширинный шрифт для просмотра кода и текстовых файлов. */
.app-mono {{
    font-family: Monospace;
}}

.app-sidebar row {{
    padding: 4px 8px;
    border-radius: {RADIUS_ROW + 2}px;
}}
/* Список заметок: фон и выделение строк не должны «высовываться» за
   скругление при отступах контейнера (раньше в верхнем левом углу
   оставались острые «треугольники» фона). Строка выделения — это
   GtkListItemWidget с классом `row`, поэтому скругляем и его. */
.app-sidebar listview,
.app-sidebar listview > widget {{
    background-color: transparent;
}}
.app-sidebar row:selected {{
    border-radius: {RADIUS_ROW + 2}px;
}}
.note-title {{
    font-weight: 600;
}}
.app-sidebar scrolledwindow {{
    background-color: transparent;
}}
.app-editor scrolledwindow,
.app-editor scrolledwindow > viewport,
.app-editor textview,
.app-editor textview > text,
.app-window .app-editor scrolledwindow,
.app-window .app-editor textview,
.app-idle {{
    background-color: transparent;
    background-image: none;
}}

/* Диалог переименования: собственная геометрия кнопок, подсветка
   при наведении анимируется 0.75 с; размеры не меняются. Кнопки крупнее
   (36 px высотой, ширина задаётся в info.DIALOG_BUTTON_WIDTH) — как в
   libadwaita, с запасом по горизонтали. */
headerbar button.dialog-fixed {{
    border-radius: 999px;
    padding: 6px 16px;
    margin: 0 4px;
    font-size: 0.95em;
    font-weight: 600;
    min-height: 24px;
    min-width: 72px;
}}
headerbar button.dialog-animated {{
    transition: color 750ms ease,
                background-color 750ms ease,
                background-image 750ms ease,
                box-shadow 750ms ease;
}}
headerbar button.dialog-animated:hover {{
    background-image: image(alpha(currentColor, 0.12));
}}
headerbar button.dialog-save-button.dialog-animated:hover {{
    background-image: none;
    background-color: var(--accent-bg-color);
    box-shadow: inset 0 0 0 999px alpha(currentColor, 0.14);
}}
.dialog-content {{
    background-color: transparent;
}}
/* «Сведения»: кнопка копирования имени/пути — icon-кнопка 34×34 с обычным
   hover; без дополнительных отступов, чтобы не раздувать строку. */
button.info-copy-button {{
    min-width: 34px;
    min-height: 34px;
    padding: 0;
}}
.dialog-caption {{
    font-weight: 600;
}}
entry.dialog-entry {{
    min-height: 40px;
    border-radius: 9px;
    font-size: 1.05em;
}}

button:not(.flat):not(.image-button):not(.image-text-button):not(.pill) {{
    border-radius: {RADIUS_ROW}px;
}}
/* Полоса под главной шапкой: тонкая (1 px) чёрная, статичная — не зависит
   от темы и от сворачивания сайдбара (пожелание пользователя). Только у
   главной шапки (класс app-main-header); шапки сайдбара/настроек/диалогов
   не затрагиваются. Линия рисуется inset-тенью у нижнего края, а не
   border-bottom: не добавляет высоты шапке (normal=46 остаётся 46, как и
   ожидается для toolbar_size) и перекрывает цветную границу палитры
   (у палитры «headerbar border-bottom: 1px solid border» — то же место). */
headerbar.app-main-header {{
    border-bottom: none;
    box-shadow: inset 0 -1px 0 #000000;
}}

/* Скруглённые углы окна: фон везде повторяет радиус окна, иначе
   тень окна просвечивает квадратными углами. */
window.csd {{
    border-radius: {RADIUS_WINDOW}px;
}}
window.csd .background,
window.csd > toolbarview,
window.csd > toolbarview > .top-bar {{
    border-radius: {RADIUS_WINDOW}px;
}}
window.csd > toolbarview > .top-bar,
window.csd > toolbarview > .top-bar > windowhandle > box > headerbar {{
    border-bottom-left-radius: 0;
    border-bottom-right-radius: 0;
}}
window.csd > .titlebar,
window.csd > toolbarview > .top-bar > windowhandle > box > headerbar {{
    border-top-left-radius: {RADIUS_WINDOW}px;
    border-top-right-radius: {RADIUS_WINDOW}px;
}}
window.prefs-window {{
    border-radius: {RADIUS_WINDOW}px;
}}

/* Развёрнутое окно: без скруглений, оно касается краёв экрана. */
window.csd.maximized,
window.csd.maximized .background,
window.csd.maximized > toolbarview,
window.csd.maximized > toolbarview > .top-bar,
window.csd.maximized > toolbarview > .top-bar > windowhandle > box > headerbar {{
    border-radius: 0;
}}

/* Прилипшее (tiled) окно: скругления только на свободных углах. */
window.csd.tiled,
window.csd.tiled .background,
window.csd.tiled > toolbarview,
window.csd.tiled > toolbarview > .top-bar {{
    border-radius: {RADIUS_WINDOW}px;
}}
window.csd.tiled > toolbarview > .top-bar,
window.csd.tiled > toolbarview > .top-bar > windowhandle > box > headerbar {{
    border-bottom-left-radius: 0;
    border-bottom-right-radius: 0;
}}
window.csd.tiled > .titlebar,
window.csd.tiled > toolbarview > .top-bar > windowhandle > box > headerbar {{
    border-top-left-radius: {RADIUS_WINDOW}px;
    border-top-right-radius: {RADIUS_WINDOW}px;
}}

/* Лист Adw.Dialog («Сведения», «Переименовать», просмотрщик): libadwaita
   даёт floating-sheet > sheet radius 15px, но наше правило для
   window.csd .background (радиус 12px) перебивало его по специфичности:
   dialog-host встроен в главное окно, и лист получал «оконный» радиус.
   Явно задаём радиус листа с весом не меньше (0,2,1) и позже. */
window.csd floating-sheet > sheet,
window.csd floating-sheet > sheet.background,
floating-sheet > sheet.background {{
    border-radius: 16px;
}}
window.csd.maximized floating-sheet > sheet,
window.csd.tiled floating-sheet > sheet {{
    border-radius: 16px;
}}

/* Плавающая кнопка выхода из полноэкранного режима (видна только в
   fullscreen при скрытой верхней панели). */
button.fullscreen-exit {{
    border-radius: 999px;
    min-width: 34px;
    min-height: 34px;
    padding: 0;
    background-color: alpha(#000000, 0.45);
    color: #ffffff;
}}
button.fullscreen-exit:hover {{
    background-color: alpha(#000000, 0.65);
}}

/* Полноэкранный режим: без углов, иначе в них виден рабочий стол. */
window.is-fullscreen,
window.is-fullscreen .background,
window.is-fullscreen > toolbarview,
window.is-fullscreen > toolbarview > .top-bar,
window.is-fullscreen.tiled > toolbarview > .top-bar,
window.is-fullscreen.tiled > toolbarview > .top-bar > windowhandle > box > headerbar,
window.is-fullscreen.maximized > toolbarview > .top-bar,
window.is-fullscreen.maximized > toolbarview > .top-bar > windowhandle > box > headerbar,
window.is-fullscreen > toolbarview > .top-bar > windowhandle > box > headerbar {{
    border-radius: 0;
}}
"""


def _escape_css_string(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def font_css(family, size):
    """Шрифт заметки. Размер в pt (как в настройке «13»); без единицы GTK
    считает его в px и даёт другой масштаб."""
    return (
        'textview { font-family: "%s"; font-size: %dpt; }\n'
        % (_escape_css_string(family), int(size))
    )


def toolbar_css(size):
    """Толщина верхней панели: штатные размеры кнопок и шапки.

    Единственное место, где задаются размеры шапки: их задаёт CSS-провайдер
    (в C — те же правила строкой через GString, без set_size_request).
    Правила привязаны к главной шапке (класс app-main-header), поэтому
    «Размер панели» не меняет шапку сайдбара/настроек/диалогов.
    """
    spec = TOOLBAR_SIZES.get(size)
    if spec is None:
        return ""
    height = spec["height"]
    button = spec["button"]
    wc_pad = spec["wc_pad"]
    # Только главная шапка (класс app-main-header): размер панели — это
    # панель инструментов главного окна; шапка сайдбара («Мои заметки»),
    # настройки и диалоги свой размер не меняют.
    hb = "toolbarview > .top-bar headerbar.app-main-header"
    btn_pad = f" padding: 2px {spec['btn_pad']}px;"
    return (
        f"{hb} {{ min-height: {height}px; }}\n"
        f"{hb} > windowhandle > box {{ padding-top: 0; padding-bottom: 0; }}\n"
        f"{hb} button {{ min-height: {button}px; min-width: {button}px;{btn_pad} }}\n"
        f"{hb} windowcontrols > button {{ min-height: {button}px; padding: {wc_pad}px; }}\n"
        f"{hb} windowcontrols > button > image {{ padding: {wc_pad}px; }}\n"
    )


class ThemeManager:
    """Применяет цветовую схему, CSS темы и шрифт одним провайдером.

    Дисплей общий на всё приложение, поэтому менеджер один: в C это тоже
    статическая функция, а не объект на каждое окно.
    """

    def __init__(self):
        self.style = Adw.StyleManager.get_default()
        self.provider = None
        self.fallback_provider = None
        self._signature = None

    def apply(self, theme_id, font_family="Sans", font_size=13, toolbar_size="normal"):
        display = Gdk.Display.get_default()
        if display is None:
            return
        signature = (theme_id, font_family, font_size, toolbar_size)
        theme = get_theme(theme_id)
        # Схему ставим всегда: после этого смены темы libadwaita разошлёт
        # notify::dark, и элементы, раскрашенные штатными стилями, обновятся.
        self.style.set_color_scheme(theme["scheme"])
        if signature == self._signature and self.provider is not None:
            return
        self._signature = signature
        css = (
            BASE_CSS
            + palette_css(theme["palette"])
            + font_css(font_family, font_size)
            + toolbar_css(toolbar_size)
        )
        if self.provider is None:
            self.provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                display,
                self.provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            # Часть правил опирается на системные цвета libadwaita
            # (var(--accent-bg-color)). Запасной провайдер пригодится, если
            # весь блок темы окажется нерабочим: тогда палитра ставится
            # отдельно от общих правил.
            self.fallback_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                display,
                self.fallback_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
            )
        try:
            self.provider.load_from_string(css)
            self.fallback_provider.load_from_string("")
        except GLib.Error:
            self.provider.load_from_string(
                BASE_CSS + font_css(font_family, font_size) + toolbar_css(toolbar_size)
            )
            self.fallback_provider.load_from_string(palette_css(theme["palette"]))


# --------------------------------------------------------------------------
# Цвет подсветки текущей строки для Gtk.TextTag (Gdk.RGBA, а не строка CSS).
# При смене темы берётся заново: apply_line_tag_color() перечитывает его по
# palette["line_hl"] текущей темы.
# --------------------------------------------------------------------------
def line_highlight_rgba(theme_id):
    """Цвет подсветки текущей строки из палитры темы.

    У темы System (и у неизвестной) палитры нет — вместо прозрачного
    «невидимого» цвета берём нейтральный полупрозрачный серый, который
    читается и на светлом, и на тёмном фоне.
    """
    rgba = Gdk.RGBA()
    value = get_theme(theme_id)["palette"].get("line_hl")
    rgba.parse(value or LINE_HIGHLIGHT_FALLBACK)
    return rgba
