# Data and privacy

## Where things are kept

The configuration file is `~/.config/review-docket/config.toml`, or wherever `--config` or
`REVIEW_DOCKET_CONFIG` says. Everything else is in three folders, which `[paths]` and
`[sessions]` can move. Relative paths there are read from the configuration file's folder.

| Folder | Holds | Leaves this machine? |
|---|---|---|
| `data_dir`, by default `~/.local/share/review-docket/local/` | The cache of GitHub data, with Claude's readings and the mentions of you found lately; the app's clones and pull request checkouts; the list of Claude sessions and the logs of their first passes; what Claude read and wrote as it made each guide, in `guides/`, and the code from outside the repository that it asked for, in `outside/`; the desktop window's browser profile, with its GitHub sign-in, and its layout: its size, zoom, each pull request's arrangement of panels, the page its GitHub panel was left on, and the pages its browser tabs of your own were left on and any names you gave them, and the pull request it last had open; your bookmarks, in `bookmarks.json`; the words you added to the spellcheck's dictionary, in `words.txt`; when you last opened the list of mentions on this machine; History, where your pull requests moved, day by day, and what Claude's readings cost each day; the figures behind the Claude usage meter, and the model each model's own limit belongs to, in `claude-usage.json`; the sockets of Claude sessions' terminals, in `terminals/`; which process serves the app over this data, and on which port, in `server.lock`; and, for sensitive pull requests, your pins (and when you set them), lane changes, snoozes, pull requests you chose to watch, the finished ones you cleared off the list, review notes, finished guides, and your own notes from the Notes panel (all of them, without `notes_dir`) | Never |
| `state_dir`, by default `~/.local/share/review-docket/shared/` | Your pins (and when you set them), lane changes, snoozes, pull requests you chose to watch, and finished ones you cleared off the list, for all other pull requests, one small file each | Meant to be shared between your machines (not automated yet) |
| `notes_dir` | Review notes and drafts for all other pull requests, and your own notes on them from each one's Notes panel (`pr-<number>-my-notes.md`), and finished guides to them with the lines of code they show, what you asked about them, and the interactives Claude wrote for you (`pr-<number>-guide/`) | Yours to share; a git repository works well |

When `XDG_DATA_HOME` is set, the two defaults are under `$XDG_DATA_HOME/review-docket/`
instead.

Opening the Guide tab of a pull request that has commits newer than its guide fetches them from
GitHub into the app's clone, to say which steps they change (see [When there are new
commits](review-guides.md#when-there-are-new-commits)). Nothing is sent to Claude for that.

When Claude asks for [code outside the repository](review-guides.md#code-outside-the-repository) as
it makes a guide or answers a question about one, the app fetches it from GitHub, PyPI, or npm. PyPI
and npm are asked for a library by its name and version, and are told nothing of the pull request.
That is so for a sensitive pull request as well. The copies are in `outside/` in `data_dir`. One that
no guide's session has any more is deleted after a day, and one that has not been used for 30 days is
deleted as well: Claude can ask for it again. `fetch_code = false` under `[guide]` turns this off.

Pull request checkouts can be moved out of `data_dir`: all of them with `checkouts_dir`
under `[sessions]`, or one repository's with `checkouts_by_repo`. Wherever they go, the app
never sends them anywhere.

A Claude session in a terminal is held by a small process of its own, which keeps running
when the app closes (see [Carrying a review on](claude.md#carrying-a-review-on)). It keeps
the latest megabyte of what Claude printed there in memory, never on disk, and listens on a
socket that only you can reach. The socket's name is made from the session's ID and says
nothing else. A socket's path can only be about 100 characters long, so when `data_dir` is
too deep for that, the sockets go in a folder of yours in the system's temporary folder
instead, `review-docket-<your user ID>/`.

## What is sent to GitHub

The app reads from GitHub when it syncs, when you open something that needs the latest, and when you
paste a pull request's link in the search box that is not on your list, to say what it is. It
changes something there only when you press a button for it: to ask for your own review or take
yourself off a pull request's reviewers, and to put comments in your pending review. The one
exception is the review that a Claude first pass drafted, which goes there as a pending review once
the pass has finished, unless `post_reviews = false` is set (see [The pending
review](claude.md#the-pending-review)). Nobody but you can see a pending review, and the app has no
way to submit one.

Of a review comment that you write in a guide:

- **Opening the box for one sends nothing you have written.** The app asks GitHub for the pull
  request's newest commit and for your pending review on it, to say where the comment can go. If it
  lacks that commit, it fetches it into its own clone.
- **Add to pending review sends the text in the box, as you see it there,** with the file and lines
  it goes on. Nothing else of the guide is sent, and Claude is not asked for any of it.

Your notes are never sent to GitHub, and what you add to them from a guide stays in their file.

## Sensitive pull requests

Pull requests in private repositories (and any repositories you list under `[sensitive]`)
are treated as sensitive. Nothing about them is written to `state_dir`, not even their names.
The web app and `list` hide both the repository and the title unless you ask to see them,
because the name of an advisory fork is itself a disclosure. On the command line that is
`--show-sensitive`. In the web app it is the eye at the right end of the top bar, which is
there while anything is masked: struck through while names are masked (rest the pointer on it
for how many), and open and outlined while they are shown. Click it to switch between the two. Set `track = false` under `[sensitive]` on a
machine that should not fetch them at all.

Grouping by advisory keeps to the same rule. While names are masked, each advisory's group
is headed "Security advisory 1", "Security advisory 2", and so on, and nothing in the page
carries the advisory's ID. An advisory has the same number in every lane.

A masked row's GitHub link still opens the pull request's own page. It goes by way of this
app (`/pr/<id>/github`), which sends the browser on, so that the address shown when the
pointer rests on the link does not name the repository either.

The list of mentions keeps to the same rule. A mention in a sensitive repository is kept
in the cache like the rest, but while names are masked its row says only "Sensitive pull
request, masked" (or issue): no repository, no title, no file, and none of what was said.
Its links go by way of this app (`/mentions/<id>/github`), as a masked row's do. With
`track = false` under `[sensitive]`, mentions there are not fetched at all.

So does the search box. A sensitive pull request that you look up there shows no title while
names are masked. A link to one on your list finds its row, which stays masked. If you watch
one, that choice is kept on this machine only, as all your choices about sensitive pull
requests are.

History keeps to the same rule. It records sensitive pull requests like the rest, in
`data_dir`, but while names are masked their entries say only "Sensitive pull request,
masked", name no label, and leave out Claude's reasons. Their links go by way of this app
(`/history/<id>/github`), as a masked row's do.

Claude reads the conversations of sensitive pull requests only when `sensitive = true` is
set under `[ai]`. The readings stay in `data_dir`, and while names are masked the page shows
where a reading put the pull request but not what it said.

A Claude review of a sensitive pull request works the same way, with three differences:
it starts in a notes folder inside `data_dir` (`sensitive_notes_dir`) rather than in the one
you share, its session name leaves out the pull request's title, and while names are
masked the page shows its state and cost but not what Claude is doing.

Your own notes on a sensitive pull request, from its Notes panel, go in that same folder, and
while names are masked the panel shows none of them. A pull request that becomes sensitive
has its notes, and its guide, moved there from the folder you share. One that stops being
sensitive leaves them there: the app never moves notes into the folder you share.

The web app listens on the loopback address only, refuses requests addressed to any other
host name, and refuses writes that come from another site.
