# Quick reference

Every picture and key in Review Docket, on one page. In the app, rest the pointer on a
picture and it says what it does, and press `?` for the keys.

## Lanes

A row's marker has two cells. The left cell is you, the right cell is them, and a filled
cell has the next move. [Lanes](lanes.md) has the rules.

| Marker | Lane | Meaning |
|---|---|---|
| <img src="pictures/legend/your-turn.png" width="30" height="26" alt="Two cells, the left one filled."> | Your turn | Someone is waiting on you. |
| <img src="pictures/legend/ready-to-merge.png" width="30" height="26" alt="Two cells, both filled green."> | Ready to merge | Approved and passing. It only needs merging. |
| <img src="pictures/legend/their-turn.png" width="30" height="26" alt="Two cells, the right one filled."> | Their turn | You are waiting on the author, or on reviewers. |
| <img src="pictures/legend/blocked.png" width="30" height="26" alt="Two cells, both hatched."> | Blocked | Waiting on someone outside the review. |
| <img src="pictures/legend/not-started.png" width="30" height="26" alt="Two cells, both empty."> | Not started | Review has not begun. |
| <img src="pictures/legend/stalled.png" width="30" height="26" alt="Two cells, both empty, with dotted edges."> | Stalled | Nobody has acted on it for four weeks. |
| <img src="pictures/legend/merged.png" width="30" height="26" alt="GitHub's picture of a merged pull request, in purple."> | Recently finished | Merged. It stays on the list for a day. |
| <img src="pictures/legend/closed.png" width="30" height="26" alt="GitHub's picture of a closed pull request, in red."> | Recently finished | Closed without merging. It stays for a day too. |

## On a row

