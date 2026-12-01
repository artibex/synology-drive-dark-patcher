# Synology Drive Dark Mode Patcher

Dark mode for the **Synology Drive Client** on Linux — verifiable, repeatable,
reversible. Built for people who run the AUR package `synology-drive` in a dark
session and cannot stand a single white pixel.

![Synology Drive Client in dark mode](assets/screenshot-sync-tasks.png)

*(server name, IP and sync path are blurred — the rest is untouched client UI)*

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

## What you get

| | |
|---|---|
| **No root** | everything lives in your home directory |
| **No dependencies** | `python3` (stdlib only), `make`, `bash` |
| **Reversible** | `make remove` restores the original files byte for byte |
| **Idempotent** | running `make apply` twice changes nothing |
| **Self-healing** | the launcher wrapper re-applies after an app self-update |
| **Provable** | `make verify` counts the light surfaces that are left, exit code 1 if any |

## Why a patcher and not a stylesheet?

The client has no dark theme and hard-codes widget styles in C++
(`setStyleSheet("QDialog { background-color: white; }")` and friends). Those
calls win over anything an application-wide stylesheet, `qt5ct`, `QT_STYLE_OVERRIDE`
or `GTK_THEME` could do — a theme-only approach always leaves half the UI white.
The only place that reaches those widgets is the binary's string table.

So the tool works on three layers at once: the binary literals, both widget
stylesheets, and a small Qt overlay for widgets the app does not style itself.
Details in [How it works](how-it-works.md).

## Requirements

- Linux with the Synology Drive Client (AUR `synology-drive`, portable build, 4.x)
- `python3` ≥ 3.9, `make`, `bash`
- app installed at `~/.SynologyDrive/SynologyDrive.app` (the AUR default)

## Start here

1. [Installation](installation.md) — clone, apply, verify
2. [Usage](usage.md) — every make target and CLI flag
3. [How it works](how-it-works.md) — what is patched and why it is safe
4. [Troubleshooting](troubleshooting.md) — when something looks off

!!! warning "Unofficial"
    This is not an official Synology tool. It only modifies files inside your
    home directory and keeps backups, but you run it at your own risk.
