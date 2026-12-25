# What differs between the repositories

Each repository's `AGENTS.md` and the guides it names have the details. If one
of them says something else than this page, follow the repository.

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
- The workflow replaces the branch with each new candidate until the first
  commit made by hand. From then on it only comments, and you move the branch
  with `just sync-rc`.
- Check with `just checks` and `just test-only <Suite...>` for the suites your
  repair touches (`AGENTS.md` has a table), then `just precommit` before the
  merge.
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

- The pull request opens as a draft, and a draft runs only the fast checks. The
  workflow opens no newer one while it is open.
- Follow `docs/updating-marmotkit.md`: what to read before you apply a pin, and
  what evidence the pull request needs when the ZIP does not list its features.
- A new version needs its `For MarmotKit <version>, ...` entry in
  `docs/manual-release-testing/cases/INT-010.md`: which migrations run, from
  which schema to which, and what to check after the upgrade.
- Follow `docs/ci-request-policy.md`: `just precommit`, one push for all of it,
  then mark the pull request ready so that the remaining checks run.
- Changed English words need every shipped locale in the same pull request.

## marmot-agents

- A bump that only moves the pin merges itself after CI's full tier. One that
  is still open needs you: a check failed, or the description names something
  "to finish by hand", such as MDK's `[patch]` entries, which move together
  with the pin.
- Your push starts only the pull request's own checks. Start the full tier
  yourself: `gh workflow run ci.yml --ref <branch> -f tier=full`.
- `tools/ci/check_pr_trailers.py` checks the trailers your commit needs.
- After one review round and a green full tier you may merge a repair without
  asking, but only while `state.json` on the `tree-state` branch says `green`.
