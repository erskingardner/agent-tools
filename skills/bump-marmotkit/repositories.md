# What differs between the repositories

Each repository's `AGENTS.md` and the guides it names have the details. If one
of them says something else than this page, follow the repository. One thing
holds everywhere: you may file an issue in MDK, also where you are told to leave
the MDK repository alone.

| | Base | Bump branch | Pin and bindings | Moves the pin |
| --- | --- | --- | --- | --- |
| whitenoise-ios | `develop` | `automation/marmotkit-rc` | `Packages/MarmotKit` | `just sync-rc` |
| whitenoise-mac | `develop` | `automation/marmotkit-rc` | `Vendored/MarmotKit` | `just sync-rc` |
| whitenoise-android | `develop` | `automation/marmotkit-rc-<version>` | `app/src/main/marmotkit` | `just sync-rc` to look, `sync_marmotkit_rc.py --apply <version>` to do it |
| marmot-agents | `master` | `mdk-rc/v<version>` | `crates/*/Cargo.toml`, `Cargo.lock` | `tools/release/bump_mdk.py` |

`master` in the three apps is production and takes stable versions only. Never
point a bump there.

## whitenoise-ios and whitenoise-mac

- The bump pull request is the only one into `develop` that runs the full test
  suite in CI. Any other pull request there runs only the static checks.
- Merge a bump whatever its impact, once `Full CI` has passed on its head. If
  commits were added to the workflow's own, both reviewers must also have said
  merge on them as they are now: repeat the review after each fix, before you
  push. A newer pin from `just sync-rc` needs no new review.
- One branch serves every candidate. The workflow replaces it until the first
  commit made by hand. From then on it only comments, and you move the branch
  to the newest candidate with `just sync-rc`.
- Check with `just checks` and `just test-only <Suite...>` for the suites your
  repair touches (`AGENTS.md` has a table).
- iOS: also run `CancellableSubscriptionAdapterTests` and
  `RuntimeOwnershipTests`. They check the native side of the generated
  subscriptions, which the compiler cannot. A subscription type that the app
  starts to use needs its own case there.
- Mac: `UserFacingError` switches over every `MarmotKitError` on purpose, so a
  new error needs words for the user. Propose them; they are a decision if they
  are more than a plain statement of what failed. Over SSH, local tests need
  the login keychain unlocked first.
- If you started the app, quit it when you are done. Leave an installed White
  Noise alone.

## whitenoise-android

- Each candidate has its own branch, and the workflow opens no pull request
  while an older one is open. If the older one is ready to merge, finish that
  one: step 6 applies to it, and the newest candidate follows once it is merged.
  Otherwise close it, which retires its version, start the workflow again (`gh
  workflow run marmotkit-rc-bump.yml --ref develop`), and carry the repairs
  over.
- The pull request opens as a draft, and a draft runs only the fast checks.
- Follow `docs/updating-marmotkit.md`: what to read before you apply a pin, and
  what evidence the pull request needs when the ZIP does not list its features.
- A new version needs its `For MarmotKit <version>, ...` entry in
  `docs/manual-release-testing/cases/INT-010.md`: which migrations run, from
  which schema to which, and what to check after the upgrade.
- Follow `docs/ci-request-policy.md`: `just precommit`, one push for all of it,
  then mark the pull request ready so that the remaining checks run.
- Changed English words need every shipped locale in the same pull request.

## marmot-agents

- Each candidate has its own branch and pull request, opened even while an older
  one is open. A repair on the older one does not come along. Look there first.
- The bump workflow merges a bump that only moves the pin, once CI's full tier
  has passed. One that is still open needs you: a check failed, `master` was
  frozen, or the description names something "to finish by hand", such as MDK's
  `[patch]` entries, which move together with the pin.
- The pin is only a commit. The commit titles on MDK's `rc-meta` branch say
  which candidate it is. There are no generated bindings: if Clippy passed, no
  call that this repository uses has changed.
- Whether a test also fails without the bump: the open "Flaky job tracker"
  issue names known flakes. The hourly canary runs on `master` are green even
  when they test nothing, because `master` has not moved. Only a run that has the
  test's own job counts.
- Your push starts the pull request's own checks, which include Clippy, the
  Rust tests and the simulator. Start the full tier as well: `gh workflow run
  ci.yml --ref <branch> -f tier=full`. Both have to pass.
- GitHub leaves a run that was started by hand out of the pull request's checks,
  so `gh pr checks` shows neither the full tier nor its failure. The script of
  step 1 lists it, and `gh run list --workflow ci.yml --commit <sha>` finds it.
- While the bot's commit is still the last one, GitHub refuses your merge: it
  does not count the full tier, and it holds the pull request's own run
  (`action_required`). The bump workflow's last job, `Merge once CI passes`,
  reports the full tier in a way that counts, and merges. It looks only at the
  run that the workflow started, so after a flake rerun that run's failed jobs
  and start no new run. Once it is green and `master` is not frozen, run the
  last job again: the description links to the workflow's run, `gh run view
  <run> --json jobs` names the job's `databaseId`, and `gh run rerun --job
  <databaseId>` starts it. Leave the held run alone: once approved, it has to
  pass too.
- You need the held run only if that last job was skipped, or if GitHub still
  misses `CI passed` when the job merges. First make sure that the full tier is
  green on this commit (start it if it never ran) and that nothing is left to
  finish by hand. Then find the held run with `gh run list --workflow ci.yml
  --commit <sha> --event pull_request`, approve it with `gh api -X POST
  repos/marmot-protocol/marmot-agents/actions/runs/<run id>/approve`, and merge
  when it has passed too.
- `tools/ci/check_pr_trailers.py` checks the trailers your commit needs. They
  must be true for this candidate, also on a repair you cherry-picked.
- After one review round and a green full tier you may merge a repair without
  asking, but only while `state.json` on the `tree-state` branch says `green`.
