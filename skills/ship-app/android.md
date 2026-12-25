# White Noise for Android

Read `docs/release-flow.md` and `docs/android-release-pipeline.md` in the
repository. What to test is in `docs/manual-release-testing.md`.

| | Workflow | Started by | Takes |
| --- | --- | --- | --- |
| Staging | `android-staging-apk.yml` | twice a day, or you | 15 to 30 minutes |
| Production | `android-production-release.yml` | a merge into `master` | 20 to 35 minutes after the approval |
| GitHub Release | `android-github-release.yml` | a `v*` tag | a minute, no approval |
| Zapstore | `android-zapstore-publish.yml` | you, on `master` | 10 minutes and more after the approval |

- **Staging.** A run that you start takes the head of `develop` and waits for
  its full CI. If that is red, it fails, where the scheduled run takes the last
  green commit. A new run cancels the one in progress: look before you start
  one. The APK is an artifact of the run. It is gone after three days, and only
  somebody signed in to GitHub can download it.
- **Production** is there one and a half to two hours after you open the pull
  request: full CI runs there and again in the merge queue (land-change has a
  page about queues). It has two gates. `android-release-signing` makes the
  build. `google-play-internal` uploads it to Play's internal track: only if
  the user wants it there.
- **`android-repro-verify.yml` has to pass for that commit** before anything
  else can happen with the build: Play's internal track, the tag, Zapstore.
- **"Just an APK"** for the team is the one from the production run. It is there
  as soon as the run asks for `google-play-internal`; leave that open. With
  `origin/master` checked out and fetched, `release_bundle.py fetch --version
  <version> --directory <new folder>` in the repository's `scripts` folder
  downloads and checks it, about a gigabyte. Hand over the file and its
  SHA-256, not the link to the run. The SHA-256 of the `release-manifest.json`
  next to it is the one that the tag needs later.
- **It changes the database of the installed app for good.** Say whether it was
  tried as an update over the last version and then started cold. If not, the
  team does that first, on a device whose data may be lost.
- **If they cannot wait that long**, `just apk-production` on the release
  branch builds an APK on a machine that has the signing key. It is another file
  with the same number: it can never be published, and testing it proves nothing
  about the release. Say so when you offer it.
- **The order of the channels.** Play's review takes hours, and the tag
  publishes the GitHub Release at once. If GitHub should wait for Play, the tag
  waits.
- **For the user:** moving the build from the internal track to production in
  the Play Console. Agents have no access.
- **Zapstore.** Start it after the tag, which names the tested build; without
  one, name it with `build_run_id` and `manifest_sha256`. It also needs
  `expected_version` and `confirmation="PUBLISH ZAPSTORE <version>"`. Approve
  `zapstore-production` only after the user's yes. It is out when the receipt of the run says `verified_public`. A red run
  may still have published: `pending`, `submission_unknown` and `unresolved` do
  not mean that it failed. Never submit again then. Start the workflow with
  `verify_only: true`, and follow the pipeline document from there.
- **Merging back:** also remove `STABLE_PROMOTION.json` on `develop`.
