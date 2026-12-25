---
name: bump-marmotkit
description: >-
  Bring MDK's newest release candidate into a repository that uses it (White
  Noise for iOS, Mac and Android, or marmot-agents): find the bump pull
  request, see what really changed since the pinned candidate, sort each
  failure into flake, MDK regression, product decision or repair, make the
  repairs, and get the pull request merged or down to one clear question. Use
  when MDK or MarmotKit has a new release candidate, when a "Pin MarmotKit" or
  "Bump pinned MDK" pull request is open or failing, when asked to bump, pin,
  update or integrate MarmotKit or MDK in one of these repositories, or on a
  schedule. Not for promoting a stable version or releasing an app.
user-invocable: true
---

Source: https://github.com/erskingardner/agent-tools/tree/master/skills/bump-marmotkit

If the repository has `.agents/bump-marmotkit.md`, read it before you start: it holds the repository's own rules for this skill, and it wins where the two differ. If the repository has its own `bump-marmotkit` skill in `.agents/skills/` or `.claude/skills/` without the Source line above, stop and follow that one instead.

# Bump MarmotKit

MDK publishes a release candidate on most days, and each repository that uses
it has a workflow that opens a pull request for the new pin. You take it from
there, until it is merged or waits for one clear answer from a person.

A bump moves the pin and repairs what that breaks. It targets the branch where
daily work lands, never production, and nothing gets around that branch's
rules: no direct push, no admin merge, no automatic merge.

## 1. Is there anything to do?

```sh
python3 /abs/path/bump-marmotkit/scripts/pending_bump.py
```

Run it in the repository, or give it `owner/repo`. It shows the newest
candidate, the pin, the pull request and its checks, and ends with one of:

- `wait:` There is nothing to do now. Report that line and stop.
- `start:` The repository's bump workflow has not looked at the candidate yet.
  Run the command it shows, wait for the pull request's checks (land-change,
  "Wait so that something wakes you"), and run the script again.
- `act:` It needs you. If the bump workflow failed, there may be no pull
  request yet: read the run's log, start it again once if the cause has passed,
  and otherwise report what is broken.

Then read the repository's `AGENTS.md` and its part of
[repositories.md](repositories.md), and make sure you are the only one on it.

- Look at the pull request's latest comments and commits, and at your host's
  threads if it lists them. If another session is at work on it, stop. That it
  is assigned to your own account does not tell you.
- If a person's review asks for changes, stop and report, unless the user or
  the repository calls that reviewer advisory.
- Otherwise claim it: `gh pr edit <pr> --add-assignee @me`.

The script also lists open pull requests for older candidates. Everything below
is about the newest one, so get there first; repositories.md says how. Read the
older pull request on the way: a repair on it is often the one you need. If you
cherry-pick it and its patch stays the same, its review still counts.

## 2. See what changed

If checks failed, read their logs first; the script links them. They tell you
what to look for, and one cause often fails many tests.

MDK describes a candidate against its last *stable* release: the impact, the
breaking changes in the pull request, and `rc/integration-notes.md` on its
`rc-meta` branch. If the pin is the candidate that became that release, this is
your step exactly. Otherwise much of it is in the app already, and what counts
is the step from the pinned candidate:

- **Calls that changed**: the diff of the generated bindings in the pull
  request.
- **Behavior that changed**, which no signature shows: MDK's commits in between
  (the script prints the link). There can be hundreds. Search them and the
  notes for the call that fails and for the words of the error.
- **New storage migrations.** The notes also list old migration files that were
  edited. The new ones do not exist at the pinned commit.

## 3. Sort every failure

Judge each failing test by itself, not the job it runs in. It is one of these:

- **Not from the bump.** It also fails without it, it is a known flake, or it
  never reaches MDK, such as a test on a fake runtime. Say why on the pull
  request and rerun the failed job once. If the same test fails again, look
  closer.
- **A repair.** The app has to call something differently, handle a new case or
  expect a new value, or a test relied on something that MDK never promised.
  That is step 4.
