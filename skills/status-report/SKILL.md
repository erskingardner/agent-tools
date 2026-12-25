---
name: status-report
description: >-
  Say in a few lines where things stand: what needs the user, what is stuck and
  for how long, what is running and when it is done, and what has landed. Checked
  live, not from memory. Covers this thread, one repository, or every session on
  every machine. Use when asked "how's it going", "where are we", "what's the
  status", "what's left", "what do you need from me", "did this merge", "how are
  all the PRs", "is it still running", "why is this taking so long", or for an
  overview of all sessions, also after a reboot or a night of work. Not for what
  a build or a release contains (ship-app), and not for cleaning up (close-out).
user-invocable: true
---

Source: https://github.com/erskingardner/agent-tools/tree/master/skills/status-report

If the repository has `.agents/status-report.md`, read it before you start: it holds the repository's own rules for this skill, and it wins where the two differ. If the repository has its own `status-report` skill in `.agents/skills/` or `.claude/skills/` without the Source line above, stop and follow that one instead.

# Report where things stand

Somebody who asks "how's it going?" wants to know four things: does it need me, is
it stuck, when is it done, what has landed. Answer those and leave out the rest:
what you did on the way, how hard it was, and the names of functions, tests and
files.

## 1. What the question covers

- "It", "this", "here": this thread, its pull requests, and the sessions it started.
- "The PRs", or a repository: the user's open pull requests there.
- "Everything", "all sessions", "overall": every session on every machine, and
  everything on GitHub that waits for the user.

A question with a yes or a no for an answer gets that first, with the link: "Yes,
#12 merged 20 minutes ago." Add only what changes what the user does next. If they
ask for one part, such as "what do you need from me?", give only that part.

## 2. Look, do not remember

What you last saw is out of date. Look again, at everything at once:

- **GitHub.** `scripts/what_waits.py` in this skill's folder shows the user's open
  pull requests with what each one waits for and for how long, the pull requests
  that wait for their review, the runs that wait for their approval, and the pull
  requests whose checks nobody has allowed to start. `--repo <owner/name>`
  narrows it down. `--merged 24` adds which of their pull requests landed in the
  last 24 hours. If it ends with 1, something is missing: say so.
- **Sessions.** In T3 Code, `t3_thread_list` with `settled: false` and `snoozed:
  false`. For everything, add `allProjects`, and ask on this machine and on each
  one in `t3_environment_links`. For this thread, take the entries whose
  `parentThreadId` is this thread, and its pull requests from
  `list_thread_pull_requests`.
- **What a session says.** `t3_thread_read` with `limit: 1` and `maxCharsPerItem:
  20000`. By default the end is cut off, and a question stands at the end. Leave
  out the sub-sessions of other threads: reading a final result marks it as
  delivered.
- **Your own background work.** The end of its log, and when that last changed.

| It is | when |
| --- | --- |
| Waiting for the user | a session has `waitingForInput`, or is `completed` and its last message asks something that nobody has answered or done since; a pull request or a run needs a person |
| Stuck | a session failed, was interrupted, or ends with a message that it hit a usage limit (it still counts as `completed`, and does not always go on by itself when the limit resets); a pull request is ready, has failed or has a conflict, and nobody watches it and no running session has it in its list; a step takes much longer than the last few times (`gh run list --workflow <name>`) |
| Running | a session is `running`, or `waiting`, which means for its own sub-session or command; checks are at work |
| Finished | a session is `completed`, has nothing open, and none of the rows above fits |

A running session can also hold questions that it has put aside, and nothing in the
list shows them. The tracking issue it works through may name them. Otherwise, say
which sessions you could not look into.

Things move while you look. If that took more than a minute, run the script again
just before you answer.

## 3. Do what is yours

If something of this thread is stuck and you know what to do, do it now and say so
in the answer: go on with your own pull request as `land-change` says, answer a
sub-session, start a check again that failed for no fault of the change, watch a
pull request that nobody watches. Go on with what the user has approved instead of
asking again, but do not start anything new because of the question.

What belongs to another session stays alone. Say what you found. If the user then
answers a question of that session, pass the answer on to it (`t3_thread_send`).

## 4. Answer

```text
<One sentence: how it stands, and when it is done if you can tell.>

**Needs you**
1. <Repository>: <the question, so that it makes sense without its thread>? I
   suggest <…>, because <…>. <link>

**Stuck**
- <What, for how long, and why. What you did about it, or what it takes.>

**Running**
- <Repository>, <link to the session>: <the step it is at, in plain words>.

**Landed**
- <What the user has now that they did not have before.> <links>
```

- Leave out what is empty. If nothing needs the user, the first sentence says so.
- Number what needs the user, so that "1: yes" is enough of an answer. Put what
  holds up the most work first.
- Aim for 15 lines, or 25 for everything. Shorten "Landed" first: when it is much,
  give a number for each repository and name the two or three that matter. Then
  shorten "Running". Never drop anything that needs the user.
- Pull requests whose checks nobody has allowed to start are one point for each
  repository: say how many wait, and offer to triage them (`pr-triage`).
- Give an end time only if you know how long such a step took before.
- Leave out pull requests that wait for the maintainers of somebody else's
  repository. For one of the user's own without a commit for a month, ask once
  whether they still want it.
- If they asked not long ago, say only what has changed. If nothing has, say why,
  and what you will do about it.
- For everything, add how many sessions are finished, and offer to clean them up
  (`close-out`).
