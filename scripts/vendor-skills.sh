#!/usr/bin/env bash
# Copy skills from this repo into another repository's .agents/skills/, so that
# teammates and cloud agents without agent-tools get the same ones.
#
# usage: vendor-skills.sh <repo> [skill...]
#   repo    a checkout of the repository to update
#   skill   a skill to add; with none, only updates the ones already vendored
#
# Copies are exact, and come from this repo's published master, never from your
# working tree. A repository's own rules go in its .agents/<skill>.md, so a copy
# somebody edited in place is refused rather than overwritten. The skills and
# their commit are recorded in .agents/skills/.vendored.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: vendor-skills.sh <repo> [skill...]" >&2
  exit 2
fi

source_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
agents="$(git -C "$1" rev-parse --show-toplevel)/.agents"
shift
dest="$agents/skills"
manifest="$dest/.vendored"
for path in "$agents" "$dest" "$manifest"; do
  if [[ -L "$path" ]]; then
    echo "$path is a symlink; vendoring would change what it points to" >&2
    exit 1
  fi
done

git -C "$source_root" fetch --quiet origin
new="$(git -C "$source_root" rev-parse origin/master)"
old=""
vendored=""
if [[ -f "$manifest" ]]; then
  old="$(awk '$1 == "commit" { print $2 }' "$manifest")"
  vendored="$(awk '$1 == "skill" { print $2 }' "$manifest")"
fi
if [[ -z "$vendored" && $# -eq 0 ]]; then
  echo "nothing is vendored in $dest yet; name the skills to add" >&2
  exit 2
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for commit in $old $new; do
  mkdir -p "$tmp/$commit"
  git -C "$source_root" archive "$commit" skills | tar -x -C "$tmp/$commit"
done

# Check everything before changing anything.
failed=0
for name in $vendored; do
  if ! diff -r "$tmp/$old/skills/$name" "$dest/$name" >&2; then
    echo "$name was edited in $dest. Move the edit to .agents/$name.md or into agent-tools, restore the copy, and retry." >&2
    failed=1
  fi
done
names="$(printf '%s\n' "$vendored" "$@" | sort -u)"
for name in $names; do
  if [[ ! $name =~ ^[a-z0-9-]+$ || ! -d "$tmp/$new/skills/$name" ]]; then
    echo "$name is not a skill in agent-tools at $new" >&2
    failed=1
  elif [[ -e "$dest/$name" ]] && ! grep -Fxq "$name" <<< "$vendored"; then
    echo "$dest/$name exists and was not vendored by this script. Move what is specific to the repository to .agents/$name.md, delete the folder, and retry." >&2
    failed=1
  fi
done
[[ $failed -eq 0 ]] || exit 1

mkdir -p "$dest"
for name in $names; do
  rm -rf "${dest:?}/$name"
  # -L: a file that is a symlink into another skill becomes a real copy.
  cp -RL "$tmp/$new/skills/$name" "$dest/$name"
  echo "vendored $name at ${new:0:7}"
done
# Last, so that an interrupted run still records what was vendored before it, and
# the repository's own git can restore the rest.
{
  echo "# Exact copies from https://github.com/erskingardner/agent-tools, made by its"
  echo "# scripts/vendor-skills.sh. Do not edit them here: this repository's own rules"
  echo "# for a skill go in .agents/<skill>.md."
  echo "commit $new"
  for name in $names; do echo "skill $name"; done
} > "$manifest"
