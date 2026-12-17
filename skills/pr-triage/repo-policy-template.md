# Per-Repo PR Triage Policy Template

Use this template in either of two ways:

1. **Lightweight policy file (recommended for most repos):** Save the section below as `.github/pr-triage.md` (or add a `## PR Triage` section to `AGENTS.md`). The shared global `pr-triage` skill reads it automatically on every run—no duplicated skill logic to keep in sync.
2. **Full repo-local skill override:** Copy the entire `skills/pr-triage/` directory into `<repo>/.agents/skills/pr-triage/` (or `.claude/skills/pr-triage/`) and edit the `## Repo-specific rules` section of `SKILL.md`.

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
