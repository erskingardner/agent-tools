# Per-Repo PR Triage Policy Template

Save the section below as `.agents/pr-triage.md` in the repository, and edit it. The `pr-triage` skill reads it from the default branch on every run.

---

```markdown
# PR Triage Policy

## Merge guardrails
- **Never auto-merge this repo:** false  <!-- set true for specs, crypto crates, or high-assurance repos -->
- **Preferred merge method:** squash     <!-- squash | merge | rebase -->
- **Never-auto-merge paths (always Camp 2):**
  - `.github/workflows/**`
  - `specs/**`
  - `src/crypto/**`
  - `src/mls/**`
  - `migrations/**`

## Product direction & scope
- **Current focus / roadmap priorities:**
  - <e.g., Stability and MLS interop bug fixes; no new UX surfaces without an approved issue>
- **Require a linked, maintainer-approved issue for:**
  - All new features and protocol/spec changes
  - Any PR larger than ~300 changed lines

## Bot & automated PRs
- **Dependency bumps (Dependabot / Renovate):**
  - Patch/minor non-sensitive bumps: eligible for Camp 1 merge confirmation when CI is green
  - Major bumps or crypto/networking/core-protocol crates (`openmls`, `nostr-*`, etc.): always Camp 2
- **Automated release-candidate (RC) PRs:**
  - Match pattern: `<e.g., title starts with "chore(release):" or branch "rc/*">`
  - Allowed files: `<e.g., pubspec.yaml, ios/Runner.xcodeproj/**, android/app/build.gradle, CHANGELOG.md>`
  - Eligible for merge confirmation when CI is green and only allowed files changed: `true`

## Contributor rules
- **Team PRs:** Review and leave for the author to merge themselves.
- **External fork CI approval:** Allowed after passing the pre-CI security gate (disable if repo uses `pull_request_target` with fork checkout or self-hosted runners).
- **Drive-by / AI-slop policy:** Flag gratuitous unsolicited PRs as close candidates with a brief note pointing to `CONTRIBUTING.md`.
```
