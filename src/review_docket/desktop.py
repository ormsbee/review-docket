"""Review Docket as a desktop window: the list on the left, a pull request's panels on the right.

GitHub does not allow its pages inside another page, so a browser tab cannot show
the list and a pull request side by side. A window of our own can. It holds
browser views side by side; GitHub is the whole page of the one on the right, not
a frame inside the list, so GitHub's rule does not come into it.

When the window opens, the list is filtered and grouped as it was when the window last
closed, and the pull request that was beside it then is there again, with the panel that
was in front, if it is still on the list. If not, the list has the window to itself until
a pull request is chosen. Every pull request
you open then has five panels of its own beside the list: its page on GitHub, its
Claude review, its details, a guide to it, and your notes on it. They are tabs, all in one place to begin with, drawn by
the Advanced Docking System (ADS, through PySide6-QtAds): a tab can be dragged out of
its row and dropped beside, above or below another panel, or onto another place as one
of its tabs, and the dividers between the places set their sizes. No panel can be
closed, or pulled out of the window. Each pull request keeps its own arrangement of
them. Each panel's page is a pane that is kept, so going back to a pull request shows
it exactly as you left it: where you were on GitHub, how far you had scrolled, a comment
half written. A panel's pane is only made once you can see it, because a Claude panel's
page starts a terminal. Besides its five, a pull request can have browser tabs of your own,
opened with a place's plus, with Ctrl+T, or by a link asked to open in a new tab; each is a
panel of its own, that can be closed, and comes back with its pull request. The list is
the way to switch between pull requests, and the tabs between one pull request's views. A
button puts the list itself away, to give the panels its room. Beside it, the strip says
where the pull request on show stands, as its row in the list does.

A Claude panel shows a page of this app that draws a Claude session's terminal (see
terminal.py), or, while the review's first pass is still running, what that pass
is doing. The session itself runs on the app's server, so the pane can come and
go without disturbing it. Before a pull request has a review, its Claude panel offers
to start one, or to connect a Claude Code session you already have. A pull request can
have several sessions: the panel's page lists them, to switch to another, and starts or
connects another in dialogs of its own. Each session has one pane, whichever pull
request shows it: one on several pull requests goes with the one on show. A Details
panel shows this app's own page about the pull request, a Guide panel the guide Claude
made to it, or the way to have one made (see guide.py), and a Notes panel the page you
write your own notes on it in (see notes.py). That page saves as you type; before its pane
is closed, or the window, the window has it save anything it has not yet saved, and waits.

When a GitHub panel's page sends GitHub a change to a pull request, such as a review,
a comment or a merge, the window has the server fetch that pull request again a moment
later, and the list and the details show what it is now without waiting for a sync.

The left view only ever shows this app. A page asks for a pull request, or for
anything else of this window, by trying to go to an address under /shell/, which
the window answers itself and never lets the page reach. That needs no plumbing
in the page beyond a link.

The panes are a browser of their own, with their own sign-in to GitHub. Its
cookies are kept under the data directory, which never leaves this machine.

This module needs Qt's web view, which is a large optional extra. Nothing else in
the app imports it.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import re
import sys
import time
import warnings
from dataclasses import dataclass, replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

import PySide6QtAds as ads
from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QEventLoop,
    QObject,
    QPoint,
    QPointF,
    QProcess,
    QRect,
    QRectF,
    QSettings,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
    qCompress,
    qUncompress,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDesktopServices,
    QFontDatabase,
    QIcon,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyle,
    QToolBar,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from . import launcher, spelling
from .bookmarks import NAME_LONGEST, Bookmark, Bookmarks, is_web_page, tidy

APP_NAME = "Review Docket"
# Has a page check the spelling in the box you are typing in again, now that the dictionaries have changed: its words keep
# the underlines they have until they are typed in. Turning the check off and on again for the box does it. What the page
# itself says of the box, if anything, is put back.
CHECK_AGAIN = """(() => {
  let box = document.activeElement;
  while (box?.shadowRoot?.activeElement) box = box.shadowRoot.activeElement;
  if (!box || !(box.isContentEditable || box.matches("textarea, input")) || !box.spellcheck) return;
  const said = box.getAttribute("spellcheck");
  box.spellcheck = false;
  box.spellcheck = true;
  if (said === null) box.removeAttribute("spellcheck");
  else box.setAttribute("spellcheck", said);
})();"""
# How long after the dictionaries change, in milliseconds, the pages check again: once they will have been read, and once
# more in case the computer was busy.
CHECK_AGAIN_AFTER = (300, 1_500)
LIST_SHARE = 0.42          # how much of the window the list takes until the divider is moved
KEEP_OPEN = 20             # how many pull requests keep their panes, unless the configuration says otherwise
KEPT_LAYOUTS = 400         # how many pull requests' layouts, and GitHub pages, are remembered from one run to the next
# The parts of the list's address that say how it is filtered and grouped, in the order the list writes them (see
# views.Filters.params). The window keeps them from one run to the next, and the list opens on them.
LIST_FILTERS = ("group", "role", "state", "repo", "label", "epic", "author", "type", "q", "pinned", "session")
LONGEST_FILTER = 300       # characters: the search box's 200, and room for any name a filter goes by

# The keys of the window's own commands. On Linux they are a browser's, with GNOME's F9 for a sidebar, and Shift with it
# for the panels, the sidebar at the other side. A Mac's are Safari's and Finder's, since there the Option arrows move a
# word at a time and the F keys need fn. In Qt's names Ctrl is the Command key on a Mac and Meta its Control key, so
# Ctrl+W is ⌘W there and Ctrl+Meta+S is ⌃⌘S.
MAC = sys.platform == "darwin"
LINUX_KEYS = {
    "back": ("Alt+Left",),
    "forward": ("Alt+Right",),
    "reload": ("F5", "Ctrl+R"),            # either of the keys a browser reloads with
    "home": ("Alt+Home",),
    "close tab": ("Ctrl+W",),              # a browser's: a tab of your own, as its cross closes it
    "find": ("Ctrl+F",),
    "address": ("Ctrl+L",),
    "bookmark": ("Ctrl+D",),
    "list": ("F9",),
    "close panels": ("Shift+F9",),         # the list's key, for the other side of the window
    "new tab": ("Ctrl+T",),
    "split right": ("Ctrl+\\",),           # VS Code's, for splitting its editor to the right
    "zoom in": ("Ctrl++", "Ctrl+="),
    "zoom out": ("Ctrl+-",),
    "actual size": ("Ctrl+0",),
}
MAC_KEYS = {
    **LINUX_KEYS,
    "back": ("Ctrl+[",),
    "forward": ("Ctrl+]",),
    "reload": ("Ctrl+R",),
    "home": ("Ctrl+Shift+H",),
    "list": ("Ctrl+Meta+S",),
    "close panels": ("Ctrl+Meta+Shift+S",),
    # Only a Mac has these, in its menu bar: see DocketWindow._mac_menus.
    "undo": ("Ctrl+Z",),
    "redo": ("Ctrl+Shift+Z",),
    "cut": ("Ctrl+X",),
    "copy": ("Ctrl+C",),
    "paste": ("Ctrl+V",),
    "select all": ("Ctrl+A",),
    "minimize": ("Ctrl+M",),
    "settings": ("Ctrl+,",),
    "find next": ("Ctrl+G",),
    "find previous": ("Ctrl+Shift+G",),
    "use selection": ("Ctrl+E",),
}
# The Edit menu's commands on a Mac: each one's name there, a box's method for it, and a page's action.
EDITS = {
    "undo": ("Undo", "undo", QWebEnginePage.WebAction.Undo),
    "redo": ("Redo", "redo", QWebEnginePage.WebAction.Redo),
    "cut": ("Cut", "cut", QWebEnginePage.WebAction.Cut),
    "copy": ("Copy", "copy", QWebEnginePage.WebAction.Copy),
    "paste": ("Paste", "paste", QWebEnginePage.WebAction.Paste),
    "select all": ("Select All", "selectAll", QWebEnginePage.WebAction.SelectAll),
}
HELP = "https://github.com/ormsbee/review-docket/blob/main/docs/using.md"
# A Mac's own pictures for buttons this window otherwise draws itself: SF Symbols, which Qt draws there in the desktop's
# colours, as Safari has them. Qt names its standard ones; any other is the symbol's own name.
SYMBOLS = {
    "back": QIcon.ThemeIcon.GoPrevious,
    "forward": QIcon.ThemeIcon.GoNext,
    "reload": QIcon.ThemeIcon.ViewRefresh,
    "home": QIcon.ThemeIcon.GoHome,
    "list": "sidebar.left",
    "panels": "sidebar.right",
    "previous": "chevron.up",
    "next": "chevron.down",
    "closer": "xmark",
    "outside": "arrow.up.forward.app",
    "star": "star",
    "starred": "star.fill",
    "rename": "pencil",
    "remove": "xmark",
}
# The GitHub strip's sizes: the pictures on its buttons, the padding round them, the height of the address inside its
# ring, and how round both are. Chrome's on Linux; on a Mac, Safari's smaller pictures, in a box 28 high.
STRIP_SIZES = {
    "linux": {"icon": 20, "padding": 5, "field": 26, "round": 15},
    "mac": {"icon": 16, "padding": 6, "field": 24, "round": 14},
}
ADDRESS_MARGINS = (6, 4)   # pixels of the strip left clear before the address's pill and after it
# What a page "goes" to when it wants something of this window; see DocketWindow.answer.
SHELL = "/shell/"
ROW_PATH = "/shell/row"            # show a pull request beside the list, with one of its panels in front
TABS_PATH = "/shell/tabs"          # which review a pull request has, and so what its Claude panel shows
CHANGED_PATH = "/shell/changed"    # the page changed something that this app's other pages may be showing
BAR_PATH = "/shell/bar"            # the list's top bar is this tall, in these colours: the strip over the panels matches it
LINK_PATH = "/shell/link"          # a link clicked in a Claude terminal or a guide: to the pull request's GitHub tab, or a tab of your own
BROWSER_PATH = "/shell/browser"    # open a page in your usual browser: an issue or pull request from the list of mentions
SESSION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ARRANGEMENT = re.compile(r"[A-Za-z0-9+/]{1,20000}={0,2}")      # ADS's record of the panels, as base64
SIZES = re.compile(r"<Sizes>[^<]*</Sizes>")                     # the sizes of the places, in that record
OTHER = "(other)"          # the pane for anything that is not one pull request's own
START = "claude-start:"    # a pull request's Claude pane while it has no review: start one, or connect a session
# Has a Notes page save what it has not yet saved, and says whether it did: see notes.js.
FLUSH = "window.reviewDocketFlush ? window.reviewDocketFlush() : true"
# Has a page go again to the part of it that its address names, once you have scrolled away: some lines on GitHub, say. A
# browser does nothing for an address it is at already. So the part is taken off the address first, and put back by going
# there, which GitHub takes as it takes any such link. The page is not loaded again, and what is half written in it stays.
GO_AGAIN = """((address) => {
  if (!location.hash) return;
  history.replaceState(history.state, "", location.pathname + location.search);
  location.replace(address);
})(%s)"""
FLUSH_WAIT = 3_000         # milliseconds: the longest the window waits on Notes pages to save as it closes
STATUS_EVERY = 30_000      # how often, in milliseconds, the strip asks again where the pull request on show stands
# How often, in milliseconds, the window asks whether any Claude session has changed, as the list does: while one is
# at work, and while none is. A change has the strip ask again, for the mark on the Claude tab.
SESSIONS_EVERY = {True: 3_000, False: 15_000}
# The mark before the Claude tab's name, by what the session on the pull request's row is doing, as the row's own
# kinds name it. It takes the row's ration of color: a session at work pulses in the tab's own words' color, and
# only one waiting on you takes the list's iris. One stuck is amber, as a ring; one that failed is red. Any other
# kind, idle or stopped, has no mark.
MARKS = {
    "preparing": "busy", "running": "busy", "working": "busy",
    "ready": "for_you", "asking": "for_you", "done": "for_you",
    "quiet": "stuck",
    "failed": "failed",
}
# The list's own colors for them (app.css: --iris, --amber and --red), light and dark.
MARK_COLORS = {
    "for_you": {"light": "#4338ca", "dark": "#aca7ff"},
    "stuck": {"light": "#8a5a00", "dark": "#e0b458"},
    "failed": {"light": "#b4322a", "dark": "#f0877e"},
}
# The backgrounds of this app's pages that words in their highlight stand on, light and dark: --surface and --paper in
# static/app.css. A Mac's accent stands in for that highlight as far as it reads against them, at this contrast.
PAGE_GROUNDS = {"light": ("#fbfcfd", "#eef1f5"), "dark": ("#222a35", "#1a1f26")}
READABLE = 4.5
MARK_SHARE = 7 / 16        # how wide the mark is, as a share of a tab's icon: 7 pixels of 16, as the list's dot
TAB_PADDING = 14           # pixels of padding before a tab's name; after it, what leaves as much room there
BEHIND = 0.68              # how strong the name of a tab behind another is, against one in front
# How strong a Mac draws a window's title against its title bar, light and dark: in front, and behind another window.
TITLE_STRENGTH = {"light": (0.75, 0.32), "dark": (0.6, 0.28)}
# Safari's tabs, as a Mac's are drawn here (see DocketWindow._safari_tabs): this tall, this far apart, this round.
SAFARI_TAB_HEIGHT = 22
SAFARI_TAB_GAP = 2
SAFARI_ROUNDING = 6
# The pulse of a session at work: as the list's, a fade to a quarter and back in 1.6 seconds, in this many steps.
PULSE_STEPS = 16
PULSE_STEP = 100           # milliseconds
STRIP_LEAST = 24           # the strip is never shorter than this, however far the list is zoomed out
# A pull request a GitHub panel changed is fetched again once its page has sent GitHub nothing more for this many
# milliseconds, for GitHub to have done what it was asked and for one thing you do that sends several to count once.
CHANGES_SETTLE = 4_000
CHANGES_WAIT_AT_MOST = 15_000   # however busy a page keeps, it is fetched no later than this after the first change
REFRESH_TIMEOUT = 120_000       # the server fetches it once a sync under way is done, which can take a while
# A page whose browser process dies is loaded again at once, unless it was loaded again for that less than this many
# milliseconds before: then not until this long after, so that a page that dies as it loads is not loaded over and over.
REVIVE_GAP = 60_000
READS = (b"GET", b"HEAD", b"OPTIONS")        # what a page sends to read, not to change anything
PULL_PAGE = re.compile(r"/([^/]+)/([^/]+)/pull/([0-9]{1,9})(/.*)?")
# Put in the list's page by this window: it tells the window how tall the page's top bar is, in the page's own
# pixels, the colours of the page, its words and the line under the bar, and how big the bar's words are (those
# of the group at its right, where the list's age is smaller), for the strip over the panels to match. It says so once the page has loaded, and again only when
# one of those changes: when the bar wraps onto another line as the list narrows, or the page goes from light to dark.
BAR_WATCH = """(() => {
  const bar = document.querySelector("header.bar");
  if (!bar) return;
  let told = "";
  const tell = () => {
    const page = getComputedStyle(document.body);
    const now = JSON.stringify({
      height: bar.getBoundingClientRect().height,
      background: page.backgroundColor,
      ink: page.color,
      rule: getComputedStyle(bar).borderBottomColor,
      font: parseFloat(getComputedStyle(document.getElementById("sync") || bar).fontSize),
    });
    if (now === told) return;
    told = now;
    location.assign("/shell/bar?" + new URLSearchParams({ said: now }));
  };
  // Not before the page has loaded: a word to the window is a navigation, and would cut short what is still loading.
  const watch = () => {
    new ResizeObserver(tell).observe(bar);
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => requestAnimationFrame(tell));
  };
  if (document.readyState === "complete") watch();
  else addEventListener("load", watch, { once: true });
})();"""
CSS_RGB = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*([\d.]+)\s*)?\)")
# A pull request's panels, in the order of their tabs to begin with, and what each is called. Every pull
# request has all five, as tabs of one place at first, with the first in front. One with no Claude review
# to show has a Claude panel that offers to start one, or to connect a session.
PANELS = {"github": "GitHub", "claude": "Claude", "details": "Details", "guide": "Guide", "notes": "Notes"}
FIRST_PANEL = next(iter(PANELS))
# Besides those, a pull request can have browser tabs of your own, opened with a tab's plus, Ctrl+T, or a link
# asked to open in a new tab. Each is a panel too, of this name, and at most so many to a pull request: each is a
# live page, as GitHub's is. Each can be closed, and comes back with its pull request, on the page it was left on.
EXTRA = "extra-"
MOST_TABS = 8
EXTRAS = tuple(f"{EXTRA}{number}" for number in range(1, MOST_TABS + 1))
TAB_NAME_LONGEST = 28      # characters: a page's own title, as a tab's name, is cut short past this
TAB_TITLE_LONGEST = 100    # characters: the most a name you give a tab of your own may have
# What GitHub calls each page of a pull request, by the part of its address after the number: a tab of your own on
# one of them goes by it.
PULL_PAGES = {"": "Conversation", "files": "Files changed", "changes": "Files changed", "commits": "Commits", "checks": "Checks"}
# Three of the panels went by other names for their first day or so. What a window of those days wrote down still counts.
ONCE_CALLED = {"history": "details", "review": "claude", "tour": "guide"}
# What ADS may do with a panel itself: nothing. It closes none, floats none out of the window, and drags none: this
# window drags them (see PanelDrag), and puts each where it is let go (see drop_zone).
NO_FEATURES = ads.CDockWidget.DockWidgetFeature.NoDockWidgetFeatures
# Where a panel dragged over the others goes: see drop_zone. The middle third of a place, each way, makes it one of
# that place's tabs. Within this much of a diagonal, as a share of the place's width and height, the way the pointer
# has been moving over its last MOVING pixels chooses between the two sides the diagonal divides. A place is along an
# edge of the panels when it is no further from it than TOUCHING pixels: ADS leaves a pixel or so between them.
MIDDLE = 1 / 6
DIAGONAL = 0.08
MOVING = 20
TOUCHING = 4
# Where this window's own additions to ADS's style sheet begin, so that they can be put back after ADS
# loads its own again, as it does when the desktop goes from light to dark.
OWN_STYLE = "\n/* Review Docket */\n"
# Each panel holds its own kind of page, and each kind has a zoom of its own and a colour while it
# is empty. What an empty view shows before its page has drawn anything, by kind and by the desktop's
# light or dark setting. Each is the colour the page itself is about to be (this app's own
# background; GitHub's), so that a page coming in is a change of content and not a flash.
BLANK = {
    "list": {"light": "#eef1f5", "dark": "#1a1f26"},
    "github": {"light": "#ffffff", "dark": "#0d1117"},
    "details": {"light": "#eef1f5", "dark": "#1a1f26"},
    "guide": {"light": "#eef1f5", "dark": "#1a1f26"},
    "notes": {"light": "#eef1f5", "dark": "#1a1f26"},
}
# A terminal is dark or light as the desktop is, or by the app's setting whatever the desktop is.
TERMINAL_BLANK = {"dark": "#12161c", "light": "#fbfcfd"}
TERMINAL_THEMES = ("auto", *TERMINAL_BLANK)
# What each kind of view is called when its zoom changes.
SIDES = {"list": "The list", **PANELS}
# The sizes a browser steps through when you zoom, as fractions of the page's own size.
ZOOM_STEPS = (0.25, 0.33, 0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0)

# Tells a page of this app that it is inside this window, so that it asks for panels here and not for
# a pop-up. The page is also marked for its stylesheet the moment it has a root to mark, which is
# before anything is drawn: what the window does not want shown never flashes up.
IN_DESKTOP = """
window.reviewDocketDesktop = true;
new MutationObserver((changes, watching) => {
  if (!document.documentElement) return;
  document.documentElement.classList.add("in-desktop");
  watching.disconnect();
}).observe(document, { childList: true });
"""

def keys_for(command: str) -> list[QKeySequence]:
    """The keys for one of the window's commands on this computer: see LINUX_KEYS and MAC_KEYS."""
    return [QKeySequence(each) for each in (MAC_KEYS if MAC else LINUX_KEYS)[command]]


def key_names(keys: list[QKeySequence]) -> str:
    """Keys as a tooltip says them: as a Mac draws them (⌘[) on a Mac, and elsewhere as they are written (Alt+Left)."""
    form = QKeySequence.SequenceFormat.NativeText if MAC else QKeySequence.SequenceFormat.PortableText
    return " or ".join(key.toString(form) for key in keys)


def same_site(url: str, base: str) -> bool:
    """Say whether `url` is a page of the app served at `base`."""
    there, here = urlparse(url), urlparse(base)
    return (there.scheme, there.hostname, there.port) == (here.scheme, here.hostname, here.port)


def of_pull_request(url: str, pull: str) -> bool:
    """Say whether `url` is a page of the pull request at `pull` on GitHub: the pull request itself, or a page
    under it, such as its files, its commits, or one comment. The owner and repository go by any case, as on GitHub."""
    there, home = urlparse(url), urlparse(pull)
    on_github = ("github.com", "www.github.com")
    if there.scheme != "https" or there.hostname not in on_github or home.hostname not in on_github or there.port not in (None, 443):
        return False
    path, base = there.path.rstrip("/").lower(), home.path.rstrip("/").lower()
    return bool(base) and (path == base or path.startswith(base + "/"))


def pull_request_at(url: str) -> tuple[str, int] | None:
    """The pull request a page on GitHub is of, as its repository and number: the pull request's own page, or
    one under it, such as its files or its commits. None for any other page."""
    there = urlparse(url)
    if there.scheme != "https" or there.hostname not in ("github.com", "www.github.com") or there.port not in (None, 443):
        return None
    found = PULL_PAGE.fullmatch(there.path)
    return (f"{found[1]}/{found[2]}", int(found[3])) if found else None


def may_show(url: str, base: str) -> bool:
    """Say whether a page may ask for `url` in a pane: GitHub itself, or a page of this app."""
    there = urlparse(url)
    return (there.scheme == "https" and there.hostname == "github.com") or same_site(url, base)


def to_reopen(url: str, base: str) -> bool:
    """Say whether a GitHub panel left on `url` should open on it again once its pane is gone: any web page but one
    of this app's, such as the one that sends the pane on to its pull request, which is passed through on the way.
    Not an address with a name and password in it either, which an address typed in the strip may not have. The same
    pages are the ones that can be bookmarked.
    """
    return is_web_page(url) and not same_site(url, base)


def typed_address(text: str) -> str | None:
    """The page that an address typed into the GitHub panel's strip asks for, or None if it asks for none.

    A web address goes as it is. One typed without its scheme, as github.com/openedx is, is taken for a
    secure one, as a browser takes it. Nothing but a web page is gone to: not a script, a file on this
    machine, or an address with a name and password in it. Words with spaces between them are not an
    address, and there is no search engine to hand them to.
    """
    text = text.strip()
    if not text:
        return None
    url = QUrl(text if "://" in text else "https://" + text, QUrl.ParsingMode.StrictMode)
    if not url.isValid() or url.scheme() not in ("http", "https") or not url.host() or url.userInfo():
        return None
    return url.toString()


def tab_name(url: str, pull: str = "", title: str = "") -> str:
    """What a browser tab of your own is called, by the page it is on: short, and telling one tab from another.

    `pull` is where its pull request is on GitHub, and `title` the page's own title. A page of that pull request goes
    by GitHub's own name for it: Conversation, Files changed, Commits, Checks, or one commit. Another pull request or
    issue goes by its number, with its repository's name when that is not the pull request's own. A file or a folder
    goes by its name, a commit by the start of its hash, and a repository by its name. Any other page of GitHub's goes
    by the first part of its title, the most particular; a page of any other site, by the site. The page's whole
    title is the tab's tooltip.
    """
    there = urlparse(url)
    host = (there.hostname or "").lower()
    if there.scheme not in ("http", "https") or not host:
        return "New tab"
    if host not in ("github.com", "www.github.com"):
        return host.removeprefix("www.")
    parts = [part for part in there.path.split("/") if part]
    own = [part.lower() for part in urlparse(pull).path.split("/") if part] if pull_request_at(pull) else []
    same_repository = len(parts) >= 2 and [part.lower() for part in parts[:2]] == own[:2]
    if len(parts) >= 4 and parts[2] in ("pull", "issues") and parts[3].isdigit():
        number = parts[3]
        if parts[2] == "pull" and same_repository and own[2:4] == ["pull", number]:
            rest = parts[4:]
            if len(rest) >= 2 and rest[0] == "commits":
                return f"Commit {rest[1][:7]}"
            return PULL_PAGES.get(rest[0] if rest else "", "Conversation")
        kind = "PR" if parts[2] == "pull" else "Issue"
        return f"{kind} #{number}" if same_repository else f"{parts[1]}#{number}"
    if len(parts) >= 4 and parts[2] == "commit":
        return f"Commit {parts[3][:7]}"
    if len(parts) >= 4 and parts[2] in ("blob", "tree"):
        return parts[-1] if len(parts) > 4 else parts[1]
    if len(parts) == 2:
        return parts[1]
    words = title.split(" · ")[0].strip() or (parts[-1] if parts else "GitHub")
    return words if len(words) <= TAB_NAME_LONGEST else words[: TAB_NAME_LONGEST - 1].rstrip() + "…"


def _luminance(colour: QColor) -> float:
    """How light a colour is to the eye, as WCAG measures it: 0 for black, 1 for white."""
    def channel(value: float) -> float:
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(colour.redF()) + 0.7152 * channel(colour.greenF()) + 0.0722 * channel(colour.blueF())


def _contrast(one: QColor, other: QColor) -> float:
    """How plainly one colour reads against another, as WCAG measures it: from 1 to 21, and 4.5 for words to read."""
    lighter, darker = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def title_bar_double_click() -> str:
    """What a double click on a window's title bar does on this Mac, as System Settings, Desktop & Dock keeps it: "Minimize",
    "None", or anything else, or nothing yet chosen, for zooming the window."""
    kept = QSettings(str(Path.home() / "Library/Preferences/.GlobalPreferences.plist"), QSettings.Format.NativeFormat)
    return str(kept.value("AppleActionOnDoubleClick") or "")


def accent_highlights(accent: QColor) -> dict[str, str]:
    """A Mac's accent colour as the highlight of this app's pages, and of the Claude tab's mark, in place of their indigo.

    For each of light and dark, it is the accent made darker or lighter, keeping its hue, just as far as words in it
    need to read against the pages' backgrounds (see PAGE_GROUNDS), as plainly as WCAG asks; the accent itself where they
    already do. With it, under "accent", the accent as it is, which the pages tint their highlighted rows with.
    """
    accent = QColor(accent.name())          # in plain sRGB, as the pages have it: a Mac may give it in a wider space
    found = {"accent": accent.name()}
    for scheme, grounds in PAGE_GROUNDS.items():
        colour = QColor(accent)
        for _ in range(60):
            if min(_contrast(colour, QColor(ground)) for ground in grounds) >= READABLE:
                break
            colour = colour.darker(106) if scheme == "light" else colour.lighter(106)
        found[scheme] = colour.name()
    return found


def accent_sheet(highlights: dict[str, str]) -> QWebEngineScript:
    """The script that gives one of this app's pages a Mac's accent colour (see accent_highlights) for its highlight.

    It adds a style sheet of its own as the page begins, before anything is drawn, laid over the page's
    own: the same colours, `--iris` and `--iris-wash`, for light and for dark. What marks Your turn is a colour of its
    own there, `--your-turn`, which this leaves alone: a lane is the same colour on every machine.
    """
    light, dark, accent = highlights["light"], highlights["dark"], highlights["accent"]
    css = (
        f":root {{ --iris: {light}; --iris-wash: color-mix(in srgb, {accent} 12%, var(--surface)); }}"
        f" @media (prefers-color-scheme: dark) {{ :root {{ --iris: {dark}; --iris-wash: color-mix(in srgb, {accent} 25%, var(--surface)); }} }}"
    )
    script = QWebEngineScript()
    script.setName("review-docket-accent")
    script.setSourceCode(
        "(() => { const sheet = new CSSStyleSheet();"
        f" sheet.replaceSync({json.dumps(css)});"
        " document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]; })();"
    )
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    return script


def in_desktop_flag() -> QWebEngineScript:
    """The script that tells one of this app's pages it is inside this window."""
    flag = QWebEngineScript()
    flag.setName("review-docket-desktop")
    flag.setSourceCode(IN_DESKTOP)
    flag.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    flag.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    return flag


def bar_watch() -> QWebEngineScript:
    """The script that has the list's page say how tall its top bar is, and its colours. See BAR_WATCH."""
    watch = QWebEngineScript()
    watch.setName("review-docket-bar")
    watch.setSourceCode(BAR_WATCH)
    watch.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    watch.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    return watch


class ListPage(QWebEnginePage):
    """The list. It stays on this app; everything else it is asked to show goes beside it."""

    def __init__(self, profile: QWebEngineProfile, window: DocketWindow, parent=None) -> None:
        super().__init__(profile, parent)
        self._window = window

    def createWindow(self, _kind):  # noqa: N802 (Qt's naming)
        # The page asked for a new window or tab without saying which pull request it is for.
        return self._window.open_other().page()

    def acceptNavigationRequest(self, url, _kind, is_main_frame):  # noqa: N802
        if not is_main_frame or url.scheme() not in ("http", "https"):
            return True
        address = url.toString()
        if not same_site(address, self._window.base):
            self._window.show_other(address)
            return False
        if url.path().startswith(SHELL):
            # Not a page: the list asking this window for something. Answer it here and stay where we are.
            self._window.answer(address)
            return False
        return True


class ChangeHeard(QWebEngineUrlRequestInterceptor):
    """Hears a page send GitHub a change: a review, a comment, a merge, a label, anything but a read.

    `heard` is given the address of the page that sent it, which says the pull request it was made to. What the
    change is, and whether GitHub took it, are not looked into: fetching the pull request again says. Nor is where
    it was sent, which GitHub changes as it rebuilds its pages.

    Qt shows a page's interceptor only the requests that the profile's own interceptor, if it has one, left
    untouched: one that calls block() at all, even to let a request through, keeps it from the page's. So the
    window gives its profile none.
    """

    def __init__(self, heard, parent=None) -> None:
        super().__init__(parent)
        self._heard = heard

    def interceptRequest(self, info):  # noqa: N802 (Qt's naming)
        if bytes(info.requestMethod().data()).upper() in READS:
            return
        sent_to = info.requestUrl()
        if sent_to.scheme() == "https" and sent_to.host() == "github.com":
            # The page's address as it is now, even just after the page changed it itself: the pane's own
            # address catches up with that a moment later.
            self._heard(info.firstPartyUrl().toString())


class Pane(QWebEngineView):
    """A pane's view. Its right-click menu is Qt's own, corrections for a misspelled word and all, with what `more` adds
    to it: see DocketWindow.add_to_menu."""

    def __init__(self, more) -> None:
        super().__init__()
        self._more = more

    def menu(self):
        """The menu for what was just clicked."""
        made = self.createStandardContextMenu()
        self._more(self, made)
        return made

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        made = self.menu()
        made.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        made.popup(event.globalPos())


class GitHubPage(QWebEnginePage):
    """A browser pane: a pull request's GitHub panel, a tab of your own, or the pane for odds and ends.

    Each change its page sends GitHub is passed to `heard`, with the address of the page that sent it. A link that
    asks for a new browser tab or window is given one by `opens`, called with what it asked for: a tab of your own,
    whose page it returns. With none to give, the link opens here instead.
    """

    def __init__(self, profile: QWebEngineProfile, parent=None, heard=None, opens=None) -> None:
        super().__init__(profile, parent)
        self._opens = opens
        if heard is not None:
            self._changes = ChangeHeard(heard, self)      # the page's own, and gone with it
            self.setUrlRequestInterceptor(self._changes)

    def createWindow(self, kind):  # noqa: N802
        made = self._opens(kind) if self._opens is not None else None
        return made.page() if made is not None else self


