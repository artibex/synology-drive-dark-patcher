# Synology Drive Dark Mode Patcher

Dark mode for the **Synology Drive Client** on Linux — verifiable, repeatable, reversible.

For people who run the AUR package `synology-drive` (or Synology's portable
Linux build) and cannot stand a single white pixel in a dark session.

```console
$ git clone https://github.com/artibex/synology-drive-dark-patcher.git
$ cd synology-drive-dark-patcher
$ make apply
$ make verify
```

```
✓ Launcher-Wrapper aktiv
✓ Binary: 0 helle Fläche(n)
✓ drive.stylesheet: 0 helle Fläche(n)
✓ component.default.stylesheet: 0 helle Fläche(n)
✓ Overlay /home/you/.local/share/synology-drive-dark/dark.qss
```

![Synology Drive Client in dark mode](docs/screenshot-sync-tasks.png)

*(server name, IP and sync path are blurred — the rest is untouched client UI)*

---

## Why a patcher and not a stylesheet?

The client has no dark theme and — worse — it **hard-codes widget styles in
C++** (`setStyleSheet("QDialog { background-color: white; }")` and friends).
Those calls win over anything an application-wide stylesheet could do, so a
`QT_STYLE_OVERRIDE`/`qt5ct`/`GTK_THEME` hack only ever styles half of the UI.
The only place that actually reaches those widgets is the binary's string table.

This tool patches, in your home directory (no root needed):

| Layer | File | What it fixes |
|---|---|---|
| QSS literals in the binary | `~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui.real` | ~150 hard-coded colours: dialog/card/list backgrounds, selected rows, muted text |
| Per-widget stylesheet sections | `drive.stylesheet`, `component.default.stylesheet` | surfaces, borders, tables, inputs, tray menu |
| Qt overlay stylesheet | `~/.local/share/synology-drive-dark/dark.qss` | widgets the app does not style itself: folder picker, checkboxes, scrollbars, menus, tooltips |

A tiny launcher wrapper (`bin/cloud-drive-ui`) re-runs the patcher on every
start and hands `-stylesheet dark.qss` to Qt, so the theme is self-healing
after an app self-update.

## Requirements

- Arch/Omarchy (or any distro with the Synology portable build), Qt5 client
- `python3` (stdlib only — no pip packages), `make`, `bash`
- The app installed at `~/.SynologyDrive/SynologyDrive.app` (AUR default)

## Make targets

| Target | Effect |
|---|---|
| `make` / `make help` | show the command overview |
| `make apply` | install or re-apply dark mode (stops/restarts the app if running) |
| `make patch` | alias for `apply` — use after an app update |
| `make verify` | proof: counts light surfaces that are still left |
| `make status` | path, version, wrapper/binary/overlay state, pending update hint |
| `make remove` | restore original binary + stylesheets (backups are kept) |
| `make uninstall` | `remove` + delete the state directory |
| `make dry-run` | print what `apply` would change, write nothing |
| `make test` | unit + end-to-end tests on a synthetic app tree |

Variables: `APP=/path/to/SynologyDrive.app`, `PYTHON=python3.12`,
`FLAGS="--accent #13ACBA --no-restart"`.

## What it actually does on `apply`

```
$ make apply
Synology Drive Dark Mode Patcher 1.0.0
  App     /home/you/.SynologyDrive/SynologyDrive.app  (Version 4.2.0 (build 20058))
  • Binärkopie angelegt: bin/cloud-drive-ui.real
  • Launcher-Wrapper installiert: bin/cloud-drive-ui
  • Binary: 146 Literale gepatcht
      bare 'white'       27
      bare constants     19
      rgba text           2
      surface literals   32
      text colours       66
  • drive.stylesheet: 212 Stellen angepasst
  • component.default.stylesheet: 165 Stellen angepasst
  • Overlay: ~/.local/share/synology-drive-dark/dark.qss

✓ Keine hellen Flächen mehr (Binary + Stylesheets)
```

