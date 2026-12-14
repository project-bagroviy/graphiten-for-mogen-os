#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Smoke headless: import файла приложения без запуска (окно не создаётся)."""
import importlib.machinery, importlib.util, sys, os
path = sys.argv[1]
if path.endswith(".py"):
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location("graphiten_app", path)
else:
    loader = importlib.machinery.SourceFileLoader("graphiten_app", path)
    spec = importlib.util.spec_from_loader("graphiten_app", loader)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print("import OK:", path, "| SidebarSplit:", hasattr(mod, "SidebarSplit"), "| NotesApplication:", hasattr(mod, "NotesApplication"))
