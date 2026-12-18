# Why Review Docket

Code review was stressing me out. I had over sixty browser windows open to various GitHub
pages, a dozen pinned Claude sessions, and a text editor of scattered thoughts. Context
switching was messy and expensive, and even figuring out what things were ready for me to
look at was a challenge. I made Review Docket to help preserve my sanity.

These are the principles I had in mind:

## Tracking reviews

1. **A review is an exchange of turns, and you should be able to tell at a glance whose
   turn it is and why.** Your attention is precious, and pull request activity is noisy.
   Lanes separate "Your turn" from "Their turn", so you can ignore pull request activity
   when it is not your turn.

2. **Reviews in motion come before reviews not started, and quiet work steps aside.**
   A dozen new review requests should not bury the reviews already in motion. A pull
   request nobody has acted on for four weeks moves to Stalled, out of the way and still on
   the list.

## Trusting the list

3. **Plain rules decide, and Claude reads for meaning within limits.** The rules sort pull
   requests into lanes from GitHub's record of who did what and when, and each row says why
   it is where it is. With readings on, Claude reads the conversation on a pull request
   that changed, and a reading may correct its lane. It must be at least as sure as the
   rules were before it takes anything out of Your turn, because hiding something that
   waits on you costs more than showing something that does not.

4. **Your judgment overrides the rules, until the pull request changes.** You can overrule
   the rules, and a reading, by moving a row yourself. A lane you chose, a snooze, and a
   reading are each about the pull request as it stood: when someone next acts, the rules
   look again.

5. **You start each Claude review, and nothing goes out under your name unless you send
   it.** No review begins by itself. A profile carries your prompt, skills, model, and
   effort, so the review reads like yours, and you see what it cost. It arrives as a
   pending review only you can see, and Claude is never given a way to post. The few
   actions that change anything on GitHub are ones you choose, and each can be undone.

## Fitting how you work

6. **People won't always use GitHub "correctly".** Review Docket should be able to look at
   pull requests more like a human would. An epic is any issue with sub-issues, whatever its
   label. Stacks are recognized however people make them. With readings on, Review Docket
   can infer the real lane status via conversation, like when an author says, "Updated,
   please review again." without actually pressing the "re-review" button.

7. **Switching is cheap.** A pull request's GitHub page, its Claude session, and your notes
   on it all stay with its row. You move between pull requests while Claude reviews run, so
   in the desktop window each one comes back as you left it, half-written comment included,
   and sessions carry on without you.

8. **It is yours, on your machine.** One reviewer's view from a local cache, with nothing
   hosted. Security work is tracked in full, kept apart by where it is stored, and masked
   by default.

## What it is not

- A replacement for GitHub's review page. You still read and submit there.
- An automatic reviewer.
- A team dashboard, or a measure of anyone's work.
- A notifications client. It marks nothing read on GitHub.
