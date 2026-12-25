# Agent Tools

Canonical agent skills for Claude, Cursor, Codex, OpenCode, Pi, and Antigravity.

## Layout

```
skills/           # source of truth — edit skills here
instructions.md   # what every agent should always do
scripts/          # sync and vendoring helpers
tests/            # `just test`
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

## Standing instructions

`instructions.md` holds what every agent should always do, in every repository.
The same command puts it into the global instruction file of each agent:

| Agent       | File                             |
|-------------|----------------------------------|
| Claude      | `~/.claude/CLAUDE.md`            |
| Codex       | `~/.codex/AGENTS.md`             |
| OpenCode    | `~/.config/opencode/AGENTS.md`   |
| Pi          | `~/.pi/agent/AGENTS.md`          |
| Antigravity | `~/.gemini/AGENTS.md`            |

The text goes between two marker lines, and the rest of the file is left alone.
Cursor keeps its user rules in its settings and reads none of these files, so
paste them there.

This repository is public. Rules that name people or machines go into `*.md`
files in `~/.config/agent-tools/instructions/`, which are added after the
public ones: `all.md` for rules that hold on every machine, `machine.md` for
this one. Agents also save new rules there first. Nothing copies these files to
your other machines.

Every agent reads this text at the start of every session, so keep it short.
What only matters for one kind of task belongs in a skill.

## Repository rules

A skill here says how the work goes everywhere. What only one repository needs
goes in that repository, in `.agents/<skill>.md`: the skill reads that file
first, and it wins where the two differ. For example, `.agents/land-change.md`
can say to stop before the merge, which checks to run and which commit trailers
to write, and `.agents/review-local.md` is handed to every reviewer.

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
