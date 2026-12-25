# White Noise for Mac

Read `docs/release-flow.md` in the repository.

| | Workflow | Started by | Takes |
| --- | --- | --- | --- |
| Staging | `mac-staging-nightly.yml` | every night, or you | 10 to 15 minutes |
| Production | `mac-production-release.yml` | you, on `master` | 15 minutes after the approval |
| Publish | `mac-dmg-release.yml` | a `v*` tag | 15 minutes after the approval |

- A production build is there about an hour after you open the pull request:
  full CI takes 30 to 50 minutes.
- The nightly run builds nothing if the commit already has a `staging/*` tag. A
  run that you start always builds, and does not look at CI.
- Users get the app as a DMG, not from the App Store. The production build in
  TestFlight is for the team only. If a tag also starts
  `mac-appstore-publish.yml`, do not approve that run.
- **Publishing makes a new build** from the tagged commit, of the target that
  updates itself. Nobody has tested that file, and the update feed offers it at
  once to every installed copy. So the team tests the TestFlight build of the
  same commit first. Right after publishing, check that the DMG opens and shows
  the new version, or ask the user to.
- The section of the version in `CHANGELOG.md` becomes the text of the GitHub
  Release and of the update window.
- To publish the same tag again after a repair on `master`: `gh workflow run
  mac-dmg-release.yml --ref master -f tag=<tag>`.
