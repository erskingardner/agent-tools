"""pending_bump.py: an agent starts when a candidate needs one, and only once."""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from support import ROOT, RepoTest

SCRIPT = ROOT / "skills/bump-marmotkit/scripts/pending_bump.py"
OLD, NEW = ("0.25.0-rc.1", "a" * 40), ("0.25.0-rc.2", "b" * 40)
IOS, AGENTS = "marmot-protocol/whitenoise-ios", "marmot-protocol/marmot-agents"


def ago(hours: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))


def marmot_version(candidate: tuple[str, str]) -> str:
    return f"mdk-sha: {candidate[1]}\nmdk-tag: marmotkit-v{candidate[0]}\n"


def cargo_toml(candidate: tuple[str, str]) -> str:
    return f'mdk = {{ git = "https://github.com/marmot-protocol/mdk.git", rev = "{candidate[1]}" }}\n'


def check(result: str | None = "SUCCESS", hours: float | None = 1, name: str = "Tests", event: str | None = "pull_request",
          run: int = 1, workflow: str = "CI") -> dict:
    """A check that ended this long ago or, without a result, started then. With no hours it waits for a runner.

    `run` counts the runs of the workflow. Without an `event` the check comes from a bot."""
    started = ago(hours) if hours is not None else None
    return {"name": name, "url": f"https://example.com/{name}", "conclusion": result, "startedAt": started,
            "completedAt": started if result else None, "of": (event, run, workflow)}


def suite(state: str, *checks: dict, event: str | None = "pull_request", run: int = 1, workflow: str = "CI", hours: float = 0) -> dict:
    """A run of a workflow, or what a bot reports: how it ended or what it does, and when that last changed."""
    going_on = state in ("QUEUED", "IN_PROGRESS")
    return {
        "id": f"suite {workflow} {event} {run}", "updatedAt": ago(hours), "checkRuns": {"nodes": checks},
        "status": state if going_on else "COMPLETED", "conclusion": None if going_on else state,
        "workflowRun": {"url": "https://example.com/run", "event": event, "runNumber": run,
                        "workflow": {"id": workflow, "name": workflow}} if event else None,
    }


def suites(checks: list[dict]) -> list[dict]:
    """The checks as GitHub keeps them: together with the others of the same run."""
    runs: dict[tuple, list[dict]] = {}
    for one in checks:
        runs.setdefault(one["of"], []).append(one)
    found = []
    for (event, run, workflow), jobs in runs.items():
        state = "SUCCESS" if all(job["conclusion"] for job in jobs) else "IN_PROGRESS"
        times = [job["completedAt"] or job["startedAt"] or ago(0) for job in jobs]
        found.append({**suite(state, *jobs, event=event, run=run, workflow=workflow), "updatedAt": max(times)})
    return found


def status(state: str) -> dict:
    return {"context": "Bot", "url": None, "state": state, "createdAt": ago(1)}


def commit(login: str, message: str = "Fix a call site", user: bool = True) -> dict:
    return {"commit": {"message": message, "author": {"name": login, "user": {"login": login} if user else None}}}


THE_BUMP = commit("token-owner", "Pin MarmotKit\n\nMarmotKit-RC-Bump: true")
A_BOTS_BUMP = commit("github-actions[bot]", "Bump pinned MDK", user=False)


def proposal(*checks: dict, moves_to: tuple[str, str] = NEW, commits: tuple = (THE_BUMP,), assignees: tuple = (),
             mergeable: str = "MERGEABLE", pushed: float = 9, number: int = 7, pin: Callable = marmot_version) -> dict:
    head = {
        "oid": "c" * 40,
        "committedDate": ago(pushed),
        "file": {"object": {"text": pin(moves_to)}},
        "status": {"contexts": statuses} if (statuses := [one for one in checks if "context" in one]) else None,
        "checkSuites": {"nodes": [one for one in checks if "checkRuns" in one] + suites([one for one in checks if "of" in one])},
    }
    return {
        "number": number,
        "url": f"https://example.com/pull/{number}",
        "isDraft": False,
        "mergeable": mergeable,
        "assignees": {"nodes": [{"login": login} for login in assignees]},
        "commits": {"nodes": commits},
        "head": {"nodes": [{"commit": head}]},
    }


