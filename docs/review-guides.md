# Review guides

A guide is a way through a large pull request. Claude reads the change once, and writes a map of
its parts, an order to read them in, and a step for each. A step shows the lines that
matter, says why they are the way they are, and leaves the rest of the diff to GitHub.

Each pull request has a **Guide** tab in the desktop window, after Details. Press `u` in the
list to open it. In a browser, `u` opens the guide in a window of its own.

![The Guide tab beside the list, with a guide's map and its first steps.](pictures/guide.png)

## Making one

A guide is made only when you ask. Open the Guide tab: on a
[large pull request](using.md#the-list) that has no session yet, **Make a guide** under the
row's Review button does that too, and starts nothing. Choose a model and an effort, and press **Make a guide**.
The two start at what `[guide]` in `config.toml` says: Opus at xhigh effort, unless you
change it. Guides need `notes_dir` set under `[sessions]`, as reviews do.

- **It takes some minutes, and you can start before it is done.** The map and the order come
  first, and then the steps, one by one. For a pull request with 2,000 changed lines, the order
  was ready after 7 minutes and the whole guide after 12.
- **Nothing limits what a guide costs.** That one came to $6.62. At high effort, one of the same
  pull request took half as long and cost $2.87. Once you have made some, the form says what
  your latest ones with the model and effort you have chosen came to. While a guide is being
  made, the tab says about how much it has cost so far, with a **Stop** button beside it. Stop
  one partway and what is written of it is kept.
- **It counts as starting a review.** The pull request moves from Not started or Stalled to
  Your turn, as it does when Claude reviews it: see [A Claude session in
  hand](lanes.md#a-claude-session-in-hand). A guide that fails, or that you stop, moves nothing.
- **It can be made while a review runs,** and a review can be started while a guide is made.
  Both count toward `max_running`.

The row in the list has a **Guide** button, which opens the tab. With it, the row says **Making**,
and then **Guide ready** until you look at the guide.

## Reading one

**The overview** says what the change does, draws how its parts fit together, and lists the
steps in the order to read them, with why each comes where it does. In a panel too narrow for
the drawing to be read, it is a list of the same arrows. One step may be marked **Hardest
part**. **Mostly moved** marks one where most of the code only changed its place, and the step
says what else changed.

**A step** opens with what that part does, and a few have a diagram. Then comes what there is to
ask about the step as a whole, with a box for a question of your own. Under that are its items:
lines to look at, each with what to see in them, and then the reasons for them. If a new file begins
with a docstring that says why it is there or how to use it, that comes before the rest of the file,
since those are the author's own words. An item can show code that the pull request does not change,
when that is what explains it.

- **Every explanation says where it comes from**: a commit, a review thread, a comment, the
  description, a comment in the code, or the code itself. Each of those is a link. A thread or a
  comment says whose it is, and a thread which lines it is on. **Claude's inference**, in a
  dotted outline, means that nobody wrote the reason down, and Claude worked it out.
- **You are "you"**, and everyone else goes by username. Only a question that you could post as a
  [review comment](#commenting-on-the-pull-request) has your username in it, since "you" would be
  someone else there.
- **Why** something is the way it is comes under the code, as questions with Claude's answers.
  They start closed, each to its question: click one to read the answer. You can ask a
  follow-up there. What you ask yourself starts open, and closes to its first line in the same
  way.
- **Done**, in an item's heading, is for one you understand and need not come back to. It gets a
  check and closes to the line that says what to see there. Click **Done** again to take that
  back, and it opens.
- **Closing an item is not the same as being done with it.** Click its file name to close it or
  open it. That says nothing about whether you are done, so you can put away one that you still
  have to think about. The heading stays in sight while the item goes by.
- **The lines over an excerpt say what it is inside of**: the lines that begin the class and
  the function it is from, with their numbers. An excerpt that is not inside of anything has
  none. In Python these are always right. In other languages they go by how the code is
  indented.
- **Show in file** opens the whole file at those lines, which are marked, with what the pull
  request adds and removes. The class and function you are in stay at the top as you scroll.
  The strip by the scrollbar shows the whole file at once: where you came from, and where the
  changes are. The arrows go from one change to the next, and Esc closes it. It is only for
  looking around: there is nothing in it to comment on. It needs the commit the guide was made
  at, so it is not there on a machine that has no clone with that commit.
- **GitHub** goes to those lines in the pull request's GitHub tab, selected. If new commits have
  moved them, it goes by the numbers they have now. GitHub shows only the lines that changed and
  a few around them, so for others it goes to the file in the list of changed files, and for a file
  that the pull request does not change, to that file at the guide's commit, in a tab of your own.

**At the foot of a step** is the way on. **Done with this step** marks all of its items done and
goes to the next step, which it names. If you have marked some items and not others, it says how
many are left and goes on without them, so that you can come back, and **Mark all Done** is
beside it. **Related steps** are those that an arrow on the map joins to this one, with what the
arrow says. For a step that is not on the map, they are the ones that show the same files.

**The bar at the top** says which pull request the guide is to and, under that, which step you are
at. Rest the pointer there for the pull request's whole title. The arrows go to the step before
and the step after, and so do the left and right arrow keys. Click the step's name for a list of
them all, and the overview, to go to any of them. The list says which is the hardest part, how
much of each you have done, which ones new commits changed, and which have something to ask the
author. The box over the list finds a file or a function: see [Finding in one](#finding-in-one).

**How far you are** shows as you mark items done. The ring around a step's number fills, and once
all of its items are done, the number is a check. The line along the foot of the bar has a stretch
for each step, which fills with green in the same way. Your marks are kept with the guide.

**A guide opens where you left it**, at the top of the step you had open, even after you quit the
app. That is kept with your marks, so it is the same on another machine that shares them.

**Make it again**, at the foot of the overview, is for a new guide in place of this one. It asks
for a model and an effort. A pull request has one guide at a time, so the one you have goes away as
soon as you begin another, with what you marked and asked in it. The new one shows as it is
written. If it fails, or you stop it before there is any of it to show, there is no guide until you
make one: the old one does not come back.

**Questions to ask**, in the bar at the top, shows what Claude thinks is worth asking the
author. It is off for each new guide, because a guide is there to explain the change, and you may
want to form your own view first. It is in the bar only at a step that has any, with how many.
Turn it on and each question shows right under the lines it is about, and what you are looking at does
not move. An item you had closed opens if it has a question, and closes again when you turn the
questions off. The switch stays as you leave it for that guide.

## Finding in one

**Ctrl+F** (⌘F on a Mac) finds in the whole guide, in a box at the top right, as it does in a GitHub
panel. A browser's own find would see only the step on show, and nothing that is closed in it.

- **It goes from step to step.** The box finds as you type, ignoring case, and says which match you are
  at and how many there are. Enter and Shift+Enter, or the box's arrows, go to the next and the one
  before, in whatever step that is. Typing never takes you to another step: if this one has no match, the
  box says how many the others have, and Enter goes to them. The marks that stand on the line along the
  foot of the bar are where the matches are.
- **It opens what a match is in.** That can be an item you closed or are done with, or a question with its
  answer. It closes again as you go on to the next match, unless you have clicked in it. The one you are at
  stays open when you press Esc, which closes the box. An item you are done with is still done.
- **What it looks through** is what there is to read: the explanations, the code, the questions and
  their answers, where each comes from, and what you asked. It leaves out the drawing on the overview, and
  the inside of an interactive. **Questions to ask** are found only while they show.
- **In a browser**, press the keys again with the box open for the browser's own find. The browser's find is
  also the one that looks through a whole file that **Show in file** opened.

**To go to a file or a function**, click the step's name in the bar and type part of its name. The list is
as it always is until you do. Then it shows the steps that have that in their titles, or in the files and
functions they show, with those under each step. The arrow keys go up and down the list, and Enter goes to the row
that is filled in. A function's name is marked where you arrive. Esc brings the whole list back, and then
closes it.

It finds the functions, classes, and tests that a step shows the beginning of, or shows some lines from the
inside of. The rest of the pull request's are not in the guide, so they are not in the list.

## Asking about it

You can ask Claude about any of it. The question goes to the session that made the guide, so
Claude knows what it read then, and reads more if it has to.

- **About some lines**: drag over their numbers, or press one and then another with Shift held.
  Selecting the code itself works too: a button by the selection asks about those lines. **Ask**,
  in an item's heading, is for all of its lines.
- **About a step**: use the box over its code.
- **After one of Claude's own questions**: open it, and use the box under the answer. The answer
  to yours goes there too, and the question says how many follow-ups it has while it is closed.
- **Enter** sends the question, and Shift+Enter begins a new line. **Why is it done this way?**,
  **What would break without it?**, and **Draw this** ask just that about the lines.

The answer shows right under the lines, or at the end of the step, and says where it comes from
as the guide does. **Reply** goes on from there. A drawing is a row or two of boxes. Your
questions and the answers are kept with the guide, and the overview lists them by step under
**What you asked**, with the file and lines each is about.

- **You can go on reading while Claude answers.** The bar at the top says **Answering**, and then
  **Answered** until you have seen it. In a narrow panel it is a dot, which is still once Claude
  has answered. Click it to go there. If you have left the guide by then, its row in the list says
  **Finished**.
- **One question at a time.** You can write the next one while you wait. **Stop** ends an answer
  you no longer want.
- **It can look outside the repository**, in a library or another repository, if your question
  turns on code there. See [Code outside the repository](#code-outside-the-repository).
- **An answer takes the model and effort the guide was made with**, or was last updated with, and
  nothing limits what it costs. Under each is how long it took and about what it came to. One about a guide to 2,000
  changed lines took 15 seconds and cost $0.19.
- **The first question after an hour costs more.** Claude Code keeps a session ready for an hour
  after it last worked. Later than that, Claude has to read all of it again, which came to about
  $1.10 for one long guide and $2.45 for another. The box says about how much before you ask, and
  the questions that follow cost what they did before.
- **The session can be in one place at a time.** While it is open in its terminal, the guide says
  so and offers to end the terminal and ask. It can be opened there again later, and has your
  questions and their answers in it. If you have carried it on in the Claude desktop app, close
  it there before you ask: this app cannot tell whether it is open.
- **Remove** takes a question and its answer out of the guide. The session still has them.

You can ask only on the machine the guide was made on, while its session is in the pull request's
list. Elsewhere you can read what was asked and answered, and the guide says why you cannot ask.

## Asking for an interactive

Some things are clearer to click through than to read about: how a file format is laid out, what a
cache keeps, or which way a request goes. **Make it interactive** has Claude write a small page for
that, and shows it right under the lines.

Pick some lines, or use the box over a step's code. Write what it is to show, and press **Make it
interactive** in place of **Ask**. With nothing in the box, Claude decides. If a few sentences would
do as well, it may answer in words.

- **It takes longer than an answer, and costs more.** One about a 90-line file took a minute and cost
  $0.22, and a change to it took half a minute and $0.16. After an hour the session has to be read
  again first, as for a question. You can go on reading, and it opens as it comes.
- **Open** and **Close** are in its heading, and **Larger** gives it the whole panel. All of them are
  closed when you come back to the guide, and nothing in one runs until you open it.
- **Ask for a change** has Claude change it, such as "start with two in it". You have the old one until
  the new one is there. If Claude cannot do it, the old one stays, and the guide says why.
- **What it shows is Claude's word.** The app checks the lines a guide names, but it cannot check an
  interactive. Its numbers are worked out from reading the code, since a guide's Claude runs nothing. The
  line under it says so.
- **If something in it goes wrong**, the guide says what, with **Have Claude fix it** beside that. One
  whose script never ends is closed after about ten seconds.
- **When new commits change the code it is about**, it says so. Once the guide is updated, **Make it
  again** brings it up to date.

There are none in guides to [sensitive pull requests](data-and-privacy.md#sensitive-pull-requests).

### With real numbers

**Use real numbers…** asks for the same interactive with values from running the code. A guide's
Claude cannot do that, so this opens the guide's session in the Claude tab and asks there. It is an
ordinary session there, and Claude asks you before it runs anything. The first time, Claude Code may
ask whether you trust the folder the guide was made in. The new version takes the old one's place in
the guide once Claude has written it, and says at its end what was run.

If you have [environments](claude.md#environments-your-own-clones-and-development-environment) set up,
there is a box for each. Tick one if the code needs it to run. The session then has it whenever it is
open in its terminal.

If you ask for a change after that, Claude makes it without running anything, and the line under the
interactive says so.

### What one can do

An interactive is a page that Claude wrote, after reading code that strangers wrote. So it is kept
apart from everything else, in a frame that can run its own script and little more. It cannot reach the
app, your terminals, or your files. It cannot load anything from the web, send anything to it, or open
anything.

One thing cannot be ruled out. A script can have the browser connect to a server without asking it
for anything, and a page made to do that could tell someone that you opened it. Nothing that Claude is
asked for would do so.

## Adding to your notes

**Add to notes** is under every answer of Claude's, to its own questions and to yours, and under
each question for the author. It puts that at the end of [your
notes](desktop-window.md#your-notes) on the pull request, as a quotation that says who said
what, under a line with the file, the lines, and the step it is from. What you have in your
notes stays as it is, even if you are typing there at that moment. Afterwards the button says
**In your notes** and goes to them.

This works for a pull request that has merged or closed, too, and for a guide that can no longer be
asked about.

## Commenting on the pull request

You can write a review comment while you read, and add it to your pending review on GitHub. That is
GitHub's own draft of a review: nobody else sees it, or the comments in it, until you submit it
there. The app never submits one. If you have no pending review on the pull request, the first
comment begins one. If you have, the comment is added and the rest of the review is left alone,
whether you began it on GitHub or it came from [a Claude review](claude.md#the-pending-review).

- **From a question**: **Comment** is beside **Add to notes**. The comment begins as that question,
  for you to change as you like. None of Claude's answer goes in it. If the question was Claude's,
  the comment ends with a line that says so, *Claude suggested this question.* You can take that
  out.
- **On lines you choose**: drag over their numbers, and press **Comment** in the box that opens.
  What you have written in the box comes along. Where the guide cannot be asked about, the box is
  for a comment to begin with.
- **To put it on other lines**, drag over their numbers while the box is open, in any step. The box
  goes there, with what is in it. A question about a whole step is on no lines until you do.
- **Add to pending review** sends it, and so does Ctrl+Enter (⌘Enter on a Mac). Until then nothing
  you write leaves the app. **See it on GitHub** then goes to it.

The box says where on GitHub the comment will go before you can add it. GitHub takes comments only
on lines that the pull request's diff shows, so this is not always the lines themselves:

- **If new commits only moved the lines**, the comment goes on them by the numbers they have now.
- **If new commits changed them, or the diff does not show them**, the comment goes on the file as a
  whole. It then begins with a link to the lines as the guide has them.
- **If you began your pending review at another commit**, where the lines have other numbers, the
  comment goes on the file as well. GitHub does not say which of the two commits it would count by.
- **If the pull request does not change the file**, GitHub takes no comment on it. Drag over lines of
  one it does change.

If that turns out to have changed by the time you add the comment, nothing is sent. The box says
where it would go now, and you can add it again. A pull request that has merged or closed takes no
comments from here.

## When there are new commits

A guide covers one commit. When the pull request has newer ones, the app compares the two versions
of each file and marks what changed. Claude is not asked, and it costs nothing. The app gets the
commits from GitHub when you open the guide.

- **The overview** says how many commits are new and which steps they change, with a link to
  what changed on GitHub.
- **The bar at the top** has an amber stretch for each step that changed. The step's number has an
  amber dot in the list that the bar opens, and on the map. Its row in the order says **Changed
  since**.
- **The step** says **Changed since**, and links to the lines on GitHub. So does each item that no
  longer shows what the code says. The step itself is still as it was.
- **New changed lines that are in no step** are listed on the overview.

A line that only has another number has not changed, and neither has a block of code that moved
within its file, or a file with a new name. A force push is compared in the same way. What it
brought from the branch the pull request targets counts only where a step shows it.

**Update the guide** brings it up to date, once you press it. Claude goes on in the session that
made the guide, and writes the outline and the steps that changed. You choose the model and effort,
which start as the guide's own. The dialog says about how much it costs for Claude to read the
session again, if it has to: when an hour has passed since it last worked, or when you choose
another model. The rest is not estimated, and nothing limits it.

- **You have the guide as it is until the update is done.** You can go on reading, mark items, and
  write a question, but not ask it. The app checks the update as it checks a new guide. If the
  update fails, or you stop it, the guide stays as it was, and the overview says why it failed.
- **A step that did not change stays as it is**, with your marks and conversations. Only its line
  numbers are new. Claude writes one again only if the new code made something in it untrue.
- **In a step that changed**, an item stays done if the code it shows has not changed, even if Claude
  now says something else about it. Each step that Claude wrote again says what changed, and has
  **Updated** beside its title, or **New**, until you are done with it. If all its items were done
  already and still are, it says so until you have looked at it.
- **The step you had open** is the one the guide opens at, even if its number is another now. If the
  step is gone, the guide opens at the overview.
- **What you asked about a step that changed** stays under its lines if they are still in the guide.
  If they are not, it is over the step's code, closed, with the lines as they were. If the step is
  gone, it is on the overview.
- **Sometimes it does not take Claude.** If no code in the steps changed, as after most rebases, the
  app puts in the new line numbers by itself, at no cost.

An update and a question wait for each other, and an update needs the session to itself, as a
question does. It can only be done on the machine the guide was made on. Elsewhere, and once the
session is gone, there is [**Make it again**](#reading-one).

## Code outside the repository

What a change rests on is often somewhere else: another repository of the same organization, or a
library. Claude cannot see that to begin with. When a guide, an update, or an answer turns on it,
Claude asks for it by name, and the app gets it. The guide says **Getting** and the name while it
does, which usually takes a few seconds. A repository the app has no clone of yet can take longer.

Claude can ask for these:

- **A library that the pull request's repository pins**, in `uv.lock`, `package-lock.json`, or
  compiled requirements. Claude gets the version the pull request pins at its newest commit.
- **A public repository of the same owner on GitHub**, and of any others you name in `fetch_from`.
  If the pull request pins it, Claude gets that version. If not, it gets the default branch as it is
  that day, and the guide says so: **openedx-platform (master)**.

A library whose repository belongs to one of those owners comes as the repository, with its tests and
design documents. Any other comes as it was published on PyPI or npm, which is often only the code.

- **Private repositories are never fetched**, even though your GitHub login can read them. That
  includes the private forks that security fixes are made in. What is in a guide can leave your
  machine with your notes.
- **Nothing that is fetched is installed or run.** Claude can only read it.
- **Sources link to it.** A line in a repository links to that line on GitHub, at the commit Claude
  read. One in a published library links to that version's page on PyPI or npm. The foot of the
  overview lists what Claude had from outside.
- **It adds to the cost.** Claude reads what it asked for, and the session keeps that, so later
  questions cost a little more as well. Claude is told to ask only for what it needs, up to five at a
  time and three times for each guide, update, or question.
- **Only code from the pull request's repository can be shown in a step.** Code from outside is named
  as a source, and not shown.

Guides you already have can use this too: ask about them as before.

To turn it off, set `fetch_code = false` under `[guide]`.

## How far to trust one

The app checks a guide before you see it. Claude names lines and never copies code, so the
code in a step is always the pull request's own. A file, line, commit, or review thread that
does not exist is found out, and so is a changed line that no step covers. Claude gets one
chance to correct what does not hold. Whatever is still wrong is left out, and lines still in no
step are listed on the overview. Lock files and others that tools write are not counted.

What the app cannot check is whether an explanation is right. The links are there so that you
can.

## What Claude may do

Less than in a review, since a guide needs less and nobody watches it work. Claude can read the
checkout, what the app wrote out for it (the diff, the commits, and the conversation), and the [code
from outside](#code-outside-the-repository) that it asked for. It can write the guide, and nothing
else, but for an [interactive](#asking-for-an-interactive) when you ask for one. It has no way to run
a command or go on the web, so it cannot run the pull request's code, and only the app fetches
anything. Your own Claude Code settings, skills, and instructions are left out, and so are
any that the pull request brings. When it answers a question, it can only read.

If your Claude Code is too old to be held to this, no guide is made, and the tab says why.
`review-docket doctor` checks for it.

The code and the conversation were written by other people, and Claude reads all of it but what
bots said: those GitHub marks as bots, and those you name in `bots` under `[status]`. So the
app shows what Claude wrote as text only, and puts together every link and drawing itself. An
interactive is the one exception, and is [kept apart](#what-one-can-do).

The session is in the pull request's Claude tab with its others, to watch as it works or to
carry on in a terminal once the guide is done. There it is an ordinary session, and Claude asks
before it runs anything.

## Settings

```toml
[guide]
model = "opus"
effort = "xhigh"
# Added to what Claude is asked, for every guide.
instructions = "Assume I know Django well. Say more about the JavaScript."
# Whether Claude can ask for code outside the repository, and whose public repositories
# it can ask for, beside those of the pull request's own owner.
fetch_code = true
fetch_from = ["openedx"]
```

A finished guide is kept beside your notes on the pull request, in `pr-<number>-guide/` in
`notes_dir`, with the lines it shows and its interactives. So it can be read on another machine that shares that
folder, and after a force push. A sensitive pull request's guide never leaves this machine, and is
hidden while names are masked: see [Sensitive pull
requests](data-and-privacy.md#sensitive-pull-requests).

When you make a guide again, the files of the one before it go to `replaced/` in that folder, and
are deleted once all of the new one is written. The app does not read them. They are there in case
the new one fails, since a guide costs money to make.

Guides were called tours at first. Those made then are guides now, with your marks and questions, and
a `[tour]` section in `config.toml` still works.
