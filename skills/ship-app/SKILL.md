---
name: ship-app
description: >-
  Build and release the White Noise apps (iOS, Mac, Android): say what is on
  staging, in production and public right now and what waits for approval,
  start a staging build, make a production build for the team to test, and
  publish a release to the App Store, GitHub, Google Play or Zapstore once the
  user has said yes to exactly that build. Use when asked to kick off or check
  a staging or production build, whether a build ran, reached TestFlight or
  contains a change, which MarmotKit a build has, to make an APK, to cut,
  ship, tag or publish a release, to approve a release run, or to merge master
  back into develop after one. Not for moving the MarmotKit pin
  (bump-marmotkit) or for ordinary changes (land-change).
user-invocable: true
---

Source: https://github.com/erskingardner/agent-tools/tree/master/skills/ship-app

If the repository has `.agents/ship-app.md`, read it before you start: it holds the repository's own rules for this skill, and it wins where the two differ. If the repository has its own `ship-app` skill in `.agents/skills/` or `.claude/skills/` without the Source line above, stop and follow that one instead.

# Ship a White Noise app

`develop` pins MDK's newest candidate and makes the staging app. `master` pins
stable MDK releases and makes the production app. Each repository's
`docs/release-flow.md` has the steps and the commands. Follow it; this page is
about what goes wrong between the steps, and [ios.md](ios.md),
[mac.md](mac.md) and [android.md](android.md) add what is special about each
app.

Fetch first, and read the repository's documents as they are on
`origin/develop`: a checkout can be weeks old. Make changes in a worktree of
your own.

**Nothing becomes public before the user said yes to exactly that build**
(step 5). A version that is out cannot be taken back.

## 1. What is asked for?

- **An answer**: did it run, where is it, what is in it. Step 2, then stop.
- **A staging build.** Step 3.
- **A production build for the team.** That is also what "internal testing",
  "a production TestFlight" and "just an APK" mean. Step 4. It is not a
  release.
- **A release**, or a store by its name. Steps 5 and 6, and step 4 first if
  the team has not tested a production build of it.

If it could be either of the last two, make the build and ask about the
release.

## 2. What is there?

```sh
python3 /abs/path/ship-app/scripts/release_state.py [ios | mac | android]
```

It only reads. It shows the last staging build, what `master` holds and how
its build went, what the public has, and what waits for an approval.

- **Name a build so that the user finds it.** A staging build keeps the last
  production version, and only its number tells it apart: `20261224.34` is the
  day (UTC) and the number of the run. On Android it is `staging-<commit>`.
- **Is a change in a build?** `git merge-base --is-ancestor <commit> <build's
  commit>`, with the commit that landed on the branch. After a "no", search for
  its pull request too, `git log <build's commit> --grep '#123'`, because a
  cherry-picked fix has another commit there.
- **A green upload means that Apple has received the build**, no more. It shows
  up in TestFlight once Apple has processed it, sometimes after more than half
  an hour. So say "uploaded", with the number to look for. If it is still
  missing after an hour, the reason is in App Store Connect under "Build
  Uploads", where only the user can look.

## 3. A staging build

1. If MDK has a newer candidate than `develop` pins, look at its pull request.
   If `bump-marmotkit` lets you merge it as it is, do that first. If not, make
   the build without it, and say what the newer candidate waits for.
2. If `develop` has nothing newer than the last staging build, do not build
   again. Name that build. If the user waits for a certain change, check that
   it is on `develop`.
3. Start it with `gh workflow run <workflow> --ref develop`, check that the new
   run has the commit you mean, and stay with it (below). If checks on that
   commit failed, say so.
4. If it fails because of the code, fix that with land-change and start again.

Then run the script again, and report what it shows.

### Stay with a run

`gh run watch` ends only with the whole run, so it never tells you that an
approval is needed. Use this as a background command, so that something wakes
you (land-change, "Wait so that something wakes you"):

```sh
python3 /abs/path/ship-app/scripts/release_state.py --wait <link to the run>
```

It ends when the run is done, needs an approval, or is held up by another run.
Start it again after each approval, with `--past <environment>`. Do that also
when it is the user who has to approve: they do it on GitHub, without telling
you. Give the command two hours if your host has a time limit.

If the runner died or Apple did not answer, start the failed job again at once.
That needs the approval again.

## 4. A production build for the team

This build may become the release, so make it the way a release is made: a pull
request into `master`, built by the workflow and not on your machine. The
request covers all of that, also the merge and the gates in front of this
build. Do not come back to ask for each of them. Say when it will probably be
there; the pages of the apps have the times.

