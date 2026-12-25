# Start an agent when MDK publishes

Use a scheduler that can run a command first and starts the agent only if the
command exits 0. Then an agent comes to each candidate as soon as there is
something to do, and the checks in between cost nothing. Every 30 minutes, in
the repository's folder:

```sh
python3 ~/.claude/skills/bump-marmotkit/scripts/pending_bump.py --gate
```

- When MDK has published and the repository's bump workflow has not looked yet,
  it starts that workflow, which otherwise runs once a day.
- When the pull request's checks are done, it lets one agent start for that
  candidate, and another after 12 hours if the first has not said `--done`.
- It stays quiet while somebody else works on the pull request.
- When it cannot reach GitHub for a day, it lets an agent start to find out why.
  A command that fails looks the same as one that says no.

The prompt can be short: "Use the bump-marmotkit skill in this repository." Give
each run its own worktree, made from the branch where daily work lands.

In T3 Code the command is the scheduled task's "Gate script", which only the
user can fill in. Until it is there, keep the task to once a day: without it,
every run starts an agent.
