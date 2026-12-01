# Synology Drive Dark Mode Patcher

[![tests](https://github.com/artibex/synology-drive-dark-patcher/actions/workflows/tests.yml/badge.svg)](https://github.com/artibex/synology-drive-dark-patcher/actions/workflows/tests.yml)
[![docs](https://github.com/artibex/synology-drive-dark-patcher/actions/workflows/docs.yml/badge.svg)](https://artibex.github.io/synology-drive-dark-patcher/)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Dark mode for the **Synology Drive Client** on Linux — verifiable, repeatable,
reversible. Made for the AUR package `synology-drive` and everyone who cannot
stand a single white pixel in a dark session.

![Synology Drive Client in dark mode](docs/assets/screenshot-sync-tasks.png)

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

## Why a patcher and not a stylesheet?

The client hard-codes widget styling in C++ (`setStyleSheet("QDialog {
background-color: white; }")`), and those calls win over any application-wide
stylesheet. A `qt5ct`/`GTK_THEME`/`QT_STYLE_OVERRIDE` approach always leaves half
the UI white. This tool patches the actual source of the colours — the string
table of the binary — plus both widget stylesheets and a Qt overlay for the
widgets the app does not style itself.

## Commands

| Target | Effect |
|---|---|
| `make apply` | install or re-apply dark mode (stops/restarts the client) |
| `make patch` | alias for `apply` — the command after an app update |
| `make verify` | proof: counts light surfaces left, exit code 1 if any |
| `make status` | path, client version, launcher/binary/overlay state |
| `make remove` | restore original binary + stylesheets, byte for byte |
| `make uninstall` | `remove` + delete the state directory |
| `make dry-run` | show what `apply` would change, write nothing |
| `make test` | 23 unit/end-to-end tests, no installation needed |
| `make docs` / `make docs-serve` | build / preview the documentation |

No root, no pip packages — `python3` (stdlib), `make`, `bash`.

## Documentation

| Page | Content |
|---|---|
| [Overview](docs/index.md) | what it does, screenshots, requirements |
| [Installation](docs/installation.md) | clone, apply, verify, uninstall, custom paths |
| [Usage](docs/usage.md) | every make target, CLI flags, workflow after updates |
| [How it works](docs/how-it-works.md) | the three patch layers, literal shapes, length preservation |
| [Verification](docs/verification.md) | what `verify` checks, test coverage, CI |
| [Troubleshooting](docs/troubleshooting.md) | symptom → fix table, diagnostics |
| [Known limitations](docs/known-limitations.md) | busy toast, wizard step rail, white icons |
| [Development](docs/development.md) | layout, adding literals for a new client version, releasing |

Full documentation site: <https://artibex.github.io/synology-drive-dark-patcher/>

## How it works in one paragraph

Three layers are patched in your home directory: ~150 colour literals inside
`bin/cloud-drive-ui.real` (byte-length preserving, so string offsets never
move), both per-widget stylesheets (`drive.stylesheet`,
`component.default.stylesheet`), and a Qt overlay stylesheet for widgets the app
does not style itself. A small launcher wrapper in `bin/cloud-drive-ui`
re-applies the patch on every start and passes `-stylesheet`. Backups and a
manifest with sha256 hashes live in `~/.local/share/synology-drive-dark/`, which
is what makes `make remove` a byte-identical restore.

## CI/CD

| Workflow | Trigger | What it does |
|---|---|---|
| [`tests.yml`](.github/workflows/tests.yml) | push, PR, manual | unit tests on Python 3.9/3.11/3.12, CLI smoke test, `apply → verify` against a synthetic install |
| [`docs.yml`](.github/workflows/docs.yml) | push/PR touching docs | `mkdocs build --strict` (dead links fail the build) + deploy to GitHub Pages on `master` |

## Known limitations

- the busy toast (“Checking username and password…”) stays white — painted in
  `paintEvent`, unreachable from QSS or palette
- wizard step numbers lose their circle graphic (regenerated PNG)
- the literal list matches client 4.2.0; `make verify` reports anything new

Details and reasoning: [docs/known-limitations.md](docs/known-limitations.md).

## License

MIT — not affiliated with Synology. Runs entirely in your home directory and
keeps backups, but use it at your own risk.
