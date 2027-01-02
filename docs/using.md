# Using Review Docket

This is the reference for the list itself: what is on it, how it is kept current, and the
two lists that open over it, of mentions and of History. Two more pages have the rest:

- [Lanes](lanes.md): the rules that put each pull request in its lane, and what you can do
  to a row: pin it, snooze it, move it to another lane, or watch it.
- [The desktop window](desktop-window.md): the window that puts a pull request's GitHub
  page, its Claude review, its details, and your notes beside the list.

[Quick reference](quick-reference.md) has every picture and key on one page, and
[Getting started](getting-started.md) is the place to begin.

## The list

The list is one page: a bar across the top, filters down the left, and the lanes. It is the
same page in the desktop window and in a browser. Each row's lane, its two times, and its
pin, snooze, and lane marker are in [Lanes](lanes.md).

**The top bar** has the search box, and at its right end: how old the list is, and the
arrows that sync it (see [Syncing](#syncing)); with Claude on, the dial of
[your Claude usage](claude.md#your-claude-usage); the @ that opens
[mentions of you](#mentions-of-you); the clock that opens [History](#history); and, while a
sensitive pull request is on the list, the eye that masks their names or shows them (see
[Sensitive pull requests](data-and-privacy.md#sensitive-pull-requests)).

The search box narrows the list as you type. It only looks through the local cache, so
it costs nothing and never calls GitHub, except to look up a pull request that you name
there and that is not on your list (see [Watching any pull
request](#watching-any-pull-request)). A row is kept when every word you type is
somewhere in its title, its repository and number, its author, or its sentence. A link to
a pull request finds the row of that one alone.

**The filters down the left** narrow the list to the rows that share one thing:

- **Everything**, **Pinned**, and, once a pull request has one, **With a Claude session**.
- **Your part**: **Reviewing**, where your review was asked for, or you have reviewed or
  commented; **Developing**, the pull requests you opened; and **Watching**, the ones you
  only watch.
- **Review state**: **Draft**, or **Ready for review**, which is every pull request that is
  not a draft.
- **Epics**, **Repositories**, **People** (each pull request's author), **Labels**, and
  **Types**.

Choose one to narrow the list to it, and choose it again to take it off. One under each
heading can be on at a time, and those that are on narrow the list together, along with
what is in the search box. A heading with more than seven shows the rest under a line such
as **3 more**. While anything narrows the list, the line over the lanes says how many pull
requests it lets through, and offers **Clear filters**. On a row, the repository, the
author, an epic, a label, and the "draft" tag are links to the same filters.

**A bolt or a mountain after a row's number** says how much there is to read, to help you
choose what to review next. A bolt is one that is quick to review, and need not wait its
turn. A mountain is a large one, to put off until you have the time, or to have a
[guide](review-guides.md) made for: with [Claude reviews](claude.md#claude-reviews) on, a
row that has no session yet offers **Make a guide** under its Review button, which opens the
Guide tab. Most rows have neither mark. Your own pull requests never do, and nor do those in
Recently finished.

Rest the pointer on the mark for the figures. The first is an estimate of the lines there
are to read: under 50 is quick, and 500 or more is large. It counts a line of a test as half
a line and a removed line as a quarter, and leaves out what nobody reads, such as lock files,
pinned requirements, and translations. The lines added and removed after it are GitHub's own
count. To draw the lines elsewhere, set `quick_under` and `large_from` under `[status]` in
`config.toml`, and start the window or `serve` again; `quick_under = 0` marks none as quick.

Labels that say nothing to you, such as those a bot puts on every pull request, can be left
out with `hidden_labels` under `[status]` in `config.toml`: glob patterns, with case
ignored, as for `blocked_labels`. Rows don't show them, and they are not among the labels
to filter or group by. They are still fetched and kept, a pull request's details still give
them, and a hidden label that also matches `blocked_labels` still puts a row in Blocked,
whose explanation names it.

**Types**, in the filters on the left, narrows the list to one type of change, read from
the start of each title as from a conventional commit's: `feat`, `fix`, `refactor`, and the
rest of the types Open edX uses. `feat(api):` and `feat!:` are both `feat`, and the title
GitHub gives a revert, `Revert "…"`, is `revert`. A title that starts with anything else,
`WIP:` say, has no type. Neither does a masked row, whose title says nothing, until you
show names.

**Group by**, above the lanes, gathers each lane's rows by epic, stack, advisory, label, or
repository: see [How it finds things](#how-it-finds-things). It is one button that names
how the list is grouped, "Group by Nothing" to begin with. Choose it for the ways to group,
with a check by the one in use. While the list is grouped, the button is in the color of
Your turn.

The [desktop window](desktop-window.md#what-is-kept-and-for-how-long) opens the list with
the filters, search, and grouping you left it with.

In the window and in a browser alike, `j` and `k` move between pull requests, `Enter` opens
the selected one, `g` shows it on GitHub, `c` shows its Claude review (or, with none, the
ways to start one: its Claude panel in the desktop window, the Review button's list in a
browser), `d` shows its details, `u` shows the [guide](review-guides.md) to it, or the way to
have one made, `n` shows your notes on it, `e` opens its checkout in your
editor, `p` pins it, `s` snoozes it (or
wakes a snoozed one), `m` opens the list of lanes to move it to, `@` opens the list of
mentions, `h` opens History, and `/` jumps to the search box, to find a pull request or to
paste the link of one to watch. In a browser `Esc` closes the
details panel. Press `?` for the full list on screen.
[Quick reference](quick-reference.md) has the keys in a table.

## How it finds things

- **Tracked pull requests**: open ones where a review is requested from you or a team you
  are on, ones you have reviewed or commented on, ones you wrote, everything in the
  repositories and epics you watch, and the ones you chose to watch, from the search box or
  the list of mentions.
- **Epics**: an epic is any issue that has sub-issues, whatever its labels. A pull request
  belongs to an epic when an issue it is linked to sits under that epic. Formal links
  ("Closes #12", the Development sidebar) are preferred; mentions in either direction are
  used when there is no formal link, and are marked as inferred.
- **Stacks**: GitHub's native stacks, pull requests that target another pull request's
  branch, "depends on #12" style phrases in descriptions, and cross-repository pairs that
  mention each other.
- **Security advisories**: GitHub gives an advisory a private fork to work out its fix in,
  and names the fork for the repository and the advisory (`owner/repo-ghsa-xxxx-xxxx-xxxx`).
  A pull request belongs to the advisory whose fork it is in. One that only names an
  advisory in its title or description does not. GitHub runs no status checks in such a
  fork, so its rows have a struck circle after their number, "Checks disabled" to the
  pointer, rather than nothing, and Claude is told the same when it reads them. Run the
  tests yourself.

**Group by**, above the lanes, gathers each lane's rows under any of these, or by label or
repository. Grouped by advisory, a fix and its backports sit together under the advisory's
ID and the repository it is for, and everything that is not security work comes after.

## Watching any pull request

To put a pull request on your list that nothing else puts there, paste its link in the
search box. Any page of it will do, such as its files or one of its comments. If it is on
your list already, the list shows its row. If it is not, the app looks it up on GitHub at
once, and shows its title and author, and whether it is open, in place of the rows.

- **Watch**, or `Enter`, keeps it on your list as one you watch, without telling GitHub
  anything. A sync starts, and when it is done the box is cleared and the new row is
  selected, in whatever lane the rules give a pull request you watch. It stays while it is
  open. Press `Enter` right after you paste, and it is watched as soon as GitHub has said
  that it is open.
- **Stop watching** takes it off again: there until the sync is done, and from then on in
  its lane marker's list (see [Pull requests you only
  watch](lanes.md#pull-requests-you-only-watch)).
- **GitHub** opens it there: in your usual browser from the desktop window, and in the
  window kept for GitHub from a browser.

Nothing is watched until you say so, and looking one up changes nothing on GitHub. Only an
open pull request can be watched. One that has merged or closed has the link to GitHub and
nothing else, and so has an issue, or a pull request in a repository that your configuration
leaves out (`exclude_repos` under `[track]`).

A short name works too: `openedx/openedx-core#12`, or `openedx-core#12` when a repository of
that name is on your list. It can be an issue's as well as a pull request's, and it narrows
the list as you type it, so it is looked up only when you press `Enter` and nothing on your
list matches it. A second `Enter` watches it. A link typed by hand is looked up once you
pause. What GitHub said is kept for five minutes, and is asked for again after that.

## Syncing

The app syncs with GitHub every ten minutes while it is open (`sync_minutes` under
`[server]`), and the arrows on the top bar sync at once. They turn while a sync runs, and
while Claude reads what it brought.

Before them, the top bar says how old the list is, in a word: "now" for the first minute
after a sync, then "4m", "2h". It says more only when something needs you:

- **"Last synced 3h ago"**, in amber, once the list is older than two syncs' worth of time
  (an hour, if the app does not sync by itself), as after the computer has been asleep.
  The arrows turn amber too.
- **"Sync failed"**, in red, with red arrows, until a sync works.
- **"Reading failed"**, in red, when Claude could not read, or **"Reading stopped"**, in
  amber, once the day's readings have cost their budget.

While a sync runs it says only the age.

Choose the age for the rest. The panel says when the last sync was and what started it, how
many pull requests it found and fetched again, how long it took, and how much it fetched
from GitHub. After a failure, it says why, and when the list is from. Under that is what
Claude read after it, and how much of GitHub's hourly rate limit is left, with when it
resets. Then the ten attempts before it, newest first: syncs, pull requests fetched again
after a change on GitHub, and readings that read something or failed. The top right says
what is under way, or when the next sync is. Esc, or a click anywhere else, puts it away.

The log behind it keeps the latest 50 attempts, in the cache. It names no pull request.
`review-docket sync` adds to it too.

## Mentions of you

The lanes are for the review cycle, so they leave out much of where people ask for you: an
issue, a pull request nobody asked you to review, one that has merged since. The **@** at
the right end of the list's top bar opens a list of those places, over the list (press `@`
for it too). It covers the last 30 days (`days` under `[mentions]`), newest first, with one
row for each issue or pull request, by its latest mention.

**The count on the @** is how many issues and pull requests have a mention that this
machine found since you last opened the list. Opening it clears the count, and each row
that was new keeps a dot for as long as the list is up. A pull request already on your
list counts as well: the mention may be what moved it to Your turn. Nothing is marked read
on GitHub, and reading a notification there clears nothing here.

**Each row says** what it is and where it stands (an open, draft, merged, or closed pull
request, or an open or closed issue), its title, who mentioned you and where (in the
description, a comment, a review, or a comment on a line of a file), how long ago, and how
many earlier mentions it has. Below that are three lines of what was said, from a little
before your name, with your name in bold. A mention of a team you are on says which team
(`teams` under `[mentions]` turns those off). Mentions by bots (and by anyone under `bots`
in `[status]`), your own, and mentions inside a quoted reply or a block of code are left
out, so a reply that quotes an old mention does not count it again.

**Where its links go**:

- **A pull request on your list**: its title, or **Show in list**, closes the list of
  mentions, selects its row, and opens it, as a click on its title does: beside the list in
  the desktop window, with the panel you were last in at the front, and in the details
  drawer in a browser. The lane, group, or fold it is in is opened, and a search or filter
  that hides it is cleared. What was said goes to that comment in its GitHub panel, beside
  the list (in a browser, the window kept for GitHub), and the list stays up.
- **Anything else**: its title, **GitHub**, or what was said opens it on GitHub, at the
  comment for the last. From the desktop window that is your usual browser, since the
  panels beside the list are for pull requests on it. In a browser it is the window kept
  for GitHub.

**An open pull request that is not on your list** has two more buttons:

- **Watch** keeps it on your list, as one you watch, without telling GitHub anything. It
  joins the list with a sync that starts at once, in whatever lane the rules give a pull
  request you watch, and stays while it is open. **Stop watching**, on its row in the list
  of mentions or in its lane marker's list, takes it off again, unless something else puts
  it there.
- **I'll review** asks GitHub to add you as a reviewer, as the Reviewers box on its
  page would. The author can see that you did, and it joins your list as a request for
  your review. It is offered only where you may ask for reviews (triage access or more),
  and not on your own pull requests. While the app runs, the row offers **Won't
  review** to take it back.

Each sync looks for mentions with one search: you, and your teams, with `OR`. A search can
only say that a thread changed lately, not when it mentioned you, so the app reads the
conversation of each one that changed since it last looked, and no other. Looking for
mentions of your teams needs the `read:org` scope, which `gh` has by default. If the search
fails, the sync says so and the rest of it goes on.

## History

**History** is a record of what happened to the pull requests on your list, one day at a
time. It is for finding out quickly what has changed, and for getting back to a pull request
that merged or closed and so dropped off your list. The clock with an arrow going back round
it, on the list's top bar between the @ and the eye, opens it over the list (press `h` for
it too).

It opens on today. The arrows either side of the date, or the `←` and `→` keys, go to the
day before and after that anything moved: days when nothing did are skipped.

On a day Claude read conversations, the far end of the date's line says how many times it
was asked and what Claude Code said that cost: "23 readings by Claude, for $0.14. 2 failed."
A reading that failed is counted too, since Claude Code reports a cost for an answer that
came back in the wrong shape. It counts readings from the app and from
`review-docket read` alike, on this machine. Days before History began keeping count say
nothing about it. The same sum is what `daily_budget_usd` under `[ai]` holds the day's
readings to: see [Claude's readings](claude.md#claudes-readings).

At the head of the day, two rows of counts say how it went. The first:

- **Everything**: how many pull requests moved that day.
- **Merged**, **Closed**, and **Dropped**: how many pull requests the day took off your list
  each way. Dropped is one that left it without being merged or closed: your review request
  was withdrawn, say, or you stopped watching it.

The second has **each lane**, in the list's order, with how many pull requests stood in it
as the day began and as it ended: "Your turn 12 → 9". Today's say how many stand there now.
A lane whose count did not change shows the count alone, dimmed. On the day History began,
which it saw only part of, the lanes show only how the day ended.

Apart from Everything, a count shows only its marker and its number; resting the pointer on
one says what it counts. Each count is also a link that shows only what it counts, one at a
time. A lane shows the pull requests that ended the day in it, and under them the ones that
started the day there and left it, so that together they explain the change. Merged, Closed,
and Dropped show the pull requests the day ended that way, under a line that says so:
"Merged today". Choose the count again, or **Everything**, to see the whole day.

The search box beside History's name narrows the day on show as you type, along with the
count you chose, to the pull requests whose entry has every word you type: in the title, the
repository and number, or what happened and who did it. The counts stay the day's. `/` goes
to the box, and `↓` goes from it to the first pull request it found. What you choose and
what you search for stay as you go from day to day, until you close History.

Under the counts, each pull request that moved that day has one entry, the latest to move
first: its title, with its repository and number under it, then what happened to it that
day, in order and with the time of each. An entry with four moves or more shows the day's
first and last, with the ones in between folded away under a line such as **▸ 3 more**:
click it to open them out where they happened. They stay open while History is up, and are
folded again the next time you open it. An entry with three moves or fewer shows them all,
since a line to open one move would save no room. History writes down:

- **A move from one lane to another**, with who did what to cause it: "Their turn → Your
  turn · @alice pushed 3 commits and commented". A move Claude made by reading the
  conversation says so, with Claude's reason. One you made with the lane marker says "you
  moved it".
- **A pull request joining your list**, and why: "@carol asked for your review".
- **One leaving it**: merged or closed, and by whom, or no longer one you track.
- **One reopened**, back on your list.
- **A row going stalled**, when nobody has done anything on it for `stalled_after_days`:
  "Their turn → Stalled · quiet for 28 days". It is dated when the time ran out, whenever
  the app noticed.

Snoozing a row, waking it, and a snooze running out are not written down: a snoozed row
stays in its lane anyway. Nor is a Claude review going stale. When someone acts on such a
row later, where that moves it is written down. When the rules for lanes change, as when
Stalled came to mean four weeks in any lane, History's next look catches up quietly: a row
that went stalled is written down when it did, and one that stands elsewhere only because
the rules changed says so.

History looks after every sync, after Claude reads conversations, and when you move a row or
start, connect, stop, or remove a Claude session. It sees only what the app sees, so while
the app is closed it sees nothing: a pull request that moved twice in that time shows one
move, from where it was to where it is. Each move is dated by what caused it, as near as
GitHub's record can say (the comment, the push, the review), not by when the app noticed.
History begins with the first sync after you install it, and does not go back before that.

A pull request on your list opens from its title as its row's title does, as from the list
of mentions. So does one in [Recently finished](lanes.md#recently-finished), which is on
your list still. One that has left your list opens on GitHub: in your usual browser from the
desktop window, and in the window kept for GitHub from a browser.

A pull request that merges or closes is written down as leaving your list then, as it
always was, though Recently finished keeps it at the foot of the list a while longer. Its
time there is not written down, and its lane is not one of the counts.

Each machine keeps a History of its own, in `data_dir`, and none of it is synced. Sensitive
pull requests are masked in it as everywhere else: see
[Sensitive pull requests](data-and-privacy.md#sensitive-pull-requests).

## In a browser

`review-docket serve` is the same list as a web page. Only one Review Docket serves over a
data folder at a time: a second `serve` over the same one says which is already serving and
stops. A browser has no panels to put beside
it, so the views arrive differently. A row's title opens its details in a panel over
the list. Each row has a **GitHub** link, and every GitHub link loads into one separate
window, which opens to the right of the list and is reused from one pull request to the
next. A review's terminal gets a second window of the same kind, and `n` and `u` open your
notes on the selected row, and its guide, in windows of their own. Hold Ctrl (Cmd on a Mac)
as you click to get a browser tab instead.
