#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка единого исполняемого файла Graphiten (main/settings/themes/installer
объединяются в один скрипт)."""

import ast
import os
import re
import textwrap

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")

HEADER = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Graphiten — редактор заметок (GTK4 + Libadwaita).

Единый самодостаточный файл: запускается двойным кликом из файлового менеджера
(GNOME запускает Python-скрипты в терминале) или из терминала: ./Graphiten
"""

import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

'''

MAIN_BOOT = '''

def _boot():
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")

    # Единый файл всегда открывает собственное окно и никогда не завершается
    # «вхолостую»: повторный запуск в файловом менеджере — это новый редактор,
    # а не попытка активировать уже работающий экземпляр.
    os.environ["GRAPHITEN_UNIQUE"] = "0"
    app = NotesApplication()
    try:
        # Аргументы передаются как есть: `./Graphiten file.md` открывает файл.
        return app.run(sys.argv)
    except Exception as exc:  # pragma: no cover - аварийный путь
        print(f"Graphiten: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(_boot())
    except KeyboardInterrupt:
        sys.exit(0)
'''



MODULES = ("info.py", "settings.py", "themes.py", "installer.py", "main.py")

# Имена, которые модули берут друг у друга. В едином файле импорты удаляются,
# поэтому должно быть видно, что сшивка не оставила дырок.
SHARED_IMPORTS = {
    "info": None,
    "settings": ("Settings", "list_fonts", "DEFAULTS", "choices_for", "spec_for"),
    "themes": ("THEMES", "THEME_ORDER", "ThemeManager", "line_highlight_rgba"),
    "installer": None,
}


def _is_property_accessor(node, name):
    """`@x.setter`/`@x.deleter`/`@x.getter` — штатная пара к `@property def x`."""
    import ast

    for decorator in node.decorator_list:
        if (isinstance(decorator, ast.Attribute)
                and isinstance(decorator.value, ast.Name)
                and decorator.value.id == name
                and decorator.attr in ("setter", "deleter", "getter")):
            return True
    return False


def _duplicate_names(body, scope, module, seen_scope, duplicates):
    """Повторные определения имён в одном пространстве (модуль/класс).

    В теле класса повторное присваивание атрибута — легальная перезапись
    (в модуле такая же перезапись обычно ошибка), а `@x.setter` после
    `@property def x` — штатный аксессор, а не дубль.
    """
    import ast

    in_class = bool(scope)
    for node in body:
        names = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Assign) and not in_class:
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)                 and not in_class:
            names = [node.target.id]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            # Импорт в теле класса — легальная Python-конструкция (привязка
            # атрибута класса), не дубль определения.
            continue
        for item in names:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and _is_property_accessor(node, item):
                continue
            key = (scope, item)
            if key in seen_scope:
                duplicates.append((module, f"{scope}.{item}".lstrip("."),
                                   seen_scope[key], node.lineno))
            seen_scope[key] = node.lineno


def lint_definitions(source, name):
    """Ловит повторные определения одного и того же имени.

    В Python второе определение молча перекрывает первое — именно так в 1.2.0
    оказались два `open_file_in_viewer` и два `APP_ID`, а в 1.2.3 — два метода
    `on_editor_allocated`. Проверяются модуль целиком и методы каждого класса
    (включая вложенные классы). В C это ошибка компиляции, поэтому проверяем
    ДО сборки.
    """
    import ast

    tree = ast.parse(source)
    duplicates = []
    seen_scope = {}
    _duplicate_names(tree.body, "", name, seen_scope, duplicates)

    def walk_classes(body, prefix):
        for node in body:
            if isinstance(node, ast.ClassDef):
                scope = f"{prefix}{node.name}" if prefix else node.name
                _duplicate_names(node.body, scope, node.name, seen_scope, duplicates)
                walk_classes(node.body, scope + ".")

    walk_classes(tree.body, "")
    duplicates.sort(key=lambda item: (item[0], item[3]))
    return duplicates


def strip_module(path, text):
    """Тело модуля без шапки: без shebang, документ-строки, импортов,
    `if __name__ == "__main__"` и функции `main()` (её заменяет _boot()).

    Вырезаем импорты по AST, а не регуляркой: многострочные импорты вроде
    `from settings import (\n    A, B,\n)` регулярка превращала в мусор.
    """
    tree = ast.parse(text)
    lines = text.splitlines(keepends=True)
    drop = set()
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for number in range(node.lineno - 1, node.end_lineno):
                drop.add(number)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str) and node.lineno <= 3:
            for number in range(node.lineno - 1, node.end_lineno):
                drop.add(number)
    kept = [line for index, line in enumerate(lines) if index not in drop]
    cut = "".join(kept)
    cut = re.sub(r"\nif __name__ == .__main__.:\n(?:    .*\n?)+", "\n", cut)
    if path.endswith("main.py"):
        cut = re.sub(r"\n\ndef main\(\):.*", "\n", cut, flags=re.S)
    cut = re.sub(r"\n{3,}", "\n\n\n", cut).strip("\n")
    return cut + "\n"


def main():
    sources = {}
    for name in MODULES:
        path = os.path.join(SRC, name)
        sources[name] = open(path, encoding="utf-8").read()

    problems = []
    for name, src in sources.items():
        for module, item, first, second in lint_definitions(src, name):
            problems.append(f"{module}: {item!r} определено дважды (строки {first} и {second})")
    if problems:
        print("Сборка остановлена:")
        for line in problems:
            print("  " + line)
        raise SystemExit(1)

    bodies = {name: strip_module(name, sources[name]) for name in MODULES}
    # В отдельных модулях main.py обращается к installer как к модулю; в едином
    # файле модуля нет — функции installer'а лежат на верхнем уровне.
    # installer в едином файле тоже уже не модуль, а функции верхнего уровня.
    for module in ("main.py", "installer.py"):
        bodies[module] = re.sub(r"(?<![\w.])(installer|info)\.", "", bodies[module])
    # Порядок модулей определяем по фактическим зависимостям от имён, которые
    # каждый модуль импортирует у других: ручной список ломался, когда
    # settings брал данные из themes, а themes ещё не был вставлен.
    order = topological_order(bodies)
    print("порядок модулей:", " → ".join(order))

    imports = HEADER + textwrap.dedent(
        """\
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        gi.require_version("PangoCairo", "1.0")

        from gi.repository import (
            Adw, Gdk, Gio, GLib, GObject, Gtk, Pango, PangoCairo,
        )
        """
    )
    out = imports
    for name in order:
        out += f"\n\n# ============================ {name} ============================\n"
        out += bodies[name]
    out += MAIN_BOOT

    target = os.path.join(os.path.dirname(SRC), "Graphiten")
    # Синтаксическая проверка и проверка неразрешённых имён: ошибка должна
    # падать на сборке, а не у пользователя при запуске.
    try:
        compile(out, target, "exec")
    except SyntaxError as exc:
        print(f"Сборка остановлена: синтаксис единого файла ({exc.lineno}): {exc.msg}")
        raise SystemExit(1)
    missing = unresolved_names(out)
    if missing:
        print("Сборка остановлена: в едином файле не определены имена: " + ", ".join(sorted(missing)))
        raise SystemExit(1)

    with open(target, "w", encoding="utf-8") as fh:
        fh.write(out)
    os.chmod(target, 0o755)
    print("built:", target, os.path.getsize(target), "bytes")


def topological_order(bodies):
    """Модули в порядке, при котором каждый идёт после тех, у кого берёт имена."""
    # Определения каждого тела.
    defined = {name: set(top_level_names(body)) for name, body in bodies.items()}
    placed = []
    pending = list(bodies)
    while pending:
        progress = False
        for name in list(pending):
            body = bodies[name]
            needed = set()
            for other in bodies:
                if other == name:
                    continue
                needed |= referenced_names(body, defined[other])
            available = set().union(*[defined[done] for done in placed]) if placed else set()
            if needed <= available:
                placed.append(name)
                pending.remove(name)
                progress = True
        if not progress:
            # Циклическая зависимость: ставим как есть, сборку поймает
            # проверка неразрешённых имён.
            placed.extend(pending)
            break
    return placed


def top_level_names(body):
    tree = ast.parse(body)
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.extend(t.id for t in targets if isinstance(t, ast.Name))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.append(alias.asname or alias.name.split(".")[0])
    return names


def referenced_names(body, candidates):
    """Какие имена из `candidates` тело использует (как нагрузку, без атрибутов `x.y`)."""
    used = set()
    tree = ast.parse(body)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in candidates:
                used.add(node.id)
    return used


def unresolved_names(source):
    """Имена, которые код загружает, но нигде не определяет (по всему файлу).

    Ловит именно тот класс ошибок, из-за которого в 1.2.0 молча исчезало
    окно: модуль переехал, а имя осталось висеть.
    """
    import builtins

    tree = ast.parse(source)
    defined = set(dir(builtins)) | {"__name__", "__doc__", "__file__"}

    def walk_local(node):
        """Обход в пределах одного пространства имён: тела вложенных функций
        не спускаем (своя область), а вот тело класса проверяем на импорты и
        присваивания (это атрибуты класса) и на паттерны match/case."""
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defined.add(child.name)
                continue
            if isinstance(child, ast.ClassDef):
                defined.add(child.name)
                for sub in ast.iter_child_nodes(child):
                    if isinstance(sub, (ast.Import, ast.ImportFrom)):
                        for alias in sub.names:
                            defined.add(alias.asname or alias.name.split(".")[0])
                    elif isinstance(sub, ast.Assign):
                        for t in sub.targets:
                            if isinstance(t, ast.Name):
                                defined.add(t.id)
                    elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                        defined.add(sub.target.id)
                continue
            yield child
            yield from walk_local(child)

    def collect(node):
        for child in walk_local(node):
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                for alias in child.names:
                    defined.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
                defined.add(child.id)
            elif isinstance(child, ast.arg):
                defined.add(child.arg)
            elif isinstance(child, ast.ExceptHandler) and child.name:
                defined.add(child.name)
            elif isinstance(child, (ast.Global, ast.Nonlocal)):
                defined.update(child.names)
            elif isinstance(child, ast.MatchAs) and child.name:
                defined.add(child.name)
            elif isinstance(child, ast.MatchStar) and child.name:
                defined.add(child.name)
            elif isinstance(child, ast.MatchMapping) and child.rest:
                defined.add(child.rest)

    collect(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            args = node.args
            for arg in args.posonlyargs + args.args + args.kwonlyargs:
                defined.add(arg.arg)
            if args.vararg:
                defined.add(args.vararg.arg)
            if args.kwarg:
                defined.add(args.kwarg.arg)
            if not isinstance(node, ast.Lambda):
                collect_block = node
                defined.add(node.name)
                for child in walk_local(ast.Module(body=node.body, type_ignores=[])):
                    if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
                        defined.add(child.id)
                    elif isinstance(child, (ast.Import, ast.ImportFrom)):
                        for alias in child.names:
                            defined.add(alias.asname or alias.name.split(".")[0])
                    elif isinstance(child, ast.ExceptHandler) and child.name:
                        defined.add(child.name)
                    elif isinstance(child, ast.MatchAs) and child.name:
                        defined.add(child.name)
                    elif isinstance(child, ast.MatchStar) and child.name:
                        defined.add(child.name)
                    elif isinstance(child, ast.MatchMapping) and child.rest:
                        defined.add(child.rest)
        elif isinstance(node, ast.ClassDef):
            defined.add(node.name)
    used = {node.id for node in ast.walk(tree)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
    return used - defined


if __name__ == "__main__":
    main()
