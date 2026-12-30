# The desktop window

`review-docket app` opens Review Docket as a window of its own. Choose a row's title (or
press `Enter` on the row) and that pull request opens on the right, and its row is selected.
Drag the divider to give either side more room; the window remembers its size and the
divider's place. The list keeps the width you left it at, so if the window opens narrower
than it was then (put back from maximized, say, or narrowed while the list had it to
itself), the first pull request you open widens it again, as far as the screen allows, to
give the panels their room. A maximized or full-screen window is left as it is. Choose the
button at the top right of the panels, or press Shift+F9, and the list has the window to
itself again.

## The panels

**Each pull request has five panels of its own** on the right, as tabs of one place to
begin with, in this order, with GitHub in front:

| Panel | What it shows |
|---|---|
| GitHub | The pull request's page on GitHub. |
| Claude | Its Claude review: the first pass as Claude works, then the session carried on in a terminal. See [Watching the first pass](claude.md#watching-the-first-pass) and [Carrying a review on](claude.md#carrying-a-review-on). Before it has one, the panel offers to start a review or a blank session, or to connect a session you already have: see [Connecting a session you have](claude.md#connecting-a-session-you-have). A pull request with several sessions has a list of them over the terminal, to switch between them or to start or connect another, or start a blank session: see [Several sessions on one pull request](claude.md#several-sessions-on-one-pull-request) and [Blank sessions](claude.md#blank-sessions). |
| Details | Where it stands and why, Claude's reading, and its recent activity. Its Claude sessions are the Claude panel's. |
| Guide | A guide to it that Claude made, one part at a time, or the way to have one made: see [Review guides](review-guides.md). |
| Notes | Your own notes on it, in plain text or Markdown, saved as you type: see [Your notes](#your-notes) below. |

None of the five can be closed, and every pull request has all five. To read the code and
talk to Claude at once, drag Claude's tab out beside GitHub, and drag the divider between
them to share out the room. A pull request can have browser tabs of your own as well, after
the five: see [Tabs of your own](#tabs-of-your-own) below.

**A panel's page is made the first time you see it**, not before: when its tab comes to the
front, or when it has a place of its own in the arrangement you left. A tab behind another
waits. This matters most for Claude, whose page resumes the review's session in a terminal.

**The keys bring a panel to the front.** With the list in focus, `g` shows the selected row
with its GitHub panel in front, `c` with its Claude panel in front (and the keyboard in it:
the terminal of the session it showed you last, or the offer to start or connect a session),
`d` with its details in front, `u` with its guide in front, and `n` with your notes in front
(and the keyboard in them).
Moving up and down the list with `j` and `k` does not change what is on the right; `Enter`
does, with the panel you were last in at the front.

## Arranging the panels

**The panels can be rearranged.** They are drawn by the [Advanced Docking
System](https://github.com/githubuser0xFFFF/Qt-Advanced-Docking-System) (through
[PySide6-QtAds](https://github.com/mborgerson/pyside6_qtads)). Drag a panel by its tab, or
a whole place by the empty part of its row of tabs, and let go over the panels. There is
nothing to aim for: the place under the pointer is the target, and the part of the panels
the panel would take is shaded in your theme's highlight color (on a Mac, your accent color)
as you go.

- **Over a side of a place**, the panel gets a new place there, taking half of it. The place
  is cut into four by its diagonals, and the side you are nearest is the one. Close to a
  diagonal, where it could be either, the way you are moving decides: more across than up
  or down, and it is the side across.
- **Over the middle third of a place, or its row of tabs**, the panel becomes one of its
  tabs: after the last, or, let go on the row, just before the tab under the pointer.
- **In the band along an outer edge of the panels**, the panel gets a new place along that
  whole edge. The band is 3% of the panels' shorter side, from 24 to 64 pixels, so it grows
  with the window.

Press Escape to call a drag off. A tab moved along its own row, without leaving it, stays
in that place, in the order you put it. Put the details under Claude, say, beside GitHub. A
place holds as many tabs as you drop on it, and each place keeps the one in front that you
chose, underlined in your theme's highlight color. Choosing a tab whose place has the
keyboard gives the keyboard to it, as in a browser. Drag a tab out of its place and the tab
you were in before it comes back to the
front there: drag Claude's out from GitHub's tabs, and GitHub is beside it. Among tabs you
have not been in yet, GitHub's comes first. The one you dragged is still the panel you are
in.

**To split a tab off to the right without dragging it**, press **Ctrl+\\**, as in VS Code
(⌘\\ on a Mac). The tab you are in gets a place of its own at the right of the one it was in,
as if you had dragged it over that side, and keeps the keyboard. With the keyboard in the
list, it is the tab of the panel in front that goes. This key works in a Claude terminal too.
A tab alone in its place has nothing to be split from, so there it does nothing.

**To put them back as they started**, choose **Reset tabs**, the button near the right end
of the strip, before the cross: a window with three tabs along its top and an arrow going
round. The pull request's panels become tabs of one place again, GitHub, Claude, Details,
Guide, and Notes, with GitHub in front and any tabs of your own after them, and the arrangement you
had for it is forgotten. Each panel's page stays as it was, and so do your tabs. Other pull
requests keep their own arrangements.

No panel can be dragged out of the window into one of its own. Let go of one anywhere off
the panels, outside the window too, and it stays where it was.

A pull request whose panels you arranged before the Guide panel was added gets it as the
last of the tabs in GitHub's place. The rest stay as you left them.

## The strip over the panels

The button at the far left of the strip, a window with its side pane, hides the list to give
the panels its room, and brings it back; so does **F9**, as for a sidebar in GNOME's own
apps (⌃⌘S on a Mac: see [On a Mac](#on-a-mac)). That one is for the whole window. The list
is always on show when the window opens, and comes back when you close the panels, since
there would be nothing else to show.

**To give the list the whole window**, choose **Close panels**, the button at the far right
of the strip: the list's button turned round, a window with its side pane on the right. Or
press **Shift+F9**, the list's key with Shift for the other side (⇧⌃⌘S on a Mac). It puts the
panels away, and the list comes back if you had hidden it. Nothing is closed: the pull request keeps its pages and their arrangement, as
when you choose another row, so a half-written comment on GitHub is still there. Choose a
row and the panels come back, with the divider where it was. Put the panels away before you
quit, and the window opens next time with the list alone.

**To open the pull request's checkout in your editor**, choose the button with `</>` on it,
just before Reset tabs, or press `e` in the list. VS Code opens it in a window of its own,
unless `editor` under `[sessions]` names another editor. Rest the pointer on the button to
see where the checkout is. A pull request with no checkout yet is checked out first. The
button is grayed until that is done, and if the checkout cannot be made, a box says why.
See [Opening the checkout in your editor](claude.md#opening-the-checkout-in-your-editor).

**The strip says where the pull request stands**, as its row in the list does, so you can
still see it with the list put away: in bold, why it is where it is ("You started a review
4 days ago and have not submitted it."), and then in words how long it has waited and when
anyone last acted ("Waiting on you for 4 days, last updated 3 days ago"). With little room
the first is cut short before the second; rest the pointer on either for all of it. A pull
request you only watch has binoculars before the first, as its row does. It asks
the app again every 30 seconds, and whenever a page in the window changes something, such
as a lane moved in the details.

The strip is as tall as the list's own top bar, the one with the search box, so the two make
one band across the window. Zoom the list (Ctrl with `+` or `-`, or Ctrl and the wheel) and
the strip grows or shrinks with it; narrow the list until its bar wraps onto a second line,
and the strip follows that too. It has the list page's background and text color, and the
line under the bar, whether your desktop is light or dark. The tabs below keep their own
colors.

## What is kept, and for how long

**The window opens as you left it.** The list has the filters, search, and grouping it had
when you last closed the window, and the pull request that was on the right then is there
again, with the same panel in front, the divider where it was, and its row selected. Its
pages load afresh, its GitHub panel on the page you left it on, and the keyboard starts in
the list, as it always does. The first time you open the window, or if that pull request
has left the list since (a day after it merged, say, or your review request withdrawn), the
window opens with the list alone. One in [Recently finished](lanes.md#recently-finished) is
still on the list, and opens again. The filters and which pull request it was are kept with
the window's size, under `desktop/` in `data_dir`, on this machine only.

**Each pull request comes back as you left it**: with its panels arranged and sized as you
left them, its tabs of your own, and the panel you were last in at the front. Each panel's page is kept as you
left it, too. Open one, go to "Files changed", start a comment, then choose another row: the
first is not closed, only hidden. Choose it again and it is exactly as it was, the
half-written comment included. Each pull request's arrangement is remembered from one run of
the window to the next. One left as it started, tabs of one place with GitHub in front, has
nothing to remember. In the list, the row on show carries a bar on its right edge, and every
other row with panes kept open carries a fainter one.

- **Twenty pull requests keep their panes** (`keep_open` under `[desktop]`). Open a
  twenty-first and the panes of the one you have not looked at for longest are closed. Each
  GitHub page is live and takes a few hundred megabytes. A review in a terminal carries on
  without its pane.
- **Panes last as long as the window.** Quit the app and they are gone; what you had
  submitted to GitHub is of course kept there. The arrangements stay, and the pull request
  on show opens again next time, with fresh pages. A guide opens at the step you left it
  at: see [Reading one](review-guides.md#reading-one).
- **Zoom is remembered.** Ctrl with `+` or `-` (or Ctrl and the mouse wheel) zooms the side
  you last clicked in, and Ctrl+0 puts it back. A pinch on a touchpad zooms the side it is
  over the same way, rather than magnifying the page until its next load. The list has one
  zoom, and the GitHub panels, the terminals, the details, and the notes each share another.
  All are saved as you change them and are there the next time you open the window.

## The GitHub panel

- **The GitHub panels have their own sign-in.** Sign in to GitHub in one of them once. The
  sign-in is kept under `desktop/` in `data_dir`, on this machine only; delete that folder
  to sign out.
- **What you do in a GitHub panel shows in the list a few seconds later**, and in a tab of
  your own too. Review a pull request there, comment on it, or merge it, and once the panel has sent GitHub nothing more
  for four seconds, the window has that one pull request fetched again, without waiting for
  the next sync. Its row moves to the lane it now belongs in: merged or closed, to [Recently
  finished](lanes.md#recently-finished), with its panels still beside the list. The window
  notices only that the page sent GitHub a change, not what it was, so anything else that
  does, such as a reaction or previewing a comment, has it fetched again too. A pull request
  that is not in the list is not fetched: if what you did puts it there, the next sync adds
  it.
- **Back, forward, reload, and home** for the GitHub panel are above it (Alt+Left,
  Alt+Right, F5 or Ctrl+R, Alt+Home), with its address. Each tab of your own has the same
  strip, and the keys act on the one you are in: see [Tabs of your own](#tabs-of-your-own). **Home** takes it back to its pull
  request's own page, wherever you have wandered from it. **Open in browser**, the box with
  an arrow going out of it, after the address, hands the page to your usual browser. The
  keys are the panel's only while you are not typing in a terminal, where every key but
  Ctrl+\\ is Claude Code's, or in your notes, or reading the details. Shift+F9 closes the panels from
  anywhere but a terminal.
- **The address can be typed in**, as in Chrome. Click it, or press Ctrl+L, and all of it is
  selected, ready to type over. Enter goes to what you typed (`https://` is added if you
  left it off), and Escape puts back the page's own address. Only web pages are opened from
  it: words that are not an address stay there for you to fix.
- **Ctrl+F finds in the GitHub page**, in a box at its top right. It finds as you type,
  ignoring case, and says which match you are on and how many there are. Enter and
  Shift+Enter (or the box's arrows) go to the next match and the one before, and Escape
  closes it. Ctrl+F and Ctrl+L belong to the GitHub panel only while the keyboard is in it
  (or to a tab of your own, while it is there), so they do nothing in the list, a terminal,
  or the details. Moving to another pull request closes the find box. A guide has a find box
  like it, which finds in all of the guide's steps: see [Finding in one](review-guides.md#finding-in-one).
- **A GitHub panel opens again on the page you left it on** once its pane is gone: closed to
  make room for others, or gone with the window. Leave a pull request on its files, say, and
  that is where its GitHub panel opens next time, even after a restart. The page loads
  afresh, with nothing to go Back to, and Home still takes it to the pull request's own
  page. One left on that page has nothing to remember. The pages are kept with the
  arrangements, for the 400 pull requests you looked at last.
- **Misspelled words are underlined as you type**, in a comment on GitHub, in your notes, and in
  the text boxes of any other page. Right-click one and choose from the corrections at the top
  of the menu. The dictionary is US English. It is on this machine, and nothing you type is
  sent anywhere to be checked. Review Docket's own search boxes are not checked.
- **Teach it words of your own**, such as XBlock: right-click the underlined word and choose
  **Add "XBlock" to your dictionary**. It is right from then on in every panel, and so is
  "XBlock's". Its plural is another word. To take one back, select it in what you are writing,
  right-click it, and choose **Remove "XBlock" from your dictionary**. Your words are in
  `words.txt` in `data_dir`, one to a line. You can edit that file yourself, to add many at
  once, say: the window reads it as it opens.
- **A link to one comment** (in a pull request's details), or to some lines (in its guide), brings
  its GitHub panel to the front and takes it there, and does so again if you have scrolled away
  since. Nothing else moves a GitHub page that is already open.

## Tabs of your own

A pull request can have browser tabs of your own beside its five panels: its files beside
its conversation, say, or the issue it fixes, or a page of documentation. They are panels
like the others, so you can drag one beside GitHub, or anywhere else.

- **The plus after the last tab of a place opens one there**, blank, with the keyboard in
  its address to type where to go, over a list of your [bookmarks](#bookmarks). Its Home goes to the pull request's own page. **Ctrl+T**
  does the same in the place you are in, or with the keyboard in the list, in the place of
  the panel in front. In a terminal, Ctrl+T is Claude Code's.
- **A link you ask to open in a new tab opens in one**, as the last tab of the place you
  clicked it in. Ctrl+click or a middle click opens it behind the tab you are in, and so does
  "Open link in new tab" from a link's menu. Ctrl+Shift+click, and a link that GitHub itself
  opens in a new tab, open it in front. A plain click stays in the tab, as it always did.
- **A link Claude prints opens in one too**, unless it is to the pull request, which goes to
  its GitHub panel: see [Carrying a review on](claude.md#carrying-a-review-on). It is the
  last tab of the GitHub panel's place, in front.
- **Each has a strip of its own**, with back, forward, reload, home, its address, and Open
  in browser, so two side by side can each be got about in. Home goes to the pull request's
  own page. The keys (Alt+Left, Alt+Right, F5, Alt+Home, Ctrl+L, Ctrl+F) act on the browser
  panel you are in; or else on the one you were last in, while you can still see it; or
  else on GitHub's.
- **Each is named for the page it is on.** A page of the pull request goes by GitHub's own
  name for it, such as "Files changed" or "Checks". Another issue or pull request goes by
  its number, such as "Issue #88", with its repository's name when that is not this one's.
  A file goes by its name, and a page of another site by the site, or by your
  [bookmark](#bookmarks) for it. Rest the pointer on the
  tab for the page's whole title.
- **Double-click a tab to name it yourself.** Its name becomes a box, with the name picked
  out to type over. Enter keeps what you typed, and so does clicking anywhere else; Escape
  leaves the name as it was. Your name stays as the tab goes from page to page, and from one
  run to the next. To go back to the page's own name, double-click the tab, empty the box
  (it shows the page's name while it is empty), and press Enter. The five panels keep their
  own names.
- **The cross on a tab closes it**, and so does a middle click on the tab, or **Ctrl+W**
  while you are in it: in its page, its address, or its find box. Its page goes with it. If
  it was the tab you were in, the one you were in before it comes back to the front. The
  five panels have no cross, and Ctrl+W does nothing in them, or in the list.
- **They are the pull request's own.** Choose another row, and its own tabs, if it has any,
  take their place. Come back, and these are as you left them. A pull request has at most
  eight. With eight, the plus is grayed, a link you ask to open in a new tab opens in the
  tab you clicked it in, and a link Claude prints opens in your usual browser.
- **They come back from one run to the next**, each on the page it was left on and with any
  name you gave it, along with the rest of the pull request's arrangement. As for the other panels, a tab's page is made
  only once you see it. A tab left blank, on no page, is not kept. Each is a live page, as a
  GitHub panel is, and goes with its pull request's other panes when those are closed to make
  room (see `keep_open` above).

## Bookmarks

Bookmarks are for the pages you go back to from any pull request, such as your local LMS and
Studio, or a wiki. There is one list, the same for every pull request and every browser
panel, in alphabetical order.

- **The star at the end of the address bookmarks the page**, in the GitHub panel or a tab of
  your own, and so does **Ctrl+D** (⌘D on a Mac) while the keyboard is in the panel. A box
  opens under it with a name for the page, picked out to type over: Enter adds the bookmark,
  and Escape, or going anywhere else, does not. In a terminal, Ctrl+D is Claude Code's.
- **A new tab lists them.** Open one with the plus or Ctrl+T, then choose a bookmark to go
  there. From the keyboard, press the down arrow to reach the list, the arrows to move in it,
  and Enter.
- **Type the start of a bookmark's name in any address** and it is offered just below: `st`
  finds Studio, and so does the start of any other word in a name. Enter goes to the one picked out,
  and the arrows pick another. If what you typed looks like an address, with a dot, a colon,
  or a slash in it, Enter goes to that instead, unless you pick a bookmark.
- **To rename or remove one**, rest the pointer on it in a new tab's list, and choose its
  pencil or its cross. Or go to its page, where the star is filled in, and choose the star.
  A bookmark's address cannot be changed: remove it, and add the page it should have.
- **A tab goes by its bookmark's name** on the bookmarked page, and on the rest of its site
  too, so that your LMS is "LMS" wherever you are in it. With several bookmarks on one site,
  a tab goes by the one whose page it is on or under. On GitHub, whose pages have names of
  their own, only the bookmarked page itself does. A name you gave the tab comes first.

They are kept in `bookmarks.json` in `data_dir`, on this machine only. Deleting `desktop/`
there to sign out of GitHub leaves them.

## How it runs

- **It needs an optional extra.** Qt's web view is about 700 MB, so it is not installed by
  default. Installing `review-docket[desktop]` brings it, with the docking library; in a
  clone, `uv run --extra desktop review-docket app` installs it the first time. That
  library's build is made for one release of Qt, so the extra holds Qt at that release
  (6.12.0 at present) until the library catches up.
- **It serves itself, and only while it is open.** The window runs the web app on a thread
  of its own, and quitting stops it, and any reading Claude is doing, which picks up again
  in a later pass. A pull request waiting behind a sync to be fetched again (see [The GitHub
  panel](#the-github-panel)) is not waited for: the next sync fetches it. Claude sessions
  carry on: a review whose first pass is still running, and a session in a terminal,
  mid-turn or waiting for you. The window takes them up again the next time it opens.
- **It takes over from `serve`.** A `review-docket serve` left running over the same data,
  on the window's port or any other, is asked to stop, and the window serves in its place.
  Two servers over the same data would each sync, have Claude read, and watch the reviews,
  and two a version apart would each take the other's readings for out of date and have
  Claude read every pull request again on every sync. If the one serving cannot be asked
  (a Review Docket from before this was added), or something else has the port, the window
  says so and does not open.
- **One window at a time.** A second launch says the window is already open and stops,
  because two windows would share one browser profile.
- **No white flash.** A panel that has not drawn its page yet is the color that page is
  about to be (dark when your desktop is dark), and a thin line under the GitHub strip
  fills as its page loads.

It has to be a window of its own because GitHub does not allow its pages to be shown
inside another page. In this window each GitHub panel is a browser view of its own, with
GitHub as its whole page, so that rule does not apply.

## In your list of applications

On a Linux desktop, `review-docket launcher` adds Review Docket to the applications GNOME
(or any other desktop) lists, with its own icon, so it starts and pins like anything else.
It writes `~/.local/share/applications/review-docket.desktop`, which records where this
checkout and your configuration file are, and the `PATH` of the terminal you ran it from (a
desktop starts applications with a shorter one, and the app needs `git`, `gh`, and
`claude`). A virtual environment activated in that terminal is left out of the `PATH`, so
that its `python` does not come first in the Claude sessions the app starts. It also puts
the icon in `~/.local/share/icons/hicolor`, where the desktop finds the simpler drawing made
for small sizes. Run it again if you move the checkout or the configuration file;
`review-docket launcher --remove` takes both out.

On a Mac, `review-docket launcher` makes an app, `Review Docket.app` in the Applications
folder of your home, which Spotlight, Launchpad, and the Finder find, and which you can keep
in the Dock. It starts the window as the Linux launcher does, from this checkout with your
configuration file and your terminal's `PATH`, so run it again in the same cases.
`review-docket launcher --remove` takes it away; neither touches an app of that name it did
not write.

## On a Mac

On a Mac the window has a Mac's keys, menu bar, and look. (Review Docket is made and tested
on Linux; see [Setup](../README.md#setup).)

- **Its Ctrl keys are ⌘ keys**: ⌘W, ⌘T, ⌘\\, ⌘F, ⌘L, ⌘R, ⌘+, ⌘−, and ⌘0, and ⌘S in your notes.
  ⌘+click on a link opens it in a tab of your own, behind, as Ctrl+click does elsewhere.
- **Back and forward are ⌘[ and ⌘]**, as in Safari, since the Option arrows move a word at a
  time in what you type. Home is ⇧⌘H, and ⌃⌘S shows and hides the list, as Finder does its
  sidebar, since a Mac's F keys need fn. ⇧⌃⌘S closes the panels, the list's key with Shift.
- **It has a menu bar**, at the top of the screen: File, Edit, View, Go, Window, and Help,
  with the window's commands and their keys. An item is grayed while its command cannot be
  used, as its button is. File has New Tab (⌘T), Close Tab (⌘W), and Close Panels (⇧⌃⌘S).
  Close Tab is grayed unless the keyboard is in a tab of your own. View has Split Right (⌘\\),
  grayed for a tab alone in its place. Find and Open Location
  show their keys only while the keyboard is in the GitHub panel or a tab of your own, where
  those keys work.
- **Bookmark Page… (⌘D)** is in the Go menu, and works where Find does.
- **Settings… (⌘,)**, in the Review Docket menu, opens your configuration file in your text
  editor. Review Docket reads it as it starts, so what you change takes effect when you next
  open the window.
- **In a terminal**, ⌘C copies and ⌘V pastes, and keys with Control are Claude Code's,
  Control+C included. ⇧⌃⌘S still closes the panels there, and ⌘\\ splits the tab off, since a
  terminal has no use for ⌘.
- **It is Review Docket to the Mac** when you open it from the app that `review-docket
  launcher` makes (see [In your list of applications](#in-your-list-of-applications) above):
  its name and icon are in the Dock and the app switcher. Started from a terminal, those say
  "python", though the menu bar still says Review Docket.
- **Finding is a Mac's.** In the GitHub panel, and in a guide, ⌘G and ⇧⌘G go to the next match and the one
  before, opening the find box again with its words if it was closed, and ⌘E looks for what
  you picked out on the page.
- **The GitHub panel's strip is Safari's.** Its address leaves out `https://` until you
  click in it or press ⌘L, and a page loading is a line in your accent color along the
  hairline under the strip.
- **It looks like a Mac app.** The title bar has the color of the list's top bar, so the
  two read as one band; the buttons over GitHub are the Mac's own symbols; the dividers
  between the list and the panels are lines; and a place's tabs are drawn as Safari's,
  sharing the width of their bar, the one in front a lighter pill. They are still tabs to
  drag a panel by.
- **Your accent color is the highlight**: of the row you are on, the box you are typing in,
  and the Claude tab's mark, in place of the indigo it has elsewhere. Your turn stays
  indigo, its marker and its lane's name alike, as it is on every machine. Where words are
  written in your accent color, it is made a little darker or lighter, if it has to be, to
  read plainly. A new accent takes effect when you next open the window.
- **A swipe goes back and forward** in a GitHub panel, if your trackpad is set to swipe
  between pages with three fingers (System Settings, Trackpad, More Gestures). A swipe with
  two fingers only scrolls: the window cannot tell it from scrolling a page sideways.

## Your notes

A pull request's **Notes** panel is a box for whatever you want to remember as you review
it: questions for the author, things to check, a comment half worded. Plain text or
Markdown, as you like: it is kept as you typed it.

- **Markdown is colored as you type**, not drawn: headings, code and code blocks, links and
  web addresses, quotes, list markers and ticked `- [x]` boxes, and the `@names` and `#123`
  references a review is full of. The marks themselves (`#`, `**`, `>`) are dimmed. Only
  colors change, never a character's size or place, so what you see is exactly what is in
  the file. Code in a block is one color, whatever its language.

- **Misspelled words are underlined**, as they are in the browser panels: right-click one for
  corrections. See [The GitHub panel](#the-github-panel).
- **It saves as you type**, a moment after you stop, and again whenever you click away or
  switch to another tab or pull request. Ctrl+S saves at once. The line over the box says
  **Saving…** or **Saved**. Closing the panels (Shift+F9), or the window, saves anything not
  yet saved first.
- **It is a file of yours.** Each pull request's notes are `pr-<number>-my-notes.md` in the
  folder Claude's notes for it go in, `<notes_dir>/<repository>/`; the panel says where
  under the box. Open it in your own editor if you like, or keep it in git with the rest of
  your notes folder. Notes you empty are no file at all.
- **Sensitive pull requests' notes stay on this machine**, in `sensitive_notes_dir` (by
  default `notes/` in `data_dir`), as Claude's notes for them do. While sensitive pull
  requests are masked, their notes are not shown. A pull request that becomes sensitive has
  its notes moved there; one that stops being sensitive leaves them there. Without
  `notes_dir`, every pull request's notes go there, and setting `notes_dir` later leaves
  those where they are.
- **Claude can read them, and is told not to change them.** Every review's prompt ends by
  saying where your notes are, so you can say "see my notes" in its terminal: see [Your
  notes in a review](claude.md#your-notes-in-a-review).
- **A guide can add to them.** **Add to notes** in the Guide panel puts an answer or a question
  at the end, with where it is from: see [Adding to your notes](review-guides.md#adding-to-your-notes). If
  you are typing in your notes at that moment, both are kept.
- **Nothing written elsewhere is written over.** If the file changes while the panel has it
  open (in your editor, by Claude, or from another machine your notes folder is shared
  with), the panel shows the change when you next come back to it. If you had typed in the
  meantime, it stops saving and asks: **Save mine over them**, or **Load the saved notes**,
  which puts your version on the clipboard first.
