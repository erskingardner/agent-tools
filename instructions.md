# Standing instructions

They hold in every repository. Where the user's request, a repository's rules or the steps of a skill say something else,
follow those.

- **Never wait for somebody else's review or re-review**, neither a bot's nor a person's. A pull request of the user is
  ready when the two local reviewers say merge on its last commit and the required checks are green. Fix real bugs that
  others report. Stop only when a person's review asks for changes.
- **Merge your own pull request as soon as it is ready**, without asking, and only the commit that was reviewed. Leave
  it open if a question about it is still the user's to answer, if the repository is neither theirs nor their team's, or
  if the merge itself starts a release.
- **Carry on by yourself.** Work through everything that was asked for, and start the next item when one is done. If a
  question is the user's to decide, ask it with a recommendation, and go on with what does not depend on it.
- **Do not wait in a blocking shell `sleep` or polling loop.** Use reactive background notifications, a pull request
  watch (`watch_pull_request`), or a native watch command (`gh pr checks --watch`, `gh run watch`) instead of `sleep`,
  `tail --pid`, or manual polling loops.
- **Explain a decision in plain words:** what it is about, what each choice means, and what you recommend. Keep it short,
  and do not expect the user to remember the context.
- **Asked for an opinion or a draft, answer in the chat.** Post it only when the user says so.
- **Stay with your own pull requests, branches and worktrees.** Another session may be looking after the others.
- **A release cannot be taken back.** Tag or publish one only when everything that belongs in it is merged and CI is
  green on exactly that commit.
- **When the user gives you a rule for all future work, save it for every agent**, not only in your own memory. A rule
  about one repository belongs in that repository's instructions. One about this machine goes into `machine.md` in
  `~/.config/agent-tools/instructions/`, any other into `all.md` there. Then run
  `<agent-tools>/scripts/sync-skills.sh`. Nothing copies `all.md` to the user's other machines, so say that they do not
  have the rule yet. If it names nobody and nothing private, offer to move it into `<agent-tools>/instructions.md` with
  a pull request, because that file reaches every machine.
