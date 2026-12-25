#!/usr/bin/env python3
"""Fetch a structured, read-only snapshot of open PRs for a GitHub repository.

Usage:
    python3 fetch_queue.py                     # uses current git repo via gh
    python3 fetch_queue.py owner/repo          # explicit repo
    python3 fetch_queue.py https://github.com/owner/repo
    python3 fetch_queue.py owner/repo --limit 100

Outputs JSON to stdout containing:
  - viewer: authenticated GitHub login
  - repository: default branch, merge queue, allowed merge methods,
    and presence of repo-local pr-triage skill/policy files on HEAD
  - pullRequests: open PRs with author trust, bot detection, merge state,
    the checks that count, linked closing issues, merged PRs that mention it,
    changed files, and any pending action_required workflow runs
  - pullRequests[].viewerReview: null without a review by the viewer, else the
    latest one, and what happened `since` the viewer's last word: "commits",
    "replies" (from the people in repliesBy) or "nothing"

Exits with 1 if GitHub did not answer everything.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from typing import Any

TEAM_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}

KNOWN_BOT_LOGINS = {
    "dependabot",
    "dependabot[bot]",
    "app/dependabot",
    "renovate",
    "renovate[bot]",
    "app/renovate",
    "release-please",
    "release-please[bot]",
    "github-actions",
    "github-actions[bot]",
    "pre-commit-ci",
    "pre-commit-ci[bot]",
    "codecov",
    "codecov[bot]",
}

SENSITIVE_PATH_PATTERNS = [
    re.compile(r"^\.github/(workflows|actions)/"),
    re.compile(r"(^|/)(Dockerfile|Makefile|justfile|Justfile|build\.rs|setup\.py)$"),
    re.compile(r"(^|/)(package\.json|package-lock\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?)$"),
    re.compile(r"(^|/)(Cargo\.toml|Cargo\.lock|go\.mod|go\.sum|pyproject\.toml|poetry\.lock|uv\.lock)$"),
    re.compile(r"(^|/)(Gemfile(\.lock)?|Podfile(\.lock)?|pubspec\.(yaml|lock)|Package\.(swift|resolved))$"),
    re.compile(r"\.(gradle|gradle\.kts|pbxproj|xcconfig|xcscheme|xctestplan)$|(^|/)gradle(\.properties$|/)"),
    re.compile(r"(^|/)(AGENTS|CLAUDE)\.md$|(^|/)\.(agents|claude|codex|cursor)/"),
]

REPO_QUERY = """
query($owner: String!, $repo: String!) {
  viewer {
    login
  }
  repository(owner: $owner, name: $repo) {
    nameWithOwner
    url
    isPrivate
    defaultBranchRef {
      name
    }
    squashMergeAllowed
    mergeCommitAllowed
    rebaseMergeAllowed
    deleteBranchOnMerge
    agentsSkill: object(expression: "HEAD:.agents/skills/pr-triage/SKILL.md") {
      ... on Blob { oid }
    }
    claudeSkill: object(expression: "HEAD:.claude/skills/pr-triage/SKILL.md") {
      ... on Blob { oid }
    }
    policyFile: object(expression: "HEAD:.agents/pr-triage.md") {
      ... on Blob { oid }
    }
    agentsMd: object(expression: "HEAD:AGENTS.md") {
      ... on Blob { oid }
    }
    claudeMd: object(expression: "HEAD:CLAUDE.md") {
      ... on Blob { oid }
    }
    contributingMd: object(expression: "HEAD:CONTRIBUTING.md") {
      ... on Blob { oid }
    }
    workflows: object(expression: "HEAD:.github/workflows") {
      ... on Tree { oid }
    }
  }
}
"""

MERGE_QUEUE_QUERY = """
query($owner: String!, $repo: String!, $branch: String!) {
  repository(owner: $owner, name: $repo) {
    mergeQueue(branch: $branch) {
      id
    }
  }
}
"""

PRS_QUERY = """
query($owner: String!, $repo: String!, $viewer: String!, $first: Int!, $after: String) {
  repository(owner: $owner, name: $repo) {
    pullRequests(
      states: OPEN
      first: $first
      after: $after
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        id
        number
        title
        url
        isDraft
        createdAt
        updatedAt
        author {
          __typename
          login
        }
        authorAssociation
        isCrossRepository
        baseRefName
        headRefName
        headRefOid
        mergeable
        mergeStateStatus
        reviewDecision
        additions
        deletions
        changedFiles
        labels(first: 20) {
          nodes {
            name
          }
        }
        closingIssuesReferences(first: 10) {
          nodes {
            number
            title
            url
            state
            repository {
              nameWithOwner
            }
          }
        }
        timelineItems(last: 50, itemTypes: CROSS_REFERENCED_EVENT) {
          nodes {
            ... on CrossReferencedEvent {
              source {
                ... on PullRequest {
                  title
                  url
                  state
                }
              }
            }
          }
        }
        files(first: 100) {
          nodes {
            path
            additions
            deletions
          }
        }
        lastEditedAt
        editor {
          __typename
          login
        }
        viewerReviews: reviews(last: 20, author: $viewer) {
          nodes {
            state
            submittedAt
            bodyText
            commit {
              oid
            }
          }
        }
        reviews(last: 50) {
          nodes {
            author {
              __typename
              login
            }
            submittedAt
          }
        }
        comments(last: 50) {
          nodes {
            author {
              __typename
              login
            }
            createdAt
          }
        }
        commits(last: 1) {
          nodes {
            commit {
              oid
              statusCheckRollup {
                state
                contexts(first: 100) {
                  totalCount
                  nodes {
                    __typename
                    ... on CheckRun {
                      name
                      status
                      conclusion
                      startedAt
                      detailsUrl
                      checkSuite {
                        id
                        app {
                          id
                        }
                        workflowRun {
                          event
                          workflow {
                            id
                          }
                        }
                      }
                    }
                    ... on StatusContext {
                      context
                      state
                      targetUrl
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def run_gh(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"gh exited with {proc.returncode}"
        raise RuntimeError(err)
    return proc


def gh_graphql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
    cmd = ["api", "graphql", "-f", f"query={query}"]
    for key, val in variables.items():
        if val is None:
            continue
        if isinstance(val, (int, bool)):
            cmd.extend(["-F", f"{key}={json.dumps(val)}"])
        else:
            cmd.extend(["-f", f"{key}={val}"])
    proc = run_gh(cmd)
    payload = json.loads(proc.stdout)
    if payload.get("errors"):
        messages = "; ".join(e.get("message", str(e)) for e in payload["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")
    return payload["data"]


def parse_repo_arg(raw: str | None) -> tuple[str, str]:
    if not raw:
        proc = run_gh(["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
        name_with_owner = proc.stdout.strip()
        if "/" not in name_with_owner:
            raise RuntimeError("Could not determine repository from current directory.")
        owner, repo = name_with_owner.split("/", 1)
        return owner, repo

    cleaned = raw.strip().rstrip("/")
    match = re.match(
        r"^(?:https?://github\.com/|git@github\.com:)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?$",
        cleaned,
    )
    if not match:
        raise RuntimeError(f"Unrecognized repository reference: {raw!r}. Expected owner/repo or GitHub URL.")
    return match.group(1), match.group(2)


def is_bot_author(author: dict[str, Any] | None) -> bool:
    if not author:
        return False
    typename = author.get("__typename") or ""
    login = (author.get("login") or "").lower()
    return typename == "Bot" or login.endswith("[bot]") or login in KNOWN_BOT_LOGINS


def workflow_run(check: dict[str, Any]) -> dict[str, Any] | None:
    """The workflow run that a check belongs to, or nothing for a check of another app."""
    return (check.get("checkSuite") or {}).get("workflowRun")


def latest_checks(contexts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leave out the checks of a run that a later run of the same workflow has replaced.

    GitHub lists both. Comparing the names of the checks is not enough: a run that was cancelled early
    leaves names such as "Build (${{ matrix.target }})", which no later run has.
    """

    def source(check: dict[str, Any]) -> tuple[Any, ...]:
        run = workflow_run(check)
        if run:
            return run["workflow"]["id"], run["event"]
        return (check["checkSuite"]["app"] or {}).get("id"), check["name"]

    def suite(check: dict[str, Any]) -> str:
        return check["checkSuite"]["id"]

    def started(check: dict[str, Any]) -> str:
        return check.get("startedAt") or "9"  # Not started yet, so later than all others.

    runs = [ctx for ctx in contexts if ctx.get("__typename") == "CheckRun"]
    began = {suite(run): started(run) for run in sorted(runs, key=started, reverse=True)}
    latest = {source(run): suite(run) for run in sorted(runs, key=lambda run: began[suite(run)])}
    return [ctx for ctx in contexts if ctx.get("__typename") != "CheckRun" or latest[source(ctx)] == suite(ctx)]


def summarize_checks(
    commit_node: dict[str, Any] | None, action_required_runs: list[dict[str, Any]], has_workflows: bool
) -> dict[str, Any]:
    rollup = (commit_node or {}).get("statusCheckRollup") or {}
    rollup_state = rollup.get("state")
    all_contexts = [ctx for ctx in ((rollup.get("contexts") or {}).get("nodes")) or [] if ctx]
    unseen = ((rollup.get("contexts") or {}).get("totalCount") or 0) - len(all_contexts)
    contexts = latest_checks(all_contexts)

    failing: list[dict[str, Any]] = []
    pending: list[str] = []
    passed = 0
    action_req_checks: list[dict[str, Any]] = []

    for ctx in contexts:
        typename = ctx.get("__typename")
        if typename == "CheckRun":
            name = ctx.get("name") or ""
            status = (ctx.get("status") or "").upper()
            conclusion = (ctx.get("conclusion") or "").upper()
            url = ctx.get("detailsUrl")
            if conclusion == "ACTION_REQUIRED":
                action_req_checks.append({"name": name, "url": url})
            elif status in {"QUEUED", "IN_PROGRESS", "WAITING", "PENDING", "REQUESTED"} or not conclusion:
                pending.append(name)
            elif conclusion in {"SUCCESS", "NEUTRAL", "SKIPPED"}:
                passed += 1
            else:
                failing.append({"name": name, "conclusion": conclusion, "url": url})
        elif typename == "StatusContext":
            name = ctx.get("context") or ""
            state = (ctx.get("state") or "").upper()
            url = ctx.get("targetUrl")
            if state == "SUCCESS":
                passed += 1
            elif state in {"PENDING", "EXPECTED"}:
                pending.append(name)
            else:
                failing.append({"name": name, "conclusion": state, "url": url})

    if action_required_runs or action_req_checks:
        summary_state = "ACTION_REQUIRED"
    elif failing:
        summary_state = "FAILING"
    elif pending:
        summary_state = "PENDING"
    elif unseen > 0 and rollup_state != "SUCCESS":
        summary_state = "PENDING" if rollup_state in {"PENDING", "EXPECTED"} else "FAILING"
    elif not passed or (has_workflows and not any(workflow_run(ctx) for ctx in contexts)):
        summary_state = "NONE"  # A review bot's check says nothing about the build and the tests.
    else:
        summary_state = "GREEN"

    return {
        "state": summary_state,
        "rollupState": rollup_state,
        "passedCount": passed,
        "pendingCount": len(pending),
        "pending": pending[:10],
        "failing": failing,
        "unseenCount": max(unseen, 0),
        "actionRequiredRuns": action_required_runs,
    }


def fetch_action_required_runs(owner: str, repo: str) -> dict[str, list[dict[str, Any]]]:
    """Find workflow runs waiting for fork approval, keyed by head_sha. GitHub keeps them for 30 days."""
    url = f"repos/{owner}/{repo}/actions/runs?status=action_required&per_page=100"
    proc = run_gh(["api", "--paginate", url, "--jq", ".workflow_runs[]"], check=False)
    if proc.returncode != 0:
        if "HTTP 404" in proc.stderr:  # No workflows here.
            return {}
        raise RuntimeError(f"cannot tell which runs wait for approval: {proc.stderr.strip()}")
    runs_by_sha: dict[str, list[dict[str, Any]]] = {}
    for run in map(json.loads, proc.stdout.splitlines()):
        runs_by_sha.setdefault(run["head_sha"], []).append(
            {
                "id": run["id"],
                "name": run["name"],
                "path": run["path"],
                "event": run["event"],
                "htmlUrl": run["html_url"],
                "createdAt": run["created_at"],
            }
        )
    return runs_by_sha


def settle_mergeable(owner: str, repo: str, prs: list[dict[str, Any]]) -> None:
    """Ask again where conflicts are UNKNOWN: GitHub only starts to look for them when somebody asks."""
    for wait in (1, 2, 4):
        unknown = [pr for pr in prs if pr["mergeable"] == "UNKNOWN"]
        if not unknown:
            return
        time.sleep(wait)
        fields = " ".join(
            f"pr{pr['number']}: pullRequest(number: {pr['number']}) {{ mergeable mergeStateStatus }}" for pr in unknown
        )
        query = f"query($owner: String!, $repo: String!) {{ repository(owner: $owner, name: $repo) {{ {fields} }} }}"
        answer = gh_graphql(query, {"owner": owner, "repo": repo})["repository"]
        for pr in unknown:
            pr.update(answer[f"pr{pr['number']}"])


def summarize_viewer_review(pr: dict[str, Any], viewer_login: str) -> dict[str, Any] | None:
    """The viewer's latest review, and what others did after the last thing the viewer said."""
    # An answer in a review thread is a review too, for GitHub: a comment without a text of its own.
    mine = [
        r
        for r in pr["viewerReviews"]["nodes"]
        if r["state"] != "PENDING" and (r["state"] != "COMMENTED" or r["bodyText"])
    ]
    if not mine:
        return None
    said = [(r["submittedAt"], r["author"]) for r in pr["reviews"]["nodes"] if r["submittedAt"]]
    said += [(c["createdAt"], c["author"]) for c in pr["comments"]["nodes"]]
    if pr["lastEditedAt"]:
        said.append((pr["lastEditedAt"], pr["editor"]))
    people = [(when, (author or {}).get("login") or "ghost") for when, author in said if not is_bot_author(author)]
    last_word = max([mine[-1]["submittedAt"], *(when for when, who in people if who == viewer_login)])
    replies_by = sorted({who for when, who in people if when > last_word})
    commit_oid = (mine[-1].get("commit") or {}).get("oid")
    return {
        "state": mine[-1]["state"],
        "commitOid": commit_oid,
        "submittedAt": mine[-1]["submittedAt"],
        "since": "commits" if commit_oid != pr["headRefOid"] else "replies" if replies_by else "nothing",
        "repliesBy": replies_by,
    }


def detect_sensitive_paths(paths: list[str]) -> list[str]:
    hits: list[str] = []
    for path in paths:
        if any(pat.search(path) for pat in SENSITIVE_PATH_PATTERNS):
            hits.append(path)
    return hits


def fetch(repo_arg: str | None, limit: int) -> dict[str, Any]:
    owner, repo = parse_repo_arg(repo_arg)
    repo_data = gh_graphql(REPO_QUERY, {"owner": owner, "repo": repo})
    viewer_login = (repo_data.get("viewer") or {}).get("login") or ""
    repo_info = repo_data.get("repository")
    if not repo_info:
        raise RuntimeError(f"repository {owner}/{repo} not found or inaccessible")

    default_branch = ((repo_info.get("defaultBranchRef") or {}).get("name")) or "main"

    has_merge_queue = False
    try:
        mq_data = gh_graphql(
            MERGE_QUEUE_QUERY, {"owner": owner, "repo": repo, "branch": default_branch}
        )
        has_merge_queue = bool(((mq_data.get("repository") or {}).get("mergeQueue") or {}).get("id"))
    except RuntimeError:
        has_merge_queue = False

    raw_prs: list[dict[str, Any]] = []
    total_open = 0
    cursor: str | None = None
    remaining = max(1, limit)

    while remaining > 0:
        batch_size = min(50, remaining)
        page = gh_graphql(
            PRS_QUERY,
            {"owner": owner, "repo": repo, "viewer": viewer_login, "first": batch_size, "after": cursor},
        )
        pr_conn = (page.get("repository") or {}).get("pullRequests") or {}
        total_open = pr_conn.get("totalCount", 0)
        nodes = pr_conn.get("nodes") or []
        raw_prs.extend(n for n in nodes if n)
        remaining -= len(nodes)
        page_info = pr_conn.get("pageInfo") or {}
        if not page_info.get("hasNextPage") or not nodes:
            break
        cursor = page_info.get("endCursor")

    settle_mergeable(owner, repo, raw_prs)
    from_forks = any(pr["isCrossRepository"] for pr in raw_prs)
    action_req_by_sha = fetch_action_required_runs(owner, repo) if from_forks else {}

    formatted_prs: list[dict[str, Any]] = []
    for pr in raw_prs:
        author = pr.get("author") or {}
        author_login = author.get("login") or "ghost"
        bot = is_bot_author(author)
        assoc = pr.get("authorAssociation") or "NONE"
        is_own = author_login.lower() == viewer_login.lower()
        is_team = (not bot) and (not is_own) and (assoc in TEAM_ASSOCIATIONS)
        head_oid = pr.get("headRefOid") or ""

        commits = ((pr.get("commits") or {}).get("nodes")) or []
        head_commit = commits[-1].get("commit") if commits else None
        ci = summarize_checks(head_commit, action_req_by_sha.get(head_oid, []), bool(repo_info["workflows"]))

        files = ((pr.get("files") or {}).get("nodes")) or []
        file_paths = [f["path"] for f in files if f and f.get("path")]

        closing_issues = [
            {
                "number": iss["number"],
                "title": iss["title"],
                "url": iss["url"],
                "state": iss["state"],
                "repo": (iss.get("repository") or {}).get("nameWithOwner"),
            }
            for iss in (((pr.get("closingIssuesReferences") or {}).get("nodes")) or [])
            if iss
        ]

        mentions = [event["source"] for event in pr["timelineItems"]["nodes"] if event]
        mentioned_by_merged = {m["url"]: m["title"] for m in mentions if m.get("state") == "MERGED"}

        formatted_prs.append(
            {
                "id": pr["id"],
                "number": pr["number"],
                "title": pr["title"],
                "url": pr["url"],
                "isDraft": pr["isDraft"],
                "createdAt": pr["createdAt"],
                "updatedAt": pr["updatedAt"],
                "author": {
                    "login": author_login,
                    "isBot": bot,
                    "isOwn": is_own,
                    "isTeam": is_team,
                    "association": assoc,
                },
                "isCrossRepository": pr["isCrossRepository"],
                "baseRefName": pr["baseRefName"],
                "headRefName": pr["headRefName"],
                "headRefOid": head_oid,
                "mergeable": pr["mergeable"],
                "mergeStateStatus": pr["mergeStateStatus"],
                "reviewDecision": pr["reviewDecision"],
                "additions": pr["additions"],
                "deletions": pr["deletions"],
                "changedFiles": pr["changedFiles"],
                "filesTruncated": pr["changedFiles"] > min(len(file_paths), 25),
                "files": file_paths[:25],
                "sensitivePaths": detect_sensitive_paths(file_paths),
                "labels": [l["name"] for l in (((pr.get("labels") or {}).get("nodes")) or []) if l],
                "linkedIssues": closing_issues,
                "mentionedByMerged": [{"url": url, "title": title} for url, title in mentioned_by_merged.items()],
                "ci": ci,
                "viewerReview": summarize_viewer_review(pr, viewer_login),
            }
        )

    allowed_merge_methods = []
    if repo_info.get("squashMergeAllowed"):
        allowed_merge_methods.append("squash")
    if repo_info.get("mergeCommitAllowed"):
        allowed_merge_methods.append("merge")
    if repo_info.get("rebaseMergeAllowed"):
        allowed_merge_methods.append("rebase")

    return {
        "viewer": viewer_login,
        "repository": {
            "nameWithOwner": repo_info["nameWithOwner"],
            "url": repo_info["url"],
            "isPrivate": repo_info["isPrivate"],
            "defaultBranch": default_branch,
            "hasMergeQueue": has_merge_queue,
            "allowedMergeMethods": allowed_merge_methods,
            "deleteBranchOnMerge": repo_info.get("deleteBranchOnMerge", False),
            "repoLocalFiles": {
                "agentsSkillOverride": bool(repo_info.get("agentsSkill")),
                "claudeSkillOverride": bool(repo_info.get("claudeSkill")),
                "policyFile": bool(repo_info.get("policyFile")),
                "agentsMd": bool(repo_info.get("agentsMd")),
                "claudeMd": bool(repo_info.get("claudeMd")),
                "contributingMd": bool(repo_info.get("contributingMd")),
            },
        },
        "totalOpenPullRequests": total_open,
        "fetchedCount": len(formatted_prs),
        "pullRequests": formatted_prs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch open PR triage queue for a GitHub repository.")
    parser.add_argument("repo", nargs="?", help="owner/repo or GitHub repo URL (defaults to current git repo)")
    parser.add_argument("--limit", type=int, default=100, help="Maximum open PRs to fetch (default: 100)")
    args = parser.parse_args()

    try:
        output = fetch(args.repo, args.limit)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