class AppPage(QWebEnginePage):
    """A page of this app in a pane beside the list: a pull request's details, or a Claude session's terminal.

    It is not a browser. It stays on the page it was made for, and anything else it
    is pointed at is shown where that belongs.
    """

    def __init__(self, profile: QWebEngineProfile, window: DocketWindow, key: str, home: str, parent=None) -> None:
        super().__init__(profile, parent)
        self._window = window
        self._key = key
        self._home = home          # the path of the page it was made for

    def createWindow(self, _kind):  # noqa: N802
        # A link that asks for a new tab. It opens in the pane for odds and ends. (A link Claude printed asks the
        # window where it goes instead: its pull request's GitHub panel, or a tab of your own. See DocketWindow.follow_link.)
        return self._window.open_other().page()

    def acceptNavigationRequest(self, url, _kind, is_main_frame):  # noqa: N802
        if not is_main_frame or url.scheme() not in ("http", "https"):
            return True
        address = url.toString()
        window, key = self._window, self._key
        if not same_site(address, window.base):
            window.show_other(address)
            return False
        if url.path().startswith(SHELL):
            # The page asking this window for something. It is done once this request has been
            # answered, because one of the things a page can ask for destroys the page that asks.
            QTimer.singleShot(0, lambda: window.answer(address, key))
            return False
        return url.path() == self._home        # itself again, as when it reloads


class Elided(QLabel):
    """A line of words that fits the room it is given: cut short with an ellipsis, not pushing what is beside it away.

    It asks for room for the whole of it, and makes do with less, down to none. The whole of it
    is there for the pointer while it is cut short.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._whole = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt's naming)
        self._whole = text
        self.updateGeometry()               # it asks for room for the whole of it
        self._fit()

    def text(self) -> str:
        return self._whole

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.fontMetrics().horizontalAdvance(self._whole) + 4, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.updateGeometry()               # it asks for room for the whole of it at its new size
            self._fit()

    def _fit(self) -> None:
        shown = self.fontMetrics().elidedText(self._whole, Qt.TextElideMode.ElideRight, max(self.width(), 0))
        if super().text() != shown:
            super().setText(shown)          # which can lay the strip out again, and fit this anew, before it returns
        self.setToolTip(self._whole if super().text() != self._whole else "")


class AddressBox(QLineEdit):
    """The GitHub panel's address: where its page is, to read and to copy, and a place to type another to go to.

    It works as Chrome's does. A click into it picks out the whole address, ready to be typed over; a
    click once the keyboard is there puts the cursor where you click, and a drag picks out what it
    passes over. Enter goes to what you typed, and Escape puts the page's own address back. While you
    type, the page's comings and goings do not overwrite what you typed; leave the box without pressing
    Enter and the page's own address comes back.

    At its end is a star for the page you are on, filled in once it is bookmarked: it opens the box that names the
    bookmark (see BookmarkBox). It goes while you type, since what is typed is not yet a page.
    """

    stepped = Signal(int)                  # the down arrow, as 1, or the up arrow, as -1: the box has only one line
    put_back = Signal()                    # what was typed has given way to the page's own address

    def __init__(self, go, parent=None) -> None:
        super().__init__(parent)
        self._page_address = ""            # where the page is, as the box last heard
        self._pick_all = False             # set by a click that brought the keyboard here: see mouseReleaseEvent
        self.returnPressed.connect(go)
        self._marked: bool | None = None   # whether the page is bookmarked; None for no page that could be
        self._stars: dict[bool, QIcon] = {}
        self.star = QToolButton(self)
        self.star.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.star.setCursor(Qt.CursorShape.ArrowCursor)       # not the text cursor of the box around it
        self.star.hide()
        self.textChanged.connect(lambda _text: self._show_star())

    def restyle(self, words: QColor, stars: dict[bool, QIcon]) -> None:
        """Draw the star, a circle showing behind it under the pointer, as behind the strip's buttons."""
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        side = STRIP_SIZES["mac" if MAC else "linux"]["field"] - 2
        self._stars = stars
        self.star.setFixedSize(side, side)
        self.star.setIconSize(QSize(side - 6, side - 6))
        self.star.setStyleSheet(
            f"QToolButton {{ border: 0; border-radius: {side // 2}px; padding: 0; margin: 0; background: transparent; }}"
            f"QToolButton:hover {{ background: rgba({tint}, 0.09); }}"
            f"QToolButton:pressed {{ background: rgba({tint}, 0.16); }}"
        )
        self._show_star()

    def mark(self, marked: bool | None) -> None:
        """Have the star say whether the page is bookmarked. None for no page, or one that cannot be: there is no star."""
        self._marked = marked
        self._show_star()

    def _show_star(self) -> None:
        shown = self._marked is not None and not self.isModified()
        if shown:
            self.star.setIcon(self._stars.get(self._marked, QIcon()))
            words = "Rename or remove this page's bookmark" if self._marked else "Bookmark this page"
            self.star.setToolTip(f"{words} ({key_names(keys_for('bookmark'))})")
            self.star.setAccessibleName(words)
        if self.star.isHidden() == shown:
            self.star.setVisible(shown)
            self.setTextMargins(0, 0, self.star.width() - 4 if shown else 0, 0)     # the address stops short of it

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        super().resizeEvent(event)
        side = self.star.width()
        self.star.move(self.width() - ADDRESS_MARGINS[1] - 3 - side, (self.height() - side) // 2)

    def show_address(self, address: str) -> None:
        """Have the box say where the page is, unless you are typing another address there."""
        self._page_address = address
        if self.hasFocus() and (self.isModified() or self.text() == address):
            return              # you are typing there, or it says so already: what is picked out stays picked out
        whole = self.hasFocus() and self.selectedText() == self.text()      # all of it picked out, to type over
        self._put_back()
        if whole:
            self.selectAll()    # and so is the new one: a new tab's, say, still on its way to its page

    def _put_back(self) -> None:
        self.setText(self._shown())            # which also has it count as not typed in
        self.setCursorPosition(0)              # show the start of a long address, not its tail
        self.setToolTip(self._page_address)
        self.put_back.emit()

    def _shown(self) -> str:
        """The address as the box says it: on a Mac while you are not in it, as Safari does, without https://."""
        if MAC and not self.hasFocus() and self._page_address.startswith("https://"):
            return self._page_address.removeprefix("https://")
        return self._page_address

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        if MAC and self.text() != self._page_address and not self.isModified():
            self.setText(self._page_address)   # the whole of it, to edit and to copy: see _shown
        super().focusInEvent(event)            # which picks it all out for the Tab key, or a key such as Ctrl+L
        self._pick_all = event.reason() == Qt.FocusReason.MouseFocusReason

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        # The click that brought the keyboard here has put the cursor where it was. Unless it dragged
        # over some of the address, it picks out the whole of it.
        if self._pick_all and not self.hasSelectedText():
            self.selectAll()
        self._pick_all = False

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        # Not for the box's own menu, or a while in another window: what you typed is still wanted then.
        if event.reason() not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            self._put_back()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self._put_back()
            self.selectAll()
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.stepped.emit(1 if event.key() == Qt.Key.Key_Down else -1)
            return
        super().keyPressEvent(event)


class FindBar(QFrame):
    """The GitHub panel's find, as Chrome's is: a box at the top right of its page, opened with Ctrl+F.

    What you type is looked for as you type it. Every place it is on the page is marked, the one you
    are at more strongly, and the box says which of them that is and how many there are. Enter goes
    on to the next and Shift+Enter back to the one before, as its arrows do. Case does not count, as
    in Chrome. Escape or its cross closes the box, takes the marks off the page, and gives the
    keyboard back to the page.

    It finds in one pane, the one in front when it opened: another pane coming in front of that one
    closes it (see Browser._pane_changed). It floats over the page, rather than taking
    a line of its own, so that the page does not jump down as it opens.
    """

    WIDTH = 380            # as wide as Chrome's, in a panel with the room for it
    MARGIN = 20            # from the right of the page, clear of its scroll bar

    def __init__(self, over: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self._over = over                                # what it floats over: the GitHub panel's stack of panes
        self.view: QWebEngineView | None = None          # the pane it finds in while it is open
        self.setObjectName("find")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 3, 4, 3)
        row.setSpacing(0)
        self.field = QLineEdit()
        self.field.setFrame(False)
        self.field.setPlaceholderText("Find in page")
        self.field.setAccessibleName("Find in the GitHub panel's page")
        self.field.setMinimumWidth(60)
        self.field.textChanged.connect(lambda _text: self.find())
        self.field.installEventFilter(self)              # for Enter, Shift+Enter and Escape
        row.addWidget(self.field, 1)
        self.count = QLabel()
        self.count.setAccessibleName("Which match this is, of how many")
        row.addWidget(self.count)
        rule = QFrame()
        rule.setObjectName("rule")
        rule.setFixedSize(1, 20)
        row.addSpacing(6)
        row.addWidget(rule)
        row.addSpacing(4)
        self.previous = self._button("Previous match (Shift+Enter)", lambda: self.find(backward=True))
        self.next = self._button("Next match (Enter)", self.find)
        self.closer = self._button("Close (Escape)", self.close_find)
        for button in (self.previous, self.next, self.closer):
            row.addWidget(button)
        self._show_count(0, 0)
        over.installEventFilter(self)                    # to keep to its top right as it moves and changes size
        self.hide()

    def _button(self, tip: str, run) -> QToolButton:
        button = QToolButton()
        button.setToolTip(tip)
        button.setAccessibleName(tip.split(" (")[0])
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)    # the keyboard stays in the box while they are clicked
        button.setIconSize(QSize(16, 16))
        button.clicked.connect(lambda _checked=False: run())
        return button

    def restyle(self, words: QColor) -> None:
        """Draw the box in the window's colors, its buttons as the strip's are. Done again when the desktop goes from light to dark."""
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        self.setStyleSheet(
            "#find { background: palette(window); border: 1px solid palette(mid); border-radius: 8px; }"
            "#find QLineEdit { background: transparent; border: 0; padding: 4px 0; }"
            f"#find QLabel {{ color: rgba({tint}, 0.6); padding: 0 2px 0 8px; }}"
            "#find #rule { background: palette(mid); }"
            "#find QToolButton { border: 0; border-radius: 13px; padding: 5px; background: transparent; }"
            f"#find QToolButton:hover:enabled {{ background: rgba({tint}, 0.09); }}"
            f"#find QToolButton:pressed:enabled {{ background: rgba({tint}, 0.16); }}"
        )
        for name, icon in _symbols(_finding(words)).items():
            getattr(self, name).setIcon(icon)

    def open_on(self, view: QWebEngineView) -> None:
        """Open the box on a pane, or come back to it there. The keyboard comes to it, with what was typed before picked out."""
        if self.view is not view:
            self._let_go()
            self.view = view
            view.page().findTextFinished.connect(self._found)
            view.loadStarted.connect(self._new_page)
            if self.field.text():
                self.find()                              # what was typed before, marked on this page
        self._place()
        self.show()
        self.raise_()
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.field.selectAll()

    def close_find(self) -> None:
        """Close the box and take its marks off the page. The keyboard, if it was in the box, goes back to the page."""
        focused = QApplication.focusWidget()
        if focused is not None and self.isAncestorOf(focused):
            # Before the box is hidden: Qt would pass the keyboard on as the Tab key does, into some page's first box.
            if self.view is not None and isValid(self.view):
                self.view.setFocus()
            else:
                focused.clearFocus()
        self._let_go()
        self.hide()

    def find(self, backward: bool = False) -> None:
        """Look for what is typed in the pane: from the top for words just typed, and to the next or the one before for the same words again."""
        view = self.view
        if view is None or not isValid(view):
            return
        text = self.field.text()
        if not text:
            view.page().findText("")                     # nothing to look for: the marks go
            self._show_count(0, 0)
        elif backward:
            view.page().findText(text, QWebEnginePage.FindFlag.FindBackward)
        else:
            view.page().findText(text)

    def _found(self, result) -> None:
        self._show_count(result.activeMatch(), result.numberOfMatches())

    def _show_count(self, at: int, of: int) -> None:
        self.count.setText(f"{at}/{of}" if self.field.text() else "")
        for button in (self.previous, self.next):
            button.setEnabled(of > 0)

    def _new_page(self) -> None:
        # The page goes, and its marks with it. Enter, or an arrow, looks again on the new one.
        self.count.clear()
        for button in (self.previous, self.next):
            button.setEnabled(bool(self.field.text()))

    def _let_go(self) -> None:
        """Stop finding in the pane, and take the marks off it."""
        view, self.view = self.view, None
        self.count.clear()
        if view is not None and isValid(view):
            view.page().findTextFinished.disconnect(self._found)
            view.loadStarted.disconnect(self._new_page)
            view.page().findText("")

    def _place(self) -> None:
        """Keep to the top right of the page, as wide as Chrome's where there is the room for it, and narrower where there is not."""
        room = self._over.geometry()                     # in the panel's terms, as the box is
        width = max(min(self.WIDTH, room.width() - 2 * self.MARGIN), self.minimumSizeHint().width())
        height = self.sizeHint().height()
        self.setGeometry(room.right() + 1 - self.MARGIN - width, room.top() + 6, width, height)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's naming)
        kind = event.type()
        if watched is self._over and kind in (QEvent.Type.Resize, QEvent.Type.Move):
            if not self.isHidden():
                self._place()
        elif watched is self.field and kind == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.find(backward=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                return True
            if event.key() == Qt.Key.Key_Escape:
                self.close_find()
                return True
        return False


class BookmarkBox(QFrame):
    """Where you name a bookmark: a box under the star at the end of a browser panel's address, over its page.

    For a page with no bookmark it adds one, by the name it is offered or another you type; for one that has a
    bookmark, it changes the name, or removes the bookmark. Enter is its last button, and Escape its Cancel. Going
    anywhere else, or the page moving on, closes it with nothing changed. It floats, as the find box does.
    """

    WIDTH = 330
    MARGIN = 8             # from the edges of the page, in a panel too narrow for the whole of it

    def __init__(self, bookmarks: Bookmarks, address: AddressBox, over: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self._bookmarks = bookmarks
        self._address = address                          # the strip's, whose star it is under
        self._over = over
        self._back_to: QWidget | None = None             # the pane the keyboard goes back to
        self.page = ""                                   # the address of the page it names while it is open
        self.setObjectName("bookmark")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 14, 16, 14)
        column.setSpacing(0)
        self.heading = QLabel()
        self.heading.setObjectName("heading")
        column.addWidget(self.heading)
        column.addSpacing(10)
        label = QLabel("Name")
        column.addWidget(label)
        column.addSpacing(4)
        self.field = QLineEdit()
        self.field.setMaxLength(NAME_LONGEST)
        self.field.setAccessibleName("Name of this bookmark")
        self.field.returnPressed.connect(self.keep)
        label.setBuddy(self.field)
        column.addWidget(self.field)
        column.addSpacing(8)
        self.where = Elided()
        self.where.setObjectName("where")
        column.addWidget(self.where)
        column.addSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.remover = self._button("Remove", self._remove)
        self.canceler = self._button("Cancel", self.close_box)
        self.keeper = self._button("Add", self.keep)
        self.keeper.setObjectName("keep")
        row.addWidget(self.remover)
        row.addStretch(1)
        row.addWidget(self.canceler)
        row.addWidget(self.keeper)
        column.addLayout(row)
        over.installEventFilter(self)                    # to stay under the star as the panel changes size
        self.hide()

    def _button(self, text: str, run) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(True)                      # Enter presses the one the keyboard is on
        button.clicked.connect(lambda _checked=False: run())
        return button

    def restyle(self, words: QColor, highlight: str) -> None:
        """Draw the box in the window's colors. Done again when the desktop goes from light to dark."""
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        self.setStyleSheet(
            "#bookmark { background: palette(window); border: 1px solid palette(mid); border-radius: 8px; }"
            "#bookmark #heading { font-weight: 700; }"
            f"#bookmark #where {{ color: rgba({tint}, 0.7); }}"
            f"#bookmark QLineEdit {{ border: 1px solid rgba({tint}, 0.3); border-radius: 5px; padding: 5px 8px; background: palette(base); }}"
            f"#bookmark QLineEdit:focus {{ border-color: {highlight}; }}"
            f"#bookmark QPushButton {{ border: 1px solid transparent; border-radius: 5px; padding: 5px 13px; background: rgba({tint}, 0.1); }}"
            f"#bookmark QPushButton:hover {{ background: rgba({tint}, 0.16); }}"
            f"#bookmark QPushButton:pressed {{ background: rgba({tint}, 0.24); }}"
            f"#bookmark QPushButton:focus {{ border-color: {highlight}; }}"
            f"#bookmark #keep {{ background: {highlight}; color: palette(highlighted-text); font-weight: 600; }}"
            "#bookmark #keep:focus { border-color: palette(window-text); }"
        )

    def open_on(self, page: str, offered: str, back_to: QWidget) -> None:
        """Open the box for the page at `page`, the keyboard in its name, all of it picked out to type another over it.

        `offered` is the name for a page that has no bookmark yet. A name left empty is the one the box opened with,
        which it then says faintly. The keyboard goes back to `back_to` once it closes.
        """
        kept = self._bookmarks.at(page)
        name = tidy(kept.name if kept is not None else offered)
        self.page, self._back_to = page, back_to
        self.heading.setText("Bookmark" if kept is not None else "Bookmark this page")
        self.field.setText(name)
        self.field.setPlaceholderText(name)
        self.where.setText(page.split("://", 1)[-1].rstrip("/"))
        self.where.setToolTip(page)
        self.remover.setVisible(kept is not None)
        self.keeper.setText("Save" if kept is not None else "Add")
        self.place()
        self.show()
        self.raise_()
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.field.selectAll()

    def keep(self) -> None:
        page, name = self.page, tidy(self.field.text()) or self.field.placeholderText()
        self.close_box()
        self._bookmarks.put(page, name)

    def _remove(self) -> None:
        page = self.page
        self.close_box()
        self._bookmarks.remove(page)

    def close_box(self) -> None:
        """Close the box with nothing changed. The keyboard, if it was in the box, goes back to the page."""
        focused = QApplication.focusWidget()
        self.page = ""                                   # closed from here on: see focus_moved
        if focused is not None and self.isAncestorOf(focused):
            # Before the box is hidden, as for the find box: see FindBar.close_find.
            if self._back_to is not None and isValid(self._back_to):
                self._back_to.setFocus()
            else:
                focused.clearFocus()
        self.hide()

    def focus_moved(self, now: QWidget | None) -> None:
        """The keyboard has gone to `now`: outside the box, it closes. None is another window's, for a while."""
        if self.page and now is not None and not self.isAncestorOf(now):
            self.close_box()

    def place(self) -> None:
        """Keep under the star, its right edge at the address's, as wide as it likes to be where there is the room for it."""
        room = self._over.geometry()                     # in the panel's terms, as the box is
        edge = self._address.mapTo(self.parentWidget(), QPoint(self._address.width() - ADDRESS_MARGINS[1], 0)).x()
        width = max(min(self.WIDTH, room.width() - 2 * self.MARGIN), self.minimumSizeHint().width())
        left = max(min(edge, room.right() + 1 - self.MARGIN) - width, room.left() + self.MARGIN)
        self.setGeometry(left, room.top() + 4, width, self.sizeHint().height())

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        if event.key() == Qt.Key.Key_Escape:
            self.close_box()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._over and event.type() in (QEvent.Type.Resize, QEvent.Type.Move) and not self.isHidden():
            self.place()
        return False


class BookmarkRow(QPushButton):
    """A bookmark to choose: its name, then where it goes. In a blank tab's list it has two buttons of its own at its end,
    to rename it and to remove it, there while the pointer or the keyboard is on the row."""

    def __init__(self, bookmark: Bookmark, run, *, star: bool = False, rename=None, remove=None) -> None:
        super().__init__()
        self.bookmark = bookmark
        self.setAccessibleName(f"{bookmark.name}, {bookmark.address}")
        self.setToolTip(bookmark.address)
        self.clicked.connect(lambda _checked=False: run(bookmark))
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 4, 6, 4)
        row.setSpacing(12)
        self.star = QLabel() if star else None
        if self.star is not None:
            row.addWidget(self.star)
        self.name = QLabel(bookmark.name)
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.name.setObjectName("name")
        row.addWidget(self.name)
        self.where = Elided()
        self.where.setObjectName("where")
        self.where.setText(bookmark.address.split("://", 1)[-1].rstrip("/"))
        row.addWidget(self.where, 1)
        for words in (self.star, self.name, self.where):
            if words is not None:
                words.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)      # the row is what is chosen
        self.tools: list[QToolButton] = []
        beside = QHBoxLayout()
        beside.setSpacing(2)
        row.addLayout(beside)
        for what, tip, does in (("rename", "Rename", rename), ("remove", "Remove", remove)):
            if does is None:
                continue
            tool = QToolButton()
            tool.setObjectName(what)
            tool.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            tool.setCursor(Qt.CursorShape.ArrowCursor)
            tool.setIconSize(QSize(16, 16))
            tool.setToolTip(tip)
            tool.setAccessibleName(f"{tip} {bookmark.name}")
            tool.clicked.connect(lambda _checked=False, does=does: does(self))
            tool.installEventFilter(self)
            room = tool.sizePolicy()
            room.setRetainSizeWhenHidden(True)           # so that nothing on the row moves as they come and go
            tool.setSizePolicy(room)
            tool.hide()
            beside.addWidget(tool)
            self.tools.append(tool)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's naming)
        return self.layout().sizeHint()                  # a button's own is for its words, and it has none

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.layout().minimumSize()

    def show_tools(self) -> None:
        """Show the row's buttons while the pointer is on it, or the keyboard, or while the keyboard is on one of them."""
        focused = QApplication.focusWidget()
        wanted = self.underMouse() or focused is self or focused in self.tools
        for tool in self.tools:
            tool.setVisible(wanted)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.show_tools()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.show_tools()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.show_tools()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.show_tools()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            event.ignore()                               # the list's, to go from row to row
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.show_tools()
        return False


class BookmarkMatches(QFrame):
    """The bookmarks that what you are typing in an address may mean, by name, in a list just under it.

    The first is picked, for Enter to go to, and the arrows pick another; but not while what is typed looks like an
    address itself, which Enter then goes to unless you pick one. The keyboard stays in the address throughout.
    """

    def __init__(self, address: AddressBox, over: QWidget, parent: QWidget, go) -> None:
        super().__init__(parent)
        self._address = address
        self._over = over
        self._go = go
        self._star = QPixmap()
        self.rows: list[BookmarkRow] = []
        self.at = -1                                     # which of the rows is picked; -1 for none
        self.setObjectName("matches")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(5, 5, 5, 5)
        self._column.setSpacing(0)
        over.installEventFilter(self)
        self.hide()

    def restyle(self, words: QColor, star: QIcon) -> None:
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        self._star = star.pixmap(QSize(16, 16), self.devicePixelRatioF())
        self.setStyleSheet(
            "#matches { background: palette(window); border: 1px solid palette(mid); border-radius: 8px; }"
            "#matches QPushButton { border: 0; border-radius: 5px; min-height: 26px; background: transparent; }"
            f"#matches QPushButton:hover {{ background: rgba({tint}, 0.09); }}"
            f'#matches QPushButton[picked="true"] {{ background: rgba({tint}, 0.16); }}'
            "#matches #name { font-weight: 600; }"
            f"#matches #where {{ color: rgba({tint}, 0.7); }}"
        )
        for row in self.rows:
            row.star.setPixmap(self._star)

    def offer(self, found: list[Bookmark], typed: str) -> None:
        """List these for what is typed; with none, the list goes."""
        for row in self.rows:
            self._column.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []
        for bookmark in found:
            row = BookmarkRow(bookmark, self._go, star=True)
            row.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            row.star.setPixmap(self._star)
            self._column.addWidget(row)
            row.show()                                   # now, not a moment later as the layout would: a hidden one has no height
            self.rows.append(row)
        self._pick(-1 if not found or any(mark in typed for mark in ".:/") else 0)
        if found:
            self._place()
            self.show()
            self.raise_()
        else:
            self.hide()

    def picked(self) -> Bookmark | None:
        """The one Enter goes to, or None for the address as it is typed."""
        return self.rows[self.at].bookmark if not self.isHidden() and 0 <= self.at < len(self.rows) else None

    def step(self, by: int) -> None:
        """Pick the next one down or up, going round by way of none: what is typed, as it is."""
        self._pick((self.at + 1 + by) % (len(self.rows) + 1) - 1)

    def _pick(self, at: int) -> None:
        self.at = at
        for index, row in enumerate(self.rows):
            row.setProperty("picked", "true" if index == at else "false")
            row.style().unpolish(row)
            row.style().polish(row)

    def _place(self) -> None:
        """Keep under the address, as wide as it is."""
        before, after = ADDRESS_MARGINS
        left = self._address.mapTo(self.parentWidget(), QPoint(before, 0)).x()
        self.setGeometry(left, self._over.geometry().top() + 1, self._address.width() - before - after, self.sizeHint().height())

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's naming)
        if watched is self._over and event.type() in (QEvent.Type.Resize, QEvent.Type.Move) and not self.isHidden():
            self._place()
        return False


