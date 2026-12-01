# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `✗ Synology Drive Client nicht gefunden` | app not installed or elsewhere: `make apply APP=/opt/Synology/SynologyDrive`, or export `SYNOLOGY_DRIVE_APP` |
| `Text file busy` | the client was running: `synology-drive stop`, then `make apply` (the tool normally does this itself) |
| window rules / WM_CLASS stop working | the wrapper uses `exec -a cloud-drive-ui`; if you replaced it by hand, re-run `make apply` |
| `make verify` reports leftovers | paste the output into an issue — the tool is built around that signal |
| client does not start after patching | `make remove`, then check `bin/cloud-drive-ui` is an ELF (`file ~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui`) |
| restore says *Backup ist kein ELF* | a script ended up in the backup; let the app update itself once, that brings the original file back |
| app updated, still light | `make patch` |
| `make docs` fails: *mkdocs not found* | `pip install -r requirements-docs.txt`, or use the CI container |
| text washed out | monitor HDR/gamma; surfaces are `#1E1E22`, text `#E3E3E7` |

## Diagnose commands

```console
$ make status                       # what is installed, which version
$ grep -c 'darkmode-apply' ~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui
$ head -3 ~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui     # wrapper?
$ file ~/.SynologyDrive/SynologyDrive.app/bin/cloud-drive-ui.real   # patched binary?
$ cat ~/.local/share/synology-drive-dark/manifest.json              # hashes + versions
$ synology-drive stop && make apply  # brute force, when in doubt
```

## Reporting a bug

Please include:

1. `make verify` output (full)
2. client version: `make status`
3. what is still bright: screenshot or the widget name
4. distro / Qt version if it is not Arch
