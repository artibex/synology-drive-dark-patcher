#!/usr/bin/env python3
"""Synology Drive Dark Mode Patcher.

Patches the Synology Drive Client (Linux, Qt5) to a dark theme – verifiably,
idempotently and reversibly.

Why a patcher and not just a stylesheet
---------------------------------------
The client applies a lot of widget styling *in code* (``setStyleSheet`` calls
with hard coded literals). Those win over any application wide stylesheet, so
the only place to fix them is the binary itself. Everything this tool touches
lives in the user's home directory, so no root privileges are required:

  <app>/bin/cloud-drive-ui.real        QSS literals inside the binary
  <app>/drive.stylesheet               per-widget stylesheet sections
  <app>/component.default.stylesheet   per-widget stylesheet sections
  <app>/bin/cloud-drive-ui             small launcher wrapper (added by us)

Dark mode state is kept in ``$XDG_DATA_HOME/synology-drive-dark`` (backups,
overlay stylesheet, generated assets, manifest).

Usage
-----
    patcher.py apply     # install / re-apply (also after an app update)
    patcher.py verify    # proof: are there light surfaces left?
    patcher.py status    # what is installed, what is patched?
    patcher.py remove    # restore the original files, keep backups
    patcher.py uninstall # remove + delete all state

Exit codes: 0 ok, 1 verification failed, 2 usage/environment error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import string
import struct
import subprocess
import sys
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "1.0.0"
WRAPPER_MARKER = "# managed by synology-drive-dark-patcher"

# --------------------------------------------------------------------------- #
# Palette
# --------------------------------------------------------------------------- #

SURFACE = "#1E1E22"        # main window / dialog background
SURFACE_HI = "#232327"     # cards, popups, alternate rows
SURFACE_SOFT = "#26262B"   # inputs, headers
SURFACE_DEEP = "#2A2A2F"   # buttons, separators
SURFACE_TEAL = "#1E2E30"   # tinted surface (info / selection)
SURFACE_BLUE = "#1E2833"
SURFACE_WARM = "#302C1A"
BORDER = "#3E3E46"
BORDER_HI = "#4A4C50"
TEXT = "#E3E3E7"
TEXT_DIM = "#A8ABB0"

# --------------------------------------------------------------------------- #
# Binary patching
# --------------------------------------------------------------------------- #

# Text colours hard coded in the binary. Kept byte-identical in length.
TEXT_MAP = [
    (b"color : #2E3032", b"color : #E3E3E7"),   # note the space before ':'
    (b"color: #2E3032", b"color: #E3E3E7"),
    (b"color: #7E8082", b"color: #A8ABB0"),
    (b"color: #505A64", b"color: #AEB6C0"),
    (b"color: #78828C", b"color: #AEB6C0"),
    (b"color: #414B55", b"color: #AEB6C0"),     # HTML span, invisible on dark
    (b"color: #6A6C6E", b"color: #A7B0BA"),     # HTML link
    (b"#7E8082", b"#A8ABB0"),                   # bare colour constants
    (b"#2E3032", b"#E3E3E7"),
]

# Bare hex constants that get injected into "background-color: %1" templates.
BARE_MAP = [
    (b"#E8F8F9", b"#1E2E30"),
    (b"#F6F8FA", b"#232327"),
    (b"#ECEEF0", b"#2A2A2F"),
    (b"#FFFCEB", b"#302C1A"),
    (b"#FCF8DC", b"#2E2A1A"),
    (b"#A5E3E9", b"#1E2E30"),
]

SURFACE_PROPS = (
    b"selection-background-color", b"alternate-background-color",
    b"background-color", b"background",
    b"border-color", b"border-top-color", b"border-bottom-color",
    b"border-left-color", b"border-right-color",
    b"border-top", b"border-bottom", b"border-left", b"border-right", b"border",
)
_PROP_ALT = b"|".join(sorted(SURFACE_PROPS, key=len, reverse=True))

SURFACE_RE = re.compile(
    rb"(?:" + _PROP_ALT + rb")\s*:\s*"
    rb"(?:[0-9.]+px\s+(?:solid|dashed|dotted|double)\s+)?"
    rb"(#[0-9A-Fa-f]{6}|rgb\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)|[Ww]hite)"
    rb"(?![0-9A-Za-z])"
)
# Bare word "white" used as an arg() colour – but never "color: white".
BARE_WHITE_RE = re.compile(rb"(?<![\w:-])[Ww]hite(?![\w-])")
# Dark rgba() text colours, e.g. rgba(65, 75, 85, 0.60) on HTML labels.
RGBA_TEXT_RE = re.compile(
    rb"(?<![a-z-])color\s*:\s*(rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\))"
)


def _rgb(tok: str | bytes) -> tuple[int, int, int]:
    if isinstance(tok, bytes):
        tok = tok.decode()
    tok = tok.lstrip("#")
    return tuple(int(tok[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _lum(rgb: tuple[int, int, int]) -> float:
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255


def _sat(rgb: tuple[int, int, int]) -> float:
    return (max(rgb) - min(rgb)) / 255


def is_light_surface(rgb: tuple[int, int, int]) -> bool:
    """Light and desaturated? Accents (teal/blue) are never touched."""
    return _lum(rgb) > 0.62 and _sat(rgb) < 0.36


def dark_counterpart(rgb: tuple[int, int, int], prop: bytes) -> str:
    """Dark replacement that keeps the original colour temperature."""
    if b"border" in prop:
        return BORDER if _lum(rgb) > 0.9 else BORDER_HI
    r, g, b = rgb
    if g > r + 12 and b > r + 12:
        return SURFACE_TEAL
    if b > r + 20:
        return SURFACE_BLUE
    if r > b + 20:
        return SURFACE_WARM
    lum = _lum(rgb)
    if lum > 0.94:
        return SURFACE
    if lum > 0.85:
        return SURFACE_HI
    return SURFACE_DEEP


@dataclass
class Stat:
    applied: int = 0
    skipped: int = 0
    details: dict[str, int] = field(default_factory=dict)

    def add(self, key: str, n: int) -> None:
        if n:
            self.details[key] = self.details.get(key, 0) + n
            self.applied += n


def _fit(tok_new: bytes, raw: bytes) -> bytes | None:
    """Pad to the original length; never return something longer."""
    if len(tok_new) > len(raw):
        return None
    return tok_new.ljust(len(raw), b" ")


def patch_binary(data: bytes) -> tuple[bytes, Stat]:
    """Rewrite light surfaces / dark text in the app's QSS literals."""
    stat = Stat()

    for old, new in TEXT_MAP:
        n = data.count(old)
        if n:
            data = data.replace(old, new)
            stat.add("text colours", n)

    def bare_white(m: re.Match[bytes]) -> bytes:
        head = data[max(0, m.start() - 24):m.start()]
        if re.search(rb"(?<![a-z-])color\s*:\s*$", head):
            return m.group(0)                 # text on accent surfaces stays white
        stat.add("bare 'white'", 1)
        return b"#222 "                        # same byte length as "white"

    data = BARE_WHITE_RE.sub(bare_white, data)

    for old, new in BARE_MAP:
        for variant in {old, old.lower(), old.upper()}:
            n = data.count(variant)
            if n:
                data = data.replace(variant, new)
                stat.add("bare constants", n)

    def rgba_text(m: re.Match[bytes]) -> bytes:
        whole, alpha = m.group(1), m.group(5).decode()
        head = m.group(0)[: m.start(1) - m.start(0)]
        if max(int(m.group(i)) for i in (2, 3, 4)) > 120:
            return m.group(0)
        light = (227, 227, 231) if float(alpha) >= 0.55 else (174, 182, 192)
        cand = ("rgba(%d,%d,%d,%s)" % (light + (alpha,))).encode()
        if len(cand) > len(whole):
            return m.group(0)
        stat.add("rgba text", 1)
        return head + cand.ljust(len(whole))

    data = RGBA_TEXT_RE.sub(rgba_text, data)

    def surface(m: re.Match[bytes]) -> bytes:
        tok, raw = m.group(0), m.group(1)
        head = m.group(0)[: m.start(1) - m.start(0)]
        prop = head.strip()
        if raw.lower() == b"white":
            new_tok = _fit(b"#222", raw)
        elif raw.startswith(b"rgb"):
            rgb = tuple(int(x) for x in re.findall(rb"\d+", raw))
            if not is_light_surface(rgb):      # type: ignore[arg-type]
                return tok
            new_tok = _fit(("rgb(%d, %d, %d)" % _rgb(dark_counterpart(rgb, prop))).encode(), raw)  # type: ignore[arg-type]
        else:
            rgb = _rgb(raw)
            if not is_light_surface(rgb):
                return tok
            new_tok = _fit(dark_counterpart(rgb, prop).encode(), raw)
        if new_tok is None:
            stat.skipped += 1
            return tok
        stat.add("surface literals", 1)
        return head + new_tok

    data = SURFACE_RE.sub(surface, data)
    return data, stat


