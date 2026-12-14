#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""ШАГ 4: тест линта сборки (D1) — дубли методов класса ловятся."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import os as _os
# Защита от случайного показа окон на реальном дисплее пользователя:
# тесты вызывают present(), поэтому работают только на broadway-дисплее
# (tests/run_all.sh поднимает свой gtk4-broadwayd). Если GDK_BACKEND не
# broadway — тест отказывается запускаться.
if _os.environ.get("GDK_BACKEND") != "broadway":
    raise SystemExit(
        "ОТКАЗ: тесты запускаются только с GDK_BACKEND=broadway "
        "(используйте tests/run_all.sh; окна на реальном дисплее недопустимы)"
    )

PROJECT = os.environ.get("GRAPHITEN_TEST_REPO") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail else ""))


_cleanups = []


def main():
    spec = importlib.util.spec_from_file_location(
        "build_single", os.path.join(PROJECT, "build", "build_single.py"))
    bs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bs)

    # 1) Реальный src/main.py и Graphiten: дублей нет.
    for rel in ("src/main.py", "Graphiten"):
        src = open(os.path.join(PROJECT, rel), encoding="utf-8").read()
        dups = bs.lint_definitions(src, rel)
        check(f"{rel}: lint_definitions — дублей нет (включая методы/константы)",
              dups == [], str(dups))

    # 2) on_editor_allocated — ровно один def в main.py и в монолите.
    import ast
    for rel in ("src/main.py", "Graphiten"):
        tree = ast.parse(open(os.path.join(PROJECT, rel), encoding="utf-8").read())
        count = sum(1 for x in ast.walk(tree)
                    if isinstance(x, ast.FunctionDef) and x.name == "on_editor_allocated")
        check(f"{rel}: on_editor_allocated ровно один", count == 1, str(count))

    # 3) Позитивные кейсы (дубли ловятся).
    cases = {
        "дубль метода в классе": (
            "class A:\n    def f(self): pass\n    def f(self): pass\n",
            [("A", "A.f", 2, 3)]),
        "дубль метода во вложенном классе": (
            "class A:\n    class B:\n        def f(self): pass\n        def f(self): pass\n",
            [("B", "A.B.f", 3, 4)]),
        "дубль вложенного класса": (
            "class A:\n    class B: pass\n    class B: pass\n",
            [("A", "A.B", 2, 3)]),
        "дубль метода модуля": ("def f(): pass\ndef f(): pass\n", [("t.py", "f", 1, 2)]),
        "дубль константы модуля": ("X = 1\nX = 2\n", [("t.py", "X", 1, 2)]),
    }
    for title, (code, expected) in cases.items():
        got = bs.lint_definitions(code, "t.py")
        check(f"ловит: {title}", got == expected, f"{got} != {expected}")

    # 4) Негативные кейсы (не ложно-положительные).
    ok_cases = {
        "методы в разных классах": "class A:\n    def f(self): pass\nclass B:\n    def f(self): pass\n",
        "одноимённый метод вложенного и внешнего": "class A:\n    class B:\n        def f(self): pass\n    def f(self): pass\n",
        "разные методы": "class A:\n    def f(self): pass\n    def g(self): pass\n",
        "атрибуты класса, разные": "class A:\n    x = 1\n    y = 2\n",
        "property + @x.setter": (
            "class Z:\n    @property\n    def value(self): return 1\n"
            "    @value.setter\n    def value(self, v): pass\n"),
        "property + setter + deleter": (
            "class Z:\n    @property\n    def v(self): return 1\n"
            "    @v.setter\n    def v(self, x): pass\n"
            "    @v.deleter\n    def v(self): pass\n"),
        "повторное присваивание атрибута в классе": "class Y:\n    x = 1\n    x = 2\n",
        "import в классе (легальная привязка атрибута)": (
            "class A:\n    import os\n    from math import pi\n"),
        "одинаковые имена в разных ветках if/else": (
            "if True:\n    def f(): pass\nelse:\n    def f(): pass\n"),
    }
    for title, code in ok_cases.items():
        got = bs.lint_definitions(code, "t.py")
        check(f"не ложно: {title}", got == [], str(got))

    # 5) Сборка останавливается на дубле метода: копия проекта в /tmp.
    src = open(os.path.join(PROJECT, "src", "main.py"), encoding="utf-8").read()
    broken = src.replace(
        "    def on_editor_allocated(self, width):",
        "    def on_editor_allocated(self, width):\n        return\n\n"
        "    def on_editor_allocated(self, width):", 1)
    check("искусственный дубль вставлен в копию", broken.count("def on_editor_allocated") == 2)
    # передаём в lint напрямую (как делает main())
    dups = bs.lint_definitions(broken, "main.py")
    check("искусственный дубль метода ловится (main.py)",
          len(dups) == 1 and dups[0][1] == "NotesApplication.on_editor_allocated", str(dups))

    # 5b) unresolved_names: match/case не дайт ложных, import в классе определяется.
    src_match = (
        "def f(x):\n"
        "    match x:\n"
        "        case {'a': v, **rest}:\n"
        "            return v, rest\n"
        "        case [a, *b]:\n"
        "            return a, b\n"
        "        case str() as s:\n"
        "            return s\n"
        "    return None\n"
        "class C:\n"
        "    import os as _os\n"
        "    def g(self):\n"
        "        return _os.sep\n")
    check("unresolved_names: match/case и import в классе не дают ложных",
          bs.unresolved_names(src_match) == set(), str(bs.unresolved_names(src_match)))
    src_broken = "def f():\n    return undefined_name\n"
    check("unresolved_names: реально неопределённое имя лоцится",
          "undefined_name" in bs.unresolved_names(src_broken))

    # 6) Реальный запуск сборки в /tmp-копии проекта с дублем → exit != 0.
    tmp = tempfile.mkdtemp(prefix="coord4_")
    _cleanups.append(tmp)
    os.makedirs(os.path.join(tmp, "src"))
    os.makedirs(os.path.join(tmp, "build"))
    for f in ("info.py", "settings.py", "themes.py", "installer.py"):
        open(os.path.join(tmp, "src", f), "w", encoding="utf-8").write(
            open(os.path.join(PROJECT, "src", f), encoding="utf-8").read())
    open(os.path.join(tmp, "src", "main.py"), "w", encoding="utf-8").write(broken)
    open(os.path.join(tmp, "build", "build_single.py"), "w", encoding="utf-8").write(
        open(os.path.join(PROJECT, "build", "build_single.py"), encoding="utf-8").read())
    proc = subprocess.run([sys.executable, "build/build_single.py"], cwd=tmp,
                          capture_output=True, text=True, timeout=120)
    check("сборка в /tmp-копии с дублем останавливается (exit=1, текст про дубль)",
          proc.returncode != 0 and "определено дважды" in proc.stdout + proc.stderr,
          f"rc={proc.returncode} out={(proc.stdout + proc.stderr).strip()[:160]!r}")

    import shutil as _shutil
    for _path in _cleanups:
        _shutil.rmtree(_path, ignore_errors=True)
    fails = [r for r in RESULTS if not r[1]]
    print(f"\nИТОГО: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    for name, _, detail in fails:
        print("  FAILED:", name, detail)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
