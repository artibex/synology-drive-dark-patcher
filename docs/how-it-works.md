# How it works

Three layers, all in your home directory:

| Layer | File | What it fixes |
|---|---|---|
| QSS literals in the binary | `bin/cloud-drive-ui.real` | ~150 hard-coded colours: dialog/card/list backgrounds, selected rows, muted text |
| Per-widget stylesheet sections | `drive.stylesheet`, `component.default.stylesheet` | surfaces, borders, tables, inputs, tray menu |
| Qt overlay stylesheet | `~/.local/share/synology-drive-dark/dark.qss` | widgets the app does not style itself: folder picker, checkboxes, scrollbars, menus, tooltips |

The overlay is passed by the launcher wrapper as `-stylesheet`. A wrapper is
needed because the app starts `bin/cloud-drive-ui` directly from its launcher,
autostart entry and tray — replacing that file is the only hook that catches
every start.

## Why the binary has to be patched

Widget styles set with `setStyleSheet()` in C++ have the highest priority in Qt's
stylesheet cascade. A QSS file passed on the command line cannot override them.
The client hard-codes, among others:

```cpp
QDialog { background-color: white; }
QDialog { background-color: White; }
QMessageBox { background-color: white; }
QMenu { background-color: white; }
QWidget#STRING_LIST_VIEW { background-color: white; border: 1px solid #C8D2DC; }
QListWidget::item:selected { background-color: #E8F8F9; color: #E3E3E7; }
#divider { background-color: rgb(236, 238, 240); border: 0; }
QLabel { color : #2E3032; font-size: 13px; }
QLabel { font-size: 13px; color: white; }          /* text on an accent surface */
```

## Literal shapes the patcher recognises

| Shape | Example | Why a plain hex regex misses it |
|---|---|---|
| property with odd spacing | `color : #2E3032` | `"color: #"` does not match |
| surface property | `background-color: #E8F8F9` | needs the property name to decide dark surface vs. text |
| `rgb()` / `rgba()` | `background-color: rgb(236, 238, 240)` | `\b` after `)` never matches (paren is not a word char) |
| bare hex constant | `… transparent\0#E8F8F9\0#F6F8FA\0 …` injected via `QString::arg` | no property context at all |
| bare word constant | `… #2A2A2F\0white\0 …` | must not hit `color: white` (text on teal) |
| dark HTML text | `color: rgba(65, 75, 85, 0.60)` | invisible once the surface is dark |

## Length preservation

String offsets inside a compiled binary must not move, so **every replacement
keeps the byte length**:

| Original | Replacement | Bytes |
|---|---|---|
| `#E8F8F9` | `#1E2E30` | 7 → 7 |
| `white` | `#222 ` (trailing space) | 5 → 5 |
| `rgba(65, 75, 85, 0.60)` | `rgba(227,227,231,0.60)` | 22 → 22 |
| `rgb(236, 238, 240)` | `rgb(30, 30, 34)   ` | 20 → 20 |

If a replacement would not fit, the literal is **skipped and reported** — never
truncated. The patcher asserts `len(patched) == len(original)` before writing.

## What is deliberately not touched

- **Accents** — `#1EB9C7`, `#2AC6D4`, `#0086E5` keep their hue; only *light,
  desaturated* surfaces (`luminance > 0.62`, `saturation < 0.36`) are rewritten.
- **`color: white`** — white text on teal buttons stays white.
- **Bright text** — only *dark* text literals (`#2E3032`, `#7E8082`, …) are
  brightened so they stay readable on dark surfaces.
- **Icons (PNG)** — white glyphs on a dark surface look intentional.

## Colour temperature

Neutral greys map onto the surface ramp, tinted colours keep their tint:

```
light neutral  → #1E1E22 / #232327 / #26262B / #2A2A2F
light teal     → #1E2E30      light blue → #1E2833      light warm → #302C1A
light border   → #3E3E46 / #4A4C50
```

## State, backups, manifest

```
~/.local/share/synology-drive-dark/
├── backup/bin/cloud-drive-ui          pristine client binary (ELF)
├── backup/drive.stylesheet            pristine stylesheet
├── backup/component.default.stylesheet
├── dark.qss                           generated overlay
├── check.png                          generated 16×16 check icon (no binary assets in the repo)
└── manifest.json                      patcher + app version, sha256 of every file
```

Two guards make restore safe:

- `is_elf()` — the launcher must really be a binary before it is stored as the
  pristine copy; a wrapper script (from an earlier hand-rolled patch) never
  ends up in the backup.
- the manifest compares app versions; after an update `status` warns instead of
  silently restoring an outdated file.

## Self-healing wrapper

```bash
#!/bin/bash
# managed by synology-drive-dark-patcher
python3 .../patcher.py apply --quiet --no-restart >/dev/null 2>&1 || true
exec -a cloud-drive-ui "$REAL" -stylesheet "$QSS" "$@"
```

`exec -a` keeps `WM_CLASS=cloud-drive-ui`, so existing window rules keep working.
The re-apply on every start is a no-op unless the app was updated.
