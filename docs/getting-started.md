# Getting started

This page takes you from nothing to a list of your pull requests, sorted by whose turn it
is. Claude stays off until the last part, and until then the app costs nothing and talks
to nothing but GitHub.

## Before you start

- **A Linux machine, or a Mac.** Review Docket is made and tested on Linux. It works on a
  Mac too, but it is tried there less. It does not run on Windows.
- **Python 3.11 or later, and [uv](https://docs.astral.sh/uv/).**
- **The [GitHub CLI](https://cli.github.com), signed in.** Run `gh auth login` if you have
  not. The app uses that sign-in to read GitHub, and its usual scopes are the ones the app
  needs. If `GH_TOKEN` or `GITHUB_TOKEN` is set, the app uses that token instead.

## 1. Install it

```bash
uv tool install "review-docket[desktop] @ git+https://github.com/ormsbee/review-docket"
```

`[desktop]` brings the desktop window, which shows each pull request's GitHub page beside
the list. It needs Qt's web view, which is about 700 MB. Leave `[desktop]` out to use the
list in a browser instead; running the command above later adds the window.

If your shell cannot find `review-docket` afterwards, run `uv tool update-shell` and open a
new terminal. To bring the app up to date later:

```bash
uv tool upgrade review-docket
```

### To work on the code

If you mean to change Review Docket, and not only use it, run it from a clone instead of
installing it as a tool:

```bash
git clone https://github.com/ormsbee/review-docket.git
cd review-docket
uv sync --extra desktop
```

`uv sync` makes a virtual environment in the clone, `.venv`, with the app, the desktop
window, and what the tests and the linter need. The app there runs from the clone's own
files, so a change you make is what runs the next time you start it.

From the clone, put `uv run` in front of every `review-docket` command on this page:
`uv run review-docket init`, `uv run review-docket app`, and so on. To bring the clone up
to date, run `git pull`, and then `uv sync --extra desktop` again.

A clone reads the same configuration file and keeps the same data as an installed copy, so
it shows your own pull requests, and only one window can be open at a time. To try a change
on made-up pull requests instead, there is a demo. [Development](development.md) has it,
with the tests, the linter, and how commit messages are written.

## 2. Set it up

```bash
review-docket init --owner openedx
```

This writes `~/.config/review-docket/config.toml`, with every setting explained in it.
`--owner openedx` keeps the list to pull requests under that GitHub owner. Give it more
than once for more owners, or leave it off to follow the pull requests you are involved in
everywhere. `init` never writes over a file that is there.

As written, the file follows the open pull requests where your review was asked for (of
you, or of a team you are on), the ones you have reviewed or commented on, and the ones you
opened. Two things are worth changing before the first sync:

- **`bots`, under `[status]`.** Activity by a bot never passes the turn. GitHub marks most
  bots itself, but some are ordinary accounts. For Open edX, set
  `bots = ["openedx-webhooks", "edx-status-bot"]`.
- **`watch_repos` and `watch_epics`, under `[track]`.** These follow every pull request in a
  repository, or under an epic and its sub-issues, whether or not you are involved.

Leave `[ai]` and `[sessions]` alone for now. Then check the rest of the machine:

```bash
review-docket doctor
```

It prints something like this, and changes nothing:

```text
ok    Configuration   ~/.config/review-docket/config.toml
ok    Data            ~/.local/share/review-docket/local (made when first needed)
ok    Shared state    ~/.local/share/review-docket/shared (made when first needed)
note  Review notes    Claude reviews are off until notes_dir is set under [sessions].
ok    git             2.53.0
ok    GitHub          Signed in as you, with the token from the GitHub CLI's sign-in.
ok    GitHub scopes   The token has repo and read:org.
ok    Claude Code     2.1.348, at ~/.local/bin/claude
ok    Desktop window  Qt's web view and the docking library are installed.

All set.
```

A `note` is something to know, not something wrong. A `warn` or a `FAIL` has a `Fix:` line
under it that says what to run.

## 3. Open it

```bash
review-docket app
```

The window opens on the list, and the first sync starts by itself: the arrows of Sync now,
on the top bar, turn, and the list fills in when it ends. Fifty pull requests take about
half a minute. After that the app syncs every ten minutes while it is open, and only
fetches what changed.

![The window with the list alone: pull requests in each lane, and Recently finished at the foot.](pictures/list.png)

The pictures on this page are of made-up pull requests, on a dark desktop. On a light one,
the window is light.

- **Without the desktop window**, run `review-docket serve` and open
  <http://127.0.0.1:8642> in a browser. It is the same list. See
  [In a browser](using.md#in-a-browser) for what differs.
- **The window has its own sign-in to GitHub**, apart from your browser's. The first pull
  request you open shows GitHub's page signed out. Sign in there once, and it is kept.

### Add it to your applications

So far the window opens from a terminal. To open it as you open any other application, run
this once, in a terminal:

```bash
review-docket launcher
```

- **On Linux**, it adds Review Docket, with its icon, to the list of applications that
  GNOME, KDE, and other desktops show. Search for it there by name, and pin it as you would
  anything else.
- **On a Mac**, it makes `Review Docket.app` in the Applications folder of your home. Open
  it from Spotlight, Launchpad, or the Finder, and keep it in the Dock if you like.

It starts the desktop window, so it needs the `[desktop]` install from step 1, and the
configuration file from step 2.

What it adds records three things as they were when you ran it: where the app is installed,
where your configuration file is, and your terminal's `PATH`, which is how the app finds
`git`, `gh`, and `claude`. Run it again if one of them changes. To take Review Docket out
of your applications again:

```bash
review-docket launcher --remove
```

From a clone, run `uv run review-docket launcher`. Review Docket then starts from the
clone, with whatever code the clone holds at the time, a half-finished change included. Run
it again if you move the clone.

## 4. Read the list

Every pull request is in one lane, named for who has the next move:

| Lane | Meaning |
|---|---|
| Your turn | Someone is waiting on you. |
| Ready to merge | Approved and passing. It only needs merging. |
| Their turn | You are waiting on the author, or on reviewers. |
| Blocked | Waiting on someone outside the review. |
| Not started | Review has not begun. |
| Stalled | Nobody has acted on it for four weeks. |

Under them, set apart, **Recently finished** keeps what merged or closed while it was on
your list for a day, with its Claude sessions, details, and notes, in case you want to look
back. It marks each with GitHub's merged or closed picture in place of a lane marker.

Your turn puts the longest wait first, so the place to begin is its top row.

![One row of the list, in Your turn.](pictures/row.png)

A row has, down its left side:

- **The lane marker**: two small cells. The left is you, the right is them, and a filled
  cell has the next move.
- **The title**, and under it **a sentence that says why the row is in this lane**: "You
  started a review 5 days ago and have not submitted it."
- **Where it belongs**: its repository and number, its author, and its epic, stack, and
  labels where it has them. The repository, author, epic, and labels are links that narrow
  the list to them.

And at its right:

- **Two times**, as `2d | 4h`, level with the title: how long it has been waiting, then how
  long since a person last acted on it.
- **Claude**, when the pull request has a Claude session: a button that shows the session in
  its Claude tab, outlined in the highlight color when Claude is waiting on you. Under it, in
  small type, is what the session is doing ("Input needed") and what its sessions have cost.
  With Claude on, a row with no session has a **Review** button there instead, to start one.
- **"Zz" and a pushpin**, to snooze it and to pin it.

In a list 640 pixels wide or less, as beside GitHub with the divider pulled in, a row is laid
out to save width. The Zz and pushpin keep its top right corner, and the title runs across
the row and wraps around them. Last comes one line: the two times at the left, and at the
right what the Claude session is doing and its cost, then the Claude button, or the button
to start a review.

Three more things you may see on a row:

- **Binoculars** before the sentence mean you only watch it: you are neither its author nor
  one of its reviewers.
- **unsure** after the sentence means the rules could not tell whether the author is
  finished: commits pushed, say, with no reply.
- **"Sensitive pull request, masked"** in place of a title is a pull request in a private
  repository. Its names stay off the screen until you choose the eye at the right end of the
  top bar. See [Sensitive pull requests](data-and-privacy.md#sensitive-pull-requests).

If a row is in a lane you did not expect, its sentence is the place to start, and its
details (press `d`) show what the sentence rests on. [Lanes](lanes.md) has the rules
in full.

## 5. Work through it

In the desktop window, press `Enter` on a row, or choose its title, and the pull request
opens beside the list with five tabs: **GitHub**, **Claude**, **Details**, **Guide**, and
**Notes**.
Review it in the GitHub tab as you would in a browser. A few seconds after you submit a
review, comment, or merge there, the row moves to the lane it now belongs in: merged, to
Recently finished. With Claude turned on, the Guide tab can take you through a large pull
request part by part: see [Review guides](review-guides.md). The Notes tab is for whatever you want to remember as you review, saved
as you type: see [Your notes](desktop-window.md#your-notes).

![A pull request open beside the list, with its Details tab in front.](pictures/window.png)

The list is made to be worked from the keyboard:

| Key | What it does |
|---|---|
| `j` `k` | Move down and up the list |
| `Enter` | Open the selected pull request |
| `g` `c` `d` `u` `n` | Show its GitHub page, its Claude review, its details, its guide, your notes on it |
| `e` | Open its checkout in your editor |
| `p` | Pin it to the top of its lane |
| `s` | Snooze it: set it aside for a week, or until someone next acts on it |
| `m` | Move it to another lane, which holds until someone next acts on it |
| `/` | Go to the search box, to find a pull request on your list, or to paste the link of one to watch |
| `@` | Show where you were mentioned lately, on pull requests and on issues |
| `h` | Show History: what happened to your pull requests, one day at a time |
| `?` | Show every key |

The filters down the left narrow the list to your part in it (reviewing, developing, or
watching), or to one epic, repository, person, label, or type of change. **Group by**, above
the lanes, gathers each lane's rows by epic, stack, advisory, label, or repository.

Each pull request you open comes back as you left it, a half-written comment included, so
you can move between them without losing your place. [The desktop window](desktop-window.md)
says what else the window can do.

## 6. Turn Claude on, if you want it

The app uses Claude in two ways. They are separate, both are off, and the list above works
without either. Each needs [Claude Code](https://claude.com/claude-code) installed and
signed in. The configuration is read when the app starts, so close the window and open it
again after changing it.

### Readings: Claude says whose turn it is

The rules read who did what and when. They cannot read meaning: "ready for another look"
and "still working on it" look the same to them. With readings on, Claude reads the
conversation of each pull request that changed and corrects its lane. To turn them on,
find `enabled = false` under `[ai]` in the configuration file, and change it:

```toml
enabled = true
```

Know this first:

- **Conversations go to Anthropic.** Claude is shown each pull request's description,
  reviews, and recent comments, through your Claude Code sign-in.
- **A reading costs about a cent** with the default model, so a first pass over 60 pull
  requests is under a dollar. Later passes read only what changed. Readings stop for the
  day once they have cost `daily_budget_usd`, $5 unless you change it.
- **Sensitive pull requests are left out** unless you set `sensitive = true` there too.

A row whose lane or sentence comes from a reading carries a **Claude's reading** tag. Rest
the pointer on it for what the rules alone said. See
[Claude's readings](claude.md#claudes-readings).

### Reviews: Claude writes a first pass

With reviews on, each row has a **Review ▾** button. It checks the pull request out with
git, in a clone of the app's own, runs Claude Code on it in the background, and posts what
Claude wrote to GitHub as a pending review: a draft that only you can see, to read, change,
and submit or discard yourself. Afterwards the session carries on in a terminal in the pull
request's Claude tab.

Know this first:

- **The first pass runs unattended, on code written by strangers.** Nobody is there to
  approve what it does, so the profile's `permission_mode` decides. The starter profile's
  is `auto`, where Claude Code judges for itself what is safe. A review that runs a pull
  request's tests runs its author's code on your machine.
- **It costs what Claude Code costs.** The starter profile uses `fable`, the most expensive
  model, at high effort. `max_budget_usd` in a profile stops a first pass that has cost
  that much.
- **The code goes to Anthropic**, as in any Claude Code session.
- **Nothing is submitted for you.** Claude is never given a way to post to GitHub. The app
  posts its review as pending, and only you submit it.

To turn reviews on, make a folder for review notes:

```bash
mkdir -p ~/reviews
```

Then find the `notes_dir` line under `[sessions]` in the configuration file, which starts
with a `#`, and take the `#` off:

```toml
notes_dir = "~/reviews"
```

Run `review-docket doctor` again to check it. A profile, further down the same file, is one
way of starting a review: its prompt, model, effort, and skills. Change the starter profile,
or add your own, so that a review starts from your own prompt. See [Claude
reviews](claude.md#claude-reviews), [Profiles](claude.md#profiles), and [Things to
know](claude.md#things-to-know).

## Where to go next

- [Why Review Docket](why.md): why it was made, and the choices behind it.
- [Quick reference](quick-reference.md): every picture and key, on one page.
- [Lanes](lanes.md): the rules that put each pull request in its lane, and pinning,
  snoozing, moving, and watching one.
- [Using Review Docket](using.md): search and filters, mentions, History, syncing, and how
  pull requests are grouped into epics, stacks, and advisories.
- [The desktop window](desktop-window.md): everything the window can do.
- [Claude in Review Docket](claude.md): readings and reviews in full.
- [Data and privacy](data-and-privacy.md): where everything is kept, and how sensitive pull
  requests are kept to this machine.