| Picture | What it is |
|---|---|
| <img src="pictures/legend/your-turn.png" width="30" height="26" alt="Two cells, the left one filled."> | **The lane marker**, at the left end. Choose it, or press `m`, to move the row to another lane. |
| <img src="pictures/legend/binoculars.png" width="30" height="26" alt="Binoculars."> | **Binoculars**, before the row's sentence: you only watch this pull request. You are neither its author nor one of its reviewers. |
| <img src="pictures/legend/checks-pass.png" width="30" height="26" alt="A green check."> | **Checks pass**, right after the pull request's number: what GitHub's status checks say. Rest the pointer on any of these four for the words. |
| <img src="pictures/legend/checks-fail.png" width="30" height="26" alt="A red cross."> | **Checks fail.** |
| <img src="pictures/legend/checks-running.png" width="30" height="26" alt="A ring of dots."> | **Checks running.** |
| <img src="pictures/legend/checks-disabled.png" width="30" height="26" alt="A circle struck through."> | **Checks disabled.** The pull request is in a security advisory's private fork, where GitHub runs no checks. |
| <img src="pictures/legend/size-quick.png" width="30" height="26" alt="A bolt."> | **Quick to review**, after the checks: under 50 lines to read (`quick_under`). Rest the pointer on it for the figures. |
| <img src="pictures/legend/size-large.png" width="30" height="26" alt="A mountain."> | **Large**: 500 lines to read, or more (`large_from`). See [The list](using.md#the-list) for how they are counted. |
| <img src="pictures/legend/snooze.png" width="30" height="26" alt="Zz."> | **Snooze** (`s`). Sets the row aside at the foot of its lane for a week, or until someone next acts on it. Choose it again to wake the row. |
| <img src="pictures/legend/pin.png" width="30" height="26" alt="A pushpin."> | **Pin** (`p`). Keeps the row at the top of its lane, and out of Stalled. |
| <img src="pictures/legend/clear.png" width="30" height="26" alt="A check."> | **Clear**, where Snooze would be on a row in Recently finished. Takes the row off the list for good. |

Pin and Snooze are outlined when off and colored when on.

| Words | Meaning |
|---|---|
| `2d \| 4h` | How long the pull request has waited, then how long since a person last acted on it. One time alone means the two are the same, and `?` is a wait the app cannot tell. |
| draft, merge conflicts | What GitHub says of the pull request. Choose draft to see only drafts. |
| moved by you | You chose this lane. It holds until someone next acts on the pull request. |
| unsure | The rules cannot tell whether the author is finished. |
| Claude's reading | The lane or the sentence comes from Claude's reading of the conversation. Rest the pointer on it for what the rules alone say. |
| snooze ended | Its snooze ran out, and nothing has happened to it since. |
| Waiting on, and names | In Blocked: who or what the pull request waits on. |
| leaves in 22h, kept by your pin | In Recently finished: when the row leaves the list. |
| Review | Starts a Claude review, and lets you choose how. It is there once reviews are on. |
| Claude | Shows the row's Claude session in its Claude tab. It is outlined in the highlight color when Claude is waiting on you. |
| Reviewing, Review ready, Input needed, and the like, with a cost, under Claude | What the row's Claude session is doing, and what all its sessions have cost. [Claude reviews](claude.md#claude-reviews) has what each label means. |

## The top bar

| Picture | What it is |
|---|---|
| <img src="pictures/legend/sync.png" width="30" height="26" alt="Two arrows going round."> | **Sync now.** Fetches your pull requests from GitHub. It turns while a sync runs. Before it is the age of the list ("now", "4m"): choose the age for the details of the last sync. |
| <img src="pictures/legend/usage.png" width="30" height="26" alt="A dial with its needle."> | **Claude usage**, with Claude on. The dial turns amber from 75% of a limit of your Claude plan, and red at a limit. Choose it for the figures. |
| <img src="pictures/legend/mentions.png" width="30" height="26" alt="An at sign."> | **Mentions** (`@`). Where you were mentioned lately, on pull requests and on issues, with a count of the new ones. |
| <img src="pictures/legend/history.png" width="30" height="26" alt="A clock with an arrow going back round it."> | **History** (`h`). What happened to your pull requests, one day at a time. |
| <img src="pictures/legend/names-masked.png" width="30" height="26" alt="An eye struck through."> | **Names masked.** Sensitive pull requests are on the list with their names masked. Choose it to show them. |
| <img src="pictures/legend/names-shown.png" width="30" height="26" alt="An eye."> | **Names shown.** Choose it to mask them again. |

Above the lanes, beside **Group by**:

| Picture | What it is |
|---|---|
| <img src="pictures/legend/explanations-shown.png" width="30" height="26" alt="A line with two shorter lines set in under it."> | **Explanations** (`w`). Pressed, in color, while each row's sentence and each lane's line show, as they do to begin with. Choose it to hide them and fit more on the screen. The row you are on still gives its own. |
| <img src="pictures/legend/explanations-hidden.png" width="30" height="26" alt="Three even lines."> | **Explanations hidden.** Choose it, or press `w`, to show them again. |
| <img src="pictures/legend/expand-all.png" width="30" height="26" alt="Two chevrons pointing apart."> | **Expand all.** Opens every lane and group. Snoozed rows stay folded away. |
| <img src="pictures/legend/collapse-all.png" width="30" height="26" alt="Two chevrons pointing together."> | **Collapse all.** Closes every lane, group, and fold. |

## In the desktop window

| Where | Picture | What it does |
|---|---|---|
| The strip over the panels, at its left end | A window with its side pane | Hides the list, and brings it back. |
| The strip, before Reset tabs | `</>` | **Open in VS Code.** Opens the pull request's checkout in your editor, checking it out first if it has none yet. |
| The strip, near its right end | A window with three tabs and an arrow going round | **Reset tabs.** Puts the pull request's panels back as tabs of one place, with your own tabs after them. |
| The strip, at its right end | A window with its side pane on the right | **Close panels.** Gives the list the whole window. Nothing is closed for good. |
| After the last tab of a place | A plus | **New tab.** Opens a blank browser tab of your own there. |
| On a tab of your own | A cross | Closes the tab. A middle click on the tab does too, and so does `Ctrl` `W` in it. |
| A tab of your own, double-clicked | A box in place of its name | Name the tab yourself. Empty the box to go back to the page's name. |
| Over the GitHub panel, and each tab of your own | Arrows, a house, and the address | Back, forward, reload, and home, which goes to the pull request's own page. |
| Over the GitHub panel, and each tab of your own, at the end of the address | A star | **Bookmark this page.** Filled in for a page that has a bookmark: choose it to rename or remove the bookmark. |
| Over the GitHub panel, and each tab of your own, after the address | A box with an arrow going out of it | **Open in browser.** Hands the page to your usual browser. |
| The Claude tab | A mark that pulses | Claude is at work. |
| The Claude tab | A dot in the highlight color | Review ready, Input needed, or Finished: something is there for you. |
| The Claude tab | An amber ring, or a red dot | Stuck?, or Failed. |
| A row's right edge | A bar | The row's panels are on show. A fainter bar means its panes are kept open. |

[The desktop window](desktop-window.md) has the rest.

## Keys

### In the list

The single-letter keys work while the list has the keyboard and you are not typing in a
box.

| Key | What it does |
|---|---|
| `j` `k` | Move down and up the list |
| `Enter` or `o` | Open the selected pull request, with the panel it was last on in front |
| `g` | Show its GitHub page |
| `c` | Show its Claude review, or the ways to start one |
| `d` | Show its details |
| `u` | Show the guide to it, or the way to have Claude make one |
| `n` | Show your notes on it |
| `e` | Open its checkout in your editor |
| `p` | Pin it to the top of its lane, or unpin it |
| `s` | Snooze it, or wake a snoozed one |
| `m` | Move it to another lane |
| `/` | Go to the search box, to find a pull request on your list, or to paste the link of one to watch |
| `Enter` | In the search box, with a pull request there that is not on your list: watch it |
| `w` | Hide why each pull request is in its lane, or show it again |
| `@` | Show where you were mentioned |
| `h` | Show History |
| `?` | Show the keys |
| `Esc` | Close what is open over the list |

In the lists of mentions and of History, `j` and `k` move between entries. In History, `←`
and `→` go to the days before and after, `/` goes to its search box, and `↓` goes from the
box to the first pull request it found.

### In the desktop window

| Linux | Mac | What it does |
|---|---|---|
| `Ctrl` `+`, `Ctrl` `-` | `⌘` `+`, `⌘` `−` | Zoom the side you last clicked in |
| `Ctrl` `0` | `⌘` `0` | Put that side back to its usual size |
| `F9` | `⌃` `⌘` `S` | Hide the list, and bring it back |
| `Shift` `F9` | `⇧` `⌃` `⌘` `S` | Close the panels |
| `Ctrl` `W` | `⌘` `W` | Close the tab of your own you are in |
| `Ctrl` `T` | `⌘` `T` | Open a blank browser tab of your own in the place you are in |
| `Ctrl` `\` | `⌘` `\` | Split the tab you are in off to the right |
| `Ctrl`+click or a middle click on a link | `⌘`+click on a link | Open the link in a tab of your own, behind |
| `Alt` `←`, `Alt` `→` | `⌘` `[`, `⌘` `]` | Go back and forward in the browser panel you are in: GitHub's, or a tab of your own |
| `F5` or `Ctrl` `R` | `⌘` `R` | Reload that panel |
| `Alt` `Home` | `⇧` `⌘` `H` | Take that panel back to the pull request's own page |
| `Ctrl` `L` | `⌘` `L` | Go to that panel's address, to type one in |
| `Ctrl` `F` | `⌘` `F` | Find in that panel's page, or in the guide you are in |
| | `⌘` `G`, `⇧` `⌘` `G` | Go to the next match there, or the one before |
| `Ctrl` `D` | `⌘` `D` | Bookmark that panel's page, or rename or remove its bookmark |
| `Ctrl` `S` | `⌘` `S` | In your notes: save at once |
| | `⌘` `,` | Open your configuration file |

### In a guide

| Linux | Mac | What it does |
|---|---|---|
| `←` `→` | `←` `→` | Go to the step before, or the step after. In code you have clicked in that is too wide to see all of: scroll it sideways |
| `Ctrl` `F` | `⌘` `F` | Find in all of the guide. `Enter` goes to the next match, and `Shift` `Enter` to the one before |
| `↑` `↓`, `Enter` | `↑` `↓`, `Enter` | In the box over the list of steps: go up and down the list, and to the step, file, or function that is filled in |
| `Enter` | `Enter` | In the box for a question: ask it |
| `Shift` `Enter` | `Shift` `Enter` | There: start a new line |
| `Ctrl` `Enter` | `⌘` `Enter` | In the box for a review comment: add it to your pending review |
| `Esc` | `Esc` | Close the find box, the list of steps, the box you opened under some lines, or the whole file |

### In a Claude terminal

| Linux | Mac | What it does |
|---|---|---|
| `Shift` `Enter` | `Shift` `Enter` | Start a new line in what you are writing |
| `Ctrl` `Shift` `C` | `⌘` `C` | Copy what is selected |
| `Ctrl` `Shift` `V` | `⌘` `V` | Paste |
| `Ctrl` `\` | `⌘` `\` | Split the Claude tab off to the right |

Every other key goes to Claude Code while a terminal has the keyboard. On Linux that
includes `Shift` `F9` and `F5`. On a Mac, `⇧` `⌃` `⌘` `S` still closes the panels. Click the list to
use its keys again.