def find_light_surfaces(data: bytes) -> list[str]:
    """Report light surfaces that are still present (used by `verify`)."""
    found: list[str] = []
    for m in SURFACE_RE.finditer(data):
        raw = m.group(1)
        if raw.lower() == b"white":
            found.append(m.group(0)[:60].decode("utf-8", "replace"))
            continue
        if raw.startswith(b"rgb"):
            rgb = tuple(int(x) for x in re.findall(rb"\d+", raw))
        else:
            rgb = _rgb(raw)
        if is_light_surface(rgb):              # type: ignore[arg-type]
            found.append(m.group(0)[:60].decode("utf-8", "replace"))
    return found


# --------------------------------------------------------------------------- #
# Stylesheet patching
# --------------------------------------------------------------------------- #

CMAP = {
    "#FFFFFF": SURFACE, "#F6F8FA": SURFACE_HI, "#F5FAFF": "#22262B", "#F0F5FA": "#232830",
    "#F0F4F8": "#23272C", "#ECEEF0": SURFACE_DEEP, "#EAECEE": "#2B2B30", "#E6EBF0": "#2C2C31",
    "#E2E4E6": "#2E2E33", "#EBF0F5": "#262A30", "#E8F8F9": SURFACE_TEAL,
    "#E6F5FF": SURFACE_BLUE, "#FFF0F0": "#33201F", "#FFFCEB": SURFACE_WARM,
    "#FCF8DC": "#2E2A1A", "#D8DADC": BORDER, "#C8D2DC": "#414751", "#C4C6C8": "#454549",
    "#BABCBE": "#4E4E52", "#B4BEC8": "#4A5058", "#B4B6B8": BORDER_HI,
    "#2E3032": TEXT, "#505A64": "#AEB6C0", "#7E8082": TEXT_DIM, "#96A0AA": "#A7B0BA",
    "#8FDCE3": "#2B5B62", "#9DCFF2": "#2B4A63", "#F9B0B6": "#8E4A50", "#FF8C8C": "#9E4F4F",
}
# Light PNG gradients that the app regenerates on every start.
IMG_RULES = [
    ("background-image: url(TMPIMG_LOC/tmp_tab2.png);", "background-color: #26262B;"),
    ("background-image: url(TMPIMG_LOC/tmp_tab.png);", "background-color: #2E2E33;"),
    ("background-image: url(TMPIMG_LOC/tmp_bg_tray_footer.png);", "background-color: #202024;"),
    ("background: url(TMPIMG_LOC/tmp_bg_dashed.png) bottom repeat-x;",
     "background: #1E1E22; border-bottom: 1px dashed #4A4A52;"),
]
PROP_RE = re.compile(
    r"(?P<prop>(?:selection-background-color|alternate-background-color|background-color"
    r"|background|border[a-z-]*|color|selection-color)\s*:\s*)"
    r"(?P<val>[^;{}]+)"
)


