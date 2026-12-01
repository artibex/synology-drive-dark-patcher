"""Tests for the Synology Drive Dark Mode Patcher.

Runs entirely on a synthetic app tree – the real client is never touched.

    make test        # or: python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import hashlib
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import patcher  # noqa: E402

# A binary blob that reproduces every literal shape found in the 4.2.0 build:
# properties with/without spaces, rgb(), rgba(), bare hex and bare "white".
BINARY_BLOB = b"\x7fELF" + b"\x00" * 12 + b"".join([
    b"\x00QDialog { background-color: White; }\x00",
    b"\x00QMessageBox { background-color: white; }\x00",
    b"\x00QWidget#STRING_LIST_VIEW { \tbackground-color: white; \t\n"
    b"\tborder: 1px solid #C8D2DC; \n}\x00",
    b"\x00QListWidget::item:selected { \tbackground-color: #E8F8F9; \n"
    b"\tcolor: #E3E3E7; }\x00",
    b"\x00#divider{ background-color: rgb(236, 238, 240); border: 0;}\x00",
    b"\x00QLabel { color : #2E3032; font-size: 13px; }\x00",
    b"\x00QLabel { font-size: 13px; color: white;}\x00",          # text stays white
    b"\x00QWidget#CREATEBUTTON { border: 1px solid #09A0AD; "
    b"background-color: #1EB9C7; }\x00",                          # accent survives
    b"\x00transparent\x00#E8F8F9\x00#F6F8FA\x00",                 # bare constants
    b"\x00#2A2A2F\x00white\x00/\x00",                             # bare word constant
    b"\x00<span style=\"color: rgba(65, 75, 85, 0.60);\">%1</span>\x00",
    b"\x00QWidget#TypeWidget { background-color: white; border: 1px solid #D8DADC; "
    b"border-radius: 5px;}\x00",
])

STYLESHEET = """\
== normal_text ==
QLabel {
\tcolor: #2E3032;
\tfont-size: 13px;
}

== ds_list ==
QListView {
\tbackground: #FFFFFF;
\tborder: 1px solid #D8DADC;
}
QListView::item:selected {
\tbackground-color: #E8F8F9;
}

== tab_widget ==
QListWidget {
\tbackground-image: url(TMPIMG_LOC/tmp_tab2.png);
}
QListWidget::item:selected {
\tbackground-image: url(TMPIMG_LOC/tmp_tab.png);
}