class BookmarkList(QScrollArea):
    """Your bookmarks, over the page of a new tab you opened, for as long as it is blank: choose one to go there.

    Each can be renamed in its place, as a tab can, or removed. Down in the empty address comes to the first, the up
    and down arrows go from one to the next, and up from the first goes back to the address.
    """

    WIDTH = 520

    def __init__(self, bookmarks: Bookmarks, over: QWidget, parent: QWidget, go, leave) -> None:
        super().__init__(parent)
        self._bookmarks = bookmarks
        self._over = over
        self._go = go                                    # called with the bookmark chosen
        self._leave = leave                              # takes the keyboard back to the address
        self._icons: dict[str, QIcon] = {}
        self._highlight = ""
        self.rows: list[BookmarkRow] = []
        self.setObjectName("bookmarks")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # its rows take the keyboard, not the room around them
        within = QWidget()
        within.setObjectName("within")
        across = QHBoxLayout(within)
        across.setContentsMargins(16, 32, 16, 16)
        across.addStretch(1)
        middle = QWidget()
        middle.setMaximumWidth(self.WIDTH)
        across.addWidget(middle, 1000)                   # all the room there is, up to its width
        across.addStretch(1)
        self._column = QVBoxLayout(middle)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(2)
        self.heading = QLabel("Bookmarks")
        self.heading.setObjectName("heading")
        self._column.addWidget(self.heading)
        self.none = QLabel(
            f"You have none yet. To add the page you are on, choose the star at the end of its address, or press {key_names(keys_for('bookmark'))}."
        )
        self.none.setObjectName("none")
        self.none.setWordWrap(True)
        self._column.addWidget(self.none)
        self._column.addStretch(1)
        self.setWidget(within)
        over.installEventFilter(self)
        self.fill()
        self.hide()

    def restyle(self, words: QColor, highlight: str, icons: dict[str, QIcon]) -> None:
        """Draw the list on the color of this app's own pages. Done again when the desktop goes from light to dark."""
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        self._icons, self._highlight = icons, highlight
        size = QApplication.font().pointSizeF()
        self.setStyleSheet(
            f"#bookmarks, #within {{ background: {BLANK['details']['dark' if _is_dark() else 'light']}; }}"
            f"#bookmarks #heading, #bookmarks #none {{ color: rgba({tint}, 0.7); padding: 0 11px 6px; }}"
            f"#bookmarks QPushButton {{ border: 1px solid transparent; border-radius: 5px; min-height: 34px; background: transparent; }}"
            f"#bookmarks QPushButton:hover {{ background: rgba({tint}, 0.08); }}"
            f"#bookmarks QPushButton:pressed {{ background: rgba({tint}, 0.14); }}"
            f"#bookmarks QPushButton:focus {{ border-color: {highlight}; }}"
            f"#bookmarks #name {{ color: rgb({tint}); font-size: {round(size * 1.12, 1)}pt; font-weight: 600; }}"
            f"#bookmarks #where {{ color: rgba({tint}, 0.7); }}"
            f"#bookmarks QToolButton {{ border: 1px solid transparent; border-radius: 4px; padding: 4px; background: transparent; }}"
            f"#bookmarks QToolButton:hover {{ background: rgba({tint}, 0.12); }}"
            f"#bookmarks QToolButton:pressed {{ background: rgba({tint}, 0.2); }}"
            f"#bookmarks QToolButton:focus {{ border-color: {highlight}; }}"
            f"#bookmarks QLineEdit {{ border: 1px solid {highlight}; border-radius: 3px; padding: 2px 5px; background: palette(base); }}"
        )
        self._dress()

    def _dress(self) -> None:
        """Give each row's buttons their pictures, and the names one width, so that the addresses after them line up."""
        for row in self.rows:
            for tool in row.tools:
                tool.setIcon(self._icons.get(tool.objectName(), QIcon()))
            row.name.ensurePolished()
        widest = max((row.name.sizeHint().width() for row in self.rows), default=0)
        for row in self.rows:
            row.name.setFixedWidth(min(max(widest, 60), self.WIDTH // 2))

    def fill(self) -> None:
        """List the bookmarks as they are now. The keyboard, if it was on one, stays with it, wherever a new name has put
        it, or goes to the one that took its place, or with none left, back to the address."""
        focused = QApplication.focusWidget()
        was = next((index for index, row in enumerate(self.rows) if focused is not None and (focused is row or row.isAncestorOf(focused))), None)
        its_page = self.rows[was].bookmark.address if was is not None else ""
        gone, self.rows = self.rows, []
        for bookmark in self._bookmarks:
            row = BookmarkRow(bookmark, self._go, rename=self.rename, remove=lambda row: self._bookmarks.remove(row.bookmark.address))
            self._column.insertWidget(1 + len(self.rows), row)          # after the heading, and before the words for none
            self.rows.append(row)
        self.none.setVisible(not self.rows)
        self._dress()
        if was is not None and self.rows:
            for row in self.rows:
                row.show()                                              # a hidden row cannot take the keyboard
            still = next((row for row in self.rows if row.bookmark.address == its_page), None)
            still = still or self.rows[min(was, len(self.rows) - 1)]
            still.setFocus()
            self.ensureWidgetVisible(still)
        elif was is not None:
            self._leave()
        for row in gone:                                                # once the keyboard is off them
            self._column.removeWidget(row)
            row.hide()
            row.deleteLater()

    def take_keyboard(self) -> bool:
        """Take the keyboard to the first bookmark, if there is one to take it to."""
        if self.isHidden() or not self.rows:
            return False
        self.rows[0].setFocus()
        return True

    def rename(self, row: BookmarkRow) -> None:
        """Have a box take the place of a bookmark's name, to type another over it, as for a tab: see TabNameBox."""
        if row.findChild(TabNameBox) is not None:
            return                                       # being named already
        box = TabNameBox(self._renamed, row)
        box.setText(row.bookmark.name)
        box.setPlaceholderText(row.bookmark.name)
        box.setMaxLength(NAME_LONGEST)
        box.setAccessibleName(f"Name of the bookmark {row.bookmark.name}")
        box.setToolTip("Enter keeps this name. Escape leaves it as it was")
        box.setFont(row.name.font())
        box.setMinimumWidth(max(row.name.width(), 160))
        row.layout().insertWidget(row.layout().indexOf(row.name), box)
        row.name.hide()
        box.show()
        box.selectAll()
        box.setFocus(Qt.FocusReason.OtherFocusReason)

    def _renamed(self, box: TabNameBox, keep: bool) -> None:
        """Put a bookmark's name back in place of the box it was being named in, or its new one, if `keep`. An empty one is
        no name: the bookmark keeps the one it had."""
        row = box.parentWidget()
        typing_there = box.hasFocus()
        name = tidy(box.text())
        if row not in self.rows:
            return                                       # the list was filled again meanwhile, and the row is on its way out
        if typing_there:
            row.setFocus()
        row.layout().removeWidget(box)
        box.hide()
        box.setParent(None)                              # at once, so that it can be named again
        box.deleteLater()
        row.name.show()
        if keep and name:
            self._bookmarks.put(row.bookmark.address, name)

    def place(self) -> None:
        self.setGeometry(self._over.geometry())

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        by = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(event.key())
        focused = QApplication.focusWidget()
        at = next((index for index, row in enumerate(self.rows) if focused is row or row.isAncestorOf(focused)), None) if focused else None
        if by is None or at is None:
            super().keyPressEvent(event)
        elif at + by < 0:
            self._leave()
        elif at + by < len(self.rows):
            self.rows[at + by].setFocus()
            self.ensureWidgetVisible(self.rows[at + by])

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._over and event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self.place()
        return super().eventFilter(watched, event)


class Overlaid(QObject):
    """Keeps a widget lying along the top edge of another, over the line just above it, as the other moves and changes
    size: on a Mac, the GitHub panel's loading line, over the hairline under its strip (see Browser)."""

    def __init__(self, widget: QWidget, over: QWidget, height: int) -> None:
        super().__init__(widget)
        self._widget, self._over, self._height = widget, over, height
        over.installEventFilter(self)

    def place(self) -> None:
        room = self._over.geometry()                     # in their parent's terms, as the widget's are
        self._widget.setGeometry(room.x(), room.y() - 1, room.width(), self._height)
        self._widget.raise_()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's naming)
        if watched is self._over and event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self.place()
        return False


class Browser(QWidget):
    """A browser panel: GitHub's, or a tab of your own. A strip for getting about the web, over a stack of panes.

    The strip has what a browser tab would have given: back, forward, reload, a way home, an address to read and
    type in, and a way out to your usual browser. Every browser panel has a strip of its own, so that two side by
    side can each be got about in, and its buttons act on its own pane: the one its stack has in front. The
    window's keys for the same act on the browser panel you are in, or were last in: see DocketWindow.browser.
    Ctrl+F finds in the page, in a box over its top right. A line under the strip fills as the page loads.

    The star in the address bookmarks its page. Bookmarks are the same in every panel. A new tab you opened lists them
    for as long as it is blank, and typing the start of one's name in any panel's address offers it: see BookmarkList
    and BookmarkMatches.

    Qt's web view has no keys or buttons of its own for any of these: in Chrome they belong to the browser around
    the page, not to the page, so each one this window has is one the strip gives it here.
    """

    def __init__(self, panel: str, stack: QStackedWidget, highlight: str, go, bookmarks: Bookmarks, may_mark, offered) -> None:
        super().__init__()
        self.panel = panel
        self.stack = stack
        self.bookmarks = bookmarks
        self._may_mark = may_mark         # says whether the page at an address is one to bookmark
        self._offered = offered           # called with this browser, for the name to offer for its page's bookmark
        self._go = go             # called with this browser and the address typed into its strip, to go there
        bar = self.bar = QToolBar()
        bar.setMovable(False)
        bar.setIconSize(QSize(20, 20))            # Chrome's size, or Safari's on a Mac: see restyle
        self.back = self._button("Back", "Back", "back", lambda: self._browse("back"))
        self.forward = self._button("Forward", "Forward", "forward", lambda: self._browse("forward"))
        self.reload = self._button("Reload", "Reload", "reload", lambda: self._browse("reload"))
        self.home = self._button("Home", "Back to this pull request's own page", "home", self.go_home)
        # Where the pane is, to read and to copy, and a place to type another address to go to; see AddressBox.
        # It cannot be typed in while the panel has no page to send anywhere.
        self.address = AddressBox(self.go_typed)
        self.address.setReadOnly(True)
        self.address.setFrame(False)
        self.address.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.address.setAccessibleName("Address of the page in this panel")
        bar.addWidget(self.address)
        self.outside = self._button("Open in browser", "Open this page in your usual browser", None, self.open_outside)

        # The loading line. It keeps its place when idle, so nothing below it jumps.
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.setStyleSheet(
            f"QProgressBar {{ border: 0; background: transparent; }} QProgressBar::chunk {{ background: {highlight}; }}"
        )
        self.progress.setAccessibleName("How far this panel's page has loaded")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        self.rule = None
        if MAC:
            # On a Mac, as under Safari's toolbar, a hairline between the strip and the page, and the loading line over
            # it while a page loads, taking no room of its own. Coloured in restyle.
            self.rule = QFrame()
            self.rule.setFixedHeight(1)
            layout.addWidget(self.rule)
            self.progress.setParent(self)
            self.progress.setFixedHeight(2)
            self._progress_lies = Overlaid(self.progress, stack, 2)
        else:
            layout.addWidget(self.progress)
        layout.addWidget(stack, 1)
        # Made after the stack, so that they are drawn over it.
        self.list = BookmarkList(bookmarks, stack, self, self.go_to, self.edit_address)
        self.finder = FindBar(stack, self)
        self.namer = BookmarkBox(bookmarks, self.address, stack, self)
        self.matches = BookmarkMatches(self.address, stack, self, self.go_to)
        self.address.star.clicked.connect(lambda _checked=False: self.bookmark())
        self.address.textEdited.connect(lambda typed: self.matches.offer(bookmarks.matching(typed), typed))
        self.address.put_back.connect(self.matches.hide)
        self.address.stepped.connect(self._stepped)
        stack.currentChanged.connect(lambda _index: self._pane_changed())

    def _button(self, text: str, tip: str, command: str | None, run) -> QAction:
        """One of the strip's buttons, acting on this panel's own page. Its tooltip names the window's keys for the same."""
        made = QAction(text, self)
        made.setToolTip(f"{tip} ({key_names(keys_for(command))})" if command else tip)
        made.triggered.connect(lambda _checked=False: run())
        self.bar.addAction(made)
        return made

    def view(self) -> QWebEngineView | None:
        """The pane in front of this panel's stack. None while it holds none: its page is not made yet."""
        view = self.stack.currentWidget()
        return view if isinstance(view, QWebEngineView) else None

    def _browse(self, how: str) -> None:
        view = self.view()
        if view is not None:
            getattr(view, how)()

    def go_home(self) -> None:
        """Take the pane back to its pull request's own page, wherever it has wandered."""
        view = self.view()
        if view is not None and view.property("home"):
            view.setUrl(QUrl(view.property("home")))

    def open_outside(self) -> None:
        view = self.view()
        if view is not None and view.url().scheme() in ("http", "https"):
            QDesktopServices.openUrl(view.url())

    def edit_address(self) -> None:
        """Take the keyboard to the address, all of it picked out, to type another over it."""
        if self.view() is not None:
            self.address.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.address.selectAll()

    def go_typed(self) -> None:
        """Send the pane to the address typed in the strip, and the keyboard back to the page.

        The pane goes there as it would follow a link: it may be another pull request's page, or not
        GitHub's at all. What is not an address (see typed_address) stays as it was typed, to put right.
        With a bookmark picked in the list under the address, it goes there instead.
        """
        view = self.view()
        picked = self.matches.picked()
        if picked is not None:
            self.go_to(picked)
            return
        address = typed_address(self.address.text())
        if view is None or address is None:
            return
        self._send(view, address)

    def _send(self, view: QWebEngineView, address: str) -> None:
        self.matches.hide()
        self.address.setModified(False)
        self.address.show_address(address)           # until the page says where it has got to
        view.setFocus()                              # first, as a blank tab's list goes once the pane is on a page
        view.setUrl(QUrl(address))

    def go_to(self, bookmark: Bookmark) -> None:
        """Send the pane to a bookmark's page, and the keyboard with it."""
        view = self.view()
        if view is not None:
            self._send(view, bookmark.address)

    def can_bookmark(self) -> bool:
        """Whether the pane is on a page to bookmark: any web page but one of this app's."""
        view = self.view()
        return view is not None and self._may_mark(view.url().toString())

    def bookmark(self) -> None:
        """Open the box that names the page's bookmark, as the star and its key ask; or, for the star again, close it."""
        if self.namer.page:
            self.namer.close_box()
        elif self.can_bookmark():
            self.finder.close_find()                 # which has the same corner of the page
            self.matches.hide()
            self.namer.open_on(self.view().url().toString(), self._offered(self), self.view())

    def bookmarks_changed(self) -> None:
        self.list.fill()
        self.refresh()

    def _stepped(self, by: int) -> None:
        """An arrow up or down in the address: through the bookmarks offered under it, or down into a blank tab's list."""
        if not self.matches.isHidden():
            self.matches.step(by)
        elif by > 0:
            self.list.take_keyboard()

    def refresh(self) -> None:
        """Make the strip describe the pane. While there is none, there is nothing to describe."""
        view = self.view()
        browsing = view is not None
        self.back.setEnabled(browsing and view.history().canGoBack())
        self.forward.setEnabled(browsing and view.history().canGoForward())
        self.reload.setEnabled(browsing)
        self.home.setEnabled(browsing and bool(view.property("home")))
        self.outside.setEnabled(browsing)
        url = view.url() if browsing else QUrl()
        self.address.setReadOnly(not browsing)
        self.address.show_address(url.toString() if url.scheme() in ("http", "https") else "")
        self.address.mark(self.bookmarks.at(url.toString()) is not None if self.can_bookmark() else None)
        if self.namer.page and self.namer.page != url.toString():
            self.namer.close_box()                   # the page it was naming has gone
        blank = browsing and bool(view.property("blank")) and url.isEmpty()
        if blank != (not self.list.isHidden()):
            self.list.place()
            self.list.setVisible(blank)
        self.show_progress()

    def show_progress(self) -> None:
        view = self.view()
        percent = view.property("loading") if view is not None else None
        self.progress.setValue(percent if isinstance(percent, int) and 0 < percent < 100 else 0)

    def _pane_changed(self) -> None:
        """Close the find box once the pane it finds in is no longer the one in front here."""
        if self.finder.view is not None and self.finder.view is not self.view():
            self.finder.close_find()

    def restyle(self, words: QColor, highlight: str) -> None:
        """Make the strip's buttons look like Chrome's. Back, forward, reload, home and open in browser are
        plain pictures, a little quieter than the words around them and fainter on a button that cannot be used
        just then, each in a circle that shows as the pointer comes over it. The address is a longer pill, faintly
        filled in, that turns the color of a box to type in, ringed in the theme's highlight, while the keyboard is
        in it. The find box's buttons are drawn as these are. Done again when the desktop goes from light to dark,
        for the color of its words."""
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        if self.rule is not None:
            self.rule.setStyleSheet(f"background: {_hairline().name()};")
            # Qt draws a Mac's toolbar with a line of its own along its foot, in the theme's "dark", a light grey even
            # when the desktop is dark: the hairline under it is the one line there.
            self.bar.setStyleSheet("QToolBar { border: 0; background: transparent; }")
        under_pointer = (
            f"QToolButton:hover:enabled {{ background: rgba({tint}, 0.09); }}"
            f"QToolButton:pressed:enabled {{ background: rgba({tint}, 0.16); }}"
        )
        # Chrome's sizes, or on a Mac Safari's: smaller pictures, in a strip a little less tall. See STRIP_SIZES.
        size = STRIP_SIZES["mac" if MAC else "linux"]
        round_ = size["round"]
        self.bar.setIconSize(QSize(size["icon"], size["icon"]))
        self.address.setStyleSheet(
            f"QLineEdit {{ border: 2px solid transparent; border-radius: {round_}px; padding: 0 10px; min-height: {size['field']}px;"
            f" margin: 0 {ADDRESS_MARGINS[1]}px 0 {ADDRESS_MARGINS[0]}px; background: rgba({tint}, 0.06); }}"
            f"QLineEdit:focus {{ border-color: {highlight}; background: palette(base); }}"
            "QLineEdit:read-only { background: transparent; }"           # nothing in the panel to send anywhere
        )
        self.finder.restyle(words)
        marks = _symbols(_bookmarking(words, QApplication.palette().color(QPalette.ColorRole.Highlight)))
        self.address.restyle(words, {False: marks["star"], True: marks["starred"]})
        self.namer.restyle(words, highlight)
        self.matches.restyle(words, marks["starred"])
        self.list.restyle(words, highlight, marks)
        circle = (
            f"QToolButton {{ border: 0; border-radius: {round_}px; padding: {size['padding']}px; margin: 0 1px;"
            " background: transparent; }"
        )
        for name, icon in _symbols(_browsing(words)).items():
            action = getattr(self, name)
            action.setIcon(icon)
            self.bar.widgetForAction(action).setStyleSheet(circle + under_pointer)


class TabClicks(QObject):
    """What a click does to a tab of your own that it does not do to the five panels' tabs.

    A middle click closes it, as in a browser: as the button is let go over it, so a click can still be
    taken back by moving off the tab first. A double click names it yourself (see DocketWindow.rename_tab).
    """

    def __init__(self, close, rename, parent=None) -> None:
        super().__init__(parent)
        self._close = close        # called with the tab's panel
        self._rename = rename      # so is this

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's naming)
        kind = event.type()
        if (
            kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.MiddleButton
            and watched.rect().contains(event.position().toPoint())
        ):
            self._close(watched.property("panel"))
            return True
        if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
            self._rename(watched.property("panel"))
            return True
        return False


class TabNameBox(QLineEdit):
    """Where you type a name for a tab of your own, in place of its name on the tab: see DocketWindow.rename_tab. A
    bookmark in a blank tab's list is renamed in one too: see BookmarkList.rename.

    Enter keeps what you typed, and so does going anywhere else: a click on the page, say. Escape leaves
    the name as it was. Either way the box goes, and `done` is told, with the box and whether to keep it.
    """

    def __init__(self, done, parent=None) -> None:
        super().__init__(parent)
        self._done = done
        self._finished = False
        self.returnPressed.connect(lambda: self.finish(True))

    def finish(self, keep: bool) -> None:
        if not self._finished:
            self._finished = True
            self._done(self, keep)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        if event.key() == Qt.Key.Key_Escape:
            self.finish(False)
            return
        super().keyPressEvent(event)
        event.accept()              # no key goes on to what the box is on: Enter would choose the bookmark being named

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        # Not for the box's own menu, or a while in another window: you are still naming the tab then.
        if event.reason() not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            self.finish(True)


@dataclass(frozen=True)
class Drop:
    """Where a panel being dragged would go, if let go now: see drop_zone."""

    kind: str                  # "beside" a place, a "tab" of one, or along an "edge" of all the panels
    side: str = ""             # for beside and edge: left, right, top, or bottom
    place: object = None       # for beside and tab: the place, as drop_zone was given it
    strip: bool = False        # for tab: let go on the place's row of tabs, so in among them where the pointer is
    index: int = -1            # for tab: where in that row, or -1 for after its last
    by_movement: bool = False  # for beside: close to a diagonal, the way the pointer was moving chose the side


def edge_band(width: int, height: int) -> int:
    """How deep the band along each outer edge of the panels is, in which a panel let go goes along that whole edge.

    It is 3% of their shorter side, from 24 to 64 pixels: it grows with a big window without taking over a small one.
    """
    return max(24, min(64, round(0.03 * min(width, height))))


def drop_zone(at, size, places, *, own=None, alone=False, movement=None) -> Drop | None:
    """Where a panel let go at `at` goes: by where the pointer is over the panels and, near a diagonal, how it got there.

    `size` is the panels' width and height, and `at` is in their terms. `places` are the places they are in, each as
    (place, (x, y, width, height), the height of its row of tabs). `own` is the place what is being dragged came from,
    and `alone` says it is all of that place: its only tab, or the place itself, dragged by its strip. `movement` is
    how far the pointer went each way over its last MOVING pixels of travel, as (dx, dy), or None before it has.

    There is nothing to aim for. The place under the pointer is the target, cut into four by its diagonals, and the
    side of it you are nearest is where a new place goes, taking half of it. Its middle third, or its row of tabs,
    makes the panel one of its tabs. A band along an outer edge of all the panels (see edge_band) gives it a new place
    along that whole edge, when there is more than one place to be along. Close to a diagonal, where where you are
    says little, the way you have been moving says which side: more across than up or down, the side across.

    None is nowhere: off the places, or back where it came from.
    """
    x, y = at
    width, height = size
    under = next((each for each in places if each[1][0] <= x < each[1][0] + each[1][2] and each[1][1] <= y < each[1][1] + each[1][3]), None)
    if under is None:
        return None
    place, (left, top, across, down), strip = under
    if y < top + strip:
        return None if place is own else Drop("tab", place=place, strip=True)
    page_top, page_down = top + strip, down - strip           # the place's page, under its row of tabs
    if len(places) > 1:
        reach = {
            "left": x - left if left <= TOUCHING else None,
            "right": left + across - x if left + across >= width - TOUCHING else None,
            "top": y - page_top if top <= TOUCHING else None,
            "bottom": top + down - y if top + down >= height - TOUCHING else None,
        }
        nearest = min((side for side, gap in reach.items() if gap is not None), key=reach.get, default=None)
        if nearest is not None and reach[nearest] < edge_band(width, height):
            return Drop("edge", side=nearest)
    if alone and place is own:
        return None
    u = (x - left) / max(across, 1) - 0.5                     # -0.5 at the place's left, 0.5 at its right
    v = (y - page_top) / max(page_down, 1) - 0.5              # and from the top of its page to the bottom
    if abs(u) < MIDDLE and abs(v) < MIDDLE:
        return None if place is own else Drop("tab", place=place)
    across_it, moved = abs(u) > abs(v), False
    if movement is not None and abs(abs(u) - abs(v)) < DIAGONAL:
        dx, dy = movement
        across_it, moved = abs(dx) > abs(dy), True
    side = ("left" if u < 0 else "right") if across_it else ("top" if v < 0 else "bottom")
    return Drop("beside", side=side, place=place, by_movement=moved)


class DropPreview(QWidget):
    """What shows where a panel being dragged would go: the part of the panels it would take, shaded in the highlight
    color as ADS shades it, and the panel's name by the pointer. It lies over the panels and lets every click through.

    A Mac's highlight color is the pale one behind selected text, which hardly shows over a white page. There the
    shade is its accent color instead (`accents`, see accent_highlights), stronger and with a thicker outline."""

    def __init__(self, parent, accents: dict[str, str] | None = None) -> None:
        super().__init__(parent)
        self.accents = accents
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.target = QRect()          # the part of the panels shaded, in their terms: none for nowhere
        self.name = ""                 # what is being dragged
        self.pointer = QPoint()        # where the pointer is, in the panels' terms
        self.hide()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt's naming)
        painter = QPainter(self)
        palette = self.palette()
        highlight = palette.color(QPalette.ColorRole.Highlight)
        if not self.target.isEmpty():
            if self.accents:
                line = QColor(self.accents["dark" if _is_dark() else "light"])
                fill = QColor(line)
                fill.setAlpha(90)
                pen = QPen(line, 2)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                outline = self.target.adjusted(1, 1, -1, -1)          # the line lies inside the part it is around
            else:
                fill = highlight.lighter(130)
                fill.setAlpha(64)
                pen = QPen(highlight.darker(120))
                pen.setCosmetic(True)
                outline = self.target.adjusted(0, 0, -1, -1)
            painter.setPen(pen)
            painter.setBrush(fill)
            painter.drawRect(outline)
        if self.name:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            metrics = painter.fontMetrics()
            words = metrics.elidedText(self.name, Qt.TextElideMode.ElideRight, 240)
            chip = QRect(0, 0, metrics.horizontalAdvance(words) + 20, metrics.height() + 10)
            chip.moveTopLeft(self.pointer + QPoint(14, 14))
            if chip.right() > self.rect().right():          # kept on the panels, on the pointer's other side if need be
                chip.moveRight(self.pointer.x() - 14)
            if chip.bottom() > self.rect().bottom():
                chip.moveBottom(self.pointer.y() - 14)
            back = palette.color(QPalette.ColorRole.Window)
            back.setAlpha(235)
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid)))
            painter.setBrush(back)
            painter.drawRoundedRect(QRectF(chip).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
            painter.setPen(palette.color(QPalette.ColorRole.WindowText))
            painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, words)


