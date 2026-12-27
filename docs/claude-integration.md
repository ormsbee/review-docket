# How the Claude integration works

Checked against Claude Code 2.1.335 on Linux. `claude.py` holds all of it, but for the usage
figures, which are in `usage.py`.

- **Start**: `claude -p --session-id <uuid> --name ... --model ... --effort ...
  --settings '{"permissions": {"additionalDirectories": ["<checkout>", ...]}}'` starts a
  session under an ID the app chooses, using the Claude Code login on the machine. The
  folders after the checkout are the `add_dirs` of the environments the review was given,
  and their `allowed_tools` join the profile's in `--allowedTools`. The prompt goes in on
  standard input. The process is detached, so a review keeps running if
  the web app is restarted, and is picked up again from its log.
- **Cost**: the run's JSON stream ends with `total_cost_usd`.
- **Usage figures**: the same stream has a `rate_limit_event` line after each answer. Its
  `rate_limit_info` gives the 5-hour and weekly windows under `unifiedWindows`, each with
  `utilization` from 0 to 1 and `resetsAt`; each model's own weekly limit under
  `usageScopes`, by an id, as `claimed` when the run's model counts against it and under
  `others` when not; and `overageStatus` and `isUsingOverage` for extra usage. A run's
  model, from its `init` line, names the limit it claimed: at start, a limit with no name is
  named from the newest first-pass log in `data_dir/session-logs` that claimed it. The meter on
  the top bar takes the figures from first passes, and from a check: `claude -p --safe-mode
  --system-prompt ... --model haiku --output-format stream-json --verbose
  --no-session-persistence --tools ""`, with a one-word prompt on standard input. Checked
  against 2.1.351.
- **Make a guide**: `claude -p --session-id <uuid> --name ... --model ... --effort ...
  --permission-mode dontAsk --restricted --safe-mode --strict-mcp-config --settings
  '{"permissions": {"additionalDirectories": ["<checkout>"]}}' --tools Read,Grep,Glob,Write
  --allowedTools Read Grep Glob "Edit(guide/**)"` runs in a folder made for it under
  `data_dir/guides/`. Checked against 2.1.358: it can read that folder and the checkout, and
  nothing else, and write only under `guide/`. A correction is the same command with
  `--resume <uuid>` in place of the ID and name. The `total_cost_usd` of a resumed run
  includes the runs before it.
- **Answer a question about a guide**: the same command with `--resume <uuid>`, less `Write` and
  what allows it, and the question on standard input. The answer is the run's `result`. What it
  cost is worked out from the session's transcript, since the run gives only the whole session's.
  The app keeps the question in its logs until it is answered, so an answer that is on its way
  when the app stops is taken in when it starts again.
- **Update a guide**: the same command as a correction, with a prompt of its own and the model and
  effort you chose. What Claude reads is in `material/update-1/` in the guide's folder, and what it
  writes in `guide/update-1/`, with the next number each time, so what it wrote before is left
  alone. The app takes the update in only once all of it is there and has been checked. To say
  which steps changed, it fetches the pull request's newest commit and its base branch into refs
  of its own, `refs/review-docket/newest/<number>/`, and no checkout moves. It keeps the commit the
  guide covers under `refs/review-docket/guide/<number>`, since after a force push nothing else might.
- **Make an interactive** for a guide, or change one: the same command as for a question, with `Write`
  and `"Edit(interactive/**)"` allowed, and `Edit` as well for a change. Claude writes
  `interactive/<question>.html` in the guide's folder, and the app keeps a copy beside the guide.
  `interactive.py` says what the page is served with, and why it can do nothing but run its own
  script. In the desktop window, `--isolate-origins=<this app's address>` gives its frame a process of
  its own. Without that, a script in it that never ends would stop the page around it (checked with Qt
  6.12).
- **Ask for one with real numbers**: `claude --resume <uuid> "<what to ask>" ...` in the session's
  terminal, with the same options as any session carried on there. Claude writes
  `interactive/<question>.measured.html`, and the guide's page takes it in when it next looks.
- **Get code from outside the repository** for a guide, an update, or an answer: there is no tool for
  it, since `--safe-mode` leaves out the MCP servers in `--mcp-config` too (checked against 2.1.358).
  Claude ends its turn with a line that begins `Need:` and names what it wants (`outside.py`). The app
  gets that and goes on with `--resume <uuid>` and the same options, with a folder more in
  `additionalDirectories` for each. The session's cache still holds, so that costs little by itself.
  What a session was given is in `data_dir/guides/<uuid>.outside.json`. GitHub is asked whether a
  repository is public each time, through GraphQL. A repository comes from the app's own clone as a
  working tree of one commit, with `core.symlinks=false`. A library comes from the JSON pages of
  `pypi.org` and `registry.npmjs.org`, and is checked against the hash they give.
- **Post the review**: when a first pass ends, the app reads the file it wrote and posts it
  through GitHub's GraphQL API, signed in as the GitHub command-line tool is:
  `addPullRequestReview` with no `event`, which is what leaves a review pending, and then
  `addPullRequestReviewThread` for each comment (`pending.py`). A comment you write in a guide goes
  the same way, and takes nothing of Claude. If you have no pending review, it is in the request
  that begins one, at the commit its lines were found at (`guide_github.py`).
- **Carry on in a terminal**: `claude --resume <uuid> --model ... --effort ...
  --permission-mode ...`, with the same `--settings`, runs on a pseudo-terminal held by a
  small process of its own (`holder.py`), started detached for each session so that the
  session outlives the app. The holder keeps the latest megabyte of output and listens on a
  Unix socket, only this user's, under `data_dir/terminals/`. The app's server connects
  there (`terminal.py`), and joins any holders still running when it starts. A page draws
  the terminal with [xterm.js](https://xtermjs.org), which is shipped in
  `static/vendor/xterm/`, and a WebSocket carries the output one way and the typing the
  other. The socket is refused to any page that is not this app's own.
- **Open in the desktop app**: `claude --desktop --resume <uuid>` hands the session over
  as `local_<uuid>`. It needs a terminal, so the app runs it under a pseudo-terminal. It
  refuses `--session-id`, `--model`, `--effort`, and `--name`, which is why the desktop app
  cannot start the session itself. On Linux it needs 2.1.335 or later; when the `claude`
  on the PATH is older, the app uses the copy inside the desktop app for this one step.
- **Return to it**: opening `claude://claude.ai/epitaxy/local_<uuid>` (with `xdg-open`, or
  `open` on macOS) brings that session to the front.
- **Afterwards**: the session's transcript under `~/.claude/projects/` says whether Claude
  is mid-turn or waiting, and carries the token counts that later costs are estimated from.
- **Found on GitHub**: Claude Code sets `CLAUDE_CODE_SESSION_ID` for every command it runs,
  in a terminal, in the desktop app, and headless, which is how a session can name itself
  in what it writes. A session is on this machine when `~/.claude/projects/*/<uuid>.jsonl`
  exists, and its transcript gives the folder it runs in and the model it used.

The link format, the transcript format, and the usage figures are not documented, so they
may change. All are read defensively: if one stops working, sessions still start and finish,
and only the jump back, the live state after hand-off, or the usage meter's figures are lost.
