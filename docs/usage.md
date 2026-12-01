# Usage

## Make targets

| Target | Effect |
|---|---|
| `make` / `make help` | command overview + detected app path |
| `make apply` | install or re-apply dark mode (stops/restarts the client) |
| `make patch` | alias for `apply` — the command **after an app update** |
| `make verify` | proof: count light surfaces left (exit 1 if any) |
| `make status` | path, version, launcher/binary/overlay state, update hint |
| `make remove` | restore original binary + stylesheets (backups stay) |
| `make uninstall` | `remove` + delete the state directory |
| `make dry-run` | print what `apply` would change, write nothing |
| `make test` | unit + end-to-end tests on a synthetic app tree |
| `make docs` | build this documentation into `site/` |
| `make docs-serve` | live preview on <http://127.0.0.1:8000> |

Variables passed on the command line:

```console
$ make apply APP=/opt/Synology/SynologyDrive
$ make apply FLAGS="--accent #13ACBA --no-restart"
$ make verify PYTHON=python3.12
```

## Direct CLI

`patcher.py` is usable without make:

```console
$ ./patcher.py --help
$ ./patcher.py apply   [--app DIR] [--data DIR] [--dry-run] [--no-restart] [--accent HEX] [--pristine PATH]
$ ./patcher.py verify  [--app DIR] [--data DIR]
$ ./patcher.py status  [--app DIR] [--data DIR]
$ ./patcher.py remove  [--app DIR] [--data DIR] [--dry-run] [--no-restart]
$ ./patcher.py uninstall [--app DIR] [--data DIR]
```

Exit codes: `0` ok, `1` verification found light surfaces, `2` environment
problem (app not found, no backup, backup not a binary).

## After an app update

The client updates itself into your home directory and overwrites the patched
files. Then:

```console
$ make patch        # or: make apply
```

`make status` tells you when this is due:

```
  ⚠ App wurde aktualisiert (4.2.0 → 4.3.0): `make apply` erneut ausführen
```

If the updater replaced `bin/cloud-drive-ui`, the wrapper is gone and the client
simply starts unpatched — nothing breaks, you only lose the dark theme until the
next `make apply`.

## Preview changes

```console
$ make dry-run
Synology Drive Dark Mode Patcher 1.0.0
  App     /home/you/.SynologyDrive/SynologyDrive.app  (Version 4.2.0 (build 20058))
  Modus   dry-run (nichts wird geschrieben)
  • Binary: bereits gepatcht
  • drive.stylesheet: bereits dunkel
```

`--dry-run` writes neither the state directory nor any backup.

## Restoring after experiments

```console
$ make remove                # from the tool's own backups
$ make apply --pristine /path/to/original-binary   # import a pristine binary
```

If the backup is missing or no longer matches the installed version, the honest
answer is: let the app update itself once — that restores the original files.
