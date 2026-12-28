"""Take the pictures the docs show, of the desktop window over the demo's made-up pull requests.

    uv run --extra desktop python -m tests.demo_pictures [--out docs/pictures] [--light]

It starts the demo server (see tests/demo_server.py) on a spare port, opens the app's own window
over it without drawing it on any screen, saves a picture of each view, and stops. The pictures are
of the app as it is on a dark desktop, which is how the docs show it, or on a light one with
`--light`. Everything it writes besides the pictures is in a temporary folder that it removes.
Nothing of yours is read: not your configuration, your data, or your browser's sign-in. Run it
again after a change to how the app looks.

The GitHub panel is never opened. The demo's pull requests are made up, so GitHub's page for one
of their numbers would be some other pull request's.

The small pictures in docs/pictures/legend, which the quick reference shows, are not of the demo:
each is one marker or button drawn by the app's own template and stylesheet, on a page of its own,
since the demo has no row that is watched, say, or masked.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROW = "parse dates in the importer"            # the demo's row in Your turn, with a conversation to show
GUIDED = "D1"                                  # the demo's pull request that has a guide
SCALE = 2                                      # device pixels to each of the window's, for sharp text
ALONE = (1180, 1400)                           # the window with the list alone, tall enough for every lane
BESIDE = (1600, 960)                           # and with a pull request beside the list
SETTLE = 2500                                  # milliseconds for a page to finish drawing
# The quick reference's small pictures: each file's name, and what draws it. A lane's marker and a picture are the
# macros of those names in templates/_parts.html; "finished" is the mark a merged or closed row has for a marker, and
# "checks" the mark after a row's number, in its colour, as "size" is the one after that.
LEGEND = {
    "your-turn": ("court", "your_turn"), "ready-to-merge": ("court", "ready"), "their-turn": ("court", "their_turn"),
    "blocked": ("court", "blocked"), "not-started": ("court", "not_started"), "stalled": ("court", "stalled"),
    "merged": ("finished", "merged"), "closed": ("finished", "closed"),
    "binoculars": ("icon", "binoculars"), "snooze": ("icon", "snooze"), "pin": ("icon", "pin"),
    "clear": ("icon", "check"), "sync": ("icon", "sync"), "usage": ("icon", "gauge"),
    "mentions": ("icon", "mention"), "history": ("icon", "history"), "names-shown": ("icon", "eye"),
    "names-masked": ("icon", "eye-off"), "expand-all": ("icon", "expand-all"), "collapse-all": ("icon", "collapse-all"),
    "explanations-shown": ("icon", "explained"), "explanations-hidden": ("icon", "terse"),
    "checks-pass": ("checks", "pass"), "checks-fail": ("checks", "fail"), "checks-running": ("checks", "running"),
    "checks-disabled": ("checks", "disabled"), "size-quick": ("size", "quick"), "size-large": ("size", "large"),
}
CELL = (30, 26)                                # the room each of them is given, in the page's pixels
PICTURES = ("list.png", "row.png", "window.png", "guide.png", *(f"legend/{name}.png" for name in LEGEND))

LEGEND_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><link rel="stylesheet" href="/static/app.css">
<style>
  body { margin: 12px; display: flex; flex-wrap: wrap; gap: 12px; }
  .cell { display: inline-flex; align-items: center; justify-content: center; width: %dpx; height: %dpx; color: var(--ink); }
  .cell > * { margin: 0; }
</style></head><body>%s</body></html>
"""

FIND_CELLS = """
JSON.stringify(Object.fromEntries([...document.querySelectorAll('.cell')].map((cell) => {
  const box = cell.getBoundingClientRect();
  return [cell.id, {x: box.x, y: box.y, width: box.width, height: box.height}];
})))
"""

