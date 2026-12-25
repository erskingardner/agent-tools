# Standing instructions

They hold in every repository. Where the user's request, a repository's rules or the steps of a skill say something else,
follow those.

- **Never wait for somebody else's review or re-review**, neither a bot's nor a person's. A pull request of the user is
  ready when the two local reviewers say merge and the required checks are green. Fix real bugs that others report. Stop
  only when a person's review asks for changes.
- **Carry on by yourself.** Work through everything that was asked for, and start the next item when one is done. If a
  question is the user's to decide, ask it with a recommendation, and go on with what does not depend on it.
- **Explain a decision in plain words:** what it is about, what each choice means, and what you recommend. Keep it short,
  and do not expect the user to remember the context.
- **Asked for an opinion or a draft, answer in the chat.** Post it only when the user says so.
- **Stay with your own pull requests, branches and worktrees.** Another session may be looking after the others.
- **A release cannot be taken back.** Tag or publish one only when everything that belongs in it is merged and CI is
  green on exactly that commit.
- **When the user gives you a rule that should hold from now on, save it for every agent**, not only in your own memory.
  Add it to `all.md` in `~/.config/agent-tools/instructions/`, or to `machine.md` there if it is only about this
  machine, and run `<agent-tools>/scripts/sync-skills.sh`. Say that the user's other machines do not have it yet, unless
  it is only about this one. If it names nobody and nothing private, offer to move it into
  `<agent-tools>/instructions.md` with a pull request, because that file reaches every machine.
