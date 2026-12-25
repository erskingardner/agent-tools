"""fetch_queue.py: a pull request looks ready only if it is, and what changed since the last review is not lost."""

from __future__ import annotations

import json

from support import ROOT, RepoTest

SCRIPT = ROOT / "skills/pr-triage/scripts/fetch_queue.py"


def check(
    name: str, conclusion: str | None, start: str | None, run: str = "", workflow: str | None = "ci.yml", event: str = "pull_request",
    app: str = "actions",
) -> dict:
    """A check that began at `start`. The checks of one `run` belong together; by default each one is its own run."""
    return {
        "__typename": "CheckRun", "name": name, "status": "COMPLETED" if conclusion else "QUEUED", "conclusion": conclusion,
        "startedAt": start, "detailsUrl": "",
        "checkSuite": {
            "id": run or f"{workflow} {app} {event} {start}", "app": {"id": app},
            "workflowRun": {"event": event, "workflow": {"id": workflow}} if workflow else None,
        },
    }


def status(name: str, state: str) -> dict:
    return {"__typename": "StatusContext", "context": name, "state": state, "targetUrl": ""}


def person(login: str) -> dict:
    return {"__typename": "Bot" if login == "helper" else "User", "login": login}


def review(state: str, when: str, text: str = "Reviewed", commit: str = "head") -> dict:
    return {"state": state, "submittedAt": when, "bodyText": text, "commit": {"oid": commit}}


def said(login: str, when: str, field: str = "createdAt") -> dict:
    return {"author": person(login), field: when}


def pull(
    *checks: dict, rollup: str = "SUCCESS", total: int = 0, mine: tuple = (), reviews: tuple = (), comments: tuple = (),
    edited: tuple = (None, None), files: tuple = (), mentions: tuple = (), **changes: object,
) -> dict:
    """An open pull request of a contributor. `mine` are the reviews of the viewer, `reviews` those of everybody, and
    `mentions` the issues and pull requests that name it."""
    contexts = {"totalCount": total or len(checks), "nodes": checks}
    commit = {"oid": "head", "statusCheckRollup": {"state": rollup, "contexts": contexts} if checks else None}
    return {
        "id": "PR", "title": "Change", "url": "", "isDraft": False, "createdAt": "", "updatedAt": "",
        "author": person("author"), "authorAssociation": "CONTRIBUTOR", "isCrossRepository": True, "baseRefName": "main",
        "headRefName": "change", "headRefOid": "head", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
        "reviewDecision": None, "additions": 1, "deletions": 1, "changedFiles": len(files), "labels": {"nodes": []},
        "closingIssuesReferences": {"nodes": []},
        "timelineItems": {"nodes": [None if source is None else {"source": source} for source in mentions]},
        "files": {"nodes": [{"path": path} for path in files]},
        "lastEditedAt": edited[1], "editor": edited[0] and person(edited[0]),
        "viewerReviews": {"nodes": mine}, "reviews": {"nodes": reviews}, "comments": {"nodes": comments},
        "commits": {"nodes": [{"commit": commit}]}, **changes,
    }


