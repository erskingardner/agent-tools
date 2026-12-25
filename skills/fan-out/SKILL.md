---
name: fan-out
description: >-
  Work through a tracking issue, an epic, a list of issues or a change that is
  too big for one pull request: split it into pieces that do not collide, give
  each piece to a sub-session with its own worktree and a complete brief, check
  what comes back, merge the pull requests one at a time, and keep the tracking
  issue up to date. Use when asked to work through a tracking issue, to do
  several issues in parallel, to orchestrate, coordinate or split up a larger
  piece of work, to plan it in waves, or to carry on with one that another
  session started. For a single change, use land-change.
user-invocable: true
---

Source: https://github.com/erskingardner/agent-tools/tree/master/skills/fan-out

If the repository has `.agents/fan-out.md`, read it before you start: it holds the repository's own rules for this skill, and it wins where the two differ. If the repository has its own `fan-out` skill in `.agents/skills/` or `.claude/skills/` without the Source line above, stop and follow that one instead.

# Fan out a larger piece of work

You plan, brief, check and merge. The sub-sessions build, each with the
`land-change` skill. You are the only one who sees the whole, so whatever falls
between two pieces is yours.

A sub-session costs a brief, a cold start and a check of what it did. A few small
changes, or a short chain in which each one waits for the one before, are quicker
done by yourself with `land-change`.

Read the repository's `AGENTS.md` and its rules for `land-change` first. They say
which branch changes land on (`<base>` below; the default branch if they name no
other), which one a piece starts from, what it has to pass, and which decisions
need a person.

## 1. Find out what is really left

Read the tracking issue with all its comments, and the open issues it links.
Then compare them with `origin/<base>` as it is now, because such lists go stale:

- An item may be done, half done, pointless by now, or wrong about the code. For
  one that is marked as done, it is enough to see that the result is there.
- A comment may have overruled the text above it. The latest decision by
  whoever decides on that subject counts, such as the designer for the design.
- Somebody may be working on it. Look at the files in the open pull requests
  (`gh pr list --limit 200 --json number,title,author,files`), at `git worktree
  list`, and at the sessions your host is running (in T3 Code, `t3_thread_list`
  with the statuses `running` and `waiting`). Leave those items to them.
- An item that is itself a tracking issue is a plan, not a piece. Leave it out
  unless the user included it.

## 2. Plan

Look at the code that each item will change. Two pieces collide when landing one
breaks the other or makes its checks worthless: they rewrite the same code, or
one changes something the other relies on, such as an interface, a schema, a
lockfile or a generated file. Sharing a file is not enough: independent edits in
different places do not collide.

- Items with one common cause are one piece, and it fixes the cause.
- Small items that collide or belong together go into one pull request. A few
  coherent ones are easier to review and land than many that touch each other.
- What still collides runs one after the other. Start the second piece when the
  branch it starts from contains the first. Do not build it on top of the first
  one's branch, where every fix below means a rebase above.
- The rest can run at the same time.

Decide as in `land-change` whether the pull requests get merged or stop when
they are ready. If they stop, tell the user which merge opens the way for which
pieces.

Show the user the plan in a few lines: the pieces, the issues each one closes,
what waits for what, and all the questions that are theirs to answer. Unless
they asked to approve the plan, go on with the pieces that do not depend on an
answer.

Then bring the tracking issue in line: correct its list, add the plan, and assign
the issues you take, so that others see it. Leave what other people wrote as it
is, and answer it in a comment.

## 3. Brief each piece

A sub-session knows nothing of this thread, so its brief has to stand alone:

1. **Goal.** Links to the issues, what is wrong or missing today, and what is
   true when it is done. For a visual change, the mock-ups to compare with.
2. **Found.** What you learned in the code: the places, what you checked, and
   where the issue is wrong.
3. **Decided.** What is settled, and what must stay as it is.
4. **Not yours.** What is out of scope, and what the other pieces are changing
   right now.
