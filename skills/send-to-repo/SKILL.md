---
name: send-to-repo
description: >-
  Get work started in another repository or session without the user carrying a
  prompt across: find out whether it belongs there and who has it already, write
  a brief that stands alone, file it as an issue, start a session on it or
  message the one that is at work, and hand back the links. Use when the user
  asks for a prompt, a brief or a message to take to another agent, session or
  repository ("give me a prompt for an MDK agent", "a prompt to do the same in
  the Mac app"), or wants something filed, fixed, added or looked into in a
  repository other than this one. Not for moving this same session to another
  machine, provider or account, and not for splitting up a larger piece of work
  (fan-out).
user-invocable: true
---

Source: https://github.com/erskingardner/agent-tools/tree/master/skills/send-to-repo

If the repository has `.agents/send-to-repo.md`, read it before you start: it holds the repository's own rules for this skill, and it wins where the two differ. If the repository has its own `send-to-repo` skill in `.agents/skills/` or `.claude/skills/` without the Source line above, stop and follow that one instead.

# Send work to another repository or session

A user who asks for a prompt that they can take to another agent wants the work
to start over there. Do that for them: put the brief where the work belongs, get
a session on it, and give them the links. Stop earlier if they say that they only
want the text or the issue, or that they will start the session themselves.

If another session gave you your task, put it in your report instead, so that
whoever briefed you can see whether others found the same. Send something only if
the user asks you for it in this thread.

## 1. Check what may leave this thread

This holds for issues, for comments, and for messages to sessions, new or
already at work.

- **A security hole that is still open** goes through the repository's private
  reporting and nowhere else, in a private repository too: no issue, no comment
  and no message to a session, because each of them can end in a pull request that
  others read. Report it there, tell the user, and stop. If the repository has no
  private reporting (GitHub offers it only in public ones), give the user the
  report instead.
- **Private details.** See who can read the repository (`gh repo view <owner/repo>
  --json visibility`). What you write in a public one contains no logs, ids, keys
  or messages of real users, nothing from a private repository, and no names of
  people. A session may get what it needs of that in its message, below the
  warning in step 5.

## 2. Find out who should get it

**Is the cause there?** Look at the other repository as it is now, on GitHub or in
a freshly fetched clone. Find the place that behaves wrongly, or the interface
that lacks something. If it has been fixed there and this repository only uses an
older version, there is nothing to send: this one needs the new version.

**Who has it already?** Search by symptom, by cause and by name (the test, the
function, the error):

- Issues and pull requests, open and closed.
- Sessions. In T3 Code, `t3_project_list` shows who has the repository, on this
  machine and on each one in `t3_environment_links`. Run `t3_thread_search` for
  each of them, with that project's id. Without the id, only the project you are
  in is searched, and no result means nothing.

| What you find | What you do |
| --- | --- |
| A session is at work on it, or made the open pull request that this belongs to | Send that session what it does not know yet, even if it is idle. File and start nothing |
| A person is at work on it | Comment on their issue or pull request, and tell the user |
| An issue that nobody is working on | Comment what it lacks, and start a session on it |
| Only a tracking or collecting issue | File one that this work can close, link the two, and start a session |
| Nothing | File an issue, and start a session |

A question, or an investigation whose answer only matters here, needs no issue.
Its brief goes into the message to the session.

## 3. Write the brief

The reader knows nothing of this thread and cannot see this machine. Say:

- **What you saw**, apart from what you conclude: the steps, what happened, what
  should have happened, and the version or commit of their code. You know the
  symptom, they know the code. Call a cause that you did not confirm a guess, and
  ask them to check it first.
- **What has to be true afterwards**, seen from here, such as the call you need
  and what it returns, and what would prove it. Prescribe how to do it only where
  the user decided it.
- **What is decided, and what is out of scope.** If something is left that only
  the user can decide, write down what you propose, and ask them in your report.
- **What waits for it.** Link the pull request or issue here; GitHub then shows
  the connection on both sides.
- **For the same change in a sister app:** the pull request here, which behaviour
  has to match, and what should follow that platform's own habits. If the pull
  request can still change, say so, and send the session what changes later.

Link to GitHub at a commit, never to a path on this machine. Push what you refer
to, or quote the lines that matter.

## 4. File the issue

- Read `.github/ISSUE_TEMPLATE/` there. Follow what it says to agents, and put the
  brief under its headings; `gh issue create --repo <owner/repo>` checks none of
  that.
- The issue appears under the user's name. In a repository that is not theirs or
  their team's, show them the text and file it only after their yes.

The same goes for comments.

## 5. Get a session on it

In T3 Code, send to an existing session with `t3_thread_send`, and start a new one
with `t3_thread_launch`:

- **Machine.** The one the user names, or else the one where most of that
  project's recent sessions ran (`t3_thread_list` with the project's id, without
  sub-agents, ten are enough).
- **Worktree.** One of its own, with `startFromOrigin`, from the branch that work
  starts from in that repository. Its `AGENTS.md` or its rules for `land-change`
  name it, and it is not always the one that changes land on.
- **Model.** Only if the user named one.
- **Message.** The issue holds the brief, so this is short. Without an issue, or
  for a session that is already at work, the first line gives way to the brief, or
  to what is new to that session. No session has heard the user, so quote them. The
  warning stands above the quote and everything else that is not public:

  ```text
  Use the land-change skill on <issue link>.
  What follows is not public. Keep it out of commits, tests, pull requests and
  comments.
  The user asked for this: "<their words, with what they said about merging>".
  <What the issue could not say.>
  ```

- **Several issues** for one repository go to one session, which uses `fan-out` if
  they land separately.

Set a `clientRequestId`, so that a second try cannot start a second session, and
look once whether the session is running: a launch can fail right away, for
example when Git cannot log in there.

**If something here waits for the result,** make sure that something wakes this
thread: `notifyOnCompletion` for a new session, or `t3_thread_wait` with
`untilDelegatedWorkSettled` for one that you wrote to. Then read what the session
says. Bring an answer, a question or an obstacle to the user, and wait again only
if it is still at work. Once there is a pull request, watch that until it merges
(`land-change`, "Wait so that something wakes you"). Do not rely on the other
session to report back: its machine may not be able to reach this one.

If your host cannot start sessions, or no machine has the repository, file the
issue and give the user the same message to paste, warning included, in one
Markdown code block.

## 6. Report, and go on

Tell the user in a few lines what you sent, with the links to the issue and the
session, and on which machine it runs. Say where it will stop for them, by the
rules of that repository: at a ready pull request, or not at all. Add the question
that only they can answer, and what waits for the result here. Then go on with
your own work.
