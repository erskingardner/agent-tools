"""release_state.py: the builds, versions and approvals it names are the real ones."""

from __future__ import annotations

import json
import re

from support import ROOT, RepoTest

SCRIPT = ROOT / "skills/ship-app/scripts/release_state.py"
OLD, NEW, STABLE = "a" * 40, "b" * 40, "c" * 40
UPLOAD = "Archive, verify, and upload Staging TestFlight"
PROJECT = """
    buildSettings = { CURRENT_PROJECT_VERSION = 1; GENERATE_INFOPLIST_FILE = YES; MARKETING_VERSION = 1.0; };
    buildSettings = { CURRENT_PROJECT_VERSION = 61; INFOPLIST_FILE = Info.plist; MARKETING_VERSION = 2026.12.18; };
"""
GRADLE = """
        versionCode = 32
        versionName = "2026.12.21"
"""


def marmot_version(label: str, commit: str) -> str:
    return f"mdk-sha: {commit}\nmdk-tag: marmotkit-v{label}\n"


def blob(text: str) -> dict:
    return {"object": {"text": text}}


def run(number: int, commit: str = NEW, conclusion: str | None = "success") -> dict:
    return {
        "id": number, "run_number": number, "name": "Release", "head_branch": "main", "head_sha": commit,
        "status": "completed" if conclusion else "in_progress", "conclusion": conclusion,
        "html_url": f"https://example.com/{number}",
        "created_at": "2026-12-23T23:50:00Z", "updated_at": "2026-12-24T00:20:00Z",
    }


def runs(*listed: dict) -> dict:
    return {"workflow_runs": listed}


def approval(environment: str) -> list:
    return [{"environment": {"name": environment}}]


def upload(conclusion: str, name: str = UPLOAD) -> dict:
    step = {"name": name, "conclusion": conclusion, "started_at": "2026-12-24T00:05:00Z"}
    return {"jobs": [{"name": "Build", "status": "completed", "conclusion": "success", "steps": [step]}]}


def branches(pin: str = marmot_version("0.25.0-rc.2", NEW), app: str = PROJECT, missing: int = 0, prs: tuple = ()) -> dict:
    """What GitHub says about develop, master and MDK. MDK made 0.24.0 from OLD, and its newest candidate from NEW."""
    newest = json.dumps({"version": "0.25.0-rc.2", "source_sha": NEW})
    return {"data": {
        "repository": {
            "develop": {
                "target": {"oid": NEW, "pin": blob(pin), "statusCheckRollup": {"state": "SUCCESS"}},
                "compare": {"aheadBy": missing},
            },
            "master": {"target": {"oid": STABLE, "pin": blob(marmot_version("0.24.0", STABLE)), "app": blob(app)}},
            "pullRequests": {"nodes": prs},
            "latestRelease": None,
        },
        "mdk": {
            "latestRelease": {"tagName": "v0.24.0", "tagCommit": {"parents": {"nodes": [{"oid": OLD}]}}},
            "ref": {"target": {"file": blob(newest)}},
        },
    }}