== tooltip_text ==
QLabel {
\tcolor: white;
\tbackground-color: #414141;
}
"""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_fake_app(root: Path, *, patched: bool = False) -> patcher.AppPaths:
    """Create a minimal app tree that looks like a real installation."""
    (root / "bin").mkdir(parents=True, exist_ok=True)
    blob = BINARY_BLOB
    if patched:
        blob, _ = patcher.patch_binary(blob)
    (root / "bin" / "cloud-drive-ui").write_bytes(blob)
    os.chmod(root / "bin" / "cloud-drive-ui", 0o755)
    (root / "drive.stylesheet").write_text(STYLESHEET)
    (root / "component.default.stylesheet").write_text(STYLESHEET)
    (root / "INFO").write_text("[Version]\nmajor_version = 4\nminor_version = 2\n"
                               "mini_version = 0\nbuild_version = 20058\n")
    return patcher.AppPaths(root)


class PatchBinaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.patched, self.stat = patcher.patch_binary(BINARY_BLOB)

    def test_length_is_preserved(self) -> None:
        self.assertEqual(len(self.patched), len(BINARY_BLOB))

    def test_no_light_surfaces_left(self) -> None:
        self.assertEqual(patcher.find_light_surfaces(self.patched), [])

    def test_idempotent(self) -> None:
        again, stat = patcher.patch_binary(self.patched)
        self.assertEqual(again, self.patched)
        self.assertEqual(stat.applied, 0)

    def test_accent_untouched(self) -> None:
        self.assertIn(b"background-color: #1EB9C7", self.patched)

    def test_white_text_on_accent_is_kept(self) -> None:
        self.assertIn(b"color: white;}", self.patched)

    def test_selection_colour_becomes_dark_teal(self) -> None:
        self.assertIn(b"#1E2E30", self.patched)

    def test_bare_word_white_replaced(self) -> None:
        self.assertIn(b"\x00#2A2A2F\x00#222 ", self.patched)

    def test_rgb_surface_replaced(self) -> None:
        self.assertNotIn(b"rgb(236, 238, 240)", self.patched)

    def test_dark_text_on_dark_is_brightened(self) -> None:
        self.assertIn(b"#E3E3E7", self.patched)


class PatchStylesheetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.patched, self.stat = patcher.patch_stylesheet(STYLESHEET)

    def test_no_light_surfaces_left(self) -> None:
        self.assertEqual(patcher.stylesheet_light_surfaces(self.patched), [])

    def test_text_colours_brightened(self) -> None:
        self.assertIn("color: #E3E3E7", self.patched)

    def test_white_text_color_preserved(self) -> None:
        self.assertIn("color: white;", self.patched)

    def test_tmp_images_replaced(self) -> None:
        self.assertNotIn("TMPIMG_LOC", self.patched)

    def test_idempotent(self) -> None:
        again, stat = patcher.patch_stylesheet(self.patched)
        self.assertEqual(again, self.patched)
        self.assertEqual(stat.applied, 0)


class AssetTests(unittest.TestCase):
    def test_checkmark_is_a_png(self) -> None:
        png = patcher.checkmark_png()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", png[16:24])
        self.assertEqual((width, height), (16, 16))

    def test_overlay_stylesheet_renders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = patcher.State(Path(tmp))
            qss = patcher.render_qss(state)
            self.assertIn("QTreeView::item:selected", qss)
            self.assertIn(str(state.check_png), qss)
            self.assertNotIn("$", qss)          # every placeholder substituted
            self.assertIn("QCheckBox::indicator:checked", qss)


class EndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.app = build_fake_app(self.root / "SynologyDrive.app")
        self.data = self.root / "state"
        self.original = (self.app.ui).read_bytes()
        self.orig_sheets = {p.name: p.read_bytes() for p in self.app.stylesheets}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cmd(self, command: str, *extra: str) -> int:
        return patcher.main([command, "--app", str(self.app.root),
                             "--data", str(self.data), "--no-restart", *extra])

    def test_apply_verify_remove_roundtrip(self) -> None:
        self.assertEqual(self.run_cmd("apply"), 0)
        self.assertTrue(patcher.is_wrapper(self.app.ui))
        self.assertEqual(self.run_cmd("verify"), 0)
        self.assertEqual(self.run_cmd("status"), 0)

        # remove restores the exact original bytes
        self.assertEqual(self.run_cmd("remove"), 0)
        self.assertEqual(self.app.ui.read_bytes(), self.original)
        self.assertFalse(self.app.ui_real.exists())
        for sheet in self.app.stylesheets:
            self.assertEqual(sheet.read_bytes(), self.orig_sheets[sheet.name])

    def test_apply_twice_is_a_noop(self) -> None:
        self.assertEqual(self.run_cmd("apply"), 0)
        first = sha(self.app.ui_real.read_bytes())
        self.assertEqual(self.run_cmd("apply"), 0)
        self.assertEqual(sha(self.app.ui_real.read_bytes()), first)

    def test_uninstall_removes_state(self) -> None:
        self.assertEqual(self.run_cmd("apply"), 0)
        self.assertTrue(self.data.exists())
        self.assertEqual(self.run_cmd("uninstall"), 0)
        self.assertFalse(self.data.exists())

    def test_dry_run_changes_nothing(self) -> None:
        before = sha(self.app.ui.read_bytes())
        self.assertEqual(self.run_cmd("apply", "--dry-run"), 0)
        self.assertEqual(sha(self.app.ui.read_bytes()), before)
        self.assertFalse(patcher.is_wrapper(self.app.ui))

    def test_foreign_wrapper_imports_legacy_backup(self) -> None:
        """A hand-rolled wrapper (no marker) must not be mistaken for the binary."""
        import shutil
        legacy = self.root / "legacy" / "cloud-drive-ui.real.orig"
        legacy.parent.mkdir(parents=True)
        shutil.copy2(self.app.ui, legacy)                      # pristine ELF
        patcher.LEGACY_BACKUPS.insert(0, legacy)

        self.app.ui.write_text("#!/bin/bash\nexec real\n")     # foreign wrapper
        self.app.ui_real.write_bytes(patcher.patch_binary(BINARY_BLOB)[0])
        self.assertEqual(self.run_cmd("apply"), 0)

        backup = self.data / "backup" / "bin" / "cloud-drive-ui"
        self.assertTrue(backup.read_bytes().startswith(b"\x7fELF"))
        self.assertTrue(patcher.is_wrapper(self.app.ui))

        self.assertEqual(self.run_cmd("remove"), 0)
        self.assertEqual(self.app.ui.read_bytes(), self.original)

    def test_remove_refuses_non_elf_backup(self) -> None:
        self.assertEqual(self.run_cmd("apply"), 0)
        (self.data / "backup" / "bin" / "cloud-drive-ui").write_text("#!/bin/bash\n")
        self.assertEqual(self.run_cmd("remove"), 2)
        self.assertTrue(patcher.is_wrapper(self.app.ui))       # untouched

    def test_already_patched_install_is_detected(self) -> None:
        # A tree that already carries a wrapper + patched binary (upgrade path)
        build_fake_app(self.root / "SynologyDrive.app", patched=True)
        shutil_copy = __import__("shutil")
        shutil_copy.copy2(self.app.ui, self.app.ui_real)
        self.app.ui.write_text("#!/bin/bash\n" + patcher.WRAPPER_MARKER + "\n")
        self.assertEqual(self.run_cmd("apply"), 0)
        self.assertTrue(patcher.is_wrapper(self.app.ui))


if __name__ == "__main__":
    unittest.main()