def patch_stylesheet(text: str) -> tuple[str, Stat]:
    """Property aware: light *surfaces* go dark, light *text* stays light."""
    stat = Stat()

    def repl(m: re.Match[str]) -> str:
        prop, val = m.group("prop"), m.group("val")
        key = prop.split(":")[0].strip().lower()
        if key in ("color", "selection-color"):
            # only known dark literals are brightened, never a light text colour
            for old, new in (("#2E3032", TEXT), ("#7E8082", TEXT_DIM),
                             ("#505A64", "#AEB6C0"), ("#78828C", "#AEB6C0"),
                             ("#414B55", "#AEB6C0"), ("#6A6C6E", "#A7B0BA")):
                if old in val:
                    stat.add("text colours", val.count(old))
                    val = val.replace(old, new)
            return prop + val

        def sub_hex(mm: re.Match[str]) -> str:
            up = mm.group(0).upper()
            if up in CMAP:
                stat.add("surface colours", 1)
                return CMAP[up]
            rgb = _rgb(up)
            if is_light_surface(rgb):
                stat.add("surface colours", 1)
                return dark_counterpart(rgb, key.encode())
            return mm.group(0)

        val = re.sub(r"#[0-9a-fA-F]{6}", sub_hex, val)
        if re.search(r"\b[Ww]hite\b", val):
            stat.add("named white", 1)
            val = re.sub(r"\b[Ww]hite\b", SURFACE, val)
        if re.search(r"rgb\(\s*2[0-5]\d\s*,\s*2[0-5]\d\s*,\s*2[0-5]\d\s*\)", val):
            stat.add("rgb() surfaces", 1)
            val = re.sub(r"rgb\(\s*2[0-5]\d\s*,\s*2[0-5]\d\s*,\s*2[0-5]\d\s*\)",
                         "rgb(30, 30, 34)", val)
        return prop + val

    text = PROP_RE.sub(repl, text)

    for old, new in (("#2E3032", TEXT), ("#7E8082", TEXT_DIM),
                     ("#505A64", "#AEB6C0"), ("#78828C", "#AEB6C0"),
                     ("#414B55", "#AEB6C0"), ("#6A6C6E", "#A7B0BA")):
        n = text.count(old)
        if n:
            stat.add("text colours", n)
            text = text.replace(old, new)

    for old, new in IMG_RULES:
        if old in text:
            stat.add("tmp images", 1)
            text = text.replace(old, new)
    before = text
    text = re.sub(r"url\(TMPIMG_LOC/[^)]*\)", "none", text)
    if text != before:
        stat.add("tmp images", 1)
    return text, stat


