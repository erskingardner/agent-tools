# Template for a repository's triage policy

Save the text below as `.agents/pr-triage.md` in the repository. Fill in what you know, and delete every line and section that says nothing: the defaults of the `pr-triage` skill then apply. The skill reads the file from the default branch on every run, and adds to "Decided before" when a maintainer settles something.

---

```markdown
# Pull request triage

This repository's rules for the `pr-triage` skill (https://github.com/erskingardner/agent-tools/tree/master/skills/pr-triage).

## Decided before

What we do not want, or want in one certain way, and why. A rule covers what it names and no more. If you know a reason that the decision did not consider, say so on the pull request or on an issue.

- **<The rule in a few words.>** <Why, and what to do instead.> (<#123>)
- **No search across all chats that loads old messages in the client.** It is slow on large chats, so it waits for the library's index. Search inside one chat does not have to wait. (#123)

## Needs a maintainer's decision

- <Paths, for example `src/crypto/**`, `specs/**`, `migrations/**`>
- <Kinds of changes, for example a new setting, or more than 300 changed lines without an agreed issue>
- <Everything: nothing is ever merged from a batch here>

## Who merges, and how

- <Team members merge their own pull requests.>
- <Merge method, if it is not squash>
- <What a pull request needs besides green checks, for example a signed-off issue or a changelog entry>

## Automated pull requests

- <Dependency updates: patch and minor versions may go into the batch when the checks are green. Major versions, and everything around networking or cryptography, need a decision.>
- <Release candidates: branch `<name>`, allowed files `<paths>`, and which skill or person looks after them>

## Checks

- <What green proves here and what it does not, for example: pull requests only get static checks, so look for the result of the full test run in the description.>
- <Whether checks of pull requests from forks may be approved at all: not if a workflow uses `pull_request_target` with the fork's code, or a self-hosted runner.>
```