class PanelDrag(QObject):
    """Drags a panel by its tab, or a whole place by its strip, and lets go of it where drop_zone says.

    ADS's own drag has you let go on one of a few small boxes, which a big window makes no bigger. Here ADS moves
    nothing (see NO_FEATURES): this watches each tab and each place's strip instead. A drag starts where ADS's did,
    once the pointer has gone far enough up or down, or off the row of tabs. Until then a tab moving along its row is
    still ADS's, which puts it in another order among its place's tabs. Once a drag has started, the pointer's moves
    and the letting go are this one's. The part of the panels the panel would take is shaded (see DropPreview), and
    Escape calls the drag off. Let go anywhere else, out of the window too, and nothing moves.
    """

    def __init__(self, manager, docks: dict, preview: DropPreview, dropped, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager            # the dock manager the panels are in
        self._docks = docks                # each panel's dock, by its name, which its tab has as its "panel"
        self._preview = preview
        self._dropped = dropped            # called with what was dragged, a panel's dock or a place, and its Drop
        self._watched = None               # the tab or strip pressed, while the button is down
        self._pressed = QPoint()           # where, on the screen
        self._state = ""                   # "dragging", or "called off" until the button is let go; "" otherwise
        self._source = None                # what is being dragged: a panel's dock, or a place
        self._trail: list[QPoint] = []     # where the pointer has been on the screen, a few pixels apart
        self.drop: Drop | None = None      # where what is being dragged would go, if let go now
        # Another program coming to the front takes the pointer and the keyboard with it: the drag is called off.
        QApplication.instance().applicationStateChanged.connect(self._app_state)

    def watch(self, widget) -> None:
        """Let a tab, or a place's strip, be dragged."""
        widget.installEventFilter(self)

    @property
    def dragging(self) -> bool:
        return self._state == "dragging"

    def _app_state(self, state) -> None:
        if state != Qt.ApplicationState.ApplicationActive:
            self.call_off()

    def call_off(self) -> None:
        """Stop a drag where it is, with nothing moved. The pointer's moves are still kept from ADS until it is let go."""
        if self.dragging:
            self._end(drop=False)
            self._state = "called off"

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's naming)
        kind = event.type()
        if kind == QEvent.Type.KeyPress and self.dragging and watched is self._watched:
            if event.key() == Qt.Key.Key_Escape:
                self.call_off()
            return True                                       # the keyboard is the drag's while it lasts: see _begin
        if kind == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton and isinstance(watched, (ads.CDockWidgetTab, ads.CDockAreaTitleBar)):
                if self.dragging:                             # a drag whose letting go never came
                    self._end(drop=False)
                self._watched, self._pressed, self._state = watched, event.globalPosition().toPoint(), ""
            return False
        if self._watched is None or watched is not self._watched:
            return False
        if kind == QEvent.Type.MouseMove and event.buttons() & Qt.MouseButton.LeftButton:
            if not self._state:
                if not self._far_enough(watched, event):
                    return False
                self._begin(watched)
            if self.dragging:
                self._move(event.globalPosition().toPoint())
            return True
        if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            state = self._state
            if state == "dragging":
                self._move(event.globalPosition().toPoint())
                self._end(drop=True)
            self._state, self._watched = "", None
            return bool(state)                                # ADS hears nothing of a drag: no tab is moved along its row
        return False

    def _far_enough(self, watched, event) -> bool:
        """Whether the pointer has gone far enough from where it was pressed for a drag: as far as ADS's own drag went."""
        at = event.globalPosition().toPoint()
        far = ads.CDockManager.startDragDistance()
        if isinstance(watched, ads.CDockAreaTitleBar):
            return (at - self._pressed).manhattanLength() >= far
        row = watched.parentWidget()
        along = watched.mapToParent(event.position().toPoint()).x()
        return abs(at.y() - self._pressed.y()) >= far or along < 0 or along > row.rect().right()

    def _begin(self, watched) -> None:
        self._state = "dragging"
        self._trail = [self._pressed]
        # What a tab or strip belongs to is found from the panels and places, never asked of the tab or strip: the
        # bindings would have each keep the other, and a place ADS deletes would leave the two for Python's garbage
        # collector, which would reach into what was deleted.
        if isinstance(watched, ads.CDockWidgetTab):
            self._source = self._docks.get(watched.property("panel"))
            names = [self._source.windowTitle()] if self._source is not None else []
            row = watched.parentWidget()
            if row is not None and row.layout() is not None:
                row.layout().update()          # a tab ADS had moved along its row goes back to its place in it
        else:
            self._source = next((area for area in self._manager.openedDockAreas() if area.titleBar() is watched), None)
            names = [dock.windowTitle() for dock in self._source.openedDockWidgets()] if self._source is not None else []
        if self._source is None:
            self._state = "called off"
            return
        preview = self._preview
        preview.name = ", ".join(names)
        preview.setGeometry(self._manager.rect())
        preview.raise_()
        preview.show()
        QApplication.setOverrideCursor(Qt.CursorShape.ClosedHandCursor)
        watched.grabKeyboard()               # for Escape, wherever the keyboard was: the tab or strip hears it, and is watched

    def _move(self, at: QPoint) -> None:
        if (at - self._trail[-1]).manhattanLength() >= 2:
            self._trail = [*self._trail[-59:], at]
        self.drop = self._zone(at)
        preview = self._preview
        preview.target = self._shaded(self.drop)
        preview.pointer = self._manager.mapFromGlobal(at)
        preview.update()

    def _movement(self) -> tuple[int, int] | None:
        """How far the pointer went each way over its last MOVING pixels of travel, or None before it has gone so far."""
        now = self._trail[-1]
        for then in reversed(self._trail[:-1]):
            dx, dy = now.x() - then.x(), now.y() - then.y()
            if dx * dx + dy * dy >= MOVING * MOVING:
                return dx, dy
        return None

    def _zone(self, at: QPoint) -> Drop | None:
        manager, source = self._manager, self._source
        if source is None or not isValid(source):
            return None
        places = []
        for area in manager.openedDockAreas():
            if area.isVisible():
                corner = area.mapTo(manager, QPoint(0, 0))
                places.append((area, (corner.x(), corner.y(), area.width(), area.height()), area.titleBarGeometry().height()))
        if isinstance(source, ads.CDockWidget):
            own = source.dockAreaWidget()
            alone = own is not None and own.openDockWidgetsCount() == 1
        else:
            own, alone = source, True
        point = manager.mapFromGlobal(at)
        drop = drop_zone(
            (point.x(), point.y()), (manager.width(), manager.height()), places, own=own, alone=alone, movement=self._movement(),
        )
        if drop is not None and drop.strip:
            bar = drop.place.titleBar().tabBar()
            drop = replace(drop, index=bar.tabInsertIndexAt(bar.mapFromGlobal(at)))
        return drop

    def _shaded(self, drop: Drop | None) -> QRect:
        """The part of the panels a drop would take, in their terms: as ADS shades it, a third of them along an edge, half
        of a place beside it, and the whole of a place as one of its tabs."""
        if drop is None:
            return QRect()
        if drop.kind == "edge":
            whole = self._manager.rect()
            third_across, third_down = whole.width() // 3, whole.height() // 3
            return {
                "left": whole.adjusted(0, 0, -(whole.width() - third_across), 0),
                "right": whole.adjusted(whole.width() - third_across, 0, 0, 0),
                "top": whole.adjusted(0, 0, 0, -(whole.height() - third_down)),
                "bottom": whole.adjusted(0, whole.height() - third_down, 0, 0),
            }[drop.side]
        place = QRect(drop.place.mapTo(self._manager, QPoint(0, 0)), drop.place.size())
        if drop.kind == "tab":
            return place
        half_across, half_down = place.width() // 2, place.height() // 2
        return {
            "left": place.adjusted(0, 0, -half_across, 0),
            "right": place.adjusted(half_across, 0, 0, 0),
            "top": place.adjusted(0, 0, 0, -half_down),
            "bottom": place.adjusted(0, half_down, 0, 0),
        }[drop.side]

    def _end(self, *, drop: bool) -> None:
        if self._watched is not None and isValid(self._watched):
            self._watched.releaseKeyboard()
        QApplication.restoreOverrideCursor()
        preview = self._preview
        preview.hide()
        preview.target, preview.name = QRect(), ""
        chosen, source, self.drop, self._source = self.drop, self._source, None, None
        if drop and chosen is not None and source is not None and isValid(source):
            # Once the letting go is over: what is dropped may take the tab or strip it came by out of its place.
            QTimer.singleShot(0, lambda: self._dropped(source, chosen))


class Pinches(QObject):
    """Has a pinch on a touchpad zoom the page it is over, as Ctrl and the wheel do, and not magnify it.

    Left to itself, Chromium takes a pinch for a magnifying glass: what is on show gets bigger, but the
    page's zoom does not change and nothing says that anything has, and the page's next load puts it
    back at its own size. Following a link from a Claude terminal to its GitHub panel is such a load.
    As a zoom, a pinch lasts: the window remembers it for every page of the kind, as it does a zoom
    with the keys.

    A pinch goes to the widget inside a view that draws its page, which Qt makes anew whenever the
    view goes to another site. Each view is watched, and so each widget it is given.

    On a Mac it hands on a swipe too, to go back or forward. Qt has one only where the touchpad is set
    to swipe between pages with three fingers: one with two is only scrolling to Qt, and its web view
    does not say whether the page scrolled, which is how Safari tells a swipe from a scroll sideways.
    """

    def __init__(self, zoom, parent=None, swipe=None) -> None:
        super().__init__(parent)
        self._zoom = zoom          # called with the view and how much bigger a step of a pinch makes it: 0.1 for a tenth
        self._swipe = swipe        # called with the view and the way a swipe went: 0 degrees to the right, 180 to the left

    def watch(self, view: QWebEngineView) -> None:
        view.installEventFilter(self)
        if view.focusProxy() is not None:
            view.focusProxy().installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's naming)
        kind = event.type()
        if kind == QEvent.Type.ChildPolished and isinstance(watched, QWebEngineView):
            event.child().installEventFilter(self)          # a new widget for its page: see above
        elif kind == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            view = watched if isinstance(watched, QWebEngineView) else watched.parentWidget()
            if isinstance(view, QWebEngineView):
                self._zoom(view, event.value())
                event.accept()                               # or Qt hands it on to the view, which would count it again
                return True                                  # Chromium's magnifying glass never sees it
        elif (
            kind == QEvent.Type.NativeGesture and self._swipe is not None
            and event.gestureType() == Qt.NativeGestureType.SwipeNativeGesture
        ):
            view = watched if isinstance(watched, QWebEngineView) else watched.parentWidget()
            if isinstance(view, QWebEngineView):
                self._swipe(view, event.value())
                event.accept()
                return True
        return False


def _kept_arrangements(kept: dict) -> dict[str, str]:
    """How each pull request's panels were arranged, as an earlier run wrote it down, least recently shown first.

    An arrangement is ADS's own record of the panels (which place each is in, which tab is in front
    in each place, and their sizes), as base64, kept under "docking" in each pull request's layout.
    Anything damaged is left out. So is anything from before ADS, which ADS cannot read, and the
    panels each pull request once had turned on: every pull request has all of them now.
    """
    layouts = kept.get("layouts")
    found: dict[str, str] = {}
    for row, layout in (layouts.items() if isinstance(layouts, dict) else ()):
        arrangement = layout.get("docking") if isinstance(layout, dict) else None
        if isinstance(arrangement, str) and ARRANGEMENT.fullmatch(arrangement):
            found[row] = _by_todays_names(arrangement)
    return found


def _by_todays_names(arrangement: str) -> str:
    """An arrangement with the Guide panel by that name. ADS's record of one from when it was the Tour panel has it by the
    old one, and ADS would leave it out."""
    said = bytes(qUncompress(QByteArray.fromBase64(arrangement.encode())))
    if b'"panel-tour"' not in said:
        return arrangement
    return bytes(qCompress(QByteArray(said.replace(b'"panel-tour"', b'"panel-guide"'))).toBase64()).decode()


def _kept_left_on(kept: dict, base: str) -> dict[str, str]:
    """The page each pull request's GitHub panel was left on, as an earlier run wrote it down under "left_on", least
    recently shown first. Only pages that to_reopen allows are taken, and nothing damaged.
    """
    left_on = kept.get("left_on")
    return {
        row: address
        for row, address in (left_on.items() if isinstance(left_on, dict) else ())
        if 0 < len(row) <= 300 and isinstance(address, str) and to_reopen(address, base)
    }


def _kept_extras(kept: dict, base: str) -> dict[str, dict[str, str]]:
    """Each pull request's tabs of your own, as an earlier run wrote them down under "extra_tabs": the panel each is
    in and the page it was left on, least recently shown first. Only pages that to_reopen allows are taken, in
    panels that are some of today's, and nothing damaged.
    """
    extras = kept.get("extra_tabs")
    found: dict[str, dict[str, str]] = {}
    for row, tabs in (extras.items() if isinstance(extras, dict) else ()):
        if not (isinstance(row, str) and 0 < len(row) <= 300 and isinstance(tabs, dict)):
            continue
        kept_tabs = {
            panel: address for panel, address in tabs.items()
            if panel in EXTRAS and isinstance(address, str) and to_reopen(address, base)
        }
        if kept_tabs:
            found[row] = kept_tabs
    return found


def _kept_titles(kept: dict, extras: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """The names you gave tabs of your own, as an earlier run wrote them down under "tab_titles", by pull request and
    panel: only for tabs that are kept (see _kept_extras), and only names of words, as long as a name may be."""
    titles = kept.get("tab_titles")
    found: dict[str, dict[str, str]] = {}
    for row, named in (titles.items() if isinstance(titles, dict) else ()):
        if row not in extras or not isinstance(named, dict):
            continue
        kept_names = {
            panel: " ".join(title.split()) for panel, title in named.items()
            if panel in extras[row] and isinstance(title, str) and 0 < len(" ".join(title.split())) <= TAB_TITLE_LONGEST
        }
        if kept_names:
            found[row] = kept_names
    return found


def _kept_beside(kept: dict) -> tuple[str, str] | None:
    """The pull request that was beside the list when the window last closed, and the panel that was in front of it,
    as that run wrote them down under "beside". None if nothing was, or if what was written is damaged. A panel
    that is not one of today's is taken for the first.
    """
    beside = kept.get("beside")
    row = beside.get("row") if isinstance(beside, dict) else None
    if not isinstance(row, str) or not 0 < len(row) <= 300:
        return None
    tab = beside.get("tab")
    tab = ONCE_CALLED.get(tab, tab) if isinstance(tab, str) else None
    return row, tab if isinstance(tab, str) and (tab in PANELS or tab in EXTRAS) else FIRST_PANEL


def _kept_filters(kept: dict) -> dict[str, str]:
    """How the list was filtered and grouped when the window last closed, as that run wrote it down under "filters":
    the parts of its address in LIST_FILTERS. Anything else, and anything damaged, is left out. Whether what is left
    still makes sense, a repository no longer on the list say, is the server's to judge, as it is for any address.
    """
    filters = kept.get("filters")
    if not isinstance(filters, dict):
        return {}
    return {
        name: filters[name]
        for name in LIST_FILTERS
        if isinstance(filters.get(name), str) and 0 < len(filters[name]) <= LONGEST_FILTER
    }


def filters_at(url: str, base: str) -> dict[str, str] | None:
    """How the list at `url` is filtered and grouped: the parts of its address in LIST_FILTERS. None if `url` is not
    the list at all, but another page of this app or any other site's."""
    if not same_site(url, base) or urlparse(url).path not in ("", "/"):
        return None
    found = parse_qs(urlparse(url).query)
    return {
        name: found[name][0]
        for name in LIST_FILTERS
        if name in found and 0 < len(found[name][0]) <= LONGEST_FILTER
    }


def list_address(base: str, filters: dict[str, str]) -> str:
    """The address of the list at `base`, filtered and grouped as `filters` say, as the list itself would write it."""
    query = urlencode([(name, filters[name]) for name in LIST_FILTERS if name in filters])
    return f"{base.rstrip('/')}/?{query}" if query else base


class DocketWindow(QMainWindow):
    def __init__(
        self, base: str, data_dir: Path, keep_open: int = KEEP_OPEN, terminal_theme: str = "auto", config_path: Path | None = None,
        *, restore_filters: bool = True,
    ) -> None:
        super().__init__()
        self.base = base
        self.config_path = config_path          # the configuration file, for a Mac's Settings: see open_settings
        self.keep_open = max(keep_open, 1)
        self.terminal_theme = terminal_theme if terminal_theme in TERMINAL_THEMES else "dark"
        self._state_path = data_dir / "desktop" / "window.json"
        self.remember = True               # turned off for a self-check, which sets a layout of its own
        self._kept = self._read_state()
        # How far each kind of view is zoomed. The GitHub panes share one size, the terminals another,
        # and the details, the guides and the notes one each: a size suits your eyes, not one page.
        kept_zoom = self._kept.get("zoom")
        kept_zoom = {ONCE_CALLED.get(side, side): zoom for side, zoom in kept_zoom.items()} if isinstance(kept_zoom, dict) else {}
        self.zoom = {side: _a_zoom(kept_zoom.get(side)) for side in SIDES}
        if "details" not in kept_zoom:
            self.zoom["details"] = self.zoom["list"]       # both are this app's own pages: they start alike
        for side in ("guide", "notes"):
            if side not in kept_zoom:
                self.zoom[side] = self.zoom["details"]     # and so are these
        # How each pull request's panels were last arranged, least recently shown first. One left as
        # they all start, tabs of one place with GitHub in front, needs no remembering.
        self.arrangements: dict[str, str] = _kept_arrangements(self._kept)
        # The page each pull request's GitHub panel was left on, least recently shown first, for its pane to open on
        # once it has been closed: to make room for others, or with the window. One left on its pull request's own
        # page, where a new pane starts anyway, needs no remembering.
        self.left_on: dict[str, str] = _kept_left_on(self._kept, base)
        # Each pull request's browser tabs of your own: the panel each is in, and the page it was left on, in the order
        # they were opened; least recently shown pull request first. See new_tab.
        self.extras: dict[str, dict[str, str]] = _kept_extras(self._kept, base)
        # The names you gave some of them yourself, by pull request and panel, in place of the names of their pages.
        self.tab_titles: dict[str, dict[str, str]] = _kept_titles(self._kept, self.extras)
        # The pull request that was beside the list when the window last closed, and its panel in front, to open
        # again once the server says it is still on the list: see reopen. None once anything has been shown.
        self._reopening: tuple[str, str] | None = _kept_beside(self._kept)
        # How the list is filtered and grouped: as it was when the window last closed, for the list to open on unless
        # `restore_filters` says to start from the whole list, and then as it is now. See _list_moved.
        self.filters: dict[str, str] = _kept_filters(self._kept)
        # The session each pull request's Claude panel shows. One with no review offers to start one there.
        self.review: dict[str, str] = {}
        # The session a pull request's Claude panel last said was taken off it, which the list's word does not bring back.
        self.taken_off: dict[str, str] = {}
        # Where each pull request is on GitHub, as the server or the list says it: to tell a link to it from any other,
        # and for its GitHub panel to start at, rather than at this app's way there (see _open).
        self.addresses: dict[str, str] = {}
        self._zooming = False              # set while this window changes a zoom itself
        self._pinched: float | None = None  # the zoom a pinch has come to, unrounded: see pinch
        self.pinches = Pinches(self.pinch, self, swipe=self.swiped if MAC else None)
        self._arranging = False            # set while this window moves the panels itself
        self._arranged_for: str | None = None           # the pull request whose arrangement the panels have
        self._keyboard_follows = False     # set while a tab you chose takes the keyboard from the one it covers
        self._left = None                  # a place whose tab in front has just been dragged away
        # The places the panels were in when last looked at, by the number each was given when it was made,
        # to tell one a drag has just made or moved: see _note_places.
        self._places: set[int] = set()
        self._place_numbers = itertools.count(1)
        # The list's top bar, as its page last said it is: its height in the page's own pixels, and its colours.
        # The strip over the panels matches it, at the list's zoom. None until the page has said.
        self._list_bar: dict | None = None
        # The divider's place while the list and the panels were both on show: before either was put away.
        self._sizes: list[int] | None = None
        self._widened = False              # set once the panels have first come beside the list: see _widen_for_panels
        self._told_panels: list[str] = []               # the panels the list was last told you can see
        self.setWindowTitle(APP_NAME)
        # On a Mac the title bar has no colour of its own: the window's shows through it, and this window paints that
        # strip the colour of the list's top bar, so the two read as one band, as a Mac app's title bar and toolbar do.
        # Everything else stays below it, clear of the buttons at its left. The Mac leaves a click on such a title bar to
        # the window, which has to move and zoom itself: see mousePressEvent.
        self._title_band: QColor | None = None
        self._title_ink = QApplication.palette().color(QPalette.ColorRole.WindowText)
        self._draws_title = False          # set once the Mac's own title is hidden: see showEvent
        if MAC:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)          # PySide warns of an older name for the same flag
                self.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint, True)
            self.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint, True)
        # On a Mac, its accent colour is the highlight: of this app's pages, the Claude tab's mark, the tab in front,
        # and the box being typed in (see accent_highlights), but not of Your turn, which is indigo everywhere. Elsewhere
        # the pages keep their indigo, and the window the desktop's highlight. It is read as the window opens.
        self._accents = accent_highlights(QApplication.palette().color(QPalette.ColorRole.Accent)) if MAC else None
        self._mark_colours = {**MARK_COLORS, "for_you": self._accents} if self._accents else MARK_COLORS
        self._highlight = self._accents["accent"] if self._accents else "palette(highlight)"

        # One browser profile for every view, kept with the rest of this machine's data.
        self.words = spelling.OwnWords(data_dir / "words.txt")
        # The dictionaries are there before the first profile is made: Qt has no spellcheck at all if it then finds none.
        self._dictionaries = _dictionary_folder(data_dir)
        dictionaries = spelling.fill(self._dictionaries, self.words.words())
        self.profile = QWebEngineProfile("review-docket", self)
        self.profile.setPersistentStoragePath(str(data_dir / "desktop" / "profile"))
        self.profile.setCachePath(str(data_dir / "desktop" / "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        # Words misspelled in the pages' text fields are underlined as you type, and a right click on one lists corrections.
        # Nothing typed leaves this machine for it. This comes last: a new storage path turns it off again.
        self.profile.setSpellCheckLanguages(dictionaries)
        self.profile.setSpellCheckEnabled(bool(dictionaries))

        # The panes, least recently shown first: one for each panel that has been seen, and one for
        # odds and ends. Each panel has a stack of its own, holding that kind of pane for every pull
        # request, and a blank for a panel whose pane has not been made: one behind another as a tab,
        # never yet seen. `self.row` is the pull request on show, and `self.current` the pane in front:
        # the one last asked for. With none, nothing is beside the list.
        self.panes: dict[str, QWebEngineView] = {}
        self.current: str | None = None
        self.row: str | None = None
        self.stacks = {panel: QStackedWidget() for panel in (*PANELS, *EXTRAS)}
        self.blanks = {panel: QWidget() for panel in (*PANELS, *EXTRAS)}
        # Your bookmarks, the same for every pull request and in every browser panel. They are kept beside the window's own
        # folder, not in it, so that deleting that folder, which signs you out of GitHub, leaves them.
        self.bookmarks = Bookmarks(data_dir / "bookmarks.json", self._bookmarks_changed)
        # The browser panels, each with a strip of its own over its stack: GitHub's, and each tab of your own. The
        # window's keys for browsing act on the one you are in, or were last in: see browser.
        self.browsers: dict[str, Browser] = {}
        self._last_browser = FIRST_PANEL
        # Notes panes taken out of the window that are saving what they have not yet saved, by id: see _discard.
        self._going: dict[int, QWebEngineView] = {}
        for panel, stack in self.stacks.items():
            stack.addWidget(self.blanks[panel])

        self.list = QWebEngineView()
        list_page = ListPage(self.profile, self, self.list)
        list_page.scripts().insert(in_desktop_flag())
        list_page.scripts().insert(bar_watch())
        if self._accents:
            list_page.scripts().insert(accent_sheet(self._accents))
        self.list.setPage(list_page)
        self._revive_when_dead(self.list)
        self._tint(self.list, "list")
        self.list.loadFinished.connect(lambda _ok: self._tell_list())
        self.list.urlChanged.connect(self._list_moved)
        self._keep_zoom(self.list, "list")

        # An arrangement is written down a moment after a panel stops moving, not at every step of a divider.
        self._save_soon = QTimer(self)
        self._save_soon.setSingleShot(True)
        self._save_soon.setInterval(500)
        self._save_soon.timeout.connect(lambda: self._save_state(layout=False))
        # Where the pull request on show stands, as the server says it, for the strip over the panels. It is
        # asked when another pull request comes, when a page changes something, and every so often besides.
        self.status: dict | None = None
        self.network = QNetworkAccessManager(self)
        self._status_asked = 0
        self._status_soon = QTimer(self)
        self._status_soon.setInterval(STATUS_EVERY)
        self._status_soon.timeout.connect(self._ask_status)
        self._status_soon.start()
        # What the session on the row of the pull request on show is doing, as the server last said it: its kind,
        # and its words. None with no session, or nothing on show. The Claude tab's mark says it.
        self.claude: dict | None = None
        # For the strip's button that opens the pull request's checkout in your editor: what to call the editor and where
        # the checkout is, as the server last said them ("" while unknown, or with no checkout), and the pull requests
        # whose checkout is being opened just now.
        self.editor: dict[str, str] = {"name": "", "checkout": ""}
        self._opening: set[str] = set()
        self._marked: str | None = None                # the mark the tab has: one of MARKS' values, or None
        self._marked_panel = "claude"                  # whose tab has it: the Guide's, for a session that makes a guide
        self._pulse = QTimer(self)
        self._pulse.setInterval(PULSE_STEP)
        self._pulse.timeout.connect(self._step_pulse)
        self._pulse_step = 0
        # The server's count of changes to Claude sessions, last time it was asked: when it moves, the strip asks again.
        self._sessions_seen: str | None = None
        self._released = False             # set once the window has let go of its pages: nothing is asked after that
        self._sessions_soon = QTimer(self)
        self._sessions_soon.setSingleShot(True)
        self._sessions_soon.timeout.connect(self._ask_sessions)
        self._sessions_soon.start(0)
        # The pull requests a GitHub panel has sent GitHub a change to, as (repository, number), for the server to
        # fetch again once the panels have been quiet a moment: see heard_change.
        self._changed: set[tuple[str, int]] = set()
        self._changes_began = 0.0
        self._changes_settle = QTimer(self)
        self._changes_settle.setSingleShot(True)
        self._changes_settle.setInterval(CHANGES_SETTLE)
        self._changes_settle.timeout.connect(self._fetch_changed)
        # No panel can be dragged out of the window, but should one get out anyway, this puts it back.
        self._taking_back = QTimer(self)
        self._taking_back.setInterval(150)
        self._taking_back.timeout.connect(self._take_back)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        if MAC:
            # A Mac's divider is a line, as its own apps draw it. Qt draws a handle one pixel wide as one, and still
            # gives it a few pixels either side to be dragged by.
            self.splitter.setHandleWidth(1)
        self.splitter.addWidget(self.list)
        self._browsing_commands()
        self.beside = self._beside()
        self.splitter.addWidget(self.beside)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self._colour_divider()
        self.setCentralWidget(self.splitter)

        self.zoom_in = self._command("Zoom In", lambda: self.step_zoom(1), "zoom in")
        self.zoom_out = self._command("Zoom Out", lambda: self.step_zoom(-1), "zoom out")
        self.actual_size = self._command("Actual Size", lambda: self.step_zoom(0), "actual size")
        if MAC:
            self._mac_menus()
        # Follow the desktop if it goes from light to dark, or back, while the window is open. On GNOME, Qt says the
        # scheme has changed a moment before the window has the new scheme's colors, which come with a change of
        # palette of their own (see changeEvent). Either has the window tinted again, once the event that said so is done.
        self._retint = QTimer(self)
        self._retint.setSingleShot(True)
        self._retint.setInterval(0)
        self._retint.timeout.connect(self._tint_all)
        QApplication.styleHints().colorSchemeChanged.connect(self._scheme_changed)
        # The strip's keys belong to wherever you are typing; see _scope_keys.
        QApplication.instance().focusChanged.connect(self._focus_moved)

        self._restore()
        self._arrange()
        self._refresh_list_toggle()
        self._refresh_bar()
        self.list.setUrl(QUrl(list_address(base, self.filters) if restore_filters else base))
        # The keyboard starts with the list, where its keys are. Left to itself, Qt gives it to the
        # first thing that can take it, which is the address in the strip.
        self.list.setFocus()

    # ------------------------------------------------------------- panes

    def view(self) -> QWidget:
        """The pane in front: the one last asked for. With nothing beside the list, the list itself."""
        return self.panes[self.current] if self.current in self.panes else self.list

    def github_view(self) -> QWebEngineView | None:
        """The pane the GitHub panel holds: a pull request's page, or the pane for odds and ends.

        None while it holds none: with nothing beside the list, or while the GitHub page of the
        pull request on show has not been made, because its tab has not yet been in front.
        """
        view = self.stacks["github"].currentWidget()
        return view if isinstance(view, QWebEngineView) else None

    def side(self) -> str:
        """The kind of page in front: 'github', 'claude' for a terminal, 'details', 'guide', 'notes', or 'list' with nothing beside the list."""
        return self.view().property("side") or "github"

    def tab(self) -> str | None:
        """The panel in front, of the pull request on show. None when nothing of a pull request's is."""
        return self.view().property("tab") if self.current in self.panes else None

    def panels_of(self, row: str) -> list[str]:
        """A pull request's panels: the five every pull request has, then its tabs of your own, in the order opened."""
        return [*PANELS, *self.extras.get(row, {})]

    def shown(self) -> list[str]:
        """The panels on show: all of a pull request's, and GitHub's alone for a page that is no pull request's."""
        return self.panels_of(self.row) if self.row is not None else [FIRST_PANEL]

    def visible(self) -> list[str]:
        """The panels you can see: those on show that are in front of their place. None with nothing beside the list."""
        if self.current is None:
            return []
        return [panel for panel in self.shown() if not self.docks[panel].isClosed() and self.docks[panel].isCurrentTab()]

    def arrangement_of(self, row: str) -> str:
        """How a pull request's panels were last arranged, as ADS wrote it down. Empty for tabs of one place, as at first."""
        return self.arrangements.get(row, "")

    def _pane_of(self, row: str, panel: str) -> tuple[str, str]:
        """The key of a pull request's pane for a panel, and the address of this app's page it starts at."""
        place = quote(row, safe="")
        if panel == "claude" and row in self.review:
            # A session's own pane, which says which pull request's panel it is in: a session can be on several.
            return f"claude:{self.review[row]}", f"{self.base}/session/{self.review[row]}/terminal?pr={place}"
        if panel == "claude":
            # No review to show: this app's page that offers to start one, or to connect a session of yours.
            return f"{START}{row}", f"{self.base}/pr/{place}/claude"
        if panel == "details":
            return f"details:{row}", f"{self.base}/pr/{place}"
        if panel in ("guide", "notes"):
            return f"{panel}:{row}", f"{self.base}/pr/{place}/{panel}"
        if panel in EXTRAS:
            # A tab of your own. Its home is its pull request's own page, by the app's way there, as GitHub's is.
            return f"{panel}:{row}", f"{self.base}/pr/{place}/github"
        # The app's own way to the pull request: it sends the pane on to GitHub. A new pane goes straight to GitHub when
        # the pull request's address is known: see _open.
        return f"github:{row}", f"{self.base}/pr/{place}/github"

    def show_row(self, row: str, panel: str | None = None, *, address: str | None = None, exact: bool = False) -> None:
        """Show a pull request beside the list, with its panels arranged as they were left.

        Naming a `panel` puts that one in front; otherwise the one you were last in comes to the
        front again. A pane that is already open is shown as it was left; that is the point of
        keeping it. `exact` with an `address` is for a link to one particular comment on GitHub, or to
        some lines, which is gone to even so, and again if the pane is at that address already.
        """
        panels = self.panels_of(row)
        asked = panel in panels
        before = list(self.panes)                         # least recently shown first
        keys = {each: self._pane_of(row, each)[0] for each in panels}
        if asked:
            front = panel
        elif self.row == row and self.tab() in PANELS:
            front = self.tab()                           # asked again for what is on show: the front stays where it is
        else:
            # Back to a pull request: the panel you were last in is in front again.
            used = [each for each in panels if keys[each] in before]
            front = max(used, key=lambda each: before.index(keys[each])) if used else FIRST_PANEL
        if panel == "github" and exact and address:
            view = self.pane(keys["github"], "github", row=row, tab="github", home=self._pane_of(row, "github")[1])
            if view.url().toString() != address:
                view.setUrl(QUrl(address))
            else:
                view.page().runJavaScript(GO_AGAIN % json.dumps(address))
        else:
            self._open(row, front)
        # The page that offered to start a review or connect a session has done its work once there is one.
        stale = self.panes.pop(f"{START}{row}", None) if row in self.review else None
        typing_there = stale is not None and self._has_keyboard(stale)
        self._bring(row, [keys[each] for each in panels if each != front and keys[each] in self.panes] + [keys[front]])
        if stale is not None:
            self._discard(stale, typing_there)
        if asked and panel in ("claude", "guide"):
            # Asked for by name, the keys go to it at once: a terminal is for typing in, and a guide is for reading, with
            # the keys that scroll. A guide counts as looked at once it has them.
            self.view().setFocus()

    def _open(self, row: str, panel: str) -> QWebEngineView:
        """A pull request's pane for one of its panels: the one already open, or one made now and sent to its page."""
        key, home = self._pane_of(row, panel)
        if key in self.panes:
            view = self.panes[key]
            if key.startswith("claude:") and view.property("row") != row:
                self._rehome(view, row, home)
            return view
        # A Claude panel with no review holds one of this app's own pages, not a terminal: it looks and zooms like the
        # details. A tab of your own is a browser, as GitHub's panel is.
        side = "details" if key.startswith(START) else "github" if panel in EXTRAS else panel
        view = self.pane(key, side, row=row, tab=panel, home=home)
        # A GitHub panel opens on the page it was left on, if it was left on any but its pull request's own, or on that.
        # Where that is known it goes straight there, and otherwise by this app's way to it, which sends it on. Home is
        # always the app's way, which goes wherever the pull request is now. A tab of your own opens on the page it was
        # left on, or blank, as it was left, if it was left on none.
        if panel in EXTRAS:
            left = self.extras.get(row, {}).get(panel)
            if left:
                view.setUrl(QUrl(left))
        elif side == "github":
            own = self.addresses.get(row, "")
            view.setUrl(QUrl(self.left_on.get(row, own if pull_request_at(own) is not None else home)))
        else:
            view.setUrl(QUrl(home))
        return view

    def _rehome(self, view: QWebEngineView, row: str, home: str) -> None:
        """Move a session's pane to another pull request that has the session, and have its page say so.

        Its page is loaded again for that pull request: its list of sessions is that pull request's,
        and links Claude prints go to its GitHub tab. The terminal is the same one, joined again.
        """
        view.setProperty("row", row)
        view.setProperty("home", home)
        view.setUrl(QUrl(home))

    def show_other(self, address: str) -> None:
        """Show a page that is no pull request's own: a link followed out of the list or a terminal."""
        view = self.open_other()
        if view.url().toString() != address:
            view.setUrl(QUrl(address))

    def open_other(self) -> QWebEngineView:
        """Bring the pane for odds and ends forward, made if need be, in the GitHub panel."""
        view = self.pane(OTHER)
        self._bring(None, [OTHER])
        return view

    def pane(
        self, key: str, side: str = "github", *, row: str | None = None, tab: str | None = None, home: str | None = None
    ) -> QWebEngineView:
        """The pane kept under `key`, made if need be.

        `side` says what kind of page a new pane holds, and so which panel it goes in; `row`
        and `tab` whose panel it is, if it is one; `home` the address of this app's page it
        is made for.
        """
        view = self.panes.get(key)
        if view is None:
            view = Pane(self.add_to_menu)
            if side == "github":
                page = GitHubPage(
                    self.profile, view, heard=self.heard_change, opens=lambda kind, view=view: self.open_tab_from(view, kind)
                )
            else:
                page = AppPage(self.profile, self, key, QUrl(home).path(), view)
                page.scripts().insert(in_desktop_flag())
                if self._accents:
                    page.scripts().insert(accent_sheet(self._accents))
            if side == "claude":
                # Copying out of the terminal and pasting into it both go through the page's script.
                page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanPaste, True)
            # GitHub's "copy" buttons write to the clipboard from script, and so does the terminal.
            page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
            view.setPage(page)
            self._revive_when_dead(view)
            view.setProperty("row", row)
            view.setProperty("tab", tab)
            view.setProperty("home", home)        # where it started, and where Home takes it back to
            self._tint(view, side)
            self._keep_zoom(view, side)
            view.setProperty("panel", tab or side)     # the panel whose stack it is in
            view.urlChanged.connect(lambda _url, view=view: self._pane_moved(view))
            if side == "github" and row is not None and (tab or side) == "github":
                view.urlChanged.connect(lambda url, row=row: self._note_left_on(row, url.toString()))
            if tab in EXTRAS and row is not None:
                view.urlChanged.connect(lambda url, view=view: self._note_tab_page(view, url.toString()))
                view.titleChanged.connect(lambda _title, view=view: self._name_tab(view))
            view.loadFinished.connect(lambda _ok, view=view: self._pane_moved(view))
            view.loadStarted.connect(lambda view=view: self._loading(view, 1))
            view.loadProgress.connect(lambda percent, view=view: self._loading(view, percent))
            view.loadFinished.connect(lambda _ok, view=view: self._loading(view, 100))
            self.stacks[tab or side].addWidget(view)
            self.panes[key] = view
        return view

    def _bring(self, row: str | None, keys: list[str]) -> None:
        """Put panes on show, the last of `keys` in front, and have everything around them say so."""
        self._reopening = None                             # something is on show now: last time's does not open over it
        if row != self._arranged_for:
            self._capture()                                # how the one going away was arranged
        if row != self.row:
            self._show_status(None)                        # what the strip said was the one going away's
            QTimer.singleShot(0, self._ask_status)         # once it is on show
        # Most recently shown goes last: the one in front, and before it the others on show, in the order they were
        # last in front, so that which you were in before the one in front is not forgotten (see _last_seen).
        behind = set(keys[:-1])
        for key in [key for key in self.panes if key in behind] + keys[-1:]:
            self.panes[key] = self.panes.pop(key)
        self.current = keys[-1]
        self.row = row
        if row is not None and row in self.arrangements:
            self.arrangements[row] = self.arrangements.pop(row)      # and so does its arrangement
        if row is not None and row in self.left_on:
            self.left_on[row] = self.left_on.pop(row)                # and the page its GitHub panel was left on
        if row is not None and row in self.extras:
            self.extras[row] = self.extras.pop(row)                  # and its tabs of your own
        self._arrange()
        self._trim()
        self._note_browser()
        self._refresh_bar()
        self._tell_list()

    def _arrange(self) -> None:
        """Show the panels of what is on show, each with its pane, arranged as they were left.

        Coming to a pull request puts its panels back where they were, and the panel in front is
        brought to the front of its place. With nothing on show, the panels are put away.
        """
        shown = self.shown()
        front = self.tab() or FIRST_PANEL
        moving = self.row != self._arranged_for or self.row is None
        # Hiding what holds the keyboard has Qt pass it on as the Tab key would, and a page handed it
        # that way puts it in its first box. ADS hides a panel that goes behind another as a tab, and
        # all of them while it puts an arrangement back; with nothing on show, all of them go. Anything
        # of the panels' that has the keyboard and may be hidden lets go of it first, and what is in
        # front takes it after.
        self._finish_naming()                              # what was typed for a tab's name is kept
        focused = QApplication.focusWidget()
        handing = (
            focused is not None
            and self.beside.isAncestorOf(focused)
            and (moving or not self.view().isAncestorOf(focused))
        )
        if handing:
            focused.clearFocus()
        self._show_beside()
        self._arranging = True
        self.dock_manager.setUpdatesEnabled(False)          # one change to see, not each step of it
        try:
            if moving:
                kept = self.arrangement_of(self.row) if self.row is not None else ""
                if not (kept and self.dock_manager.restoreState(QByteArray.fromBase64(kept.encode()))):
                    self.dock_manager.restoreState(self._first_arrangement)
                self._place_missing()
                self._arranged_for = self.row
            # An arrangement written down while panels could be turned off can have one closed. It comes
            # back where it was.
            came = [panel for panel in shown if self.docks[panel].isClosed()]
            for panel, dock in self.docks.items():
                if dock.isClosed() == (panel in shown):
                    dock.toggleView(panel in shown)
            self.docks[front].setAsCurrentTab()
            self._fill()
            self._make_room(came)
            self._name_tabs()
        finally:
            self.dock_manager.setUpdatesEnabled(True)
            self._arranging = False
            self._note_places()                     # put back, not dropped: ADS does not say it added them
            self._line_dividers()
            self._place_tabs()
        self.reset_tabs.setEnabled(self.row is not None)     # a page that is no pull request's has only GitHub's tab
        self._name_editor_button()                           # nor a checkout
        if handing:
            self.view().setFocus()

    def _show_beside(self) -> None:
        """Have the panels on show beside the list while something is on show in them, and put away while nothing is.

        With nothing beside it, the list has the window to itself, and so it comes back if it was
        put away. When the panels come again, the divider goes back to where it was.
        """
        wanted = self.current is not None
        if wanted != self.beside.isHidden():
            return                              # already so
        if wanted:
            self.beside.setHidden(False)
            if self._sizes and not self.list.isHidden():
                self._widen_for_panels()
                self.splitter.setSizes(self._sizes)
            return
        if not self.list.isHidden() and self.isVisible():
            self._sizes = self.splitter.sizes()
        self.beside.setHidden(True)
        if self.list.isHidden():
            self.list.setHidden(False)
            self._refresh_list_toggle()

    def _widen_for_panels(self) -> None:
        """Widen the window, the first time the panels come beside the list, to give them the room they last had.

        The list keeps the width it was left at beside the panels, and the panels take what is left
        over. A window that opens narrower than it was when the divider was last placed, put back from
        being maximized, say, or narrowed while the list had it to itself, would leave them a sliver.
        So the first time they come in a run, the window grows to the width the two had together, as
        far as its screen allows: to the right, and to the left as well if there is no more room on
        the right. A window that is maximized or full screen is left as it is, and so is one that is
        wide enough already. After that, the window's size is yours.
        """
        if self._widened or not self.isVisible():
            return
        self._widened = True
        if self.isMaximized() or self.isFullScreen() or not self._sizes:
            return
        short = sum(self._sizes) + self.splitter.handleWidth() - self.splitter.width()
        frame = self.frameGeometry()
        border = frame.width() - self.width()                    # the window manager's frame, if it has one
        room = self.screen().availableGeometry()
        width = min(self.width() + short, room.width() - border)
        if width <= self.width():
            return
        self.resize(width, self.height())
        if frame.left() + width + border > room.right() + 1:
            self.move(max(room.left(), room.right() + 1 - width - border), frame.top())

    def _place_missing(self) -> None:
        """Put back in the window any panel that the arrangement just put back leaves out, as the last tab of GitHub's place.

        An arrangement written down before a panel was added does not have it, and ADS leaves such a panel out of
        the window, to float on its own the moment it is shown.
        """
        home = self.docks[FIRST_PANEL].dockAreaWidget()
        for panel in self.shown():
            dock = self.docks[panel]
            if dock.dockAreaWidget() is not None:
                continue
            if home is None:
                home = self.dock_manager.addDockWidget(ads.DockWidgetArea.CenterDockWidgetArea, dock)
            else:
                self.dock_manager.addDockWidgetTabToArea(dock, home)

    def _fill(self) -> None:
        """Have each panel hold its pane of what is on show, made now for one you can see that has none yet.

        A panel behind another as a tab waits until it comes to the front, with a blank in its
        place: a Claude panel's page starts a terminal, which is not to be done for one nobody
        looks at.
        """
        made = False
        for panel, dock in self.docks.items():
            if self.row is None:
                view = self.panes.get(OTHER) if panel == FIRST_PANEL and self.current == OTHER else None
            else:
                key = self._pane_of(self.row, panel)[0]
                new = key not in self.panes
                elsewhere = not new and self.panes[key].property("row") != self.row      # a session on two pull requests
                if (new or (elsewhere and key.startswith("claude:"))) and not dock.isClosed() and dock.isCurrentTab():
                    self._open(self.row, panel)
                    made = made or new
                view = self.panes.get(key)
            self.stacks[panel].setCurrentWidget(view or self.blanks[panel])
        if made and self.current in self.panes:
            self.panes[self.current] = self.panes.pop(self.current)      # one made just now is not the one in front

    def _make_room(self, panels: list[str]) -> None:
        """Give each panel just opened a fair share of the room, if it came back to next to none.

        A panel comes back where it last was. If that was a place of its own, ADS gives the place
        the size it last had, which for one put back by an arrangement can be a sliver. A place
        that needs room takes it from the others beside it, which keep their sizes relative to
        each other; so does each place that holds it, out to the edge of the panels.
        """
        for panel in panels:
            widget = self.docks[panel].dockAreaWidget()
            while widget is not None and widget is not self.dock_manager:
                splitter = widget.parentWidget()
                if not isinstance(splitter, QSplitter):
                    break
                splitter.refresh()                           # sizes as they are now, with what has just been shown
                sizes = splitter.sizes()
                showing = [index for index in range(splitter.count()) if not splitter.widget(index).isHidden()]
                here = splitter.indexOf(widget)
                total = sum(sizes[index] for index in showing)
                fair = total // max(len(showing), 1)
                if len(showing) > 1 and sizes[here] < fair // 2:
                    rest = total - sizes[here]
                    for index in showing:
                        sizes[index] = fair if index == here else sizes[index] * (total - fair) // max(rest, 1)
                    splitter.setSizes(sizes)
                widget = splitter

    def _note_places(self) -> list:
        """The places the panels are in that were not in them when this was last asked: made or moved there by a drag.

        A place is made when a tab is dragged out of its place. One dragged by its strip, or by its
        only tab, is taken out of the panels and put back in elsewhere.
        """
        places = {
            area.property("place"): area
            for area in (self.dock_manager.dockArea(index) for index in range(self.dock_manager.dockAreaCount()))
        }
        arrived = [area for number, area in places.items() if number not in self._places]
        self._places = set(places)
        return arrived

    def _share_room(self, places: list) -> None:
        """Share the room evenly between each place just dropped and the others in its row or column.

        ADS leaves the sharing to Qt, which goes by the sizes the places had last, and a place dropped
        beside another could take nearly all of the room. The place every pull request starts with has
        the size it was given before the window was on show, a fraction of what it has now. ADS's
        EqualSplitOnInsertion does not cover a panel dragged out of its place to one side of it.
        """
        for place in places:
            splitter = place.parentWidget()
            if not isinstance(splitter, QSplitter):
                continue
            showing = [index for index in range(splitter.count()) if not splitter.widget(index).isHidden()]
            if len(showing) < 2:
                continue
            across = splitter.width() if splitter.orientation() == Qt.Orientation.Horizontal else splitter.height()
            share = max((across - splitter.handleWidth() * (len(showing) - 1)) // len(showing), 1)
            sizes = splitter.sizes()
            for index in showing:
                sizes[index] = share
            splitter.setSizes(sizes)

    def _capture(self) -> None:
        """Note how the panels of the pull request on show are arranged, for when it is next shown.

        Tabs of one place with GitHub in front, as every pull request starts, is nothing to note,
        however big that one place happens to be.
        """
        row = self._arranged_for
        if row is None or self._arranging:
            return
        state = self.dock_manager.saveState()
        arrangement = "" if _unsized(state) == self._first else bytes(state.toBase64()).decode()
        if arrangement != self.arrangement_of(row):
            self._set_arrangement(row, arrangement)

    def _dock_moved(self, *_) -> None:
        """A panel was dropped somewhere new, or a divider moved: that is how this pull request is now arranged.

        A place dropped beside others shares the room evenly with them. A panel that comes into view
        by it has its pane made, and the list hears what you can see now.
        """
        self._watch_splitters()
        self._place_tabs()
        arrived = self._note_places()
        if self._arranging:
            return
        self._settle(arrived)

    def _settle(self, arrived: list) -> None:
        """What follows a drop: the places it made share the room, what came into view has its pane, and it is noted."""
        self._share_room(arrived)
        self._fill()
        self._capture()
        self._refresh_split()
        if self.row is not None and self.visible() != self._told_panels:
            self._tell_list()

    def _dropped(self, source, drop: Drop) -> None:
        """Put a panel dragged by its tab, or a place dragged by its strip, where it was let go: see PanelDrag.

        A panel goes as ADS would have put it, and the window follows that as it followed ADS's drops (see _dock_moved):
        it is the one you are in, and the tab you were in before it comes back to the front of the place it left. A place
        goes as a whole, its tabs in order with the same one in front, its closed tabs still closed. It moves a tab at a
        time, which no one should see the window follow: no pane is made for a tab only passing through the front.
        """
        if not isValid(source) or (drop.place is not None and not isValid(drop.place)):
            return
        sides = {
            "left": ads.DockWidgetArea.LeftDockWidgetArea,
            "right": ads.DockWidgetArea.RightDockWidgetArea,
            "top": ads.DockWidgetArea.TopDockWidgetArea,
            "bottom": ads.DockWidgetArea.BottomDockWidgetArea,
        }
        manager = self.dock_manager

        def put(dock, index: int = -1):
            """Put one panel where it was let go, and say the place it is in now."""
            if drop.kind == "tab":
                return manager.addDockWidgetTabToArea(dock, drop.place, index)
            if drop.kind == "beside":
                return manager.addDockWidget(sides[drop.side], dock, drop.place)
            return manager.addDockWidget(sides[drop.side], dock)

        if isinstance(source, ads.CDockWidget):
            put(source, drop.index)
            return
        opened, front = source.openedDockWidgets(), source.currentDockWidget()
        closed = [dock for dock in source.dockWidgets() if dock.isClosed()]
        if not opened:
            return
        self._arranging = True
        try:
            if drop.kind == "tab":
                into, rest, at = drop.place, opened, drop.index
            else:
                into, rest, at = put(opened[0]), opened[1:], -1
            for offset, dock in enumerate(rest):
                manager.addDockWidgetTabToArea(dock, into, at + offset if at >= 0 else -1)
            for dock in closed:
                manager.addDockWidgetTabToArea(dock, into)
                dock.toggleView(False)                     # ADS opens a tab it moves
            if front is not None:
                front.setAsCurrentTab()
        finally:
            self._arranging = False
        self._watch_splitters()
        self._place_tabs()
        self._note_places()
        self._settle([] if drop.kind == "tab" else [into])

    def _tab_to_split(self):
        """The panel split_right would move: the one with the keyboard, or with the keyboard in none, the one in front.
        None if it is the only tab of its place, or if nothing of a pull request's is on show."""
        if self.row is None:
            return None
        focused = QApplication.focusWidget()
        docks = [self.docks[panel] for panel in self.visible()]
        dock = next((each for each in docks if focused is not None and each.isAncestorOf(focused)), self.docks[self.tab() or FIRST_PANEL])
        place = dock.dockAreaWidget()
        return dock if place is not None and place.openDockWidgetsCount() > 1 else None

    def _refresh_split(self) -> None:
        """Have the key for splitting say whether it can be used just now.

        A Mac's menu bar grays it for a panel alone in its place. Elsewhere nothing shows it grayed, and the key stays
        the window's while a pull request is on show, though it then does nothing: grayed, it would go on to a terminal,
        where it is the key that quits a program.
        """
        self.split_action.setEnabled(self._tab_to_split() is not None if MAC else self.row is not None)

    def split_right(self) -> None:
        """Give the tab you are in a place of its own at the right of the one it is in, as dragging it over that side does.

        It is the one you are in still, with the keyboard if it had it, and the tab you were in before it comes back to the
        front of the place it left: see _dropped. A panel alone in its place has nothing to be split from, and stays.
        """
        self._finish_naming()                       # what was typed for a tab's name is kept
        dock = self._tab_to_split()
        if dock is None or self.panel_drag.dragging:
            return
        if dock.property("panel") != self.tab():
            self.show_row(self.row, dock.property("panel"))      # the keyboard is in it, and another place's was chosen last
        focused = QApplication.focusWidget()
        typing_there = focused is not None and dock.isAncestorOf(focused)
        if typing_there:
            focused.clearFocus()                    # see _arrange: hidden while it held the keyboard, a page would pass it on
        self._dropped(dock, Drop("beside", side="right", place=dock.dockAreaWidget()))
        if typing_there and isValid(focused):
            focused.setFocus()

    def _tab_choosing(self, area) -> None:
        """A tab is about to come to the front of its place. The keyboard lets go of the one it covers, if it has it.

        A place that has been deleted can still say so as it goes, with nothing left to ask about: see _watch_area.
        """
        if self._arranging or not isValid(area):
            return
        going = area.currentDockWidget()
        # Gone already: the tab in front was dragged out of its place. The one that comes forward in its
        # stead is shown, but it is not the one you are in: the one you dragged is. See _bring_back.
        self._left = area if going is None else None
        focused = QApplication.focusWidget()
        if going is not None and focused is not None and going.isAncestorOf(focused):
            self._keyboard_follows = True
            focused.clearFocus()             # see _arrange: hidden while it held the keyboard, a page would pass it on

    def _tab_chosen(self, area) -> None:
        """A tab came to the front of its place: its pane is the one in front now, and the keyboard goes with it.

        A tab that comes to the front for the first time has its pane made now. When the tab in
        front is dragged away, the one you were in before it comes forward in its place: it is
        shown, and the one dragged stays the one in front.
        """
        follows, self._keyboard_follows = self._keyboard_follows, False
        left, self._left = self._left is area, None
        if MAC and isValid(area):
            self._place_tabs()                      # no line beside the tab in front: see _safari_tabs
        if self._arranging or not isValid(area):
            return
        self._finish_naming()                       # another tab chosen: what was typed for one's name is kept
        if left:
            self._bring_back(area)
        dock = area.currentDockWidget()
        panel = dock.property("panel") if dock is not None else None
        if self.row is not None and panel in self.shown():
            key = self._pane_of(self.row, panel)[0]
            fresh = key not in self.panes
            self.stacks[panel].setCurrentWidget(self._open(self.row, panel))
            if key != self.current and not left:
                self.panes[key] = self.panes.pop(key)          # most recently shown goes last
                self.current = key
                self._refresh_bar()
            elif fresh and self.current in self.panes:
                self.panes[self.current] = self.panes.pop(self.current)     # one made just now is not the one in front
            self._tell_list()
            self._capture()
        if follows:
            self.view().setFocus()

    def _bring_back(self, area) -> None:
        """Bring to the front of a place whose tab in front was dragged away the tab you were in most recently of those left.

        ADS brings forward the tab beside the one dragged, whichever that is. A tab is pressed before
        it is dragged, which brings it to the front, so the one you were in before is the one you were
        looking at. Of tabs not yet seen for this pull request, GitHub's comes first, then Claude's,
        as they start. What is brought back is not a tab you chose: the one dragged stays the one you
        are in, and a pane is not made for the tab that was in front only for a moment.
        """
        if self.row is None:
            return
        wanted = self._last_seen([dock for dock in area.openedDockWidgets() if dock.property("panel") in self.shown()])
        if wanted is None or wanted is area.currentDockWidget():
            return
        self._arranging = True
        try:
            wanted.setAsCurrentTab()
        finally:
            self._arranging = False

    def _last_seen(self, docks: list):
        """Of some of the panels of the pull request on show, the one you were in most recently. Of those not yet seen
        for it, GitHub's comes first, then Claude's, as they start, then your tabs in the order you opened them. None of none."""
        recent = list(self.panes)                                   # least recently shown first
        order = self.shown()

        def last_seen(dock) -> tuple[int, int]:
            panel = dock.property("panel")
            key = self._pane_of(self.row, panel)[0]
            return (recent.index(key) if key in self.panes else -1, -order.index(panel))

        return max(docks, key=last_seen, default=None)

    # ------------------------------------------------- tabs of your own

    def _free_tab(self) -> str | None:
        """The panel a new tab of your own for the pull request on show goes in, or None if it has as many as it may."""
        if self.row is None:
            return None
        tabs = self.extras.get(self.row, {})
        return next((panel for panel in EXTRAS if panel not in tabs), None)

    def _refresh_new_tab(self) -> None:
        """Have Ctrl+T and each place's plus say whether a new tab can be opened just now: not for a page that is no pull
        request's, and not for one with as many tabs of your own as it may have."""
        room = self._free_tab() is not None
        self.new_tab_action.setEnabled(room)
        if self.row is not None and not room:
            tip = f"No more tabs: a pull request has at most {MOST_TABS} of your own. Close one to open another"
        else:
            tip = f"New tab ({key_names(keys_for('new tab'))})"
        for plus in self.dock_manager.findChildren(QToolButton, "newTab"):
            plus.setEnabled(room)
            plus.setToolTip(tip)

    def new_tab(self, area=None, *, background: bool = False, take_keyboard: bool = False):
        """Open a browser tab of your own for the pull request on show, and return its pane. None if there is none on
        show, or it has as many tabs as it may.

        The tab is the last of `area`, one of the places of its panels; with none, of the place of the panel in
        front. It is blank, on no page, as a browser's new tab is: a page is loaded into it by whatever asked for it,
        such as a link, or typed into its address, or a bookmark chosen from the list it then shows. Its Home is its pull request's own page. It comes to the front of
        its place, and is the one you are in, unless it is opened in the `background`, as a link does that asks for a
        tab behind the one it is in. With `take_keyboard`, the keyboard goes to its address, to type where to go.
        """
        row, panel = self.row, self._free_tab()
        if row is None or panel is None:
            return None
        if area is None or not isValid(area) or not any(dock.property("panel") in self.shown() for dock in area.openedDockWidgets()):
            area = self.docks[self.tab() or FIRST_PANEL].dockAreaWidget()
        self.extras.setdefault(row, {})[panel] = ""             # the page it is on, once it is on one
        dock, was = self.docks[panel], area.currentDockWidget()
        self._arranging = True
        try:
            self.dock_manager.addDockWidgetTabToArea(dock, area)  # as its last tab
            if dock.isClosed():
                dock.toggleView(True)
            if background and was is not None:
                was.setAsCurrentTab()
        finally:
            self._arranging = False
            self._note_places()
        key, home = self._pane_of(row, panel)
        view = self.pane(key, "github", row=row, tab=panel, home=home)
        view.setProperty("blank", take_keyboard)     # yours to say where it goes: it lists your bookmarks until it is on a page
        self.stacks[panel].setCurrentWidget(view)
        if background:
            self.panes = {key: self.panes.pop(key), **self.panes}   # not yet in front: the least recently shown of all
            self._name_tab(view)
            self._refresh_bar()
        else:
            self.show_row(row, panel)
            if take_keyboard:
                self.browsers[panel].edit_address()
        self._capture()
        self._save_soon.start()
        return view

    def new_tab_here(self) -> None:
        """Open a tab of your own as the last of the place you are in, the keyboard in its address, as Ctrl+T does in a
        browser. With the keyboard in no panel, in the place of the panel in front."""
        focused = QApplication.focusWidget()
        area = None
        for panel in self.shown():
            dock = self.docks[panel]
            if focused is not None and dock.isAncestorOf(focused):
                area = dock.dockAreaWidget()
        self.new_tab(area, take_keyboard=True)

    def open_tab_from(self, view: QWebEngineView, kind) -> QWebEngineView | None:
        """A tab of your own for a link that a browser pane's page asks to open in a new tab or window: Ctrl+click, a
        middle click, "Open link in new tab", or a link that GitHub opens in a new tab itself. Its pane is returned,
        for Qt to load the link into.

        The tab is the last of the place of the pane that asked. One asked for behind (Ctrl+click, a middle click) is
        opened behind; anything else comes to the front. None for a pane that is no pull request's, or one not on show,
        or one with as many tabs as it may have: the link then opens in the pane that asked, as it always did.
        """
        if not isValid(view) or view.property("row") is None or view.property("row") != self.row:
            return None
        dock = self.docks.get(view.property("panel"))
        area = dock.dockAreaWidget() if dock is not None and not dock.isClosed() else None
        background = kind == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab
        return self.new_tab(area, background=background)

    def close_tab_here(self) -> None:
        """Close the tab of your own that has the keyboard, as Ctrl+W closes a browser's tab. With the keyboard anywhere
        else, in one of the five panels or the list, nothing is closed: see _scope_keys."""
        panel = self._own_tab_in()
        if panel is not None:
            self.close_tab(panel)

    def _own_tab_in(self) -> str | None:
        """The tab of your own of the pull request on show that has the keyboard, in its page, its address or its find
        box; None while the keyboard is anywhere else."""
        focused = QApplication.focusWidget()
        tabs = self.extras.get(self.row) if self.row is not None else None
        if focused is None or not tabs:
            return None
        return next((panel for panel in tabs if self.slots[panel].isAncestorOf(focused)), None)

    def close_tab(self, panel: str) -> None:
        """Close a tab of your own of the pull request on show, as its cross, a middle click on it, or Ctrl+W in it asks:
        its page goes, and the tab is forgotten.

        If it was in front of its place, the tab you were in most recently of those left there comes to the front
        instead. If it was the tab you were in, that one is the one you are in now: or if its place had no other, the
        panel you were in most recently of all. The keyboard, if it was in the tab, goes with it.
        """
        row = self.row
        tabs = self.extras.get(row) if row is not None else None
        if not tabs or panel not in tabs:
            return
        dock = self.docks[panel]
        area = dock.dockAreaWidget()
        key = self._pane_of(row, panel)[0]
        was_in = self.current == key
        del tabs[panel]
        if not tabs:
            del self.extras[row]
        self._forget_title(row, panel)              # a tab opened in its panel later is a new tab, with a name of its own
        view = self.panes.pop(key, None)
        typing_there = view is not None and self._has_keyboard(view)
        if typing_there:
            view.clearFocus()          # see _arrange: hidden while it held the keyboard, a page would pass it on
        self._arranging = True
        try:
            dock.toggleView(False)
            left = [each for each in area.openedDockWidgets() if each.property("panel") in self.shown()] if isValid(area) else []
            wanted = self._last_seen(left)
            if wanted is not None and wanted is not area.currentDockWidget():
                wanted.setAsCurrentTab()
        finally:
            self._arranging = False
        if was_in:
            if wanted is None:
                wanted = self._last_seen([self.docks[each] for each in self.shown() if not self.docks[each].isClosed()])
            self.show_row(row, wanted.property("panel") if wanted is not None else FIRST_PANEL)
        else:
            self._fill()
            self._refresh_bar()
            self._tell_list()
        if view is not None:
            self._discard(view, typing_there)
        self._capture()
        self._save_soon.start()

    def _pane_moved(self, view: QWebEngineView) -> None:
        """A pane's page moved on, or finished loading: its strip says so if it is the pane in front there, and its tab, if
        it is a tab of your own, is named for where it is now."""
        browser = self.browsers.get(view.property("panel"))
        if browser is not None and browser.view() is view:
            browser.refresh()
            self._refresh_commands()
        if view.property("panel") in EXTRAS:
            self._name_tab(view)

    def _note_tab_page(self, view: QWebEngineView, address: str) -> None:
        """Note the page a tab of your own has come to, for it to open on again once its pane is gone: to make room for
        other pull requests' panes, or with the window. As for the GitHub panel (see _note_left_on), only a web page is
        noted, and not this app's way to GitHub. It is written down a moment later."""
        row, panel = view.property("row"), view.property("panel")
        tabs = self.extras.get(row)
        if not to_reopen(address, self.base) or not tabs or panel not in tabs or self.panes.get(f"{panel}:{row}") is not view:
            return
        if tabs[panel] != address:
            tabs[panel] = address
            self._save_soon.start()

    def _name_tab(self, view: QWebEngineView) -> None:
        """Name a tab of your own of the pull request on show for the page its pane is on (see tab_name)."""
        panel, row = view.property("panel"), view.property("row")
        if panel in EXTRAS and row == self.row and self.panes.get(f"{panel}:{row}") is view:
            title = view.title()
            self._call_tab(panel, view.url().toString(), title if title != view.url().toString() else "")

    def _name_tabs(self) -> None:
        """Name each tab of your own of the pull request on show: for the page its pane is on, or for one not made yet,
        the page it was left on."""
        for panel, address in self.extras.get(self.row, {}).items() if self.row is not None else ():
            view = self.panes.get(self._pane_of(self.row, panel)[0])
            if view is not None:
                self._name_tab(view)
            else:
                self._call_tab(panel, address)

    def _call_tab(self, panel: str, address: str, title: str = "") -> None:
        """Give a tab of your own the name of its page's bookmark (see Bookmarks.name_for), or else the name tab_name finds
        for its page, and the page's whole title, or its address, as its tooltip. This app's own way to GitHub, passed through on the way to a pull request, is no page of its own yet."""
        if same_site(address, self.base):
            address, title = "", ""
        dock = self.docks[panel]
        own = self.bookmarks.name_for(address) or tab_name(address, self.addresses.get(self.row or "", ""), title)
        dock.setProperty("page_name", own)                 # what an empty name goes back to: see rename_tab
        name = self.tab_titles.get(self.row or "", {}).get(panel) or own
        if dock.windowTitle() != name:
            dock.setWindowTitle(name)
        dock.setTabToolTip(title or address)

    def rename_tab(self, panel: str) -> None:
        """Name a tab of your own of the pull request on show yourself, as a double click on it asks.

        A box takes the place of its name on the tab, with the name in it picked out, to type another over
        it; empty, it says the name of the tab's page, which an empty name goes back to. Enter, or going
        anywhere else, keeps what you typed, and Escape leaves the name as it was: see _renamed. The five
        panels every pull request has keep their own names.
        """
        row = self.row
        if row is None or panel not in self.extras.get(row, {}):
            return
        dock = self.docks[panel]
        tab = dock.tabWidget()
        if tab.findChild(TabNameBox) is not None:
            return                                          # being named already
        name = tab.findChild(QLabel, "dockWidgetTabLabel")
        box = TabNameBox(self._renamed, tab)
        box.setObjectName("tabName")
        box.setProperty("row", row)
        box.setProperty("panel", panel)
        box.setProperty("was", dock.windowTitle())
        box.setText(dock.windowTitle())
        box.setPlaceholderText(dock.property("page_name") or "")
        box.setMaxLength(TAB_TITLE_LONGEST)
        box.setAccessibleName("Name of this tab")
        box.setToolTip("Enter keeps this name. Empty, the tab goes by its page's name again. Escape leaves it as it was")
        if name is not None:
            box.setFont(name.font())
            box.setMinimumWidth(max(name.width(), 120))
            box.setStyleSheet(
                f"QLineEdit {{ border: 1px solid {self._highlight}; border-radius: 3px; padding: 0 3px;"
                " background: palette(base); }"
            )
            layout = tab.layout()
            layout.insertWidget(layout.indexOf(name), box)
            name.hide()
        box.show()                         # now, not a moment later as the layout would: a hidden box cannot take the keyboard
        box.selectAll()
        box.setFocus(Qt.FocusReason.OtherFocusReason)

    def _renamed(self, box: TabNameBox, keep: bool) -> None:
        """Put a tab's name back in place of the box it was being named in, keeping what was typed there if `keep`.

        A name with nothing but spaces in it is none: the tab goes by its page's name again. A name left as it was
        changes nothing, so a tab named for its page, and left so, still follows its page from name to name.
        """
        tab = box.parentWidget()
        name = tab.findChild(QLabel, "dockWidgetTabLabel") if tab is not None else None
        typing_there = box.hasFocus()
        row, panel = box.property("row"), box.property("panel")
        typed = " ".join(box.text().split())
        if tab is not None and tab.layout() is not None:
            tab.layout().removeWidget(box)
        box.hide()
        box.setParent(None)              # no longer the tab's at once, so that the tab can be named again
        box.deleteLater()
        if name is not None:
            name.show()
        if keep and typed != box.property("was") and panel in self.extras.get(row, {}):
            self.set_tab_title(row, panel, typed)
        if typing_there and row == self.row and self.current in self.panes:
            self.view().setFocus()                          # back to the page, as from a browser's own tab name

    def set_tab_title(self, row: str, panel: str, title: str) -> None:
        """Give a tab of your own a name of your own, in place of its page's, or with an empty `title`, take yours away.

        Yours stays as the tab goes from page to page, and from one run of the window to the next. It is
        written down a moment later.
        """
        title = " ".join(title.split())[:TAB_TITLE_LONGEST]
        if panel not in self.extras.get(row, {}):
            return
        if title:
            self.tab_titles.setdefault(row, {})[panel] = title
        else:
            self._forget_title(row, panel)
        if row == self.row:
            self._name_tabs()
        self._save_soon.start()

    def _forget_title(self, row: str, panel: str) -> None:
        named = self.tab_titles.get(row)
        if named is not None and named.pop(panel, None) is not None and not named:
            del self.tab_titles[row]

    def _finish_naming(self) -> None:
        """Keep what was typed in any tab's name box, as going anywhere else does: another tab chosen, another pull request."""
        for box in self.dock_manager.findChildren(TabNameBox):
            box.finish(True)

    def _watch_area(self, area) -> None:
        """Follow a place the panels can be in: which of its tabs is in front, and drags of the whole place by its strip.

        A place the docking library has deleted, such as one emptied by a drag or left behind by another
        pull request's arrangement, can still say its front tab changed after Qt has let go of it. What it
        says then is ignored: asking it anything would fail.
        """
        area.setProperty("place", next(self._place_numbers))
        area.currentChanging.connect(lambda _index, area=area: self._tab_choosing(area))
        area.currentChanged.connect(lambda _index, area=area: self._tab_chosen(area))
        area.titleBar().tabBar().tabMoved.connect(lambda _from, _to: self._place_tabs())
        strip = area.titleBar()
        strip.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)   # its menu is for floating and closing places
        self.panel_drag.watch(strip)
        # A plus just after the place's last tab, as in a browser, that opens a new tab of your own as its last: see
        # new_tab. On a Mac, where the tabs share their bar's width as Safari's do, it is at the bar's end, as there.
        plus = QToolButton()
        plus.setObjectName("newTab")
        plus.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        plus.setAutoRaise(True)
        plus.setAccessibleName("New tab")
        plus.clicked.connect(lambda _checked=False, area=area: self.new_tab(area if isValid(area) else None, take_keyboard=True))
        strip.insertWidget(1, plus)               # after ADS's bar of tabs, which is only as wide as they need
        self._style_tab_buttons(area)
        self._refresh_new_tab()

    def _watch_splitters(self) -> None:
        """Notice the dividers between places being moved, including those of places made since last time."""
        for splitter in self.dock_manager.findChildren(ads.CDockSplitter):
            if not splitter.property("watched"):
                splitter.setProperty("watched", True)
                splitter.splitterMoved.connect(self._dock_moved)
        self._line_dividers()

    def _colour_divider(self) -> None:
        """On a Mac, draw the divider beside the list in the hairline's colour, as the dividers between places are (see
        _mac_panels). Qt draws a divider one pixel wide in the theme's "dark", which a Mac has as a light grey whether
        the desktop is light or dark: a pale line down a dark window. Done again when the desktop goes from light to
        dark, or back."""
        if MAC:
            handle = self.splitter.handle(1)
            palette = handle.palette()
            palette.setColor(QPalette.ColorRole.Dark, _hairline())
            handle.setPalette(palette)

    def _line_dividers(self) -> None:
        """On a Mac, make each divider between places a line, as the one beside the list is (see __init__): those
        made since last time too, as ADS makes them anew when it puts an arrangement back."""
        if MAC:
            for splitter in self.dock_manager.findChildren(ads.CDockSplitter):
                if splitter.handleWidth() != 1:
                    splitter.setHandleWidth(1)

    def _floated(self, _container) -> None:
        """A panel got out of the window, which nothing on offer should allow. It goes back in once it is let go."""
        self._taking_back.start()

    def _take_back(self) -> None:
        """Put every panel that is out of the window back in it, as a tab of the first place there.

        Not while a mouse button is down: it may still be being dragged, and pulling it in mid-drag
        would break the drag. The timer tries again a moment later.
        """
        floating = self.dock_manager.floatingWidgets()
        if floating and QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        self._taking_back.stop()
        home = next(iter(self.dock_manager.openedDockAreas()), None)
        self._arranging = True
        try:
            for container in floating:
                for dock in container.dockWidgets():
                    if home is None:
                        home = self.dock_manager.addDockWidget(ads.DockWidgetArea.CenterDockWidgetArea, dock)
                    else:
                        self.dock_manager.addDockWidgetTabToArea(dock, home)
        finally:
            self._arranging = False
            self._note_places()
        self._capture()

    def _set_arrangement(self, row: str, arrangement: str) -> None:
        """Note how a pull request's panels are arranged, so that they come back so: later in this run, or in the next.

        It is written down a moment later, not at every step of a divider being dragged.
        """
        was = self.arrangements.pop(row, "")
        if arrangement:
            self.arrangements[row] = arrangement                      # most recently shown goes last
        for longest_unseen in list(self.arrangements)[: max(len(self.arrangements) - KEPT_LAYOUTS, 0)]:
            del self.arrangements[longest_unseen]
        if was != arrangement:
            self._save_soon.start()

    def _note_left_on(self, row: str, address: str) -> None:
        """Note the page a pull request's GitHub panel has come to, for it to open on again once its pane is gone.

        Its pull request's own page is where a new pane starts, and so it is forgotten there. A page of this app's
        is passed through on the way to GitHub, and a page that is no web page is no place to open on: those are
        not noted. It is written down a moment later, so that it survives the window being killed.
        """
        if not to_reopen(address, self.base):
            return
        was = self.left_on.pop(row, None)
        if address != self.addresses.get(row):
            self.left_on[row] = address                                # most recently shown goes last
        for longest_unseen in list(self.left_on)[: max(len(self.left_on) - KEPT_LAYOUTS, 0)]:
            del self.left_on[longest_unseen]
        if was != self.left_on.get(row):
            self._save_soon.start()

    def reset_arrangement(self) -> None:
        """Put the panels of the pull request on show back as every pull request starts, as the strip's button asks.

        They become tabs of one place again, in order, with GitHub in front, however they had been
        arranged; that arrangement is forgotten, for this run and the next. Each panel's page is kept
        as it was. The keyboard, if it was in a panel that goes behind another, goes to GitHub's.
        """
        if self.row is None:
            return
        self._set_arrangement(self.row, "")
        # Put back the arrangement it now has, the first, rather than note the one on show as its own.
        self._arranged_for = None
        self.show_row(self.row, FIRST_PANEL)

    def put_panels_away(self) -> None:
        """Put the panels away and give the list the whole window, as the strip's button at its far right and Shift+F9 ask.

        Nothing is closed: the panes of what was on show are kept, as when another row is chosen,
        and choosing its row again brings it back with its panels arranged and its pages as they
        were left. The list comes back if it was put away. The keyboard, if it was in a panel, goes
        to the list. The divider goes back to where it was when the panels next come.
        """
        if self.current is None:
            return
        self._capture()                                    # how its panels are arranged, for when they come back
        self.current = self.row = None
        self._show_status(None)
        self._arrange()
        self._refresh_bar()
        self._tell_list()

    def toggle_list(self, on: bool) -> None:
        """Put the list away, to give the panels its room, or bring it back.

        Not while nothing is beside it: the window would be empty.
        """
        if self.list.isHidden() != on or (not on and self.beside.isHidden()):
            self._refresh_list_toggle()          # already so, or not to be: the button says how it is
            return
        if not on:
            self._sizes = self.splitter.sizes()
            if self._has_keyboard(self.list):
                self.view().setFocus()
        self.list.setHidden(not on)
        if on and self._sizes:
            self.splitter.setSizes(self._sizes)
        self._refresh_list_toggle()

    def _refresh_list_toggle(self) -> None:
        """Have the list's button show whether the list is on show, and say what it will do: hide it, or show it."""
        shown = not self.list.isHidden()
        self.list_toggle.setChecked(shown)
        tip = f"{'Hide' if shown else 'Show'} the list ({key_names(self.list_key.shortcuts())})"
        self.list_toggle.setToolTip(tip)
        self.list_toggle.setStatusTip(tip)
        self.list_key.setText("Hide List" if shown else "Show List")        # as a Mac's View menu says it

    def learn(self, row: str, session: str) -> None:
        """Take a page's word for which review a pull request has, or that it has none.

        What its Claude panel shows follows this: the review's terminal, or the offer to start
        one. A review whose terminal is open here is left where it is whatever is said: a newer
        review may have taken its place on the row, but this is the one you are in the middle of.
        A session that the pull request's Claude panel said was taken off it is not brought back:
        the list has not caught up yet. Only a panel that starts or connects it again does that.
        """
        session = session if SESSION_ID.fullmatch(session or "") else ""
        if session and self.taken_off.get(row) == session:
            return
        shown = self.review.get(row, "")
        if session == shown or (shown and f"claude:{shown}" in self.panes):
            return
        if session:
            self.review[row] = session
        else:
            del self.review[row]
        if row == self.row:
            self.show_row(row)

    def answer(self, address: str, asker: str | None = None) -> None:
        """Do what a page asked for by "going" to an address under /shell/.

        `asker` is the pane the page is in. The list is in none.
        """
        url = urlparse(address)
        asked = {name: values[-1] for name, values in parse_qs(url.query, keep_blank_values=True).items()}
        row = asked.get("id", "")[:300]
        if url.path == LINK_PATH:
            if asker is not None:
                self.follow_link(row, asked.get("url", ""))
        elif url.path == BAR_PATH:
            if asker is None:
                self._list_bar_said(asked.get("said"))      # only the list's own bar counts
        elif url.path == CHANGED_PATH:
            self._pass_on(asker)
        elif url.path == BROWSER_PATH:
            self.open_in_browser(asked.get("url", ""))
        elif not row:
            return
        elif url.path == TABS_PATH:
            self.learn(row, asked.get("session", ""))
        elif url.path == ROW_PATH:
            panel = asked.get("tab") or None
            session = asked.get("session")
            news = False
            gone = None
            if panel == "claude" and session and SESSION_ID.fullmatch(session):
                news = self.review.get(row) != session
                self.review[row] = session        # a review asked for by name is the one to show
                self.taken_off.pop(row, None)
            elif panel == "claude" and session == "":
                gone = self.review.pop(row, None)   # none to show, said by one that knows: the offer to start one
                news = gone is not None
                if gone:
                    self.taken_off[row] = gone
            elif session is not None:
                self.learn(row, session)
            github = asked.get("github", "")
            if asked.get("exact") != "1" and pull_request_at(github) is not None:
                self.addresses[row] = github               # where the row says it is: its GitHub panel starts there
            self.show_row(
                row, panel, address=github if may_show(github, self.base) else None, exact=asked.get("exact") == "1"
            )
            if gone:
                self._drop_session_pane(row, gone)
            if news and asker is not None:
                self._pass_on(asker)              # a review started, or a session connected, from a pane: the list should know

    def open_in_browser(self, address: str) -> None:
        """Open a page in your usual browser, as the list of mentions asks for one not on your list.

        Only GitHub, or this app (which sends a masked one on to GitHub), is opened: a page cannot have this
        window hand anything else to the desktop.
        """
        if may_show(address[:8000], self.base):
            QDesktopServices.openUrl(QUrl(address[:8000]))

    def _drop_session_pane(self, row: str, session: str) -> None:
        """Close the pane of a session that a pull request's Claude panel showed, now that the pull request has none.

        It was taken off the pull request's list: the panel offers to start or connect one instead, as it did at
        first, and nothing of the session is kept behind it. A pane that has moved on to another pull request that
        has the session is that one's, and is left alone.
        """
        key = f"claude:{session}"
        view = self.panes.get(key)
        if view is None or view.property("row") != row or key == self.current:
            return
        typing_there = self._has_keyboard(view)
        del self.panes[key]
        self._discard(view, typing_there)
        self._tell_list()                         # its terminal is no longer open here

    def follow_link(self, row: str, address: str) -> None:
        """Follow a link clicked in a pull request's Claude terminal.

        A link to the pull request on GitHub, or to any page of it (its files, its commits, one
        comment), goes to its GitHub panel, which comes to the front. Anything else opens in a new
        tab of your own, the last of the GitHub panel's place, in front: another page would take
        the pull request's GitHub panel from it. Only a pull request with room for another tab, and
        on show, gets one; for any other, the link opens in your usual browser. Only web addresses
        are followed. Where the pull request is comes from the server; if it has not said yet, it
        is asked, and the link is followed once it answers.
        """
        target = QUrl(address[:8000])
        if not target.isValid() or target.scheme() not in ("http", "https") or not target.host():
            return
        if row and row not in self.addresses:
            request = QNetworkRequest(QUrl(f"{self.base}/pr/{quote(row, safe='')}/status"))
            request.setTransferTimeout(5_000)
            reply = self.network.get(request)
            reply.finished.connect(lambda: self._address_came(reply, row, target))
            return
        self._follow(row, target)

    def _address_came(self, reply: QNetworkReply, row: str, target: QUrl) -> None:
        """Note where a pull request is, as the server said, and follow the link that was waiting on it.

        Should the server not say, the link is taken for one to somewhere else, and opens in your browser.
        """
        reply.deleteLater()
        status = None
        if reply.error() == QNetworkReply.NetworkError.NoError:
            try:
                status = json.loads(bytes(reply.readAll().data()).decode("utf-8"))
            except ValueError:
                status = None
        if isinstance(status, dict) and isinstance(status.get("github"), str):
            self.addresses[row] = status["github"]
        self._follow(row, target)

    def _follow(self, row: str, target: QUrl) -> None:
        address = target.toString()
        pull = self.addresses.get(row, "")
        if row and pull and of_pull_request(address, pull):
            self.show_row(row, FIRST_PANEL, address=address, exact=True)
            return
        tab = self.new_tab(self.docks[FIRST_PANEL].dockAreaWidget()) if row and row == self.row else None
        if tab is not None:
            tab.setUrl(target)
        else:
            QDesktopServices.openUrl(target)

    def _has_keyboard(self, view: QWidget) -> bool:
        """Say whether a widget, or something inside it such as a page, is where typing goes at the moment."""
        focused = QApplication.focusWidget()
        return focused is not None and (focused is view or view.isAncestorOf(focused))

    def _discard(self, view: QWebEngineView, typing_there: bool = False) -> None:
        """Take a pane that is no longer kept out of the window and destroy it.

        `typing_there` says the keyboard was in it. Left to itself, Qt passes the keyboard on
        from a view that goes away as the Tab key would, and a page handed it that way puts
        it in its first box: the list's search, as like as not. It goes to what is now in front.
        """
        if typing_there:
            self.view().setFocus()
        self.stacks[view.property("panel")].removeWidget(view)
        if view.property("side") != "notes":
            _discard(view)
            return
        # Notes are saved a moment after you stop typing. What has not been saved yet is saved now, and then the
        # pane goes; if its page does not answer, it goes a little later all the same.
        self._going[id(view)] = view

        def gone(_saved=None) -> None:
            if self._going.pop(id(view), None) is not None:
                _discard(view)

        view.page().runJavaScript(FLUSH, gone)
        QTimer.singleShot(FLUSH_WAIT, gone)

    def _trim(self) -> None:
        """Close the panes of the pull requests not shown for longest, once more have panes than we keep."""
        recent: dict[str, None] = {}
        for key, view in self.panes.items():           # least recently shown first
            whose = view.property("row") or key
            recent.pop(whose, None)
            recent[whose] = None                       # a pull request is as recent as the latest of its panes
        mine = self.row or self.current
        spare = [whose for whose in recent if whose != mine][: max(len(recent) - self.keep_open, 0)]
        for key in [key for key, view in self.panes.items() if (view.property("row") or key) in spare]:
            self._discard(self.panes.pop(key))

    def _tell_list(self) -> None:
        """Let the list mark the pull request on show and the panels of it you can see, and those with panes kept open behind it."""
        self._told_panels = self.visible() if self.row is not None else []
        state = {
            "row": self.row,
            "tab": self.tab(),
            "panels": self._told_panels,
            "rows": sorted({view.property("row") for view in self.panes.values() if view.property("row")}),
            "terminals": sorted(key.removeprefix("claude:") for key in self.panes if key.startswith("claude:")),
            "review": self.review.get(self.row) if self.row else None,
        }
        self.list.page().runJavaScript(f"window.reviewDocketPanes && window.reviewDocketPanes({json.dumps(state)})")
        self._mark_claude()                       # whether the Claude panel is in view changes whether its tab pulses

    def heard_change(self, address: str) -> None:
        """Note that a GitHub panel's page, at `address`, has sent GitHub a change, to have its pull request fetched again.

        Not at once: GitHub takes a moment over a change, and one thing you do can send several, such as a
        review and its comments, or a merge and then deleting its branch. So it waits until the panels have
        sent nothing for a moment, though for no more than a while however busy they keep. Pages that are
        not of a pull request change nothing on your list.
        """
        pull = pull_request_at(address)
        if pull is None:
            return
        now = time.monotonic()
        if not self._changed:
            self._changes_began = now
        self._changed.add(pull)
        if (now - self._changes_began) * 1000 < CHANGES_WAIT_AT_MOST - CHANGES_SETTLE or not self._changes_settle.isActive():
            self._changes_settle.start()          # from now

    def _fetch_changed(self) -> None:
        """Have the server fetch again each pull request a GitHub panel has changed. It answers in _fetched."""
        changed, self._changed = self._changed, set()
        for repo, number in sorted(changed):
            request = QNetworkRequest(QUrl(f"{self.base}/refresh"))
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/x-www-form-urlencoded")
            request.setTransferTimeout(REFRESH_TIMEOUT)
            reply = self.network.post(request, QByteArray(urlencode({"repo": repo, "number": number}).encode()))
            reply.finished.connect(lambda reply=reply: self._fetched(reply))

    def _fetched(self, reply: QNetworkReply) -> None:
        """Have the pages look again if the server says fetching a pull request changed what they show.

        One not on your list, or one GitHub would not give, changes nothing here: the next sync sees to it.
        """
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            return
        try:
            said = json.loads(bytes(reply.readAll().data()).decode("utf-8"))
        except ValueError:
            return
        if isinstance(said, dict) and said.get("changed") is True:
            self._job_ended()

    def _job_ended(self) -> None:
        """Have the list and the details look now for a job that has just ended on the server, and the strip ask again.

        Each redraws only if the job changed what it shows, and then no more when its own next look finds the job.
        """
        script = "window.reviewDocketJobEnded && window.reviewDocketJobEnded()"
        self.list.page().runJavaScript(script)
        for view in self.panes.values():
            if view.property("side") == "details":       # the details, and Claude panels with no review
                view.page().runJavaScript(script)
        self._ask_status()

    def _pass_on(self, asker: str | None) -> None:
        """Let this app's other pages know that one of them changed something they may be showing."""
        script = "window.reviewDocketChanged && window.reviewDocketChanged()"
        if asker is not None:
            self.list.page().runJavaScript(script)
        for key, view in self.panes.items():
            if key != asker and view.property("side") == "details":       # the details, and Claude panels with no review
                view.page().runJavaScript(script)
        self._ask_status()                        # a lane moved, or a review started: the strip says so

    # ------------------------------------------- a page whose process dies

    def _revive_when_dead(self, view: QWebEngineView) -> None:
        """Have `view` load its page again should the browser process that draws it die.

        Qt loads nothing again by itself: a view whose process has died stays an empty gray pane until you load it
        again yourself, and the list has no way to. That is how the list was left once its page ran out of memory.
        """
        view.page().renderProcessTerminated.connect(lambda status, code, view=view: self._page_died(view, status, code))

    def _page_died(self, view: QWebEngineView, status, code: int) -> None:
        """Load again the page of a view whose process has died: at once, or, if it died within REVIVE_GAP of being
        loaded again for that last time, once REVIVE_GAP has gone by since. A process that ended as it was meant to,
        or a view on its way out of the window, is left alone."""
        if self._released or status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            return
        if not self._still_ours(view):
            return
        now = time.monotonic() * 1000
        last = view.property("revived")
        wait = max(0, round(last + REVIVE_GAP - now)) if isinstance(last, (int, float)) else 0
        whose = "The list's" if view is self.list else f"The {view.property('panel') or 'other'} panel's"
        how = status.name.removesuffix("TerminationStatus").lower()
        when = f" in {math.ceil(wait / 1000)} s" if wait else ""
        # Into the journal, for a window opened from the desktop, beside Chromium's own lines on why it died.
        print(f"{whose} page has died ({how}, code {code}); loading it again{when}.", file=sys.stderr, flush=True)
        QTimer.singleShot(wait, self, lambda view=view: self._revive(view))

    def _revive(self, view: QWebEngineView) -> None:
        if self._released or not self._still_ours(view):
            return
        view.setProperty("revived", time.monotonic() * 1000)
        view.reload()

    def _still_ours(self, view: QWebEngineView) -> bool:
        """Whether `view` is still one of this window's: the list, or a pane it keeps, not one it has let go of."""
        return isValid(view) and (view is self.list or any(kept is view for kept in self.panes.values()))

    # ----------------------------------------------------- spelling

    def _read_dictionaries(self) -> None:
        """Write your words out as a dictionary, and have the pages check against it and the English one from here on.

        Chromium reads the dictionaries when the list of them changes, and only then: so it is first given none of yours.
        """
        there = spelling.fill(self._dictionaries, self.words.words())
        self.profile.setSpellCheckLanguages(there[:1])
        self.profile.setSpellCheckLanguages(there)

    def add_to_menu(self, view: QWebEngineView, menu) -> None:
        """Add to a pane's right-click menu: for a misspelled word, after the corrections, to have it be right from now on;
        and for a word of yours that is picked out, to take it back."""
        asked = view.lastContextMenuRequest()
        if asked is None:
            return
        wrong, picked = asked.misspelledWord(), asked.selectedText().strip()
        if spelling.a_word(wrong):
            says, does = f"Add \u201c{wrong}\u201d to your dictionary", lambda: self.words.add(wrong)
        elif picked in self.words.words():
            says, does = f"Remove \u201c{picked}\u201d from your dictionary", lambda: self.words.remove(picked)
        else:
            return
        teach = QAction(says.replace("&", "&&"), menu)          # one & would be a key to press
        teach.triggered.connect(lambda _checked=False: self._teach(does))
        after_corrections = next((each for each in menu.actions() if each.isSeparator()), None) if asked.spellCheckerSuggestions() else None
        first = after_corrections or next(iter(menu.actions()), None)
        menu.insertAction(first, teach)
        if after_corrections is None and first is not None:
            menu.insertSeparator(first)

    def _teach(self, change) -> None:
        """Change your words, and have every page that is open go by them."""
        change()
        self._read_dictionaries()
        for after in CHECK_AGAIN_AFTER:
            QTimer.singleShot(after, self, self._check_again)

    def _check_again(self) -> None:
        if not self._released:
            for view in self.panes.values():
                if view.property("side") in ("github", "notes"):
                    view.page().runJavaScript(CHECK_AGAIN, QWebEngineScript.ScriptWorldId.ApplicationWorld)

    # ------------------------------------------- while a page comes in

    def _tint(self, view: QWebEngineView, side: str) -> None:
        """Have an empty view show the colour its page is about to be, not a white sheet."""
        view.setProperty("side", side)
        scheme = "dark" if _is_dark() else "light"
        terminal = scheme if self.terminal_theme == "auto" else self.terminal_theme
        blank = TERMINAL_BLANK[terminal] if side == "claude" else BLANK[side][scheme]
        view.page().setBackgroundColor(QColor(blank))

    def _scheme_changed(self, _scheme) -> None:
        """Tint the window and its pages again once the desktop has gone from light to dark, or back: see __init__."""
        self._retint.start()

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        """Tint the window and its pages again when the desktop gives it other colors: see __init__."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_retint"):     # not while it is being made
            self._retint.start()
        elif event.type() == QEvent.Type.ActivationChange and self._draws_title:
            self.update(0, 0, self.width(), self._title_bar_height())           # its title, fainter behind another app's

    def _tint_all(self) -> None:
        """Have the window and its pages follow the desktop from light to dark, or back.

        The pages are told as well. On Linux, Qt WebEngine gives an open page the desktop's setting
        only when the page's settings change: otherwise a page stays as it was until it is loaded
        again, which would lose your place, and anything half typed. Setting one of the profile's
        settings counts, even to what it already is, and every page then hears that the desktop has
        changed, just as in a browser.
        """
        if self._released:
            return
        settings = self.profile.settings()
        nudge = QWebEngineSettings.WebAttribute.ShowScrollBars
        settings.setAttribute(nudge, settings.testAttribute(nudge))
        for view in (self.list, *self.panes.values()):
            self._tint(view, view.property("side"))
        self._style_browsing()
        self._style_strip()                         # the list's page says its own new colours when it changes
        self._colour_divider()
        # ADS loads its style sheet anew when the desktop goes from light to dark, and perhaps only once
        # this has run: lay this window's additions over it after that.
        QTimer.singleShot(0, self._style_docks)

    def _style_strip(self) -> None:
        """The strip is the colour of the list's page, with its words' colour and the line under it that its
        top bar has, so the two read as one band across the window, whatever the desktop's own colours. Its
        buttons are pictures on the strip itself, as the list's bar's are on the bar, with a rounded square
        behind one only while the pointer is on it, and a darker one while it is pressed. The list's button is
        a switch, but one that needs no look of its own for being on: whether the list is on show is there to
        see beside it. The times are a step quieter than the words before them, as on the row."""
        bar = self._list_bar
        around = bar["background"] if bar else QApplication.palette().color(QPalette.ColorRole.Window)
        words = bar["ink"] if bar and bar["ink"] else QApplication.palette().color(QPalette.ColorRole.WindowText)
        dark = around.lightness() < 128
        self.strip.setStyleSheet(
            f"#strip {{ background: {bar['background'].name()}; border-bottom: 1px solid {bar['rule'].name()}; }}" if bar else ""
        )
        on, over = (around.lighter(170), around.lighter(135)) if dark else (around.darker(115), around.darker(106))
        button = (
            "QToolButton { padding: 4px 6px; margin: 3px 2px; border: 0; border-radius: 4px; background: transparent; }"
            f"QToolButton:hover {{ background: {over.name()}; }}"
            f"QToolButton:pressed {{ background: {on.name()}; }}"
        )
        self.list_toggle.setStyleSheet(button)
        self.list_toggle.setIcon(_symbols({"list": _sidebar(words)})["list"])
        self.open_editor.setStyleSheet(button)
        self.open_editor.setIcon(_code(words))
        self.reset_tabs.setStyleSheet(button)
        self.reset_tabs.setIcon(_tabs_reset(words))
        self.close_panels.setStyleSheet(button)
        self.close_panels.setIcon(_symbols({"panels": _sidebar(words, right=True)})["panels"])
        self.reason.setStyleSheet(f"color: {words.name()};")
        self.times.setStyleSheet(f"color: rgba({words.red()}, {words.green()}, {words.blue()}, 0.7);")
        quiet = QColor(words)
        quiet.setAlphaF(0.7)
        self._draw_watching(quiet)
        if MAC and bar:
            self._title_band, self._title_ink = bar["background"], QColor(words)
            self.update(0, 0, self.width(), self._title_bar_height())      # the band alone

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        """On a Mac, the band behind the title bar: see __init__."""
        super().paintEvent(event)
        top = self._title_bar_height()
        if top <= 0 or (self._title_band is None and not self._draws_title):
            return
        band, painter = QRect(0, 0, self.width(), top), QPainter(self)
        if self._title_band is not None:
            painter.fillRect(band, self._title_band)
        if self._draws_title:
            painter.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.TitleFont))
            painter.setPen(self._title_ink)
            painter.setOpacity(TITLE_STRENGTH["dark" if _is_dark() else "light"][0 if self.isActiveWindow() else 1])
            painter.drawText(band.translated(0, -1), Qt.AlignmentFlag.AlignCenter, self.windowTitle())
        painter.end()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        """On a Mac, take the place of the title bar's own title, which would keep clicks on it from this window: they
        would neither move it nor zoom it. See mousePressEvent. The band has the same words, drawn by paintEvent."""
        super().showEvent(event)
        self._draws_title = hide_title(self)

    def _title_bar_height(self) -> int:
        """How much of the top of this window is under a Mac's title bar: none elsewhere, or before the window is shown."""
        handle = self.windowHandle()
        return handle.safeAreaMargins().top() if MAC and handle else 0

    def _on_title_bar(self, event) -> bool:
        left = event.button() == Qt.MouseButton.LeftButton
        return left and not self.isFullScreen() and event.position().y() < self._title_bar_height()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        """On a Mac, have a press on the title bar move the window.

        A title bar with no background, over a page that goes up under it (see __init__), gets no clicks of its own:
        they come here, and unless this window acts on them it can be neither dragged nor zoomed by its title bar.
        """
        if self._on_title_bar(event) and self.windowHandle().startSystemMove():
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt's naming)
        """On a Mac, have a double click on the title bar do what System Settings says it does: see mousePressEvent."""
        if not self._on_title_bar(event):
            super().mouseDoubleClickEvent(event)
            return
        event.accept()
        does = title_bar_double_click()
        if does == "Minimize":
            self.showMinimized()
        elif does != "None":
            self._zoom_window()

    def _zoom_window(self) -> None:
        """A Mac's Zoom: fill the screen, or go back to the size before."""
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _draw_watching(self, colour: QColor) -> None:
        """The binoculars for a pull request you only watch: 16 pixels beside words of 14, as on the list's row,
        and as much bigger as the list's zoom makes the strip's words."""
        pixels = self.reason.font().pixelSize()
        side = round(pixels * 16 / 14) if pixels > 0 else 16
        self.watching.setPixmap(_binoculars(colour).pixmap(QSize(side, side), self.devicePixelRatioF()))

    def _list_bar_said(self, said) -> None:
        """Take the list's page's word for its top bar: its height in its own pixels, and its colours.

        The page says so when it is shown, and again whenever its bar changes: when it wraps onto
        another line as the list narrows, and when the page goes from light to dark. Anything it
        could not say leaves the strip as it was.
        """
        try:
            bar = json.loads(said) if isinstance(said, str) and said else None
        except ValueError:
            return
        if not isinstance(bar, dict):
            return
        height, background, rule = bar.get("height"), _css_colour(bar.get("background")), _css_colour(bar.get("rule"))
        if isinstance(height, bool) or not isinstance(height, (int, float)) or not 0 < height < 1000 or background is None:
            return
        font = bar.get("font")
        font = font if isinstance(font, (int, float)) and not isinstance(font, bool) and 4 <= font <= 200 else None
        self._list_bar = {
            "height": height, "background": background, "rule": rule or background, "ink": _css_colour(bar.get("ink")), "font": font,
        }
        self._fit_strip()

    def _fit_strip(self) -> None:
        """Make the strip as tall on the screen as the list's top bar is, its words as big as the bar's, and its
        colours the list's.

        The page measures its bar and its words in its own pixels, which the list's zoom makes bigger or
        smaller on the screen. Its buttons are sized to the height it is given, so they fit it however small.
        A page that did not say how big its words are leaves the strip's at the desktop's own size.
        """
        if self._list_bar is None:
            return
        height = max(round(self._list_bar["height"] * self.zoom["list"]), STRIP_LEAST)
        self.strip.setFixedHeight(height)
        if self._list_bar["font"]:
            pixels = max(round(self._list_bar["font"] * self.zoom["list"]), 6)
            for label in (self.reason, self.times):
                font = label.font()               # the reason keeps its bold
                font.setPixelSize(pixels)
                label.setFont(font)
        picture = max(12, min(round(height * 0.36), 26))
        for button in (self.list_toggle, self.open_editor, self.reset_tabs, self.close_panels):
            button.setIconSize(QSize(picture, picture))
        self._style_strip()

    def _ask_status(self) -> None:
        """Ask the server where the pull request on show stands. The answer comes to _status_came."""
        self._status_asked += 1
        if self.row is None:
            self._show_status(None)
            return
        request = QNetworkRequest(QUrl(f"{self.base}/pr/{quote(self.row, safe='')}/status"))
        request.setTransferTimeout(10_000)
        reply = self.network.get(request)
        asked, row = self._status_asked, self.row
        reply.finished.connect(lambda: self._status_came(reply, asked, row))

    def _status_came(self, reply: QNetworkReply, asked: int, row: str) -> None:
        """Show what the server said, unless it was asked about something no longer on show, or asked again since.

        It also says which review the pull request has, which the window takes as it would the
        list's word: the Claude panel follows it even while the list is put away. A pull request
        no longer tracked says nothing; any other failure leaves what was said, to be asked again.
        """
        reply.deleteLater()
        if asked != self._status_asked or row != self.row:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            if reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) == 404:
                self._show_status(None)
            return
        try:
            status = json.loads(bytes(reply.readAll().data()).decode("utf-8"))
        except ValueError:
            return
        if not isinstance(status, dict):
            return
        self._show_status(status)
        if isinstance(status.get("github"), str):
            self.addresses[row] = status["github"]       # for telling a link to it from any other
            self._name_tabs()                            # and its own pages from any others, in your tabs' names
        if isinstance(status.get("review"), str):
            self.learn(row, status["review"])

    def _show_status(self, status: dict | None) -> None:
        """Say in the strip where the pull request on show stands, and for how long, in words. Nothing while unknown."""
        def said(name: str) -> str:
            value = (status or {}).get(name)
            return value if isinstance(value, str) else ""

        self.status = {name: said(name) for name in ("reason", "said", "watching")} if status else None
        self.reason.setText(said("reason"))
        self.times.setText(said("said"))
        watching = said("watching")
        self.watching.setVisible(bool(watching))
        self.watching.setToolTip(f"Watching. {watching}" if watching else "")
        self.editor = {name: said(name) for name in ("editor", "checkout")}
        self.editor["name"] = self.editor.pop("editor")
        self._name_editor_button()
        claude = (status or {}).get("claude")
        self.claude = (
            {name: claude.get(name) if isinstance(claude.get(name), str) else "" for name in ("kind", "label", "sentence", "panel")}
            if isinstance(claude, dict) else None
        )
        self._mark_claude()

    def _name_editor_button(self) -> None:
        """Say on the strip's editor button what it will do for the pull request on show, and grey it while the server
        is opening that one's checkout already, or while nothing is on show."""
        name = self.editor["name"]
        checkout = self.editor["checkout"]
        opening = self.row is not None and self.row in self._opening
        if opening:
            tip = f"Opening in {name or 'your editor'}…" if checkout else f"Checking out and opening in {name or 'your editor'}…"
        elif not name:
            tip = "Open this pull request's checkout in your editor"           # until the server says more
        elif checkout:
            tip = f"Open in {name}: this pull request's checkout, {checkout}"
        else:
            tip = f"Check out and open in {name}: this pull request has no checkout yet, so one is made first"
        self.open_editor.setAccessibleName(f"Open in {name or 'editor'}")
        self.open_editor.setToolTip(tip)
        self.open_editor.setStatusTip(tip)
        self.open_editor.setEnabled(self.row is not None and not opening)

    def open_checkout(self) -> None:
        """Have the server open the checkout of the pull request on show in your editor, checking it out first if need be.

        The first checkout in a repository clones it, which can take some minutes, so the button is greyed until the
        server answers, for that pull request only. If it could not be opened, a box says why.
        """
        row = self.row
        if row is None or row in self._opening:
            return
        request = QNetworkRequest(QUrl(f"{self.base}/pr/{quote(row, safe='')}/editor"))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/x-www-form-urlencoded")
        request.setRawHeader(b"Accept", b"application/json")
        reply = self.network.post(request, QByteArray())
        self._opening.add(row)
        self._name_editor_button()
        reply.finished.connect(lambda: self._checkout_opened(reply, row))

    def _checkout_opened(self, reply: QNetworkReply, row: str) -> None:
        """Take the button back from greyed once the server has opened the checkout, or say why it could not."""
        reply.deleteLater()
        self._opening.discard(row)
        if self._released:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            said = bytes(reply.readAll().data()).decode("utf-8", "replace").strip()
            QMessageBox.warning(self, APP_NAME, said[:600] or "The checkout could not be opened: the app did not answer.")
        if row == self.row:
            self._name_editor_button()
            self._ask_status()                       # where the checkout is, now that it has one

    def _mark_claude(self) -> None:
        """Mark the Claude tab with what the session on the row of the pull request on show is doing, and say it
        in the row's words when the pointer rests on the tab. A session that makes a guide marks the Guide tab.

        A session at work pulses only while its panel is out of sight: in view, the terminal, or the guide as it is
        written, shows as much itself. Any other mark stays in view as well. One that waits on you goes once you have
        looked at the session, as the row's does.
        """
        claude = self.claude or {}
        panel = "guide" if claude.get("panel") == "guide" else "claude"
        if panel != self._marked_panel:
            self._marked = None                       # the other tab has nothing to say any more
            self._draw_mark()
            self.docks[self._marked_panel].setTabToolTip("")
            self._marked_panel = panel
        marked = MARKS.get(claude.get("kind", ""))
        if marked == "busy" and panel in self.visible():
            marked = None
        if marked != "busy":
            self._pulse.stop()
        elif marked != self._marked:
            self._pulse_step = 0
            self._pulse.start()
        self._marked = marked
        self._draw_mark()
        label, sentence = claude.get("label", ""), claude.get("sentence", "")
        joined = " " if label.endswith(("?", "!", ".")) else ". "
        self.docks[panel].setTabToolTip(joined.join(filter(None, (label, sentence))))

    def _draw_mark(self) -> None:
        """Give the Claude tab, or the Guide tab, its mark as it is now, at this step of its pulse if it has one.

        The mark is drawn at the right of a square as big as a tab's icon, next to the name. While it has one, the
        tab gives up as much of its padding as is empty to the left of the mark, so the mark starts where the other
        tabs' names do. With none, the tab has no icon and its full padding, as the other tabs do: an empty square
        there looked like a name out of line. The tab is narrower then, so the tabs after it move over as a mark
        comes and goes.

        The padding is the tab's own style sheet, not a rule on a property in the dock manager's: polishing the tab
        again once the property changes leaves its padding as it was, while a style sheet of its own lays it out anew.
        """
        dock = self.docks[self._marked_panel]
        sheet = ""
        if self._marked is None:
            dock.setIcon(QIcon())
        else:
            words = QApplication.palette().color(QPalette.ColorRole.WindowText)
            words.setAlphaF(BEHIND)                   # as the name of a tab behind another: a pulse is only ever on one
            strength = 1.0
            if self._marked == "busy":
                strength = 0.625 + 0.375 * math.cos(2 * math.pi * self._pulse_step / PULSE_STEPS)
            dock.setIcon(_mark(self._marked, words, _is_dark(), strength, self._mark_colours))
            icon = QApplication.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize)
            if not MAC:                               # a Mac's tabs share their bar evenly, their names in the middle
                sheet = f"ads--CDockWidgetTab {{ padding-left: {max(TAB_PADDING - round(icon * (1 - MARK_SHARE)), 0)}px; }}"
        tab = dock.tabWidget()
        if tab.styleSheet() != sheet:                 # only as the mark comes or goes, not at every step of a pulse
            tab.setStyleSheet(sheet)

    def _step_pulse(self) -> None:
        self._pulse_step = (self._pulse_step + 1) % PULSE_STEPS
        self._draw_mark()

    def _ask_sessions(self) -> None:
        """Ask the server whether any Claude session has changed. The answer comes to _sessions_came."""
        request = QNetworkRequest(QUrl(f"{self.base}/sessions/status"))
        request.setTransferTimeout(10_000)
        reply = self.network.get(request)
        reply.finished.connect(lambda: self._sessions_came(reply))

    def _sessions_came(self, reply: QNetworkReply) -> None:
        """Have the strip ask again where the pull request on show stands if a session has changed since last time:
        the mark on its Claude tab may say something else now. Then ask again later, sooner while a session is at
        work. A server that cannot say is asked again in a while."""
        reply.deleteLater()
        if self._released:
            return
        moving = False
        said = None
        if reply.error() == QNetworkReply.NetworkError.NoError:
            try:
                said = json.loads(bytes(reply.readAll().data()).decode("utf-8"))
            except ValueError:
                said = None
        if isinstance(said, dict) and isinstance(said.get("version"), str):
            moving = said.get("moving") is True
            if self._sessions_seen is not None and said["version"] != self._sessions_seen and self.row is not None:
                self._ask_status()
            self._sessions_seen = said["version"]
        self._sessions_soon.start(SESSIONS_EVERY[moving])

    def _loading(self, view: QWebEngineView, percent: int) -> None:
        """Note how far a pane has got with loading, and show it if that pane is the one in the GitHub panel."""
        view.setProperty("loading", percent)
        browser = self.browsers.get(view.property("panel"))
        if browser is not None and browser.view() is view:
            browser.show_progress()

    # -------------------------------------------------------------- zoom

    def _keep_zoom(self, view: QWebEngineView, side: str) -> None:
        """Give a view its side's remembered zoom, keep it there, and notice when you change it."""
        view.setZoomFactor(self.zoom[side])
        # A page can come up at its own size again after loading. Put ours back if it has.
        view.loadFinished.connect(lambda _ok, view=view, side=side: self._apply_zoom(view, side))
        view.page().zoomFactorChanged.connect(lambda factor, view=view, side=side: self._noticed_zoom(view, side, factor))
        self.pinches.watch(view)

    def _apply_zoom(self, view: QWebEngineView, side: str) -> None:
        """Bring one view to its side's zoom, if it is not there already."""
        if abs(view.zoomFactor() - self.zoom[side]) > 0.004:
            self._zooming = True
            try:
                view.setZoomFactor(self.zoom[side])
            finally:
                self._zooming = False

    def _noticed_zoom(self, view: QWebEngineView, side: str, factor: float) -> None:
        """A view's zoom changed without the keys below or a pinch: Ctrl and the wheel."""
        if self._zooming or view.page().isLoading():
            return        # our own doing, or a page settling as it loads: not a choice of yours
        self._set_zoom(side, factor)

    def swiped(self, view: QWebEngineView, angle: float) -> None:
        """Go back in a GitHub pane swiped to the right, and forward in one swiped to the left, as Safari does.

        Only a GitHub pane goes anywhere: this app's own pages have nothing to go back to. See Pinches.
        """
        if view.property("side") != "github":
            return
        if round(angle) % 360 == 0:
            view.back()
        elif round(angle) % 360 == 180:
            view.forward()

    def pinch(self, view: QWebEngineView, change: float) -> None:
        """Zoom the kind of view a pinch is over by one step of the pinch: `change` is how much bigger, 0.1 for a tenth.

        A pinch comes as many small steps, each too small to change a zoom kept to hundredths. What it
        has come to is kept unrounded, and carried on from while the zoom is still what it made it.
        """
        side = view.property("side")
        if side not in self.zoom:
            return
        start = self.zoom[side]
        if self._pinched is not None and abs(_a_zoom(self._pinched) - start) < 0.004:
            start = self._pinched
        self._pinched = min(max(start * (1 + change), ZOOM_STEPS[0]), ZOOM_STEPS[-1])
        self._set_zoom(side, self._pinched, soon=True)

    def zoom_side(self) -> str:
        """What the zoom keys act on: the list or the panel you last clicked or typed in, else the pane in front."""
        focused = QApplication.focusWidget()
        if focused is not None:
            if focused is self.list or self.list.isAncestorOf(focused):
                return "list"
            for panel, slot in self.slots.items():
                if slot.isAncestorOf(focused):
                    return self.stacks[panel].currentWidget().property("side") or (FIRST_PANEL if panel in EXTRAS else panel)
        return self.side()

    def step_zoom(self, steps: int, side: str | None = None) -> None:
        """Zoom one side a step in (1) or out (-1), or back to the page's own size (0)."""
        side = side or self.zoom_side()
        now = self.zoom[side]
        if steps == 0:
            wanted = 1.0
        elif steps > 0:
            wanted = next((step for step in ZOOM_STEPS if step > now + 0.004), ZOOM_STEPS[-1])
        else:
            wanted = next((step for step in reversed(ZOOM_STEPS) if step < now - 0.004), ZOOM_STEPS[0])
        self._set_zoom(side, wanted)

    def _set_zoom(self, side: str, factor: float, *, soon: bool = False) -> None:
        """Make `factor` the zoom of a whole side, remember it, and say what it now is.

        With `soon`, for the many steps of a pinch, it is written down a moment after the last of them.
        """
        factor = _a_zoom(factor)
        changed = abs(factor - self.zoom[side]) > 0.004
        self.zoom[side] = factor
        for view in (self.list, *self.panes.values()):
            if view.property("side") == side:
                self._apply_zoom(view, side)
        if changed:
            if soon:
                self._save_soon.start()
            else:
                self._save_state(layout=False)
            QToolTip.showText(QCursor.pos(), f"{SIDES[side]}: {round(factor * 100)}%", self, QRect(), 1500)
        if side == "list":
            self._fit_strip()                       # the list's bar is bigger or smaller on the screen now: so is the strip

    # ------------------------------------------------ beside the list

    def _beside(self) -> QWidget:
        """Everything beside the list: a strip over the panels, which are ADS tabs.

        The strip has the list's button, then where the pull request on show stands and for how
        long, as its row in the list says them, then a button that puts its panels back as they
        started, and at the far end one that puts the panels away.
        """
        strip = self.strip = QWidget()
        strip.setObjectName("strip")
        strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(strip)
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(0)

        # The list's own button: a picture of a window with its side pane, the way a sidebar is shown and
        # hidden elsewhere on the desktop, with F9, GNOME's key for it (⌃⌘S on a Mac, Finder's). It is for the whole
        # window, not one pull request, and so it is at the very start of the strip, ahead of everything about the pull
        # request on show. The keyboard stays where it was when it is used.
        self.list_toggle = QToolButton()
        self.list_toggle.setCheckable(True)
        self.list_toggle.setChecked(True)
        self.list_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list_toggle.setAutoRaise(True)
        self.list_toggle.setIconSize(QSize(18, 18))
        self.list_toggle.setAccessibleName("List")
        self.list_toggle.toggled.connect(self.toggle_list)
        row.addWidget(self.list_toggle)
        self.list_key = self._command("Hide List", self.list_toggle.click, "list")
        row.addSpacing(10)

        # Where the pull request on show stands, in bold, then how long it has waited and since anyone acted, in
        # words: what its row in the list says, so the strip says it with the list put away. Squeezed, the first is
        # cut short before the second.
        # Binoculars before it for a pull request you only watch, as before the row's sentence in the list.
        self.watching = QLabel()
        self.watching.setContentsMargins(0, 0, 6, 0)
        self.watching.hide()
        row.addWidget(self.watching)
        self.reason = Elided()
        font = self.reason.font()
        font.setBold(True)
        self.reason.setFont(font)
        row.addWidget(self.reason, 1)
        row.addSpacing(16)
        self.times = Elided()
        self.times.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        row.addWidget(self.times)
        row.addSpacing(8)

        # The pull request's checkout, opened in your editor: </>, the picture programmers know code by. It is for the
        # pull request on show, as Reset tabs is, so it is beside that; a browser panel's own strip is for its page. The
        # keyboard stays where it was: the editor opens in a window of its own.
        self.open_editor = QToolButton()
        self.open_editor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_editor.setAutoRaise(True)
        self.open_editor.setIconSize(QSize(18, 18))
        self.open_editor.clicked.connect(self.open_checkout)
        row.addWidget(self.open_editor)

        # A way back to the panels as every pull request starts: tabs of one place, in order, GitHub in front.
        # A picture of those tabs with an arrow going back round, so that it is not taken for the GitHub
        # panel's reload just below. It is for the pull request on show, and the keyboard stays where it was.
        self.reset_tabs = QToolButton()
        self.reset_tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reset_tabs.setAutoRaise(True)
        self.reset_tabs.setIconSize(QSize(18, 18))
        self.reset_tabs.setAccessibleName("Reset tabs")
        self.reset_tabs.setToolTip(
            "Reset tabs: put this pull request's GitHub, Claude, Details, and Notes back as tabs of one place, GitHub in front,"
            " with your own tabs after them"
        )
        self.reset_tabs.setStatusTip(self.reset_tabs.toolTip())
        self.reset_tabs.clicked.connect(self.reset_arrangement)
        row.addWidget(self.reset_tabs)

        # At the very end: a window with a pane down its right side, the list's button turned round, that puts the
        # panels away and gives the list the whole window, as Shift+F9 does. Not a cross, which closes a tab of your own
        # (see _closable), as Ctrl+W does. Nothing of the pull request's is closed: its row brings it back as it was
        # left. It is for the panels as a whole, not one pull request, and the keyboard stays where it was, unless that
        # was in the panels.
        self.close_panels = QToolButton()
        self.close_panels.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_panels.setAutoRaise(True)
        self.close_panels.setIconSize(QSize(18, 18))
        self.close_panels.setAccessibleName("Close panels")
        self.close_panels.setToolTip(
            f"Close panels ({key_names(keys_for('close panels'))}): give the list the whole window."
            " The pull request is kept as it is, to come back to from its row"
        )
        self.close_panels.setStatusTip(self.close_panels.toolTip())
        self.close_panels.clicked.connect(self.put_panels_away)
        row.addWidget(self.close_panels)
        self._style_strip()

        # The panels are tabs of ADS's, in a dock manager of their own, so that arranging them cannot move
        # the list. Its settings are for the whole program, and must be set before it is made.
        flag = ads.CDockManager.eConfigFlag
        ads.CDockManager.setConfigFlags(
            flag.AlwaysShowTabs                    # a panel alone in its place still has a tab to drag it by
            | flag.EqualSplitOnInsertion           # a panel dropped beside another shares the room evenly with it
            | flag.OpaqueSplitterResize            # the pages follow a divider as it moves
            | flag.DragPreviewShowsContentPixmap   # what is being dragged looks like what it is
            | flag.XmlCompressionEnabled           # a pull request's arrangement is then a few hundred bytes
        )   # and nothing else: no close button on a tab, no buttons on a place for floating or closing it, nor any
            # double click that floats
        side = QWidget()
        self.dock_manager = ads.CDockManager(side)
        self.docks: dict[str, ads.CDockWidget] = {}
        # The panels are dragged by this window, not ADS, and go where they are let go: see PanelDrag.
        self.drop_preview = DropPreview(self.dock_manager, self._accents)
        self.panel_drag = PanelDrag(self.dock_manager, self.docks, self.drop_preview, self._dropped, self)
        self.dock_manager.dockAreaCreated.connect(self._watch_area)
        self.dock_manager.dockAreasAdded.connect(self._dock_moved)
        self.dock_manager.dockAreasRemoved.connect(self._dock_moved)
        self.dock_manager.floatingWidgetCreated.connect(self._floated)
        self.tab_clicks = TabClicks(self.close_tab, self.rename_tab, self)
        first_place = None
        # The five panels every pull request has, and then a panel for each tab of your own that one may have. Those
        # are closed until a pull request has the tab: each pull request's tabs of your own are its own, as its other
        # panels' pages are, and a panel is shown for the one on show. They wait as closed tabs after Notes, for a
        # pull request whose panels are arranged as they start to have its tabs there, in the order they were opened.
        self._arranging = True
        try:
            for panel in (*PANELS, *EXTRAS):
                dock = ads.CDockWidget(self.dock_manager, PANELS.get(panel, "New tab"))
                dock.setObjectName(f"panel-{panel}")                # how ADS's record of the arrangement knows it
                dock.setProperty("panel", panel)
                content = self._browser_panel(panel) if panel == FIRST_PANEL or panel in EXTRAS else self.stacks[panel]
                dock.setWidget(content, ads.CDockWidget.eInsertMode.ForceNoScrollArea)   # a page scrolls itself
                dock.setFeatures(NO_FEATURES)
                tab = dock.tabWidget()
                tab.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)     # its menu is for floating and closing
                tab.setProperty("panel", panel)
                self.panel_drag.watch(tab)
                if panel in EXTRAS:
                    self._closable(dock)
                centre = ads.DockWidgetArea.CenterDockWidgetArea
                if first_place is None:
                    first_place = self.dock_manager.addDockWidget(centre, dock)
                else:
                    self.dock_manager.addDockWidget(centre, dock, first_place)
                if panel in EXTRAS:
                    dock.toggleView(False)
                self.docks[panel] = dock
            self.docks[FIRST_PANEL].setAsCurrentTab()
        finally:
            self._arranging = False
        # The GitHub panel's strip, by the names it has always had.
        github = self.browsers[FIRST_PANEL]
        self.bar, self.address, self.progress, self.rule, self.finder = github.bar, github.address, github.progress, github.rule, github.finder
        self._style_browsing()
        # Tabs of one place, in order, GitHub in front: where every pull request starts.
        self._first_arrangement = self.dock_manager.saveState()
        self._first = _unsized(self._first_arrangement)
        self.slots: dict[str, QWidget] = dict(self.docks)
        self._watch_splitters()
        self._style_docks()

        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(strip)
        layout.addWidget(self.dock_manager, 1)
        return side

    def _closable(self, dock) -> None:
        """Give a tab of your own its cross, which closes it, as a middle click on the tab does (see TabClicks), and Ctrl+W in it.

        ADS's own close button is not used: its picture is set by ADS's style sheet, a dark grey that a dark desktop
        all but hides, and ADS sets it again whenever the tab is polished. This one is drawn as the strip's buttons are.
        """
        tab = dock.tabWidget()
        panel = dock.property("panel")
        tab.setProperty("panel", panel)
        closer = QToolButton(tab)
        closer.setObjectName("closeTab")
        closer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        closer.setAutoRaise(True)
        closer.setAccessibleName("Close tab")
        closer.setToolTip(f"Close this tab ({key_names(keys_for('close tab'))})")
        closer.clicked.connect(lambda _checked=False, panel=panel: self.close_tab(panel))
        layout = tab.layout()
        layout.insertWidget(layout.count() - 1, closer)     # after the name, before the room at the tab's end
        tab.installEventFilter(self.tab_clicks)

    def _style_tab_buttons(self, area=None) -> None:
        """Draw the plus of each place, or of one, and the cross of each tab of your own, as the strip's buttons are drawn:
        pictures in the color of the names of the tabs behind, with a rounded square behind one only while the pointer
        is on it. Done again when the desktop goes from light to dark."""
        words = QApplication.palette().color(QPalette.ColorRole.WindowText)
        quiet = QColor(words)
        quiet.setAlphaF(BEHIND)
        tint = f"{words.red()}, {words.green()}, {words.blue()}"
        sheet = (
            "QToolButton { border: 0; border-radius: 4px; padding: 3px; margin: 0 2px; background: transparent; }"
            f"QToolButton:hover:enabled {{ background: rgba({tint}, 0.12); }}"
            f"QToolButton:pressed:enabled {{ background: rgba({tint}, 0.2); }}"
        )
        within = area.titleBar() if area is not None else self.dock_manager
        for plus in within.findChildren(QToolButton, "newTab"):
            plus.setIcon(_plus(quiet))
            plus.setIconSize(QSize(16, 16))
            plus.setStyleSheet(sheet)
        if area is None:
            for panel in EXTRAS:
                closer = self.docks[panel].tabWidget().findChild(QToolButton, "closeTab")
                closer.setIcon(_cross(quiet))
                closer.setIconSize(QSize(12, 12))
                closer.setStyleSheet(sheet)

    def _style_docks(self) -> None:
        """ADS's own look, with tabs a size up and the one in front of each place plain to see.

        Each tab is taller, its name larger and a little heavier, with as much room after it as
        before it, up to the line at the tab's end as from the line at the end of the one before.
        ADS's own layout leaves more room after a name than before it (see _room_around_name),
        so the padding after is that much less than the padding before. The one in front stands
        a step apart from the strip it is in and is underlined in the theme's highlight, as the
        switches once were. ADS dims the names behind it to the theme's "light" colour, which in
        a dark theme is all but the background; here they are the words' own colour, a little
        faded. This is laid over ADS's style sheet, and laid over again whenever ADS loads it anew.

        The Claude tab's mark is drawn again here, in the new colors: see _draw_mark.
        """
        own = self.dock_manager.styleSheet().split(OWN_STYLE)[0]
        if MAC:
            self.dock_manager.setStyleSheet(own + OWN_STYLE + self._safari_tabs() + self._mac_panels())
            self._place_tabs()
            self._draw_mark()
            self._style_tab_buttons()
            return
        palette = QApplication.palette()
        words = palette.color(QPalette.ColorRole.WindowText)
        around = palette.color(QPalette.ColorRole.Window)
        front = around.lighter(135) if around.lightness() < 128 else around.darker(106)
        size = round(QApplication.font().pointSizeF() * 1.12, 1)
        before, after = _room_around_name(self.docks[FIRST_PANEL].tabWidget())       # one that never has an icon
        self.dock_manager.setStyleSheet(
            own
            + OWN_STYLE
            + f"ads--CDockWidgetTab {{ min-height: 30px; padding: 0 {max(TAB_PADDING + before - after, 0)}px 0 {TAB_PADDING}px;"
            " border-style: solid; border-color: palette(dark); border-width: 0 1px 2px 0; border-bottom-color: transparent; }"
            + f' ads--CDockWidgetTab[activeTab="true"] {{ background: {front.name()}; border-bottom-color: {self._highlight}; }}'
            # No padding on the name itself: ADS sizes it by its words alone, and padding would cut them off.
            + f" ads--CDockWidgetTab QLabel {{ font-size: {size}pt; font-weight: 600;"
            f" color: rgba({words.red()}, {words.green()}, {words.blue()}, {BEHIND}); }}"
            + ' ads--CDockWidgetTab[activeTab="true"] QLabel { color: palette(window-text); }'
        )
        self._draw_mark()
        self._style_tab_buttons()

    def _safari_tabs(self) -> str:
        """On a Mac, each place's tabs as Safari draws its own, in a bar of their own a step darker than the window.

        The tabs are ADS's, not a tab bar of Qt's, since they are what a panel is dragged by; so they are drawn to
        look like Safari's. They share the bar's width evenly (see _place_tabs), each name in the middle of its tab
        in the desktop's own type. The tab in front is a rounded pill a step lighter than the bar, its name in the
        words' own colour; the others are only their names, a little fainter, with a hairline between each and the
        next, and a pill of their own, fainter still, under the pointer. There is no line beside the tab in front,
        nor after the last: which tabs those are is said by _place_tabs. Only colours follow from that, never
        sizes: polishing a tab again once it changes would leave its size as it was.

        ADS's row of tabs is a scroll area, and Qt fills what a scroll area scrolls with the window's colour: the bar
        showed only where that row was not, a band down its left end and a box round the plus at its right, and a
        tab's pill under the pointer all but vanished into the window's colour. The row is clear, so the bar is
        behind every tab.
        """
        palette = QApplication.palette()
        around = palette.color(QPalette.ColorRole.Window)
        words = palette.color(QPalette.ColorRole.WindowText)
        dark = _is_dark()
        bar = around.darker(125) if dark else around.darker(108)
        front = around.lighter(140) if dark else _blend(around, QColor("white"), 0.85)
        over = _blend(bar, front, 0.5)
        divider = _blend(bar, words, 0.2)
        font = QApplication.font()
        return (
            f"ads--CDockAreaTitleBar {{ background: {bar.name()}; padding: 0 {SAFARI_TAB_GAP * 2}px; }}"
            # A style sheet cannot reach a scroll area's viewport, which takes the scroll area's colours.
            " ads--CDockAreaTabBar, #tabsContainerWidget { background: transparent; }"
            f" ads--CDockWidgetTab {{ min-height: {SAFARI_TAB_HEIGHT}px; margin: 4px {SAFARI_TAB_GAP}px; padding: 0 10px;"
            f" background: transparent; border: 0; border-right: 1px solid {divider.name()}; border-radius: 0; }}"
            ' ads--CDockWidgetTab[divided="false"] { border-right-color: transparent; }'
            f" ads--CDockWidgetTab:hover {{ background: {over.name()}; border-right-color: transparent;"
            f" border-radius: {SAFARI_ROUNDING}px; }}"
            f' ads--CDockWidgetTab[activeTab="true"] {{ background: {front.name()}; border-right-color: transparent;'
            f" border-radius: {SAFARI_ROUNDING}px; }}"
            f" ads--CDockWidgetTab QLabel {{ font-size: {font.pointSizeF()}pt; font-weight: normal;"
            f" color: rgba({words.red()}, {words.green()}, {words.blue()}, {BEHIND}); }}"
            f' ads--CDockWidgetTab[activeTab="true"] QLabel {{ color: {words.name()}; }}'
        )

    def _mac_panels(self) -> str:
        """On a Mac, each panel behind its tabs with the window's colour, and a hairline above it; the dividers between
        places are hairlines too, as the one beside the list is (see _colour_divider); and the places reach right up to
        the strip over them.

        ADS colours the first two with the theme's "dark", which a Mac has as a light grey whether the desktop is light
        or dark: a band of it showed wherever a panel showed through, such as between the GitHub panel's strip and its
        page. Its dividers are the theme's "light", a line paler than the bars of tabs it parts on a dark desktop. And
        it leaves a pixel of the window's colour over the top place, a line between the strip and the tabs' bar.
        """
        window = QApplication.palette().color(QPalette.ColorRole.Window)
        line = _hairline().name()
        return (
            f" ads--CDockWidget {{ background: {window.name()}; border-color: {line}; }}"
            f" ads--CDockContainerWidget ads--CDockSplitter::handle {{ background: {line}; }}"
            " ads--CDockContainerWidget > QSplitter { padding: 0; }"
        )

    def _place_tabs(self) -> None:
        """On a Mac, have each place's tabs share the width of its bar evenly, as Safari's do, and tell each whether a line
        follows it: not the tab in front, nor the one before it, nor the last (see _safari_tabs). Done again whenever tabs
        move, come or go, or another comes to the front, since ADS lays a place's bar out anew when it puts an arrangement
        back.

        ADS keeps its tabs to the left of their bar, with room after them: here the tabs, not the room, are given the
        width.
        """
        if not MAC:
            return
        for area in self.dock_manager.findChildren(ads.CDockAreaWidget):
            title = area.titleBar()
            bar = title.tabBar()
            if bar.sizePolicy().horizontalPolicy() != QSizePolicy.Policy.Expanding:
                bar.setSizePolicy(QSizePolicy.Policy.Expanding, bar.sizePolicy().verticalPolicy())
            row = title.layout()
            if row.stretch(row.indexOf(bar)) != 1:
                row.setStretch(row.indexOf(bar), 1)
            # The tabs, not the room after them. By index and by tab, never by the layout's own items: they are not Qt
            # objects, so Qt cannot say when ADS deletes one, and a Python object kept for one could later stand for
            # whatever else is made where it was.
            inner = bar.widget().layout()
            every = [bar.tab(index) for index in range(bar.count())]
            of_tabs = {inner.indexOf(tab) for tab in every}
            for index in range(inner.count()):
                wanted = 1 if index in of_tabs else 0
                if inner.stretch(index) != wanted:
                    inner.setStretch(index, wanted)
            tabs = [tab for tab in every if not tab.isHidden()]
            front = next((index for index, tab in enumerate(tabs) if tab.isActiveTab()), -1)
            for index, tab in enumerate(tabs):
                divided = "false" if index in (front, front - 1, len(tabs) - 1) else "true"
                if tab.property("divided") != divided:
                    tab.setProperty("divided", divided)
                    tab.style().unpolish(tab)
                    tab.style().polish(tab)
                    tab.update()

    def _browsing_commands(self) -> None:
        """The window's commands for getting about in a browser panel, with their keys: see LINUX_KEYS and MAC_KEYS.

        Each browser panel's strip has buttons of its own for these (see Browser). The keys act on the browser panel
        you are in, or were last in (see browser), and only while you are not typing in a terminal, or in your notes,
        or reading the details; see _scope_keys. On a Mac they are the menu bar's items too.
        """
        self._keys: list[tuple[QAction, list[QKeySequence]]] = []

        def command(text: str, tip: str, run, name: str | None = None) -> QAction:
            made = self._command(text, run, name)
            if name:
                made.setToolTip(f"{tip} ({key_names(made.shortcuts())})")
                self._keys.append((made, made.shortcuts()))
            else:
                made.setToolTip(tip)
            return made

        self.back = command("Back", "Back", lambda: self._browse("back"), "back")
        self.forward = command("Forward", "Forward", lambda: self._browse("forward"), "forward")
        self.reload = command("Reload", "Reload", lambda: self._browse("reload"), "reload")
        self.home = command("Home", "Back to this pull request's own page", self.go_home, "home")
        self.outside = command("Open in browser", "Open this page in your usual browser", self._open_outside)
        # The key for the strip's button at its far right, which puts the panels away and closes nothing.
        self.close_panels_action = command(
            "Close panels", "Close panels: give the list the whole window", self.put_panels_away, "close panels"
        )
        # A browser's key for closing a tab, for a tab of your own with the keyboard in it: see close_tab_here.
        self.close_tab_action = command("Close tab", "Close this tab", self.close_tab_here, "close tab")
        # A new tab of your own, as a tab's plus makes one: see new_tab_here.
        self.new_tab_action = command("New tab", "New tab", self.new_tab_here, "new tab")
        # The tab you are in, given a place of its own to the right, as dragging it there does: see split_right.
        self.split_action = command("Split right", "Put this tab in a place of its own to the right", self.split_right, "split right")
        # Chrome's keys for finding in the page and for typing an address. They are a browser panel's only while the
        # keyboard is in it, as the page is all they are for. Finding is a guide's as well: see _guide_you_are_in.
        self.find_action = command("Find", "Find in this page", self.open_find, "find")
        self.address_action = command("Address", "Type an address to go to", self.edit_address, "address")
        # So is Chrome's key for bookmarking the page, as the star in the address does.
        self.bookmark_action = command("Bookmark", "Bookmark this page", self.bookmark_page, "bookmark")
        self._panel_keys = (self.address_action, self.bookmark_action)
        self._finding_again: tuple[QAction, ...] = ()       # a Mac's Find Next and the rest: see _mac_menus

    def _browser_panel(self, panel: str) -> Browser:
        """A browser panel's content: GitHub's, or a tab of your own. See Browser."""
        browser = Browser(
            panel, self.stacks[panel], self._highlight, self._went_typed, self.bookmarks,
            lambda address: to_reopen(address, self.base), self._bookmark_name,
        )
        self.browsers[panel] = browser
        return browser

    def _went_typed(self) -> None:
        """An address typed in a strip was gone to: the strip says so."""
        self._refresh_bar()

    def _style_browsing(self) -> None:
        """Draw every browser panel's strip as Chrome's (see Browser.restyle), and give the window's commands the same
        pictures, for a Mac's menu bar. Done again when the desktop goes from light to dark, for the color of its words."""
        words = self.palette().color(QPalette.ColorRole.ButtonText)
        for browser in self.browsers.values():
            browser.restyle(words, self._highlight)
        for name, icon in _symbols(_browsing(words)).items():
            getattr(self, name).setIcon(icon)

    def browser(self) -> Browser:
        """The browser panel the window's keys for browsing act on: the one you are in; or else the one you were last
        in, if you can still see it; or else GitHub's."""
        focused = QApplication.focusWidget()
        if focused is not None:
            for browser in self.browsers.values():
                if browser.isAncestorOf(focused):
                    return browser
        if self._last_browser in self.visible():
            return self.browsers[self._last_browser]
        return self.browsers[FIRST_PANEL]

    def _note_browser(self) -> None:
        """Note the browser panel you are in, if you are in one: the one the pane in front is in, or the one with the keyboard."""
        focused = QApplication.focusWidget()
        for panel, browser in self.browsers.items():
            if focused is not None and browser.isAncestorOf(focused):
                self._last_browser = panel
                return
        if self.current in self.panes and self.view().property("panel") in self.browsers:
            self._last_browser = self.view().property("panel")

    def _refresh_bar(self) -> None:
        """Make each browser panel's strip describe its own pane, and the window's commands the one they act on."""
        for browser in self.browsers.values():
            browser.refresh()
        self._refresh_commands()

    def _refresh_commands(self) -> None:
        """Have the window's commands say whether they can be used just now, on the browser panel they act on."""
        view = self.browser().view()
        browsing = view is not None
        self.back.setEnabled(browsing and view.history().canGoBack())
        self.forward.setEnabled(browsing and view.history().canGoForward())
        self.reload.setEnabled(browsing)
        self.home.setEnabled(browsing and bool(view.property("home")))
        self.outside.setEnabled(browsing)
        for made in (self.find_action, *self._finding_again):
            made.setEnabled(browsing or self._guide_you_are_in() is not None)
        self.address_action.setEnabled(browsing)
        self.bookmark_action.setEnabled(self.browser().can_bookmark())
        self.close_panels_action.setEnabled(self.current is not None)
        self.close_tab_action.setEnabled(self._own_tab_in() is not None)
        self._refresh_new_tab()
        self._refresh_split()
        self._scope_keys()

    def _focus_moved(self, _old, new) -> None:
        for browser in self.browsers.values():
            browser.namer.focus_moved(new)
        self._note_browser()
        self._refresh_commands()

    def _scope_keys(self) -> None:
        """Give the window's keys only where they cannot be meant for the page you are in.

        In a terminal every key but one is Claude Code's: Shift+F9, Ctrl+T, F5, Ctrl+R and the Alt arrows included.
        The one is the key that splits a tab off to the right, since Claude's is a tab often wanted beside another,
        and Claude Code has no use for the key. The details, the guide and the notes are each one page of this app, with
        nothing to go back to or reload; there Shift+F9 still puts the panels away, Ctrl+T opens a new tab, and
        the tab can be split off. Ctrl+L and Ctrl+D are a browser panel's only while the keyboard is in
        it: its page, its address, or its find box. So is Ctrl+F, which is the guide's too while that has the keyboard.
        Ctrl+W is a tab of your own's only while the keyboard is in it: anywhere else it is nothing's,
        so that a hand used to closing a browser's tab with it does nothing it did not mean to.
        The strips' buttons work whatever has the keyboard.

        On a Mac the window's keys are the Command key's, which a terminal has no use for: its Control
        keys are Claude Code's whatever the window does. So there a terminal is as the details are, and
        ⇧⌃⌘S puts the panels away from it.
        """
        focused = QApplication.focusWidget()
        inside = self._pane_you_are_in()
        side = inside.property("side") if inside is not None else None
        in_terminal = side == "claude"
        # The details, the guide or the notes, or a Claude panel with no review; or a tab's name being typed: the keys are
        # the page's, and some are for typing.
        in_details = side in ("details", "guide", "notes") or isinstance(focused, TabNameBox)
        anywhere = (self.close_panels_action, self.new_tab_action, self.split_action)
        for action, keys in self._keys:
            if action is self.close_tab_action:
                off = self._own_tab_in() is None
            elif action in self._panel_keys:
                off = side != "github"
            elif action is self.find_action or action in self._finding_again:
                off = side not in ("github", "guide")
            elif in_terminal and not MAC:
                off = action is not self.split_action
            else:
                off = (in_details or in_terminal) and action not in anywhere
            wanted = [] if off else keys
            if action.shortcuts() != wanted:
                action.setShortcuts(wanted)

    def _pane_you_are_in(self) -> QWidget | None:
        """What is on show in the panel that has the keyboard: a pane, or what a panel has with none. None outside of them all."""
        focused = QApplication.focusWidget()
        for panel, slot in self.slots.items():
            if focused is not None and slot.isAncestorOf(focused):
                return self.stacks[panel].currentWidget()
        return None

    def _guide_you_are_in(self) -> QWebEngineView | None:
        """The guide that has the keyboard, if one has. It finds by itself, in a box of its own that is as the GitHub panel's:
        a page's own find would see only the step that is on show, and nothing that is closed in it. See guide.js."""
        inside = self._pane_you_are_in()
        return inside if isinstance(inside, QWebEngineView) and inside.property("side") == "guide" else None

    def _find_in_guide(self, what: str) -> bool:
        """Have the guide you are in find: "open", "next", "previous", or "selection". False if you are in none."""
        guide = self._guide_you_are_in()
        if guide is not None:
            guide.page().runJavaScript(f"window.reviewDocketFind && window.reviewDocketFind({json.dumps(what)})")
        return guide is not None

    def go_home(self) -> None:
        """Take the browser panel you are in back to its pull request's own page, wherever it has wandered."""
        self.browser().go_home()

    def _browse(self, how: str) -> None:
        """Go back or forward, or reload, in the browser panel you are in."""
        self.browser()._browse(how)

    def _open_outside(self) -> None:
        self.browser().open_outside()

    def edit_address(self) -> None:
        """Take the keyboard to the address of the browser panel you are in, all of it picked out, to type another over it."""
        self.browser().edit_address()

    def bookmark_page(self) -> None:
        """Open the box that bookmarks the page of the browser panel you are in, or changes its bookmark."""
        self.browser().bookmark()

    def _bookmark_name(self, browser: Browser) -> str:
        """The name to offer for the bookmark of a browser panel's page: yours for the tab, if you named it; or else the
        page's title, or for a page of GitHub's, the first part of it; or for a page with none, what its tab goes by."""
        view = browser.view()
        address, title = view.url().toString(), view.title()
        yours = self.tab_titles.get(self.row or "", {}).get(browser.panel)
        if yours:
            return yours
        if not title or title == address or address.endswith(title):        # a page with no title says its address there
            return tab_name(address, self.addresses.get(self.row or "", ""))
        return title.split(" · ")[0] if urlparse(address).hostname in ("github.com", "www.github.com") else title

    def _bookmarks_changed(self) -> None:
        """A bookmark was added, renamed, or removed: every panel's star and list say so, and the tabs that go by one."""
        for browser in self.browsers.values():
            browser.bookmarks_changed()
        self._name_tabs()

    def open_find(self) -> None:
        """Open the find box over the page of the browser panel you are in, or the guide's own if you are in that, or take the
        keyboard back to it if it is open."""
        if self._find_in_guide("open"):
            return
        browser = self.browser()
        if browser.view() is not None:
            browser.finder.open_on(browser.view())

    def find_again(self, backward: bool = False) -> None:
        """Go to the next match in the page of the browser panel you are in of what was last looked for, or the one
        before: ⌘G and ⇧⌘G on a Mac. With the find box closed, it opens again, and finds its words on the page from the
        top. With nothing looked for yet, it opens, to type in."""
        if self._find_in_guide("previous" if backward else "next"):
            return
        browser = self.browser()
        view, finder = browser.view(), browser.finder
        if view is None:
            return
        if not finder.field.text() or finder.view is not view or finder.isHidden():
            finder.open_on(view)
        else:
            finder.find(backward=backward)

    def use_selection_for_find(self) -> None:
        """Look for the words picked out in the page of the browser panel you are in, or in the guide, as ⌘E does on a Mac: ⌘G then goes to the next."""
        if self._find_in_guide("selection"):
            return
        browser = self.browser()
        view = browser.view()
        picked = view.selectedText().strip() if view is not None else ""
        if picked:
            browser.finder.field.setText(picked)       # found as it is typed there, if the box is open on this page

    # ------------------------------------- the window's commands, and a Mac's menu bar

    def _command(self, text: str, run, command: str | None = None) -> QAction:
        """One of the window's commands, with its keys on this computer if it has any (see keys_for).

        Its keys work wherever the keyboard is in the window, unless _scope_keys takes them away. A page,
        or a box, keeps the keys it types or edits with while you are typing in it.
        """
        made = QAction(text, self)
        made.triggered.connect(run)
        if command:
            made.setShortcuts(keys_for(command))
            made.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            self.addAction(made)
        return made

    def _mac_menus(self) -> None:
        """The menu bar a Mac app has at the top of the screen, with the window's commands and their keys.

        Only on a Mac: elsewhere the window has no menu bar, and is the list and its panels edge to edge.
        The commands are the ones the window has anyway, so a key and its menu item are one thing, and
        an item whose command cannot be used just then is greyed, as its button is. Qt moves About to
        the menu named after the app, beside the Hide and Quit it puts there itself.
        """
        bar = self.menuBar()
        self.address_action.setText("Open Location…")
        self.new_tab_action.setText("New Tab")
        self.split_action.setText("Split Right")
        self.outside.setText("Open in Browser")
        self.close_panels_action.setText("Close Panels")
        self.close_tab_action.setText("Close Tab")
        self.find_action.setText("Find…")
        self.bookmark_action.setText("Bookmark Page…")
        self.reload.setText("Reload Page")

        file = bar.addMenu("File")
        file.addActions([self.new_tab_action, self.address_action, self.outside])
        file.addSeparator()
        file.addActions([self.close_tab_action, self.close_panels_action])

        edit = bar.addMenu("Edit")
        self.edits = {}
        for how, (text, *_ways) in EDITS.items():
            if how == "cut":
                edit.addSeparator()
            self.edits[how] = self._command(text, lambda _checked=False, how=how: self.edit(how), how)
            edit.addAction(self.edits[how])
        edit.addSeparator()
        edit.addAction(self.find_action)
        # A Mac's keys for finding again: the GitHub panel's and the guide's, as Find is, only while the keyboard is in one.
        self._finding_again = (
            self._command("Find Next", lambda: self.find_again(), "find next"),
            self._command("Find Previous", lambda: self.find_again(backward=True), "find previous"),
            self._command("Use Selection for Find", self.use_selection_for_find, "use selection"),
        )
        for made in self._finding_again:
            self._keys.append((made, made.shortcuts()))
            edit.addAction(made)

        view = bar.addMenu("View")
        view.addActions([self.list_key, self.split_action])
        view.addSeparator()
        view.addAction(self.reload)
        view.addSeparator()
        view.addActions([self.actual_size, self.zoom_in, self.zoom_out])

        go = bar.addMenu("Go")                     # as Finder has it; Safari's is History
        go.addActions([self.back, self.forward, self.home])
        go.addSeparator()
        go.addAction(self.bookmark_action)

        window = bar.addMenu("Window")
        window.addAction(self._command("Minimize", self.showMinimized, "minimize"))
        window.addAction(self._command("Zoom", self._zoom_window))

        help_menu = bar.addMenu("Help")
        help_menu.addAction(self._command(f"{APP_NAME} Help", lambda: QDesktopServices.openUrl(QUrl(HELP))))
        about = self._command(f"About {APP_NAME}", self._about)
        about.setMenuRole(QAction.MenuRole.AboutRole)
        help_menu.addAction(about)
        # Qt moves this one to the app's menu too, as Settings…
        self.settings_action = self._command("Settings…", self.open_settings, "settings")
        self.settings_action.setMenuRole(QAction.MenuRole.PreferencesRole)
        self.settings_action.setEnabled(self.config_path is not None)
        file.addAction(self.settings_action)

    def edit(self, how: str) -> None:
        """Undo, redo, cut, copy, paste or select all (see EDITS) in whatever has the keyboard: a box of the window's own, or a page.

        While you type in a page, or in a box, it keeps these keys for itself, so the Edit menu's keys only come
        here from the rest of a page: to copy what you picked out of its words, say, or to pick out all of them.
        Chosen from the menu, the command is done wherever the keyboard is.
        """
        _text, method, page_action = EDITS[how]
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            getattr(focused, method)()
            return
        while focused is not None and not isinstance(focused, QWebEngineView):
            focused = focused.parentWidget()
        if focused is not None:
            focused.page().triggerAction(page_action)

    def open_settings(self) -> None:
        """Open the configuration file in the Mac's own text editor, for its Settings item.

        The settings are that file, with each one explained in it. Review Docket reads it as it starts, so
        what you change there takes effect when you next open the window.
        """
        if self.config_path is not None:
            QProcess.startDetached("open", ["-t", str(self.config_path)])

    def _about(self) -> None:
        try:
            which = f" {version('review-docket')}"
        except PackageNotFoundError:
            which = ""
        QMessageBox.about(
            self, f"About {APP_NAME}", f"{APP_NAME}{which}\n\nTrack the pull requests you review, write, or watch."
        )

    # ------------------------------- remembering the layout and the zoom

    def _read_state(self) -> dict:
        try:
            kept = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return kept if isinstance(kept, dict) else {}

    def _restore(self) -> None:
        try:
            geometry = QByteArray.fromBase64(self._kept["geometry"].encode())
            sizes = [int(size) for size in self._kept["splitter"]]
        except (KeyError, TypeError, ValueError, AttributeError):
            sizes = None
        if not (sizes and len(sizes) == 2 and min(sizes) > 0 and self.restoreGeometry(geometry)):
            screen = QApplication.primaryScreen().availableGeometry()
            self.resize(int(screen.width() * 0.92), int(screen.height() * 0.9))
            sizes = self.divided(self.width())
        # Where the divider goes once something is beside the list. Until then the list has the window to itself,
        # and so it is never put away to begin with, whatever it was left as.
        self._sizes = sizes
        self.splitter.setSizes(sizes)

    def divided(self, width: int) -> list[int]:
        """Where the divider goes in a window this wide until it is moved: the list's share of it, and the panels the rest."""
        across = width - self.splitter.handleWidth()
        return [round(across * LIST_SHARE), across - round(across * LIST_SHARE)]

    def reopen(self) -> None:
        """Open the pull request that was beside the list when the window last closed, with the panel that was in front.

        The server is asked first whether it is still on the list. One that has left it since, merged
        or closed say, is not opened, and the list has the window to itself, as it does the first time
        the window opens; so it does if the server cannot say. Anything opened before the server
        answers is left on show.
        """
        if self._reopening is None:
            return
        request = QNetworkRequest(QUrl(f"{self.base}/pr/{quote(self._reopening[0], safe='')}/status"))
        request.setTransferTimeout(10_000)
        reply = self.network.get(request)
        reply.finished.connect(lambda: self._reopen_came(reply))

    def _reopen_came(self, reply: QNetworkReply) -> None:
        """Open the pull request from last time, now that the server has said whether it is still on the list.

        What the server says includes which review the pull request has, so that a Claude panel in
        front shows its terminal at once and not the offer to start one. The keyboard stays in the
        list, where the window starts it: you did not ask for the terminal this time.
        """
        reply.deleteLater()
        waiting, self._reopening = self._reopening, None
        if waiting is None or reply.error() != QNetworkReply.NetworkError.NoError:
            return
        try:
            status = json.loads(bytes(reply.readAll().data()).decode("utf-8"))
        except ValueError:
            return
        if not isinstance(status, dict) or status.get("tracked") is not True:
            return
        row, tab = waiting
        if isinstance(status.get("review"), str):
            self.learn(row, status["review"])
        if isinstance(status.get("github"), str):
            self.addresses[row] = status["github"]       # its GitHub panel starts there
        focused = self.focusWidget()
        in_list = focused is not None and (focused is self.list or self.list.isAncestorOf(focused))
        self.show_row(row, tab)
        if in_list:
            self.list.setFocus()

    def _list_moved(self, url: QUrl) -> None:
        """Note how the list is filtered and grouped, if its address says so and it has changed, for the list to open
        on next time. A filter or a grouping chosen is a page of its own, and a search changes the address where it
        is, as you type. A page of this app that is not the list changes nothing.
        """
        filters = filters_at(url.toString(), self.base)
        if filters is None or filters == self.filters:
            return
        self.filters = filters
        self._save_soon.start()          # a search is written down once you stop typing, not at every letter

    def _save_state(self, *, layout: bool) -> None:
        """Write down the zoom, how each pull request's panels are arranged, the page its GitHub panel was left
        on, and how the list is filtered and grouped; and with `layout` the window's size, the divider's place,
        and the pull request beside the list as well.

        The zoom, the arrangements, the pages and the filters are saved the moment they change, so that they survive
        the window being killed. The window's size is only read off it when it closes, and so is what is beside
        the list: the pull request on show and the panel in front, for the window to open again next
        time (see reopen). A page that is no pull request's is not opened again. The divider's place
        is where it was while the list and the panels were both on show. All of it is kept under the
        data directory, on this machine only, sensitive pull requests and all.

        What older windows wrote down that means nothing now is left out: the tab each pull request
        was left on before there were panels, and whether the list was put away.
        """
        if not self.remember:
            return
        self._save_soon.stop()
        state = {key: value for key, value in self._kept.items() if key not in ("tabs", "list")}
        state.update(
            zoom=dict(self.zoom),
            layouts={row: {"docking": arrangement} for row, arrangement in self.arrangements.items()},
            left_on=dict(self.left_on),
        )
        for longest_unseen in list(self.extras)[: max(len(self.extras) - KEPT_LAYOUTS, 0)]:
            del self.extras[longest_unseen]
        kept_tabs = {}
        for row, tabs in self.extras.items():
            pages = {panel: page for panel, page in tabs.items() if to_reopen(page, self.base)}
            if pages:
                kept_tabs[row] = pages            # a tab not yet on any page is not one to open again
        if kept_tabs:
            state["extra_tabs"] = kept_tabs
        else:
            state.pop("extra_tabs", None)
        # The names you gave them, for those kept.
        kept_titles = {
            row: {panel: title for panel, title in named.items() if panel in kept_tabs.get(row, {})}
            for row, named in self.tab_titles.items()
        }
        kept_titles = {row: named for row, named in kept_titles.items() if named}
        if kept_titles:
            state["tab_titles"] = kept_titles
        else:
            state.pop("tab_titles", None)
        if self.filters:
            state["filters"] = dict(self.filters)
        else:
            state.pop("filters", None)       # the whole list, ungrouped: nothing to remember
        if layout:
            state["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
            both = not self.list.isHidden() and not self.beside.isHidden()
            state["splitter"] = self.splitter.sizes() if both or not self._sizes else self._sizes
            if self.row is not None:
                state["beside"] = {"row": self.row, "tab": self.tab() or FIRST_PANEL}
            elif self._reopening is None:
                # Nothing beside the list. One closed before the server answered about last time's is still to open.
                state.pop("beside", None)
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            self._state_path.write_text(json.dumps(state), encoding="utf-8")
        except OSError:
            return        # not being remembered is no reason to stop working, or to refuse to close
        self._kept = state

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_notes()
        self._capture()
        self._save_state(layout=True)
        super().closeEvent(event)

    def _save_notes(self) -> None:
        """Have every Notes page save what it has not yet saved, and wait until they all have, or FLUSH_WAIT at most."""
        pages = [view.page() for view in self.panes.values() if view.property("side") == "notes"]
        if not pages:
            return
        waiting = QEventLoop()
        left = [len(pages)]

        def answered(_saved) -> None:
            left[0] -= 1
            if left[0] == 0:
                waiting.quit()

        enough = QTimer(waiting)
        enough.setSingleShot(True)
        enough.timeout.connect(waiting.quit)
        for page in pages:
            page.runJavaScript(FLUSH, answered)
        if left[0]:
            enough.start(FLUSH_WAIT)
            waiting.exec()

    def release(self) -> None:
        """Let go of every page before the browser profile they belong to. Qt insists on that order."""
        for signal, slot in (
            (QApplication.instance().focusChanged, self._focus_moved),
            (QApplication.styleHints().colorSchemeChanged, self._scheme_changed),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._save_soon.stop()
        self._taking_back.stop()
        self._status_soon.stop()
        self._sessions_soon.stop()
        self._pulse.stop()
        self._retint.stop()
        self._released = True
        self._reopening = None            # should the server answer about last time's pull request now, nothing opens
        for view in (self.list, *self.panes.values(), *self._going.values()):
            page = view.page()
            view.setPage(None)
            page.deleteLater()
        self.panes.clear()
        self._going.clear()
        self.current = self.row = None
        # Carry the deletions out now, not whenever the event loop next turns: by then the profile may be gone.
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        # Then the profile, with everything it holds open: its cookies, its cache, its browser's own processes.
        self.profile.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _dictionary_folder(data_dir: Path) -> Path:
    """The folder Qt looks for dictionaries in. It is told only this way, and asks once in the life of the program: a window
    opened later in it, as in the tests, shares the first one's."""
    global _dictionaries_in
    if _dictionaries_in is None:
        _dictionaries_in = data_dir / "desktop" / "dictionaries"
        os.environ["QTWEBENGINE_DICTIONARIES_PATH"] = str(_dictionaries_in)
    return _dictionaries_in


_dictionaries_in: Path | None = None


def keep_frames_apart(base: str) -> None:
    """Have the browser give a frame that has no origin of its own, in a page of this app, a process of its own as well.

    That is what an interactive that Claude wrote for a guide is shown in (see interactive.py). In the page's own process, a
    script in it that never ends would stop the page around it. Told only this way, before the first page is made. It is for
    this app's address alone: for every site's, each panel of GitHub's would take more memory. The browser goes by the host and
    not the port, and complains of one.
    """
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--isolate-origins" not in flags:
        here = urlparse(base)
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} --isolate-origins={here.scheme}://{here.hostname}".strip()


def name_this_app() -> None:
    """On a Mac, have the menu bar call the app Review Docket, not "python" or "review-docket".

    A Mac names an app's menu, and its About, Hide and Quit, from the app bundle its program is in. This
    one's program is Python, which is in none, even when the window is opened from Review Docket's own
    bundle (see launcher): that bundle names it in the Dock and the app switcher, and nowhere else. So
    the name is given here, through the Objective-C runtime, where Foundation would have read it from a
    bundle, before Qt starts and reads it. Anything that goes wrong leaves the name as it was.
    """
    if not MAC:
        return
    try:
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary(ctypes.util.find_library("Foundation"))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]

        def call(*arguments, returns=ctypes.c_void_p):
            """objc_msgSend, typed for one kind of call, as it must be on Apple's chips."""
            return ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(returns, ctypes.c_void_p, ctypes.c_void_p, *arguments))

        send, send_text = call(), call(ctypes.c_char_p)
        send_one, send_two = call(ctypes.c_void_p, returns=None), call(ctypes.c_void_p, ctypes.c_void_p, returns=None)
        selector, cls = objc.sel_registerName, objc.objc_getClass
        name = send_text(cls(b"NSString"), selector(b"stringWithUTF8String:"), APP_NAME.encode())
        key = send_text(cls(b"NSString"), selector(b"stringWithUTF8String:"), b"CFBundleName")
        info = send(send(cls(b"NSBundle"), selector(b"mainBundle")), selector(b"infoDictionary"))
        if info:
            send_two(info, selector(b"setObject:forKey:"), name, key)
        send_one(send(cls(b"NSProcessInfo"), selector(b"processInfo")), selector(b"setProcessName:"), name)
    except (OSError, AttributeError, TypeError, ValueError):
        pass


