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

A sub-session costs a brief, a cold start and a check of what it did. Two or
three small changes are quicker done by yourself, one after the other, with
`land-change`.

## 1. Find out what is really left

Read the tracking issue with all its comments, and the issues and pull requests
it links. Then compare it with the default branch as it is now, because such
lists go stale:

- An item may be done, half done, or pointless by now.
- A comment may have overruled the text above it. The latest decision by
  whoever decides on that subject counts, such as the designer for the design.
- Somebody may be working on it. Look for open pull requests, branches and
  other sessions that touch the same code, and leave those items to them.
- An item that is itself a tracking issue is a plan, not a piece. Leave it out
  unless the user included it.

Correct what is wrong in the tracking issue before you build on it.

## 2. Plan

Look at the code that each item will change. Two pieces collide when they change
the same files, or when one changes something the other relies on: an interface,
a schema, a lockfile, a generated file.

- Items with one common cause are one piece, and it fixes the cause.
- Small items that collide or belong together go into one pull request. A few
  coherent ones are easier to review and land than many that touch each other.
- What still collides runs one after the other. Start the second piece when the
  first has merged, not on top of its branch, where every fix below means a
  rebase above.
- The rest can run at the same time.

Decide as in `land-change` whether the pull requests get merged or stop when
they are ready. If they stop, tell the user which merge opens the way for which
pieces.

If something in the plan is the user's to decide, ask everything at once, now,
before anything is built. Otherwise show the plan in a few lines and go on,
unless they asked to approve it. Write it on the tracking issue too: the pieces,
the issues each one closes, and what waits for what.

## 3. Brief each piece

A sub-session knows nothing of this thread, so its brief has to stand alone:

1. **Goal.** Links to the issues, what is wrong or missing today, and what is
   true when it is done. For a visual change, the mock-ups to compare with.
2. **Decided.** What is settled and must not be reopened, and what must stay as
   it is.
3. **Not yours.** What is out of scope, and which files the other pieces are
   changing right now.
4. **Evidence.** The test, measurement or screenshot that will convince you.
5. **How to land it.** The same for every piece:

   ```text
   Several sub-sessions are at work in this repository. You own only the change
   described above.
   - Work in your own worktree, on a new branch from a freshly fetched
     origin/<base>. Leave other worktrees and their processes alone.
   - Follow the land-change skill from step 1. Stop when the pull request is open
     and both reviews say merge on its head. Do not wait for CI and do not merge:
     I do both.
   - Run one heavy build or test suite at a time.
   - Stop and report instead if the premise is wrong, if the change gets much
     bigger than described, or if it needs a decision that is not in this brief.
   - If you find another problem, report it in a sentence and leave it.
   - Do the work yourself. The only agents you start are the reviewers.
   - Report what changed, what you verified and how, what you did not verify, and
     what I have to know before I merge. Last line:
     PR <url>, head <sha>, checks and reviews <state>
   ```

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

## 5. Check and merge, one at a time

A child's report is a claim. Read the diff yourself before it merges:

- Does it do all of what the issue asks, and nothing else?
- Do both verdicts stand on the head that you are about to merge?
- Does it fit the other pieces? Two helpers for the same thing, two names for one
  idea, or a promise that another piece breaks: the reviewers saw one piece
  each, so only you can see this.

Send what is wrong back to the child that built it. When it is right, wait for CI
and merge as `land-change` steps 5 and 7 say: first what others build on, then in
the order they get ready. After each merge, look at the open ones again. One
that now conflicts or is out of date goes back to its child for the rebase.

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

If you stop before the end, leave a handover comment: what landed, what is open
and where (pull request, branch, session), what you decided, and what comes next.

Without a tracking issue, keep the same list in this thread.

## 7. Finish

Pieces that are green one by one can still fail together. When the last one is
in, run the full checks and the end-to-end smoke test on the default branch as it
is now, and go through the goal of the tracking issue point by point. Close it
only if every point is met.

Then use the `close-out` skill for the children and for this thread, and report:
what landed, what you left out and why, and what needs the user.
