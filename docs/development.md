# Development

## Layout

```
Makefile                 make targets (apply/verify/status/remove/uninstall/docs/test)
patcher.py               the whole patcher, stdlib only
mkdocs.yml               documentation configuration
requirements-docs.txt    mkdocs + theme
docs/                    this documentation
tests/test_patcher.py    23 unit/end-to-end tests
.github/workflows/       CI: tests + docs
```

## Tests

```console
$ make test
$ python3 -m unittest discover -s tests -v      # same thing, verbose
```

The tests build a synthetic app tree with every literal shape from the real
binary, so no installation is required — that is what makes CI possible.

## Adding literals for a new client version

1. Extract the QSS strings from the new binary:

   ```console
   $ strings -n 6 ~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui.real | grep -n "background-color"
   ```

2. Find light values that `make verify` does not report yet.
3. Add them to `TEXT_MAP` (text), `BARE_MAP` (bare constants) or — if they follow
   a property — nothing at all, the generic surface regex picks them up.
4. Keep replacements the same byte length: 7-char hex stays 7 chars, `white`
   becomes `#222 ` (5), `rgba(...)` needs the spaces dropped to stay inside the
   original length.
5. Add a case to `BINARY_BLOB` in `tests/test_patcher.py` and run `make test`.

## CI/CD

| Workflow | Trigger | What it does |
|---|---|---|
| `tests.yml` | push, PR, manual | unittest matrix (3.9/3.11/3.12), CLI smoke test, `apply → verify` against a synthetic install |
| `docs.yml` | push/PR touching docs, manual | `mkdocs build --strict` (broken links/nav fail the build), deploy to GitHub Pages on `master` |

Documentation is built with Material for MkDocs:

```console
$ make docs          # build into site/
$ make docs-serve    # live preview on 127.0.0.1:8000
$ make docs-check    # strict build, same as CI
```

### One-time setup for Pages

In the repository: **Settings → Pages → Source: GitHub Actions**. After that,
every push to `master` publishes to <https://artibex.github.io/synology-drive-dark-patcher/>.

## Releasing

```console
$ git tag -a v1.0.0 -m "1.0.0"
$ git push origin v1.0.0
```

Bump `VERSION` in `patcher.py` and add a `CHANGELOG.md` entry first.

## Contributing

Most useful contributions:

- reports from `make verify` on another distro or client version
- new light literals with the exact surrounding QSS
- fixes for the [known limitations](known-limitations.md)
