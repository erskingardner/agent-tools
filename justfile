# Sync repo skills into Claude, Cursor, Codex, OpenCode, Pi, and Antigravity
sync-skills:
    ./scripts/sync-skills.sh

# Alias
sync: sync-skills

# Lint the scripts and run the tests
test:
    shellcheck scripts/vendor-skills.sh skills/*/scripts/*.sh
    python3 -m unittest discover -s tests
