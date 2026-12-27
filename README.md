# Review Docket

Track the pull requests you review, write, or watch: which ones are waiting on you,
how they group into epics and stacks, and which Claude review session goes with each.

Review Docket is a simple tool that I made to help me deal with the stress of reviewing
pull requests in this new LLM-driven development age that we're living in. I needed
something to help me switch between the various review contexts that I was working on at
any given moment, and this is the result.

It is early, and it is built around how I work, so it may not suit your needs. It is made
and tested on Linux, it works on a Mac though it is tried there less, and it does not run
on Windows.

![The Review Docket window, showing made-up pull requests: the list in its lanes on the left, and one pull request's details open beside it.](docs/pictures/window.png)

## What it does

- It sorts pull requests into lanes by who has the next move: Your turn, Ready to merge,
  Their turn, Blocked, Not started, and Stalled. Each row says in a sentence why it is where
  it is. Plain rules over GitHub's record decide, so this part needs no AI. What merged or
  closed lately stays at the foot of the list for a day.
- In its desktop window, a pull request's GitHub page, its Claude session, its details, a
  guide to it, and your notes each have a tab beside the list, and each comes back as you left it. The same
  list is a web page and a terminal command too.
- It groups pull requests by epic, stack, security advisory, label, or repository.
- It can use Claude, which is off until you turn it on. Claude then reads each conversation
  to correct a lane where the rules could not tell, and drafts a first pass of a review from
  a prompt you write. The draft reaches GitHub as a pending review that only you can see,
  and nothing is submitted for you.
- For a large pull request, Claude can make a guide to it: a map of the change, an order to
  read it in, and a step for each part, with why the code is as it is. You can ask about any
  lines of it.
- It lists where you were mentioned, on pull requests and issues the lanes do not show. It
  keeps a day-by-day history of where your pull requests moved, and shows how close you are
  to the limits of your Claude plan.
- It runs on your own machine, and nothing is hosted. Pull requests in private repositories
  are masked until you ask to see them, and kept apart on disk.

[Why Review Docket](docs/why.md) has more on why I made it, and the choices behind it.

## Install

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), and the
[GitHub CLI](https://cli.github.com), signed in with `gh auth login`.

```bash
uv tool install "review-docket[desktop] @ git+https://github.com/ormsbee/review-docket"
review-docket init      # write a starter configuration file
review-docket doctor    # check the rest of this machine's setup
review-docket app       # open the window, which syncs with GitHub by itself
```

[Getting started](docs/getting-started.md) takes these one step at a time, from installing
it to reading your list. Claude stays off until its last part. [Setup](#setup), below, has
the detail: other ways to give it a GitHub token, running it without the desktop window, and
adding it to your list of applications.

## Documentation

- [Why Review Docket](docs/why.md): why I made it, and the choices behind it.
- [Getting started](docs/getting-started.md): from installing it to a list of your pull
  requests, and then turning Claude on if you want it.
- [Quick reference](docs/quick-reference.md): every picture and key, on one page.
- [Lanes](docs/lanes.md): the rules that put each pull request in its lane, and pinning,
  snoozing, moving, and watching one.
- [Using Review Docket](docs/using.md): the list's search and filters, how pull requests
  are found and grouped into epics, stacks, and advisories, syncing, mentions, History, and
  the web app in a browser.
- [The desktop window](docs/desktop-window.md): a pull request's GitHub page, Claude
  review, details, guide, and your notes beside the list, and the window on a Mac.
- [Claude in Review Docket](docs/claude.md): Claude's readings of conversations, and
  starting, watching, carrying on, and connecting Claude review sessions.
- [Review guides](docs/review-guides.md): having Claude make a way through a large pull request, and
  reading one.
- [Data and privacy](docs/data-and-privacy.md): where everything is kept, and how
  sensitive pull requests are kept to this machine.
- [How the Claude integration works](docs/claude-integration.md): the Claude Code commands
  and files the app relies on, and which of them are undocumented.
- [Development](docs/development.md): tests, linting, commit messages, CI, and what each
  module does.

## Setup

This is the detail behind [Install](#install).

Review Docket is made and tested on Linux. It works on a Mac too, where the window has a
Mac's keys, menu bar, and look (see [On a Mac](docs/desktop-window.md#on-a-mac)), but it is tried there
less. It does not run on Windows: it runs Claude Code on a pseudo-terminal, which Windows
does not have.

You need:

- Python 3.11 or later, and [uv](https://docs.astral.sh/uv/).
- A GitHub token. The app uses `GH_TOKEN` or `GITHUB_TOKEN` if one is set, and otherwise
  the sign-in of the [GitHub CLI](https://cli.github.com): run `gh auth login`, whose usual
  scopes include the `repo` and `read:org` the app needs. Reading GitHub Projects fields
  needs `read:project` as well (`gh auth refresh -s read:project`).
- For Claude reviews and Claude's readings: Claude Code, signed in (run `claude` once and
  use `/login`, or set `ANTHROPIC_API_KEY`), and git, which reviews check pull requests out
  with. Both features are off until the configuration turns them on, and the rest of the
  app works without either tool.

In the install command, leave out `[desktop]` for the web app and the command line alone:
the desktop window needs Qt's web view, which is about 700 MB. `uv tool upgrade
review-docket` brings it up to date. It is not on PyPI.

To open it like any other app, `review-docket launcher` puts it where your desktop lists
them. On Linux that is the list of applications GNOME, KDE, and the rest show, with its own
icon, to search for and pin; on a Mac, the Applications folder, to open from Spotlight,
Launchpad, or the Dock. This installs it, writes the configuration file, and does that, on
either:

```bash
uv tool install "review-docket[desktop] @ git+https://github.com/ormsbee/review-docket" && review-docket init && review-docket launcher
```

Then edit the configuration file to choose what to track (see below), and run `review-docket
doctor`. Run the launcher from a terminal, not from uvx: the app starts the Review Docket it
was installed from, and uvx's is cleared away with uv's cache. It records where the
configuration file is and your terminal's `PATH`, so run it again if either changes; [The
desktop window](docs/desktop-window.md#in-your-list-of-applications) has the rest.

To work on it, run it from a clone instead:

```bash
git clone https://github.com/ormsbee/review-docket.git
cd review-docket
uv sync --extra desktop
uv run review-docket init
uv run review-docket doctor
```

From a clone, put `uv run` in front of each `review-docket` command in this README and the docs.

`init` writes `~/.config/review-docket/config.toml`, a copy of
[`config.example.toml`](src/review_docket/config.example.toml) with every setting
explained. Edit it to choose what to track. Two settings can be given to `init` instead:
`--owner openedx` follows the pull requests you are involved in only under that GitHub
owner (give it more than once for more), and `--notes-dir ~/reviews` turns Claude reviews
on, with their notes in that folder. `init` never writes over a file that is there.

The configuration is per-machine. When `XDG_CONFIG_HOME` is set, the app looks in
`$XDG_CONFIG_HOME/review-docket/` instead, and `--config` or `REVIEW_DOCKET_CONFIG` points
it at a file anywhere else, for `init` as for every other command. What the app keeps
goes under `~/.local/share/review-docket/` unless the configuration says otherwise; see
[Where things are kept](docs/data-and-privacy.md#where-things-are-kept). Nothing is kept with the app's code.

`doctor` checks the configuration and the folders it names, git, the GitHub token and
what it may do, Claude Code and its version, and whether the desktop window is installed.
It says how to fix each thing it finds, and changes nothing itself. It sends one request,
to GitHub, to learn whose the token is. It does not check Claude Code's sign-in, since the
only way to is to ask Claude something.

### Before you turn Claude on

Both of the app's uses of Claude are off until the configuration turns them on. Know this
first:

- **Readings send pull request conversations to Anthropic.** With `enabled = true` under
  `[ai]`, Claude reads the description, reviews, and recent comments of each pull request
  that changed, through your Claude Code login. A reading costs about a cent with the
  default model, and readings stop for the day at `daily_budget_usd`, $5 by default.
  Sensitive pull requests are left out unless `sensitive = true` is set
  there too. See [Claude's readings](docs/claude.md#claudes-readings).
- **A review runs Claude Code unattended, on code written by strangers.** Nobody is there
  to approve what the first pass does, so the profile's `permission_mode` decides, and the
  example's profiles use `auto`, where Claude Code judges for itself what is safe. A
  review that runs a pull request's tests runs its author's code on your machine. The
  pull request's code, and whatever else Claude reads, goes to Anthropic as in any Claude
  Code session, a sensitive pull request's included if you start a review of one. See
  [Things to know](docs/claude.md#things-to-know).
- **Reviews cost what Claude Code costs.** The example's profile uses `fable`, the most
  expensive model, at high effort. `max_budget_usd` in a profile stops a first pass that
  has cost that much.
- **The usage meter asks Claude Code for its figures.** With Claude on, a dial on the top
  bar shows how close you are to your plan's limits. Opening it, and a sync once its figures
  are five minutes old, has Claude Code make a tiny call to Haiku, about $0.0002 each. See
  [Your Claude usage](docs/claude.md#your-claude-usage).
- **A finished review goes to GitHub as a pending review**, a draft that only you can see,
  which you submit or discard yourself. The app posts it; Claude is never given a way to
  post. `post_reviews = false` keeps it as a file instead. See
  [The pending review](docs/claude.md#the-pending-review).

## Use

```bash
review-docket app                     # the desktop window: the list beside GitHub
review-docket launcher                # add that window to your desktop's list of applications, or a Mac's Applications
review-docket serve                   # the web app alone, at http://127.0.0.1:8642
review-docket sync                    # fetch from GitHub into the local cache
review-docket list                    # the same lanes, in the terminal
review-docket list --group-by stack   # or: epic, advisory, label, repo
review-docket show openedx/openedx-core#978
review-docket sessions                # Claude review sessions started here, with their cost
review-docket read                    # have Claude read the conversations that changed
review-docket match                   # connect your Claude sessions to the pull requests they belong to
```

While `serve` runs it syncs with GitHub every ten minutes (`sync_minutes` in the config),
and the page picks up the result by itself. A sync only refetches the details of pull
requests that changed since the last one; `sync --full` refetches everything. The page
redraws the list only when a sync or a reading brings something new, or when you started
it, and otherwise at most every ten minutes to bring its ages up to date. So a short
`sync_minutes` does not keep moving the list under you. In the desktop window, a pull
request you review, comment on, or merge in its GitHub panel is fetched again on its own a
few seconds later. Only one Review Docket serves over a data folder at a time: opening the
desktop window stops a `serve` over the same data, since the window runs its own, and a
second `serve` says which one is serving and stops.

## License

Review Docket is licensed under the [Apache License, Version 2.0](LICENSE). It ships
[xterm.js](https://xtermjs.org) and [dagre](https://github.com/dagrejs/dagre) in
`src/review_docket/static/vendor/`, each under the MIT license that comes with it there, and
a US English dictionary in
`src/review_docket/dictionaries/`, whose words are from [SCOWL](http://wordlist.aspell.net),
under the license that comes with it there.