def hide_title(window: QWidget) -> bool:
    """Hide the title in a window's title bar on a Mac, and say whether it is hidden. The window still has it, for the
    Window menu and Mission Control. Qt has no way to ask for this, so it is asked of the Mac's own window."""
    if not MAC or QApplication.platformName() != "cocoa":
        return False
    try:
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        ask = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        tell = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", objc))
        own = ask(int(window.winId()), objc.sel_registerName(b"window"))
        if not own:
            return False
        tell(own, objc.sel_registerName(b"setTitleVisibility:"), 1)          # NSWindowTitleHidden
    except (OSError, AttributeError, TypeError, ValueError):
        return False
    return True


def _hairline() -> QColor:
    """A line between parts of the window, as a Mac draws one under a toolbar: a step darker than the window, light or dark."""
    window = QApplication.palette().color(QPalette.ColorRole.Window)
    return _blend(window, QColor("black"), 0.45 if _is_dark() else 0.15)


def _room_around_name(tab: QWidget) -> tuple[int, int]:
    """The room ADS's own layout of a tab leaves before its name and after it, in pixels: before, its margin; after,
    its margin, its spacing either side of the close button, and the button itself, if it shows. The icon of a tab
    that has one is not counted: see DocketWindow._draw_mark.

    ADS works these out from the height of a line of the name's type, and leaves more room after the name than
    before it. They are measured here, not worked out, so that they stay right whatever size the desktop's type is.
    """
    layout = tab.layout()
    margins = layout.contentsMargins()
    name = tab.findChild(QLabel, "dockWidgetTabLabel")
    at = layout.indexOf(name) if name is not None else -1
    after = margins.right()
    for index in range(at + 1, layout.count()) if at >= 0 else ():
        item = layout.itemAt(index)
        if item.spacerItem() is not None or (item.widget() is not None and not item.widget().isHidden()):
            after += item.sizeHint().width()
    return margins.left(), after


