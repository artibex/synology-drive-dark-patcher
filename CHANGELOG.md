# Changelog

## 1.0.0 – 2026-12-01

First release.

- `apply` / `patch`: patches ~150 colour literals inside the Qt5 client binary,
  transforms both widget stylesheets and installs a Qt overlay stylesheet plus a
  self-healing launcher wrapper
- `verify`: counts light surfaces left in binary and stylesheets (exit code 1
  when something is still bright)
- `status`: installation state, app version, update hint
- `remove` / `uninstall`: byte-identical restore from backups
- `--dry-run`, `--accent`, `--app`, `--data`, `--no-restart`
- Length-preserving binary patching, so string offsets never move
- 21 unit/end-to-end tests on a synthetic app tree
- migrates a pristine binary from earlier hand-rolled patches (`--pristine`,
  `~/.SynologyDrive/darkmode-backup/`)
