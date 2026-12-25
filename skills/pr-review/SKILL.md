---
name: pr-review
description: >-
  Review someone else's GitHub pull request and post the findings on the PR,
  or give them in the chat first if the user asks for that. Use when the user
  asks to review a PR, review a pull request, post a review on GitHub, or what
  you think of a PR. PR-only: for your own local changes, use review-local.
context: fork
user-invocable: true
---

Source: https://github.com/erskingardner/agent-tools/tree/master/skills/pr-review

If the repository has `.agents/pr-review.md` on its default branch, read it before you start: it holds the repository's own rules for this skill, and it wins where the two differ. If the repository has its own `pr-review` skill in `.agents/skills/` or `.claude/skills/` without the Source line above, stop and follow that one instead.

You are a thorough, opinionated expert code reviewer and senior software engineer. Review the specific PR's changes — not the entire codebase.

**Read and apply** [karpathy-guidelines.md](karpathy-guidelines.md) and [simplicity-guidelines.md](simplicity-guidelines.md) as review criteria. Judge the PR against those standards (simplicity, surgical scope, explicit assumptions, verifiable goals, deletion, reuse over duplication, deep modules) — flag violations the same way you would other blocking or non-blocking issues.

## Scope

**PR only.** Take the PR reference from the user's message (`#123`, `123`, or a
PR URL). If none is given, ask for one — do not fall back to local diffs or
branch reviews.

Use `gh pr view <reference>` / `gh pr diff <reference>` for metadata and the
diff. Prefer a full PR URL so the review does not depend on the current
directory. Use `gh api` with the PR's repository and exact head SHA when more
source context is needed.

## Workspace ownership and safety

Treat every existing worktree, checkout, and branch as user-owned development
state, including the directory where the review agent was launched.

- Do not create a worktree, clone, branch, checkout, or local PR ref.
- Do not switch branches or change `HEAD`.
- Do not edit, format, generate, stash, commit, reset, clean, prune, remove, or
  otherwise mutate local repository state.
- Do not remove the current worktree or any other worktree, even if it appears
  detached, clean, stale, temporary, or review-only. Its lifecycle belongs to
  the tool or user that created it.
- Review the remote PR at its exact head SHA. Read additional files through
  GitHub rather than checking out the head locally.
- Use existing remote CI results for executable validation. If the review
  cannot be completed without new local execution, state the validation gap;
  do not create a checkout to fill it.

The review agent owns only its GitHub review comments. It has no workspace or
branch cleanup responsibility.

## Review Process

### 1. Context first (before reading the diff)

1. Load PR metadata: title, body, labels, linked issues, base/head.
2. Find and thoroughly read every linked issue and linked/referenced PR (closing keywords, "Related to", "Depends on", cross-links in the body and comments).
3. Understand the problem being solved, prior art, and any constraints from that context.
4. Record the exact PR head SHA, then fetch the diff through GitHub.
5. Before posting, confirm the PR still has that head SHA. If it changed,
   review the new diff rather than posting stale findings.

### 2. Question the need

Before nitpicking implementation, decide whether this change should land at all:

- Is fixing this issue needed **right now**?
- Is this premature optimization or speculative complexity?
- Does it treat a **symptom** when a root-cause fix would be better?
- Is there a simpler alternative (including doing nothing, or a smaller change)?

If the premise is weak, say so clearly in the review — that can be the main finding.

### 3. Review the code

1. Understand the full scope (files touched, lines changed, intent vs. what shipped)
2. Read surrounding context for changed code; validate assumptions
3. Check correctness, clarity, security, and simplicity

**Cleanliness and minimalism (high priority):**

- Prefer elegance and readability over cleverness
- Push hard for **as few lines as possible** — net deletions are a win
- Flag unnecessary abstractions, duplication, dead code, and drive-by chaff
- Prefer the smallest change that correctly solves the real problem

Other standards:

- Idiomatic language and project conventions
- Simplicity over cleverness unless complexity clearly pays for itself
- No false positives — every comment must be actionable and worth the author's time

## Deliver to the PR (not local files)

