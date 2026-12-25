# Sync repo skills into Claude, Cursor, Codex, OpenCode, Pi, and Antigravity
sync-skills:
    ./scripts/sync-skills.sh

# Alias
sync: sync-skills

# Lint the scripts and run the tests, all test files at the same time
test:
    shellcheck scripts/vendor-skills.sh skills/*/scripts/*.sh
    cd tests && ls test_*.py | xargs -n 1 -P 0 bash -c 'said=$(python3 -m unittest "$1" 2>&1) || { echo "$said"; exit 1; }; echo "$1: $(echo "$said" | grep ^Ran)"' _