FIND_ROW = """
(() => {
  const row = [...document.querySelectorAll('.row')].find((each) => each.textContent.includes(%r));
  if (!row) return "";
  const box = row.getBoundingClientRect();
  return JSON.stringify({id: row.dataset.id, x: box.x, y: box.y, width: box.width, height: box.height});
})()
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.demo_pictures", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=REPO / "docs" / "pictures", help="where the pictures go")
    parser.add_argument("--light", action="store_true", help="the app as it is on a light desktop, not a dark one")
    args = parser.parse_args(argv)
    home = Path(tempfile.mkdtemp(prefix="review-docket-pictures-"))
    port = spare_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "tests.demo_server", "--port", str(port), "--home", str(home / "demo")],
        cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        wait_for(base)
        args.out.mkdir(parents=True, exist_ok=True)
        return take(base, home, args.out.resolve(), dark=not args.light)
    finally:
        server.terminate()
        server.wait(timeout=10)
        shutil.rmtree(home, ignore_errors=True)


def spare_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(base: str, seconds: float = 30) -> None:
    until = time.monotonic() + seconds
    while True:
        try:
            with urllib.request.urlopen(base, timeout=2):
                return
        except OSError:
            if time.monotonic() > until:
                raise
            time.sleep(0.2)


def take(base: str, home: Path, out: Path, dark: bool = True) -> int:
    # A window drawn to nothing has no desktop to be dark with, and Qt will not be told a scheme there.
    # The pages go by Chromium's own setting for the scheme a page is to prefer, where 0 is dark.
    flags = "--disable-gpu" + (" --blink-settings=preferredColorScheme=0" if dark else "")
    # Before Qt starts: draw to nothing, and keep Qt's own files out of the home directory.
    os.environ.update(
        QT_QPA_PLATFORM="offscreen",
        QTWEBENGINE_CHROMIUM_FLAGS=flags,
        QT_QUICK_BACKEND="software",
        QT_SCALE_FACTOR=str(SCALE),
        XDG_CACHE_HOME=str(home / "cache"),
        XDG_DATA_HOME=str(home / "data"),
        XDG_CONFIG_HOME=str(home / "config"),
    )
    from PySide6.QtCore import QRect, QTimer, QUrl
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    from review_docket import desktop

    app = QApplication.instance() or QApplication(["review-docket"])
    app.setApplicationName(desktop.APP_NAME)
    if dark:
        app.setPalette(dark_palette())    # and the window goes by its colors, where Qt names no scheme
    window = desktop.DocketWindow(base, home / "window")
    window.remember = False               # a layout made for the pictures is nobody's to keep
    window.resize(*ALONE)
    window.show()
    legend = QWebEngineView()             # a page of its own for the quick reference's small pictures
    taken: list[str] = []
    started = False

    def save(picture, name: str) -> None:
        picture.save(str(out / name))
        taken.append(name)

    def list_alone() -> None:
        save(window.grab(), "list.png")
        window.list.page().runJavaScript(FIND_ROW % ROW, one_row)

    def one_row(answer) -> None:
        found = json.loads(answer) if answer else None
        if not found:
            print(f"No row with {ROW!r} in the demo.", file=sys.stderr)
            return app.exit(1)
        whole = window.list.grab()
        # The page's own pixels to the picture's: the list's zoom, then the screen's.
        ratio = window.list.zoomFactor() * whole.devicePixelRatio()
        across, down = 10, 3           # room round the row, short of the lane's rule over it
        box = QRect(
            round((found["x"] - across) * ratio), round((found["y"] - down) * ratio),
            round((found["width"] + 2 * across) * ratio), round((found["height"] + 2 * down) * ratio),
        )
        save(whole.copy(box), "row.png")
        window.resize(*BESIDE)
        window._sizes = window.divided(BESIDE[0])
        window.show_row(found["id"], "details")
        QTimer.singleShot(SETTLE, beside)

    def beside() -> None:
        save(window.grab(), "window.png")
        window.show_row(GUIDED, "guide")
        QTimer.singleShot(SETTLE, guide)

    def guide() -> None:
        save(window.grab(), "guide.png")
        window.close()
        legend.resize(640, 240)
        legend.show()
        legend.loadFinished.connect(lambda _ok: QTimer.singleShot(SETTLE, lambda: legend.page().runJavaScript(FIND_CELLS, cells)))
        legend.setHtml(legend_page(), QUrl(base + "/"))

    def cells(answer) -> None:
        whole = legend.grab()
        ratio = whole.devicePixelRatio()
        (out / "legend").mkdir(exist_ok=True)
        for name, box in json.loads(answer or "{}").items():
            crop = QRect(round(box["x"] * ratio), round(box["y"] * ratio), round(box["width"] * ratio), round(box["height"] * ratio))
            save(whole.copy(crop), f"legend/{name}.png")
        legend.close()
        app.quit()

    def loaded(_ok: bool) -> None:
        nonlocal started
        if not started:
            started = True
            QTimer.singleShot(SETTLE, list_alone)

    window.list.loadFinished.connect(loaded)
    QTimer.singleShot(60_000, lambda: app.exit(1))       # something never loaded: stop, and say so by what is missing
    code = app.exec()
    window.release()
    for name in taken:
        print(out / name)
    missing = [name for name in PICTURES if name not in taken]
    if missing:
        print(f"Not taken: {', '.join(missing)}", file=sys.stderr)
    return code or (1 if missing else 0)


def legend_page() -> str:
    """A page with each of the quick reference's small pictures in a cell of its own, drawn by the app's own macros."""
    from jinja2 import Environment, PackageLoader

    parts = Environment(loader=PackageLoader("review_docket"), autoescape=True).get_template("_parts.html").module
    drawn = {
        "court": parts.court,
        "icon": parts.icon,
        "finished": lambda how: f'<span class="finished-mark is-{how}">{parts.icon("pr-" + how)}</span>',
        "size": lambda what: f'<span class="size">{parts.icon("size-" + what)}</span>',
        "checks": lambda what: f'<span class="ci ci-{what}">{parts.icon("check" if what == "pass" else "checks-" + what)}</span>',
    }
    cells = "".join(f'<span class="cell" id="{name}">{drawn[kind](what)}</span>' for name, (kind, what) in LEGEND.items())
    return LEGEND_PAGE % (*CELL, cells)


def dark_palette():
    """The colors Qt's Fusion style gives a window on a dark desktop (qt_fusionPalette, in Qt's source)."""
    from PySide6.QtGui import QColor, QPalette

    words, around, accent = QColor(240, 240, 240), QColor(50, 50, 50), QColor(48, 140, 198)
    dim, faded = around.darker(150), QColor(130, 130, 130)
    palette = QPalette(words, around, around.lighter(150), dim, around.darker(130), words, around.darker(140))
    role, disabled = QPalette.ColorRole, QPalette.ColorGroup.Disabled
    palette.setColor(role.Midlight, around.darker(130).lighter(110))
    palette.setColor(role.Shadow, dim.darker(135))
    for each in (role.Highlight, role.Accent, role.Link):
        palette.setColor(each, accent)
    palette.setColor(role.HighlightedText, words)
    for each in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(disabled, each, faded)
    palette.setColor(disabled, role.Base, around)
    palette.setColor(disabled, role.Highlight, QColor(145, 145, 145))
    return palette


if __name__ == "__main__":
    sys.exit(main())
