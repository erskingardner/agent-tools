---
name: pr-triage
description: >-
  Triage open pull requests on a single GitHub repository: scan the queue
  breadth-first, run pre-CI security checks on external forks, review ready PRs
  with pr-review, separate straightforward fixes from product-direction
  changes, triage bot and release-candidate PRs, flag drive-by slop, and
  batch-confirm safe merges. Use when asked to triage PRs, sweep a repo's open
  pull requests, or review the PR queue.
user-invocable: true
---

If the target repository has its own `.agents/skills/pr-triage/` or `.claude/skills/pr-triage/` (locally, or on its remote default branch), stop and follow that copy instead. It is the repo's specific version of this skill. If the file you are reading is already that copy, carry on.

# Triage Open Pull Requests

Triage all open PRs on a single GitHub repository in one pass: scan breadth-first, show a quick overview table, execute safe triage actions (pre-CI fork approvals and `pr-review` reviews), and finish with a single batch confirmation for ready merges and any close candidates.

## Repo-specific rules

> **Customizing per repository:** You can either (a) copy this skill into `<repo>/.agents/skills/pr-triage/` and edit this section directly, or (b) drop a lightweight policy file at `<repo>/.github/pr-triage.md` (or a `## PR Triage` section in `AGENTS.md`) using [repo-policy-template.md](repo-policy-template.md).

When running the shared skill, check the target repository's default branch via GitHub API for `.github/pr-triage.md`, `AGENTS.md` / `CLAUDE.md` (triage/review sections), and `CONTRIBUTING.md`, and apply any repo overrides on top of these defaults:

- **Never-auto-merge (always Camp 2 — require maintainer decision):**
  - Any PR touching `.github/workflows/`, `.github/actions/`, authentication, cryptography, protocol/spec definitions, database migrations, or public API/schema contracts.
  - Any new feature, architectural refactor, or change that shifts product direction.
  - Any dependency addition or major dependency upgrade.
  - Any PR marked breaking or lacking consensus when one is required by `CONTRIBUTING.md`.
- **Automated & bot PRs:** Triage Dependabot, Renovate, release-please, and automated release-candidate (RC) bump PRs (see Step 2.2).
- **Trusted team PRs:** Review and post feedback, then **leave for the teammate to merge themselves** (do not add to the merge-confirmation batch unless repo policy says otherwise).
- **Merge method:** `--squash` if allowed by the repo, else the repo's allowed merge method; use the merge queue when enabled on the base branch.

## Scope & workspace safety

- **Single repo, PRs only.** Take `owner/repo` or a GitHub repo URL from the user's message. If omitted, resolve the current git repo via `gh repo view --json nameWithOwner -q .nameWithOwner`. If neither exists, ask which repo to triage.
- **Prerequisites:** Verify `gh auth status` first. If unauthenticated, ask the user to run `gh auth login`.
- **Read-only local workspace:** Treat every local checkout, branch, and worktree as user-owned state. Do not clone, checkout, create worktrees, switch branches, or edit local files. Read everything remotely via `gh` / `gh api`, pinned to exact `headRefOid` SHAs.
- **GitHub state only:** Track triage state exclusively from GitHub state (existing review `commit.oid` vs current `headRefOid`, CI status, merge state). Do not invent custom labels or local state files.

## Step 1: Breadth-first scan & overview table

1. Fetch the full open PR queue in one shot using the bundled script (if `scripts/fetch_queue.py` is absent in a repo-local copy, gather the same fields with `gh pr list` and `gh api`):

   ```bash
   python3 <skill-dir>/scripts/fetch_queue.py [<owner/repo>]
   ```