5. **Evidence.** The test, measurement or screenshot that will convince you.
6. **How to land it.** This text, adapted to the repository's rules:

   ```text
   Several sub-sessions are at work in this repository. You own only the change
   described above.
   - Work in your own worktree, on a new branch from a freshly fetched
     origin/<base>. Leave other worktrees and their processes alone.
   - Follow the land-change skill. Stop when the pull request is open and both
     reviews say merge on its head. Do not wait for CI and do not merge: I take
     it from there.
   - Close only the issues named under Goal. Write "Part of #<n>" for the
     tracking issue: "Fixes" would close it.
   - Run one heavy build or test suite at a time.
   - Stop and report instead if the premise is wrong, if the change gets much
     bigger than described, or if it needs a decision that is not in this brief.
   - If you find another problem, report it in a sentence and leave it.
   - Do the work yourself. The only agents you start are the reviewers.
   - Report what changed, what you verified and how, what you did not verify, and
     what I have to know before it merges. Last line:
     PR <url>, head <sha>, checks and reviews <state>
   ```

A piece can also end in an answer, such as a measurement or a decision, instead
of a pull request. Then leave out what the text says about branches, reviews and
pull requests, and ask for the answer, what supports it, and the commit of a
freshly fetched `origin/<base>` that it holds for. Check it and post it on the
issue yourself.

## 4. Run them

Run as many at once as the machine carries. That is usually two to four, since
each one builds, tests and starts two reviewers; light pieces allow more. Look
at the load, the memory and the free disk before you start another. When a piece
lands, start the next one that is free to go; do not wait for the rest of a wave.

Every piece gets its own worktree, and the provider and model the user named, or
else your own. In T3 Code, start it with `delegate_task` and `isolation:
"worktree"`, and go on with the same child through `t3_thread_send`, because it
still knows its piece. Elsewhere, use your host's own sub-agents in the same way.
Start separate top-level threads only when the user asks for them.

Do not poll. When there is nothing left to do but wait, end your turn: a child
that finishes wakes you, and so does a watch on a pull request (`land-change`,
"Wait so that something wakes you"). If your host does neither, wait in the
foreground.

## 5. Check and land, one at a time

A child's report is a claim. Read the diff yourself:

- Does it do all of what the issue asks, and nothing else?
- Do both verdicts stand on the pull request's current head?
- Does it fit the other pieces? Two helpers for the same thing, two names for one
  idea, or a promise that another piece breaks: the reviewers saw one piece
  each, so only you can see this.

Send what is wrong back to the child that built it. When it is right, take it
through `land-change` from step 5: green CI, then stop at step 6 or merge at step
7, as you decided in the plan.

Merge one pull request at a time, usually in the order they get ready. One that
makes all the others rebase and run their checks again, such as a change to the
lockfile, can wait for those that are nearly done. After each merge, look at the
open ones again: a conflict or an outdated branch goes back to its child.

**When a piece is stuck.** If the issue, the code or something the user said
settles it, answer the child. If not, pause that piece, keep the others going,
and bring the question to the user with what you recommend. When a second piece
fails for the same reason, start no more: then the plan is wrong, not the piece.

## 6. Keep the tracking issue true

Anyone who opens it should see where things stand, and another session should be
able to carry on from it alone. After each merge:

- Tick the item and link the pull request.
- File what turned up on the way as an issue of its own, and link it: as part of
  this work if the goal needs it, otherwise as a follow-up.
- Write down what you decided differently from the plan, and why.
- List what waits for a decision by the user, with what you recommend, until it is
  answered. While you go on with the rest, this is the only place where somebody
  else can see it.

If you stop before the end, leave a handover comment: what landed, what is open
and where (pull request, branch, session), what you decided, and what comes next.

Without a tracking issue, keep the same list in this thread.

## 7. Finish

If the pull requests wait for the user, say in which order to merge them, and
stop here.

Pieces that are green one by one can still fail together. When the last one has
merged, run the full checks and the end-to-end smoke test on `origin/<base>` as it
is now, and go through the goal of the tracking issue point by point. Close it
only if every point is met.

Then use the `close-out` skill for the children and for this thread, and report:
what landed, what you left out and why, and what needs the user.
