#!/usr/bin/env bash
set -euo pipefail

# Sync skills from this repo into each agent's default skills directory.
#
# Prefer symlinks over rsync: one canonical tree, no drift, edits apply
# everywhere immediately. Use rsync for tools whose security boundary blocks
# symlinks resolving outside their config directory (Antigravity).
#
# Codex may already ship curated skills under the same names. We never replace
# an unmanaged real directory — only symlinks pointing here, or directories
# recorded in .agent-tools-managed for copy targets.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SKILLS_SRC="$REPO_ROOT/skills"

# Format: "tool:mode:dest_root" where mode is "symlink" or "copy"
TARGETS=(
  "claude:symlink:$HOME/.claude/skills"
  "cursor:symlink:$HOME/.cursor/skills"
  "codex:symlink:$HOME/.codex/skills"
  "opencode:symlink:$HOME/.config/opencode/skills"
  "pi:symlink:$HOME/.pi/agent/skills"
  "antigravity:copy:$HOME/.gemini/config/skills"
)

MANIFEST_NAME=".agent-tools-managed"

if [[ ! -d "$SKILLS_SRC" ]]; then
  echo "error: skills directory not found at $SKILLS_SRC" >&2
  exit 1
fi

is_in_manifest() {
  local manifest="$1"
  local name="$2"
  [[ -f "$manifest" ]] && grep -Fxq "$name" "$manifest"
}

link_skill() {
  local tool="$1"
  local dest_root="$2"
  local name="$3"
  local src="$SKILLS_SRC/$name"
  local dest="$dest_root/$name"

  mkdir -p "$dest_root"

  if [[ -L "$dest" ]]; then
    local current
    current="$(readlink "$dest")"
    if [[ "$current" == "$src" ]]; then
      echo "  [$tool] $name (ok)"
      return
    fi
    # Refresh stale/wrong symlink
    ln -sfn "$src" "$dest"
    echo "  [$tool] $name (updated symlink)"
    return
  fi

  if [[ -e "$dest" ]]; then
    # Preserve native/curated installs (e.g. Codex plugin skills)
    echo "  [$tool] $name (skipped — existing non-symlink at $dest)"
    return
  fi

  ln -s "$src" "$dest"
  echo "  [$tool] $name (linked)"
}

copy_skill() {
  local tool="$1"
  local dest_root="$2"
  local name="$3"
  local src="$SKILLS_SRC/$name"
  local dest="$dest_root/$name"
  local manifest="$dest_root/$MANIFEST_NAME"
  local next_manifest="$dest_root/$MANIFEST_NAME.tmp"
  local action="copied"

  mkdir -p "$dest_root"

  if [[ -L "$dest" ]]; then
    local current
    current="$(readlink "$dest")"
    case "$current" in
      "$SKILLS_SRC"/*)
        rm "$dest"
        action="migrated symlink -> copy"
        ;;
      *)
        echo "  [$tool] $name (skipped — foreign symlink at $dest)"
        return
        ;;
    esac
  elif [[ -e "$dest" ]]; then
    if is_in_manifest "$manifest" "$name"; then
      action="synced"
    else
      echo "  [$tool] $name (skipped — existing unmanaged path at $dest)"
      return
    fi
  fi

  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete "$src/" "$dest/"
  else
    local tmp
    tmp="$(mktemp -d "$dest_root/.${name}.XXXXXX")"
    cp -a "$src/." "$tmp/"
    rm -rf "$dest"
    mv "$tmp" "$dest"
  fi
  printf '%s\n' "$name" >> "$next_manifest"
  echo "  [$tool] $name ($action)"
}

# Remove links that pointed into this repo for skills that no longer exist.
# Only links whose target is under $SKILLS_SRC are touched, so links owned by
# another tool (or a curated install) are left alone.
prune_stale_links() {
  local tool="$1"
  local dest_root="$2"
  [[ -d "$dest_root" ]] || return 0

  local link target
  for link in "$dest_root"/*; do
    [[ -L "$link" ]] || continue
    target="$(readlink "$link")"
    case "$target" in
      "$SKILLS_SRC"/*) ;;
      *) continue ;;
    esac
    if [[ ! -e "$link" ]]; then
      rm "$link"
      echo "  [$tool] $(basename "$link") (pruned removed skill)"
    fi
  done
}

# Remove copied skill directories that were managed by this script but deleted
# from $SKILLS_SRC.
prune_stale_copies() {
  local tool="$1"
  local dest_root="$2"
  local manifest="$dest_root/$MANIFEST_NAME"
  [[ -f "$manifest" ]] || return 0

  local name
  while IFS= read -r name; do
    [[ -z "$name" ]] && continue
    if [[ ! -d "$SKILLS_SRC/$name" && -d "$dest_root/$name" && ! -L "$dest_root/$name" ]]; then
      rm -rf "$dest_root/$name"
      echo "  [$tool] $name (pruned removed skill)"
    fi
  done < "$manifest"
}

# OpenCode previously used a whole-dir symlink; prefer a real directory of
# per-skill links so it matches the other agents.
normalize_opencode_skills_dir() {
  local dest_root="$HOME/.config/opencode/skills"
  if [[ -L "$dest_root" ]]; then
    echo "  [opencode] replacing whole-dir symlink with skills directory"
    rm "$dest_root"
  fi
  mkdir -p "$dest_root"
}

echo "Syncing skills from $SKILLS_SRC"
normalize_opencode_skills_dir

# Prune once per target first, so stale entries go even when no skills remain.
for target in "${TARGETS[@]}"; do
  IFS=":" read -r tool mode dest_root <<< "$target"
  prune_stale_links "$tool" "$dest_root"
  if [[ "$mode" == "copy" ]]; then
    prune_stale_copies "$tool" "$dest_root"
  fi
done

shopt -s nullglob
skills=("$SKILLS_SRC"/*/)
if [[ ${#skills[@]} -eq 0 ]]; then
  for target in "${TARGETS[@]}"; do
    IFS=":" read -r tool mode dest_root <<< "$target"
    if [[ "$mode" == "copy" && -f "$dest_root/$MANIFEST_NAME" ]]; then
      : > "$dest_root/$MANIFEST_NAME"
    fi
  done
  echo "  (no skills found)"
  exit 0
fi

# Prepare fresh manifests for copy targets.
for target in "${TARGETS[@]}"; do
  IFS=":" read -r tool mode dest_root <<< "$target"
  if [[ "$mode" == "copy" ]]; then
    mkdir -p "$dest_root"
    : > "$dest_root/$MANIFEST_NAME.tmp"
  fi
done

for skill_dir in "${skills[@]}"; do
  name="$(basename "$skill_dir")"
  # skip hidden dirs
  [[ "$name" == .* ]] && continue
  for target in "${TARGETS[@]}"; do
    IFS=":" read -r tool mode dest_root <<< "$target"
    if [[ "$mode" == "copy" ]]; then
      copy_skill "$tool" "$dest_root" "$name"
    else
      link_skill "$tool" "$dest_root" "$name"
    fi
  done
done

# Commit manifests for copy targets so future runs can sync & prune cleanly.
for target in "${TARGETS[@]}"; do
  IFS=":" read -r tool mode dest_root <<< "$target"
  if [[ "$mode" == "copy" ]]; then
    mv "$dest_root/$MANIFEST_NAME.tmp" "$dest_root/$MANIFEST_NAME"
  fi
done

echo "Syncing standing instructions"
"$SCRIPT_DIR/sync-instructions.py"

echo "Done!"
