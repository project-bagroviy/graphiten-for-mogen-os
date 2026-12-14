# Graphiten

> **Experimental.** Work in progress; behavior and UI may change.
> **Version 1.2.3 is the actively developed branch**: new features, fixes and
> UI polish are planned to update more often.

A note editor for GNOME: GTK 4 + Libadwaita, Python 3, no network, no accounts.
Notes are plain `.md`/`.txt` files; everything stays local.

*Русская версия: [README.md](README.md).*

---

## What it is

- **Friction-free notes.** `Ctrl+N` and start typing. Files save themselves
  (5 seconds after the last edit, on switching notes, on closing the window).
- **Your data, locally.** Notes live in `~/.local/share/graphiten/` (XDG),
  settings in `~/.config/graphiten/settings.json`. No cloud, no accounts,
  no telemetry.
  > **Note (app id rename).** As of 1.2.3 the application id is
  > `io.graphiten.notes`, and data lives in `~/.local/share/graphiten/` and
  > `~/.config/graphiten/`. Old notes in `~/.local/share/mogged_notes/` and
  > settings in `~/.config/mogged_notes/` are **not deleted or migrated
  > automatically** — move them by hand if you need them.
- **Make it yours.** 10 themes (System, Graphite, Midnight, Chocolate, Light,
  Ocean, Forest, Sunset, Lavender, Nord), font family and size, sidebar width
  and side, top bar thickness, text column width, current-line highlight.
- **Reading.** Built-in viewer for `.md` (basic markup), `.txt` and code;
  `.pdf` opens in the system viewer.
- **PDF export** via `Gtk.PrintOperation`.
- **Three window states:** "No notes", empty background (nothing selected) and
  the editor.

What it does **not** do: cloud sync, plugins, encryption, full-text search.

## Looking ahead

Graphiten is written in Python (GTK 4 + Libadwaita via PyGObject), but the
sources are kept ready for a C port. What that means in practice:

- **Explicit tables and constants.** Settings are `SETTING_SPECS` with an
  `enum SettingId`, themes are a `THEMES` palette table, sizes and limits live
  in `info.py`. In C these become `const` arrays and enums; there is no second
  list of defaults.
- **State lives in fields.** No dictionary state: every object field is listed
  and reset explicitly (`_reset_window_state`), signals are named methods, not
  lambdas/closures.
- **GObject-native primitives.** `GSource` (`timeout_add`/`idle_add`),
  `Gtk.Widget.add_tick_callback`, `GAction`/`GSimpleAction`, virtual
  `do_activate`/`do_open`/`do_window_removed` map 1:1 onto C.
- **No Python magic in the UI:** `getattr`/`setattr` by string only in the
  settings table, narrow `except`, no `monkeypatch`, no dynamic attributes.
- **Deterministic build:** `build/build_single.py` bundles `src/*.py` into one
  monolith and checks duplicate definitions and unresolved names; the result is
  byte-for-byte reproducible.

The port is planned incrementally (C + GTK4/Libadwaita): tables and constants
stay as they are, widget/signal/state logic is written in C, and the Python
version remains the test reference.

## Inventory

An honest snapshot of what 1.2.3 has, what is polished, and what it lacks.
Readiness is a subjective score from the acceptance rounds; "✓" — done and
covered by tests, "◑" — present with a caveat, "✗" — absent on purpose / not yet.

### Present and polished

- ✓ **Notes:** list, editor, autosave (5 s), save on switch/close, autosave into
  `~/.local/share/graphiten/`.
- ✓ **Sidebar animation:** clip-window, smooth, reverses from the actual width,
  duration 100–1000 ms live; timer + tick callback; 28/28 tests.
- ✓ **Themes:** 10 palettes (system + 9), WCAG contrast (dim_fg/hover ≥ 5.12),
  live switching, current-line highlight.
- ✓ **Windows:** main (1000×640), settings (680×640, detachable), "Details"
  (546×494, rounded sheet), "Rename" (520×171), viewer (900×700).
- ✓ **Toolbar:** "Toolbar size" (46/34/28) for the main header only; 1 px black
  static line under it (inset box-shadow, no height change).