class PendingBumpTest(RepoTest):
    def github(self, *proposals: dict, pinned: tuple[str, str] = OLD, newest: tuple[str, str] = NEW,
               run: tuple[str, str | None] | None = ("completed", "success"), down: bool = False,
               pin: Callable = marmot_version, branch: str = "automation/marmotkit-rc") -> None:
        """What GitHub answers. `run` is the bump workflow's last run since the newest candidate came out."""
        feed = {"version": newest[0], "source_sha": newest[1], "impact": "minor", "baseline_tag": "v0.24.0"}
        published = {"history": {"nodes": [{"committedDate": ago(10)}]}, "file": {"object": {"text": json.dumps(feed)}}}
        branches = [{"name": f"{branch}-{pr['number']}", "associatedPullRequests": {"nodes": [pr]}} for pr in proposals]
        self.answer("graphql", {"data": {
            "viewer": {"login": "me"},
            "mdk": {"ref": {"target": published}},
            "repository": {
                "defaultBranchRef": {"name": "develop", "target": {"file": {"object": {"text": pin(pinned)}}}},
                "refs": {"nodes": branches},
            },
        }})
        listed = [{"status": run[0], "conclusion": run[1], "html_url": "https://example.com/run"}] if run else []
        self.answer("runs", {"workflow_runs": listed})
        self.fake_cli("gh", f"""{"exit 1" if down else ""}
            case "$*" in
            *graphql*) cat "{self.tmp}/graphql.json" ;;
            *dispatches*) echo "$*" >> "{self.tmp}/dispatched" ;;
            */runs*) cat "{self.tmp}/runs.json" ;;
            *) exit 1 ;;
            esac""")

    def answer(self, question: str, value: dict) -> None:
        (self.tmp / f"{question}.json").write_text(json.dumps(value))

    def pending(self, *args: str, code: int, repository: str = IOS) -> str:
        return self.run_cmd("python3", SCRIPT, *args, repository, cwd=self.tmp, code=code).stdout

    def assert_acts(self, why: str) -> None:
        self.assertIn(f"act: {why}", self.pending(code=0))

    def assert_waits(self, why: str) -> None:
        self.assertIn(f"wait: {why}", self.pending(code=1))

    def later(self, hours: float) -> None:
        """Move what --gate remembers into the past."""
        for path in self.tmp.glob("state/agent-tools/bump-marmotkit/*.json"):
            memory = json.loads(path.read_text())
            path.write_text(json.dumps({**memory, **{key: memory[key] - hours * 3600 for key in ("looked", "started")}}))

    def test_a_pinned_candidate_needs_nobody(self) -> None:
        self.github(pinned=NEW)
        self.assert_waits("0.25.0-rc.2 is pinned already")

    def test_an_agent_comes_when_the_checks_are_done(self) -> None:
        self.github(proposal(pushed=0))
        self.assert_waits("its checks have not finished")
        self.github(proposal(check(), check(None, name="Lint")))
        self.assert_waits("its checks have not finished")
        self.github(proposal(check(), status("PENDING")))
        self.assert_waits("its checks have not finished")
        self.github(proposal(check(hours=5), check(None, hours=4, name="Lint")))
        self.assert_acts("its checks have stalled")
        self.github(proposal(check(), check("FAILURE", name="Lint")))
        self.assert_acts("checks failed")
        self.github(proposal(check(), check("SKIPPED", name="Lint"), status("SUCCESS")))
        self.assert_acts("every check passed")
        self.github(proposal(pushed=0, mergeable="CONFLICTING"))
        self.assert_acts("#7 has conflicts")

    def test_the_checks_of_a_bot_are_not_those_of_the_repository(self) -> None:
        self.github(proposal(check("SKIPPED", name="Review", event=None), status("SUCCESS")))
        self.assert_waits("its checks have not finished")
        self.github(proposal(check("SKIPPED", name="Review", event=None, hours=4)))
        self.assert_acts("its checks have stalled")
        self.github(proposal(check(), check("FAILURE", name="Review", event=None)))
        self.assert_acts("checks failed")
        self.github(proposal(check(), suite("QUEUED", event=None)))  # an app that never says anything
        self.assert_acts("every check passed")

    def test_a_check_that_ran_again_counts_once(self) -> None:
        self.github(proposal(check(run=2), check("CANCELLED"), check("CANCELLED", name="Only in the first run")))
        self.assert_acts("every check passed")
        self.github(proposal(check("FAILURE"), check(None, hours=None, run=2)))
        self.assert_waits("its checks have not finished")
        self.github(proposal(check("FAILURE", event="workflow_dispatch"), check(run=2)))
        self.assertIn("failed: CI / Tests (workflow_dispatch) https://example.com/Tests", self.pending(code=0))
        self.github(proposal(check("FAILURE", workflow="Docs"), check(run=2)))
        self.assertIn("failed: Docs / Tests (pull_request) https://example.com/Tests", self.pending(code=0))

    def test_a_run_counts_from_its_start_to_its_end(self) -> None:
        by_hand = {"event": "workflow_dispatch"}
        self.github(proposal(check(), check("FAILURE", **by_hand), suite("QUEUED", **by_hand, run=2)))  # no job yet
        self.assert_waits("its checks have not finished")
        self.github(proposal(suite("IN_PROGRESS", check())))  # the job that waits for this one is not listed yet
        self.assert_waits("its checks have not finished")
        self.github(proposal(check(hours=4), suite("QUEUED", **by_hand, hours=4)))
        self.assert_acts("its checks have stalled")
        self.github(proposal(check(), suite("STARTUP_FAILURE", **by_hand)))
        self.assertIn("failed: CI (workflow_dispatch) https://example.com/run\nact: checks failed", self.pending(code=0))
        held = suite("ACTION_REQUIRED")  # until somebody allows it, as for every pull request that a bot opens
        self.github(proposal(held, pushed=2))
        self.assert_waits("its checks have not finished")
        self.github(proposal(held, check(**by_hand)))
        self.assert_acts("every check passed")

    def test_a_bump_that_merges_itself_gets_the_time_to(self) -> None:
        def assert_exit(code: int, hours: float, *commits: dict) -> None:
            pr = proposal(check(hours=hours), commits=commits, pin=cargo_toml)
            self.github(pr, pin=cargo_toml, branch="mdk-rc/v0.25.0-rc")
            self.assertIn(f"{AGENTS} pins aaaaaaaa on develop", self.pending(code=code, repository=AGENTS))

        assert_exit(1, 0.1, A_BOTS_BUMP)
        assert_exit(0, 1, A_BOTS_BUMP)
        assert_exit(0, 0.1, A_BOTS_BUMP, commit("me"))  # the workflow merges only its own commit

    def test_somebody_elses_bump_is_left_alone(self) -> None:
        self.github(proposal(check(), commits=(THE_BUMP, commit("teammate"))))
        self.assert_waits("teammate is working on #7")
        self.github(proposal(check(), assignees=("me", "teammate")))
        self.assert_waits("teammate is working on #7")
        self.github(proposal(check(), commits=(THE_BUMP, commit("me")), assignees=("me",)))
        self.assert_acts("every check passed")

    def test_the_bump_workflow_comes_before_an_agent(self) -> None:
        self.github(run=("in_progress", None))
        self.assert_waits("the bump workflow is running")
        self.github(run=("completed", "failure"))
        self.assert_acts("the bump workflow failed")
        self.github()
        self.assert_waits("the bump workflow chose not to propose 0.25.0-rc.2")
        self.github(proposal(check(), moves_to=OLD))
        self.assert_acts("the bump workflow did not move #7 to 0.25.0-rc.2")
        self.github(proposal(check(), moves_to=OLD, number=9), proposal(check()))
        self.assert_acts("every check passed")

    def test_only_the_gate_starts_the_bump_workflow(self) -> None:
        self.github(run=None)
        command = "gh workflow run marmotkit-rc-bump.yml --repo marmot-protocol/whitenoise-ios --ref develop"
        self.assertIn(command, self.pending(code=0))
        self.assertFalse((self.tmp / "dispatched").exists())
        self.assertIn("started the bump workflow for 0.25.0-rc.2", self.pending("--gate", code=1))
        dispatched = (self.tmp / "dispatched").read_text()
        self.assertIn("whitenoise-ios/actions/workflows/marmotkit-rc-bump.yml/dispatches -f ref=develop", dispatched)

    def test_the_gate_starts_one_agent_for_a_candidate(self) -> None:
        self.github(proposal(check()))
        self.pending("--gate", code=0)
        self.assertIn("an agent has been on 0.25.0-rc.2 since", self.pending("--gate", code=1))
        self.assertIn("The schedule started an agent for 0.25.0-rc.2", self.pending(code=0))
        self.later(hours=13)
        self.pending("--gate", code=0)

        self.pending("--done", "v0.25.0-rc.2", code=0)
        self.assertIn("an agent is done with 0.25.0-rc.2", self.pending("--gate", code=1))
        newer = ("0.25.0-rc.3", "d" * 40)
        self.github(proposal(check(), moves_to=newer), newest=newer)
        self.pending("--gate", code=0)

    def test_a_pull_request_that_comes_to_pin_the_candidate_is_a_new_job(self) -> None:
        for before in ((), (proposal(check(), moves_to=OLD),)):  # a new one, and the open one moved
            self.github(*before, run=("completed", "failure"))
            self.pending("--gate", code=0)
            self.pending("--done", "0.25.0-rc.2", code=0)
            self.pending("--gate", code=1)
            self.github(proposal(check()))
            self.pending("--gate", code=0)
            self.pending("--done", "0.25.0-rc.2", code=0)
            self.pending("--gate", code=1)

    def test_a_gate_that_cannot_ask_says_so_once_a_day(self) -> None:
        self.github(proposal(pushed=0))
        self.pending("--gate", code=1)
        self.github(down=True)
        self.assertIn("Could not find out", self.pending(code=2))
        self.pending("--gate", code=1)
        self.later(hours=25)
        self.pending("--gate", code=0)
        self.pending("--gate", code=1)
        self.assertIn("Could not find out", self.pending("--done", "0.25.0-rc.2", code=2))

    def test_an_answer_it_does_not_understand_is_not_a_no(self) -> None:
        self.github()
        self.answer("graphql", {"data": {"viewer": {"login": "me"}, "mdk": {"ref": None}}})
        self.assertIn("not what this script expects", self.pending(code=2))

    def test_the_repository_is_the_one_it_runs_in(self) -> None:
        self.github(pinned=NEW)
        repo = self.clone_of("app", {"app.txt": "one\n"})
        for url in ("https://github.com/{}.git", "git@github.com:{}"):
            self.git(repo, "remote", "set-url", "origin", url.format("marmot-protocol/whitenoise-mac"))
            shown = self.run_cmd("python3", SCRIPT, cwd=repo, code=1).stdout
            self.assertIn("marmot-protocol/whitenoise-mac pins 0.25.0-rc.2 on develop", shown)
        self.git(repo, "remote", "set-url", "origin", "https://github.com/someone/else.git")
        self.assertIn("someone/else is not one of", self.run_cmd("python3", SCRIPT, cwd=repo, code=2).stderr)
