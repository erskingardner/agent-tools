#!/usr/bin/env python3
"""Show your open pull requests, what each one waits for and for how long, and what waits for you elsewhere.

usage: what_waits.py [--repo OWNER/NAME]... [--merged HOURS]

Only reads. Also shows the pull requests of others that wait for your review, the workflow runs that wait
for an approval you can give, and the pull requests whose checks may not start before somebody allows it,
because a new contributor or a workflow opened them. Looks at every repository unless --repo names some; for
approvals that means the 40 with the latest pushes. --merged also lists your pull requests that landed in the
last HOURS.
Exits 1 if GitHub did not answer in full.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

SHOWN = 100  # GitHub does not give more than this at once
QUERY = """
query($open: String!, $review: String!, $merged: String!, $first: Int!) {%s
  open: search(query: $open, type: ISSUE, first: $first) { issueCount nodes { ... on PullRequest {
    title url isDraft baseRefName mergeable mergeStateStatus reviewDecision
    autoMergeRequest { enabledAt } mergeQueueEntry { position }
    repository { viewerPermission }
    latestOpinionatedReviews(first: 20) { nodes { state submittedAt author { login } } }
    commits(last: 1) { nodes { commit { committedDate statusCheckRollup { contexts(first: 100) { totalCount nodes {
      ... on CheckRun { name status conclusion startedAt completedAt
        checkSuite { id workflowRun { event workflow { id } } } }
      ... on StatusContext { context state createdAt }
    } } } } } }
  } } }
  review: search(query: $review, type: ISSUE, first: $first) { issueCount nodes { ... on PullRequest {
    title url createdAt author { login }
  } } }
  merged: search(query: $merged, type: ISSUE, first: $first) { issueCount nodes { ... on PullRequest {
    title url mergedAt repository { nameWithOwner }
  } } }
  viewer { repositories(
    first: 40, orderBy: {field: PUSHED_AT, direction: DESC}, isArchived: false,
    affiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER],
    ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]
  ) { nodes { nameWithOwner viewerPermission } } }
}
"""
READY, REPAIR, PERSON, REVIEW, APPROVE, CHECKS, MOVING, UNKNOWN, DRAFT, OTHERS = GROUPS = (
    "Ready to merge",
    "Needs a repair",
    "Needs a person",
    "Waits for your review",
    "Waits for your approval",
    "Checks are not done",
    "Will merge by itself",
    "GitHub does not say yet whether it can merge",
    "Drafts",
    "Up to the maintainers of that repository",
)
FINE = {"SUCCESS", "NEUTRAL", "SKIPPED"}
APPROVAL = {"WAITING", "ACTION_REQUIRED"}
QUEUED = {"QUEUED", "REQUESTED", "PENDING"}
RUNNING = {"IN_PROGRESS"}
WRITE = ("ADMIN", "MAINTAIN", "WRITE")


class CannotTell(Exception):
    pass


def gh(*args: str) -> tuple[list, str]:
    """GitHub's answers, one for each line, and what went wrong if they are not complete."""
    try:
        done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=60)
        answers = [json.loads(line) for line in done.stdout.splitlines()]
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise CannotTell(f"Asking GitHub failed: {error}") from error
    return answers, (done.stderr.strip() or f"gh ended with {done.returncode}") if done.returncode else ""


def entries(path: str, part: str = "") -> list[dict]:
    """All entries of a list, from all of its pages."""
    answers, problem = gh("--paginate", path, "--jq", f".{part}[]")
    if problem:
        raise CannotTell(problem)
    return answers


def ask(repos: list[str], hours: float, now: datetime) -> tuple[dict, list[str]]:
    scope = "".join(f" repo:{repo}" for repo in repos)
    # A search does not complain about a repository that does not exist. Asking for it by name does.
    known = "".join(
        f"\n  repo{n}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ nameWithOwner viewerPermission }}"
        for n, (owner, _, name) in enumerate(repo.partition("/") for repo in repos)
    )
    since = f"{now - timedelta(hours=hours):%Y-%m-%dT%H:%M:%SZ}"
    fields = {
        "query": QUERY % known,
        "open": f"is:pr is:open archived:false sort:updated-desc author:@me{scope}",
        "review": f"is:pr is:open archived:false draft:false sort:updated-desc user-review-requested:@me{scope}",
        "merged": f"is:pr is:merged merged:>={since} sort:updated-desc author:@me{scope}",
    }
    answers, problem = gh("graphql", "-F", f"first={SHOWN}", *(x for key in fields for x in ("-f", f"{key}={fields[key]}")))
    answer = answers[0] if answers else {}
    data = answer.get("data") or {}
    if not all(data.get(part) for part in ("open", "review", "merged", "viewer")):
        raise CannotTell(f"GitHub did not answer: {problem or answer}")
    return data, [error.get("message", "unknown error") for error in answer.get("errors", [])]


