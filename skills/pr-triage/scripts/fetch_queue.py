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
    CI rollup, linked closing issues, changed files, viewer's review status
    relative to headRefOid, and any pending action_required workflow runs
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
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
    re.compile(r"(^|/)(Gemfile(\.lock)?|Podfile(\.lock)?|pubspec\.(yaml|lock)|gradle\.kts|build\.gradle)$"),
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
query($owner: String!, $repo: String!, $first: Int!, $after: String) {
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
        files(first: 100) {
          nodes {
            path
            additions
            deletions
          }
        }
        reviews(last: 50) {
          nodes {
            author {
              login
            }
            state
            submittedAt
            commit {
              oid
            }
          }
        }
        commits(last: 1) {
          nodes {
            commit {
              oid
              statusCheckRollup {
                state
                contexts(first: 50) {
                  nodes {
                    __typename
                    ... on CheckRun {
                      name
                      status
                      conclusion
                      detailsUrl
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


def summarize_checks(commit_node: dict[str, Any] | None, action_required_runs: list[dict[str, Any]]) -> dict[str, Any]:
    rollup = (commit_node or {}).get("statusCheckRollup") or {}
    rollup_state = rollup.get("state")
    contexts = ((rollup.get("contexts") or {}).get("nodes")) or []

    failing: list[dict[str, Any]] = []
    cancelled: list[str] = []
    pending: list[str] = []
    passed = 0
    action_req_checks: list[dict[str, Any]] = []

    for ctx in contexts:
        if not ctx:
            continue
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
            elif conclusion == "CANCELLED":
                cancelled.append(name)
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
    elif cancelled and passed == 0:
        summary_state = "FAILING"
    elif passed > 0 or rollup_state == "SUCCESS":
        summary_state = "GREEN"
    elif rollup_state in {"FAILURE", "ERROR"}:
        summary_state = "FAILING"
    elif rollup_state in {"PENDING", "EXPECTED"}:
        summary_state = "PENDING"
    else:
        summary_state = "NONE"

    return {
        "state": summary_state,
        "rollupState": rollup_state,
        "passedCount": passed,
        "pendingCount": len(pending),
        "pending": pending[:10],
        "cancelledCount": len(cancelled),
        "failing": failing if failing else ([{"name": c, "conclusion": "CANCELLED"} for c in cancelled[:5]] if summary_state == "FAILING" else []),
        "actionRequiredRuns": action_required_runs,
    }


def fetch_action_required_runs(
    owner: str, repo: str, pr_shas: set[str], fork_shas_without_checks: set[str]
) -> dict[str, list[dict[str, Any]]]:
    """Find workflow runs waiting for fork approval, keyed by head_sha."""
    runs_by_sha: dict[str, list[dict[str, Any]]] = {}
    seen_run_ids: set[int] = set()

    def collect(endpoint: str) -> None:
        proc = run_gh(["api", endpoint], check=False)
        if proc.returncode != 0:
            return
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return
        for run in data.get("workflow_runs") or []:
            run_id = run.get("id")
            if run_id in seen_run_ids:
                continue
            status = (run.get("status") or "").lower()
            conclusion = (run.get("conclusion") or "").lower()
            head_sha = run.get("head_sha") or ""
            if head_sha not in pr_shas:
                continue
            if status == "action_required" or conclusion == "action_required":
                seen_run_ids.add(run_id)
                runs_by_sha.setdefault(head_sha, []).append(
                    {
                        "id": run_id,
                        "name": run.get("name"),
                        "path": run.get("path"),
                        "event": run.get("event"),
                        "status": run.get("status"),
                        "conclusion": run.get("conclusion"),
                        "htmlUrl": run.get("html_url"),
                        "createdAt": run.get("created_at"),
                    }
                )

    # Fast single call catches recent action_required runs across the repo.
    collect(f"/repos/{owner}/{repo}/actions/runs?status=action_required&per_page=100")

    # Fallback per-SHA lookup for older fork PRs whose runs may have scrolled past 100.
    for sha in sorted(fork_shas_without_checks):
        if sha not in runs_by_sha:
            collect(f"/repos/{owner}/{repo}/actions/runs?head_sha={sha}&per_page=30")

    return runs_by_sha


def summarize_viewer_review(reviews: list[dict[str, Any]], viewer_login: str, head_oid: str) -> dict[str, Any]:
    viewer_lower = viewer_login.lower()
    mine = [
        r
        for r in reviews
        if r
        and r.get("author")
        and (r["author"].get("login") or "").lower() == viewer_lower
        and (r.get("state") or "").upper() != "PENDING"
    ]
    if not mine:
        return {
            "hasReviewed": False,
            "reviewedCurrentHead": False,
            "latestState": None,
            "latestCommitOid": None,
            "latestSubmittedAt": None,
        }
    latest = mine[-1]
    commit_oid = (latest.get("commit") or {}).get("oid")
    return {
        "hasReviewed": True,
        "reviewedCurrentHead": commit_oid == head_oid,
        "latestState": latest.get("state"),
        "latestCommitOid": commit_oid,
        "latestSubmittedAt": latest.get("submittedAt"),
    }


def detect_sensitive_paths(paths: list[str]) -> list[str]:
    hits: list[str] = []
    for path in paths:
        if any(pat.search(path) for pat in SENSITIVE_PATH_PATTERNS):
            hits.append(path)
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch open PR triage queue for a GitHub repository.")
    parser.add_argument("repo", nargs="?", help="owner/repo or GitHub repo URL (defaults to current git repo)")
    parser.add_argument("--limit", type=int, default=100, help="Maximum open PRs to fetch (default: 100)")
    args = parser.parse_args()

    try:
        owner, repo = parse_repo_arg(args.repo)
        repo_data = gh_graphql(REPO_QUERY, {"owner": owner, "repo": repo})
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    viewer_login = (repo_data.get("viewer") or {}).get("login") or ""
    repo_info = repo_data.get("repository")
    if not repo_info:
        print(f"error: repository {owner}/{repo} not found or inaccessible", file=sys.stderr)
        return 1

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
    remaining = max(1, args.limit)

    while remaining > 0:
        batch_size = min(50, remaining)
        page = gh_graphql(
            PRS_QUERY,
            {"owner": owner, "repo": repo, "first": batch_size, "after": cursor},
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

    pr_shas = {pr["headRefOid"] for pr in raw_prs if pr.get("headRefOid")}
    fork_shas_without_checks: set[str] = set()
    for pr in raw_prs:
        if not pr.get("isCrossRepository") or pr.get("isDraft"):
            continue
        commits = ((pr.get("commits") or {}).get("nodes")) or []
        rollup = ((commits[-1].get("commit") if commits else {}) or {}).get("statusCheckRollup")
        contexts = ((rollup or {}).get("contexts") or {}).get("nodes") or []
        if not contexts and pr.get("headRefOid"):
            fork_shas_without_checks.add(pr["headRefOid"])

    action_req_by_sha = fetch_action_required_runs(owner, repo, pr_shas, fork_shas_without_checks)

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
        ci = summarize_checks(head_commit, action_req_by_sha.get(head_oid, []))

        reviews = ((pr.get("reviews") or {}).get("nodes")) or []
        viewer_review = summarize_viewer_review(reviews, viewer_login, head_oid)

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
                "ci": ci,
                "viewerReview": viewer_review,
            }
        )

    allowed_merge_methods = []
    if repo_info.get("squashMergeAllowed"):
        allowed_merge_methods.append("squash")
    if repo_info.get("mergeCommitAllowed"):
        allowed_merge_methods.append("merge")
    if repo_info.get("rebaseMergeAllowed"):
        allowed_merge_methods.append("rebase")

    output = {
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

    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