- ✓ **Counter and scrollbar:** always at the right edge, independent of the text
  column; the scrollbar appears only when there is something to scroll.
- ✓ **Data:** atomic write (tmp+fsync+replace), unique names, backup on start,
  symlink protection, surrogateescape filter, `/tmp` cleanup.
- ✓ **Settings:** 14 items, `SETTING_SPECS` + `enum SettingId`, validation
  (NaN/Infinity/surrogate/deep nesting), debounced write.
- ✓ **CLI:** `graphiten file.md`, `%U`, remote open via GApplication, single
  instance.
- ✓ **Install:** `install.sh`, deb (`graphiten_1.2.3_all.deb`), desktop entry,
  icon, `io.graphiten.notes.*`.
- ✓ **Code quality:** 0 `except Exception`, 0 `getattr/setattr` outside the
  settings table, build lint (duplicates/unresolved names), monolith == rebuild.
- ✓ **Tests:** 26 step files + smoke, 28/28 PASS, headless broadway.
- ✓ **Docs:** README (RU/EN), PROJECT_MAP, CHANGELOG, JOURNAL, GPL-3.0-only
  LICENSE, SPDX, "Looking ahead".

### Present with a caveat

- ◑ **"Retry" after a save error** while deleting: needs a second "Delete" press
  after a successful retry. No data loss.
- ◑ **Big data:** 10 MB note — start ~4 s; a `.md` with 240 KB of dense markup
  may stall the viewer (place_cursor after 800 tags).
- ◑ **NUL byte in `.md`:** text after NUL is truncated on save (GTK buffer is
  C-terminated); fix the file by hand.
- ◑ **Names starting with `.`** (except `.`/`..`): not loaded (filtered as
  hidden).
- ◑ **Repeated `open` from a second instance** while the viewer is open: the new
  file replaces the current one only if the first is already shown.
- ◑ **Markdown:** basic markup, not full CommonMark; 256 KB/800 tags limit
  (quadratic-time guard).
- ◑ **PDF printing:** no margin setting (fixed 40 pt), depends on Pango/Cairo.

### Removed/archived

- ✓ **1.0.0** — the archived branch (intentionally stopped, lives in its own
  repo), not abandoned: see its README.

### Not present (on purpose)

- ✗ Cloud, accounts, telemetry, sync.
- ✗ Plugins, encryption, full-text search.
- ✗ Full Markdown editor (viewer with basic markup only).
- ✗ Tabs, multi-document UI.
- ✗ Automatic data migration after the id rename (move manually).

## Requirements

- Debian/Ubuntu (or another distro with GTK 4.18 and Libadwaita 1.7)
- Python 3.13 + PyGObject
- Packages: `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `gir1.2-pango-1.0`

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-pango-1.0
```

## Installation

**deb package** (system-wide):

```bash
sudo apt install ./graphiten_1.2.3_all.deb
```

**No root** — into `~/.local` (the `graphiten` command, menu entry, icon):

```bash
./install.sh
```

The same is available from inside the app: "Settings → Application → Install in GNOME".

**Run from sources** (no install):

```bash
./run.sh              # or ./run.sh file.md
./Graphiten           # the bundled monolith
```

## Running and using

- `graphiten` opens the app; `graphiten file.md` opens the file in the viewer
  (`%U` from the desktop entry works).
- The installed copy lives in `~/.local/lib/graphiten/`; the menu entry is
  `~/.local/share/applications/io.graphiten.notes.desktop`.

### Keyboard shortcuts