class ReleaseStateTest(RepoTest):
    def github(self, **answers: object) -> None:
        """What GitHub says to a request, by the end of its name: a quiet day, except for `answers`."""
        known = {
            "graphql": branches(),
            "staging": runs(run(34)),
            "production": runs(),
            "publish": runs(),
            "jobs": upload("success"),
            "artifacts": {"artifacts": []},
            "pin": marmot_version("0.25.0-rc.2", NEW),
            "waiting": runs(),
            "pending_deployments": [],
            "tags": [],
            **answers,
        }
        for name, value in known.items():
            (self.tmp / name).write_text(value if isinstance(value, str) else json.dumps(value))
        self.fake_cli("gh", f"""cd "{self.tmp}"
            case "$*" in
            *graphql*) cat graphql ;;
            *-staging-*/runs*) cat staging ;;
            *-production-*/runs*) cat production ;;
            *-publish.yml/runs*|*-release.yml/runs*) cat publish ;;
            */jobs) id=${{*%/jobs}}; cat "jobs-${{id##*/}}" 2>/dev/null || cat jobs ;;
            */artifacts) id=${{*%/artifacts}}; cat "artifacts-${{id##*/}}" 2>/dev/null || cat artifacts ;;
            */contents/*) cat pin ;;
            *status=waiting*) cat waiting ;;
            */pending_deployments) cat "approval-$(cat looks)" 2>/dev/null || cat pending_deployments ;;
            */actions/runs/34) echo $(($(cat looks) + 1)) > looks; cat "look-$(cat looks)" ;;
            */matching-refs/*) cat tags ;;
            *) echo "HTTP 404: $*" >&2; exit 1 ;;
            esac""")
        self.fake_cli("curl", """case "$*" in
            *itunes*) echo '{"version":"2026.12.7"}' ;;
            *appcast*) echo "<sparkle:version>35</sparkle:version> <sparkle:shortVersionString>2026.12.21<
                             <sparkle:version>34</sparkle:version> <sparkle:shortVersionString>2026.12.20<" ;;
            *play.google*) echo '[null,[[["2026.12.20"]]' ;;
            esac""")
        (self.tmp / "looks").write_text("0")

    def state(self, *apps: str, code: int = 0) -> str:
        return self.run_cmd("python3", SCRIPT, *(apps or ["ios"]), cwd=self.tmp, code=code).stdout

    def wait(self, *looks: str, past: str = "", code: int = 0, **answers: object) -> str:
        """What --wait says in the end. A run looks different each time: its status, its conclusion, the approval it
        needs, or nothing at all when GitHub does not answer, or half of an answer."""
        self.github(**answers)
        for path in self.tmp.glob("look-*"):
            path.unlink()
        for number, look in enumerate(looks, 1):
            finished = look in ("success", "failure")
            status = look if look in ("pending", "in_progress") else "completed" if finished else "waiting"
            if look:
                seen = {**run(34, conclusion=look if finished else None), "status": status}
                (self.tmp / f"look-{number}").write_text("{" if look == "half" else json.dumps(seen))
            (self.tmp / f"approval-{number}").write_text(json.dumps(approval(look)))
        link = "https://github.com/marmot-protocol/whitenoise-android/actions/runs/34"
        return self.state("--wait", link, "--every", "0", *(["--past", past] if past else []), code=code)

    def test_the_last_staging_build_is_the_last_run_that_built_one(self) -> None:
        self.github(**{"staging": runs(run(36, conclusion=None), run(35), run(34, OLD)), "jobs-35": upload("skipped")})
        shown = self.state()
        self.assertIn("staging     20261224.34 from aaaaaaaa with MarmotKit 0.25.0-rc.2", shown)
        self.assertIn("newer on develop: https://github.com/marmot-protocol/whitenoise-ios/compare/aaaaaaaa...develop", shown)
        self.assertIn("later run: in_progress, for main at bbbbbbbb, 2026-12-24T00:20:00Z, https://example.com/36", shown)
        self.assertIn("later run: built nothing, success, for main at bbbbbbbb", shown)
        self.github()
        self.assertIn("nothing newer on develop", self.state())
        self.github(staging=runs(run(34, conclusion="cancelled")), jobs={"jobs": []})
        self.assertRegex(self.state(), r"staging     no build in the last \d+ runs\n +later run: cancelled")

    def test_a_build_that_is_out_counts_even_if_its_run_failed_later(self) -> None:
        self.github(staging=runs(run(35, conclusion="failure"), run(34, OLD)))
        self.assertRegex(self.state(), r"staging     20261224.35 from bbbbbbbb .*\n +made by Release: failure")
        size = {"artifacts": [{"name": f"apk-size-staging-35-{NEW}"}]}
        self.github(**{"graphql": branches(app=GRADLE), "staging": runs(run(35, conclusion="failure")), "artifacts-35": size})
        self.assertIn("staging     staging-bbbbbbb from bbbbbbbb", self.state("android"))

    def test_an_android_run_may_build_an_older_commit_or_no_app(self) -> None:
        size = {"artifacts": [{"name": "whitenoise-staging-v8a-release-34-aaaaaaa"}, {"name": f"apk-size-staging-34-{OLD}"}]}
        self.github(**{"graphql": branches(app=GRADLE), "staging": runs(run(35), run(34)), "artifacts-34": size})
        shown = self.state("android")
        self.assertIn("staging     staging-aaaaaaa from aaaaaaaa", shown)
        self.assertIn("later run: built nothing, success, for main at bbbbbbbb", shown)
        self.assertIn("master      cccccccc is 2026.12.21 (32) with MarmotKit 0.24.0\n", shown)

    def test_the_version_is_the_one_of_the_app_and_not_of_its_tests(self) -> None:
        self.github()
        self.assertIn("master      cccccccc is 2026.12.18 (61)", self.state())

    def test_it_shows_the_app_whose_repository_it_runs_in_or_all(self) -> None:
        self.github(graphql=branches(app=PROJECT + GRADLE))
        everything = self.run_cmd("python3", SCRIPT, cwd=self.tmp).stdout
        self.assertEqual(re.findall(r"^== (\w+)$", everything, re.M), ["ios", "mac", "android"])
        self.assertIn("public      App Store: 2026.12.7\n", everything)
        self.assertIn("public      update feed: 2026.12.21 (35)\n", everything)
        self.assertIn("public      Google Play: 2026.12.20\n", everything)
        self.git(self.tmp, "init", "-q")
        self.git(self.tmp, "remote", "add", "origin", "git@github.com:marmot-protocol/whitenoise-mac.git")
        self.assertEqual(re.findall(r"^== (\w+)$", self.run_cmd("python3", SCRIPT, cwd=self.tmp).stdout, re.M), ["mac"])

    def test_it_says_what_became_of_a_candidate(self) -> None:
        for label, commit, became in (
            ("0.25.0-rc.2", NEW, "the newest; not stable, MDK's last stable is v0.24.0"),
            ("0.25.0-rc.1", "d" * 40, "the newest is 0.25.0-rc.2; not stable, MDK's last stable is v0.24.0"),
            ("0.24.0-rc.5", OLD, "became the stable v0.24.0"),
        ):
            with self.subTest(label=label):
                self.github(graphql=branches(marmot_version(label, commit)), pin=marmot_version(label, commit))
                found = re.findall(rf"^(develop|staging) .* with MarmotKit {re.escape(label)} \({re.escape(became)}\)", self.state(), re.M)
                self.assertEqual(found, ["develop", "staging"])

    def test_it_shows_what_is_unfinished(self) -> None:
        self.github(
            graphql=branches(missing=3, prs=({"title": "Release 62", "url": "https://example.com/pull/9"},)),
            production=runs(run(8, OLD)),
            publish=runs(run(7, STABLE, "failure")),
            waiting=runs({**run(9, STABLE, None), "status": "waiting"}),
            pending_deployments=approval("apple-production-signing"),
            tags=[{"ref": "refs/tags/v2026.12.18"}, {"ref": "refs/tags/v2026.12.7"}],
        )
        shown = self.state()
        self.assertIn("3 of its commits are not in develop", shown)
        self.assertRegex(shown, r"production  success, for main at aaaaaaaa, .* \(not the commit that master has now\)")
        self.assertIn("public      App Store: 2026.12.7\n", shown)
        self.assertIn("GitHub Release: none; newest release tag: v2026.12.18", shown)
        self.assertIn("last ios-appstore-publish.yml: failure, for main at cccccccc", shown)
        self.assertIn("open        Release 62: https://example.com/pull/9", shown)
        self.assertRegex(shown, r"waiting     Release: waiting, for main at cccccccc.*\n +needs approval for apple-production-signing")

    def test_it_never_hides_that_it_could_not_find_out(self) -> None:
        self.github(jobs=upload("success", name="Ship it"))
        shown = self.state("ios", "android", code=1)
        self.assertIn(f"== ios\ncould not find out, an answer looks different than this script expects: KeyError('{UPLOAD}')", shown)
        self.assertIn("== android\ndevelop     bbbbbbbb", shown)
        self.fake_cli("gh", "echo 'HTTP 502' >&2; exit 1")
        self.assertIn("could not find out: HTTP 502", self.state(code=1))

    def test_waiting_ends_when_somebody_is_needed(self) -> None:
        self.assertIn("needs approval for signing", self.wait("in_progress", "signing"))
        self.assertIn("Release: success", self.wait("in_progress", "", "half", "success"))
        self.assertIn("Release: failure", self.wait("in_progress", "failure", code=1))
        self.assertIn("Release: success", self.wait("pending", "success"))
        self.assertIn("held up by an earlier run", self.wait("pending", "pending"))

    def test_waiting_says_why_it_ended_even_if_the_jobs_are_unknown(self) -> None:
        for look, code, reason in (("signing", 0, "needs approval for signing"), ("failure", 1, "Release: failure")):
            with self.subTest(look):
                shown = self.wait(look, jobs="{", code=code)
                self.assertIn(reason, shown)
                self.assertIn("could not find out about its jobs: ", shown)

    def test_waiting_goes_past_an_approval_that_is_being_dealt_with(self) -> None:
        self.assertIn("Release: success", self.wait("signing", "signing", "in_progress", "success", past="signing"))
        self.assertIn("needs approval for play", self.wait("signing", "in_progress", "play", past="signing"))
        again = self.wait("signing", "in_progress", "signing", past="signing")
        self.assertIn("needs approval for signing", again)