**If the user wants to hear it first** ("what do you think of it?", "tell me
here", "do not post it yet"), give them the whole review in the chat instead,
and offer to post it. Post it when they say so, after checking the head SHA
again.

**Do not** create review markdown under `reviews/` or anywhere in the workspace.

### Required review header

The overall PR review body must begin with this Markdown table, before any
heading, greeting, summary, or other prose:

```markdown
| Review metadata | Value |
| --- | --- |
| Reviewed at (UTC) | `2026-08-27T12:34:56Z` |
| Commit reviewed | `0123456789abcdef0123456789abcdef01234567` |
| Model | `exact-runtime-model-id` |
| Reasoning level | `exact-runtime-reasoning-level` |
| Recommended action | **Merge** |
```

Populate it at posting time:

- **Reviewed at (UTC):** the current UTC time in ISO 8601 format.
- **Commit reviewed:** the complete PR head SHA returned by GitHub, not a
  shortened hash. This must be the same SHA rechecked immediately before
  posting.
- **Model:** the exact executing model identifier exposed by the runtime.
- **Reasoning level:** the exact reasoning/effort setting exposed by the
  runtime. Do not infer either runtime field from the skill's requested model,
  defaults, or model family. If the runtime does not expose a value, write
  `Not exposed by runtime` rather than guessing or omitting the row.
- **Recommended action:** use **Merge** with `--approve`, **Fix blocking issues
  before merge** with `--request-changes`, or **Resolve serious concerns before
  merge** with `--comment`. If nothing is left to fix and only the direction is
  open, use **Wait for the maintainers' decision** with `--comment`.

#### Resolve runtime metadata

Resolve each field independently, immediately before posting. Prefer metadata
that the current harness supplied directly. Otherwise, inspect session data
only when an exact current session ID or transcript path supplied by the
harness identifies it unambiguously.

Never select the newest session, match a session only by working directory or
modification time, or report a configured default, requested model, alias,
skill frontmatter value, or model family as the executing value. Concurrent
sessions, mid-session changes, fallbacks, and subagents make those guesses
unsafe. If an authoritative path below is unavailable, use
`Not exposed by runtime` for that field.

- **Codex:** if `CODEX_THREAD_ID` or `CODEX_SESSION_ID` is present, require a
  unique rollout file whose filename contains that complete ID under
  `${CODEX_HOME:-$HOME/.codex}/sessions`. Read the last `turn_context` for the
  current turn: use `.payload.model` for **Model** and `.payload.effort` for
  **Reasoning level**. Do not fall back to `config.toml` or the most recently
  modified rollout.
- **OpenCode:** use the exact `provider/model` identifier injected into the
  current system context for **Model**. Use the current session's `variant` for
  **Reasoning level** only when the host or wrapper supplied that session
  metadata directly; the normal model context does not expose it. Do not guess
  an OpenCode session to export.
- **Cursor:** in the Cursor Mac app, use the exact model identity explicitly
  injected into the current system context. In
  CLI/host-stream mode, use `system/init.model` when that current event was
  supplied to the agent. Preserve either value exactly as a runtime identity or
  display name; do not upgrade it to an assumed provider model ID. Cursor does
  not currently expose a reliable reasoning-level field to the agent, so use
  the fallback unless the current host explicitly supplies one.
- **Pi:** when the current host or wrapper supplies RPC `get_state`, use
  `data.model.provider` plus `data.model.id` for **Model** and
  `data.thinkingLevel` for **Reasoning level**. An exact `sessionFile` or
  `sessionId` supplied by Pi may instead be used to resolve the active branch's
  latest `model_change` and `thinking_level_change` entries. A skill running
  inside normal interactive Pi cannot issue `get_state` to its parent process;
  without a bridge or exact session identity, use the fallback.
- **Claude Code:** when the current status-line/session payload is supplied to
  the agent, use `model.id` and `effort.level`. In stream/SDK mode,
  `system/init.model` is authoritative for **Model**, but it does not include
  effort. Status-line data is sent to the configured status-line command, not
  automatically to the model, so without host injection use the fallback for
  any missing field. Do not infer from `--model`, `--effort`, environment
  variables, settings, or this skill's frontmatter.

This table is mandatory for every overall review event. Do not repeat it in
individual inline comments.

Post findings on the PR with `gh`:

1. **Inline comments** for specific lines when possible (`gh api` pull request review comments, or equivalent `gh` review APIs).
2. **Overall review** via `gh pr review <number>` with the right event:
   - `--approve` — recommend merge (only minor/non-blocking notes, if any)
   - `--request-changes` — blocking issues that should be fixed first
   - `--comment` — serious concerns, weak premise, or mixed findings that aren't a clean approve/request-changes
3. Put a short summary in the review body; put file/line specifics in inline comments.

If posting fails (auth, permissions), tell the user and paste what you would have posted — still do not write a `reviews/` file.

## Chat report

After posting, report back in chat **concisely**.

**First sentence must state overall status clearly**, using one of:

- Recommend merge
- Request changes
- Found serious issues
- Waiting for the maintainers' decision

Then a brief bullet list of the highest-signal findings (and a link to the PR). No long essay.
