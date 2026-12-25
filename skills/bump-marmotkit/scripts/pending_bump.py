#!/usr/bin/env python3
"""Say whether a repository's MarmotKit bump needs an agent now.

usage: pending_bump.py [--gate | --done VERSION] [OWNER/REPO]

Compares MDK's newest release candidate with the one the repository pins, and
looks at the pull request that moves the pin. Without OWNER/REPO it takes the
repository it runs in. Exits 0 if there is something for an agent to do, 1 if
there is not, and 2 if it could not find out.

--gate   For a scheduler that starts an agent when this exits 0. It says yes once
         for each candidate, and again if the agent it started has not said --done
         after 12 hours. When the repository's own bump workflow has not looked at
         a new candidate yet, it starts that workflow. When it has not been able
         to ask GitHub for a day, it says yes once, so that an agent finds out why.
--done   Nothing is left for an agent to do for this candidate in the pull request
         that pins it now, if there is one. One that pins it later counts anew.

Works with Python 3.9, which is what a scheduler finds on a Mac.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

HOUR = 3600
AGENT_HAS = 12 * HOUR  # before the schedule starts another one
CHECKS_STALL = 3 * HOUR  # without a check that starts or ends
MERGE_TAKES = HOUR / 4  # after the last check, where the workflow merges too
BLIND = 24 * HOUR  # before an agent has to find out why


class Repo(NamedTuple):
    pin: str  # the file that names the pinned MDK commit
    workflow: str  # what proposes a newer one
    branches: str  # how the names of its branches start
    merges_itself: bool = False  # once every check passes


REPOS = {
    "marmot-protocol/whitenoise-ios": Repo(
        "Packages/MarmotKit/MARMOT_VERSION", "marmotkit-rc-bump.yml", "automation/marmotkit-rc"
    ),
    "marmot-protocol/whitenoise-mac": Repo(
        "Vendored/MarmotKit/MARMOT_VERSION", "marmotkit-rc-bump.yml", "automation/marmotkit-rc"
    ),
    "marmot-protocol/whitenoise-android": Repo(
        "app/src/main/marmotkit/MARMOT_VERSION", "marmotkit-rc-bump.yml", "automation/marmotkit-rc"
    ),
    "marmot-protocol/marmot-agents": Repo(
        "crates/marmot-agent/Cargo.toml", "mdk-rc-bump.yml", "mdk-rc/", merges_itself=True
    ),
}
VERSION = re.compile(r"\d+\.\d+\.\d+-rc\.\d+")
PINNED = re.compile(r'(?:mdk-sha[:=]\s*|mdk\.git"\s*,\s*rev\s*=\s*")([0-9a-f]{40})')
QUERY = """
query($owner: String!, $name: String!, $pin: String!, $branches: String!) {
  viewer { login }
  mdk: repository(owner: "marmot-protocol", name: "mdk") {
    ref(qualifiedName: "refs/heads/rc-meta") { target { ... on Commit {
      history(first: 1, path: "rc/latest.json") { nodes { committedDate } }
      file(path: "rc/latest.json") { object { ... on Blob { text } } }
    } } }
  }
  repository(owner: $owner, name: $name) {
    defaultBranchRef { name target { ... on Commit { file(path: $pin) { object { ... on Blob { text } } } } } }
    refs(refPrefix: "refs/heads/", query: $branches, first: 50) { nodes { name
      associatedPullRequests(states: OPEN, first: 1) { nodes {
        number url isDraft mergeable
        assignees(first: 10) { nodes { login } }
        commits(last: 50) { nodes { commit { message author { name user { login } } } } }
        head: commits(last: 1) { nodes { commit { oid committedDate
          file(path: $pin) { object { ... on Blob { text } } }
          status { contexts { context url: targetUrl state createdAt } }
          checkSuites(last: 30) { nodes { id status conclusion updatedAt
            workflowRun { url event runNumber workflow { id name } }
            checkRuns(first: 100, filterBy: {checkType: LATEST}) { nodes {
              name url conclusion startedAt completedAt
            } }
          } }
        } } }
      } }
    } }
  }
}
"""


class CannotTell(Exception):
    """GitHub did not answer, or not with what this script expects."""


def api(*args: str) -> dict:
    """What `gh api` answers. A scheduler's PATH often lacks the folder that gh is in."""
    folders = [os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin", "/home/linuxbrew/.linuxbrew/bin"]
    gh = shutil.which("gh", path=os.pathsep.join(folders))
    if gh is None:
        raise CannotTell("gh is not installed where this script can find it")
    try:
        done = subprocess.run([gh, "api", *args], capture_output=True, text=True, timeout=18)
    except subprocess.TimeoutExpired:
        raise CannotTell("GitHub did not answer in time") from None
    if done.returncode != 0:
        raise CannotTell(done.stderr.strip() or "gh failed without a message")
    return json.loads(done.stdout or "{}")


class Seen(NamedTuple):
    me: str
    version: str  # MDK's newest candidate
    commit: str
    published: str
    base: str  # the branch the pin moves on
    pin: str  # the text of the pin file there
    proposals: list  # open pull requests that move the pin; one for the newest candidate comes first

    def job(self) -> list:
        """What an agent would be started for: this candidate, in the pull request that pins it, if there is one."""
        pr = self.proposals[0] if self.proposals else None
        return [self.version, pr["number"] if pr and self.commit in pin_in(pr) else None]


def look(name: str) -> Seen:
    """Ask GitHub once for everything, and print the facts an agent starts from."""
    repo = REPOS[name]
    owner, short = name.split("/")
    fields = {"query": QUERY, "owner": owner, "name": short, "pin": repo.pin, "branches": repo.branches}
    data = api("graphql", *(arg for key, value in fields.items() for arg in ("-f", f"{key}={value}")))["data"]
    feed = data["mdk"]["ref"]["target"]
    newest = json.loads(feed["file"]["object"]["text"])
    commit, base = newest["source_sha"], data["repository"]["defaultBranchRef"]
    proposals = [
        pr
        for ref in data["repository"]["refs"]["nodes"]
        if ref["name"].startswith(repo.branches)
        for pr in ref["associatedPullRequests"]["nodes"]
    ]
    proposals.sort(key=lambda pr: (commit in pin_in(pr), pr["number"]), reverse=True)
    seen = Seen(
        me=data["viewer"]["login"],
        version=newest["version"],
        commit=commit,
        published=feed["history"]["nodes"][0]["committedDate"],
        base=base["name"],
        pin=base["target"]["file"]["object"]["text"],
        proposals=proposals,
    )
    print(f"MDK's newest candidate: {seen.version} ({commit[:8]}), published {seen.published}")
    print(f"{name} pins {label(seen.pin)} on {seen.base}")
    pinned = PINNED.search(seen.pin)
    if pinned and commit not in seen.pin:
        print(f"MDK's changes since: https://github.com/marmot-protocol/mdk/compare/{pinned.group(1)}...{commit}")
        print(f"MDK's impact ({newest['impact']}) and notes are about everything since {newest['baseline_tag']}")
    for pr in proposals:
        print(f"Pull request for {label(pin_in(pr))}: {pr['url']}{' (draft)' if pr['isDraft'] else ''}")
    return seen


def pin_in(pr: dict) -> str:
    return pr["head"]["nodes"][0]["commit"]["file"]["object"]["text"]


def label(pin: str) -> str:
    """The candidate a pin file names, or else the start of its commit."""
    version, commit = VERSION.search(pin), PINNED.search(pin)
    return version.group() if version else commit.group(1)[:8] if commit else "something else"


def decide(name: str, seen: Seen, now: float) -> tuple[str, str]:
    """What to do ("act", "wait", or "start" for the bump workflow), and why."""
    repo = REPOS[name]
    if seen.commit in seen.pin:
        return "wait", f"{seen.version} is pinned already"
    pr = seen.proposals[0] if seen.proposals else None
    others = sorted((assignees(pr) | authors_by_hand(pr)) - {seen.me}) if pr else []
    if others:
        return "wait", f"{', '.join(others)} is working on #{pr['number']}"
    if pr and seen.commit in pin_in(pr):
        return on_the_proposal(pr, repo, now)

    runs = api(f"repos/{name}/actions/workflows/{repo.workflow}/runs?per_page=1&created=%3E%3D{seen.published}")
    if not runs["workflow_runs"]:
        command = f"gh workflow run {repo.workflow} --repo {name} --ref {seen.base}"
        return "start", f"the bump workflow has not looked at {seen.version} yet: {command}"
    run = runs["workflow_runs"][0]
    if run["status"] != "completed":
        return "wait", f"the bump workflow is running: {run['html_url']}"
    if run["conclusion"] != "success":
        return "act", f"the bump workflow failed: {run['html_url']}"
    if pr:
        return "act", f"the bump workflow did not move #{pr['number']} to {seen.version}: {run['html_url']}"
    return "wait", f"the bump workflow chose not to propose {seen.version}: {run['html_url']}"


def assignees(pr: dict) -> set[str]:
    return {node["login"] for node in pr["assignees"]["nodes"]}


def authors_by_hand(pr: dict) -> set[str]:
    """Who added commits to the workflow's own. Those carry a trailer, or a bot's name."""
    return {
        (commit["author"]["user"] or {}).get("login") or commit["author"]["name"]
        for commit in (node["commit"] for node in pr["commits"]["nodes"])
        if "MarmotKit-RC-Bump: true" not in commit["message"] and not commit["author"]["name"].endswith("[bot]")
    }


def on_the_proposal(pr: dict, repo: Repo, now: float) -> tuple[str, str]:
    """The pull request moves the pin to the newest candidate: what do its checks say?"""
    commit = pr["head"]["nodes"][0]["commit"]
    checks = checks_on(commit)
    print(f"Checks on {commit['oid'][:8]}: {len(checks)}")
    for check in checks:
        if check.outcome != "passed":
            print(f"  {check.outcome}: {check.name} {check.url}")
    outcomes = {check.outcome for check in checks}
    still_for = now - max([when(commit["committedDate"]), *(check.moved for check in checks)])
    if pr["mergeable"] == "CONFLICTING":
        return "act", f"#{pr['number']} has conflicts"
    if not any(check.of_workflow for check in checks) or "running" in outcomes:
        if still_for < CHECKS_STALL:
            return "wait", "its checks have not finished"
        return "act", "its checks have stalled"
    if "failed" in outcomes:
        return "act", "checks failed"
    if repo.merges_itself and not authors_by_hand(pr) and still_for < MERGE_TAKES:
        return "wait", "every check passed, and the bump workflow is about to merge it"
    return "act", "every check passed"


class Check(NamedTuple):
    name: str
    outcome: str  # "passed", "failed" or "running"
    moved: float  # when it last started or ended
    url: str
    of_workflow: bool  # not of a bot that only reviews


def checks_on(commit: dict) -> list[Check]:
    """The checks on a commit.

    They come from the check suites, because the summary that GitHub shows on a pull
    request (statusCheckRollup) leaves out workflows that were started by hand.
    A workflow that ran again for the same event replaces its earlier run. Runs for
    different events, such as a push and a start by hand, count side by side.
    A run is a check of its own while it goes on, because it does not list the jobs
    that wait for others, and also if it ended without a job. One that is held until
    somebody allows it (ACTION_REQUIRED) is none."""
    checks = [
        Check(one["context"], outcome(one["state"]), when(one["createdAt"]), one["url"] or "", False)
        for one in (commit["status"] or {"contexts": []})["contexts"]
    ]
    suites: dict[object, dict] = {}
    for suite in commit["checkSuites"]["nodes"]:
        run = suite["workflowRun"]
        key = (run["workflow"]["id"], run["event"]) if run else suite["id"]
        if key not in suites or suites[key]["workflowRun"]["runNumber"] < run["runNumber"]:
            suites[key] = suite
    for suite in suites.values():
        run, going_on = suite["workflowRun"], suite["status"] != "COMPLETED"
        if run and (going_on or not suite["checkRuns"]["nodes"]) and suite["conclusion"] != "ACTION_REQUIRED":
            result = outcome(None if going_on else suite["conclusion"])
            checks.append(Check(f"{run['workflow']['name']} ({run['event']})", result, when(suite["updatedAt"]), run["url"], True))
        for one in suite["checkRuns"]["nodes"]:
            name = f"{run['workflow']['name']} / {one['name']} ({run['event']})" if run else one["name"]
            moved = when(one["completedAt"] or one["startedAt"] or suite["updatedAt"])
            checks.append(Check(name, outcome(one["conclusion"]), moved, one["url"], bool(run)))
    return sorted(checks)


def outcome(result: str | None) -> str:
    if result in (None, "PENDING", "EXPECTED"):
        return "running"
    return "passed" if result in ("SUCCESS", "NEUTRAL", "SKIPPED") else "failed"


def when(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def clock(stamp: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))


class Memory:
    """What this machine remembers about one repository's bumps, for the scheduler."""

    def __init__(self, name: str) -> None:
        home = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.path = home / "agent-tools/bump-marmotkit" / f"{name.replace('/', '-')}.json"
        self.looked = self.started = 0.0  # when it last saw an answer, and when it last started an agent
        self.candidate = ""  # what that agent was for
        self.done: list = []  # the job that an agent finished last
        try:
            vars(self).update(json.loads(self.path.read_text()), path=self.path)
        except (OSError, ValueError):
            pass

    def save(self, **changes: object) -> None:
        vars(self).update(changes)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        values = {key: value for key, value in vars(self).items() if key != "path"}
        self.path.write_text(json.dumps(values) + "\n")


def gate(name: str, now: float) -> bool:
    """Whether a scheduler should start an agent now."""
    try:
        seen, todo, why = find_out(name, now)
        if todo == "start":
            workflow = f"repos/{name}/actions/workflows/{REPOS[name].workflow}"
            api("-X", "POST", f"{workflow}/dispatches", "-f", f"ref={seen.base}")
            todo, why = "wait", f"started the bump workflow for {seen.version}"
    except CannotTell as error:
        print(f"Could not find out: {error}")
        memory = Memory(name)
        if now - memory.looked < BLIND:
            return False
        memory.save(looked=now)
        return True
    memory = Memory(name)  # not earlier: an agent may have said --done while GitHub was answering
    memory.save(looked=now)
    if todo == "act" and memory.done == seen.job():
        todo, why = "wait", f"an agent is done with {seen.version}"
    elif todo == "act" and now - memory.started < AGENT_HAS:
        todo, why = "wait", f"an agent has been on {memory.candidate} since {clock(memory.started)}"
    print(f"{todo}: {why}")
    if todo == "act":
        memory.save(candidate=seen.version, started=now)
    return todo == "act"


def find_out(name: str, now: float) -> tuple[Seen, str, str]:
    try:
        seen = look(name)
        return (seen, *decide(name, seen, now))
    except (LookupError, TypeError, ValueError) as error:
        raise CannotTell(f"GitHub's answer is not what this script expects: {error!r}") from error


def this_repository() -> str:
    done = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    found = re.search(r"[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", done.stdout.strip())
    return found.group(1) if found else "this folder"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repository", nargs="?", metavar="OWNER/REPO")
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--done", metavar="VERSION")
    args = parser.parse_args()
    name = args.repository or this_repository()
    if name not in REPOS:
        parser.error(f"{name} is not one of {', '.join(REPOS)}")
    finished = VERSION.search(args.done or "")
    if args.done and not finished:
        parser.error(f"{args.done} is not a release candidate")
    now = time.time()
    if args.gate:
        return 0 if gate(name, now) else 1
    try:
        seen, todo, why = find_out(name, now)
    except CannotTell as error:
        print(f"Could not find out: {error}")
        return 2
    memory = Memory(name)
    if finished:
        memory.save(done=[finished.group(), seen.job()[1]], started=0.0)
        print(f"Noted: an agent is done with {finished.group()}")
        return 0
    if now - memory.started < AGENT_HAS:
        print(f"The schedule started an agent for {memory.candidate} at {clock(memory.started)}")
    print(f"{todo}: {why}")
    return 1 if todo == "wait" else 0


if __name__ == "__main__":
    sys.exit(main())