def approvals(repo: dict, now: datetime) -> tuple[list[str], str]:
    """What waits in this repository for an approval that you can give, and what went wrong if anything did."""
    name = repo["nameWithOwner"]
    runs = f"repos/{name}/actions/runs"
    found = []
    try:
        waiting = entries(f"{runs}?per_page=100&status=waiting", "workflow_runs")
    except CannotTell as error:  # 404: no workflows here
        return found, "" if "HTTP 404" in str(error) else f"no approvals from {name}: {error}"
    try:
        for run in waiting:
            gates = entries(f"{runs}/{run['id']}/pending_deployments")
            mine = [gate["environment"]["name"] for gate in gates if gate["current_user_can_approve"]]
            if mine:
                found.append(f"  {run['html_url']}  {run['name']}\n      {listed(mine)}, for {ago(run['updated_at'], now)}")
        if repo["viewerPermission"] in WRITE:
            # A run that nobody allowed to start stays in this list for 30 days, even if its pull request has moved on,
            # so only the current commits count.
            held = {run["head_sha"]: run["created_at"] for run in entries(f"{runs}?per_page=100&status=action_required", "workflow_runs")}
            prs = entries(f"repos/{name}/pulls?per_page=100") if held else []
            if stopped := [pr for pr in prs if pr["head"]["sha"] in held and not pr["draft"]]:
                longest = ago(min(held[pr["head"]["sha"]] for pr in stopped), now)
                found.append(
                    f"  https://github.com/{name}/pulls  Pull requests whose checks may not start yet: {len(stopped)}\n"
                    f"      {', '.join('#%s' % pr['number'] for pr in stopped)}, for up to {longest}"
                )
    except CannotTell as error:
        return found, f"not all approvals from {name}: {error}"
    return found, ""


