# Agent Tools

Canonical agent skills for Claude, Cursor, Codex, OpenCode, Pi, and Antigravity.

## Layout

```
skills/     # source of truth — edit skills here
scripts/    # sync and vendoring helpers
tests/      # `just test`
```

## Syncing skills

Prefer **symlinks** over copying where supported (one tree, no drift). For **Antigravity**, skills are copied via `rsync` instead because Antigravity's read boundary blocks symlinks that resolve outside `~/.gemini/config/skills/` when working in other repositories.

```bash
just sync-skills
# or
./scripts/sync-skills.sh
```

That syncs each skill into:

| Agent       | Mode    | Skills directory              |
|-------------|---------|-------------------------------|
| Claude      | symlink | `~/.claude/skills/`           |
| Cursor      | symlink | `~/.cursor/skills/`           |
| Codex       | symlink | `~/.codex/skills/`            |
| OpenCode    | symlink | `~/.config/opencode/skills/`  |
| Pi          | symlink | `~/.pi/agent/skills/`         |
| Antigravity | copy    | `~/.gemini/config/skills/`    |

If Codex (or another tool) already has an unmanaged real directory for a skill name — e.g. a curated plugin skill — the sync leaves it alone. Managed copies in Antigravity are tracked via `.agent-tools-managed`, and skills deleted from this repo are pruned automatically across all targets.

## Repository rules

A skill here says how the work goes everywhere. What only one repository needs
goes in that repository, in `.agents/<skill>.md`: the skill reads that file
first, and it wins where the two differ. For example, `.agents/land-change.md`
can say to merge by default, which checks to run and which commit trailers to
write, and `.agents/review-local.md` is handed to every reviewer.

Do not copy a skill into a repository to change it. Both copies then load under
the same name, and they drift apart.

## Vendoring skills into a repository

Teammates and cloud agents who do not have this repo can still use its skills
if the repository carries them:

```bash
./scripts/vendor-skills.sh ../some-repo review-local   # add
./scripts/vendor-skills.sh ../some-repo                # update
```

`land-change` hands parts of its work to `review-local`, `gh-create-pr`,
`test-audit` and `close-out`, so add those with it. `fan-out` needs all of them.

The copies are exact and come from the published `master`. If somebody edited
one in place, the script refuses to overwrite it: move the edit into
`.agents/<skill>.md`, or make it here.

## OpenCode

OpenCode also discovers `~/.claude/skills` for compatibility, so it picks up the
Claude-synced skills (`docs`, `pdf`, `docx`, `xlsx`, `pptx`, `morning`,
`google-workspace`, `import-memory`, `skill-creator`) in addition to this repo.
Those are denied in `~/.config/opencode/opencode.json` under `permissions`; add
a new deny rule there if Claude syncs another skill you do not want in OpenCode.

Our own skills win over the `~/.claude/skills` copies because
`~/.config/opencode/skills` has higher precedence, so editing here is still the
only change needed.

Plugins are not managed by this repo. Hand-written OpenCode plugins live in
`~/.config/opencode/plugins/` and are not synced or versioned.
