# Lanes

Every tracked pull request is in one lane, decided by rules over GitHub's record of who
did what and when:

| Lane | Meaning |
|---|---|
| Your turn | Someone is waiting on you: the author replied or pushed since your review, re-requested it, or you have a review you started and never submitted. On your own pull requests: a reviewer responded, or checks are failing. |
| Ready to merge | Approved, checks passing, and no one has requested changes. One approval is enough: review still asked of others does not keep it out, unless GitHub needs another approval before it will merge. |
| Their turn | You are waiting on the author, or (on yours) on reviewers. On one you only watch: the author or a reviewer has the next move. |
| Blocked | Waiting on someone outside the exchange: you approved but GitHub needs another approval, someone said to wait for another reviewer or for something outside the review (see [Claude's readings](claude.md#claudes-readings)), or it carries a label matching `blocked_labels`. |
| Not started | Review has not begun: a request you have not picked up, your own draft or one with no reviewer asked, or one you only watch that is a draft or has no reviewer asked. |
| Stalled | Nobody has acted on it for `stalled_after_days` (four weeks), whatever lane it was in. |

Under them, set apart, [Recently finished](#recently-finished) keeps what merged or closed
while it was on your list, for a day.

The marker beside each row has two cells: the left is you, the right is them, and a
filled cell has the next move.

Your turn puts the longest wait first. The other lanes put the most recent activity first.

Every lane opens and closes from its heading, and each row in Blocked starts with the names
of who or what it waits on, set apart so that you can run an eye down the lane. Beside
**Group by** are three buttons. The first hides the explanations: see
[Hiding the explanations](#hiding-the-explanations). Expand all (chevrons pointing apart)
opens every lane and group, but leaves snoozed rows folded away. Collapse all (chevrons
pointing together) closes every lane, group, and fold. Which lanes and folds you left open
is remembered in the browser.

## Hiding the explanations

Each row explains why it is in its lane, in the sentence under its title, and each lane has
a line under its name. These show to begin with. While they do, the first button beside
**Group by**, a line with two shorter lines under it, is pressed, in the highlight color.

Once you trust the lanes, you may want them out of the way, except when you check why each
pull request is where it is. Choose the button, or press `w`, to hide them and fit more on
the screen. A row is then its title and the line under it, about two thirds as tall. The
button lets go, and its picture becomes three even lines. Choose it again, or press `w`, to
bring them back. The browser remembers which you chose, as it remembers which lanes are
open, so the list opens that way next time.

A few things stay. The row you are on, the one `j` and `k` select or the one on show beside
the list, still gives its explanation, so any row's is a key away. In Blocked, each row
still names who or what it waits on. The binoculars of a row you only watch move to the
start of the line under its title. The **unsure** and **Claude's reading** tags go with the
explanation, and the pull request's details still give it in full (`d`).

In a narrow list, as beside GitHub in the desktop window, a row's times and buttons come up
beside its title, so that it is two lines there too. Where the list is narrowest, a row with
a Claude session gives the session's status and its cost on a line of their own, under the
reference, and a row with no session has no **Review** button: `c` shows the ways to start
one.

## How long a row has waited

Each row gives two times in short, as `2d | 4h`: how long it has been waiting, then how
long since a person last acted on it. Resting the pointer on them says the same in words.
Where the two come out the same, the row gives just the one. The wait runs from when the
pull request came to stand as it does: the author's first reply or push since your
review, a re-request, a reviewer's first comment on yours, or your own last move when it
now waits on someone else. A row that cannot tell when that was shows `?` for the wait,
as `? | 2d`.

Beginning a review does not restart the wait, whether you began it on GitHub or with
Claude. Nobody else can see a review you have not submitted, so whoever was waiting on you
is waiting still. The row still says when you began it. Only where nobody was waiting on
you does the wait run from when you began.

## What the rules cannot read

The rules cannot read meaning. When an author pushes commits without replying, the rules
cannot tell "done" from "still working", so that status is marked **unsure**. Activity by
bots (accounts GitHub marks as bots, plus any listed under `bots`) never passes the turn.
Reading meaning is what
[Claude's readings](claude.md#claudes-readings) add.

## Stalled

A pull request nobody has acted on for four weeks (`stalled_after_days`) moves to Stalled,
whatever lane it was in, Not started too. A few things keep it out:

- **A pin.** A pinned row stays at the top of its lane however quiet it is.
- **A Claude session you touched in that time**, which keeps it in Your turn (see
  [A Claude session in hand](#a-claude-session-in-hand)).
- **Claude's reading**, when it is sure the pull request is waiting on you: it comes back
  to Your turn, or to Not started if it is a review you never began. See
  [Claude's readings](claude.md#claudes-readings).

A lane you chose by hand holds until someone acts, or until four weeks after you chose it
with nobody acting, when the row stalls like any other. You can also move a row to Stalled
yourself.

## Pinning, snoozing, and moving a row

You can pin a pull request to the top of its lane, and move one to a different lane by
hand. A lane you choose holds until someone next acts on the pull request.

Pin and snooze are small pictures on each row, not words: a pushpin, and a "Zz". Each is
a switch that is outlined when off and colored when on, and says what it does when the
pointer rests on it. A row in [Recently finished](#recently-finished) has a check, Clear,
where the "Zz" would be.

**Snooze**, the "Zz" on every row but those in Recently finished, sets a row aside without
moving it: it stays in its lane, folded away at the foot of it behind a line such as **▸ 2
snoozed**, and the lane's count still includes it. A lane you chose for it by hand stays as
it was. It wakes when someone next acts on the pull request or after a week (`snooze_days`),
whichever is first, and sooner if you choose the "Zz" again. A row whose snooze ran out is
marked "snooze ended" until something else happens to it. While a search is typed in,
snoozed rows are shown with the rest.

**To move a row to another lane**, click its lane marker, the two little cells left of its
title (or press `m` on the selected row). A list of the other lanes opens from it, each
with its marker; the lane it is in is marked "where it is". Choose one and the row moves
there. A lane you choose holds until someone next acts on the pull request, or until it has
been quiet for `stalled_after_days` since you chose it. While it holds, the row has a
**moved by you** tag beside its title, and its sentence names the lane the rules would put
it in ("You moved this here from Your turn 2 days ago"). The list marks the lane it is in
"you put it here", and offers that other lane only as the way back: **Back to Your turn**.
If the rules put it where you did, the lane it is in is marked "you and the rules", and
there is nothing to go back to. `Esc` closes the list.

## Pull requests you only watch

**Binoculars before a row's sentence** mean you only watch it: you are neither its author
nor one of its reviewers, and it is on your list because you stepped back from reviewing it,
chose to watch it yourself, or watch its repository or an epic it is under.
Rest the pointer on them to see which. They are there whatever the sentence says, so a lane
can be scanned for them, and the rail's **Watching**, under "Your part", lists just those
rows.

Nothing in a pull request you only watch (it has binoculars) waits on you by the rules. It
stands as it would for its author, except that what waits on the author is their turn
too: Their turn while the author or any reviewer has the next move, including a first
review that reviewers have been asked for, and Ready to merge once it is approved.

**To watch a pull request instead of reviewing it**, when someone asked for your review
and others have the review in hand, choose **Watch instead of reviewing** at the foot of
the same list. It takes you off the pull request's reviewers on GitHub, as the Reviewers
box on its page would, so everyone on the pull request can see that you did. The pull
request stays on your list as one you watch: the row has binoculars at
once, and the notice under the top bar offers **Undo** for a few seconds, which asks GitHub
for your review again. It stays one you watch until someone asks for your review again,
or you review it after all. The list offers this only when your review was asked of you
by name. GitHub cannot take one person off a request made to a team, so a review asked of
a team you are in does not have it. If GitHub refuses (you may not change who reviews
pull requests in that repository, say), the notice says why, and nothing changes.

**To review a pull request you only watch**, choose **Review instead of watching** at the
foot of the same list. It adds you to the pull request's reviewers on GitHub, as **I'll
review** in the list of mentions does, and the sync that starts brings it back as a review
asked of you. The notice under the top bar offers **Undo** for a few seconds, which takes
you off its reviewers again. If you had stepped back from reviewing it, that is over. If
you watch it by hand, you still do: **Stop watching** is in the same list. If GitHub
refuses, the notice says why, and nothing changes.

**To watch a pull request that is not on your list**, paste its link in the search box: see
[Watching any pull request](using.md#watching-any-pull-request). One that mentions you has
**Watch** in the list of mentions too.

**To take off a pull request you chose to watch**, choose **Stop watching** at the foot of the same list. The row goes at once, and the notice
under the top bar offers **Undo** for a few seconds. If something else also puts the pull
request on your list (you have commented on it, say), the list says so under **Stop
watching**, and the row stays. A pull request on your list only because you watch its
repository or epic is taken off in the configuration file, not here.

## A Claude session in hand

A pull request with a Claude session in hand counts as begun: it moves from Not started
(or Stalled) to Your turn, and stays there for as long as the session has been touched
within `stalled_after_days`. A session in hand is a review started here, a guide made
here (see [Review guides](review-guides.md)), a session of yours that GitHub names: in one of your
reviews, or in the description of a pull request you opened (see [Sessions found on
GitHub](claude.md#sessions-found-on-github)), a session you connected to it yourself (see
[Connecting a session you have](claude.md#connecting-a-session-you-have)), or one
`review-docket match` matched to it as a review. One it matched as work on the pull
request, such as the session that opened it, is not a review in hand, and leaves the lane
as it was (see [Matching the sessions you have](claude.md#matching-the-sessions-you-have)).
A row that a session moves says what its session is doing ("Claude finished a first pass
10m ago"), except when the session is the one your own pull request's description names.
That row keeps the status the rules give it, such as "Your draft. It is not in review yet."
A guide or a review that failed, or that you stopped, moves nothing. When Claude updates a guide, that
counts as touching its session.
When Claude's reading has already moved your own pull request out of Not started, because
you asked someone in a comment to look at it, the session leaves it in Their turn.

## Recently finished

A pull request that merges or closes while it is on your list does not vanish from it. It
moves to **Recently finished**, under Stalled and set apart from the lanes of work still to
do, with everything it had: its Claude sessions, whose terminals open as before, your notes,
and its details. It is there to look back at: whether a comment of yours was taken up, say,
or what the session that reviewed it found.

Each row there has GitHub's merged (purple) or closed (red) picture where the lane marker
would be. The pointer on the picture says who finished it and when, and its sentence says
the same: "Merged by @alice 2 hours ago.", "You merged it 5 hours ago.", "Closed by @frank
9 hours ago, without merging." Under
how long since a person last acted on it, the row says when it leaves the list ("leaves in
22h", with the time when the pointer rests on it), or that your pin keeps it. The most
recent activity comes first, with pinned rows at the top, as in every lane. Its details,
and the strip over its panels in the desktop window, say how it ended in place of a lane.

It stays for a day (`finished_days` under `[status]`) after the later of when it finished
and the last thing a person did on it: a comment, a review, a push. So a conversation that
carries on after the merge keeps it there for as long as people keep at it. Bots do not
count, as they never pass the turn. While it is there, each sync asks GitHub whether it has
changed, and fetches it again only if it has; in the desktop window, what you do in its
GitHub panel has it fetched again at once, as for any row.

- **A pin** set once it is there keeps it until you unpin it. A pin from before it finished
  does not, and its row shows the pin as not pressed: press it to keep the row.
- **Clear**, the check where the "Zz" is on other rows, takes it off the list at once, and
  for good: it does not come back, whatever is said on it after, and a pin does not keep it.
- **Reopened**, it leaves, for whichever lane the rules put it in. Should it merge or close
  again while on your list, it comes back.

When a row leaves, its time run out or cleared, the terminal of each of its Claude sessions
is ended, unless another pull request on your list has the same session. The session itself
is kept, with its transcript, to resume in Claude Code.

Nothing moves a row in Recently finished, and nothing moves a row there. It has no lane
marker's list, so `m` does nothing on it, and no snooze, so neither does `s`. Claude does
not read it, a Claude session does not move it, and it never stalls. No review or session
can be started on it, or connected to it, though those it has open as before. Only a pull
request that merges or closes while it is on your list goes there: one that left the list
some other way first, its review request withdrawn, say, or one you stopped watching, does
not, even if it merges later. Nor does one only ever related to a pull request on your list.

Its heading counts its rows. The count at the top of the list ("12 pull requests") and the
counts in the filters are of open pull requests only. Search and the filters go through
Recently finished as well, and while they narrow the list, the line at the top says how many
finished ones they let through: "3 of 12 pull requests, and 1 recently finished."
