#!/usr/bin/env python3
"""Show what is on staging, in production and public for the White Noise apps, and what waits.

usage: release_state.py [ios | mac | android]...
       release_state.py --wait <link to a workflow run> [--past <environment>] [--every <seconds>]

Only reads. Without a name it shows the app whose repository it runs in, or else all three.
Exits 1 if it could not find out everything.

--wait ends when the run has finished, needs an approval, or is held up by another run. --past names
the approval that was just given or asked for: then it waits for what comes after that one. Exits 1
if the run has failed.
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
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple


class App(NamedTuple):
    repo: str
    pin: str  # the file that names the pinned MarmotKit
    version: str  # the file with the version and the build number
    staging: str  # the workflow that makes staging builds
    production: str  # the workflow that makes production builds
    publish: tuple[str, ...]  # the workflows that make one public
    channel: str  # where users get the app, a page that names the version there, and how
    page: str
    names: str


APPS = {
    "ios": App(
        repo="marmot-protocol/whitenoise-ios",
        pin="Packages/MarmotKit/MARMOT_VERSION",
        version="whitenoise-ios.xcodeproj/project.pbxproj",
        staging="ios-staging-nightly.yml",
        production="ios-production-release.yml",
        publish=("ios-appstore-publish.yml",),
        channel="App Store",
        page="https://itunes.apple.com/lookup?bundleId=dev.ipf.whitenoise.ios",
        names=r'"version":\s*"(?P<version>[^"]+)"',
    ),
    "mac": App(
        repo="marmot-protocol/whitenoise-mac",
        pin="Vendored/MarmotKit/MARMOT_VERSION",
        version="whitenoise-mac.xcodeproj/project.pbxproj",
        staging="mac-staging-nightly.yml",
        production="mac-production-release.yml",
        publish=("mac-dmg-release.yml",),
        channel="update feed",
        page="https://marmot-protocol.github.io/whitenoise-mac/appcast.xml",
        names=r"<sparkle:version>(?P<build>\d+)</sparkle:version>\s*"
        r"<sparkle:shortVersionString>(?P<version>[^<]+)<",
    ),
    "android": App(
        repo="marmot-protocol/whitenoise-android",
        pin="app/src/main/marmotkit/MARMOT_VERSION",
        version="app/build.gradle.kts",
        staging="android-staging-apk.yml",
        production="android-production-release.yml",
        publish=("android-github-release.yml", "android-zapstore-publish.yml"),
        channel="Google Play",
        page="https://play.google.com/store/apps/details?id=dev.ipf.whitenoise.android&hl=en",
        names=r'\[\[\["(?P<version>20\d\d\.[\d.]+)"',
    ),
}
RUNS = 10  # how many staging runs to look through
UPLOAD = "Archive, verify, and upload Staging TestFlight"  # the step on iOS and Mac that makes the build
APK = re.compile(r"apk-size-staging-\d+-([0-9a-f]{40})")  # the artifact on Android that names the commit
MARMOTKIT = re.compile(r"marmotkit-v(\d+\.\d+\.\d+(?:-rc\.\d+)?)")
SOURCE = re.compile(r"mdk-sha[:=]\s*([0-9a-f]{40})")
VERSIONS = (  # each finds pairs of a build number and a version
    re.compile(r"CURRENT_PROJECT_VERSION = (\d+);[^}]*?MARKETING_VERSION = ([\d.]+);"),
    re.compile(r'versionCode = (\d+)\s+versionName = "([\d.]+)"'),
)
QUERY = """
query($owner: String!, $name: String!, $pin: String!, $version: String!) {
  repository(owner: $owner, name: $name) {
    develop: ref(qualifiedName: "refs/heads/develop") {
      target { ...pinned ... on Commit { statusCheckRollup { state } } }
      compare(headRef: "master") { aheadBy }
    }
    master: ref(qualifiedName: "refs/heads/master") {
      target { ...pinned ... on Commit { app: file(path: $version) { object { ... on Blob { text } } } } }
    }
    pullRequests(states: OPEN, baseRefName: "master", first: 10) { nodes { url title } }
    latestRelease { tagName }
  }
  mdk: repository(owner: "marmot-protocol", name: "mdk") {
    latestRelease { tagName tagCommit { parents(first: 1) { nodes { oid } } } }
    ref(qualifiedName: "refs/heads/rc-meta") { target { ... on Commit {
      file(path: "rc/latest.json") { object { ... on Blob { text } } }
    } } }
  }
}
fragment pinned on Commit { oid pin: file(path: $pin) { object { ... on Blob { text } } } }
"""


class CannotTell(Exception):
    """Somebody did not answer."""


def output(command: str, *args: str) -> str:
    folders = [os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin", "/home/linuxbrew/.linuxbrew/bin"]
    path = shutil.which(command, path=os.pathsep.join(folders))
    if path is None:
        raise CannotTell(f"{command} is not installed where this script can find it")
    try:
        done = subprocess.run([path, *args], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise CannotTell(f"{command} did not get an answer in time") from None
    if done.returncode != 0:
        raise CannotTell(done.stderr.strip() or f"{command} failed without a message")
    return done.stdout


def api(*args: str) -> dict:
    answer = output("gh", "api", *args)
    try:
        return json.loads(answer)
    except ValueError:
        raise CannotTell("GitHub's answer was cut off or is not JSON") from None


def runs(app: App, workflow: str, filters: str) -> list[dict]:
    return api(f"repos/{app.repo}/actions/workflows/{workflow}/runs?{filters}")["workflow_runs"]


def told(run: dict) -> str:
    """How a run went, on which commit, and where to look."""
    where = f"for {run['head_branch']} at {run['head_sha'][:8]}"
    return f"{run['conclusion'] or run['status']}, {where}, {run['updated_at']}, {run['html_url']}"


def jobs(repo: str, run: dict) -> list[dict]:
    return api(f"repos/{repo}/actions/runs/{run['id']}/jobs")["jobs"]


def approvals(repo: str, run: dict) -> list[str]:
    """The environments that a run needs an approval for."""
    if run["status"] != "waiting":
        return []
    return [gate["environment"]["name"] for gate in api(f"repos/{repo}/actions/runs/{run['id']}/pending_deployments")]


def show(app: App) -> list[str]:
    """Everything about one app, as lines to print."""
    owner, name = app.repo.split("/")
    fields = {"query": QUERY, "owner": owner, "name": name, "pin": app.pin, "version": app.version}
    data = api("graphql", *(arg for key, value in fields.items() for arg in ("-f", f"{key}={value}")))["data"]
    repo, mdk = data["repository"], data["mdk"]
    develop, master = repo["develop"]["target"], repo["master"]["target"]
    checks = (develop["statusCheckRollup"] or {"state": "none"})["state"].lower()
    missing = repo["develop"]["compare"]["aheadBy"]
    lines = [
        f"develop     {develop['oid'][:8]} with {marmotkit(develop['pin']['object']['text'], mdk)}; checks: {checks}",
        *staging(app, develop["oid"], mdk),
        f"master      {master['oid'][:8]} is {version(master['app']['object']['text'])}"
        f" with {marmotkit(master['pin']['object']['text'], mdk)}",
        *([f"            {missing} of its commits are not in develop"] if missing else []),
        *production(app, master["oid"]),
        *public(app, repo["latestRelease"]),
        *(f"open        {pr['title']}: {pr['url']}" for pr in repo["pullRequests"]["nodes"]),
    ]
    for run in api(f"repos/{app.repo}/actions/runs?status=waiting&per_page=20")["workflow_runs"]:
        lines.append(f"waiting     {run['name']}: {told(run)}")
        lines.append(f"            needs approval for {', '.join(approvals(app.repo, run))}")
    return lines


def marmotkit(pin: str, mdk: dict) -> str:
    """Which MarmotKit is pinned, and what MDK has made of it since."""
    label, commit = MARMOTKIT.search(pin).group(1), SOURCE.search(pin).group(1)
    if "-rc." not in label:
        return f"MarmotKit {label}"
    stable, newest = mdk["latestRelease"], json.loads(mdk["ref"]["target"]["file"]["object"]["text"])
    if commit in (parent["oid"] for parent in stable["tagCommit"]["parents"]["nodes"]):
        return f"MarmotKit {label} (became the stable {stable['tagName']})"
    candidate = "the newest" if commit == newest["source_sha"] else f"the newest is {newest['version']}"
    return f"MarmotKit {label} ({candidate}; not stable, MDK's last stable is {stable['tagName']})"


def version(text: str) -> str:
    pairs = {(int(build), name) for pattern in VERSIONS for build, name in pattern.findall(text)}
    build, name = max(pairs)  # test targets have older ones
    return f"{name} ({build})"


def staging(app: App, develop: str, mdk: dict) -> list[str]:
    """The last staging build, and the runs after it."""
    later = []
    for run in runs(app, app.staging, f"per_page={RUNS}"):
        build = built(app, run) if run["status"] == "completed" else None
        if build is None:
            nothing = "built nothing, " if run["conclusion"] == "success" else ""
            later.append(f"            later run: {nothing}{told(run)}")
            continue
        commit, name = build
        raw = "Accept: application/vnd.github.raw+json"
        pin = output("gh", "api", "-H", raw, f"repos/{app.repo}/contents/{app.pin}?ref={commit}")
        newer = f"newer on develop: https://github.com/{app.repo}/compare/{commit[:8]}...develop"
        return [
            f"staging     {name} from {commit[:8]} with {marmotkit(pin, mdk)}",
            f"            made by {run['name']}: {told(run)}",
            f"            {'nothing newer on develop' if commit == develop else newer}",
            *later,
        ]
    return [f"staging     no build in the last {RUNS} runs", *later]


def built(app: App, run: dict) -> tuple[str, str] | None:
    """The commit a staging run built and what that build is called, or None if it built nothing.

    How the run ended does not say: a green one may have had nothing to do, and one that failed may
    have done so after the build was out.
    """
    if app is APPS["android"]:  # it may have built an older commit than its own
        artifacts = api(f"repos/{app.repo}/actions/runs/{run['id']}/artifacts")["artifacts"]
        commits = [found[1] for found in (APK.fullmatch(artifact["name"]) for artifact in artifacts) if found]
        return (commits[0], f"staging-{commits[0][:7]}") if commits else None
    steps = {step["name"]: step for job in jobs(app.repo, run) for step in job["steps"]}
    if UPLOAD not in steps and run["conclusion"] != "success":
        return None  # it ended before it got there
    if steps[UPLOAD]["conclusion"] != "success":
        return None
    return run["head_sha"], f"{steps[UPLOAD]['started_at'][:10].replace('-', '')}.{run['run_number']}"


def production(app: App, master: str) -> list[str]:
    last = runs(app, app.production, "per_page=1&branch=master")
    if not last:
        return ["production  no build yet"]
    other = "" if last[0]["head_sha"] == master else " (not the commit that master has now)"
    return [f"production  {told(last[0])}{other}", *job_lines(app.repo, last[0])]


def job_lines(repo: str, run: dict) -> list[str]:
    return [f"            {job['name']}: {job['conclusion'] or job['status']}" for job in jobs(repo, run)]


def public(app: App, release: dict | None) -> list[str]:
    found = re.search(app.names, output("curl", "-sfL", "--max-time", "20", "-A", "Mozilla/5.0", app.page))
    shown = found.groupdict() if found else {"version": "the page does not say"}
    tags = [tag["ref"][len("refs/tags/"):] for tag in api(f"repos/{app.repo}/git/matching-refs/tags/v20")]
    newest = max(tags, key=lambda tag: [int(number) for number in re.findall(r"\d+", tag)], default="none")
    return [
        f"public      {app.channel}: {shown['version']}" + (f" ({shown['build']})" if "build" in shown else ""),
        f"            GitHub Release: {release['tagName'] if release else 'none'}; newest release tag: {newest}",
        *(f"            last {flow}: {told(run)}" for flow in app.publish for run in runs(app, flow, "per_page=1")),
    ]


def report(name: str) -> tuple[str, bool]:
    try:
        return "\n".join([f"== {name}", *show(APPS[name])]), True
    except CannotTell as error:
        return f"== {name}\ncould not find out: {error}", False
    except (LookupError, TypeError, ValueError, AttributeError) as error:
        return f"== {name}\ncould not find out, an answer looks different than this script expects: {error!r}", False


def wait(repo: str, number: str, past: str | None, every: float) -> bool:
    """Wait until a run needs somebody, and say why. False if it has failed."""
    held = missed = 0
    while True:
        try:
            run = api(f"repos/{repo}/actions/runs/{number}")
            gates = approvals(repo, run)
        except CannotTell:
            missed += 1
            if missed == 20:
                raise
        else:
            missed = 0
            held = held + 1 if run["status"] == "pending" else 0  # it is also that for a moment at the start
            if run["status"] == "completed" or held == 2 or any(gate != past for gate in gates):
                break
            past = past if gates else None  # it got past that one, so the next time it is a new one
        time.sleep(every)
    print(f"{run['name']}: {told(run)}")
    if gates:
        print(f"needs approval for {', '.join(gates)}")
    if held:
        print("held up by an earlier run in the same concurrency group, which may itself wait for an approval")
    try:
        for line in job_lines(repo, run):
            print(line)
    except CannotTell as error:  # what ended the wait is known all the same
        print(f"could not find out about its jobs: {error}")
    return run["conclusion"] in (None, "success")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("apps", nargs="*", metavar="ios | mac | android")
    parser.add_argument("--wait", metavar="RUN")
    parser.add_argument("--past", metavar="ENVIRONMENT")
    parser.add_argument("--every", type=float, default=30, metavar="SECONDS")
    args = parser.parse_args()
    if args.wait:
        link = re.search(r"github\.com/([^/]+/[^/]+)/actions/runs/(\d+)", args.wait)
        if not link:
            parser.error("--wait needs the link to a workflow run")
        try:
            return 0 if wait(link[1], link[2], args.past, args.every) else 1
        except CannotTell as error:
            print(f"could not find out: {error}")
            return 1
    unknown = set(args.apps) - set(APPS)
    if unknown:
        parser.error(f"not an app: {', '.join(sorted(unknown))}")
    names = args.apps
    if not names:
        origin = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout
        names = [name for name, app in APPS.items() if app.repo in origin] or list(APPS)
    with ThreadPoolExecutor() as pool:
        reports = list(pool.map(report, names))
    print("\n\n".join(text for text, _ in reports))
    return 0 if all(complete for _, complete in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