def ago(when: str | None, now: datetime) -> str:
    if not when:
        return "an unknown time"
    minutes = max(int((now - datetime.fromisoformat(when.replace("Z", "+00:00"))).total_seconds() // 60), 0)
    if minutes < 100:
        return f"{minutes} min"
    if minutes < 60 * 10:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{round(minutes / 60)} h" if minutes < 60 * 36 else f"{round(minutes / 60 / 24)} days"


def checks(commit: dict) -> list[tuple[str, str, str | None]]:
    """Name, state and time of each check on the last commit.

    GitHub also lists the checks of a run that a later run of the same workflow has replaced. None of them counts, not
    even one with a name that the later run does not have: a run that was cancelled early leaves some.
    """
    nodes = ((commit["statusCheckRollup"] or {}).get("contexts") or {}).get("nodes", [])
    # One without a time has not started yet, so it is the newest.
    nodes = sorted(nodes, key=lambda node: node.get("startedAt") or node.get("createdAt") or "9")
    runs: dict[str, object] = {}  # in the order in which they began, each with what it is a run of
    for suite in (node["checkSuite"] for node in nodes if "context" not in node):
        run = suite["workflowRun"]
        runs.setdefault(suite["id"], (run["workflow"]["id"], run["event"]) if run else suite["id"])
    latest = {of: suite for suite, of in runs.items()}
    found = []
    for node in nodes:
        if "context" in node:
            state = "IN_PROGRESS" if node["state"] in ("PENDING", "EXPECTED") else node["state"]
            found.append((node["context"], state, node["createdAt"]))
        elif node["checkSuite"]["id"] in latest.values():
            time = node["completedAt"] if node["conclusion"] else node["startedAt"]
            found.append((node["name"], node["conclusion"] or node["status"], time))
    return found


def listed(names: list[str]) -> str:
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def look(pr: dict, now: datetime) -> tuple[str, str]:
    """The group a pull request belongs to, and what it waits for."""
    commit = pr["commits"]["nodes"][0]["commit"]
    all_checks = checks(commit)
    said: list[tuple[str, str]] = []

    def those(states: set[str]) -> list[tuple[str, str, str | None]]:
        return [check for check in all_checks if check[1] in states]

    def since(some: list[tuple[str, str, str | None]]) -> str:
        return ago(min((check[2] for check in some if check[2]), default=None), now)

    if pr["mergeable"] == "CONFLICTING":
        said.append((REPAIR, f"conflicts with {pr['baseRefName']}"))
    optional = " (not required)" if pr["mergeStateStatus"] == "UNSTABLE" else ""
    if failed := those({state for _, state, _ in all_checks} - FINE - APPROVAL - QUEUED - RUNNING):
        said.append((REPAIR, f"failed{optional}: {listed([check[0] for check in failed])}"))
    for review in pr["latestOpinionatedReviews"]["nodes"]:
        if review["state"] == "CHANGES_REQUESTED":
            who = (review["author"] or {}).get("login", "a deleted account")
            text = f"{who} asked for changes {ago(review['submittedAt'], now)} ago"
            earlier = review["submittedAt"] < commit["committedDate"]
            said.append((PERSON, f"{text}, before the last commit") if earlier else (REPAIR, text))
    if pr["reviewDecision"] == "REVIEW_REQUIRED":
        said.append((PERSON, "needs an approving review"))
    if gates := those(APPROVAL):
        said.append((PERSON, f"approval needed for {since(gates)}: {listed([check[0] for check in gates])}"))
    on_its_way = MOVING if pr["autoMergeRequest"] or pr["mergeQueueEntry"] else CHECKS
    if queued := those(QUEUED):
        said.append((on_its_way, f"queued for {since(queued)}{optional}: {listed([check[0] for check in queued])}"))
    if running := those(RUNNING):
        said.append((on_its_way, f"running for {since(running)}{optional}: {listed([check[0] for check in running])}"))
    if pr["mergeQueueEntry"]:
        said.append((MOVING, f"place {pr['mergeQueueEntry']['position']} in the merge queue"))
    if pr["mergeStateStatus"] == "BEHIND":
        said.append((REPAIR, f"behind {pr['baseRefName']}"))
    unseen = (((commit["statusCheckRollup"] or {}).get("contexts") or {}).get("totalCount") or 0) - SHOWN
    if unseen > 0:
        said.append((UNKNOWN, f"{unseen} more checks that this script did not see"))
    if not said and pr["mergeStateStatus"] == "BLOCKED":
        said.append(
            (PERSON, "a rule of the repository blocks it, and no check or review says why")
            if all_checks
            else (CHECKS, "no check has started")
        )
    if pr["autoMergeRequest"]:  # only now, since it does not explain what blocks a pull request
        said.append((MOVING, "auto-merge is on"))
    if not said and pr["mergeable"] == "UNKNOWN":
        said.append((UNKNOWN, "ask again in a minute"))
    if not said:
        done = [check[2] for check in all_checks if check[2]]
        reviews = [review["submittedAt"] for review in pr["latestOpinionatedReviews"]["nodes"]]
        said.append((READY, f"green for {ago(max(done + reviews), now)}" if done else "has no checks"))

    group = min((group for group, _ in said), key=GROUPS.index)
    if pr["isDraft"]:
        group = DRAFT
    elif pr["repository"]["viewerPermission"] not in WRITE and group != REPAIR:
        group = OTHERS
    return group, "; ".join([*(text for _, text in said), f"last commit {ago(commit['committedDate'], now)} ago"])


def repository(text: str) -> str:
    if text.count("/") != 1 or not all(text.split("/")):
        raise argparse.ArgumentTypeError(f"{text!r} is not OWNER/NAME")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", action="append", default=[], type=repository, metavar="OWNER/NAME")
    parser.add_argument("--merged", type=float, default=0, metavar="HOURS")
    options = parser.parse_args()
    now = datetime.now(timezone.utc)
    try:
        data, errors = ask(options.repo, options.merged, now)
    except CannotTell as error:
        print(error, file=sys.stderr)
        return 1

    groups: dict[str, list[str]] = {}
    for pr in data["open"]["nodes"]:
        group, text = look(pr, now)
        groups.setdefault(group, []).append(f"  {pr['url']}  {pr['title']}\n      {text}")
    for pr in data["review"]["nodes"]:
        who = (pr["author"] or {}).get("login", "a deleted account")
        text = f"  {pr['url']}  {pr['title']}\n      by {who}, opened {ago(pr['createdAt'], now)} ago"
        groups.setdefault(REVIEW, []).append(text)
    repos = [data[f"repo{n}"] for n in range(len(options.repo)) if data.get(f"repo{n}")] if options.repo else [
        repo for repo in data["viewer"]["repositories"]["nodes"] if repo["viewerPermission"] in WRITE
    ]
    with ThreadPoolExecutor(20) as pool:
        for lines, problem in pool.map(lambda repo: approvals(repo, now), repos):
            if lines:
                groups.setdefault(APPROVE, []).extend(lines)
            if problem:
                errors.append(problem)

    for group in GROUPS:
        if group in groups:
            print(group, *groups[group], sep="\n", end="\n\n")
    if not groups and not errors:
        print("No open pull requests, and nothing waits for you.\n")
    if options.merged:
        merged: dict[str, list[str]] = {}
        for pr in data["merged"]["nodes"]:
            line = f"  {pr['url']}  {pr['title']} ({ago(pr['mergedAt'], now)} ago)"
            merged.setdefault(pr["repository"]["nameWithOwner"], []).append(line)
        print(f"Landed in the last {options.merged:g} h: {data['merged']['issueCount']}")
        for repo, lines in sorted(merged.items(), key=lambda item: -len(item[1])):
            print(f"{repo}: {len(lines)}", *lines, sep="\n")
    for part in ("open", "review", "merged") if options.merged else ("open", "review"):
        if data[part]["issueCount"] > SHOWN:
            errors.append(f"only {SHOWN} of {data[part]['issueCount']} pull requests ({part}) are shown")
    for error in errors:
        print(f"Not complete: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