def stylesheet_light_surfaces(text: str) -> list[str]:
    found = []
    for m in PROP_RE.finditer(text):
        key = m.group("prop").split(":")[0].strip().lower()
        if key in ("color", "selection-color"):
            continue
        val = m.group("val")
        for hx in re.findall(r"#[0-9a-fA-F]{6}", val):
            if is_light_surface(_rgb(hx)):
                found.append(f"{key}: {hx}")
        if re.search(r"\b[Ww]hite\b", val):
            found.append(f"{key}: white")
        if re.search(r"rgb\(\s*2[0-5]\d\s*,\s*2[0-5]\d\s*,\s*2[0-5]\d\s*\)", val):
            found.append(f"{key}: rgb(light)")
    return found


# --------------------------------------------------------------------------- #
# Generated assets
# --------------------------------------------------------------------------- #

def _png_rgba(width: int, height: int, rows: list[bytes]) -> bytes:
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def checkmark_png(size: int = 16, thickness: float = 2.1) -> bytes:
    """White check mark with transparency – no external image assets needed."""
    pts = [(3.4, 8.5), (6.7, 11.7), (12.6, 4.4)]
    ss = 4                                   # supersampling grid
    rows: list[bytes] = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            hits = 0
            for sy in range(ss):
                for sx in range(ss):
                    px, py = x + (sx + 0.5) / ss, y + (sy + 0.5) / ss
                    if any(_dist_seg(px, py, a, b) <= thickness / 2 for a, b in zip(pts, pts[1:])):
                        hits += 1
            alpha = int(255 * hits / (ss * ss))
            row += bytes((255, 255, 255, alpha))
        rows.append(bytes(row))
    return _png_rgba(size, size, rows)