- **A regression in MDK.** The app uses MDK as documented, and the result is
  now wrong. Prove it: run that one test at least ten times on the base branch,
  which has the old pin, and as often on the bump. It is worth a heavy local
  build. Then check in MDK's own docs that it promises what the test expects.
  Do not build a way around it in the app. Search MDK's open issues, and if
  nobody has reported it, file it, with both versions and commits, the counts
  and the smallest steps that show it. You may file issues there, but not change
  MDK from here. They are public: leave out everything from real accounts,
  devices and logs. Link the issue on the pull request.
- **A decision.** Somebody has to choose what the user sees or what the app
  does: a new state, its words, a changed default. Ask it on the pull request,
  with your recommendation.

A regression or a decision stops the merge, but not the repairs: make those,
then hand over (step 6). The next session then starts from them.

## 4. Repair

Work on the pull request's own branch, in your own worktree and with the full
history (never a shallow fetch). If git says that another worktree already uses
that branch, leave that worktree alone: fetch, and start a branch of your own
from `origin/<bump branch>`.

- Never edit the pin or the generated bindings by hand. The repository's sync
  command writes both. Use it also to move the branch to a newer candidate.
- Fix what does not compile before you look at failing tests: one changed type
  can hide the rest.
- Give a new case in an exhaustive `switch` or `when` the meaning that MDK
  gives it. A `default` or `else` that only quiets the compiler hides the next
  one.
- Never look at the text of an MDK error to tell two situations apart. If the
  type does not tell them apart, that is a gap in MDK: file it there.
- Change what a test expects only if MDK changed it on purpose, and name the
  MDK commit in yours.

**What is new in MDK is a second job.** Leave it out and list it in your report,
with the issue that tracks it if there is one. If the user asked you to take
it in as well, repair first, then add it to the same branch. Settle with the
user what people will see before you build it.

## 5. Check, review, push, and look again

Run the checks that [repositories.md](repositories.md) and `AGENTS.md` name for
what you touched. Look at how many tests ran: a filter that matches nothing
passes too. If the machine is already loaded above 1.5 per core, leave the
heavy builds to CI and say so.

Commit your repair signed, and get it reviewed with `review-local`. One round is
enough here, unless it leads to a large fix or repositories.md wants both
reviewers to say merge. Push everything in one go: the runners are few, and every
push starts the full checks again. If your local branch has another name, push
with `git push origin HEAD:<bump branch>`. Any other push leaves the pull
request without your repair.

Then wait for the checks, and sort what fails now as in step 3. One failure
often hides the next.

## 6. Merge, or hand over

Merge it yourself (squash, `--match-head-commit <sha>`, no `--delete-branch` or
`-d`) only if all of this is true:

- it pins the candidate you looked at, and has no conflicts;
- every check passed on its head;
- no regression and no decision from step 3 is open, even if a rerun came out
  green;
- the impact is `none` or `patch` and there are only the workflow's own commits
  on the branch, or the repository's part of [repositories.md](repositories.md),
  its own rules or the user let you merge more than that.

In every other case it waits for a person. Say on the pull request, in a few
lines, what changed for the app, what you repaired, and the one question that
is left. "Ready. Shall I merge it?" is one too.

GitHub deletes the remote branch by itself. With `--delete-branch`, `gh` would
also remove the worktree of an earlier session that still has the bump branch
checked out, and with it a repair that was never pushed.

After a merge, close the older bump pull requests that this one replaces, with
a link to it.

Whether it merged, waits for somebody or never got a pull request, say that you
are done, or the schedule sends another agent after 12 hours. Name the newest
candidate that the script showed you:

```sh
python3 /abs/path/bump-marmotkit/scripts/pending_bump.py --done <version>
```

Your report starts with where it stands: merged, or the question. Then what
changed for the app, what you repaired, issues you filed, and what is new in
MDK and not used yet.

To let a schedule start this skill when MDK publishes, see
[schedule.md](schedule.md).