class PrTriageTest(RepoTest):
    def fetch(self, *prs: dict, workflows: bool = True, held: list | str = (), settled: dict | None = None, code: int = 0) -> list[dict]:
        """What the script says about these pull requests. `held` is what GitHub answers about runs that wait for an
        approval, and `settled` what it answers when it is asked for a second time about conflicts."""
        nodes = [{**pr, "number": number} for number, pr in enumerate(prs, 1)]
        repository = {
            "nameWithOwner": "o/r", "url": "", "isPrivate": False, "defaultBranchRef": {"name": "main"}, "squashMergeAllowed": True,
            "workflows": {"oid": "tree"} if workflows else None,
        }
        answers = {
            "repo": {"viewer": {"login": "me"}, "repository": repository},
            "queue": {"repository": {"mergeQueue": None}},
            "pulls": {"repository": {"pullRequests": {"totalCount": len(nodes), "pageInfo": {"hasNextPage": False}, "nodes": nodes}}},
            "settled": {"repository": settled},
        }
        for name, answer in answers.items():
            (self.tmp / name).write_text(json.dumps({"data": answer}))
        (self.tmp / "held").write_text(held if isinstance(held, str) else "".join(f"{json.dumps(run)}\n" for run in held))
        self.fake_cli("gh", f"""cd "{self.tmp}"
            case "$*" in
            "api --paginate repos/o/r/actions/runs?status=action_required&per_page=100 --jq .workflow_runs[]")
                touch asked-for-runs
                case "$(cat held)" in HTTP*) cat held >&2; exit 1 ;; esac
                cat held ;;
            *mergeQueue*) cat queue ;;
            *"mergeable mergeStateStatus"*) cat settled ;;
            *pullRequests*viewer=me*) cat pulls ;;
            *contributingMd*) cat repo ;;
            *) echo "unexpected: $*" >&2; exit 1 ;;
            esac""")
        done = self.run_cmd(SCRIPT, "o/r", cwd=self.tmp, code=code)
        self.said = done.stderr
        return json.loads(done.stdout)["pullRequests"] if code == 0 else []

    def expect(self, cases: dict[str, tuple[dict, object]], found: list) -> None:
        self.assertEqual(len(cases), len(found))
        for (case, (_, expected)), actual in zip(cases.items(), found):
            with self.subTest(case):
                self.assertEqual(actual, expected)

    def test_the_latest_run_of_each_workflow_decides(self) -> None:
        half = "Build (${{ matrix.target }})"
        cases = {
            "all passed": (pull(check("Test", "SUCCESS", "1", "one"), check("Lint", "SKIPPED", "2", "one")), "GREEN"),
            "failed": (pull(check("Test", "FAILURE", "1")), "FAILING"),
            "failed, passed in a later run": (pull(check("Test", "SUCCESS", "2"), check("Test", "FAILURE", "1"), rollup="FAILURE"), "GREEN"),
            "passed, failed in a later run": (pull(check("Test", "SUCCESS", "1"), check("Test", "FAILURE", "2")), "FAILING"),
            "cancelled halfway, and run again": (
                pull(check(half, "CANCELLED", "1"), check("Build (a)", "SUCCESS", "2"), rollup="FAILURE"), "GREEN",
            ),
            "the later run was cancelled": (pull(check("Build (a)", "SUCCESS", "1"), check(half, "CANCELLED", "2")), "FAILING"),
            "the later run has not started": (pull(check("Test", "SUCCESS", "1"), check("Test", None, None)), "PENDING"),
            "one check of the latest run is still queued": (
                pull(check("Lint", "SUCCESS", "2", "new"), check("Test", None, None, "new"), check("Test", "SUCCESS", "1")), "PENDING",
            ),
            "an earlier run whose last check began late": (
                pull(check("a", "FAILURE", "1", "old"), check("b", "SUCCESS", "3", "old"), check("a", "SUCCESS", "2", "new")), "GREEN",
            ),
            "another workflow failed": (
                pull(check("Test", "SUCCESS", "2"), check("Test", "FAILURE", "1", workflow="nightly.yml")), "FAILING",
            ),
            "failed for another event": (
                pull(check("Test", "SUCCESS", "2"), check("Test", "FAILURE", "1", event="pull_request_target")), "FAILING",
            ),
            "one of an app's checks failed": (
                pull(check("Test", "SUCCESS", "1"), check("a", "FAILURE", "1", workflow=None), check("b", "SUCCESS", "2", workflow=None)),
                "FAILING",
            ),
            "one of two apps failed": (
                pull(
                    check("Test", "SUCCESS", "1"), check("a", "FAILURE", "1", workflow=None, app="x"),
                    check("a", "SUCCESS", "2", workflow=None, app="y"),
                ),
                "FAILING",
            ),
            "an app checked again": (
                pull(check("Test", "SUCCESS", "1"), check("a", "FAILURE", "1", workflow=None), check("a", "SUCCESS", "2", workflow=None)),
                "GREEN",
            ),
            "failed status": (pull(check("Test", "SUCCESS", "1"), status("deploy", "ERROR")), "FAILING"),
            "pending status": (pull(check("Test", "SUCCESS", "1"), status("deploy", "PENDING")), "PENDING"),
            "some checks were not read, and GitHub is happy": (pull(check("Test", "SUCCESS", "1"), total=101), "GREEN"),
            "some checks were not read, and one failed": (pull(check("Test", "SUCCESS", "1"), total=101, rollup="FAILURE"), "FAILING"),
            "some checks were not read, and one is running": (pull(check("Test", "SUCCESS", "1"), total=101, rollup="PENDING"), "PENDING"),
        }
        found = self.fetch(*(pr for pr, _ in cases.values()))
        self.expect(cases, [pr["ci"]["state"] for pr in found])
        cancelled = found[list(cases).index("the later run was cancelled")]
        self.assertEqual(cancelled["ci"]["failing"], [{"name": half, "conclusion": "CANCELLED", "url": ""}])

    def test_without_a_run_of_a_workflow_nothing_is_green(self) -> None:
        bots = pull(check("Review bot", "SUCCESS", "1", workflow=None), status("bot", "SUCCESS"))
        self.assertEqual([pr["ci"]["state"] for pr in self.fetch(bots, pull())], ["NONE", "NONE"])
        self.assertEqual([pr["ci"]["state"] for pr in self.fetch(bots, pull(), workflows=False)], ["GREEN", "NONE"])

    def test_a_run_that_waits_for_an_approval_is_found_by_the_commit(self) -> None:
        run = {
            "id": 5, "name": "CI", "path": ".github/workflows/ci.yml", "event": "pull_request", "html_url": "https://example.com/5",
            "created_at": "1", "head_sha": "head",
        }
        green = pull(check("Test", "SUCCESS", "1"))
        waits, moved_on = self.fetch(green, {**green, "headRefOid": "newer"}, held=[run, {**run, "head_sha": "older"}])
        self.assertEqual((waits["ci"]["state"], moved_on["ci"]["state"]), ("ACTION_REQUIRED", "GREEN"))
        self.assertEqual([(run["id"], run["path"]) for run in waits["ci"]["actionRequiredRuns"]], [(5, ".github/workflows/ci.yml")])

        self.fetch(green, held="HTTP 404: Not Found")
        self.fetch(green, held="HTTP 502: Bad Gateway", code=1)
        self.assertIn("error: cannot tell which runs wait for approval: HTTP 502", self.said)
        (self.tmp / "asked-for-runs").unlink()
        self.fetch({**green, "isCrossRepository": False})
        self.assertFalse((self.tmp / "asked-for-runs").exists())

    def test_it_asks_again_if_github_has_not_looked_for_conflicts_yet(self) -> None:
        unknown = pull(mergeable="UNKNOWN", mergeStateStatus="UNKNOWN")
        found = self.fetch(pull(), unknown, settled={"pr2": {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}})
        self.assertEqual([(pr["mergeable"], pr["mergeStateStatus"]) for pr in found], [("MERGEABLE", "CLEAN"), ("CONFLICTING", "DIRTY")])

    def test_what_happened_since_the_last_review(self) -> None:
        mine = (review("CHANGES_REQUESTED", "5"),)
        by_me = said("me", "5", "submittedAt")
        cases = {
            "no review": (pull(comments=(said("me", "5"),)), None),
            "not sent yet": (pull(mine=(review("PENDING", "5"),)), None),
            "only an answer in a thread": (pull(mine=(review("COMMENTED", "5", ""),)), None),
            "nothing": (pull(mine=mine, reviews=(said("author", "4", "submittedAt"), by_me), comments=(said("author", "3"),)), ("nothing", [])),
            "a bot wrote and edited": (pull(mine=mine, comments=(said("helper", "6"),), edited=("helper", "7")), ("nothing", [])),
            "the author commented": (pull(mine=mine, comments=(said("author", "6"),)), ("replies", ["author"])),
            "somebody else commented too": (
                pull(mine=mine, comments=(said("author", "6"), said("designer", "7"), said("author", "8"))), ("replies", ["author", "designer"]),
            ),
            "an answer in a thread": (pull(mine=mine, reviews=(by_me, said("author", "6", "submittedAt"))), ("replies", ["author"])),
            "the author changed the description": (pull(mine=mine, edited=("author", "6")), ("replies", ["author"])),
            "the viewer had the last word": (pull(mine=mine, comments=(said("author", "6"), said("me", "7"))), ("nothing", [])),
            "a new commit": (pull(mine=(review("APPROVED", "5", commit="old"),)), ("commits", [])),
            "a new commit and an answer": (
                pull(mine=(review("APPROVED", "5", commit="old"),), comments=(said("author", "6"),)), ("commits", ["author"]),
            ),
            "the latest review counts": (pull(mine=(review("APPROVED", "3", commit="old"), *mine)), ("nothing", [])),
        }
        found = [pr["viewerReview"] for pr in self.fetch(*(pr for pr, _ in cases.values()))]
        self.expect(cases, [seen and (seen["since"], seen["repliesBy"]) for seen in found])
        self.assertEqual((found[-1]["state"], found[-1]["commitOid"], found[-1]["submittedAt"]), ("CHANGES_REQUESTED", "head", "5"))

    def test_files_that_steer_the_build_or_an_agent_are_sensitive(self) -> None:
        steer = [
            ".github/workflows/ci.yml", "app/build.rs", "App.xcodeproj/project.pbxproj", "Config/Release.xcconfig", "Package.swift",
            "app/build.gradle.kts", "build.gradle", "gradle/libs.versions.toml", "gradle.properties",
            "AGENTS.md", "docs/CLAUDE.md", ".agents/pr-triage.md", ".claude/settings.json",
        ]
        plain = ["src/agents.rs", "docs/agents/list.md", "App/GradleView.swift", "docs/gradle.md"]
        self.assertEqual(self.fetch(pull(files=(*steer, *plain)))[0]["sensitivePaths"], steer)

    def test_merged_pull_requests_that_mention_an_open_one_are_listed(self) -> None:
        landed = {"title": "Same fix", "url": "https://example.com/2", "state": "MERGED"}
        # {} is an issue, and None something that the viewer may not see.
        mentions = (landed, {**landed, "url": "https://example.com/3", "state": "OPEN"}, landed, {}, None)
        self.assertEqual(self.fetch(pull(mentions=mentions))[0]["mentionedByMerged"], [{"url": "https://example.com/2", "title": "Same fix"}])

    def test_an_error_from_github_is_not_an_empty_queue(self) -> None:
        self.fake_cli("gh", """echo '{"errors": [{"message": "Something went wrong"}]}'""")
        done = self.run_cmd(SCRIPT, "o/r", cwd=self.tmp, code=1)
        self.assertEqual((done.stdout, done.stderr), ("", "error: GitHub GraphQL error: Something went wrong\n"))