def _blend(one: QColor, other: QColor, share: float) -> QColor:
    """`one` with `share` of `other` mixed in: 0 for `one` as it is, 1 for `other`."""
    return QColor.fromRgbF(*(a + (b - a) * share for a, b in zip(one.getRgbF()[:3], other.getRgbF()[:3], strict=True)))


def _is_dark() -> bool:
    """Say whether the desktop is set to dark. Where Qt cannot tell, go by the colours it was given."""
    scheme = QApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Unknown:
        return QApplication.palette().window().color().lightness() < 128
    return scheme == Qt.ColorScheme.Dark


def app_icon() -> QIcon:
    """The app's icon: the full drawing as an SVG, sharp at any size, with a simpler one
    for each small size. Qt uses a small one where the size matches and draws the SVG otherwise.

    On a Mac it is the icon drawn for one, in Apple's shape, as the app bundle has it (see
    launcher.MAC_ICON). Set on the app, it is the one in the Dock, however the window was opened.
    """
    if MAC and launcher.MAC_ICON.is_file():
        return QIcon(str(launcher.MAC_ICON))
    icon = QIcon(str(launcher.ICONS / f"{launcher.NAME}.svg"))
    for size, png in launcher.small_icons().items():
        icon.addFile(str(png), QSize(size, size))
    return icon