Every replacement is **byte-length preserving** — string offsets inside a
compiled binary must not shift, otherwise the app crashes. Hex tokens are
7 characters in, 7 characters out, the bare word `white` becomes `#222 `
(5 bytes), `rgba(65, 75, 85, 0.60)` becomes `rgba(227,227,231,0.60)`. Anything
that would not fit is skipped and reported, never truncated.

Accent colours (`#1EB9C7`, `#2AC6D4`, `#0086E5`) and white text *on* accent
surfaces are deliberately left alone — the tool only rewrites **light,
desaturated surfaces** and **dark text on dark backgrounds**.

## After an app update

The client updates itself into your home directory and replaces the patched
files. Then:

```console
$ make patch      # or: make apply
```

`make status` warns you when the app version changed since the last patch:

```
  ⚠ App wurde aktualisiert (4.2.0 → 4.3.0): `make apply` erneut ausführen
```

If the self-updater replaced `bin/cloud-drive-ui`, the wrapper is gone and the
app simply starts unpatched — nothing breaks, you just re-apply.

## Uninstall / restore

```console
$ make remove       # original binary + stylesheets come back (byte-identical)
$ make uninstall    # ... and the state directory is deleted
```

Restoration is a plain file copy from
`~/.local/share/synology-drive-dark/backup/`, verified in the test suite with
`sha256sum -c`. If the app was updated *after* patching, the backup no longer
matches that version — don't restore then, just `make apply` on the new files.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `✗ Synology Drive Client nicht gefunden` | app not installed or elsewhere: `make apply APP=/opt/Synology/SynologyDrive` or set `SYNOLOGY_DRIVE_APP` |
| `Text file busy` | the UI was running: `synology-drive stop`, then `make apply` (the tool normally does this itself) |
| Window rules / WM_CLASS break | the wrapper uses `exec -a cloud-drive-ui`, which keeps `WM_CLASS=cloud-drive-ui`; if you replaced it by hand, re-run `make apply` |
| `make verify` reports leftovers | send the output in an issue — that is exactly the signal this tool is built on |
| Text looks washed out | your monitor's HDR/gamma; the palette is `#1E1E22` surfaces on `#E3E3E7` text |
| Restore after a failed experiment | `make remove`, or copy the pristine binary from the backup dir over `bin/cloud-drive-ui` |

## Known limitations

- **Busy toast** ("Checking username and password…") stays white. It is painted
  in the app's own `paintEvent`, so neither QSS nor palette reaches it. Using
  `QT_QPA_PLATFORMTHEME=gtk3` would fix the palette but drags GTK's
  `text-scaling-factor` into the app and blows the UI up — rejected on purpose.
- **Wizard step rail** shows bare numbers instead of circles: the circle is a
  per-start regenerated PNG (`tmp_tab.png`) that had to be replaced by a colour.
- Some icons are white PNGs (folder/NAS glyphs) — visually fine on dark,
  left untouched.
- Patches a *specific* client generation (4.x). If a future build changes the
  literal layout, `make verify` will tell you before you notice in the UI.

## Development

```console
$ make test          # 21 tests, no app installation required
$ make dry-run       # inspect what would happen on your machine
$ ./patcher.py --help
```

The test suite builds a synthetic `SynologyDrive.app` containing every literal
shape found in the real binary (properties with odd spacing, `rgb()`, `rgba()`
text colours, bare `white`, bare hex constants) and asserts:

- patch length is preserved, patched output contains no light surfaces
- patching twice changes nothing
- accents and white-on-accent text survive
- `apply → verify → remove` restores the original files byte for byte
- `--dry-run` writes nothing, `uninstall` deletes the state directory

Contributions are welcome — most useful: verifying the literal list against a
new client version, and reports from `make verify` on other distros.

## License

MIT — see [LICENSE](LICENSE). Not affiliated with Synology. Use at your own
risk; the tool only touches files in your home directory and keeps backups.
