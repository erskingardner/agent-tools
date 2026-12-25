"""what_waits.py: everything that waits is in the right group, with the reason, and nothing is missing in silence."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from support import ROOT, RepoTest

SCRIPT = ROOT / "skills/status-report/scripts/what_waits.py"


def past(minutes: int) -> str:
    return f"{datetime.now(timezone.utc) - timedelta(minutes=minutes):%Y-%m-%dT%H:%M:%SZ}"


def check(name: str, state: str, minutes: int = 30, workflow: str = "CI", event: str = "push", run: int = 2) -> dict:
    """A check that got into this state so many minutes ago. One that has ended was started ten minutes earlier."""
    open_ = state in ("QUEUED", "IN_PROGRESS", "WAITING", "PENDING", "REQUESTED")
    return {
        "name": name, "status": state if open_ else "COMPLETED", "conclusion": None if open_ else state,
        "startedAt": past(minutes if open_ else minutes + 10), "completedAt": None if open_ else past(minutes),
        "checkSuite": {"id": f"{workflow} {event} {run}", "workflowRun": {"event": event, "workflow": {"id": workflow}}},
    }


def status(name: str, state: str, minutes: int = 30) -> dict:
    return {"context": name, "state": state, "createdAt": past(minutes)}


def review(state: str, minutes: int = 50) -> dict:
    return {"state": state, "submittedAt": past(minutes), "author": {"login": "reviewer"}}


def pull(*checks: dict, number: int = 7, permission: str = "ADMIN", reviews: tuple = (), total: int = 0, **changes: object) -> dict:
    """An open pull request with nothing in the way, except for `changes`."""
    contexts = {"totalCount": total or len(checks), "nodes": checks}
    commit = {"committedDate": past(1200), "statusCheckRollup": {"contexts": contexts} if checks else None}
    return {
        "title": "Change", "url": f"https://github.com/o/r/pull/{number}", "isDraft": False, "baseRefName": "master",
        "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": None, "autoMergeRequest": None,
        "mergeQueueEntry": None, "repository": {"viewerPermission": permission},
        "latestOpinionatedReviews": {"nodes": reviews}, "commits": {"nodes": [{"commit": commit}]}, **changes,
    }


def landed(repo: str, number: int) -> dict:
    return {
        "title": "Done", "url": f"https://github.com/{repo}/pull/{number}", "mergedAt": past(101),
        "repository": {"nameWithOwner": repo},
    }


def gate(name: str, mine: bool = True) -> dict:
    return {"environment": {"name": name}, "current_user_can_approve": mine}


def open_pull(number: int, commit: str, draft: bool = False) -> dict:
    return {"number": number, "head": {"sha": commit}, "draft": draft}


class WhatWaitsTest(RepoTest):
    def show(
        self, *prs: dict, args: tuple = (), review: tuple = (), merged: tuple = (), more: int = 0, error: str = "",
        broken: str = "", named: str = "ADMIN", code: int = 0, **rest: list | str,
    ) -> str:
        """What the script prints. `rest` is what GitHub says about the runs that wait in repository a or b, the `gates`
        of those runs, the runs that are `held` in a because nobody has allowed them, and the open `pulls` of a."""
        answer = {"data": {
            "open": {"issueCount": len(prs) + more, "nodes": prs},
            "review": {"issueCount": len(review), "nodes": review},
            "merged": {"issueCount": len(merged), "nodes": merged},
            "viewer": {"repositories": {"nodes": [
                {"nameWithOwner": f"o/{name}", "viewerPermission": may} for name, may in (("a", "ADMIN"), ("b", "WRITE"), ("c", "READ"))
            ]}},
            "repo0": {"nameWithOwner": "o/a", "viewerPermission": named},
        }}
        if error:
            answer["errors"] = [{"message": error}]
        (self.tmp / "answer").write_text(broken or json.dumps(answer))
        for name in ("a", "b", "gates", "held", "pulls"):
            value = rest.get(name, [])
            (self.tmp / name).write_text(value if isinstance(value, str) else "".join(f"{json.dumps(entry)}\n" for entry in value))
        (self.tmp / "asked").write_text("")
        self.fake_cli("gh", f"""cd "{self.tmp}"; printf "%s\\n" "$@" >> asked
            case "$*" in
            *graphql*) cat answer; exit {1 if error or broken else 0} ;;
            "api --paginate repos/o/a/actions/runs/5/pending_deployments --jq .[]") file=gates ;;
            "api --paginate repos/o/a/actions/runs?per_page=100&status=waiting --jq .workflow_runs[]") file=a ;;
            "api --paginate repos/o/b/actions/runs?per_page=100&status=waiting --jq .workflow_runs[]") file=b ;;
            "api --paginate repos/o/a/actions/runs?per_page=100&status=action_required --jq .workflow_runs[]") file=held ;;
            "api --paginate repos/o/b/actions/runs?per_page=100&status=action_required --jq .workflow_runs[]") exit ;;
            "api --paginate repos/o/a/pulls?per_page=100 --jq .[]") file=pulls ;;
            *) echo "unexpected: $*" >&2; exit 1 ;;
            esac
            case "$(cat $file)" in HTTP*) cat $file >&2; exit 1 ;; esac
            cat $file""")
        done = self.run_cmd(SCRIPT, *args, cwd=self.tmp, code=code)
        self.said = done.stderr
        return done.stdout

    def test_each_pull_request_is_in_the_right_group_with_its_reason(self) -> None:
        green, red = check("Tests", "SUCCESS"), check("Tests", "FAILURE")
        replaced = check("Tests", "FAILURE", 90, run=1)
        moving = {"autoMergeRequest": {"enabledAt": past(5)}}
        for case, pr, group, reason in [
            ("green", pull(green, check("Docs", "SKIPPED", 25)), "Ready to merge", "green for 25 min"),
            ("green, reviewed later", pull(green, reviews=(review("APPROVED", 12),)), "Ready to merge", "green for 12 min"),
            ("without checks", pull(), "Ready to merge", "has no checks"),
            ("conflict", pull(green, mergeable="CONFLICTING", mergeStateStatus="DIRTY"), "Needs a repair", "conflicts with master"),
            ("behind", pull(green, mergeStateStatus="BEHIND"), "Needs a repair", "behind master"),
            ("failed", pull(red, mergeStateStatus="BLOCKED"), "Needs a repair", "failed: Tests"),
            ("timed out", pull(check("Tests", "TIMED_OUT")), "Needs a repair", "failed: Tests"),
            ("status failed", pull(status("ci/x", "ERROR")), "Needs a repair", "failed: ci/x"),
            ("optional", pull(red, mergeStateStatus="UNSTABLE"), "Needs a repair", "failed (not required): Tests"),
            ("failed again", pull(check("Tests", "SUCCESS", 90, run=1), red), "Needs a repair", "failed: Tests"),
            ("fixed by a second run", pull(green, replaced), "Ready to merge", "green for 30 min"),
            ("name that the second run does not have", pull(green, {**replaced, "name": "${{ x }}"}), "Ready to merge", "green for 30"),
            (
                "last check of the first run, started after the second run",
                pull(check("Tests", "IN_PROGRESS", 40), replaced, check("All", "FAILURE", 20, run=1)),
                "Checks are not done", "running for 40 min: Tests",
            ),
            ("same name elsewhere", pull(green, check("Tests", "FAILURE", 90, "Nightly")), "Needs a repair", "failed: Tests"),
            ("same workflow, other event", pull(green, check("Tests", "FAILURE", 90, event="x")), "Needs a repair", "failed: Tests"),
            (
                "from two apps without a workflow",
                pull(*({**ended, "checkSuite": {"id": app, "workflowRun": None}} for app, ended in (("a", replaced), ("b", green)))),
                "Needs a repair", "failed: Tests",
            ),
            (
                "started again, not running yet", pull({**check("Tests", "QUEUED"), "startedAt": None}, replaced),
                "Checks are not done", "queued for an unknown time: Tests",
            ),
            ("failed on its way", pull(red, **moving), "Needs a repair", "failed: Tests; auto-merge is on"),
            ("review", pull(green, reviews=(review("CHANGES_REQUESTED"),)), "Needs a repair", "reviewer asked for changes 50 min ago; last"),
            (
                "review before the last commit", pull(green, reviews=(review("CHANGES_REQUESTED", 60 * 30),)),
                "Needs a person", "reviewer asked for changes 30 h ago, before the last commit; last",
            ),
            ("no review yet", pull(green, reviewDecision="REVIEW_REQUIRED"), "Needs a person", "needs an approving review"),
            ("approval", pull(check("Deploy", "WAITING")), "Needs a person", "approval needed for 30 min: Deploy"),
            ("some rule", pull(green, mergeStateStatus="BLOCKED"), "Needs a person", "a rule of the repository blocks it"),
            (
                "some rule and auto-merge", pull(green, mergeStateStatus="BLOCKED", **moving),
                "Needs a person", "a rule of the repository blocks it, and no check or review says why; auto-merge is on",
            ),
            ("queued", pull(check("Tests", "QUEUED", 40), mergeStateStatus="BLOCKED"), "Checks are not done", "queued for 40 min: Tests"),
            ("two queued", pull(check("A", "QUEUED", 5), check("B", "QUEUED", 40)), "Checks are not done", "queued for 40 min: B, A"),
            ("running", pull(check("Tests", "IN_PROGRESS", 3)), "Checks are not done", "running for 3 min: Tests"),
            (
                "optional and running", pull(green, check("Slow", "IN_PROGRESS"), mergeStateStatus="UNSTABLE"),
                "Checks are not done", "running for 30 min (not required): Slow",
            ),
            ("status pending", pull(status("ci/x", "PENDING")), "Checks are not done", "running for 30 min: ci/x"),
            ("not started", pull(mergeStateStatus="BLOCKED"), "Checks are not done", "no check has started"),
            ("green just now", pull(green, **moving), "Will merge by itself", "auto-merge is on"),
            ("auto-merge", pull(check("Tests", "QUEUED"), **moving), "Will merge by itself", "queued for 30 min: Tests; auto-merge is on"),
            ("queue", pull(green, mergeQueueEntry={"position": 2}), "Will merge by itself", "place 2 in the merge queue"),
            ("not worked out", pull(green, mergeable="UNKNOWN"), "GitHub does not say yet", "ask again in a minute"),
            ("many checks", pull(green, total=105), "GitHub does not say yet", "5 more checks that this script did not see"),
            ("draft", pull(red, isDraft=True), "Drafts", "failed: Tests"),
            ("not ours", pull(green, permission="READ"), "Up to the maintainers", "green for 30 min"),
            ("not ours, no review yet", pull(permission="READ", reviewDecision="REVIEW_REQUIRED"), "Up to the maintainers", "needs an"),
            (
                "not ours, but our turn", pull(green, permission="READ", reviews=(review("CHANGES_REQUESTED"),)),
                "Needs a repair", "reviewer asked for changes",
            ),
            (
                "not ours, their turn", pull(green, permission="READ", reviews=(review("CHANGES_REQUESTED", 60 * 30),)),
                "Up to the maintainers", "reviewer asked for changes 30 h ago, before the last commit",
            ),
        ]:
            with self.subTest(case):
                heading, link, text = self.show(pr).strip().splitlines()
                self.assertTrue(heading.startswith(group), heading)
                self.assertEqual(link, "  https://github.com/o/r/pull/7  Change")
                self.assertTrue(text.strip().startswith(reason), text)
                self.assertTrue(text.endswith("; last commit 20 h ago"), text)

    def test_what_somebody_has_to_do_comes_first(self) -> None:
        running = pull(check("Tests", "IN_PROGRESS"), number=1)
        ready = pull(check("Tests", "SUCCESS"), number=2)
        shown = self.show(running, ready)
        self.assertLess(shown.index("pull/2"), shown.index("pull/1"))

    def test_long_lists_of_checks_are_cut(self) -> None:
        shown = self.show(pull(*(check(f"T{n}", "FAILURE") for n in range(5))))
        self.assertIn("failed: T0, T1, T2 and 2 more", shown)

    def test_what_landed_is_counted_for_each_repository(self) -> None:
        merged = (landed("o/a", 1), landed("o/b", 2), landed("o/b", 3))
        shown = self.show(merged=merged, args=("--merged", "24"))
        self.assertIn("No open pull requests, and nothing waits for you.", shown)
        self.assertIn("Landed in the last 24 h: 3\no/b: 2\n  https://github.com/o/b/pull/2  Done (1 h 41 min ago)\n", shown)
        self.assertLess(shown.index("o/b: 2"), shown.index("o/a: 1"))
        self.assertNotIn("Landed", self.show(merged=merged))

    def test_reviews_that_somebody_asked_for_are_shown(self) -> None:
        asked = {"title": "Theirs", "url": "https://github.com/o/r/pull/8", "createdAt": past(60 * 50), "author": {"login": "colleague"}}
        shown = self.show(review=(asked,))
        self.assertEqual(
            shown, "Waits for your review\n  https://github.com/o/r/pull/8  Theirs\n      by colleague, opened 2 days ago\n\n"
        )

    def test_approvals_are_shown_if_the_user_can_give_them(self) -> None:
        waiting = [{"id": 5, "name": "Release", "html_url": "https://example.com/5", "updated_at": past(60 * 80)}]
        shown = self.show(a=waiting, gates=[gate("signing"), gate("theirs", mine=False)])
        self.assertEqual(shown, "Waits for your approval\n  https://example.com/5  Release\n      signing, for 3 days\n\n")
        self.assertIn("nothing waits for you", self.show(a=waiting, gates=[gate("theirs", mine=False)]))

    def test_pull_requests_whose_checks_may_not_start_are_counted(self) -> None:
        held = [
            {"head_sha": "one", "created_at": past(60 * 80)}, {"head_sha": "two", "created_at": past(5)},
            {"head_sha": "no longer current", "created_at": past(60 * 24 * 90)},
        ]
        pulls = [open_pull(1, "one"), open_pull(2, "two"), open_pull(3, "started"), open_pull(4, "two", draft=True)]
        self.assertEqual(
            self.show(held=held, pulls=pulls),
            "Waits for your approval\n  https://github.com/o/a/pulls  Pull requests whose checks may not start yet: 2\n"
            "      #1, #2, for up to 3 days\n\n",
        )
        self.assertIn("nothing waits for you", self.show(held=held, pulls=[open_pull(3, "started")]))
        self.assertIn("#1, #2", self.show(held=held, pulls=pulls, args=("--repo", "o/a")))
        self.assertIn("nothing waits for you", self.show(held=held, pulls=pulls, args=("--repo", "o/a"), named="READ"))

    def test_a_repository_without_an_answer_about_approvals_is_named(self) -> None:
        self.assertIn("nothing waits for you", self.show(a="HTTP 404: Not Found"))
        self.assertNotIn("nothing waits", self.show(a="HTTP 502: Bad Gateway", code=1))
        self.assertIn("Not complete: no approvals from o/a: HTTP 502", self.said)
        self.show(b="{", code=1)
        self.assertIn("Not complete: no approvals from o/b: Asking GitHub failed", self.said)

    def test_an_error_after_the_first_request_about_approvals_is_told_and_loses_nothing(self) -> None:
        waiting = [{"id": 5, "name": "Release", "html_url": "https://example.com/5", "updated_at": past(5)}]
        for error in ("HTTP 404: Not Found", "HTTP 502: Bad Gateway"):
            with self.subTest(error):
                self.assertNotIn("nothing waits", self.show(a=waiting, gates=error, code=1))
                self.assertIn(f"Not complete: not all approvals from o/a: {error}", self.said)
                self.assertIn("signing, for 5 min", self.show(a=waiting, gates=[gate("signing")], held=error, code=1))
                self.assertIn(f"Not complete: not all approvals from o/a: {error}", self.said)

    def test_it_only_asks_for_the_repositories_that_it_was_given(self) -> None:
        self.show()
        self.assertNotIn("repo:", (self.tmp / "asked").read_text())
        self.show(args=("--repo", "o/a"))
        asked = (self.tmp / "asked").read_text()
        for search in ("sort:updated-desc author:@me", "user-review-requested:@me"):
            self.assertIn(f"{search} repo:o/a\n", asked)
        self.assertIn('repo0: repository(owner: "o", name: "a") { nameWithOwner viewerPermission }', asked)
        self.assertNotIn("repos/o/b/", asked)
        self.show(args=("--repo", "a"), code=2)

    def test_a_missing_answer_never_looks_like_nothing_to_do(self) -> None:
        for broken in ("", "{", '{"data": null}', '{"message": "Bad credentials"}'):
            with self.subTest(broken):
                self.assertEqual(self.show(broken=broken or " ", code=1), "")
                self.assertRegex(self.said, "^(GitHub did not answer|Asking GitHub failed)")
        self.assertEqual(self.show(error="Could not resolve to a Repository with the name 'o/x'.", code=1), "")
        self.assertIn("Not complete: Could not resolve", self.said)
        self.assertIn("pull/7", self.show(pull(), more=100, code=1))
        self.assertIn("Not complete: only 100 of 101 pull requests (open) are shown", self.said)


if __name__ == "__main__":
    import unittest

    unittest.main()
