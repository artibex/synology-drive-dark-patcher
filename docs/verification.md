# Verification

There are two independent ways to check the result: `make verify` on your
machine, and the test suite in CI.

## `make verify`

```console
$ make verify
Verifikation – /home/you/.SynologyDrive/SynologyDrive.app (Version 4.2.0 (build 20058))
✓ Launcher-Wrapper aktiv
✓ Binary: 0 helle Fläche(n)
✓ drive.stylesheet: 0 helle Fläche(n)
✓ component.default.stylesheet: 0 helle Fläche(n)
✓ Overlay /home/you/.local/share/synology-drive-dark/dark.qss
```

What it does:

1. scans the patched binary with the same regexes the patcher uses and counts
   light surfaces (`luminance > 0.62`, `saturation < 0.36`)
2. parses both stylesheets property by property — skipping `color:` so that
   deliberately bright text is not reported
3. checks that the launcher wrapper and the overlay stylesheet exist

Exit code `1` means leftovers exist. Example from the first run before the
`#A0AAB4` mapping was fixed:

```
✗ drive.stylesheet: 3 helle Fläche(n)
      border: #9AA4AE
      border-color: #9AA4AE
      border-color: #9AA4AE
```

That output is exactly what you should paste into an issue.

## Test suite

```console
$ make test
Ran 23 tests in 0.3s
OK
```

The suite never touches an installed client. It builds a synthetic
`SynologyDrive.app` that contains every literal shape found in the real binary
and asserts:

| Area | Assertions |
|---|---|
| binary patching | length preserved, no light surfaces left, accents and white-on-accent survive, `rgb()`/`rgba()`/bare constants handled, idempotent |
| stylesheet patching | surfaces dark, `color:` untouched, `TMPIMG_LOC` images replaced, idempotent |
| assets | generated PNG is a valid 16×16 image, overlay stylesheet has no unresolved `$placeholders` |
| end-to-end | `apply → verify → remove` restores byte-identical files, `apply` twice is a no-op, `--dry-run` writes nothing, `uninstall` deletes state |
| robustness | foreign wrapper is never stored as pristine binary, restore refuses a non-ELF backup |

### Real-binary check (manual)

```console
$ cp -a ~/.SynologyDrive/SynologyDrive.app /tmp/sandbox/
$ ./patcher.py apply --app /tmp/sandbox/SynologyDrive.app --data /tmp/sandbox/state --no-restart
$ ./patcher.py verify --app /tmp/sandbox/SynologyDrive.app --data /tmp/sandbox/state
$ ./patcher.py remove --app /tmp/sandbox/SynologyDrive.app --data /tmp/sandbox/state --no-restart
```

Result against client 4.2.0 (build 20058): 146 literals patched, `verify`
0/0/0, `remove` restored all three files with matching sha256.

## CI

`.github/workflows/tests.yml` runs the suite on Python 3.9 / 3.11 / 3.12, does a
CLI smoke test and performs a full `apply → verify` cycle against a synthetic
install on every push and pull request.

`.github/workflows/docs.yml` builds this documentation with `mkdocs build
--strict` on every change and deploys it to GitHub Pages on `master`.