def _dist_seg(px: float, py: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    cx, cy = ax + t * dx, ay + t * dy
    return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5


QWIDGET_RULES = string.Template("""\
/* Widgets the app does not style itself (dialogs, folder picker, checkboxes,
   scrollbars, menus). Anything the app *does* style is fixed in the binary. */
QWidget, QDialog, QMainWindow, QFrame, QStackedWidget, QScrollArea,
QListView, QListWidget, QTreeView, QTreeWidget, QTableView, QTableWidget, QColumnView {
    background-color: $surface;
    color: $text;
}
QLabel { color: $text; background: transparent; }
QDialog QLabel, QDialog QCheckBox, QDialog QRadioButton { color: $text; }

QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit {
    background-color: $soft; color: $text; border: 1px solid $border;
    selection-background-color: $accent; selection-color: #101014;
    placeholder-text-color: #7A7D82;
}
QComboBox QAbstractItemView {
    background-color: $hi; color: $text;
    selection-background-color: $sel; selection-color: $text;
    border: 1px solid $border;
}

QPushButton {
    background-color: $deep; color: $text; border: 1px solid $border;
    border-radius: 3px; padding: 4px 12px;
}
QPushButton:hover { background-color: #34343A; border-color: $border_hi; }
QPushButton:pressed { background-color: $surface; }
QPushButton:default { background-color: $accent; border-color: $accent_dark; color: #101014; }
QPushButton:disabled { color: #6A6C6E; border-color: $border; }

QCheckBox, QRadioButton { color: $text; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator {
    width: 14px; height: 14px;
    background-color: $soft;
    border: 1px solid $border_hi;
    border-radius: 3px;
}
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked {
    background-color: $accent; border-color: $accent_dark;
    image: url($check_png);
}
QRadioButton::indicator:checked { background-color: $accent; border-color: $accent_dark; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {
    background-color: $hi; border-color: $border;
}

QListView, QListWidget, QTreeView, QTreeWidget, QTableView, QTableWidget {
    alternate-background-color: $hi;
    selection-background-color: $sel;
    selection-color: $text;
    outline: 0px;
}
QTreeView::item:selected, QTreeWidget::item:selected,
QListView::item:selected, QListWidget::item:selected,
QTableView::item:selected, QTableWidget::item:selected {
    background-color: $sel;
    color: $text;
}
QTreeView::item:hover, QTreeWidget::item:hover,
QListView::item:hover, QListWidget::item:hover {
    background-color: $hi;
}
QTreeView::branch, QTreeView::branch:selected { background: transparent; }

QScrollBar:vertical { background: $surface; width: 10px; margin: 0px; border: none; }
QScrollBar:horizontal { background: $surface; height: 10px; margin: 0px; border: none; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: $border; border-radius: 4px; min-height: 24px; min-width: 24px;
}
QScrollBar::handle:hover { background: $border_hi; }
QScrollBar::handle:pressed { background: #5A5C62; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QAbstractScrollArea::corner { background: $surface; }

QMenu { background-color: $hi; color: $text; border: 1px solid $border; }
QMenu::item:selected { background-color: $sel; color: $text; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QHeaderView::section { background-color: $soft; color: $text; border: 0; }
QToolTip { background-color: $deep; color: $text; border: 1px solid $border; }
""")

ACCENT = {                     # accent ramp used by the overlay stylesheet
    "accent": "#1EB9C7",
    "accent_dark": "#09A0AD",
}


def render_qss(state: "State", accent: str | None = None) -> str:
    vals = dict(
        surface=SURFACE, hi=SURFACE_HI, soft=SURFACE_SOFT, deep=SURFACE_DEEP,
        border=BORDER, border_hi=BORDER_HI, text=TEXT, sel="#1E3A3D",
        check_png=state.check_png.as_posix(), **ACCENT,
    )
    if accent:
        vals["accent"] = accent
        vals["accent_dark"] = accent
    return QWIDGET_RULES.safe_substitute(**vals)


# --------------------------------------------------------------------------- #
# Paths / state
# --------------------------------------------------------------------------- #

APP_MARKERS = ("bin/cloud-drive-ui", "drive.stylesheet", "component.default.stylesheet")

# Where earlier hand-rolled versions of this patch kept their pristine binary.
LEGACY_BACKUPS = [
    Path.home() / ".SynologyDrive" / "darkmode-backup" / "cloud-drive-ui.real.orig",
    Path.home() / ".SynologyDrive" / "SynologyDrive.app" / "bin" / "cloud-drive-ui.real.orig",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass
class AppPaths:
    root: Path

    @property
    def bin_dir(self) -> Path:
        return self.root / "bin"

    @property
    def ui(self) -> Path:
        return self.bin_dir / "cloud-drive-ui"

    @property
    def ui_real(self) -> Path:
        return self.bin_dir / "cloud-drive-ui.real"

    @property
    def stylesheets(self) -> list[Path]:
        return [self.root / "drive.stylesheet", self.root / "component.default.stylesheet"]

    def version(self) -> str:
        info = self.root / "INFO"
        if not info.exists():
            return "?"
        text = info.read_text(errors="replace")
        nums = {k: v for k, v in re.findall(r"(\w+_version)\s*=\s*(\d+)", text)}
        if not nums:
            return "?"
        return (f"{nums.get('major_version', '?')}.{nums.get('minor_version', '?')}"
                f".{nums.get('mini_version', '?')} (build {nums.get('build_version', '?')})")

    def valid(self) -> bool:
        return all((self.root / m).exists() for m in APP_MARKERS)


def discover_app(explicit: str | None = None) -> AppPaths | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    if os.environ.get("SYNOLOGY_DRIVE_APP"):
        candidates.append(Path(os.environ["SYNOLOGY_DRIVE_APP"]).expanduser())
    candidates += [
        Path.home() / ".SynologyDrive" / "SynologyDrive.app",
        Path("/opt/Synology/SynologyDrive"),
    ]
    for cand in candidates:
        app = AppPaths(cand)
        if app.valid():
            return app
    return None


@dataclass
class State:
    base: Path

    @property
    def backup(self) -> Path:
        return self.base / "backup"

    @property
    def qss(self) -> Path:
        return self.base / "dark.qss"

    @property
    def check_png(self) -> Path:
        return self.base / "check.png"

    @property
    def manifest(self) -> Path:
        return self.base / "manifest.json"

    def ensure(self) -> None:
        self.backup.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict:
        try:
            return json.loads(self.manifest.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def save(self, data: dict) -> None:
        self.ensure()
        tmp = self.manifest.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        tmp.replace(self.manifest)


def default_state() -> State:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return State(Path(base) / "synology-drive-dark")


# --------------------------------------------------------------------------- #
# Process handling
# --------------------------------------------------------------------------- #

def ui_pids() -> list[int]:
    pids = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text().strip()
        except OSError:
            continue
        if comm.startswith("cloud-drive-ui"):
            pids.append(int(entry.name))
    return pids


def stop_app(quiet: bool = False) -> bool:
    pids = ui_pids()
    if not pids:
        return False
    if shutil.which("synology-drive"):
        subprocess.run(["synology-drive", "stop"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    for _ in range(40):
        if not ui_pids():
            break
        time.sleep(0.25)
    for pid in ui_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        time.sleep(0.1)
    if not quiet:
        print("  • Synology Drive Client gestoppt (Binary war gesperrt)")
    return True


def start_app(quiet: bool = False) -> bool:
    if not shutil.which("synology-drive"):
        return False
    subprocess.Popen(["synology-drive", "start"], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    if not quiet:
        print("  • Synology Drive Client neu gestartet (läuft im Tray)")
    return True


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def wrapper_script(app: AppPaths, state: State) -> str:
    return f"""#!/bin/bash
{WRAPPER_MARKER} – remove with `make remove`
# Re-applies the dark theme on every start (self healing after app updates)
# and passes the Qt overlay stylesheet. `exec -a` keeps WM_CLASS stable.
APP_DIR="{app.root}"
QSS="{state.qss}"
REAL="$APP_DIR/bin/cloud-drive-ui.real"

if [ -x "$REAL" ] && command -v python3 >/dev/null 2>&1; then
  python3 "{Path(__file__).resolve()}" apply --quiet --no-restart >/dev/null 2>&1 || true
fi

if [ -f "$QSS" ]; then
  exec -a cloud-drive-ui "$REAL" -stylesheet "$QSS" "$@"
fi
exec -a cloud-drive-ui "$REAL" "$@"
"""


def is_elf(path: Path) -> bool:
    """True for the real Qt binary, False for any script that wraps it."""
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


def is_wrapper(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return False
    return head.startswith(b"#!") and WRAPPER_MARKER.encode() in head


def backup_once(state: State, src: Path, app: AppPaths, slot: str | None = None) -> Path:
    slot = slot or src.relative_to(app.root).as_posix()
    dest = state.backup / slot
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    return dest


def write_atomic(path: Path, data: bytes, mode: int | None = None) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    if mode is not None:
        os.chmod(tmp, mode)
    tmp.replace(path)


def cmd_apply(args) -> int:
    app = discover_app(args.app)
    state = default_state() if not args.data else State(Path(args.data).expanduser())
    if app is None:
        print("✗ Synology Drive Client nicht gefunden.")
        print("  Erwartet: ~/.SynologyDrive/SynologyDrive.app (AUR-Paket 'synology-drive').")
        print("  Alternativ: --app /pfad/zu/SynologyDrive.app oder SYNOLOGY_DRIVE_APP setzen.")
        return 2

    print(f"Synology Drive Dark Mode Patcher {VERSION}")
    print(f"  App     {app.root}  (Version {app.version()})")
    print(f"  State   {state.base}")
    if args.dry_run:
        print("  Modus   dry-run (nichts wird geschrieben)")

    running = bool(ui_pids())
    if running and not args.dry_run and not args.no_restart:
        stop_app()

    if not args.dry_run:
        state.ensure()
    manifest = state.load()
    manifest.setdefault("files", {})
    manifest.update({"patcher": VERSION, "app_dir": str(app.root),
                     "app_version": app.version(), "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})

    # 1) launcher wrapper + pristine binary ---------------------------------- #
    if not app.ui_real.exists():
        # app is unpatched: keep the original binary as .real
        if not args.dry_run:
            shutil.copy2(app.ui, app.ui_real)
        print("  • Binärkopie angelegt: bin/cloud-drive-ui.real")

    pristine_slot = "bin/cloud-drive-ui"
    pristine = state.backup / pristine_slot
    if not pristine.exists() and not args.dry_run:
        if is_elf(app.ui):
            # fresh install: the launcher *is* the original binary
            backup_once(state, app.ui, app, pristine_slot)
            manifest["files"][pristine_slot] = {"orig_sha256": sha256(pristine)}
        elif app.ui_real.exists() and not is_elf(app.ui_real):
            print("  ⚠ bin/cloud-drive-ui.real ist kein ELF – Patch wird übersprungen")
        else:
            # already patched (e.g. by an earlier hand-made patch): import its
            # pristine copy so that `make remove` can still restore it
            candidates = ([Path(args.pristine).expanduser()] if args.pristine else []) \
                + LEGACY_BACKUPS
            for cand in candidates:
                if cand.exists() and cand.read_bytes()[:4] == b"\x7fELF":
                    pristine.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(cand, pristine)
                    manifest["files"][pristine_slot] = {
                        "note": f"imported from {cand}", "orig_sha256": sha256(pristine)}
                    print(f"  • Original-Binary übernommen: {cand}")
                    break
            if not pristine.exists():
                print("  ⚠ Kein Original-Binary gefunden – `make remove` kann die App"
                      " danach nicht zurücksetzen (App-Update bringt das Original zurück)")

    if not args.dry_run:
        mode = 0o755
        write_atomic(app.ui, wrapper_script(app, state).encode(), mode)
        print("  • Launcher-Wrapper installiert: bin/cloud-drive-ui")

    # 2) binary literals ----------------------------------------------------- #
    source = app.ui_real if app.ui_real.exists() else app.ui
    original = source.read_bytes()
    patched, stat = patch_binary(original)
    if patched != original:
        if not args.dry_run:
            if len(patched) != len(original):
                print("✗ interner Fehler: Patchlänge verändert – abgebrochen")
                return 1
            write_atomic(app.ui_real, patched, 0o755)
        print(f"  • Binary: {stat.applied} Literale gepatcht"
              + (f", {stat.skipped} übersprungen" if stat.skipped else ""))
        for key, n in sorted(stat.details.items()):
            print(f"      {key:<18} {n}")
    else:
        print("  • Binary: bereits gepatcht")
    manifest["files"]["bin/cloud-drive-ui.real"] = {
        "orig_sha256": sha256(state.backup / pristine_slot) if (state.backup / pristine_slot).exists() else "",
        "patched_sha256": hashlib.sha256(patched).hexdigest(),
    }

    # 3) stylesheets --------------------------------------------------------- #
    for sheet in app.stylesheets:
        if not args.dry_run:
            backup_once(state, sheet, app)
        text = sheet.read_text(errors="replace")
        new, sstat = patch_stylesheet(text)
        if new != text:
            if not args.dry_run:
                sheet.write_text(new)
            print(f"  • {sheet.name}: {sstat.applied} Stellen angepasst")
        else:
            print(f"  • {sheet.name}: bereits dunkel")
        slot = state.backup / sheet.relative_to(app.root).as_posix()
        manifest["files"][sheet.relative_to(app.root).as_posix()] = {
            "orig_sha256": sha256(slot) if slot.exists() else ""}

    # 4) overlay stylesheet + assets ---------------------------------------- #
    if not args.dry_run:
        write_atomic(state.check_png, checkmark_png())
        write_atomic(state.qss, render_qss(state, args.accent).encode())
        print(f"  • Overlay: {state.qss}")
        state.save(manifest)

    # 5) verify -------------------------------------------------------------- #
    leftovers = find_light_surfaces(patched)
    sheet_left = {s.name: stylesheet_light_surfaces(s.read_text(errors="replace"))
                  for s in app.stylesheets}
    total = len(leftovers) + sum(len(v) for v in sheet_left.values())
    print()
    if total:
        print(f"⚠ {total} helle Fläche(n) übrig – siehe `make verify`")
    else:
        print("✓ Keine hellen Flächen mehr (Binary + Stylesheets)")

    if running and not args.dry_run and not args.no_restart:
        start_app()
    return 0


def cmd_verify(args) -> int:
    app = discover_app(args.app)
    if app is None:
        print("✗ App nicht gefunden (--app angeben)")
        return 2
    print(f"Verifikation – {app.root} (Version {app.version()})")
    ok = True

    if not app.ui_real.exists():
        print("✗ bin/cloud-drive-ui.real fehlt – Dark Mode ist nicht installiert")
        return 1
    print(f"{'✓' if is_wrapper(app.ui) else '✗'} Launcher-Wrapper aktiv")
    ok &= is_wrapper(app.ui)

    leftovers = find_light_surfaces(app.ui_real.read_bytes())
    print(f"{'✓' if not leftovers else '✗'} Binary: {len(leftovers)} helle Fläche(n)")
    for item in leftovers[:10]:
        print(f"      {item}")
    ok &= not leftovers

    for sheet in app.stylesheets:
        bad = stylesheet_light_surfaces(sheet.read_text(errors="replace"))
        print(f"{'✓' if not bad else '✗'} {sheet.name}: {len(bad)} helle Fläche(n)")
        for item in bad[:10]:
            print(f"      {item}")
        ok &= not bad

    state = default_state() if not args.data else State(Path(args.data).expanduser())
    print(f"{'✓' if state.qss.exists() else '✗'} Overlay {state.qss}")
    ok &= state.qss.exists()
    return 0 if ok else 1


def cmd_status(args) -> int:
    app = discover_app(args.app)
    state = default_state() if not args.data else State(Path(args.data).expanduser())
    print(f"Synology Drive Dark Mode Patcher {VERSION}")
    if app is None:
        print("✗ App nicht gefunden")
        return 2
    manifest = state.load()
    print(f"  App        {app.root}")
    print(f"  Version    {app.version()}")
    print(f"  State      {state.base}")
    launcher = ("installiert (dieses Tool)" if is_wrapper(app.ui)
                else "fremder Wrapper" if not is_elf(app.ui)
                else "Original-Binary (ungepatcht)")
    print(f"  Launcher   {launcher}")
    print(f"  Binary     {app.ui_real.stat().st_size if app.ui_real.exists() else 0} B"
          f" ({'gepatcht' if manifest.get('files', {}).get('bin/cloud-drive-ui.real') else 'unbekannt'})")
    print(f"  Overlay    {'vorhanden' if state.qss.exists() else 'fehlt'}")
    print(f"  Backups    {len(list(state.backup.glob('**/*'))) if state.backup.exists() else 0} Datei(en)")
    if manifest.get("app_version") and manifest["app_version"] != app.version():
        print(f"  ⚠ App wurde aktualisiert ({manifest['app_version']} → {app.version()}):"
              " `make apply` erneut ausführen")
    print(f"  Prozess    {'läuft' if ui_pids() else 'läuft nicht'}")
    return 0


def cmd_remove(args) -> int:
    app = discover_app(args.app)
    state = default_state() if not args.data else State(Path(args.data).expanduser())
    if app is None:
        print("✗ App nicht gefunden")
        return 2
    pristine = state.backup / "bin/cloud-drive-ui"
    if pristine.exists() and not is_elf(pristine):
        print(f"✗ Backup {pristine} ist kein ELF – Restore abgebrochen")
        return 2
    if not pristine.exists():
        print("✗ Kein Backup gefunden – nichts zu entfernen.")
        print("  (Falls die App aktualisiert wurde, ist ein Restore nicht möglich;"
              " das Original kommt mit dem nächsten App-Update zurück.)")
        return 2

    running = bool(ui_pids())
    if running and not args.dry_run and not args.no_restart:
        stop_app()

    if not args.dry_run:
        if is_wrapper(app.ui):
            app.ui.unlink()
        shutil.copy2(pristine, app.ui)
        os.chmod(app.ui, 0o755)
        if app.ui_real.exists():
            app.ui_real.unlink()
        for sheet in app.stylesheets:
            backup = state.backup / sheet.relative_to(app.root).as_posix()
            if backup.exists():
                shutil.copy2(backup, sheet)
        if state.qss.exists():
            state.qss.unlink()
        print("  • Original-Binary und Stylesheets wiederhergestellt")
        print("  • Wrapper und Overlay entfernt (Backups bleiben in"
              f" {state.backup})")
    else:
        print("  (dry-run) würde Original-Binary + Stylesheets zurückschreiben")

    if running and not args.dry_run and not args.no_restart:
        start_app()
    return 0


def cmd_uninstall(args) -> int:
    rc = cmd_remove(args)
    if rc != 0:
        return rc
    state = default_state() if not args.data else State(Path(args.data).expanduser())
    if not args.dry_run and state.base.exists():
        shutil.rmtree(state.base)
        print(f"  • State-Verzeichnis gelöscht: {state.base}")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--app", help="Pfad zu SynologyDrive.app")
    common.add_argument("--data", help="State-Verzeichnis (Default: XDG_DATA_HOME)")
    common.add_argument("--dry-run", action="store_true", help="nur zeigen, nichts schreiben")
    common.add_argument("--no-restart", action="store_true", help="App nicht stoppen/starten")
    common.add_argument("--quiet", action="store_true", help="weniger Ausgabe")
    common.add_argument("--accent", help="Akzentfarbe für das Overlay (z. B. #13ACBA)")
    common.add_argument("--pristine", help="Pfad zu einem ungepatchten Original-Binary")

    parser = argparse.ArgumentParser(
        prog="patcher.py", description="Synology Drive Dark Mode Patcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Beispiele:\n  patcher.py apply\n  patcher.py verify\n"
               "  patcher.py remove\n  patcher.py apply --dry-run --app /pfad/App")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("apply", parents=[common], help="Dark Mode anwenden / nach Update erneuern")
    sub.add_parser("verify", parents=[common], help="prüfen, ob noch helle Flächen übrig sind")
    sub.add_parser("status", parents=[common], help="Installationszustand zeigen")
    sub.add_parser("remove", parents=[common], help="Original wiederherstellen (Backups bleiben)")
    sub.add_parser("uninstall", parents=[common], help="Original wiederherstellen + State löschen")
    return parser


COMMANDS = {"apply": cmd_apply, "verify": cmd_verify, "status": cmd_status,
            "remove": cmd_remove, "uninstall": cmd_uninstall}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not hasattr(args, "dry_run"):
        args.dry_run = False
        args.no_restart = False
        args.quiet = False
        args.accent = None
        args.pristine = None
        args.app = None
        args.data = None
    try:
        return COMMANDS[args.command](args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