| Keys | Action |
|---|---|
| `Ctrl+N` | New note |
| `Ctrl+S` | Save the note as a file… |
| `Ctrl+O` | Open file… |
| `Ctrl+,` | Settings |
| `Ctrl+Q` | Quit |
| `Ctrl+P` | Export to PDF |
| `F9` | Toggle sidebar |
| `F11` | Fullscreen |
| `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | Text zoom |

The note "⋯" menu: "Rename", "Details", "Delete".

### Settings

Everything in the settings window applies live (theme, font, size, sidebar
width, animation duration, toolbar, text column, margins, highlighting).
"Detached settings window" makes settings independent of the main window.

### Data

| Path | What |
|---|---|
| `~/.local/share/graphiten/` | Notes (`.md`, `.txt`) |
| `~/.config/graphiten/settings.json` | Settings |
| `~/.cache/graphiten_notes/` | Backup of notes (made on every start) |
| `~/.local/bin/graphiten` | Launch command |
| `~/.local/share/applications/io.graphiten.notes.desktop` | Menu entry |

## Project layout

```
Graphiten/                       ← project folder
├── README.md / ENREADME.md      ← this file and the Russian original
├── LICENSE                      ← GPL-3.0-only
├── Graphiten                    ← monolith (bundled src/*.py)
├── graphiten_1.2.3_all.deb      ← deb package
├── io.graphiten.notes.desktop   ← menu entry
├── run.sh                       ← run from sources
├── install.sh                   ← install into ~/.local
├── JOURNAL.md                   ← change history (one line per step)
├── src/                         ← sources
│   ├── info.py                  ← identity, paths, constants
│   ├── settings.py              ← SETTING_SPECS table + JSON
│   ├── themes.py                ← 10 theme palettes + CSS generator
│   ├── installer.py             ← install/uninstall in ~/.local
│   └── main.py                  ← window, sidebar, editor, settings, printing
├── build/                       ← build
│   ├── build_single.py          ← bundle src → Graphiten (with lint)
│   └── deb_build/               ← control, postinst, prerm, wrapper, icon
├── tests/                       ← headless regression (run_all.sh)
└── docs/                        ← PROJECT_MAP.md/.txt, CHANGELOG.md, screenshots/
```

## Building

```bash
python3 build/build_single.py                # → ./Graphiten (with duplicate/name lint)
cd build/deb_build && TMPDIR=/tmp ./build_deb.sh
cp graphiten_1.2.3_all.deb ../../            # put the deb in the project root
./install.sh                                 # refresh ~/.local
```

`build_single.py` strips imports, orders modules by real dependencies, catches
duplicate definitions (including class methods) and unresolved names; the build
fails on any of these.

## Tests

```bash
tests/run_all.sh          # all tests (~2–4 minutes): 26 step files + bundle smoke
tests/run_all.sh step16   # only tests with "step16" in the name
```

Tests are fully headless: the runner starts its own `gtk4-broadwayd` on a free
port, isolates `HOME`/`XDG_*` in `/tmp`, sets `GRAPHITEN_UNIQUE=0` and
`GSETTINGS_BACKEND=memory`. Without `gtk4-broadwayd` the runner refuses to
start; every step test checks `GDK_BACKEND=broadway` itself, so no window
appears on the real display (the bundle smoke import creates no window). Tests never modify the repository.

Coverage: sidebar animation (frames, duration, interruption, stress), opening
files from the CLI, saving/deleting/write errors, dialogs and the note menu,
themes and contrast, live settings, window re-creation, markdown limits,
bundling and lint.

## Documentation

| File | What it is |
|---|---|
| [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md) | project map: modules, functions, decisions, paths |
| [`docs/PROJECT_MAP.txt`](docs/PROJECT_MAP.txt) | same as plain text |
| [`docs/CHANGELOG.md`](docs/CHANGELOG.md) | version history |
| [`JOURNAL.md`](JOURNAL.md) | chronological change log (one line per step) |
| [`tests/README.md`](tests/README.md) | how to run the headless tests |

## Design principles

- **Minimal state, explicit data.** Settings are a `SETTING_SPECS` table,
  themes are a palette table, constants live in `info.py`. In C these are
  `const` arrays and enums.
- **No Python magic in the UI.** No `getattr` by string names in menus or
  properties, no monkeypatching; timers are `GSource`, actions are `GAction`.
- **Errors reach the user.** A failed write shows a "Could not save" dialog
  with Retry / Cancel / Close without saving instead of staying silent.
- **Data is never lost.** Atomic writes (tmp + fsync + replace), unique note
  names, backups on startup.
- **The code is prepared for a C port.** Tables and constants everywhere, and
  comments explain *why* (GTK4/libadwaita quirks).

## License

GPL-3.0-only — see [`LICENSE`](LICENSE). Free software: you may use, study,
modify and redistribute it; derivative works must stay under the same license.