def _symbols(pictures: dict[str, QIcon]) -> dict[str, QIcon]:
    """On a Mac, the SF Symbol for each picture that has one (see SYMBOLS); elsewhere, or where Qt has none, the picture."""
    if not MAC:
        return pictures
    found = {name: QIcon.fromTheme(SYMBOLS[name]) for name in pictures if name in SYMBOLS}
    return {name: picture if found.get(name) is None or found[name].isNull() else found[name] for name, picture in pictures.items()}


def _browsing(colour: QColor) -> dict[str, QIcon]:
    """The pictures for back, forward, reload and home, in the shapes Chrome gives them: an arrow each way, a
    circle not quite closed with a head on one end, and a house. Open in browser is the usual picture for going
    somewhere else, as a Mac's own is: a box, open at its top right, with an arrow going out of it there. Drawn
    here, in the color of the words beside them, because a style's own may be anything: solid triangles, a blue
    swirl for reload, a folder for home.
    """

    def reload(painter: QPainter) -> None:
        # Most of a circle, from its top right round against the clock to a little below its right, and on the
        # end it started from, a head that points on round it.
        painter.drawArc(QRectF(13, 13, 38, 38), 45 * 16, 300 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawPolygon(QPolygonF([QPointF(35, 29.5), QPointF(53.5, 29.5), QPointF(53.5, 11)]))

    return _pictures(colour, {
        "back": _lines([(31, 13), (12, 32), (31, 51)], [(12, 32), (52, 32)]),          # a head pointing left, and its shaft
        "forward": _lines([(33, 13), (52, 32), (33, 51)], [(52, 32), (12, 32)]),
        "reload": reload,
        "home": _lines(
            [(7, 33), (32, 10), (57, 33)],                    # the roof
            [(15, 27), (15, 55), (49, 55), (49, 27)],         # the walls
            [(27, 55), (27, 40), (37, 40), (37, 55)],         # the door
        ),
        "outside": _lines(
            [(28, 16), (14, 16), (14, 50), (48, 50), (48, 36)],   # the box, open at its top right
            [(31, 33), (52, 12)],                                 # the arrow's shaft, going out through the opening
            [(38, 12), (52, 12), (52, 26)],                       # and its head, past the box's corner
        ),
    })


def _finding(colour: QColor) -> dict[str, QIcon]:
    """The pictures for the find box's buttons, as Chrome's are: a chevron up for the match before, one down for the
    next, and a cross to close the box. Drawn as the strip's are, and for the same reason."""
    return _pictures(colour, {
        "previous": _lines([(14, 41), (32, 23), (50, 41)]),
        "next": _lines([(14, 23), (32, 41), (50, 23)]),
        "closer": _lines([(18, 18), (46, 46)], [(46, 18), (18, 46)]),
    })


def _bookmarking(colour: QColor, highlight: QColor) -> dict[str, QIcon]:
    """The pictures for bookmarks: a star, the same one filled in and in the desktop's highlight for a page that has a
    bookmark, a pencil to rename one, and a cross to remove it. Drawn as the strip's are, and for the same reason."""
    points = []
    for step in range(10):                                # five points and the five dips between them, from the top round
        reach, turn = (26 if step % 2 == 0 else 11.5), math.radians(36 * step - 90)
        points.append(QPointF(32 + reach * math.cos(turn), 34.5 + reach * math.sin(turn)))

    def star(filled: bool):
        def paint(painter: QPainter) -> None:
            if filled:
                painter.setBrush(highlight)
            painter.drawPolygon(QPolygonF(points))
        return paint

    return {
        **_pictures(colour, {
            "star": star(False),
            "rename": _lines([(12, 52), (15, 40), (42, 13), (51, 22), (24, 49), (12, 52)], [(35, 20), (44, 29)]),
            "remove": _lines([(18, 18), (46, 46)], [(46, 18), (18, 46)]),
        }),
        **_pictures(highlight, {"starred": star(True)}, strength=1.0),
    }


def _lines(*outlines):
    """A picture of lines, each through the points given, on a square 64 across."""

    def paint(painter: QPainter) -> None:
        for outline in outlines:
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in outline]))

    return paint


