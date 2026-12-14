#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Graphiten — редактор заметок для GNOME (GTK4 + Libadwaita).

Заметки хранятся в ~/.local/share/mogged_notes/ (*.md, *.txt).
Настройки — в ~/.config/mogged_notes/settings.json.
Темы — в themes.py, настройки — в settings.py.
"""

import os
import re
import shutil
import sys
import time

from functools import partial

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango, PangoCairo

import info
import installer
from settings import (
    ANIMATION_MAX,
    ANIMATION_MIN,
    DEFAULTS,
    FONT_MAX,
    FONT_MIN,
    SETTING_DETACH_SETTINGS_WINDOW,
    SETTING_EDITOR_MARGINS,
    SETTING_EDITOR_WIDTH,
    SETTING_FONT_FAMILY,
    SETTING_FONT_SIZE,
    SETTING_HIGHLIGHT_CURRENT_LINE,
    SETTING_SIDEBAR_ANIMATION_DURATION,
    SETTING_SIDEBAR_COLLAPSED,
    SETTING_SIDEBAR_POSITION,
    SETTING_SIDEBAR_WIDTH,
    SETTING_SHOW_TOOLBAR,
    SETTING_THEME,
    SETTING_TOOLBAR_SIZE,
    Settings,
    choices_for,
    field_name,
    list_fonts,
    spec_for,
)
from themes import ThemeManager, line_highlight_rgba


# CSS-классы интерфейса. В C — #define или enum; CSS в themes.py ссылается
# ровно на эти имена.
APP_CLASS_WINDOW = "app-window"
APP_CLASS_SIDEBAR = "app-sidebar"
APP_CLASS_EDITOR = "app-editor"
APP_CLASS_IDLE = "app-idle"
APP_CLASS_FULLSCREEN = "is-fullscreen"
# Плавающая кнопка выхода из полноэкранного режима (при скрытой панели).
APP_CLASS_FULLSCREEN_EXIT = "fullscreen-exit"
# Иконки кнопки полноэкранного режима (единый источник для главного окна и
# настроек; в C — две строковые константы).
ICON_FULLSCREEN = "view-fullscreen-symbolic"
ICON_FULLSCREEN_RESTORE = "view-restore-symbolic"
APP_CLASS_PREFS_WINDOW = "prefs-window"
APP_CLASS_REFERENCE = "app-reference"
APP_CLASS_MONO = "app-mono"
# Классы диалога переименования (стили — в BASE_CSS, themes.py).
APP_CLASS_DIALOG_CONTENT = "dialog-content"
APP_CLASS_DIALOG_ENTRY = "dialog-entry"
APP_CLASS_DIALOG_FIXED = "dialog-fixed"
APP_CLASS_DIALOG_ANIMATED = "dialog-animated"
APP_CLASS_DIALOG_SAVE = "dialog-save-button"
# Главная шапка окна (под ней — статичная чёрная линия 1 px, только у неё).
APP_CLASS_MAIN_HEADER = "app-main-header"
# Кнопка «Копировать имя файла» в «Сведениях» (крупная icon-кнопка).
APP_CLASS_INFO_COPY = "info-copy-button"

SIDEBAR_TITLE = "Мои заметки"

# Кнопки диалога переименования: геометрия — константы info.DIALOG_BUTTON_*
# (в main.py своих дублей нет: в едином файле они бы столкнулись с info).

# Доля ширины редактора, занятая текстом (ключи совпадают с вариантами
# поля editor_width в settings.CHOICES; для C это enum + таблица долей).
EDITOR_WIDTH_FRACTIONS = {"narrow": 0.5, "medium": 0.7, "wide": 1.0}


def editor_column_margins(width, preset, margins):
    """Поля слева/справа для колонки текста.

    Ширина 0 означает «неизвестно»: в этом случае полей не ставим, чтобы
    раскладка не получила ложный огромный отступ до первого выделения.

    В C — ровно та же арифметика; единый вход для пресета ширины и отступов.
    """
    if width <= 0:
        return 0
    fraction = EDITOR_WIDTH_FRACTIONS.get(preset, 1.0)
    filler = info.EDITOR_MARGIN_INNER if margins else 0
    span = max(0, width - 2 * filler)
    return max(0, int(round((1.0 - fraction) / 2.0 * span)))


# Встроенный просмотрщик: расширения, которые открываем сами, и те,
# которым нужен моноширинный шрифт.
TEXT_VIEWER_EXTS = (
    ".md", ".txt", ".sh", ".py", ".js", ".ts", ".rs", ".c", ".cpp", ".h",
    ".hpp", ".json", ".xml", ".html", ".css", ".toml", ".yaml", ".yml",
)
MONOSPACE_EXTS = (
    ".sh", ".py", ".js", ".ts", ".rs", ".c", ".cpp", ".h", ".hpp",
    ".json", ".toml", ".yaml", ".yml",
)


def _ellipsize(line, limit):
    """Обрезать строку по границе слова и поставить многоточие."""
    if len(line) <= limit:
        return line
    cut = line[: limit - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + "…"


def derive_title(text: str) -> str:
    """Заголовок заметки: первая непустая строка (без маркера «#»),
    не длиннее MAX_TITLE символов."""
    for line in text.splitlines():
        line = line.strip()
        if line:
            line = re.sub(r"^#{1,6}\s*", "", line).strip()
            return _ellipsize(line, info.MAX_TITLE) or "Без названия"
    return "Без названия"


def derive_snippet(text: str) -> str:
    """Превью: вторая непустая строка, не длиннее MAX_SNIPPET символов."""
    seen = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        seen += 1
        if seen >= 2:
            return _ellipsize(line, info.MAX_SNIPPET)
    return ""


class Note(GObject.Object):
    __gtype_name__ = "MoggedNote"

    filename = GObject.Property(type=str, default="")
    title = GObject.Property(type=str, default="Без названия")
    snippet = GObject.Property(type=str, default="")
    modified = GObject.Property(type=bool, default=False)
    # Текст — тоже свойство: в C это поле структуры, и всё, что его меняет,
    # обязано пересчитывать заголовок и превью.
    text = GObject.Property(type=str, default="")

    def __init__(self, filename="", text=""):
        super().__init__()
        self.filename = filename
        self.text = text
        self.title = derive_title(text)
        self.snippet = derive_snippet(text)


class EditorPane(Gtk.Box):
    """Панель редактора: сообщает актуальную ширину для ширины колонки текста.

    В GTK 4 у Gtk.Widget нет свойства `width` (`notify::width` не срабатывает),
    а сигнал `size-allocate` удалён; подменить `do_size_allocate` у Gtk.Box
    тоже нельзя — раскладкой владеет Gtk.LayoutManager. Поэтому ширину берём
    у горизонтальной прокрутки редактора: её `page-size` — это ширина
    видимой области, и она меняется ровно при каждой раскладке (старт,
    сайдбар, ресайз окна). `track_scrolled()` вешает обработчик на
    adjustment (в C — тот же g_signal_connect на GtkAdjustment::notify).
    """

    def __init__(self, on_width=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._on_width = on_width
        self._adjusting = False
        self._last_width = -1

    def track_scrolled(self, scrolled):
        """Следить за шириной области редактора через её hadjustment."""
        if self._on_width is not None and scrolled is not None:
            scrolled.get_hadjustment().connect(
                "notify::page-size", self._page_size_changed
            )

    def _page_size_changed(self, adjustment, _pspec):
        width = int(round(adjustment.get_page_size()))
        if self._adjusting or width == self._last_width or width <= 0:
            return
        self._last_width = width
        self._adjusting = True
        try:
            self._on_width(width)
        finally:
            self._adjusting = False


class SidebarSplit:
    """Обёртка над `Adw.NavigationSplitView` (сайдбар + редактор) с анимацией.

    Раскладку, сторону и обрезку держит `Adw.NavigationSplitView` — он же
    клампит ширину панели по её `measure().minimum` (каталог заметок ~160 px),
    поэтому «просто анимировать `max_sidebar_width` до нуля» нельзя: панель
    останавливается на этом минимуме. Решение — «клип-окно»:

    * содержимое панели (`Gtk.ToolbarView` со списком) имеет ФИКСИРОВАННУЮ
      ширину `_full_width` (настройка `sidebar_width`, но не шире окна минус
      минимальная ширина редактора) и не перестраивается во время анимации —
      строки списка не «ездят» и не пересчитывают ellipsize;
    * `Gtk.ScrolledWindow` с `hscroll_policy=EXTERNAL` (его
      `measure().minimum` по горизонтали = 0 — штатное свойство GtkScrolledWindow
      для внешнего скролла) служит окном: `max_sidebar_width` = текущая
      видимая ширина панели и может идти от `_full_width` до 0;
    * редактор при этом занимает всё оставшееся место: его ширина растёт
      синхронно с уменьшением панели.

    Что видит пользователь на каждом кадре: левая панель сужается от своего
    правого края к левому (содержимое обрезается по правому краю, а не
    перекладывается), редактор одновременно расширяется; разворот — зеркально.
    При правом сайдбаре (`sidebar_position=right`) окно панели сужается к
    правому краю, содержимое прижато к правому краю окна и обрезается слева.

    Анимация — ОДНА величина `width` (px): `from` → `to` по smoothstep.
    При частых переключениях старт берётся от фактической текущей ширины
    панели (`_anim_current`), поэтому анимация продолжается/реверсится с
    текущего кадра, без скачка к 0 или полной ширине.

    Свёрнутое состояние = `max_sidebar_width = 0` (редактор на всю ширину;
    `collapsed` не используется — `Adw.NavigationSplitView` при его установке
    пересобирает дерево в NavigationView, а нашей шапке он не нужен).
    Драйвер кадров: периодический таймер `g_timeout_add(ANIM_FRAME_MS, step)`
    (основной — работает и в средах без кадрового клока), а
    `gtk_widget_add_tick_callback()` — ускоритель (синхрон с vblank в обычном
    окне; повтор кадра безопасен, ширина считается по monotonic-времени).
    В C: структура `GraphitenSidebar` с полями `anim_from`, `anim_to`,
    `anim_start_us`, `anim_source` (id таймера), `want_revealed`,
    `full_width`, `tick_handle`, `tick_frames`.
    """

    def __init__(self, animation_duration=300):
        self.widget = Adw.NavigationSplitView()
        self._sidebar_page = None
        self._content_page = None
        # Видимое «окно» панели (ScrolledWindow) и её содержимое фиксированной
        # ширины; создаются в set_sidebar_widget().
        self._clip = None
        self._content = None
        self._sidebar_width = info.SIDEBAR_WIDTH_DEFAULT
        self._full_width = float(info.SIDEBAR_WIDTH_DEFAULT)
        self._window_width = 0
        self._position = "left"
        # Длительность задаётся в настройках (по умолчанию 300 мс);
        # анимация в ANIM_DURATION_FACTOR раза длиннее — «мягче».
        self._duration = (
            max(0, int(animation_duration)) * info.ANIM_DURATION_FACTOR
        )
        self._animating = False
        self._anim_source = 0
        # Драйверы кадров: периодический таймер (`_timer_source`, он же
        # публичный `_anim_source`) и тик-колбэк кадрового клока
        # (`_tick_handle`); см. `_start_animation`. `_tick_frames` — сколько
        # тиков пришло (0 в broadway/headless — диагностика/тесты).
        self._tick_handle = 0
        self._timer_source = 0
        self._tick_frames = 0
        # Целевое состояние: True — развёрнут. Единое поле-намерение:
        # get_reveal() во время анимации отвечает целью.
        self._want_revealed = True
        # Состояние анимации (в C — struct SidebarAnim): откуда/куда (px),
        # момент старта (мкс монотонного времени), текущая показанная ширина.
        self._anim_from = 0.0
        self._anim_to = 0.0
        self._anim_t0 = 0
        # Показанная ширина стартует с 0, а не с SIDEBAR_WIDTH_DEFAULT:
        # фактической ширины панели до первого _apply_state ещё нет, и
        # «уже полная» пропустила бы стартовый проход (панель оставалась бы
        # на ширине по умолчанию). После первого _apply_state — факт.
        self._anim_current = 0.0

    # --------------------------------------------------------------- состав

    def set_sidebar_widget(self, widget):
        # Клип-окно: ScrolledWindow с measure().minimum = 0 по горизонтали
        # (hscroll_policy=EXTERNAL — «скролл контролирует внешний виджет»,
        # прокрутки нет: set_policy(NEVER, NEVER)); внутри — содержимое
        # панели фиксированной ширины _full_width.
        clip = Gtk.ScrolledWindow()
        clip.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
        clip.set_propagate_natural_width(False)
        clip.set_child(widget)
        widget.set_halign(Gtk.Align.START)
        widget.set_size_request(int(self._sidebar_width), -1)
        self._clip = clip
        self._content = widget
        self._sidebar_page = Adw.NavigationPage(child=clip, title="Заметки")
        self.widget.props.sidebar = self._sidebar_page
        self._apply_state(animate=False)

    def set_content_widget(self, widget):
        self._content_page = Adw.NavigationPage(child=widget, title="Редактор")
        self.widget.props.content = self._content_page
        self._apply_state(animate=False)

    # ------------------------------------------------------------ настройки

    def set_sidebar_position(self, position):
        self._position = "right" if position == "right" else "left"
        right = self._position == "right"
        self.widget.props.sidebar_position = (
            Gtk.PackType.END if right else Gtk.PackType.START
        )
        if self._content is not None:
            self._content.set_halign(Gtk.Align.END if right else Gtk.Align.START)

    def editor_width_for(self, window_width, sidebar_width, collapsed):
        """Ширина редактора при заданной ширине окна (для колонки текста)."""
        if collapsed:
            return max(0, window_width)
        return max(0, window_width - sidebar_width)

    def actual_editor_width(self):
        """Фактическая ширина редактора сейчас (с учётом узкого окна)."""
        widget = self._content_page.get_child() if self._content_page else None
        if widget is not None and widget.get_width() > 0 and widget.get_mapped():
            return widget.get_width()
        return 0

    def set_sidebar_width(self, width):
        self._sidebar_width = max(0, int(width))
        self._apply_state(animate=False)

    def full_width(self):
        """Полная (развёрнутая) ширина панели для текущего окна.

        Единая формула и для содержимого панели, и для анимации:
        `min(настройка sidebar_width, ширина окна - EDITOR_MIN_WIDTH)`.
        Ширина окна — ФАКТИЧЕСКАЯ (размер split view), а не свойство
        `default-width`: при ресайзе/тайле окна меняется allocation, а
        `default-width` может остаться прежним (и notify::default-width
        тогда не приходит).
        """
        width = self.widget.get_width()
        if width <= 0:
            width = self._window_width
        if width <= 0:
            return float(self._sidebar_width)
        return float(
            max(0, min(self._sidebar_width, width - info.EDITOR_MIN_WIDTH))
        )

    def set_window_width(self, width):
        """Окно изменило ширину (ресайз) — пересчитать полную ширину панели."""
        width = max(0, int(width))
        if width == self._window_width:
            return
        self._window_width = width
        if not self._animating:
            self._apply_state(animate=False)

    # ---------------------------------------------------------- сворачивание

    def set_reveal(self, revealed, animate=True):
        """Развернуть (`True`) или свернуть (`False`) сайдбар.

        Мгновенно при `animate=False` или нулевой длительности; иначе —
        анимация от текущей видимой ширины панели к целевой (`_full_width`
        или 0). При переключении в полёте новая анимация стартует с
        фактической текущей ширины (`_anim_current`), поэтому панель не
        прыгает к краю и не мигает.
        """
        if self._sidebar_page is None:
            return
        revealed = bool(revealed)
        if not animate or self._duration <= 0:
            self._want_revealed = revealed
            self._stop_animation()
            self._apply_state(animate=False)
            return
        current = self.get_reveal()
        if self._animating and current == revealed:
            # Уже летим в эту сторону — только фиксируем намерение.
            return
        if not self._animating and current == revealed:
            # Уже в нужном состоянии (например, повторный apply при старте).
            self._want_revealed = revealed
            return
        self._want_revealed = revealed
        target = self._full_width_value() if revealed else 0.0
        # Стартуем с ФАКТИЧЕСКОЙ ширины, а не с прошлой цели: при реверсе
        # в полёте панель продолжает движение с текущего кадра.
        start = self._current_display_width()
        if abs(target - start) < 0.5:
            self._stop_animation()
            self._apply_state(animate=False)
            return
        self._start_animation(start, target)

    def get_reveal(self):
        """Виден ли сайдбар: True — панель развёрнута (или разворачивается).

        Намерение (`_want_revealed`) — единственный источник и покоя, и
        полёта; во время анимации отвечает целью (как и в покое).
        """
        if self._sidebar_page is None:
            return False
        return self._want_revealed

    def set_reveal_duration(self, duration):
        self._duration = (
            max(0, int(duration)) * info.ANIM_DURATION_FACTOR
        )

    # ------------------------------------------------------- анимация

    def _full_width_value(self):
        self._full_width = self.full_width()
        return self._full_width

    def _current_display_width(self):
        """Фактическая (видимая) ширина панели — окно показывает её в
        `max_sidebar_width`; во время анимации значение отслеживаем сами."""
        if self._animating:
            return self._anim_current
        clip = self._clip
        if clip is not None and clip.get_width() > 0:
            return float(clip.get_width())
        return max(0.0, float(self.widget.props.max_sidebar_width))

    def _apply_state(self, animate=False):
        """Применить ширину/сторону/содержимое к текущему состоянию панели.

        Если в этот момент идёт анимация (например, поменяли «Ширину
        сайдбара»/раскладку в полёте), она перезапускается от ТЕКУЩЕЙ ширины
        к новой цели: иначе таймер довёл бы панель до старого `_anim_to`
        (cur=315 при full_width=200).
        """
        self.widget.props.min_sidebar_width = 0
        self.widget.props.sidebar_width_fraction = 1.0
        full = self._full_width_value()
        if self._content is not None and self._content.get_width() != int(full):
            # Содержимое панели всегда полной ширины — оно не перестраивается
            # при сужении/расширении панели (окно просто обрезает его).
            self._content.set_size_request(int(full), -1)
        visible = full if self._want_revealed else 0.0
        if self._animating:
            if not animate:
                # Цель изменилась (ширина/окно/состояние): перецеливаем
                # текущую анимацию от фактической ширины.
                start = self._current_display_width()
                if abs(visible - start) < 0.5:
                    self._stop_animation()
                    self._set_final_width(visible)
                else:
                    self._start_animation(start, visible)
                return
            # animate=True (внутренний путь set_reveal): просто применить.
        self._set_display_width(visible)

    def _set_display_width(self, width):
        """Показать панель шириной `width` (px) — окно `_clip` + редактор.

        Если ширина не изменилась (с точностью до 0.01 px) — свойство не
        трогаем: повторный кадр/тик с той же шириной не должен стоить
        перераскладки. Финальный кадр идёт через `_set_final_width`: там
        значение пишется ВСЕГДА (при недобранных 0.006 px до цели early-return
        оставлял `max_sidebar_width = 0.0067…`, и окно показывало clip = 1 px
        вместо точно 0 — 5 из 30 прогонов сворачивания). Раскладка
        запрашивается всегда: в headless/broadway ручной проход — единственный
        способ провести её до кадрового клока.
        """
        width = max(0.0, float(width))
        if abs(width - self._anim_current) >= 0.01:
            self._anim_current = width
            self.widget.props.max_sidebar_width = self._anim_current
        self._relayout_now()

    def _set_final_width(self, width):
        """Финальный кадр: записать целевую ширину без early-return.

        `_set_display_width` пропускает повтор той же ширины (<0.01 px) —
        для финала это недопустимо: панель должна встать ровно в 0 или в
        полную ширину (округление Adw оставляло «1 px»). В C — тот же
        `graphiten_sidebar_set_width(sidebar, width)` с `force = TRUE` либо
        прямое присваивание поля перед allocate.
        """
        self._anim_current = max(0.0, float(width))
        self.widget.props.max_sidebar_width = self._anim_current
        self._relayout_now()

    def _relayout_now(self):
        """Принудительный layout-проход после смены `max_sidebar_width`.

        В обычном окне GTK переаллоцирует на ближайшем кадре (frame clock
        под тик-колбэком). В headless/broadway кадрового клока нет — кадры
        приходят от таймера, и без явного прохода панель остаётся прежней
        ширины до следующего внешнего события, анимация «стоит» до конца
        (тик-колбэк там не вызывается вовсе, а кадровый клок не просит
        перерисовки). Поэтому проход делается ВСЕГДА: в обычном окне он лишь
        добавляет аллокацию на том же кадре (дешевле, чем пропущенный кадр);
        в broadway — единственный способ провести раскладку до кадра. Размеры
        берутся у родителя (те же, что и при обычной переаллокации). В C —
        тот же `gtk_widget_allocate()` после `gtk_widget_queue_resize()`.
        """
        if self.widget.get_root() is None or self.widget.get_width() <= 0:
            return
        self.widget.queue_resize()
        self.widget.allocate(
            self.widget.get_width(), self.widget.get_height(), -1, None
        )

    def _start_animation(self, from_width, to_width):
        self._stop_animation()
        self._animating = True
        self._anim_from = float(from_width)
        self._anim_to = float(to_width)
        self._anim_current = float(from_width)
        self._anim_t0 = GLib.get_monotonic_time()
        self._tick_frames = 0
        self._set_display_width(self._anim_from)
        # Драйвер кадров — один периодический таймер (ANIM_FRAME_MS = 16 мс,
        # 60 Гц): он работает ВСЕГДА и гарантирует кадры в любой среде
        # (broadway/headless — тоже). Публичный `_anim_source` — его id
        # (тесты проверяют «анимация идёт ⇒ источник не 0» и снимают его).
        self._timer_source = GLib.timeout_add(
            info.ANIM_FRAME_MS, self._anim_step
        )
        self._anim_source = self._timer_source
        # Сверху — эталонный GTK4-драйвер: тик-колбэк кадрового клока
        # (в C — gtk_widget_add_tick_callback) для обычного окна. Он
        # безвредно сосуществует с таймером: `_anim_frame` считает ширину от
        # `GLib.get_monotonic_time`, а `_set_display_width` — no-op при той же
        # ширине (0.01 px), поэтому «двойной» кадр в одном vblank ничего не
        # ломает и не дублирует раскладку. В broadway тик не приходит вовсе —
        # тогда работает только таймер.
        self._tick_handle = self.widget.add_tick_callback(self._anim_tick)

    @staticmethod
    def _ease(x):
        """Smoothstep: плавные начало и конец."""
        return x * x * (3.0 - 2.0 * x)

    def _anim_tick(self, widget, frame_clock):
        """Кадр анимации от тик-колбэка (Gtk.Widget::add_tick_callback).

        В C: `gboolean anim_tick(GtkWidget *, GdkFrameClock *, gpointer)`,
        возврат `FALSE` снимает колбэк. Это ускоритель для обычного окна
        (синхрон с vblank); таймер `_anim_step` при этом остаётся и даёт
        кадры там, где тик-колбэк не приходит (broadway). Двойной вызов
        безопасен: ширина считается от monotonic-времени, а повтор с той же
        шириной (`< 0.01 px`) ничего не трогает.
        """
        if not self._animating:
            return False
        self._tick_frames += 1
        self._anim_frame()
        return self._animating

    def _anim_frame(self):
        """Один кадр анимации: ширина по времени (monotonic) + smoothstep."""
        # Окно могло быть уничтожено без close-request: не трогаем мёртвые
        # виджеты (в C — проверка G_IS_OBJECT/dispose снимает источник).
        if self.widget is None or self.widget.get_root() is None:
            self._stop_animation()
            return False
        elapsed_ms = (GLib.get_monotonic_time() - self._anim_t0) / 1000.0
        u = min(1.0, max(0.0, elapsed_ms / max(1.0, float(self._duration))))
        if u >= 1.0:
            # Последний кадр — точная целевая ширина (0 или полная), пишется
            # без early-return (0.006 px до цели → clip 1).
            self._stop_animation()
            self._set_final_width(self._anim_to)
            # Финальный проход ещё раз: Adw.NavigationSplitView анимирует
            # смену sidebar_width_fraction/раскладки собственным тиком
            # AdwTimedAnimation, который в среде без кадрового клока может
            # «переотдать» последний промежуточный allocate уже после нашего
            # (у последнего кадра 0.0 → clip оставался 1 px). Повторный
            # проход на уже целевом значении гарантирует точное 0 / full.
            self._final_relayout()
            # Те же тики Adw могут прийти уже после ближайшего idle:
            # подстраховываемся отложенным проходом (одноразовый idle).
            GLib.idle_add(self._final_relayout_idle)
            return False
        width = self._anim_from + (self._anim_to - self._anim_from) * self._ease(u)
        self._set_display_width(width)
        return True

    def _final_relayout(self):
        """Выделить панели её текущую (целевую) ширину немедленно."""
        if self.widget is not None and self.widget.get_root() is not None \
                and self.widget.get_width() > 0:
            self.widget.queue_resize()
            self.widget.allocate(
                self.widget.get_width(), self.widget.get_height(), -1, None
            )

    def _final_relayout_idle(self):
        """Страховка от позднего тика AdwTimedAnimation после финального кадра.

        Свойство `max_sidebar_width` менялось каждый кадр; libadwaita на
        каждое изменение запускает собственную анимацию раскладки, и её
        последний тик может прийти уже после нашего финального allocate
        (наблюдалось: `clip=1` при `max=0`). Одноразовый idle-проход
        возвращает точную целевую ширину. В C — `g_idle_add`.
        """
        self._final_relayout()
        return GLib.SOURCE_REMOVE

    def _anim_step(self):
        """Кадр таймера (60 Гц; в C — g_timeout_add callback).

        Основной драйвер: работает и в обычном окне, и в broadway/headless
        (где тик-колбэк не приходит). Возвращает SOURCE_CONTINUE, пока идёт
        анимация, и SOURCE_REMOVE на последнем кадре.
        """
        if not self._animating:
            self._timer_source = 0
            return GLib.SOURCE_REMOVE
        if not self._anim_frame():
            self._timer_source = 0
            self._anim_source = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _stop_animation(self):
        if self._tick_handle:
            # В C — gtk_widget_remove_tick_callback; если виджет уже без корня
            # (окно уничтожено), тик-колбэк всё равно снят GTK при unrealize —
            # повторное снятие на живом виджете безопасно.
            if self.widget.get_root() is not None:
                self.widget.remove_tick_callback(self._tick_handle)
            self._tick_handle = 0
        if self._timer_source:
            GLib.source_remove(self._timer_source)
            self._timer_source = 0
        self._anim_source = 0
        self._animating = False

    def stop_animation(self):
        """Остановить анимацию (окно закрывается / destroy)."""
        self._stop_animation()

    # ---------------------------------------------------- совместимость API

    def invalidate_floor(self):
        """Пересчитать полную ширину (тема/шрифт/тулбар/сторона/окно)."""
        if self.widget.get_width() > 0:
            self._window_width = self.widget.get_width()
        self._apply_state(animate=False)


class NoteRow(Gtk.Box):
    """Строка списка заметок.

    Один класс на всю строку: на C он станет `GraphitenNoteRow` с полями
    (label, label, button, handlers[]) вместо `get_first_child()`-костылей
    и динамических атрибутов на GtkListItem.
    """

    def __init__(self, on_menu):
        """on_menu(button, note) — обработчик кнопки «⋯» (без capture заметки:
        строка переиспользуется для разных заметок)."""
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._on_menu = on_menu
        self.set_margin_top(6)
        self.set_margin_bottom(6)
        self.set_margin_start(8)
        self.set_margin_end(4)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        self.title_label = Gtk.Label(
            xalign=0,
            ellipsize=Pango.EllipsizeMode.END,
            max_width_chars=info.MAX_TITLE,
            css_classes=["note-title"],
        )
        self.snippet_label = Gtk.Label(
            xalign=0,
            ellipsize=Pango.EllipsizeMode.END,
            css_classes=["note-snippet", "dim-label"],
        )
        text_box.append(self.title_label)
        text_box.append(self.snippet_label)

        self.menu_button = Gtk.Button(
            icon_name="view-more-symbolic",
            tooltip_text="Действия с заметкой",
            valign=Gtk.Align.CENTER,
            css_classes=["flat"],
        )
        self.menu_button.connect("clicked", self._menu_clicked)

        self.append(text_box)
        self.append(self.menu_button)
        # NOTE: поле называем note, а не current — в C это обычное поле структуры.
        self.note = None
        self._handlers = []

    def _menu_clicked(self, button):
        note = self.note
        if note is not None:
            self._on_menu(button, note)

    def bind(self, note):
        self.unbind()
        self.note = note
        self._sync_title()
        self._sync_snippet()
        self._handlers = [
            note.connect("notify::title", self._on_title),
            note.connect("notify::snippet", self._on_snippet),
        ]

    def unbind(self):
        if self.note is not None:
            for handler_id in self._handlers:
                try:
                    self.note.disconnect(handler_id)
                except (ValueError, ImportError):
                    # ValueError — обработчик уже отключён; ImportError —
                    # teardown интерпретатора (PyGObject отказывает в импорте
                    # внутри disconnect). В обоих случаях заметка уходит
                    # вместе с приложением.
                    pass
        self._handlers = []
        self.note = None

    def _on_title(self, note, _pspec):
        self._sync_title()

    def _on_snippet(self, note, _pspec):
        self._sync_snippet()

    def _sync_title(self):
        if self.note is not None:
            self.title_label.set_text(self.note.title)

    def _sync_snippet(self):
        if self.note is None:
            return
        self.snippet_label.set_text(self.note.snippet)
        self.snippet_label.set_visible(bool(self.note.snippet))


class NotesApplication(Adw.Application):
    def __init__(self):
        # Запуск как отдельного файла / скрипта всегда открывает собственное окно:
        # без NON_UNIQUE второй запуск при живом первом экземпляре становился
        # «remote» и молча завершался с кодом 0, не показывая окна.
        unique = os.environ.get("GRAPHITEN_UNIQUE", "1") == "1"
        flags = (
            Gio.ApplicationFlags.DEFAULT_FLAGS
            if unique
            else Gio.ApplicationFlags.NON_UNIQUE
        )
        # Запуск `graphiten file.md` (и `Exec=graphiten %U` в ярлыке)
        # открывает файл в просмотрщике: Gio передаёт файлы в do_open()
        # (локальный запуск) или сигналом `open` (повторный запуск).
        flags |= Gio.ApplicationFlags.HANDLES_OPEN
        super().__init__(application_id=info.APP_ID, flags=flags)
        self.settings = Settings()
        self.themes = ThemeManager()

        self.window = None
        self.prefs_window = None
        self.prefs_fullscreen_button = None
        self.notes = Gio.ListStore.new(Note)
        self.current = None
        self.loading = False
        self.last_edit = time.monotonic()
        # Заметки, которые не удалось прочитать как UTF-8 (показаны с
        # заменой U+FFFD): показываем предупреждение после появления окна.
        self._load_warnings = []
        # Ошибка чтения папки заметок при старте (None — всё ок).
        self._load_error = None

        self.buffer = None
        self.text_view = None
        self.editor_box = None
        self.status_label = None
        self.stack = None
        self.selection = None
        self.sidebar_stack = None
        self.sidebar_toolbar = None
        self.content_area = None
        self.sidebar_paned = None
        self.header = None
        self.delete_button = None
        self.fullscreen_button = None
        self.fullscreen_exit_button = None
        self.title_label = None
        self.collapse_button = None
        self.toast_overlay = None
        self.font_dropdown = None
        self.font_list = []
        self.install_switch = None
        self._install_guard = False

        self.note_menu = None
        self._menu_note = None
        # Открытые диалоги заметки: переименование и «Сведения».
        self.rename_dialog = None
        self.info_dialog = None

        # Запуск с файлами (`graphiten file.md`): при активации не открываем
        # последнюю заметку и не показываем главное окно — open() приходит
        # отдельно и показывает просмотрщик.
        self._opened_from_cli = False
        # Подготовка к выходу (сохранение, настройки). Повторная активация
        # во время неё, как и мигание окна в панели, не должна отменять выход.
        self._shutting_down = False
        # Пользователь согласился закрыть окно без сохранения (ошибка записи).
        self._force_close = False
        # Открытый диалог «Не удалось сохранить» (защита от дублей).
        self._save_error_dialog = None
        # Программная смена выделения (delete/switch): не реагировать на
        # selection-changed, иначе буфер текущей заметки перезапишется.
        self._syncing_selection = False
        self._autosave_error_shown = False
        # Отложенная запись settings.json (шаг/комбо настроек меняются
        # серией): id источника GLib; в C — guint settings_source.
        self._settings_source = 0
        # Обработчик items-changed стора заметок (подключается один раз).
        self._store_handler = 0
        # Отложенное (idle) открытие первой заметки после items-changed.
        self._open_idle_source = 0
        self._width_resync_source = 0
        # Идёт перезагрузка списка заметок (load_notes): on_store_changed
        # не должен реагировать на промежуточные remove_all/append.
        self._loading_notes = False
        # Идентификаторы GLib-источников (в C — поля guint + g_source_remove):
        # автосохранение и отложенная резервная копия заметок.
        self._autosave_source = 0
        self._backup_source = 0
        self._backup_started = False
        # Просмотрщик файла: диалог, его заголовок и текст (поля приложения,
        # а не атрибуты на чужом GObject).
        self.viewer_dialog = None
        self.viewer_title_label = None
        self.viewer_text_view = None
        # Последний запрошенный просмотрщик: побеждает последний запрос.
        # Путь (или None, если запроса нет). В C — char *viewer_pending,
        # сравнение в GAsyncReadyCallback.
        self._viewer_request = None

        self.line_tag = None
        self._hl_active = False
        self._hl_start_line = -1
        self._editor_margin = -1

        # Печать: (номер строки, ссылка на лейаут) на страницу. Ссылки держим,
        # потому что `draw-page` приходит ПОСЛЕ `begin-print`, и лейаут к этому
        # времени уже освобождён печатью.
        self.print_pages = []
        self.print_text = None
        self.print_text_bytes = b""
        self.print_line_ranges = []
        self.print_font = None
        self.print_width = 0
        self.print_line_height = 16

        self.create_action("new-note", self.on_new_note, ["<primary>n"])
        self.create_action("delete-note", self.on_delete_note)
        self.create_action("quit", self.on_quit, ["<primary>q"])
        self.create_action("preferences", self.on_preferences, ["<primary>comma"])
        self.create_action("export-pdf", self.on_export_pdf, ["<primary>p"])
        self.create_action(
            "save-note", self.on_save_note, ["<primary>s"]
        )
        self.create_action("open-file", self.on_open_file, ["<primary>o"])
        self.create_action("open-notes-dir", self.on_open_notes_dir)
        self.create_action("fullscreen", self.on_toggle_fullscreen, ["F11"])
        self.create_action("toggle-sidebar", self.on_toggle_sidebar, ["F9"])
        self.create_action(
            "zoom-in", self.on_zoom_in, ["<primary>plus", "<primary>equal"]
        )
        self.create_action("zoom-out", self.on_zoom_out, ["<primary>minus"])
        self.create_action("zoom-reset", self.on_zoom_reset, ["<primary>0"])

        self.install_action = Gio.SimpleAction.new_stateful(
            "install-state", None, GLib.Variant.new_boolean(installer.is_installed())
        )
        self.install_action.connect("activate", self.on_install_toggled)
        self.add_action(self.install_action)
        # Только после super().__init__(): до него GObject ещё не инициализирован.
        # Повторный запуск с файлом у живого экземпляра приходит сигналом
        # `open` (remote-вызов GApplication); локальный запуск — через do_open().
        self.connect("open", self._on_open_signal)

    # ---------------------------------------------------------------- actions

    def create_action(self, name, callback, shortcuts=None):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)
        if shortcuts:
            self.set_accels_for_action(f"app.{name}", shortcuts)

    def _unique_note_filename(self, base):
        """Свободное имя файла для новой заметки: с учётом уже открытых
        заметок и файлов на диске (иначе два Ctrl+N за одну секунду
        перезаписывали бы один файл)."""
        taken = {
            self.notes.get_item(i).filename
            for i in range(self.notes.get_n_items())
        }
        root, ext = os.path.splitext(base)
        candidate = base
        suffix = 2
        while candidate in taken or os.path.exists(
            os.path.join(info.notes_dir(), candidate)
        ):
            candidate = f"{root}-{suffix}{ext}"
            suffix += 1
        return candidate

    def on_new_note(self, action, param):
        # Акселератор может сработать при закрытом главном окне (открыто
        # только окно настроек) — создаём окно, иначе нет виджетов
        # (selection/text_view=None → AttributeError).
        self._ensure_window()
        if self.window is None:
            return
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        stamp = time.strftime("%Y%m%d-%H%M%S")
        note = Note(self._unique_note_filename(f"zametka-{stamp}.md"), "")
        self.notes.insert(0, note)
        # Файл создаётся сразу (пустой), а не только при первом вводе: иначе
        # до первого символа заметки нет на диске (и «Сохранить как»/печать
        # могут дать второй файл). Ошибка записи — сообщаем, заметка остаётся
        # в списке с modified=True (повторное сохранение попробует ещё раз).
        ok, error = self.save_note(note)
        if not ok:
            note.modified = True
            self.toast(f"Не удалось создать файл заметки: {error or 'ошибка записи'}")
        self._open_note(0)
        self.text_view.grab_focus()

    def on_save_note(self, action, param):
        note = self.current
        if note is None:
            self.toast("Нет открытой заметки")
            return
        # Как и в on_export_pdf: сначала записываем текущую заметку, чтобы
        # «Сохранить как» не ушёл на диск со старым текстом; при ошибке —
        # диалог и файл не выбираем.
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        # Ctrl+S — сохранить файл: открываем диалог выбора места,
        # по умолчанию — папка документов с заголовком заметки.
        dialog = Gtk.FileDialog(title="Сохранить заметку как файл")
        documents = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DOCUMENTS
        ) or os.path.expanduser("~")
        suggested = os.path.join(
            documents, f"{self._safe_export_name(note.title)}.md"
        )
        dialog.set_initial_name(os.path.basename(suggested))
        dialog.set_initial_folder(Gio.File.new_for_path(documents))

        dialog.save(self.window, None, partial(self._on_save_as_ready, note=note))

    def _on_save_as_ready(self, dialog, result, note):
        """Файл выбран в «Сохранить как»: записать текст заметки по пути.

        В C — GAsyncReadyCallback с user_data (заметка); `partial` в
        PyGObject — то же самое (без замыкания на локальные переменные).
        """
        try:
            target = dialog.save_finish(result)
        except GLib.Error:
            return
        if target is None:
            return
        path = target.get_path()
        if path is None:
            # Нелокальный файл (например, gvfs/URI без локального пути):
            # писать по пути некуда — сообщаем, а не падаем.
            self.toast("Не удалось сохранить: нельзя определить путь файла")
            return
        # _write_file возвращает КОРТЕЖ (ok, error): проверяем ok, а не
        # истинность кортежа (кортеж (False, "...") истинен).
        ok, error = self._write_file(path, note.text)
        if not ok:
            self.toast(f"Не удалось сохранить: {error or 'ошибка записи'}")
            return
        self.update_status()
        self.toast(f"Сохранено: {os.path.basename(path)}")

    def on_delete_note(self, action, param):
        # Как и on_new_note: при закрытом главном окне акселератор не должен
        # падать на отсутствующих виджетах — создаём окно.
        self._ensure_window()
        if self.window is None:
            return
        if self.current is not None:
            self.delete_note(self.current)

    def delete_note(self, note):
        """Удалить заметку (файл и строку списка).

        current и modified сбрасываются только у удаляемой заметки: при
        удалении соседней открытая заметка остаётся текущей и её
        несохранённые правки не теряются.
        """
        was_current = note is self.current
        # Сначала сохраняем текущую заметку (даже если удаляем её саму):
        # если удаление не удастся (нет прав, каталог вместо файла и т.п.),
        # правки останутся на диске; при ошибке записи удаление не делаем.
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        position = self.find_note(note)
        path = os.path.join(info.notes_dir(), note.filename)
        # Если в модели есть другая запись с тем же именем файла (дубль
        # после ручного вмешательства/повторной загрузки) — файл НЕ удаляем,
        # иначе удалили бы файл «другой» заметки; убираем только запись.
        duplicate = any(
            other is not note and other.filename == note.filename
            for other in self.notes
        )
        if not duplicate:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                print(f"Не удалось удалить {path}: {exc}", file=sys.stderr)
                self.toast(f"Не удалось удалить заметку: {exc.strerror or exc}")
                return
        # Смена модели выделения при remove не должна перезаписывать буфер
        # текущей заметки (переоткрытие сбросило бы курсор).
        self._syncing_selection = True
        try:
            if position is not None:
                self.notes.remove(position)
            if not was_current:
                # Открытая заметка не меняется: буфер и курсор не трогаем.
                # Выделение ListView после remove сдвигается само; если
                # оно ушло с текущей — возвращаем его на текущую без
                # переключения редактора.
                if self.current is not None:
                    current_position = self.find_note(self.current)
                    if current_position is not None:
                        self.selection.unselect_all()
                        self.selection.select_item(current_position, True)
                return
            self.current = None
        finally:
            self._syncing_selection = False
        # Удалялась текущая заметка — открыть соседнюю (выбор — после remove).
        count = self.notes.get_n_items()
        if count > 0:
            target = position if position is not None else 0
            target = max(0, min(target, count - 1))
            self._open_note(target)
        else:
            self.switch_to(None)

    # --------------------------------------------------------------- zoom

    def zoom_by(self, delta):
        size = max(FONT_MIN, min(FONT_MAX, int(self.settings.font_size) + delta))
        if size != self.settings.font_size:
            self.set_setting(SETTING_FONT_SIZE, size)
        self.toast(f"Масштаб: {size} pt")

    def on_zoom_in(self, action, param):
        self.zoom_by(1)

    def on_zoom_out(self, action, param):
        self.zoom_by(-1)

    def on_zoom_reset(self, action, param):
        self.set_setting(SETTING_FONT_SIZE, DEFAULTS["font_size"])
        self.toast(f"Масштаб: {DEFAULTS['font_size']} pt")

    def on_text_scroll(self, controller, dx, dy):
        # Ctrl+колесо — масштаб; горизонтальный скролл (dy == 0) не зум.
        if dy == 0:
            return False
        state = controller.get_current_event_state()
        if state & Gdk.ModifierType.CONTROL_MASK:
            self.zoom_by(-1 if dy > 0 else 1)
            return True
        return False

    # ---------------------------------------------------------- installation

    def on_install_toggled(self, action, param):
        """Единственный путь установки/удаления: действие `install-state`.

        Переключатель в окне настроек только активирует это действие, поэтому
        логика установки и синхронизация состояния живут здесь.
        """
        current = action.get_state().get_boolean()
        if current:
            ok, message = installer.uninstall()
        else:
            ok, message = installer.install()
        if ok:
            action.set_state(GLib.Variant.new_boolean(not current))
            self._sync_install_switch(not current)
            self.toast(message)
        else:
            # Ошибка: состояние действия не меняется, переключатель
            # возвращается к нему же.
            self._sync_install_switch(current)
            self.toast(f"Ошибка: {message}")

    def _sync_install_switch(self, active):
        """Привести переключатель «Установить в GNOME» к состоянию действия."""
        if self.install_switch is None:
            return
        self._install_guard = True
        try:
            self.install_switch.set_active(bool(active))
        finally:
            self._install_guard = False

    def toggle_fullscreen(self):
        if self.window is None:
            return
        if self.window.is_fullscreen():
            self.window.unfullscreen()
        else:
            self.window.fullscreen()
        self._update_fullscreen_exit_button()

    def on_toggle_fullscreen(self, action, param):
        self.toggle_fullscreen()

    def on_open_file(self, action, param):
        """Выбор файла для просмотра: диалог открытия → встроенный
        просмотрщик для текста и кода, системное приложение для остального."""
        dialog = Gtk.FileDialog(title="Открыть файл")
        dialog.set_initial_folder(Gio.File.new_for_path(info.notes_dir()))

        dialog.open(self.window, None, self._on_open_file_chosen)

    def _on_open_file_chosen(self, dialog, result):
        """Файл выбран в диалоге «Открыть файл»: показать/открыть его."""
        try:
            chosen = dialog.open_finish(result)
        except GLib.Error:
            return
        if chosen is not None:
            self.open_file_in_viewer(chosen)

    def do_open(self, files, n_files, hint):
        """Файлы из командной строки (`graphiten file.md`, `%U` в ярлыке).

        С HANDLES_OPEN при запуске с файлами GApplication не вызывает
        do_activate(): окно (тема, ширина сайдбара, раскладка, последняя
        заметка) должно быть готово здесь же, иначе оно останется
        непоказанным и неоформленным. Возвращаем True — успех.
        """
        files = list(files)[:n_files]
        if self.window is None:
            self.build_window()
        # do_activate() не должен пересоздавать окно/переоткрывать заметку,
        # если активация придёт позже (клик по иконке у живого экземпляра).
        self._opened_from_cli = True
        self._apply_window_state()
        self._open_files(files)
        return True

    def _on_open_signal(self, _app, files, n_files, _hint):
        """Файлы у живого экземпляра (повторный запуск, remote `open`).

        Сигнал `open` эмитится и при локальном запуске — ДО do_open():
        файлы там откроет do_open(), поэтому здесь только remote-случай
        (get_is_remote()). К этому моменту главное окно могло быть уже
        закрыто (приложение живёт, пока открыто окно настроек) — тогда
        пересоздаём окно так же, как do_open(), иначе файл терялся бы молча.
        """
        if not self.get_is_remote():
            return
        files = list(files)[:n_files]
        if self.window is None:
            self.build_window()
            self._opened_from_cli = True
            self._apply_window_state()
        self._open_files(files)

    def _open_files(self, files):
        """Показать главное окно и открыть файлы в просмотрщике.

        Файлы приходят как Gio.File (из GIO) или строка-путь; нормализация —
        в open_file_in_viewer(). Если текущую заметку не удалось сохранить —
        показываем диалог и файлы не открываем (как при закрытии окна).
        """
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        if self.window is not None and not self.window.get_visible():
            self.window.present()
        for file in files:
            self.open_file_in_viewer(file)

    def on_preferences(self, action, param):
        if self.prefs_window is None:
            self.build_preferences_window()
        if self.prefs_window is not None:
            self.prefs_window.present()

    def on_export_pdf(self, action, param):
        """Экспорт заметки в PDF через Gtk.PrintOperation.

        Намеренно синхронно: GTK 4.18 при EXPORT рисует страницы только в
        рамках run(), а смена на run_async() не убирает модальный диалог
        файла, но добавляет владение состоянием печати после закрытия окна.
        """
        note = self.current
        if note is None:
            self.toast("Нет открытой заметки")
            return
        ok, error = self.save_current()
        if not ok:
            # Экспорт без сохранения ушёл бы на диск со старым текстом —
            # тот же диалог, что при закрытии окна.
            self._show_save_error(error)
            return
        self.print_pages = []
        self.print_text = None
        operation = Gtk.PrintOperation.new()
        operation.set_job_name(note.title)
        # GTK 4.18 требует export_filename для действия EXPORT.
        documents = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DOCUMENTS
        )
        directory = documents if documents else os.path.expanduser("~")
        operation.set_export_filename(
            os.path.join(directory, f"{self._safe_export_name(note.title)}.pdf")
        )
        operation.connect("begin-print", self.on_begin_print, note)
        operation.connect("draw-page", self.on_draw_page, note)
        result = operation.run(
            Gtk.PrintOperationAction.EXPORT, self.window
        )
        if result == Gtk.PrintOperationResult.APPLY:
            self.toast("Заметка экспортирована в PDF")
        elif result == Gtk.PrintOperationResult.ERROR:
            self.toast("Не удалось экспортировать в PDF")
        # CANCELLED (и любое другое значение) — пользователь закрыл диалог:
        # сообщать нечего.

    def _debug(self, message):
        """Подробность только при GRAPHITEN_DEBUG=1 (иначе тишина)."""
        if os.environ.get("GRAPHITEN_DEBUG"):
            print(message, file=sys.stderr)

    def _show_load_warnings(self):
        """Предупреждения после появления окна: недоступная папка заметок и
        заметки с битой кодировкой."""
        if self._load_error:
            self.toast(f"Не удалось прочитать папку заметок: {self._load_error}")
            self._load_error = None
        if not self._load_warnings:
            return
        count = len(self._load_warnings)
        names = ", ".join(self._load_warnings[:2])
        suffix = f" и ещё {count - 2}" if count > 2 else ""
        self.toast(
            f"Повреждённая кодировка: {names}{suffix} — текст показан с заменой"
        )
        self._load_warnings = []

    def _safe_export_name(self, title):
        """Имя файла из заголовка заметки: без запрещённых символов,
        управляющих символов, хвостовых точек/пробелов; не длиннее
        EXPORT_NAME_MAX БАЙТ UTF-8 (а не символов: 80 кириллических
        символов = 160 байт, а с .pdf — риск ENAMETOOLONG)."""
        name = re.sub(r'[\\/:*?"<>|]', "_", title)
        # Управляющие символы — в пробел, чтобы слова не слипались.
        name = re.sub(r"[\x00-\x1f]+", " ", name)
        name = " ".join(name.split()).strip(" .")
        # Обрезаем по байтам, не разрывая многобайтный символ: хвост,
        # не влезающий в лимит, отбрасываем по границе UTF-8.
        encoded = name.encode("utf-8")
        if len(encoded) > info.EXPORT_NAME_MAX:
            name = encoded[: info.EXPORT_NAME_MAX].decode("utf-8", "ignore")
        name = name.rstrip(" .")
        return name or "заметка"

    # ------------------------------------------------------------- lifecycle

    def do_startup(self):
        Adw.Application.do_startup(self)
        # Сохранение и выход — явный обработчик `shutdown` (в Python
        # do_shutdown() не вызывается автоматически, вместо него connect).
        self.connect("shutdown", self.on_shutdown)
        # items-changed — один раз за процесс: store (self.notes) живёт дольше
        # любого окна; повторное подключение в build_window дало бы несколько
        # обработчиков на каждый сигнал при пересоздании окна.
        self._store_handler = self.notes.connect(
            "items-changed", self.on_store_changed
        )
        self.load_notes()
        self._autosave_source = GLib.timeout_add_seconds(
            info.AUTOSAVE_SECONDS, self.on_autosave_timer
        )

        self.settings.connect("notify::theme", self._on_look_changed)
        self.settings.connect("notify::font-family", self._on_look_changed)
        self.settings.connect("notify::font-size", self._on_look_changed)
        self.settings.connect(
            "notify::sidebar-position", self._on_sidebar_position_changed
        )
        self.settings.connect(
            "notify::sidebar-width", self._on_sidebar_width_changed
        )
        self.settings.connect(
            "notify::sidebar-collapsed", self._on_sidebar_collapsed_changed
        )
        self.settings.connect("notify::show-toolbar", self._on_toolbar_changed)
        self.settings.connect("notify::toolbar-size", self._on_look_changed)
        self.settings.connect("notify::editor-width", self._on_editor_width_changed)
        self.settings.connect(
            "notify::editor-margins", self._on_editor_margins_changed
        )
        self.settings.connect(
            "notify::highlight-current-line", self._on_highlight_changed
        )
        self.settings.connect(
            "notify::sidebar-animation-duration", self._on_anim_duration_changed
        )
        self.settings.connect(
            "notify::detach-settings-window", self._on_detach_settings_changed
        )

    def on_shutdown(self, _app):
        # Настройки сохраняются и при закрытии последнего окна, не только
        # через Ctrl+Q.
        self.flush_settings()
        self._stop_sources()
        self._force_close = False

    def _stop_sources(self):
        """Снять Glib-источники приложения (в C — g_source_remove)."""
        if self._autosave_source:
            GLib.source_remove(self._autosave_source)
            self._autosave_source = 0
        if self._backup_source:
            GLib.source_remove(self._backup_source)
            self._backup_source = 0
        if self._settings_source:
            GLib.source_remove(self._settings_source)
            self._settings_source = 0
        if self._open_idle_source:
            GLib.source_remove(self._open_idle_source)
            self._open_idle_source = 0

    def flush_settings(self):
        """Записать настройки немедленно, если запись отложена."""
        if self._settings_source:
            GLib.source_remove(self._settings_source)
            self._settings_source = 0
        if self._open_idle_source:
            GLib.source_remove(self._open_idle_source)
            self._open_idle_source = 0
        self.settings.save()

    def _flush_settings_idle(self):
        """Таймер отложенной записи настроек: один проход."""
        self._settings_source = 0
        self.settings.save()
        return GLib.SOURCE_REMOVE

    def on_quit(self, action, param):
        self.request_quit()

    def request_quit(self):
        """Единая точка выхода: сначала сохранить, потом закрыть окна.

        Закрытие каждого окна — обычный close-request; приложение выходит
        само, когда закрыто последнее окно. Отдельный app.quit() не нужен и
        опасен: активная активация может его отменить, и тогда «окна нет,
        а приложение висит» — пришлось бы убивать процесс.
        """
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error, quitting=True)
            return
        self._finish_quit()

    def _finish_quit(self, discard=False):
        """Закрыть все окна и выйти (сохранение уже сделано/отказано).

        `discard=True` — закрытие без записи (пользователь отказался от
        правок в диалоге ошибки): ставим одноразовый `_force_close` прямо
        перед закрытием окон. Иначе (сохранение прошло) — выходить с
        `_force_close=False` (повторное сохранение не делается, т.к.
        `_shutting_down` уже True и save_current нечего писать).

        Настройки записываются ДО постановки `_force_close`: если запись
        не удалась, флаг не должен остаться выставленным (иначе следующее
        закрытие окна прошло бы без сохранения).
        """
        self._shutting_down = True
        self.flush_settings()
        # Модальные Adw.Dialog-диалоги (просмотрщик, переименование, сведения)
        # перехватывают закрытие окна — закрываем их до окон, иначе Ctrl+Q с
        # открытым диалогом не выходит с первого нажатия.
        self._close_modal_dialogs()
        # Без «discard» флаг не нужен: _shutting_down=True не даёт
        # request_quit сохранять, а on_close_request при _force_close=False
        # попробует save_current (данные уже сохранены — no-op).
        self._force_close = bool(discard)
        for window in list(self.get_windows()):
            window.close()
        # Если окон не было (например, осталось только невидимое), закрываемся.
        if not self.get_windows():
            self.quit()

    def _close_modal_dialogs(self):
        """Закрыть модальные диалоги окна (просмотрщик, rename, сведения,
        диалог ошибки сохранения) — перед закрытием окна/выходом.

        Явные поля (без getattr/setattr): в C — последовательность `if
        (self->X) adw_dialog_close(self->X), self->X = NULL;`.
        """
        if self.viewer_dialog is not None:
            dialog = self.viewer_dialog
            self.viewer_dialog = None
            dialog.close()
        if self.rename_dialog is not None:
            dialog = self.rename_dialog
            self.rename_dialog = None
            dialog.close()
        if self.info_dialog is not None:
            dialog = self.info_dialog
            self.info_dialog = None
            dialog.close()
        if self._save_error_dialog is not None:
            dialog = self._save_error_dialog
            self._save_error_dialog = None
            dialog.close()

    def do_window_removed(self, window):
        """Окно убрано из приложения (закрыто/уничтожено).

        В GTK4 сигнала `destroy` у Gtk.Window при закрытии нет (он приходит
        только при финализации), поэтому уборку делаем здесь: это
        виртуальный метод GtkApplication `window-removed`, который срабатывает
        при закрытии/уничтожении окна — и тогда, когда close-request не
        вызывался (например, окно уничтожено приложением/выходом).
        """
        Adw.Application.do_window_removed(self, window)
        self.on_window_destroy(window)

    def do_activate(self):
        if self._shutting_down:
            return
        # Окно уже подготовлено do_open() (запуск с файлами): активация
        # приходит позже (клик по иконке) — только показать его. Но если окно
        # уже закрыто (живёт, например, окно настроек), флаг _opened_from_cli
        # не должен мешать пересозданию окна: сбрасываем его.
        if self._opened_from_cli and self.window is not None:
            if not self.window.get_visible():
                self.window.present()
            return
        self._opened_from_cli = False
        self._ensure_window()

    def _ensure_window(self):
        """Гарантировать наличие главного окна.

        Действия-акселераторы (Ctrl+N, Delete) работают и при открытом только
        окне настроек (главное уже закрыто): без окна у приложения нет
        виджетов (selection=None и т.п.) — создаём окно заново и применяем
        его состояние. Существующее окно не трогаем (не показываем его, если
        оно скрыто — этим управляет do_activate/do_open).
        """
        if self.window is not None:
            return
        self.build_window()
        if self.window is not None:
            self._apply_window_state()

    def _apply_window_state(self):
        """Мгновенно применить тему, раскладку, сайдбар и последнюю заметку.

        Общий путь для do_activate() и do_open(): при запуске с файлами
        do_activate() не вызывается, а окно должно быть оформлено так же.
        """
        if self.window is None:
            return
        if not self.window.get_visible():
            self.window.present()
        self.themes.apply(
            self.settings.theme,
            self.settings.font_family,
            self.settings.font_size,
            self.settings.toolbar_size,
        )
        self.apply_editor_width()
        self.update_line_highlight()
        # Начальное состояние — мгновенно, без анимации разворота при старте.
        self.apply_collapsed(animate=False)
        self.apply_sidebar_width()
        self._maybe_offer_desktop_shortcut()
        self.ensure_note_open()
        self._show_load_warnings()
        # Резервная копия — не на пути первого кадра: откладываем на idle
        # после того, как окно оформлено и показаны предупреждения о
        # заметках. Запускается один раз за процесс (do_open + do_activate
        # оба приходят в _apply_window_state()).
        if not self._backup_started:
            self._backup_started = True
            # PRIORITY_DEFAULT_IDLE: idle высокого приоритета (по умолчанию)
            # обгонял бы отрисовку и построение виджетов первым кадром.
            self._backup_source = GLib.idle_add(
                self._backup_notes_idle, priority=GLib.PRIORITY_DEFAULT_IDLE
            )

    # -------------------------------------------------- desktop integration

    def _maybe_offer_desktop_shortcut(self):
        """При первом запуске установленной (deb) версии предлагает ярлык."""
        if not os.environ.get("GRAPHITEN_INSTALLED"):
            return
        marker = info.shortcut_marker()
        if os.path.exists(marker):
            return
        desktop_dir = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DESKTOP
        )
        if not desktop_dir or not os.path.isdir(desktop_dir):
            return
        target = os.path.join(desktop_dir, info.APP_DESKTOP_NAME)
        source = os.path.join(info.SYSTEM_APPS_DIR, info.APP_DESKTOP_NAME)
        if not os.path.exists(source):
            return
        # lexists: висячий симлинк на месте ярлыка тоже считается «занято»
        # (иначе copyfile пошёл бы по ссылке и писал в её цель).
        if os.path.lexists(target):
            self._mark_desktop_shortcut_done(marker)
            return
        dialog = Adw.AlertDialog(
            heading="Создать ярлык на рабочем столе?",
            body="Graphiten будет доступен с рабочего стола в один клик.",
        )
        dialog.add_response("later", "Не сейчас")
        dialog.add_response("create", "Создать")
        dialog.set_response_appearance(
            "create", Adw.ResponseAppearance.SUGGESTED
        )
        dialog.set_default_response("create")
        dialog.set_close_response("later")
        dialog.connect(
            "response",
            self._on_desktop_shortcut_response,
            source,
            target,
            marker,
        )
        dialog.present(self.window)

    def _on_desktop_shortcut_response(
        self, dialog, response, source, target, marker
    ):
        if response == "create":
            tmp = f"{target}.tmp-{os.getpid()}"
            try:
                try:
                    with open(source, "rb") as src_fh, open(tmp, "wb") as dst_fh:
                        shutil.copyfileobj(src_fh, dst_fh)
                    os.chmod(tmp, 0o755)
                    os.replace(tmp, target)
                except OSError:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
                    raise
                self._trust_desktop_file(target)
                self.toast("Ярлык создан на рабочем столе")
            except OSError as exc:
                # Ошибка копирования — маркер не ставим: предложим снова
                # при следующем запуске.
                self.toast(f"Не удалось создать ярлык: {exc}")
                return
        # Успех или отказ («Не сейчас») — больше не предлагаем.
        self._mark_desktop_shortcut_done(marker)

    def _mark_desktop_shortcut_done(self, marker):
        try:
            os.makedirs(os.path.dirname(marker), exist_ok=True)
            with open(marker, "w", encoding="utf-8") as fh:
                fh.write("done\n")
        except OSError:
            pass

    def _trust_desktop_file(self, path):
        """Пометить ярлык .desktop как доверенный (best-effort).

        Набор метаданных gvfs (`metadata::trusted`) есть не во всех
        окружениях; его отсутствие — не ошибка: GLib.Error (нет такой
        мета-поддержки / файл не локальный) молча игнорируем.
        """
        try:
            file = Gio.File.new_for_path(path)
            gio_info = Gio.FileInfo.new()
            gio_info.set_attribute_boolean("metadata::trusted", True)
            file.set_attributes_from_info(
                gio_info, Gio.FileQueryInfoFlags.NONE, None
            )
        except GLib.Error:
            pass

    def _backup_notes(self):
        """Копия папки заметок при старте — защита от потери данных.

        Копируем файл за файлом: недоступность одного файла или каталога не
        должна давать громоздкое сообщение в консоль и не должна валить
        остальной бэкап. Вызывается из idle после первого кадра, поэтому
        не задерживает показ окна. В обычном запуске приложение молчит;
        подробности видны только с `GRAPHITEN_DEBUG=1`.
        """
        source = info.notes_dir()
        if not os.path.isdir(source):
            return
        # Скан в try: недоступная папка заметок не должна быть исключением.
        try:
            entries = list(os.scandir(source))
        except OSError as exc:
            self._debug(f"Резервная копия пропущена: {exc}")
            return
        # Тот же отбор, что в load_notes: скрытые, симлинки, каталоги и
        # файлы с другими расширениями в бэкап не попадают.
        candidates = []
        for entry in entries:
            name = entry.name
            if name.startswith(".") or not name.lower().endswith((".md", ".txt")):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                mtime = entry.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            candidates.append((mtime, name, entry.path))
        candidates.sort(key=lambda item: (-item[0], item[1]))
        failed = 0
        for _mtime, name, path in candidates:
            try:
                destination = os.path.join(info.backup_dir(), name)
                if (os.path.exists(destination)
                        and os.path.getmtime(destination) >= os.path.getmtime(path)):
                    continue
                os.makedirs(info.backup_dir(), exist_ok=True)
                # Не следуем симлинку в месте назначения: подложенный симлинк
                # с тем же именем (например, ~/.cache/graphiten_notes/x.md →
                # чужой файл) не должен дать перезапись цели. Пишем во
                # временный файл рядом и заменяем атомарно (os.replace
                # заменяет и симлинк, не трогая его цель).
                temp = destination + ".tmp"
                # Байт-в-байт: битая кодировка не должна мешать копии.
                with open(path, "rb") as src, open(temp, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.replace(temp, destination)
            except OSError:
                failed += 1
        if failed:
            self._debug(f"Резервная копия: не удалось скопировать файлов: {failed}")

    def _backup_notes_idle(self):
        """Idle-обёртка бэкапа: один проход и снять свой источник."""
        self._backup_source = 0
        self._backup_notes()
        return GLib.SOURCE_REMOVE

    def on_autosave_timer(self):
        # Автосохранение через 5 секунд после последнего нажатия клавиши
        if self.current is not None and self.current.modified:
            if time.monotonic() - self.last_edit >= info.AUTOSAVE_SECONDS:
                ok, error = self.save_current()
                if not ok:
                    self._debug(f"Автосохранение не удалось: {error}")
                    if not self._autosave_error_shown:
                        self._autosave_error_shown = True
                        self.toast(
                            f"Не удалось сохранить заметку: {error or 'ошибка записи'}"
                        )
                else:
                    self._autosave_error_shown = False
        return GLib.SOURCE_CONTINUE

    def on_close_request(self, window):
        """Закрытие главного окна: сохранить заметку, иначе спросить.

        Возвращает True — отменить закрытие: при ошибке записи окно не
        закрывается и ничего не сбрасывается, пока пользователь не выберет
        «Закрыть без сохранения» («Повторить» пробует записать ещё раз).
        """
        if window is not self.window:
            # Закрывается не главное окно — разрешение «без сохранения» к нему
            # не относится (оно всегда одноразовое для главного окна).
            self._force_close = False
        if window is self.window:
            if self._force_close:
                # Пользователь выбрал «Закрыть без сохранения»: одноразовое
                # разрешение закрыть это окно без записи. Сбрасываем сразу
                # (destroy в headless приходит с задержкой, а новый цикл
                # закрытия не должен унаследовать разрешение); при
                # пересоздании окна флаг дополнительно снимает build_window.
                self._force_close = False
            else:
                ok, error = self.save_current()
                if not ok:
                    self._show_save_error(error, window=window)
                    return True
        # Окно уходит — таймер анимации сайдбара больше не должен дёргать
        # уже размонтированный виджет (в C это дало бы обращение к
        # освобождённому объекту).
        if self.sidebar_paned is not None:
            self.sidebar_paned.stop_animation()
        self.flush_settings()
        if window is self.window:
            # Виджеты окна после закрытия мертвы: не оставляем ссылки (в GTK4
            # close() не обязан прислать destroy — сигнал Gtk.Window «destroy»
            # при закрытии не приходит). Если окно всё же не закроется
            # (close-request из другого пути), build_window пересоберёт всё.
            self._reset_window_state()
            self.window = None
        return False

    def _show_save_error(self, error, window=None, quitting=False):
        """Диалог «Не удалось сохранить»: повторить или закрыть без записи.

        «Повторить» пробует записать ещё раз; «Закрыть без сохранения»
        ставит `_force_close` и завершает закрытие/выход. Закрытие диалога
        (Esc или «Отмена») оставляет окно открытым. Пока диалог открыт,
        второй не показывается.
        """
        if self._save_error_dialog is not None:
            return
        body = "Правки не записаны на диск. Проверьте доступ к папке заметок."
        if error:
            body = f"{body}\n{error}"
        dialog = Adw.AlertDialog(
            heading="Не удалось сохранить заметку", body=body
        )
        dialog.add_response("discard", "Закрыть без сохранения")
        dialog.add_response("cancel", "Отмена")
        dialog.add_response("retry", "Повторить")
        dialog.set_response_appearance(
            "discard", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_response_appearance(
            "retry", Adw.ResponseAppearance.SUGGESTED
        )
        dialog.set_close_response("cancel")
        dialog.set_default_response("retry")
        # Закрывать ли окно/выходить после решения: только если ошибка
        # пришла из сценария закрытия (on_close_request передаёт window) или
        # выхода (quitting). Для прочих действий (F9, Ctrl+S, Ctrl+N,
        # удаление, экспорт, смена выделения...) окно НЕ закрывается.
        closing = quitting or window is not None
        dialog.connect(
            "response", self._on_save_error_response, window, quitting, closing
        )
        dialog.present(window or self.window)
        self._save_error_dialog = dialog

    def _on_save_error_response(self, dialog, response, window, quitting,
                                closing=None):
        """Ответ диалога ошибки сохранения.

        `closing` — True, если ошибка пришла из сценария закрытия окна
        (`on_close_request`) или выхода (`quitting`): только тогда «Повторить»
        (при успехе) и «Закрыть без сохранения» закрывают окно. Для остальных
        действий (F9, Ctrl+S, Ctrl+N, удаление, экспорт, смена выделения...)
        окно остаётся открытым: «Повторить» повторяет запись, «Закрыть без
        сохранения» просто закрывает диалог (правки не записываются).
        """
        # Повторный/запоздалый ответ от уже обработанного диалога (гонка
        # response+close-response) игнорируем: иначе он мог бы изменить
        # состояние после решения пользователя (например, «Отмена» после
        # «Закрыть без сохранения» — окно живо, а флаг остался бы).
        if dialog is not self._save_error_dialog:
            return
        self._save_error_dialog = None
        if closing is None:
            # Совместимость с прямыми вызовами из тестов/старых мест:
            # закрытие подразумевается, только если передан window/quitting.
            closing = quitting or window is not None
        if response == "retry":
            ok, error = self.save_current()
            if ok:
                if closing:
                    self._finish_save_error_close(window, quitting)
            else:
                self._show_save_error(error, window=window, quitting=quitting)
        elif response == "discard":
            if closing:
                self._finish_save_error_close(window, quitting, discard=True)
        # "cancel" (и закрытие диалога) — окно остаётся открытым.

    def _finish_save_error_close(self, window, quitting, discard=False):
        """Закрыть окно/выйти после того, как ошибка сохранения решена.

        discard=True — пользователь отказался от правок; иначе запись
        только что прошла («Повторить»). Выход (quitting) идёт через
        _finish_quit() — без повторной попытки сохранения.

        Закрытие окна откладывается до idle: вызов close() реентрантно
        из обработчика ответа Adw.AlertDialog может быть проигнорирован
        (окно остаётся открытым), поэтому сначала выходим из обработчика,
        а затем просим окно закрыться.
        """
        if quitting:
            if not discard:
                # Запись прошла: закрываемся без повторного save_current().
                self._finish_quit()
            else:
                # Флаг «закрыть без сохранения» ставится прямо перед
                # закрытием окон внутри _finish_quit; до этого момента он не
                # выставлен — второй ответ диалога не оставит его «залипшим».
                self._finish_quit(discard=True)
            return
        if window is None:
            # Не сценарий закрытия (ошибка из F9/Ctrl+S/удаления/...):
            # окно не закрываем — при успешном «Повторить» правка уже
            # записана, окно остаётся. (Раньше здесь подставлялся
            # self.window, и любое действие закрывало главное окно.)
            return
        # Реентрантный close() из обработчика ответа диалога GTK может
        # проигнорировать (окно остаётся открытым) — закрываем в idle.
        # Флаг discard ставится в idle НЕПОСРЕДСТВЕННО перед close():
        # если закрытие не состоится (или придёт второй ответ), флаг не
        # останется выставленным и следующее закрытие сохранит правки.
        GLib.idle_add(self._close_window_idle, window, discard)

    def _close_window_idle(self, window, discard=False):
        """Закрыть окно в idle: вне стека обработчика ответа диалога.

        `discard=True` — пользователь выбрал «Закрыть без сохранения»:
        одноразовый флаг `_force_close` ставится здесь, прямо перед close();
        `on_close_request` сбрасывает его при использовании.

        Защита от «залипшего» флага и мёртвого self.window: если окно к этому
        моменту уже ушло из приложения (close-request не пришёл — например,
        окно скрыто/немаршаллизировано), или close() не привёл к
        close-request (флаг остался неиспользованным), — флаг сбрасываем, а
        ссылку на исчезнувшее окно забываем (иначе следующий build_window()
        вернул бы рано, а следующее закрытие прошло бы без сохранения).
        """
        if window is None:
            self._force_close = False
            return GLib.SOURCE_REMOVE
        # Окно уже не в приложении: закрывать нечего — только уборка.
        if window not in self.get_windows():
            if window is self.window:
                self._reset_window_state()
                self.window = None
            self._force_close = False
            return GLib.SOURCE_REMOVE
        self._force_close = bool(discard)
        window.close()
        # Флаг обязан быть потреблён on_close_request (реальное закрытие).
        # Если close() ничего не сделал (окно не показано/диалог перехватил
        # close-request) — не оставляем флаг «залипшим»: следующее закрытие
        # обязано пройти обычный путь с сохранением.
        if self._force_close:
            self._force_close = False
            if window not in self.get_windows():
                if window is self.window:
                    self._reset_window_state()
                    self.window = None
        return GLib.SOURCE_REMOVE

    def _reset_window_state(self):
        """Забыть ссылки на виджеты главного окна (окно закрыто/пересоздаётся).

        Модель заметок (self.notes), текущая заметка и настройки остаются:
        они принадлежат приложению, а не окну. Сброс обязателен — иначе
        обработчики пережившего окно приложения (on_store_changed,
        _open_note) обращаются к уничтоженным виджетам (Gtk-CRITICAL и
        падение в GTK).
        """
        if self.sidebar_paned is not None:
            self.sidebar_paned.stop_animation()
        if self._open_idle_source:
            GLib.source_remove(self._open_idle_source)
            self._open_idle_source = 0
        if self._width_resync_source:
            GLib.source_remove(self._width_resync_source)
            self._width_resync_source = 0
        # Буфер уходит вместе с TextView (его подписки принадлежат окну).
        self.buffer = None
        # Явные присваивания (в C — последовательность `self->... = NULL`):
        # поле, объявленное в структуре, легко сверить с этим списком.
        self.text_view = None
        self.editor_box = None
        self.status_label = None
        self.stack = None
        self.selection = None
        self.sidebar_stack = None
        self.sidebar_toolbar = None
        self.content_area = None
        self.sidebar_paned = None
        self.header = None
        self.delete_button = None
        self.fullscreen_button = None
        self.fullscreen_exit_button = None
        self.title_label = None
        self.collapse_button = None
        self.toast_overlay = None
        self.font_dropdown = None
        self.line_tag = None
        # Полёты/выделение/диалоги, привязанные к окну, тоже забываем.
        self._hl_active = False
        self._hl_start_line = -1
        self._editor_margin = -1
        self.loading = False
        self._menu_note = None
        self.note_menu = None
        self.viewer_dialog = None
        self.viewer_title_label = None
        self.viewer_text_view = None
        self.rename_dialog = None
        self.info_dialog = None
        self._viewer_request = None
        self._save_error_dialog = None
        # Разрешение «закрыть без сохранения» относится к уходящему окну —
        # с ним же и сбрасывается (не должно пережить окно).
        self._force_close = False

    def on_window_destroy(self, window):
        # Уничтожение без close-request (выход приложения, принудительный
        # destroy): снимаем таймер анимации, чтобы он не работал с уже
        # уничтоженными виджетами, и забываем ссылки на виджеты окна.
        if window is self.window:
            self._reset_window_state()
            self.window = None
            # Окно ушло — флаг «закрыть без сохранения» и «висящий» диалог
            # ошибки больше не нужны (иначе они «залипали» бы на новом окне).
            self._force_close = False
            self._save_error_dialog = None
        elif window is self.prefs_window:
            # Окно настроек ушло — ссылка не должна оставаться (иначе
            # следующее on_preferences «present»-ит уничтоженный виджет).
            self.prefs_window = None
            self.prefs_fullscreen_button = None

    # ------------------------------------------------------- settings apply

    def _on_look_changed(self, obj, pspec):
        if Gdk.Display.get_default() is None:
            return
        self.themes.apply(
            self.settings.theme,
            self.settings.font_family,
            self.settings.font_size,
            self.settings.toolbar_size,
        )
        self.apply_line_tag_color()
        if self.sidebar_paned is not None:
            self.sidebar_paned.invalidate_floor()
        # CSS-провайдер перезагружен (шрифт/размер шапки/тема): GTK
        # пересчитает стили на следующем кадре; в средах без кадровых тиков
        # (headless/broadway) форсируем layout-проход окна, чтобы размер
        # шапки/шрифт применялись сразу. В обычном окне это безвредно:
        # размеры те же, что у родителя.
        if self.window is not None and self.window.get_width() > 0:
            self.window.queue_resize()
            self.window.allocate(
                self.window.get_width(), self.window.get_height(), -1, None
            )

    def _on_sidebar_position_changed(self, obj, pspec):
        if self.sidebar_paned is not None:
            self.sidebar_paned.invalidate_floor()
        self.apply_sidebar_position()
        self._update_collapse_icon()

    def _on_window_width_changed(self, window, _pspec):
        """Ресайз окна: полная ширина панели могла измениться.

        `notify::default-width` приходит ДО раскладки (get_width() ещё
        старый), поэтому пересчёт с фактической шириной — в idle после
        выделения; то же для колонки текста.
        """
        if self.sidebar_paned is not None and window is self.window:
            self.sidebar_paned.set_window_width(window.get_width())
            self.apply_editor_width()
            # После раскладки фактическая ширина окна может отличаться от
            # default-width (тайл/максимизация/ограничение экрана) —
            # пересчитать ещё раз по факту.
            self._schedule_width_resync()
        self._update_collapse_icon()

    def _schedule_width_resync(self):
        """Отложенный пересчёт ширины после раскладки окна (один раз)."""
        if self._width_resync_source:
            return
        self._width_resync_source = GLib.idle_add(self._width_resync_idle)

    def _width_resync_idle(self):
        self._width_resync_source = 0
        if self.window is None or self.sidebar_paned is None:
            return GLib.SOURCE_REMOVE
        width = self.window.get_width()
        if width > 0:
            self.sidebar_paned.set_window_width(width)
            self.apply_editor_width()
        self._update_collapse_icon()
        return GLib.SOURCE_REMOVE

    def _on_sidebar_width_changed(self, obj, pspec):
        self.apply_sidebar_width()
        self.apply_editor_width()

    def _on_sidebar_collapsed_changed(self, obj, pspec):
        self.apply_collapsed()
        # Свёрнутый сайдбар освобождает место: колонка текста может расти,
        # пока идёт анимация; поля не пересчитываются от промежуточных ширины.
        self.apply_editor_width()

    def _on_toolbar_changed(self, obj, pspec):
        if self.header is not None:
            self.update_controls()

    def _on_editor_width_changed(self, obj, pspec):
        self.apply_editor_width()

    def _on_editor_margins_changed(self, obj, pspec):
        self.apply_editor_margins()

    def _on_highlight_changed(self, obj, pspec):
        self.update_line_highlight()

    def _on_anim_duration_changed(self, obj, pspec):
        if self.sidebar_paned is not None:
            self.sidebar_paned.set_reveal_duration(
                self.settings.sidebar_animation_duration
            )

    def _on_detach_settings_changed(self, obj, pspec):
        """Настройка «откреплённое окно» изменилась — применить к открытому
        окну настроек сразу: transient_for = None (свободное окно) или
        главное окно (модальное по связи)."""
        if self.prefs_window is None:
            return
        self.prefs_window.set_transient_for(
            None if self.settings.detach_settings_window else self.window
        )

    def _on_detach_switch_changed(self, row, _pspec):
        """Переключатель в окне настроек: записать настройку в settings."""
        self.set_setting(SETTING_DETACH_SETTINGS_WINDOW, bool(row.get_active()))

    # Поля, которые пишутся в settings.json сразу: состояние окна/темы и
    # режим окна настроек не должны ждать таймера (при аварийном выходе
    # они уже сохранены); спины/комбо меняются серией и пишутся таймером.
    SETTINGS_IMMEDIATE = (
        "theme",
        "sidebar_collapsed",
        "detach_settings_window",
        "last_note",
    )
    # Задержка отложенной записи настроек, мс.
    SETTINGS_SAVE_DELAY_MS = 250

    def set_setting(self, key, value):
        """Задать настройку; запись в файл — сразу или по таймеру.

        `key` — int-идентификатор (SettingId, enum) или строковое имя поля
        (для тестов/совместимости); внутри всегда имя поля GObject.
        """
        key = field_name(key)
        setattr(self.settings, key, value)
        if key in self.SETTINGS_IMMEDIATE:
            self.flush_settings()
        elif not self._settings_source:
            self._settings_source = GLib.timeout_add(
                self.SETTINGS_SAVE_DELAY_MS, self._flush_settings_idle
            )

    # -------------------------------------------------------- sidebar/paned

    def apply_sidebar_position(self):
        if self.sidebar_paned is not None:
            self.sidebar_paned.set_sidebar_position(
                self.settings.sidebar_position
            )

    def apply_sidebar_width(self):
        if self.sidebar_paned is not None:
            self.sidebar_paned.set_sidebar_width(self.settings.sidebar_width)

    def on_toggle_sidebar(self, action, param):
        self.toggle_sidebar()

    def toggle_sidebar(self):
        # Состояние сайдбара живёт в двух местах: настройка
        # sidebar_collapsed и реальное состояние split view. Расхождение
        # между ними (после ресайза окна libadwaita сама меняет collapsed)
        # ломало переключение — переключаемся от РЕАЛЬНОГО состояния.
        if self.sidebar_paned is None:
            return
        # Перед изменением раскладки сохраняем текущую заметку: сворачивание
        # сайдбара меняет ширину редактора, и несохранённые правки не должны
        # зависеть от того, успели ли сработать другие действия. При ошибке
        # записи — диалог, состояние сайдбара не меняется (как в других
        # действиях, меняющих раскладку).
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        # Виден сейчас → collapsed=True (свернуть); скрыт → False (развернуть).
        self.set_setting(
            SETTING_SIDEBAR_COLLAPSED, self.sidebar_paned.get_reveal()
        )
        self.sidebar_paned.set_reveal_duration(
            self.settings.sidebar_animation_duration
        )

    def _collapse_icon_name(self, revealed):
        """Иконка кнопки сайдбара по состоянию и стороне панели.

        В иконочной теме GNOME есть `sidebar-show-symbolic` (закрытая панель)
        и `sidebar-show-right-symbolic` (зеркальная — для правой панели);
        обе используются по состоянию/стороне. Если их нет — стрелка по
        стороне: на правой панели «развёрнут» — вправо, на левой — влево.
        """
        right_side = self.settings.sidebar_position == "right"
        display = Gdk.Display.get_default()
        if display is not None:
            try:
                theme = Gtk.IconTheme.get_for_display(display)
                if revealed:
                    icon = ("go-next-symbolic" if right_side
                            else "go-previous-symbolic")
                else:
                    icon = "sidebar-show-symbolic"
                    if right_side and theme.has_icon(
                            "sidebar-show-right-symbolic"):
                        icon = "sidebar-show-right-symbolic"
                return icon
            except GLib.Error:
                pass
        if revealed:
            return "go-next-symbolic" if right_side else "go-previous-symbolic"
        return "go-previous-symbolic" if right_side else "go-next-symbolic"

    def _update_collapse_icon(self):
        if self.collapse_button is None:
            return
        revealed = (
            self.sidebar_paned.get_reveal()
            if self.sidebar_paned is not None
            else not self.settings.sidebar_collapsed
        )
        self.collapse_button.set_icon_name(self._collapse_icon_name(revealed))

    def apply_collapsed(self, animate=True):
        if self.sidebar_paned is None:
            return
        self.sidebar_paned.set_reveal(
            not self.settings.sidebar_collapsed, animate=animate
        )
        self._update_collapse_icon()

    def update_controls(self):
        if self.header is None:
            return
        self.header.set_visible(bool(self.settings.show_toolbar))
        self._update_fullscreen_exit_button()

    def apply_editor_width(self):
        """Поля колонки текста по пресету.

        Ширина берётся у фактической панели редактора, когда он уже показан
        (это точнее «окна минус настройка»: в узком окне сайдбар может
        оказаться свёрнут, и настройка тогда ничего не значит). Пока редактор
        ещё не разложен, считаем от окна и настроенной ширины сайдбара.
        """
        if self.editor_box is None or self.sidebar_paned is None:
            return
        width = self.sidebar_paned.actual_editor_width()
        if width <= 0:
            window = self.window.get_width() if self.window is not None else 0
            width = self.sidebar_paned.editor_width_for(
                window,
                self.settings.sidebar_width,
                self.settings.sidebar_collapsed,
            )
        self.set_editor_margin(
            editor_column_margins(
                width, self.settings.editor_width, self.settings.editor_margins
            )
        )

    def on_editor_allocated(self, width):
        """Смена ширины редактора (ресайз окна, сайдбар)."""
        self.set_editor_margin(editor_column_margins(
            width, self.settings.editor_width, self.settings.editor_margins
        ))

    def set_editor_margin(self, margin):
        """Поля КОЛОНКИ текста (слева/справа от текста, внутри окна редактора).

        Ставятся margin'ами TextView (`set_left_margin`/`set_right_margin`),
        а не контейнера: рамка редактора остаётся на всю ширину, скроллбар и
        счётчик — у правого края окна и не двигаются с колонкой.
        """
        if margin != self._editor_margin:
            self._editor_margin = margin
            self.apply_editor_text_margins()

    def apply_editor_text_margins(self):
        """Собрать поля TextView из колонки + внутренних/внешних отступов.

        Единая точка: поля колонки (`_editor_margin`), внутренний отступ
        текста (EDITOR_MARGIN_INNER, настройка «Отступы») и внешний
        (EDITOR_MARGIN_OUTER — вертикальные поля от края окна; по бокам он не
        нужен, иначе скроллбар отъедет от правого края).
        """
        if self.text_view is None:
            return
        inner = info.EDITOR_MARGIN_INNER if self.settings.editor_margins else 0
        outer = info.EDITOR_MARGIN_OUTER if self.settings.editor_margins else 0
        column = max(0, self._editor_margin)
        self.text_view.set_left_margin(column + inner)
        self.text_view.set_right_margin(column + inner)
        self.text_view.set_top_margin(inner + outer)
        self.text_view.set_bottom_margin(inner + outer)

    def apply_editor_margins(self):
        if self.text_view is None or self.editor_box is None:
            return
        # Поля по бокам считаются от отступов: без пересчёта пресет ширины
        # оставался бы посчитанным для старого режима отступов.
        self.apply_editor_width()
        self.apply_editor_text_margins()

    def on_main_key_pressed(self, controller, keyval, keycode, state):
        """Esc в полноэкранном режиме выходит из него (не закрывая окно).

        В обычном режиме Esc не обрабатывается: окно не закрываем, диалоги
        (модальные) ловят Esc сами; текстовый редактор Esc не использует.
        """
        if keyval == Gdk.KEY_Escape and self.window is not None:
            if self.window.is_fullscreen():
                self.window.unfullscreen()
                self._update_fullscreen_exit_button()
                return True
        return False

    def on_fullscreen_exit_clicked(self, *_args):
        """Плавающая кнопка выхода из полноэкранного режима."""
        if self.window is not None and self.window.is_fullscreen():
            self.window.unfullscreen()
            self._update_fullscreen_exit_button()

    def _update_fullscreen_exit_button(self):
        """Показать кнопку выхода только в fullscreen при скрытой шапке."""
        button = self.fullscreen_exit_button
        if button is None:
            return
        window = self.window
        hidden_toolbar = not bool(self.settings.show_toolbar)
        visible = (
            window is not None
            and window.is_fullscreen()
            and hidden_toolbar
        )
        button.set_visible(visible)

    def on_fullscreen_clicked(self, *_args):
        self.toggle_fullscreen()

    def _on_fullscreen_icon_changed(self, window, _pspec):
        if self.fullscreen_button is not None:
            self.fullscreen_button.set_icon_name(
                ICON_FULLSCREEN_RESTORE if window.is_fullscreen() else ICON_FULLSCREEN
            )
        self._update_fullscreen_exit_button()

    def on_title_clicked(self, *_args):
        self.deselect_note()

    def _on_dialog_close_clicked(self, _button, dialog):
        dialog.close()

    def toast(self, text):
        if self.toast_overlay is not None:
            self.toast_overlay.add_toast(Adw.Toast.new(text))

    # ------------------------------------------------------ line highlight

    def apply_line_tag_color(self):
        if self.line_tag is None:
            return
        self.line_tag.props.background_rgba = line_highlight_rgba(self.settings.theme)

    def _on_cursor_changed(self, buf, pspec):
        self.update_line_highlight()

    def update_line_highlight(self):
        buf = self.buffer
        if buf is None:
            return
        if (
            not self.settings.highlight_current_line
            or self.current is None
            or self.loading
        ):
            self.clear_line_highlight()
            return
        it = buf.get_iter_at_mark(buf.get_insert())
        start = it.copy()
        start.set_line_offset(0)
        end = it.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        if self._hl_active and self._hl_start_line == start.get_line():
            return
        self.clear_line_highlight()
        buf.apply_tag(self.line_tag, start, end)
        self._hl_active = True
        self._hl_start_line = start.get_line()

    def clear_line_highlight(self):
        if not self._hl_active:
            return
        self._hl_active = False
        if self.buffer is not None and self.line_tag is not None:
            start = self.buffer.get_start_iter()
            end = self.buffer.get_end_iter()
            self.buffer.remove_tag(self.line_tag, start, end)

    # ---------------------------------------------------------------- window

    def build_window(self):
        # Страховка: если окно живое, второе не создаём (иначе два главных
        # окна и обработчики над одной моделью заметок).
        if self.window is not None:
            return
        # Новое окно — новый цикл закрытия: флаг «закрыть без сохранения»
        # от прошлого окна не должен действовать на него.
        self._force_close = False
        # Окно могло быть закрыто и уничтожено, а приложение — живо (например,
        # открыто окно настроек): ссылки на виджеты прошлого окна уже мертвы,
        # их нельзя оставлять — иначе следующий _open_note/on_store_changed
        # дёрнет уничтоженные объекты (падение). Сбрасываем весь виджет-стейт;
        # модель заметок (self.notes) и self.current живут дольше окна.
        self._reset_window_state()
        win = Adw.ApplicationWindow(
            application=self,
            title=info.APP_NAME,
            default_width=info.WINDOW_DEFAULT_WIDTH,
            default_height=info.WINDOW_DEFAULT_HEIGHT,
        )
        win.add_css_class(APP_CLASS_WINDOW)
        # Содержимое верхней шапки не должно выезжать за её границы:
        # в libadwaita 1.7 HeaderBar по умолчанию расширяется на ±1 px
        # (под кнопки управления окном), а во вложенном сайдбаре это даёт
        # «выступ» за левый край. Ограничиваем ширину шапки её контейнером.
        win.connect("close-request", self.on_close_request)
        win.connect("notify::fullscreened", self._update_window_shape)
        win.connect("notify::maximized", self._update_window_shape)
        win.connect("notify::default-width", self._on_window_width_changed)
        self.window = win

        self.title_label = Gtk.Label(label=info.APP_NAME, css_classes=["title-3"])

        new_button = Gtk.Button(
            icon_name="document-new-symbolic",
            tooltip_text="Новая заметка (Ctrl+N)",
            action_name="app.new-note",
        )
        self.delete_button = Gtk.Button(
            icon_name="user-trash-symbolic",
            tooltip_text="Удалить заметку",
            action_name="app.delete-note",
            sensitive=False,
        )
        export_button = Gtk.Button(
            icon_name="document-print-symbolic",
            tooltip_text="Экспорт в PDF (Ctrl+P)",
            action_name="app.export-pdf",
        )
        prefs_button = Gtk.Button(
            icon_name="preferences-system-symbolic",
            tooltip_text="Настройки (Ctrl+,)",
            action_name="app.preferences",
        )
        fullscreen_button = Gtk.Button(
            icon_name=ICON_FULLSCREEN,
            tooltip_text="На весь экран (F11)",
        )
        open_button = Gtk.MenuButton(
            icon_name="document-open-symbolic",
            tooltip_text="Открыть файл (Ctrl+O)",
        )
        open_menu = Gio.Menu()
        open_menu.append("Открыть файл…", "app.open-file")
        open_menu.append("Папка заметок", "app.open-notes-dir")
        open_button.set_menu_model(open_menu)
        fullscreen_button.connect("clicked", self.on_fullscreen_clicked)
        self.fullscreen_button = fullscreen_button
        win.connect("notify::fullscreened", self._on_fullscreen_icon_changed)

        # Единственная кнопка сворачивания/разворачивания — слева в шапке окна.
        self.collapse_button = Gtk.Button(
            icon_name=self._collapse_icon_name(
                not self.settings.sidebar_collapsed
            ),
            tooltip_text="Показать/скрыть список заметок",
            action_name="app.toggle-sidebar",
        )

        # Шапка окна: слева кнопка сайдбара, затем название и кнопки справа.
        self.header = Adw.HeaderBar()
        self.header.add_css_class(APP_CLASS_MAIN_HEADER)
        self.header.props.show_back_button = False
        # Кнопки управления окном — только здесь, справа. Слева libadwaita
        # сам рисует «зеркальный» WindowControls (кружки как у кнопок окна),
        # когда панель стоит справа — его убираем.
        self.header.props.show_start_title_buttons = False
        self.header.props.show_end_title_buttons = True
        self.header.set_title_widget(self.title_label)
        self.header.pack_start(self.collapse_button)
        self.header.pack_end(prefs_button)
        self.header.pack_end(open_button)
        self.header.pack_end(export_button)
        self.header.pack_end(fullscreen_button)
        self.header.pack_end(self.delete_button)
        self.header.pack_end(new_button)

        self.sidebar_toolbar = self.build_sidebar()
        self.content_area = self.build_content()

        self.sidebar_paned = SidebarSplit(
            animation_duration=self.settings.sidebar_animation_duration
        )
        self.sidebar_paned.set_window_width(
            win.get_width() or info.WINDOW_DEFAULT_WIDTH
        )
        self.sidebar_paned.set_sidebar_widget(self.sidebar_toolbar)
        self.sidebar_paned.set_content_widget(self.content_area)
        self.apply_sidebar_position()
        self.apply_sidebar_width()
        self.apply_collapsed(animate=False)

        root = Adw.ToolbarView()
        root.add_top_bar(self.header)
        # Область содержимого: панель + плавающая кнопка выхода из
        # полноэкранного режима (видима только в fullscreen с СКРЫТОЙ верхней
        # панелью — иначе кнопку в скрытой шапке не нажать).
        content_overlay = Gtk.Overlay()
        content_overlay.set_child(self.sidebar_paned.widget)
        self.fullscreen_exit_button = Gtk.Button(
            icon_name=ICON_FULLSCREEN_RESTORE,
            tooltip_text="Выйти из полноэкранного режима (Esc / F11)",
            css_classes=[APP_CLASS_FULLSCREEN_EXIT],
            halign=Gtk.Align.END,
            valign=Gtk.Align.START,
            margin_end=14,
            margin_top=14,
            visible=False,
        )
        self.fullscreen_exit_button.connect(
            "clicked", self.on_fullscreen_exit_clicked
        )
        content_overlay.add_overlay(self.fullscreen_exit_button)
        root.set_content(content_overlay)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(root)
        win.set_content(self.toast_overlay)

        # Esc на главном окне: в полноэкранном режиме — выйти из него
        # (стандартный жест GNOME); в обычном режиме Esc окно НЕ закрывает
        # и не мешает диалогам (они ловят Esc сами, как модальные).
        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self.on_main_key_pressed)
        win.add_controller(key_controller)

        self.update_controls()
        self.apply_editor_margins()
        self.apply_line_tag_color()

    def build_sidebar(self):
        self.selection = Gtk.MultiSelection(model=self.notes)
        self.selection.connect("selection-changed", self.on_selection_changed)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self.on_item_setup)
        factory.connect("bind", self.on_item_bind)
        factory.connect("unbind", self.on_item_unbind)

        list_view = Gtk.ListView(model=self.selection, factory=factory)

        scrolled = Gtk.ScrolledWindow(
            vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER
        )
        # Верхний отступ не нужен: тело списка начинается сразу под шапкой
        # («Мои заметки»). Раньше margin_top(4) давал горизонтальную полосу
        # фона, наезжавшую на нижний край шапки.
        scrolled.set_margin_start(4)
        scrolled.set_margin_end(4)
        scrolled.set_child(list_view)

        # При пустом списке сайдбар остаётся просто пустым: подсказка «Пока
        # пусто» из него убрана (пользователь: «зачем такая подсказка в
        # сайдбаре? типа их две, мешает») — приглашение «Нет заметок /
        # Создать заметку» живёт только в центре редактора (stack "empty").
        # Стек оставлен с единственной страницей "list", чтобы `sidebar_stack`
        # и `on_store_changed`/тесты работали единообразно.
        self.sidebar_stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE
        )
        self.sidebar_stack.add_named(scrolled, "list")

        sidebar_header = Adw.HeaderBar()
        sidebar_header.props.show_back_button = False
        # Управление окном и сворачивание — только в главной верхней панели.
        sidebar_header.props.show_start_title_buttons = False
        sidebar_header.props.show_end_title_buttons = False
        title_button = Gtk.Button(css_classes=["flat"])
        title_button.set_cursor_from_name("pointer")
        title_button.set_tooltip_text("Закрыть открытую заметку")
        title_button.set_child(
            Gtk.Label(label=SIDEBAR_TITLE, css_classes=["title-3"])
        )
        title_button.connect("clicked", self.on_title_clicked)
        sidebar_header.set_title_widget(title_button)

        toolbar = Adw.ToolbarView()
        toolbar.add_css_class(APP_CLASS_SIDEBAR)
        # Шапка не должна выходить за край сайдбара ни на пиксель:
        # явно запрещаем ей расширяться и выставляем её ширину по контейнеру.
        sidebar_header.set_hexpand(False)
        sidebar_header.set_size_request(-1, -1)
        toolbar.add_top_bar(sidebar_header)
        toolbar.set_content(self.sidebar_stack)
        return toolbar

    def build_content(self):
        self.buffer = Gtk.TextBuffer()
        self.buffer.connect("changed", self.on_buffer_changed)

        self.line_tag = self.buffer.create_tag("current-line-highlight")
        self.buffer.connect("notify::cursor-position", self._on_cursor_changed)

        self.text_view = Gtk.TextView(
            buffer=self.buffer, wrap_mode=Gtk.WrapMode.WORD_CHAR
        )
        scroll_controller = Gtk.EventControllerScroll(
            flags=Gtk.EventControllerScrollFlags.VERTICAL
        )
        scroll_controller.connect("scroll", self.on_text_scroll)
        self.text_view.add_controller(scroll_controller)

        # Прокрутка: вертикальный скроллбар — всегда у правого края области
        # редактора (и окна), горизонтальный не нужен (перенос слов). Полоса
        # показывается только когда есть что прокручивать (AUTOMATIC), а
        # overlay-индикатор (режим по умолчанию в GTK4) не отнимает ширину
        # текста при появлении/исчезновении.
        scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_child(self.text_view)

        # Счётчик — внизу СПРАВА у правого края области редактора (не внутри
        # колонки текста): он вне прокручиваемой области и не зависит от
        # ширины колонки/пресета.
        self.status_label = Gtk.Label(
            xalign=1.0, halign=Gtk.Align.END,
            css_classes=["dim-label", "caption"],
        )
        self.status_label.set_margin_top(2)
        self.status_label.set_margin_bottom(4)
        self.status_label.set_margin_end(10)

        # Внешняя «рамка» редактора — на всю ширину (без полей колонки):
        # поля колонки ставятся полям ТЕКСТА (text_view), поэтому и скроллбар,
        # и счётчик остаются у правого края окна при любом пресете ширины.
        self.editor_box = EditorPane(on_width=self.on_editor_allocated)
        self.editor_box.add_css_class(APP_CLASS_EDITOR)
        self.editor_box.append(scrolled)
        self.editor_box.append(self.status_label)
        self.editor_box.track_scrolled(scrolled)

        empty_page = Adw.StatusPage(
            icon_name="document-new-symbolic",
            title="Нет заметок",
            description="Создайте новую заметку, чтобы начать писать",
        )
        new_button = Gtk.Button(
            label="Создать заметку",
            action_name="app.new-note",
            halign=Gtk.Align.CENTER,
            css_classes=["pill", "suggested-action"],
        )
        empty_page.set_child(new_button)

        # Третье состояние: заметки есть, но ничего не открыто — пустой фон.
        idle_page = Gtk.Box()
        idle_page.add_css_class(APP_CLASS_IDLE)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(empty_page, "empty")
        self.stack.add_named(idle_page, "idle")
        self.stack.add_named(self.editor_box, "editor")
        self.stack.set_visible_child_name("empty")
        return self.stack

    # ------------------------------------------------------- preferences UI

    def build_preferences_window(self):
        page = Adw.PreferencesPage(
            title="Общие", icon_name="preferences-system-symbolic"
        )

        # --- Внешний вид
        group_looks = Adw.PreferencesGroup(title="Внешний вид")

        theme_row = self._combo_row(
            SETTING_THEME,
            "Цветовая тема",
            "Перекрашивает всё приложение на лету",
        )
        theme_row.connect("notify::selected", self.on_choice_row_changed, SETTING_THEME)
        group_looks.add(theme_row)

        self.font_list = list_fonts()
        # Текущий шрифт может не отдаваться системой (настройки перенесены):
        # добавляем его в список, чтобы DropDown показывал реальное значение,
        # а не молча первый пункт.
        if self.settings.font_family and self.settings.font_family not in self.font_list:
            self.font_list.insert(0, self.settings.font_family)
        font_model = Gtk.StringList()
        for name in self.font_list:
            font_model.append(name)
        self.font_dropdown = Gtk.DropDown(
            model=font_model, enable_search=True, hexpand=True
        )
        self.font_dropdown.set_selected(
            self.font_list.index(self.settings.font_family)
            if self.settings.font_family in self.font_list
            else 0
        )
        self.font_dropdown.connect("notify::selected", self._on_font_row_changed)
        font_row = Adw.ActionRow(
            title="Шрифт", subtitle="Шрифт области редактирования"
        )
        font_row.add_suffix(self.font_dropdown)
        font_row.set_activatable_widget(self.font_dropdown)
        group_looks.add(font_row)

        size_spin = self._spin(SETTING_FONT_SIZE)
        size_row = Adw.ActionRow(
            title="Размер шрифта",
            subtitle=f"От {FONT_MIN} до {FONT_MAX} pt",
        )
        size_row.add_suffix(size_spin)
        size_row.set_activatable_widget(size_spin)
        group_looks.add(size_row)

        # --- Макет
        group_layout = Adw.PreferencesGroup(title="Макет")

        sidebar_row = self._combo_row(
            SETTING_SIDEBAR_POSITION,
            "Расположение сайдбара",
            "Список заметок относительно редактора",
        )
        sidebar_row.connect("notify::selected", self.on_choice_row_changed,
                            SETTING_SIDEBAR_POSITION)
        group_layout.add(sidebar_row)

        sidebar_width_spin = self._spin(SETTING_SIDEBAR_WIDTH)
        sidebar_width_row = Adw.ActionRow(
            title="Ширина сайдбара",
            subtitle="Ширина списка заметок",
        )
        sidebar_width_row.add_suffix(sidebar_width_spin)
        sidebar_width_row.set_activatable_widget(sidebar_width_spin)
        group_layout.add(sidebar_width_row)

        # Длительность анимации сворачивания/разворота — рядом с шириной
        # сайдбара: это его поведение (диапазон 100–1000 мс, шаг 50).
        anim_duration_spin = self._spin(SETTING_SIDEBAR_ANIMATION_DURATION)
        anim_duration_row = Adw.ActionRow(
            title="Длительность анимации сайдбара",
            subtitle=f"В миллисекундах ({ANIMATION_MIN}–{ANIMATION_MAX})",
        )
        anim_duration_row.add_suffix(anim_duration_spin)
        anim_duration_row.set_activatable_widget(anim_duration_spin)
        group_layout.add(anim_duration_row)

        toolbar_switch = Adw.SwitchRow(
            title="Панель инструментов",
            subtitle="Показывать верхнюю панель с кнопками",
        )
        toolbar_switch.set_active(self.settings.show_toolbar)
        toolbar_switch.connect(
            "notify::active", self._on_toolbar_switch_changed
        )
        group_layout.add(toolbar_switch)

        toolbar_size_row = self._combo_row(
            SETTING_TOOLBAR_SIZE,
            "Размер панели",
            "Толщина верхней панели инструментов",
        )
        toolbar_size_row.connect("notify::selected", self.on_choice_row_changed,
                                 SETTING_TOOLBAR_SIZE)
        group_layout.add(toolbar_size_row)

        # --- Редактор
        group_editor = Adw.PreferencesGroup(title="Редактор")

        width_row = self._combo_row(
            SETTING_EDITOR_WIDTH,
            "Ширина колонки текста",
            "Доля ширины редактора, занятая текстом",
        )
        width_row.connect("notify::selected", self.on_choice_row_changed,
                          SETTING_EDITOR_WIDTH)
        group_editor.add(width_row)

        margins_switch = Adw.SwitchRow(
            title="Отступы",
            subtitle="Поля вокруг текста в редакторе",
        )
        margins_switch.set_active(self.settings.editor_margins)
        margins_switch.connect(
            "notify::active", self._on_margins_switch_changed
        )
        group_editor.add(margins_switch)

        highlight_switch = Adw.SwitchRow(
            title="Подсветка текущей строки",
            subtitle="Выделять строку, где стоит курсор",
        )
        highlight_switch.set_active(self.settings.highlight_current_line)
        highlight_switch.connect(
            "notify::active", self._on_highlight_switch_changed
        )
        group_editor.add(highlight_switch)

        # --- Приложение
        group_app = Adw.PreferencesGroup(title="Приложение")

        install_switch = Adw.SwitchRow(
            title="Установить в GNOME",
            subtitle="Пункт меню и команда graphiten",
        )
        # Начальная синхронизация переключателя с действием — под флагом
        # удержания, чтобы notify::active не запускал установку при сборке.
        prev_install_switch = self.install_switch
        self.install_switch = install_switch
        self._sync_install_switch(
            self.install_action.get_state().get_boolean()
        )
        self.install_switch = prev_install_switch
        install_switch.set_sensitive(installer.available())
        install_switch.set_subtitle(
            "Пункт меню и команда graphiten"
            if installer.available()
            else "Доступно в версии, запущенной из папки проекта"
        )
        install_switch.connect(
            "notify::active", self.on_install_switch_changed
        )
        group_app.add(install_switch)
        self.install_switch = install_switch

        browse_button = Gtk.Button(
            label="Открыть папку заметок",
            valign=Gtk.Align.CENTER,
        )
        browse_button.connect("clicked", self.on_open_notes_dir)
        browse_row = Adw.ActionRow(
            title="Папка заметок",
            subtitle=info.notes_dir(),
        )
        browse_row.add_suffix(browse_button)
        browse_row.set_activatable_widget(browse_button)
        group_app.add(browse_row)

        page.add(group_looks)
        page.add(group_layout)
        page.add(group_editor)
        page.add(group_app)

        # --- Дополнительно
        group_advanced = Adw.PreferencesGroup(title="Дополнительно")
        detach_switch = Adw.SwitchRow(
            title="Откреплённое окно настроек",
            subtitle="Открывать настройки в отдельном окне",
        )
        detach_switch.set_active(self.settings.detach_settings_window)
        detach_switch.connect("notify::active", self._on_detach_switch_changed)
        group_advanced.add(detach_switch)

        page.add(group_advanced)

        # Закреплено ли окно настроек за главным (иначе — отдельное окно).
        transient_for = None if self.settings.detach_settings_window else self.window
        win = Adw.ApplicationWindow(
            application=self,
            transient_for=transient_for,
            title="Настройки",
            default_width=info.PREFS_WINDOW_WIDTH,
            default_height=info.PREFS_WINDOW_HEIGHT,
        )
        # Обычное немодальное окно приложения (дефолты Adw.ApplicationWindow):
        # можно разворачивать, менять размер, у него своя шапка с закрытием.
        win.add_css_class(APP_CLASS_PREFS_WINDOW)

        win.connect("close-request", self.on_prefs_close)
        win.connect("notify::fullscreened", self._update_window_shape)
        win.connect("notify::maximized", self._update_window_shape)
        self.prefs_window = win

        fullscreen_button = Gtk.Button(
            icon_name=ICON_FULLSCREEN,
            tooltip_text="На весь экран (F11)",
        )

        fullscreen_button.connect("clicked", self.on_prefs_fullscreen_clicked)
        win.connect("notify::fullscreened", self._on_prefs_fullscreened)
        self.prefs_fullscreen_button = fullscreen_button

        header = Adw.HeaderBar()
        # Без «мёртвой» кнопки назад (тот же случай, что и в главном окне).
        header.props.show_back_button = False
        header.set_title_widget(
            Gtk.Label(label="Настройки", css_classes=["title-3"])
        )
        header.pack_end(fullscreen_button)

        scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scrolled.set_child(page)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(scrolled)
        win.set_content(toolbar)

        # Esc и F11 как обычные окна приложения
        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self.on_prefs_key_pressed)
        win.add_controller(key_controller)

    # --------------------------------------------------- виджеты настроек

    def _combo_row(self, field, title, subtitle):
        """ComboRow из таблицы выборов: подписи/идентификаторы в одном месте."""
        options = choices_for(field)
        model = Gtk.StringList()
        for _ident, label in options:
            model.append(label)
        row = Adw.ComboRow(title=title, subtitle=subtitle, model=model)
        ids = [ident for ident, _label in options]
        current = getattr(self.settings, field_name(field))
        row.set_selected(ids.index(current) if current in ids else 0)
        return row

    def _spin(self, field):
        """SpinButton в границах поля из общей таблицы настроек."""
        spec = spec_for(field)
        low, high = spec["range"]
        step = spec.get("step", 1)
        spin = Gtk.SpinButton.new_with_range(low, high, step)
        spin.set_value(getattr(self.settings, field_name(field)))
        spin.set_numeric(True)
        spin.set_width_chars(4)
        spin.connect("value-changed", self.on_spin_changed, field)
        return spin

    def on_choice_row_changed(self, row, _pspec, field):
        options = choices_for(field)
        index = row.get_selected()
        if 0 <= index < len(options):
            self.set_setting(field, options[index][0])

    def on_spin_changed(self, spin, field):
        self.set_setting(field, int(spin.get_value()))

    def _on_font_row_changed(self, dropdown, pspec):
        index = dropdown.get_selected()
        if 0 <= index < len(self.font_list):
            self.set_setting(SETTING_FONT_FAMILY, self.font_list[index])

    def _on_toolbar_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_SHOW_TOOLBAR, bool(row.get_active()))

    def _on_margins_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_EDITOR_MARGINS, bool(row.get_active()))

    def _on_highlight_switch_changed(self, row, _pspec):
        self.set_setting(SETTING_HIGHLIGHT_CURRENT_LINE, bool(row.get_active()))

    def on_install_switch_changed(self, row, _pspec):
        """Переключатель в настройках: одно действие `install-state`."""
        if self._install_guard:
            return
        want = bool(row.get_active())
        if want != self.install_action.get_state().get_boolean():
            self.install_action.activate(None)

    def on_open_notes_dir(self, *_args):
        try:
            Gio.AppInfo.launch_default_for_uri(
                GLib.filename_to_uri(info.notes_dir(), None), None
            )
        except GLib.Error as exc:
            self.toast(f"Не удалось открыть папку: {exc.message}")

    # Схема URI: буквы/цифры/«+»/«-»/«.» в начале, затем «://».
    URI_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")

    def open_file_external(self, target):
        """Открыть файл/URI системным приложением по умолчанию.

        Строка считается URI только если она похожа на URI схемой
        (`http://…`, `file:///…`) И НЕ является существующим путём на диске:
        файл с именем `a://b.md` (двоеточие и слэши в имени — легальны в
        POSIX) должен открываться как файл.
        """
        try:
            is_uri = (
                isinstance(target, str)
                and self.URI_SCHEME.match(target) is not None
                and not os.path.exists(target)
            )
            uri = target if is_uri else GLib.filename_to_uri(target, None)
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error as exc:
            self.toast(f"Не удалось открыть файл: {exc.message}")

    @staticmethod
    def _file_path(source):
        """Путь файла из Gio.File / URI (`file:///…`) / строки-пути.

        Возвращает None для не-локальных файлов (gvfs и т.п.): локального
        пути у них нет (get_path() → None), но есть URI — открываем его
        системным приложением.
        """
        if isinstance(source, Gio.File):
            try:
                return source.get_path()
            except (GLib.Error, ValueError, AttributeError):
                # Битый/нелокальный Gio.File: локального пути нет.
                return None
        if isinstance(source, str) and source.startswith("file://"):
            try:
                return Gio.File.new_for_uri(source).get_path()
            except (GLib.Error, ValueError, AttributeError):
                return None
        return source

    def open_file_in_viewer(self, source):
        """Открыть файл: текст/код — во встроенном просмотрщике, остальное —
        системным приложением. Принимает Gio.File (из GIO) или путь."""
        # Модальный просмотрщик забирает фокус у редактора: сохраняем заметку
        # до открытия, чтобы правки не ждали таймера автосохранения.
        ok, error = self.save_current()
        if not ok:
            self.toast(f"Не удалось сохранить заметку: {error or 'ошибка записи'}")
        path = self._file_path(source)
        if path is None:
            uri = source.get_uri() if isinstance(source, Gio.File) else None
            if uri:
                self.open_file_external(uri)
            else:
                self.toast("Не удалось открыть файл")
            return
        if not os.path.isfile(path):
            self.toast(f"Файл не найден: {os.path.basename(path)}")
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in TEXT_VIEWER_EXTS:
            self.open_text_file_viewer(path)
        else:
            self.open_file_external(path)

    def open_text_file_viewer(self, file_path):
        """Открыть файл в просмотрщике, прочитав его асинхронно.

        Чтение идёт через `Gio.File.load_contents_async` (в C —
        `g_file_load_contents_async` + `GAsyncReadyCallback`): большой файл
        не задерживает главный поток. Диалог строится только после того,
        как текст пришёл.
        """
        if self.window is None:
            return
        if not os.path.isfile(file_path):
            self.toast(f"Файл не найден: {os.path.basename(file_path)}")
            return
        # Запрос при открытом просмотрщике заменяет его (содержимое и
        # заголовок): иначе второй файл (`graphiten a.md b.md`, повторный
        # Ctrl+O) терялся бы молча.
        self._viewer_request = file_path
        self._read_text_file_async(file_path, self._on_viewer_loaded)

    def _read_text_file_async(self, file_path, callback):
        """Прочитать текст файла в фоне и вернуть его в основной цикл.

        `callback(file_path, content)` вызывается и при ошибке (content=None),
        чтобы вызывающий снял свой guard; тост показывает этот же метод.
        """
        file = Gio.File.new_for_path(file_path)
        file.load_contents_async(
            None, partial(self._on_load_contents_ready,
                          file_path=file_path, callback=callback)
        )

    def _on_load_contents_ready(self, source, result, file_path, callback):
        """Файл прочитан асинхронно (в C — GAsyncReadyCallback + user_data)."""
        try:
            ok, data, _etag = source.load_contents_finish(result)
        except GLib.Error as exc:
            callback(file_path, None)
            self.toast(f"Не удалось прочитать файл: {exc.message}")
            return
        if not ok:
            callback(file_path, None)
            return
        # Терпимое декодирование: битая кодировка не должна скрывать текст.
        # Сначала пробуем строгий UTF-8 (обычный случай без U+FFFD), затем —
        # замена битых байтов на U+FFFD (разметка .md при этом всё равно
        # накладывается: смещения считаются по символам, U+FFFD — один
        # символ; важно не отключать markdown из-за одного битого байта).
        raw = bytes(data)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", "replace")
        callback(file_path, text)

    def _on_viewer_loaded(self, file_path, content):
        """Текст файла прочитан: показать, если запрос ещё актуален.

        Два быстрых запроса (`a.md`, затем `b.py`) завершаются в любом
        порядке; показать нужно последний. Устаревший ответ отбрасывается.
        """
        if file_path != self._viewer_request:
            return
        self._viewer_request = None
        if content is None or self.window is None:
            return
        if self.viewer_dialog is not None:
            self._fill_viewer_dialog(file_path, content)
        else:
            self._build_viewer_dialog(file_path, content)

    def _on_viewer_closed(self, dialog):
        """Просмотрщик закрыт: ссылки на его виджеты больше не действительны."""
        if self.viewer_dialog is dialog:
            self.viewer_dialog = None
            self.viewer_title_label = None
            self.viewer_text_view = None

    def _build_viewer_dialog(self, file_path, content):
        """Построить и показать диалог просмотрщика с готовым текстом."""
        dialog = Adw.Dialog(
            content_width=info.VIEWER_DIALOG_WIDTH,
            content_height=info.VIEWER_DIALOG_HEIGHT,
        )
        self.viewer_dialog = dialog
        dialog.connect("closed", self._on_viewer_closed)

        header_bar = Adw.HeaderBar()
        header_bar.props.show_start_title_buttons = False
        header_bar.props.show_end_title_buttons = False
        title_label = Gtk.Label(
            label=os.path.basename(file_path),
            css_classes=["title-3"],
            ellipsize=Pango.EllipsizeMode.MIDDLE,
        )
        header_bar.set_title_widget(title_label)
        close_button = Gtk.Button(label="Закрыть", css_classes=["flat"])
        close_button.connect("clicked", self._on_dialog_close_clicked, dialog)
        header_bar.pack_end(close_button)

        text_view = Gtk.TextView(editable=False, cursor_visible=False)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.add_css_class(APP_CLASS_REFERENCE)
        text_view.set_margin_start(info.VIEWER_MARGIN_X)
        text_view.set_margin_end(info.VIEWER_MARGIN_X)
        text_view.set_top_margin(info.VIEWER_MARGIN_Y)
        text_view.set_bottom_margin(info.VIEWER_MARGIN_Y)

        scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scrolled.set_child(text_view)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header_bar)
        toolbar.set_content(scrolled)
        dialog.set_child(toolbar)
        self.viewer_title_label = title_label
        self.viewer_text_view = text_view
        self._fill_viewer_dialog(file_path, content)
        dialog.present(self.window)

    def _fill_viewer_dialog(self, file_path, content):
        """Заполнить открытый просмотрщик: заголовок, моно-класс, текст."""
        title_label = self.viewer_title_label
        text_view = self.viewer_text_view
        if title_label is None or text_view is None:
            return
        title_label.set_text(os.path.basename(file_path))
        ext = os.path.splitext(file_path)[1].lower()
        # GTK4: override_font() удалён; моноширинность — CSS-класс на виджете.
        if ext in MONOSPACE_EXTS:
            text_view.add_css_class(APP_CLASS_MONO)
        else:
            text_view.remove_css_class(APP_CLASS_MONO)
        buffer = text_view.get_buffer()
        if ext == ".md":
            self._apply_markdown_tags(buffer, content)
        else:
            buffer.set_text(content)
        buffer.place_cursor(buffer.get_start_iter())

    @staticmethod
    def _markdown_tag(buffer, name, **props):
        """Тег буфера по имени: существующий из таблицы или новый.

        Повторное create_tag того же имени даёт GTK-предупреждение, поэтому
        сначала lookup (в C — gtk_text_tag_table_lookup/create_tag).
        """
        table = buffer.get_tag_table()
        existing = table.lookup(name)
        if existing is not None:
            return existing
        return buffer.create_tag(name, **props)

    def _apply_markdown_tags(self, buffer, text):
        """Базовая разметка Markdown тегами текстового буфера.

        Смещения считаются только через `get_iter_at_offset`, без смешивания
        «номер строки» и «смещение в строке» — это основная ловушка здесь.
        Разметка — подсказка, а не парсер: файлы больше MARKDOWN_MAX_BYTES
        показываются без разметки, а в паттернах ограничена длина содержимого
        ({1,N}) — иначе на нераспарсенных `<` регулярка для `кода` становится
        катастрофически медленной и вешает UI.
        """
        buffer.set_text(text)
        if len(text) > info.MARKDOWN_MAX_BYTES:
            return
        tags = {
            "bold": self._markdown_tag(
                buffer, "md-bold", weight=Pango.Weight.BOLD),
            "italic": self._markdown_tag(
                buffer, "md-italic", style=Pango.Style.ITALIC),
            "code": self._markdown_tag(
                buffer, "md-code", family="Monospace"),
            "h1": self._markdown_tag(
                buffer, "md-h1", scale=1.5, weight=Pango.Weight.BOLD),
            "h2": self._markdown_tag(
                buffer, "md-h2", scale=1.3, weight=Pango.Weight.BOLD),
            "h3": self._markdown_tag(
                buffer, "md-h3", scale=1.1, weight=Pango.Weight.BOLD),
            "link": self._markdown_tag(
                buffer, "md-link", underline=Pango.Underline.SINGLE),
            "quote": self._markdown_tag(
                buffer, "md-quote", style=Pango.Style.ITALIC),
        }
        patterns = (
            ("h1", r"^# (.+)$", re.MULTILINE),
            ("h2", r"^## (.+)$", re.MULTILINE),
            ("h3", r"^### (.+)$", re.MULTILINE),
            ("quote", r"^> (.+)$", re.MULTILINE),
            ("code", r"`([^`\n]{1,100})`", 0),
            ("bold", r"\*\*(.{1,200}?)\*\*", 0),
            ("link", r"\[[^\]]{1,200}\]\(([^)\n]{1,300})\)", 0),
            ("italic", r"(?<!\*)\*([^*\n]{1,200})\*(?!\*)", 0),
        )
        # Каждый apply_tag дорог (O(размер буфера)), поэтому ограничиваем
        # СУММАРНОЕ число накладываемых тегов: иначе файл с тысячами соседних
        # `a` даёт квадратичное время (30 КБ → 25 с) даже в пределах лимита
        # размера. Остальные совпадения просто не подсвечиваются.
        applied = 0
        for tag_name, pattern, flags in patterns:
            tag = tags[tag_name]
            for match in re.finditer(pattern, text, flags):
                if applied >= info.MARKDOWN_MAX_TAGS:
                    break
                start = buffer.get_iter_at_offset(match.start(1))
                end = buffer.get_iter_at_offset(match.end(1))
                buffer.apply_tag(tag, start, end)
                applied += 1
            if applied >= info.MARKDOWN_MAX_TAGS:
                break

    def on_prefs_key_pressed(self, controller, keyval, keycode, state):
        window = controller.get_widget()
        if keyval == Gdk.KEY_Escape:
            if window is not None:
                window.close()
            return True
        if keyval == Gdk.KEY_F11:
            self.toggle_prefs_fullscreen(window)
            return True
        if keyval in (Gdk.KEY_q, Gdk.KEY_Q) and state & Gdk.ModifierType.CONTROL_MASK:
            # Ctrl+Q в окне настроек закрывает именно его, а не приложение:
            # иначе «закрыть настройки» выходило из Graphiten вместе с ним.
            if window is not None:
                window.close()
            return True
        return False

    def _update_window_shape(self, window, _pspec=None):
        """Скругления углов в зависимости от состояния окна.

        Классы: `is-fullscreen` — наш, CSS в themes.py; `maximized` и
        `tiled` ставит сам GTK4, отдельные классы для них не нужны.
        """
        if window.is_fullscreen():
            window.add_css_class(APP_CLASS_FULLSCREEN)
        else:
            window.remove_css_class(APP_CLASS_FULLSCREEN)

    def toggle_prefs_fullscreen(self, win=None):
        win = win or self.prefs_window
        if win is None:
            return
        if win.is_fullscreen():
            win.unfullscreen()
        else:
            win.fullscreen()

    def on_prefs_fullscreen_clicked(self, *_args):
        """Кнопка «На весь экран» в окне настроек."""
        window = self.prefs_window
        if window is None:
            return
        if window.is_fullscreen():
            window.unfullscreen()
        else:
            window.fullscreen()

    def _on_prefs_fullscreened(self, window, _pspec):
        """Иконка кнопки полноэкранного режима в окне настроек."""
        if self.prefs_fullscreen_button is None:
            return
        self.prefs_fullscreen_button.set_icon_name(
            ICON_FULLSCREEN_RESTORE if window.is_fullscreen() else ICON_FULLSCREEN
        )

    def on_prefs_close(self, window):
        # В GTK4 окно после закрытия уничтожается: ссылку нужно забыть,
        # иначе следующее Ctrl+, откроет мёртвое окно (или ничего не покажет)
        # и GTK предупредит «window is shown after it has been destroyed».
        self.prefs_window = None
        self.prefs_fullscreen_button = None
        return False

    # ------------------------------------------------------------ list items

    def on_item_setup(self, factory, item):
        item.set_child(NoteRow(self.show_note_menu))

    def on_item_bind(self, factory, item):
        row = item.get_child()
        note = item.get_item()
        if row is not None and note is not None:
            row.bind(note)

    def on_item_unbind(self, factory, item):
        row = item.get_child()
        if row is not None:
            row.unbind()

    def on_store_changed(self, store, position, removed, added):
        # Сигнал store живёт дольше окна (store принадлежит приложению):
        # без окна обновлять нечего.
        if self.sidebar_stack is None or self._loading_notes:
            return
        # Сайдбар всегда показывает список (пустой список = пусто; подсказки
        # в сайдбаре нет — она только в центре редактора).
        self.sidebar_stack.set_visible_child_name("list")
        if store.get_n_items() == 0:
            self.switch_to(None)
        elif self.current is None and added > 0:
            # Открытие первой заметки — после того, как ListView получит
            # новый элемент: вызов select_item() прямо из обработчика
            # items-changed (до аллокации строки) в GTK 4.18 роняет процесс.
            # В C — тот же g_idle_add (g_idle_add_once).
            if not self._open_idle_source:
                self._open_idle_source = GLib.idle_add(self._open_first_note_idle)

    def _open_first_note_idle(self):
        """Idle-открытие первой/последней заметки после добавления в список."""
        self._open_idle_source = 0
        if self.window is None or self.sidebar_stack is None:
            return GLib.SOURCE_REMOVE
        if self.notes.get_n_items() > 0 and self.current is None:
            self.ensure_note_open()
        return GLib.SOURCE_REMOVE

    # ------------------------------------------------------------ note menu
    #
    # Меню заметки — обычный Gtk.Popover с тремя Gtk.Button («Переименовать»,
    # «Сведения», «Удалить»). Вариант с Gtk.PopoverMenu + Gio.Menu +
    # GAction (app.note.*) был откатан: клик по пункту такого меню
    # активируется через action-muxer окна и в реальном окне у пользователя
    # не открывал диалоги; прямая кнопка вызывает метод напрямую и работает
    # всегда. Меню одно на приложение, текущая заметка — поле `_menu_note`
    # (строка списка переиспользуется для разных заметок). В C — те же
    # GtkButton + g_signal_connect(..., switch по идентификатору пункта).

    # Идентификаторы пунктов меню (в C — enum NoteMenuItem).
    NOTE_MENU_RENAME = 0
    NOTE_MENU_INFO = 1
    NOTE_MENU_DELETE = 2
    MENU_ITEMS = (
        ("Переименовать", NOTE_MENU_RENAME),
        ("Сведения", NOTE_MENU_INFO),
        ("Удалить", NOTE_MENU_DELETE),
    )

    def _build_note_menu(self):
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        for label, item in self.MENU_ITEMS:
            button = Gtk.Button(label=label, css_classes=["flat"])
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", self._on_note_menu_clicked, item)
            box.append(button)
        popover.set_child(box)
        popover.connect("closed", self._on_note_menu_closed)
        return popover

    def show_note_menu(self, button, note):
        if self.note_menu is None:
            self.note_menu = self._build_note_menu()
        self._menu_note = note
        self.note_menu.set_parent(button)
        self.note_menu.popup()

    def _close_note_menu(self):
        if self.note_menu is not None:
            self.note_menu.popdown()

    def _on_note_menu_clicked(self, _button, item):
        """Клик по пункту меню: вызвать нужный метод и закрыть popover.

        Ветвление явное по enum-идентификатору (без getattr/строк-имён):
        в C — switch (item) с теми же константами NoteMenuItem.
        """
        if item == self.NOTE_MENU_RENAME:
            self._menu_rename()
        elif item == self.NOTE_MENU_INFO:
            self._menu_info()
        elif item == self.NOTE_MENU_DELETE:
            self._menu_delete()
        self._close_note_menu()

    def _on_note_menu_closed(self, popover):
        if popover.get_parent() is not None:
            popover.unparent()

    def _full_first_line(self, note):
        """Полная первая непустая строка заметки (без маркера «#»).

        В поле переименования показывается именно она, а не обрезанный
        `note.title` (37 символов — превью списка): пользователь правит то,
        что реально станет первой строкой заметки.
        """
        for line in note.text.splitlines():
            text = line.strip()
            if text:
                return re.sub(r"^#{1,6}\s*", "", text).strip()
        return ""

    def _menu_rename(self):
        note = self._menu_note
        if note is None:
            return
        position = self.find_note(note)
        if position is not None and note is not self.current:
            # Переключение на переименовываемую заметку — как смена
            # выделения: несохранённые правки текущей должны быть записаны.
            ok, error = self.save_current()
            if not ok:
                self._show_save_error(error)
                return
            self._open_note(position)
        self._build_rename_dialog(note)

    def _build_rename_dialog(self, note):
        """Диалог переименования: одна строка, пустой ввод не принимается.

        Геометрия: окно шире прежнего (460 → 520), кнопки крупнее
        (info.DIALOG_BUTTON_WIDTH × info.DIALOG_BUTTON_HEIGHT) — им хватает места в
        шапке и остаётся поле ввода на всю ширину тела.
        """
        dialog = Adw.Dialog(content_width=info.RENAME_DIALOG_WIDTH)
        dialog.set_title("Переименовать")
        self.rename_dialog = dialog
        dialog.connect("closed", self._on_rename_closed)

        header = Adw.HeaderBar()
        header.props.show_back_button = False
        header.props.show_start_title_buttons = False
        header.props.show_end_title_buttons = False
        header.set_title_widget(
            Gtk.Label(label="Переименовать", css_classes=["title-3"])
        )
        cancel_button = Gtk.Button(label="Отмена", css_classes=["flat"])
        cancel_button.connect("clicked", self._on_dialog_close_clicked, dialog)
        save_button = Gtk.Button(label="Сохранить")
        save_button.add_css_class("suggested-action")
        save_button.add_css_class(APP_CLASS_DIALOG_SAVE)
        for button in (cancel_button, save_button):
            button.set_valign(Gtk.Align.CENTER)
            button.set_size_request(info.DIALOG_BUTTON_WIDTH, info.DIALOG_BUTTON_HEIGHT)
            button.add_css_class(APP_CLASS_DIALOG_FIXED)
            button.add_css_class(APP_CLASS_DIALOG_ANIMATED)
        header.pack_start(cancel_button)
        header.pack_end(save_button)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.add_css_class(APP_CLASS_DIALOG_CONTENT)
        content.set_margin_top(info.RENAME_DIALOG_TOP_PADDING)
        content.set_margin_bottom(info.RENAME_DIALOG_PADDING_V)
        content.set_margin_start(info.RENAME_DIALOG_PADDING_H)
        content.set_margin_end(info.RENAME_DIALOG_PADDING_H)

        caption = Gtk.Label(
            label="Название заметки",
            xalign=0,
            css_classes=["heading", "dialog-caption"],
        )
        full_title = self._full_first_line(note)
        entry = Gtk.Entry(text=full_title, activates_default=True)
        entry.add_css_class(APP_CLASS_DIALOG_ENTRY)
        entry.set_margin_top(10)
        entry.set_placeholder_text("Название заметки")
        content.append(caption)
        content.append(entry)
        toolbar.set_content(content)
        dialog.set_child(toolbar)

        # Кнопка «Сохранить» активна только при непустом вводе (без пробелов).
        save_button.set_sensitive(bool(entry.get_text().strip()))

        entry.connect("changed", self._on_rename_text_changed, save_button)
        save_button.connect("clicked", self._on_rename_save_clicked,
                            entry, note, dialog)
        entry.connect("activate", self._on_rename_save_clicked,
                      entry, note, dialog)
        dialog.present(self.window)
        entry.grab_focus()
        # Всё название выделено: ввод сразу заменяет его, как в GNOME.
        entry.select_region(0, len(entry.get_text()))

    def _on_rename_text_changed(self, entry, save_button):
        """Текст в поле переименования изменился: активность «Сохранить».

        Пустое название (или одни пробелы) не сохраняем: кнопка неактивна,
        диалог остаётся открытым.
        """
        save_button.set_sensitive(bool(entry.get_text().strip()))

    def _on_rename_save_clicked(self, _widget, entry, note, dialog):
        """«Сохранить»/Enter в диалоге переименования."""
        title = entry.get_text().strip()
        if not title:
            # Пустое название не сохраняется и диалог не закрывается:
            # кнопка «Сохранить» для пустого ввода неактивна.
            return
        if title != self._full_first_line(note):
            self.rename_note(note, title)
        dialog.close()

    def _on_rename_closed(self, dialog):
        """Диалог переименования закрыт: забыть ссылки на него."""
        if self.rename_dialog is dialog:
            self.rename_dialog = None

    def rename_note(self, note, title):
        """Переименование меняет первую непустую строку заметки (её и
        показывает список), а не имя файла: файл — внутренний идентификатор."""
        if note.text.strip():
            lines = note.text.split("\n")
            for index, line in enumerate(lines):
                if line.strip():
                    lines[index] = title
                    break
            note.text = "\n".join(lines)
        else:
            note.text = title
        note.modified = True
        if note is self.current:
            self.loading = True
            try:
                # Курсор сохраняется: переименование не должно отбрасывать
                # пользователя в начало текста. Позиция снимается с
                # текущего итератора, а не через TextMark: create_mark/
                # place_cursor в PyGObject требуют TextIter.
                insert = self.buffer.get_iter_at_mark(self.buffer.get_insert())
                offset = insert.get_offset()
                start = self.buffer.get_start_iter()
                end = self.buffer.get_end_iter()
                self.buffer.delete(start, end)
                self.buffer.insert(start, note.text)
                # Текст мог стать короче — ограничиваем offset длиной.
                offset = min(offset, self.buffer.get_char_count())
                self.buffer.place_cursor(self.buffer.get_iter_at_offset(offset))
            finally:
                self.loading = False
        # Без сброса modified вручную: save_note сам снимает его только
        # после успешной записи. При ошибке modified остаётся True — правка
        # не потеряется при следующем сохранении/закрытии.
        ok, error = self.save_note(note)
        self.update_status()
        if ok:
            self.toast("Заметка переименована")
        else:
            # Текст в буфере/списке уже новый; modified оставлен, чтобы
            # правка не потерялась, и пользователь предупреждён.
            self.toast(f"Не удалось сохранить заметку: {error or 'ошибка записи'}")

    def _menu_info(self):
        note = self._menu_note
        if note is None:
            return
        dialog = self._build_info_dialog(note)
        dialog.present(self.window)

    def _build_info_dialog(self, note):
        """Диалог «Сведения о заметке»: строки ActionRow + копирование имени."""
        path = os.path.join(info.notes_dir(), note.filename)
        lines, words, chars = self._counts(note.text)
        try:
            size = os.path.getsize(path)
        except OSError:
            size = None
        kind = "Markdown (.md)" if note.filename.endswith(".md") else "Текст (.txt)"

        # Размер ~1.3× прежнего (420 → 546): окно должно вмещать все строки
        # целиком, без прокрутки. Высоту задаём по содержимому (Adw.Dialog
        # берёт natural высоту ребёнка), поэтому ScrolledWindow здесь не нужен:
        # его минимальная высота маленькая и обрезала строки.
        dialog = Adw.Dialog(content_width=info.INFO_DIALOG_WIDTH)
        dialog.set_title("Сведения о заметке")
        self.info_dialog = dialog
        dialog.connect("closed", self._on_info_closed)

        header = Adw.HeaderBar()
        header.props.show_back_button = False
        header.props.show_start_title_buttons = False
        header.props.show_end_title_buttons = False
        header.set_title_widget(
            Gtk.Label(label="Сведения", css_classes=["title-3"])
        )
        close_button = Gtk.Button(label="Закрыть", css_classes=["flat"])
        close_button.connect("clicked", self._on_dialog_close_clicked, dialog)
        header.pack_end(close_button)

        group = Adw.PreferencesGroup()
        group.add(self._info_row("Файл", note.filename, copyable=True))
        group.add(self._info_row("Тип", kind))
        group.add(self._info_row("Строк", str(lines)))
        group.add(self._info_row("Слов", str(words)))
        group.add(self._info_row("Символов", str(chars)))
        if size is None:
            group.add(self._info_row("Размер", "не сохранён"))
        else:
            group.add(self._info_row("Размер", self._format_bytes(size)))
        group.add(self._info_row("Путь", path))

        page = Adw.PreferencesPage(title="Сведения")
        page.set_margin_top(info.INFO_DIALOG_TOP_PADDING)
        page.add(group)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        # Без ScrolledWindow: все строки помещаются в окне целиком.
        toolbar.set_content(page)
        dialog.set_child(toolbar)
        return dialog

    @staticmethod
    def _format_bytes(size):
        """Размер в байтах с правильным склонением: 1 байт, 2 байта, 5 байт."""
        size = int(size)
        tail = size % 100
        if 11 <= tail <= 14:
            word = "байт"
        else:
            word = {1: "байт", 2: "байта", 3: "байта", 4: "байта"}.get(tail % 10, "байт")
        return f"{size} {word}"

    def _info_row(self, title, value, copyable=False):
        """Строка «Сведения»: подпись слева, значение справа (или копированием).

        Длинные значения (путь, имя файла) показываем усечёнными
        (`INFO_VALUE_CHARS`, с многоточием) и с полным текстом в тултипе:
        иначе при длинном пути/имени строка переносится на несколько строк,
        окно растёт и при маленьком окне Adw.Dialog обрезает нижние строки
        (прокрутки намеренно нет). Копируется всегда ПОЛНОЕ значение.
        """
        shown = value
        if len(value) > info.INFO_VALUE_CHARS:
            shown = _ellipsize(value, info.INFO_VALUE_CHARS)
        row = Adw.ActionRow(title=title, subtitle=shown)
        row.set_subtitle_selectable(True)
        if shown != value:
            row.set_tooltip_text(value)
        if copyable:
            # Кнопка копирования — крупная (34×34, как штатная icon-кнопка
            # libadwaita) с подсказкой; «голая» 24-пиксельная была мелкой.
            button = Gtk.Button(
                icon_name="edit-copy-symbolic",
                tooltip_text="Копировать имя файла",
                valign=Gtk.Align.CENTER,
                css_classes=["flat", APP_CLASS_INFO_COPY],
            )
            button.set_size_request(
                info.INFO_COPY_BUTTON_SIZE, info.INFO_COPY_BUTTON_SIZE
            )
            button.connect("clicked", self._copy_to_clipboard, value)
            row.add_suffix(button)
        return row

    def _copy_to_clipboard(self, _button, text):
        """Положить текст в буфер обмена (Gdk.Clipboard, C-образ)."""
        display = Gdk.Display.get_default()
        if display is None:
            return
        display.get_clipboard().set_content(
            Gdk.ContentProvider.new_for_value(text)
        )
        self.toast("Скопировано")

    def _on_info_closed(self, dialog):
        """Диалог «Сведения» закрыт: забыть ссылку на него."""
        if self.info_dialog is dialog:
            self.info_dialog = None

    def _menu_delete(self):
        note = self._menu_note
        if note is None:
            return
        if self.find_note(note) is None:
            return
        # delete_note() сам сохранит текущую заметку (если удаляется соседняя)
        # и переключит редактор при необходимости; предварительный switch_to
        # обошёл бы сохранение и мог потерять несохранённые правки текущей.
        self.delete_note(note)

    # ---------------------------------------------------------- note routing

    def on_selection_changed(self, model, position, n_items):
        if self._syncing_selection or self.buffer is None:
            return
        ok, error = self.save_current()
        if not ok:
            # Правки не записаны: не переключаем редактор, возвращаем
            # выделение на текущую заметку (иначе буфер потеряется).
            self._show_save_error(error)
            self._restore_selection()
            return
        self.switch_to(self._selected_item())

    def _restore_selection(self):
        """Вернуть выделение на текущую заметку (после отмены перехода)."""
        if self.current is None:
            return
        position = self.find_note(self.current)
        if position is None:
            return
        self._syncing_selection = True
        try:
            self.selection.unselect_all()
            self.selection.select_item(position, True)
        finally:
            self._syncing_selection = False

    def _open_note(self, position):
        """Открыть заметку по позиции: выделить строку и показать её.

        Выделение и редактор синхронизируются здесь же, потому что выбор
        «той же» строки не шлёт selection-changed и редактор иначе остался бы
        пустым (баг с единственной заметкой).
        """
        note = self.notes.get_item(position)
        if note is None:
            return
        if not self.selection.is_selected(position):
            self.selection.unselect_all()
            self.selection.select_item(position, True)
        self.switch_to(note)

    def _selected_position(self):
        bitset = self.selection.get_selection()
        if bitset.is_empty():
            return Gtk.INVALID_LIST_POSITION
        return bitset.get_minimum()

    def _selected_item(self):
        position = self._selected_position()
        if position == Gtk.INVALID_LIST_POSITION:
            return None
        return self.notes.get_item(position)

    def deselect_note(self):
        """Закрыть открытую заметку: сохранить и сбросить выбор в списке."""
        ok, error = self.save_current()
        if not ok:
            self._show_save_error(error)
            return
        self._syncing_selection = True
        try:
            self.selection.unselect_all()
        finally:
            self._syncing_selection = False
        if self.current is not None:
            self.switch_to(None)

    def ensure_note_open(self):
        """Единый источник истины: при наличии заметок одна из них открыта."""
        if self.notes.get_n_items() == 0:
            self.switch_to(None)
            return
        note = self._find_note_by_filename(self.settings.last_note)
        if note is None:
            note = self.notes.get_item(0)
        position = self.find_note(note)
        self._open_note(position)

    def _find_note_by_filename(self, filename):
        for i in range(self.notes.get_n_items()):
            note = self.notes.get_item(i)
            if note.filename == filename:
                return note
        return None

    def switch_to(self, note):
        self.current = note
        if self.buffer is None:
            return
        if note is not None and self.settings.last_note != note.filename:
            # Пишем сразу: настройки не должны отставать от состояния окна.
            self.settings.last_note = note.filename
            self.flush_settings()
        self._hl_active = False
        self._hl_start_line = -1
        self.loading = True
        self.buffer.set_text(note.text if note else "")
        self.loading = False
        if note is not None:
            self.stack.set_visible_child_name("editor")
            self.delete_button.set_sensitive(True)
        else:
            self.delete_button.set_sensitive(False)
            # Пустое состояние — только при нуле заметок; иначе — пустой фон.
            if self.notes.get_n_items() == 0:
                self.stack.set_visible_child_name("empty")
            else:
                self.stack.set_visible_child_name("idle")
        self.update_status()
        self.update_line_highlight()

    @staticmethod
    def _counts(text):
        """(строки, слова, символы) — одна реализация и для строки статуса,
        и для окна «Сведения о заметке»."""
        text = text or ""
        return (
            text.count("\n") + 1 if text else 0,
            len(text.split()),
            len(text),
        )

    def update_status(self):
        if self.status_label is None:
            return
        if self.current is None:
            self.status_label.set_text("")
            return
        lines, words, chars = self._counts(self.current.text)
        self.status_label.set_text(
            f"Строк: {lines} · Слов: {words} · Символов: {chars}"
        )

    def save_current(self):
        """Сохранить открытую заметку, если есть несохранённые правки.

        Возвращает (ok, error): (True, None) — писать было нечего или
        запись удалась; (False, текст ошибки) — запись не удалась.
        """
        note = self.current
        if note is None or not note.modified:
            return True, None
        return self.save_note(note)

    def _write_file(self, path, text):
        """Атомарная запись файла: tmp рядом с целью → fsync → replace.

        При сбое старый файл остаётся цел, временный удаляется.
        В C аналог — g_file_set_contents() (tmp + rename).

        Путь проверяется ДО открытия временного файла: только АБСОЛЮТНЫЙ
        путь (все вызовы передают полный путь в папке заметок/выбранном
        месте), без `..`, NUL и с нормальным именем файла — иначе запись
        относительно cwd или за пределы задуманного места. `os.replace`/
        `open` могут бросить ValueError/UnicodeError (NUL/битая строка) — не
        только OSError.
        """
        if (not isinstance(path, str) or not path or "\x00" in path
                or not os.path.isabs(path)
                or ".." in path.split(os.sep)
                or os.path.basename(path) in ("", ".", "..")):
            return False, "недопустимый путь файла"
        if os.path.basename(path) != os.path.basename(os.path.normpath(path)):
            return False, "недопустимое имя файла"
        directory = os.path.dirname(path)
        tmp = f"{path}.tmp-{os.getpid()}"
        try:
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
            return True, None
        except (OSError, ValueError, UnicodeError) as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            print(f"Не удалось сохранить {path}: {exc}", file=sys.stderr)
            return False, str(exc)

    def save_note(self, note):
        """Одна точка записи заметки. Строка списка обновляется сама:
        NoteRow связан с сигналами notify::title/notify::snippet.

        Возвращает (ok, error).
        """
        ok, error = self._write_file(
            os.path.join(info.notes_dir(), note.filename), note.text
        )
        if not ok:
            return False, error
        note.title = derive_title(note.text)
        note.snippet = derive_snippet(note.text)
        note.modified = False
        return True, None

    def on_buffer_changed(self, buf):
        if self.loading or self.current is None:
            return
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        self.current.text = text
        self.current.modified = True
        self.last_edit = time.monotonic()
        self.update_status()

    # ---------------------------------------------------------------- print

    def on_begin_print(self, operation, context, note):
        """Раскладка текста на страницы по фактическим номерам строк.

        В `begin-print` запоминаем только НОМЕРА строк (они не меняются), а
        сам лейаут пересоздаём в `draw-page`: печать освобождает лейаут
        между вызовами, и сохранённые PangoLayoutLine указывали бы на
        освобождённую память.
        """
        text = note.text or " "
        layout = context.create_pango_layout()
        description = Pango.FontDescription.from_string(
            f"{self.settings.font_family} {self.settings.font_size}"
        )
        layout.set_font_description(description)
        layout.set_text(text)
        layout.set_width(
            int((context.get_width() - 2 * info.PRINT_MARGIN) * Pango.SCALE)
        )
        usable = context.get_height() - 2 * info.PRINT_MARGIN
        fallback = max(10, int(self.settings.font_size * 1.4))

        pages = []
        current = []
        used = 0
        # Байтовые диапазоны строк исходного UTF-8 текста: в draw-page
        # пересоздаём layout только для строк СВОЕЙ страницы (PangoLayoutLine
        # между вызовами печати не переживает), а не всего текста. Иначе
        # `set_text`+`get_lines_readonly` на каждой странице давали
        # квадратичное время (3000 строк ≈ 40 с фриза).
        text_bytes = text.encode("utf-8")
        line_ranges = []
        for index, line in enumerate(layout.get_lines_readonly()):
            _, logical = line.get_pixel_extents()
            height = max(logical.height, fallback)
            line_ranges.append((line.start_index, line.length))
            if current and used + height > usable:
                pages.append(current)
                current = []
                used = 0
            current.append(index)
            used += height
        if current or not pages:
            pages.append(current)

        self.print_pages = pages
        self.print_line_height = fallback
        self.print_font = description.copy()
        self.print_text = text
        self.print_text_bytes = text_bytes
        self.print_line_ranges = line_ranges
        self.print_width = layout.get_width() / Pango.SCALE
        operation.set_n_pages(len(pages))

    def on_draw_page(self, operation, context, page_nr, note):
        if page_nr >= len(self.print_pages) or self.print_text is None:
            return
        cr = context.get_cairo_context()
        # Печать всегда на белом листе: фон бумаги и чёрный текст не зависят
        # от текущей темы.
        cr.set_source_rgb(*info.PRINT_BG)
        cr.rectangle(0, 0, context.get_width(), context.get_height())
        cr.fill()
        cr.set_source_rgb(*info.PRINT_FG)

        layout = context.create_pango_layout()
        layout.set_font_description(self.print_font)
        layout.set_width(int(self.print_width * Pango.SCALE))
        y = info.PRINT_MARGIN
        ranges = self.print_line_ranges
        data = self.print_text_bytes
        for index in self.print_pages[page_nr]:
            if index >= len(ranges):
                break
            start, length = ranges[index]
            # Только строка этой страницы (уже перенесённая в begin-print):
            # set_text по всему тексту на каждой странице — квадратично.
            layout.set_text(data[start:start + length].decode("utf-8", "replace"))
            lines = layout.get_lines_readonly()
            if not lines:
                continue
            line = lines[0]
            cr.move_to(info.PRINT_MARGIN, y)
            PangoCairo.show_layout_line(cr, line)
            _, logical = line.get_pixel_extents()
            y += max(logical.height, self.print_line_height)

    # ---------------------------------------------------------------- helpers

    def find_note(self, note):
        for i in range(self.notes.get_n_items()):
            if self.notes.get_item(i) is note:
                return i
        return None

    def load_notes(self):
        """Загрузить заметки из папки заметок.

        Политика одна для всех сканов: только регулярные нескрытые файлы
        с расширением .md/.txt (симлинки и каталоги пропускаются).
        Файл с битой кодировкой не обнуляет список: читаем байты и
        декодируем с заменой, имя попадает в `_load_warnings` — после
        появления окна показываем предупреждение, потому что при
        следующем сохранении такой текст запишется уже с U+FFFD.
        Чтение намеренно синхронное: список заметок нужен до первого кадра,
        а бэкап и просмотрщик вынесены из этого пути (idle / async).
        """
        directory = info.notes_dir()
        error = None
        entries = []
        try:
            os.makedirs(directory, exist_ok=True)
            entries = list(os.scandir(directory))
        except OSError as exc:
            # Недоступная (или не созданная) папка заметок не должна
            # прерывать старт: приложение работает, список пуст, после
            # появления окна показываем предупреждение.
            error = f"{exc.strerror or exc}"
            print(f"Не удалось прочитать папку заметок: {exc}", file=sys.stderr)
        self._load_error = error
        bad_names = []
        found = []
        for entry in entries:
            fname = entry.name
            if fname.startswith(".") or not fname.lower().endswith((".md", ".txt")):
                continue
            # Имя файла с байтами, не представимыми в UTF-8, Python отдаёт
            # через surrogateescape; Note.filename — UTF-8 (gchararray), и
            # такой объект роняет приложение. Пропускаем (отмечаем в debug),
            # остальные заметки грузятся.
            try:
                fname.encode("utf-8")
            except UnicodeEncodeError:
                bad_names.append(fname)
                continue
            try:
                # Симлинки и каталоги (в т.ч. каталог с именем *.md) — мимо.
                if not entry.is_file(follow_symlinks=False):
                    continue
                with open(entry.path, "rb") as fh:
                    raw = fh.read()
                modified = entry.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            try:
                text = raw.decode("utf-8")
                damaged = False
            except UnicodeDecodeError:
                text = raw.decode("utf-8", "replace")
                damaged = True
            found.append((modified, fname, text, damaged))
        # Свежие сверху; при равном mtime — по имени (детерминизм).
        found.sort(key=lambda item: (-item[0], item[1]))
        warnings = []
        # Модель заметок перед заполнением очищаем: повторный load_notes()
        # не должен плодить дубли (delete_note по filename тогда удалил бы
        # «чужой» файл). Уведомления store на время перезагрузки не должны
        # трогать окно/текущую заметку — ставим флаг.
        self._loading_notes = True
        try:
            self.notes.remove_all()
            for _modified, fname, text, damaged in found:
                if damaged:
                    warnings.append(fname)
                self.notes.append(Note(fname, text))
        finally:
            self._loading_notes = False
        # Присваиваем всегда: повторный вызов не должен накапливать чужие
        # предупреждения от прошлого скана.
        self._load_warnings = warnings
        if self._load_warnings:
            self._debug("Повреждённая кодировка: " + ", ".join(self._load_warnings))
        if bad_names:
            self._debug(
                f"Пропущены файлы с нечитаемым именем: {len(bad_names)}"
            )


def main():
    app = NotesApplication()
    return app.run(sys.argv)


if __name__ == "__main__":
    main()
