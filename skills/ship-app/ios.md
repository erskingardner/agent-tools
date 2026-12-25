# White Noise for iOS

Read `docs/release-flow.md` and `docs/releases.md` in the repository. What to
test is in `docs/manual-tests.md`.

| | Workflow | Started by | Takes |
| --- | --- | --- | --- |
| Staging | `ios-staging-nightly.yml` | every night, or you | 10 to 20 minutes |
| Production | `ios-production-release.yml` | a merge into `master` | 20 minutes after the approval |
| Publish | `ios-appstore-publish.yml` | a `v*` tag | a few minutes after the approval |

- A production build is there about an hour after you open the pull request:
  full CI takes 30 to 45 minutes.
- The nightly run builds nothing if the commit already has a `staging/*` tag. A
  run that you start always builds, and does not look at CI.
- Staging and production are two apps in TestFlight. Say which one you mean.
- Publishing makes no new build. It takes the one that is in TestFlight, so
  Apple must have finished processing it. The section of the version in
  `CHANGELOG.md` becomes "What's New" in the App Store and the text of the
  GitHub Release, which is public before the App Store is.
- **For the user:** submitting the version for review in App Store Connect. The
  workflow only prepares it.
- To publish the same tag again after a repair on `master`: `gh workflow run
  ios-appstore-publish.yml --ref master -f tag=<tag>`.