def _pictures(colour: QColor, shapes: dict, strength: float = 0.8) -> dict[str, QIcon]:
    """Draw each of the shapes as a button's picture, in round-ended strokes of `colour`.

    Like Chrome's, each is a little quieter than the words, by `strength`, and fainter still while its button cannot be used.
    Each is drawn solid and then faded as a whole, so that where its strokes cross is no darker than the rest.
    """
    side = 64
    icons = {}
    for name, paint in shapes.items():
        drawn = QPixmap(side, side)
        drawn.fill(Qt.GlobalColor.transparent)
        painter = QPainter(drawn)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(colour, 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        paint(painter)
        painter.end()
        icon = QIcon()
        for mode, strong in ((QIcon.Mode.Normal, strength), (QIcon.Mode.Disabled, 0.3)):
            faded = QPixmap(side, side)
            faded.fill(Qt.GlobalColor.transparent)
            painter = QPainter(faded)
            painter.setOpacity(strong)
            painter.drawPixmap(0, 0, drawn)
            painter.end()
            icon.addPixmap(faded, mode)
        icons[name] = icon
    return icons


def _sidebar(colour: QColor, right: bool = False) -> QIcon:
    """A window with a pane down its left side, the usual picture for showing and hiding a sidebar: or, `right`, down its
    right side, for the panels at the other end of the strip from the list's button. Drawn here, in the colour of the
    words around it, because themes name it in different ways."""
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if right:                                                           # the same picture, the other way round
        painter.translate(side, 0)
        painter.scale(-1, 1)
    shade = QColor(colour)
    shade.setAlpha(110)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    painter.drawRoundedRect(QRect(8, 12, 16, 40), 3, 3)                 # the side pane, filled in
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(colour, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawRoundedRect(QRect(6, 10, 52, 44), 7, 7)                 # the window
    painter.drawLine(QPointF(26, 12), QPointF(26, 52))                  # where the pane ends
    painter.end()
    return QIcon(picture)


def _binoculars(colour: QColor) -> QIcon:
    """Binoculars, as the list draws them before the sentence of a pull request you only watch: two lenses a little
    above the middle, the barrels above them, and the bridge between. Drawn on the list's 16-unit grid, four times
    over, in the colour given."""
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(side / 16, side / 16)
    painter.setPen(QPen(colour, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for middle in (4.25, 11.75):
        painter.drawEllipse(QPointF(middle, 9.25), 2.75, 2.75)
    painter.drawPolyline(QPolygonF([QPointF(1.6, 8.7), QPointF(3.1, 2.75), QPointF(5.6, 2.75), QPointF(7, 8.6)]))
    painter.drawPolyline(QPolygonF([QPointF(14.4, 8.7), QPointF(12.9, 2.75), QPointF(10.4, 2.75), QPointF(9, 8.6)]))
    painter.drawLine(QPointF(6.3, 5.75), QPointF(9.7, 5.75))
    painter.end()
    return QIcon(picture)


def _mark(marked: str, words: QColor, dark: bool, strength: float = 1.0, colours: dict = MARK_COLORS) -> QIcon:
    """The Claude tab's mark, as the list's row draws it before its words: a dot, or for a session that may be stuck,
    a ring. It is drawn at the right of a square as big as a tab's icon, by the name, `strength` strong. A session
    at work is in the tab's words' color, and the others in the list's own colors.
    """
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    color = QColor(words) if marked == "busy" else QColor(colours[marked]["dark" if dark else "light"])
    radius = side * MARK_SHARE / 2
    middle = QPointF(side - radius, side / 2)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(strength)
    if marked == "stuck":
        ring = side * 1.5 / 16                         # 1.5 pixels of 16
        painter.setPen(QPen(color, ring))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(middle, radius - ring / 2, radius - ring / 2)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(middle, radius, radius)
    painter.end()
    return QIcon(picture)


def _tabs_reset(colour: QColor) -> QIcon:
    """A window with three tabs along its top, the first filled in, and an arrow going back round in it: the
    panels put back as they started. Drawn here, in the colour of the words around it, like the list's button."""
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shade = QColor(colour)
    shade.setAlpha(110)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    painter.drawRect(QRect(8, 12, 15, 11))                              # the tab in front, filled in
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(colour, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawRoundedRect(QRect(6, 10, 52, 44), 7, 7)                 # the window
    painter.drawLine(QPointF(6, 24), QPointF(58, 24))                   # the foot of the tabs
    painter.drawLine(QPointF(23, 12), QPointF(23, 24))                  # between them
    painter.drawLine(QPointF(40, 12), QPointF(40, 24))
    # Three quarters of a circle, from its top round to its right, going against the clock, with a head
    # that points on, upward.
    painter.setPen(QPen(colour, 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawArc(QRectF(23.5, 30.5, 17, 17), 90 * 16, 270 * 16)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    painter.drawPolygon(QPolygonF([QPointF(40.5, 31.8), QPointF(34.5, 39), QPointF(46.5, 39)]))
    painter.end()
    return QIcon(picture)


def _cross(colour: QColor) -> QIcon:
    """A cross, the usual picture for closing something, for the tab of your own that it closes. Drawn as the strip's
    pictures are, in the colour given and with as heavy a line, but smaller across than their windows, as a cross with
    no box round it looks bigger than it is."""
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(colour, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(QPointF(16, 16), QPointF(48, 48))
    painter.drawLine(QPointF(48, 16), QPointF(16, 48))
    painter.end()
    return QIcon(picture)


def _code(colour: QColor) -> QIcon:
    """A less-than and a greater-than with a slash between, </>, the picture programmers know code by, for the strip's
    button that opens a pull request's checkout in your editor. Drawn as the strip's other pictures are, in the colour of
    the words around it and with as heavy a line."""
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(colour, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline(QPolygonF([QPointF(21, 18), QPointF(7, 32), QPointF(21, 46)]))
    painter.drawPolyline(QPolygonF([QPointF(43, 18), QPointF(57, 32), QPointF(43, 46)]))
    painter.drawLine(QPointF(37, 13), QPointF(27, 51))
    painter.end()
    return QIcon(picture)


def _plus(colour: QColor) -> QIcon:
    """A plus, the usual picture for a new tab, after the last tab of each place. Drawn as the cross that closes a tab is,
    in the colour given and with as heavy a line."""
    side = 64
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(colour, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(QPointF(32, 14), QPointF(32, 50))
    painter.drawLine(QPointF(14, 32), QPointF(50, 32))
    painter.end()
    return QIcon(picture)


def _unsized(state: QByteArray) -> str:
    """ADS's record of an arrangement, as words, with the sizes of its places left out."""
    return SIZES.sub("", bytes(qUncompress(state)).decode("utf-8", "replace"))


def _css_colour(said) -> QColor | None:
    """A colour as a page's computed style gives it, "rgb(26, 31, 38)". None for anything else, or one you cannot see."""
    match = CSS_RGB.fullmatch(said.strip()) if isinstance(said, str) else None
    if match is None:
        return None
    red, green, blue = (min(int(part), 255) for part in match.group(1, 2, 3))
    if match.group(4) is not None and float(match.group(4)) == 0:
        return None
    return QColor(red, green, blue)


def _a_zoom(value) -> float:
    """A zoom worth keeping: a number within what the browser allows, or the page's own size."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not ZOOM_STEPS[0] <= value <= ZOOM_STEPS[-1]:
        return 1.0
    return round(float(value), 2)


def _discard(view: QWebEngineView) -> None:
    """Destroy a pane's page and then the pane."""
    page = view.page()
    view.setPage(None)
    page.deleteLater()
    view.deleteLater()


def run(
    base: str, data_dir: Path, *, keep_open: int = KEEP_OPEN, terminal_theme: str = "auto", check: Path | None = None,
    config_path: Path | None = None,
) -> int:
    """Open the window and stay until it is closed.

    `check` is for testing the window without a person: it loads the list, opens the
    first public pull request beside it the way a click on its title would, saves a
    picture of the window to that path, prints what it found, and quits.
    """
    keep_frames_apart(base)
    if QApplication.instance() is None:
        name_this_app()
    app = QApplication.instance() or QApplication(["review-docket"])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(launcher.NAME)       # matches the launcher's file name, so the desktop pairs them
    app.setWindowIcon(app_icon())
    # A check starts from the whole list, ungrouped: the pull request it opens has to be on it.
    window = DocketWindow(base, data_dir, keep_open, terminal_theme, config_path, restore_filters=check is None)
    window.show()
    if check is not None:
        _check(app, window, check)       # which opens a pull request of its own choosing, not yours from last time
    else:
        window.reopen()
    code = app.exec()
    window.release()
    return code


def complain(message: str) -> None:
    """Say why the window could not open, in a dialog. Opened from the desktop, nobody sees what it prints."""
    if QApplication.instance() is None:
        name_this_app()
    app = QApplication.instance() or QApplication(["review-docket"])
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    QMessageBox.warning(None, APP_NAME, message)


def _check(app: QApplication, window: DocketWindow, picture: Path) -> None:
    found: dict = {"list_loaded": False, "github_address": "", "opened_beside": False}
    click = """
        (() => {
          const title = document.querySelector('.row[data-url^="https://github.com/"] a.title');
          if (!title) return "no public row";
          title.click();
          return title.closest(".row").dataset.url;
        })()
    """

    def finish() -> None:
        found["opened_beside"] = window.row is not None
        found["tab"] = window.tab()
        found["panels"] = window.visible()
        found["github_address"] = window.github_view().url().toString()
        found["github_title"] = window.github_view().title()
        found["sizes"] = window.splitter.sizes()
        window.grab().save(str(picture))

        def report(marked) -> None:
            found["row_marked"] = marked
            print(json.dumps(found))
            window.close()
            app.quit()

        window.list.page().runJavaScript("document.querySelectorAll('.row.is-beside.is-cursor').length", report)

    def clicked(result) -> None:
        found["clicked"] = result
        QTimer.singleShot(9000, finish)        # long enough for GitHub to answer and draw

    # A window of an ordinary size, whatever screen (or none) this runs on. It is not your layout to keep.
    window.remember = False
    window.resize(1680, 1000)
    window._sizes = window.divided(1680)       # once the pull request is beside the list, which leaves the window as it is

    def list_loaded(ok: bool) -> None:
        if found["list_loaded"]:
            return
        found["list_loaded"] = ok
        QTimer.singleShot(1200, lambda: window.list.page().runJavaScript(click, clicked))

    window.list.loadFinished.connect(list_loaded)
    QTimer.singleShot(40000, lambda: (print(json.dumps({**found, "timed_out": True})), app.quit()))
