# Installation

## Requirements

| Requirement | Notes |
|---|---|
| Synology Drive Client 4.x | AUR `synology-drive`, or Synology's portable Linux build |
| `python3` ≥ 3.9 | stdlib only — no pip packages needed |
| `make`, `bash` | `exec -a` is a bashism, the wrapper uses bash |
| write access to `~/.SynologyDrive` | no root, no sudo anywhere |

The app self-copies itself into `~/.SynologyDrive/SynologyDrive.app` on first
start; that copy is what gets patched. `/opt/Synology/SynologyDrive` (the
launcher installed by the package) stays untouched.

## Install

```console
$ git clone https://github.com/artibex/synology-drive-dark-patcher.git
$ cd synology-drive-dark-patcher
$ make apply
```

```
Synology Drive Dark Mode Patcher 1.0.0
  App     /home/you/.SynologyDrive/SynologyDrive.app  (Version 4.2.0 (build 20058))
  • Synology Drive Client gestoppt (Binary war gesperrt)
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
  • Synology Drive Client neu gestartet (läuft im Tray)
```

`make apply` stops a running client (a patched binary cannot be written while
it is mapped), patches, and starts it again. Use `FLAGS="--no-restart"` to keep
it closed.

## Verify

```console
$ make verify
```

Exit code `0` means: no light surfaces left in the binary and both stylesheets.
Exit code `1` prints what is still bright — that output is the most useful
thing you can put into an issue.

## Uninstall

```console
$ make remove       # original binary + stylesheets back (backups kept)
$ make uninstall    # ... and the state directory removed
```

## Different install path

```console
$ make apply APP=/opt/Synology/SynologyDrive
$ SYNOLOGY_DRIVE_APP=/opt/Synology/SynologyDrive make status
```

## What ends up on disk

| Path | Content |
|---|---|
| `~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui` | launcher wrapper (bash) |
| `~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui.real` | patched client binary |
| `~/.SynologyDrive/SynologyDrive.app/*.stylesheet` | dark-transformed widget stylesheets |
| `~/.local/share/synology-drive-dark/` | overlay stylesheet, generated check icon, backups, manifest |

`XDG_DATA_HOME` is respected; override fully with `--data DIR`.
