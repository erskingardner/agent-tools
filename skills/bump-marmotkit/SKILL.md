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
- `start:` No workflow has looked at the candidate yet. Run the command it
  shows, wait for the pull request's checks (land-change, "Wait so that
  something wakes you"), and run the script again.
- `act:` It needs you.

Then read the repository's `AGENTS.md` and its part of
[repositories.md](repositories.md), and make sure you are the only one on it:

- Another session may have started on the same pull request. Look at its latest
  comments and commits, and at your host's threads if it lists them. If one is
  at work, stop.
- If a person's review asks for changes, stop and report, unless the user or
  the repository calls that reviewer advisory.
- Otherwise claim it: `gh pr edit <pr> --add-assignee @me`.

## 2. See what really changed

MDK describes every candidate against its last *stable* release: the impact,
the "breaking changes" in the pull request, and, on its `rc-meta` branch,
`rc/integration-notes.md` and `rc/signature_delta.json`. From the second
candidate on, most of that is in the app already.

What counts is the step from the candidate that is pinned now. The diff of the
generated bindings in the pull request shows the calls that changed. The link
that the script prints shows MDK's commits in between; look there for changes
in behavior, which no signature shows, and for storage migrations. Then read
the integration notes for just those parts.

## 3. Sort every failure

Read the logs of all failed checks before you fix the first. Each failure is
one of these:

- **Not from the bump.** It also fails on the base branch, or it is in code
  that never reaches MDK, such as a test on a fake runtime. Say why on the pull
  request and rerun the failed job once. If it fails again, it is not a flake.
- **A regression in MDK.** The app uses MDK as documented, and the result is
  now wrong. Prove it: run the same test ten times on the old pin and ten times
  on the new one. Do not build a way around it in the app. Search MDK's open
  issues; if nobody has reported it, file it with the two versions and commits,
  the counts and the smallest steps that show it. MDK's issues are public:
  leave out everything from real accounts, devices and logs. Link the issue on
  the pull request, and hand over (step 6).
- **A decision.** Somebody has to choose what the user sees or what the app
  does: a new state, its words, a changed default. Ask it on the pull request,
  with your recommendation, and hand over.
- **A repair.** The app has to call something differently, handle a new case,
  or expect a new value in a test. That is step 4.

One bump can have all four. Do the repairs anyway: it saves the next session
from finding the same errors again.

## 4. Repair

Work on the pull request's own branch, in your own worktree and with the full
history (never a shallow fetch).

- Never edit the pin or the generated bindings by hand. The repository's sync
  command writes both. Use it also to move this branch to a newer candidate
  that comes out while you work.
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

## 5. Check, review, push once

Run the checks that [repositories.md](repositories.md) and `AGENTS.md` name for
what you touched. Look at how many tests ran: a filter that matches nothing
passes too. If the machine is already loaded above 1.5 per core, do not add a
heavy build to it; leave that to CI and say so.

Then get your repair reviewed with `review-local`. One round is enough here,
unless it leads to a large fix. Commit signed, and push everything in one go:
the runners are few, and every push starts the full checks again.

## 6. Merge, or hand over

Merge it yourself (squash, `--match-head-commit <sha>`) only when every check
passed on its head, there are no conflicts, and one of these is true:

- the impact is `none` or `patch`, and there are only the workflow's own
  commits on the branch;
- the repository's rules let you merge more than that, as marmot-agents does;
- the user told you to.

In every other case it waits for a person. Say on the pull request, in a few
lines, what changed for the app, what you repaired, and the one question that
is left. "Ready. Shall I merge it?" is one too.

After a merge, close the older bump pull requests that this one replaces, with
a link to it.

Whether it merged or waits for somebody, say that you are done with the
candidate, or the schedule sends another agent after 12 hours:

```sh
python3 /abs/path/bump-marmotkit/scripts/pending_bump.py --done <version>
```

Your report starts with where it stands: merged, or the question. Then what
changed for the app, what you repaired, issues you filed, and what is new in
MDK and not used yet.

## Run it on a schedule

A scheduler that can run a command first, and starts the agent only if that
exits 0, brings an agent to each candidate within minutes and costs nothing in
between. Give it this command, in the repository's folder, every 30 minutes:

```sh
python3 ~/.claude/skills/bump-marmotkit/scripts/pending_bump.py --gate
```

It starts the repository's bump workflow as soon as MDK has published, and an
agent when the pull request's checks are done: one for each candidate. The
prompt can be short: "Use the bump-marmotkit skill in this repository."

In T3 Code the command is the scheduled task's "Gate script", which only the
user can fill in. Until it is there, keep the task to once a day, because every
run starts an agent.