1. **Which commit?** The one the user names. Otherwise the last staging build
   that the team has used; say how old it is. Not the head of `develop`, which
   nobody has used.
2. **Is its MarmotKit stable?** The script says whether MDK made its last
   stable release from exactly that candidate. If not, stop and say so. A
   production build opens people's real data, and what a candidate changes in
   their database cannot be undone. Promoting a candidate is a release of MDK
   and needs its own yes. If MDK made the stable release from another candidate,
   this commit cannot ship: look for a staging build that has that one.
3. **What is on `master`?** If a version there is not public yet, a fix for it
   goes into `master` as a small pull request with the next build number and
   the same MarmotKit. If the user wants what is new on `develop` instead, that
   version is skipped. Say which of the two you do.
4. **The release branch.** Follow release-flow.md. If `origin/master` is not an
   ancestor of the commit you start from, merge it in first and keep the
   candidate's pin, which `just promote-stable` then replaces. What is in the
   staging build has been reviewed; look closely at what you add. Have a
   conflict that you solved by hand reviewed with `review-local`. Merge with a
   regular merge commit, never squash.
5. **The release notes are part of the build.** Write them now, for the people
   who will read them, and show them to the user together with the build. A
   word changed later is a new build.
6. **The workflows that run are those in the commit you merge or tag**, not
   those on `develop`. Look there what a push to `master` and a `v*` tag start.
   If `develop` has fixed a release workflow since, take the fix along.
7. **Approve the gate** of this build, and stay with the run until the build is
   there.
8. **Leave a comment on the pull request** with what a later session needs to
   publish exactly this build: version, build number, commit, link to the run,
   and on Android the SHA-256 of the manifest.

### Gates

GitHub takes your approval for the user's. Give one only if the run behind it
does what the user asked for and nothing beyond it. A production build for the
team needs the signing gate, and the one for Play's internal track only if they
want it there. The gate `apple-production-signing` also stands before the
publishing workflows, so look at the workflow and the commit, not at the name
of the gate:

```sh
gh api repos/<repo>/actions/runs/<run>/pending_deployments
gh api -X POST repos/<repo>/actions/runs/<run>/pending_deployments \
  -F 'environment_ids[]=<environment id>' -f state=approved -f comment='<what was asked for>'
```

If GitHub does not let you, give the user the link and stay with the run.

Leave runs alone that nobody asked you about, and mention them. On iOS and Mac
a production run that waits holds up every later one. If it is for a commit
that nobody needs any more, ask the user whether you may cancel it.

## 5. Publish

Public is the App Store, Google Play's production track, Zapstore, the update
feed of the Mac app, and every `v*` tag, because it starts publishing. Nothing
but you stops it: on Android a tag does not even need an approval.

1. **Finish everything else first.** The checks on the build's commit passed, no
   fix for it is open, `origin/master` is still that commit, and you know how
   the last release ended in every channel.
2. **Ask once, with the whole list**: app, version, build number, commit and
   MarmotKit; who tested this build, or that nobody did, and every problem
   still open; the channels in their order; the release notes; and what cannot
   be undone.
3. **Only a clear yes to that list counts**, from the user, in this
   conversation. What they said before they saw it does not: "ship it" was
   about the work up to here. The yes is for this build and these channels. A
   new build, another channel or a new problem needs a new one. If nobody is
   watching this run, stop here and leave the list as your question.
4. **Push only the commit that they said yes to.** `just tag-release` tags what
   `origin/master` is by then, and something may have been merged since. The tag
   is only on your machine until you push it, so first compare `git rev-parse
   '<tag>^{commit}'` with the commit in the list. If it is another one, delete
   that tag on your machine and ask again.
5. **One channel after the other**, in that order. Check each before the next.
   If one fails, stop and say what is public by now. Never move or delete a tag
   that was pushed, and never push another one to repair the first. If only the
   publishing workflow is broken, repair that and start it again for the same
   tag. If the app is, the fix gets its own build, its own test and its own yes.

## 6. Afterwards

- Check each channel where the public sees it. Stores take hours, so say what
  is still in review.
- Tell the user which steps only they can take, and where. The pages of the
  apps name them.
- Merge `master` back into `develop` without being asked, as its own pull
  request with a regular merge commit. `develop` keeps its candidate pin. This
  is done when the script no longer lists commits that are missing there.

End with this, for every build you made or published:

```
<app> <staging | production> <version> (<build>), MarmotKit <version>, from <commit>
Where:     <TestFlight, path of the APK, App Store…> <there | uploaded at … | in review>
Tested:    <by whom and how, or not yet>
Approved:  <gates you approved, with their runs>
For you:   <steps only the user can take>
Not done:  <channels that were not part of this, runs that still wait>
```