2. Check `repository.repoLocalFiles` in the JSON output:
   - If `agentsSkillOverride` or `claudeSkillOverride` is `true` (and you are not already following that repo's copy), fetch that `SKILL.md` from `HEAD` via `gh api` and follow it instead.
   - If `policyFile` (`.github/pr-triage.md`) is `true`, fetch and read it via `gh api repos/<owner>/<repo>/contents/.github/pr-triage.md -q .content | base64 -d`. Also inspect `AGENTS.md` / `CLAUDE.md` / `CONTRIBUTING.md` if present for triage or contribution rules.

3. Classify every open PR into one bucket:

   | Bucket | Criteria | Planned action |
   | --- | --- | --- |
   | **Draft** | `isDraft: true` | Skip (list briefly in final rollup) |
   | **Own PR** | `author.isOwn: true` | Skip review (GitHub blocks self-review); report status |
   | **Already Reviewed** | `viewerReview.reviewedCurrentHead: true` | Skip re-review. Exception: if your review on this exact `headRefOid` is `APPROVED`, CI is now green with no conflicts, and it qualifies as Camp 1 or low-risk Bot/RC → include in **Merge Candidates** |
   | **Blocked** | `mergeable: CONFLICTING`, `mergeStateStatus: DIRTY`, or `ci.state: FAILING` | Leave in summary only (do not post nagging comments); record the exact blocker |
   | **Pre-CI External Fork** | `isCrossRepository: true`, `ci.state: ACTION_REQUIRED`, not draft/conflicting | Run **Pre-CI Security & Sanity Gate** (Step 2.1) |
   | **Bot / Automated PR** | `author.isBot: true`, or matches repo-configured RC/release automation | Run **Bot / RC Triage** (Step 2.2) |
   | **Team PR** | `author.isTeam: true` (`OWNER`, `MEMBER`, `COLLABORATOR`), not draft/blocked | Review with `pr-review`; leave for teammate to merge (Step 2.3) |
   | **Camp 1 (Straightforward)** | External human, small scoped bug fix / docs / test / chore, no sensitive paths, no direction shift, CI green, no conflicts | Review with `pr-review`; if approved & green → **Merge Candidates** (Step 2.4) |
   | **Camp 2 (Direction / High-Risk)** | New feature, protocol/spec/crypto/API/schema change, large diff, sensitive path, or never-auto-merge repo | Review with `pr-review` (scrutinize premise & direction); escalate to **Needs Your Decision** (Step 2.5) |
   | **Suspicious / Slop** | Unsolicited feature/refactor without issue alignment, hallucinated/unverified diff, drive-by churn | Review challenging premise; if gratuitously bad, flag as **Close Candidate** (Step 2.6) |

   *Note on `ci.state: PENDING` (non-fork):* If CI is actively running on an otherwise ready PR, you may still run `pr-review` now, but never add a PR to **Merge Candidates** until required CI is `GREEN`.

4. **Immediately print a concise Triage Overview Table** before starting Step 2:
   - Header line: repo link, total open PRs, and any repo-local policy loaded.
   - Columns: `PR` (clickable link + short title) | `Author` (with trust tag: `team`, `external`, `bot`, `own`) | `Bucket` | `CI / Merge` | `Linked Issues` | `Plan`.
   - Then proceed straight into Step 2 without waiting for confirmation.

## Step 2: Execute triage actions

Work through the actionable buckets in this order so external CI gets triggered early. Always verify `headRefOid` has not moved before approving CI or posting a review.

### 2.1 Pre-CI external fork gate (`action_required`)

For each external fork PR awaiting workflow approval:

1. Inspect the full diff (`gh pr diff <num> --repo <owner/repo>`) and verify every gate:
   - **No CI/build tampering:** Diff does not touch `.github/workflows/`, `.github/actions/`, `Dockerfile`, `Makefile`, `justfile`, `build.rs`, `setup.py`, `pyproject.toml` build hooks, `package.json` lifecycle scripts (`postinstall`, `prepare`, etc.), or scripts run during CI setup.
   - **No dependency supply-chain risk:** No new or altered dependencies pointing to custom URLs, git refs, or unfamiliar packages.
   - **Safe base workflows:** Fetch each workflow file listed in `ci.actionRequiredRuns[].path` from the base branch via `gh api` and confirm it does **not** use `pull_request_target` with untrusted fork checkout and does **not** target `self-hosted` runners.
   - **No malicious code or exfiltration:** No obfuscated payloads, env/secret dumping, or unexpected network calls in tests/build code.
   - **Basic sanity (anti-spam):** The PR looks like a plausible, scoped contribution rather than blatant spam or gratuitous AI slop. (If it is blatant spam/slop, do **not** burn CI minutes — handle it under Step 2.6 instead.)
2. Re-verify `headRefOid` matches the diff you inspected.
3. If **all** gates pass, approve each pending run for that `headRefOid`:

   ```bash
   gh api --method POST "/repos/{owner}/{repo}/actions/runs/{run_id}/approve"
   ```

   Record the PR under **CI Approved (revisit once checks finish)**. Do not stall the triage pass polling for slow CI.
4. If **any** security gate fails, do **not** approve CI. Escalate it under **Needs Your Decision** with the exact check that failed.

### 2.2 Bot & automated PRs (Dependabot, Renovate, RC bumps)

- **Dependency bumps (Dependabot / Renovate):**
  - Check semver change (patch/minor vs major), dev vs runtime scope, whether it touches crypto/auth/protocol/security-critical dependencies, and that the diff only contains expected manifest/lockfile updates.
  - **Low-risk** (patch/minor, non-sensitive dependency, green CI, clean diff): post a concise approval review via `pr-review` (if required or helpful) and add to **Merge Candidates**.
  - **High-risk** (major bump, crypto/protocol/security dependency, or breaking changelog): review risks/breaking changes, leave a comment/review, and escalate to **Needs Your Decision** (never auto-merge).
- **Automated release-candidate (RC) / version bump PRs** (e.g., mobile app RC updates):
  - Verify CI is green, version/tag progression makes sense, and the diff only contains expected RC/version/lockfile/changelog changes with no stray code drift.
  - Follow any repo-specific RC rules in `.github/pr-triage.md` / `AGENTS.md`. If green, clean, and repo policy permits merging, review and add to **Merge Candidates**; otherwise escalate to **Needs Your Decision**.

### 2.3 Team PRs (org members & collaborators)

- Follow the **`pr-review`** skill completely (context & linked issues first, question the need, apply `karpathy-guidelines.md` and `simplicity-guidelines.md`, post the required metadata header, inline comments, and `--approve` / `--request-changes` / `--comment`).
- Do not skip product-direction scrutiny just because the author is on the team—flag architectural or direction concerns clearly.
- **Leave the PR for the teammate to merge themselves.** Never add team PRs to **Merge Candidates** unless repo policy explicitly asks for it.

### 2.4 Camp 1 (external straightforward fixes)

- Read the full diff and linked issues carefully. If closer inspection reveals a new feature, product-direction shift, sensitive-path touch, or larger risk than expected, **promote it to Camp 2** (Step 2.5).
- Run the full **`pr-review`** skill and post the review on GitHub.
- Only if `pr-review` posts `--approve` **and** CI is `GREEN` **and** `mergeStateStatus` is clean (`CLEAN`, `HAS_HOOKS`, or `BLOCKED` solely because your approval was pending) **and** no repo guardrail blocks it → add to **Merge Candidates** along with its exact `headRefOid` and all linked issues (URL + exact title).

### 2.5 Camp 2 (features, product direction, high-risk)

- Run the full **`pr-review`** skill with heavy emphasis on **"Question the need"**:
  - Is there a linked issue with maintainer buy-in?
  - Does this push product UX, protocol behavior, or public API in a direction we actually want to own?
  - Is there a much smaller or cleaner path?
- Post the review on GitHub (`--comment` or `--request-changes` when design/direction needs maintainer sign-off).
- **Never add to Merge Candidates**, even if the code is cleanly written. Add to **Needs Your Decision** with a crisp summary of the product/architecture trade-off.

### 2.6 Unsolicited features & obvious drive-by / AI slop

- Focus the `pr-review` (`--request-changes` or `--comment`) on the core problem: unaligned premise, missing issue discussion, hallucinated/unverified code, or bloated scope. Do not waste effort nitpicking minor style details on a PR that should not land.
- If the PR is **gratuitously bad** (obvious spam, hallucinated APIs, massive uninvited AI rewrite, zero understanding of the codebase):
  - **Do not close it autonomously.**
  - Add it to **Close Candidates** in the final report with a 1-line rationale and a concise, firm closing comment ready for the user's approval.

## Step 3: Final report & single batch confirmation

Present a concise, scannable wrap-up (omit any section that has zero items):

### 1. Ready to merge (single confirmation)

Numbered list of Camp 1 and approved low-risk Bot/RC PRs only. For each item include:
- PR link (`#num`), title, author, reviewed `<short sha>`, CI green status
- **Linked issues:** `[#issue](url) — <exact issue title>` for each linked issue (or `Linked issues: none`)
- One-line summary of what changed

End this section with:
> Reply `merge all`, `merge 1, 3`, or skip any — I'll merge each pinned to its reviewed head SHA.

### 2. Close candidates (confirm before closing)

For any gratuitously bad slop/unsolicited PRs:
- PR link, author, 1-line reason
- Proposed stern closing comment (quoted)
- Ask: *"Reply `close #<num>` to close with the comment above."*

### 3. Needs your decision (Camp 2 & security escalations)

- Camp 2 PRs: PR link, author, linked issues (link + title), posted review verdict, and the specific product/direction/risk decision needed.
- Pre-CI security escalations: PR link, author, and the exact security check that blocked CI approval.

### 4. Reviewed & left for teammates

- Compact list: PR link, author, posted verdict (`Approved`, `Changes requested`, or `Commented`), and 1-line note if anything needs attention.

### 5. CI approved (revisit once checks finish)

- External fork PRs where workflow runs were approved: PR link, author, `<short sha>`, approved workflow names.

### 6. Blocked / skipped

- Compact rollup grouped by reason: **Conflicts**, **Failing CI** (name the failing check), **Drafts**, **Your own PRs**, and **Already reviewed at current head**.

## Step 4: Execute confirmed merges & closes

Run only after the user confirms which items to act on.

### Merging confirmed PRs

For each confirmed PR, re-verify its head and status right before merging:

```bash
gh pr view <num> --repo <owner/repo> --json id,headRefOid,mergeStateStatus,reviewDecision
```

- **Abort if `headRefOid` does not match the reviewed head SHA** — report that new commits were pushed and skip merging.
- **Abort if conflicts appeared or required CI is no longer green.**
- **If the base branch has a merge queue** (`repository.hasMergeQueue: true`), enqueue pinned to the reviewed head (never run `gh pr merge` on a queued branch):

  ```bash
  gh api graphql \
    -f query='mutation($id: ID!, $oid: GitObjectID!) { enqueuePullRequest(input: {pullRequestId: $id, expectedHeadOid: $oid}) { mergeQueueEntry { position } } }' \
    -f id="<pr-node-id>" \
    -f oid="<reviewed-head-sha>"
  ```

- **Without a merge queue**, merge pinned to the reviewed head using the repo's allowed method (`--squash` by default):

  ```bash
  gh pr merge <num> --repo <owner/repo> --squash --match-head-commit <reviewed-head-sha>
  ```

Report one line per merged or enqueued PR (with merge commit SHA or queue position).

### Closing confirmed PRs

For each PR the user explicitly confirmed to close:

```bash
gh pr close <num> --repo <owner/repo> --comment "<approved closing comment>"
```
