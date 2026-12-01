# Known limitations

Being honest about what still is not dark:

## Busy toast

The *“Checking username and password…”* overlay stays white. It is painted in
the app's own `paintEvent` (a rounded rectangle drawn with `QPainter`), so
neither a stylesheet nor the palette reaches it.

A workaround exists but was rejected on purpose: `QT_QPA_PLATFORMTHEME=gtk3`
gives Qt the dark Adwaita palette — and drags GTK's `text-scaling-factor` (1.64
on the test machine) into the app, blowing the whole UI up by ~4×. Not worth it
for one transient dialog.

## Wizard step rail

The *Create sync task* wizard shows bare numbers instead of circled numbers.
The circle is a per-start regenerated PNG (`tmp_tab.png`, 1-pixel gradient); the
patcher replaces the reference with a solid colour, which leaves the numbers
unstyled. A `border-radius` badge in the `tab_widget` section would fix it —
not implemented yet.

## White icons

Folder/NAS glyphs and a few button icons are white PNGs. On a dark surface they
look intentional, so they are left alone.

## Version coupling

The literal list is derived from client 4.2.0 (build 20058). A future build can
change the literals; `make verify` will tell you before you notice it in the UI.
Please open an issue with the `verify` output.

## App updates

The client self-updates into `~/.SynologyDrive` and overwrites patched files.
`make patch` re-applies. If the updater also replaces the launcher wrapper, the
client starts unpatched (nothing breaks) until you run `make apply` again.

## Restore after an update

Backups belong to the version they were taken from. After an update a restore
would write an outdated binary — the tool warns via `status` and refuses to
restore a backup that is not an ELF. `make apply` on the new version is the right
move.
