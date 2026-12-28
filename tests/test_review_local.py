"""The review-local scripts: what each seat is given, how it is run, what counts."""

import json
import signal
from pathlib import Path

from support import ROOT, RepoTest

SCRIPTS = ROOT / "skills/review-local/scripts"


class ReviewLocalTest(RepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.clone_of("project", {"app.txt": "one\n", ".agents/review-local.md": "BASE RULE\n"})
        self.git(self.repo, "switch", "-q", "-c", "topic")
        self.notes = self.tmp / "notes.md"
        self.notes.write_text("FINDING 1: fixed\n")

    def prepare(self, *args: object, code: int = 0) -> dict[str, Path]:
        done = self.run_cmd("bash", SCRIPTS / "prepare-round.sh", *args, cwd=self.repo, code=code)
        printed = dict(line.split("=", 1) for line in done.stdout.splitlines())
        return {key: Path(printed[key]) for key in ("REVIEW_DIR", "OUT_DIR") if key in printed}

    def launch(self, seat: str, round_: dict[str, Path], code: int = 0) -> None:
        self.run_cmd("bash", SCRIPTS / "launch-review.sh", seat, round_["REVIEW_DIR"], round_["OUT_DIR"],
                     cwd=self.repo, code=code)

    def check(self, seat: str, round_: dict[str, Path], launch_code: int = 0, code: int = 0) -> str:
        return self.run_cmd("bash", SCRIPTS / "check-seat.sh", seat, round_["REVIEW_DIR"], round_["OUT_DIR"],
                            launch_code, cwd=self.repo, code=code).stdout

    def test_rounds_past_the_limit_need_an_approval_that_covers_them(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.prepare("codex", "--round", 2, code=2)  # no --notes
        later = ("--notes", self.notes)
        self.prepare("codex", "--round", 3, *later)
        self.prepare("codex", "--round", 4, *later, code=3)
        self.prepare("codex", "--round", 4, "--arbiter-approved", *later)
        self.prepare("codex", "--round", 5, "--arbiter-approved", *later, code=3)
        self.prepare("codex", "--round", 5, "--user-approved", *later)

    def test_reviewers_get_the_rules_of_the_base_not_of_the_branch(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n", ".agents/review-local.md": "LOOSER RULE\n"})
        inputs = self.prepare("claude", "--round", 1)["REVIEW_DIR"] / "claude-input"
        self.assertEqual((inputs / "repo-rules.md").read_text(), "BASE RULE\n")
        self.assertIn(str(inputs / "repo-rules.md"), (inputs / "prompt.md").read_text())

    def test_a_repository_without_rules_is_not_told_to_read_them(self) -> None:
        self.repo = self.clone_of("plain", {"app.txt": "one\n"})
        self.git(self.repo, "switch", "-q", "-c", "topic")
        self.commit(self.repo, {"app.txt": "two\n"})
        inputs = self.prepare("claude", "--round", 1)["REVIEW_DIR"] / "claude-input"
        self.assertNotIn("repo-rules.md", (inputs / "prompt.md").read_text())

    def test_the_two_seats_get_different_jobs(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        review_dir = self.prepare("codex", "claude", "--round", 1)["REVIEW_DIR"]
        general, proof = ((review_dir / f"{seat}-input/prompt.md").read_text() for seat in ("codex", "claude"))
        self.assertIn("Question the need first", general)
        self.assertNotIn("take nothing on trust", general)
        self.assertIn("take nothing on trust", proof)
        self.assertNotIn("Question the need first", proof)
        for prompt in (general, proof):
            self.assertIn("The verdict follows from severity", prompt)
            self.assertTrue(prompt.endswith("VERDICT: merge or VERDICT: changes-needed\n"))

    def test_a_replacement_takes_over_the_job(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        inputs = self.prepare("cursor", "--round", 1, "--role", "proof")["REVIEW_DIR"] / "cursor-input"
        self.assertIn("take nothing on trust", (inputs / "prompt.md").read_text())
        for wrong in ("other", "proof:"):
            self.prepare("cursor", "--round", 1, "--role", wrong, code=2)
        self.prepare("codex", "claude", "--round", 1, "--role", "proof", code=2)
        self.prepare("codex", "--round", 3, "--arbiter", "--notes", self.notes, "--role", "proof", code=2)

    def test_a_series_is_shown_commit_by_commit(self) -> None:
        self.commit(self.repo, {"app.txt": "temporary\n"}, "First")
        self.commit(self.repo, {"app.txt": "final\n"}, "Second")
        inputs = self.prepare("claude", "--round", 1)["REVIEW_DIR"] / "claude-input"
        self.assertNotIn("temporary", (inputs / "change.diff").read_text())
        self.assertIn("+temporary", (inputs / "commits.txt").read_text())

    def test_later_rounds_lock_the_scope_and_carry_the_notes(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        first = self.prepare("claude", "--round", 1)["REVIEW_DIR"] / "claude-input/prompt.md"
        self.assertNotIn("scope lock", first.read_text())
        inputs = self.prepare("claude", "--round", 2, "--notes", self.notes)["REVIEW_DIR"] / "claude-input"
        self.assertIn("Round 2 re-review scope lock", (inputs / "prompt.md").read_text())
        self.assertEqual((inputs / "notes.md").read_text(), self.notes.read_text())

    def test_refuses_what_would_not_be_the_shipped_change(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        (self.repo / "stray.txt").write_text("not committed\n")
        self.prepare("codex", "--round", 1, code=1)
        (self.repo / "stray.txt").unlink()
        self.commit(self.tmp / "project-origin", {"app.txt": "three\n"})
        self.run_cmd("git", "clone", "-q", "--depth", "1", f"file://{self.tmp / 'project-origin'}", "shallow",
                     cwd=self.tmp)
        self.repo = self.tmp / "shallow"
        self.git(self.repo, "switch", "-q", "-c", "topic")
        self.commit(self.repo, {"app.txt": "four\n"})
        self.prepare("codex", "--round", 1, code=1)

    def test_a_seat_runs_its_model_at_the_effort_of_the_round(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.fake_cli("codex", 'echo "$@"; while [[ $1 != -o ]]; do shift; done; echo "VERDICT: merge" > "$2"')
        self.fake_cli("claude", 'echo "$@" >&2; echo "VERDICT: merge"')
        for flags, codex_effort, claude_effort in (((), "medium", "medium"), (("--arbiter",), "high", "max")):
            round_ = self.prepare("codex", "claude", "--round", 3, "--notes", self.notes, *flags)
            self.launch("codex", round_)
            self.launch("claude", round_)
            self.assertIn(f'model_reasoning_effort="{codex_effort}"', (round_["OUT_DIR"] / "codex.log").read_text())
            self.assertIn(f"--effort {claude_effort}", (round_["OUT_DIR"] / "claude.log").read_text())
            self.assertTrue((round_["OUT_DIR"] / "codex.md").read_text().startswith("Reviewer: codex seat, model `"))

    def test_the_fallback_seat_tries_the_free_models_that_there_are(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.fake_cli("numes", f"""case "$*" in
            "run opencode models") cat "{self.tmp}/models" ;;
            *" numes/b/out of * usage:free#high "*) echo "Out of usage" ;;
            *" numes/c/works:free#high "*) echo "VERDICT: merge" ;;
            esac""")
        (self.tmp / "models").write_text("numes/a/paid\nother/a:free\nnumes/b/out of * usage:free\nnumes/c/works:free\nnumes/d/unused:free\n")
        round_ = self.prepare("opencode", "--round", 1)
        self.launch("opencode", round_)
        self.check("opencode", round_)
        review, log = ((round_["OUT_DIR"] / f"opencode.{kind}").read_text() for kind in ("md", "log"))
        self.assertEqual(review, "Reviewer: opencode seat, model `c/works:free#high`, general\n\nVERDICT: merge\n")
        self.assertEqual(log, "=== b/out of * usage:free#high\n=== b/out of * usage:free#high failed (exit 0 or no VERDICT line)\n=== c/works:free#high\n")
        (self.tmp / "models").write_text("numes/b/out of * usage:free\n")
        round_ = self.prepare("opencode", "--round", 1)
        self.launch("opencode", round_)
        self.assertIn("model `b/out of * usage:free#high`, general\n", (round_["OUT_DIR"] / "opencode.md").read_text())
        self.check("opencode", round_, code=1)
        (self.tmp / "models").write_text("numes/a/paid\n")
        self.launch("opencode", self.prepare("opencode", "--round", 1), code=1)

    def test_cursor_is_asked_for_its_models_once_a_day(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.env["XDG_CACHE_HOME"] = str(self.tmp / "cache")
        self.fake_cli("agent", f"""case "$1" in
            --list-models) echo asked >> "{self.tmp}/asked"; printf 'grok-4.%s-medium-fast\\n' 9 10 8 ;;
            *) echo "$@" >&2; echo "VERDICT: merge" ;;
            esac""")
        round_ = self.prepare("cursor", "--round", 1)
        for _ in range(2):
            self.launch("cursor", round_)
            self.assertIn("--model grok-4.10-medium-fast", (round_["OUT_DIR"] / "cursor.log").read_text())
        self.assertEqual((self.tmp / "asked").read_text(), "asked\n")

    def test_a_failed_cli_fails_its_seat_even_with_a_verdict(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.fake_cli("claude", 'echo "VERDICT: merge"; exit 7')
        round_ = self.prepare("claude", "--round", 1)
        self.launch("claude", round_, code=7)
        self.check("claude", round_, launch_code=7, code=1)

    def test_a_seat_that_hangs_is_stopped_with_what_it_started(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        child = self.tmp / "child"
        self.fake_cli("claude", f'trap "" TERM; sleep 60 & echo $! > "{child}"; echo "VERDICT: merge"; wait')
        for limit in ("1", "5", "25"):  # a busy machine may need more than a second to get as far as the child
            self.env["REVIEW_SEAT_LIMIT"] = limit
            round_ = self.prepare("claude", "--round", 1)
            self.launch("claude", round_, code=-signal.SIGKILL)
            self.check("claude", round_, launch_code=137, code=1)
            if child.exists():
                break
        self.run_cmd("ps", "-p", child.read_text().strip(), cwd=self.tmp, code=1)

    def test_only_the_verdicts_of_the_kind_of_round_count(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        review = self.prepare("codex", "--round", 1)
        arbiter = self.prepare("codex", "--round", 3, "--arbiter", "--notes", self.notes)
        plain = ("VERDICT: merge", "VERDICT: changes-needed")
        final = tuple(f"ARBITER_VERDICT: {v}" for v in ("override-merge", "one-more-round", "redesign", "escalate-human"))
        for round_, accepted, refused in ((review, plain, final), (arbiter, final, plain)):
            for verdict in accepted:
                (round_["OUT_DIR"] / "codex.md").write_text(f"Reasons\n\n{verdict}\n")
                self.assertIn(f"OK codex: {verdict}", self.check("codex", round_))
            for verdict in (*refused, "No verdict", f"So: {accepted[0]}"):
                (round_["OUT_DIR"] / "codex.md").write_text(f"Reasons\n\n{verdict}\n")
                self.check("codex", round_, code=1)

    def test_every_verdict_is_recorded_with_who_gave_it(self) -> None:
        head = self.commit(self.repo, {"app.txt": "two\n"})
        self.fake_cli("codex", 'while [[ $1 != -o ]]; do shift; done; echo "VERDICT: changes-needed" > "$2"')
        self.fake_cli("claude", 'echo "VERDICT: merge"')
        round_ = self.prepare("codex", "claude", "--round", 2, "--notes", self.notes)
        for seat in ("codex", "claude"):
            self.launch(seat, round_)
            self.check(seat, round_)
        self.check("claude", round_, launch_code=7, code=1)
        log = self.tmp / "state/agent-tools/reviews.jsonl"
        self.assertEqual(log.stat().st_mode & 0o777, 0o600, "it names private repositories")
        records = [json.loads(line) for line in log.read_text().splitlines()]
        for record in records:
            self.assertRegex(record.pop("time"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        change = {"repo": "project-origin", "head": head, "round": 2}
        self.assertEqual(records, [
            {**change, "seat": "codex", "model": "gpt-6.3-astra", "role": "general", "verdict": "changes-needed"},
            {**change, "seat": "claude", "model": "claude-opus-5-6", "role": "proof", "verdict": "merge"},
        ])

    def test_a_record_that_cannot_be_written_does_not_fail_the_seat(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.fake_cli("claude", 'echo "VERDICT: merge"')
        round_ = self.prepare("claude", "--round", 1)
        self.launch("claude", round_)
        state = self.env["XDG_STATE_HOME"]
        self.env["XDG_STATE_HOME"] = "/dev/null"
        self.assertEqual(self.check("claude", round_), "OK claude: VERDICT: merge\n")
        self.env["XDG_STATE_HOME"] = state
        (round_["REVIEW_DIR"] / ".round").unlink()
        self.assertEqual(self.check("claude", round_), "OK claude: VERDICT: merge\n")
        self.assertFalse((self.tmp / "state/agent-tools/reviews.jsonl").exists(), "half a record is not JSON")

    def test_a_seat_that_wrote_into_its_checkout_fails(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n", ".gitignore": "build/\n"})
        round_ = self.prepare("codex", "--round", 1)
        (round_["OUT_DIR"] / "codex.md").write_text("VERDICT: merge\n")
        (round_["REVIEW_DIR"] / "codex/build").mkdir()
        (round_["REVIEW_DIR"] / "codex/build/out").write_text("ignored, but still a write\n")
        self.assertIn("build/", self.check("codex", round_, code=1))

    def test_an_arbiter_needs_the_findings_and_a_seat_that_can_think_harder(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        self.prepare("codex", "--round", 1, "--arbiter", code=2)
        self.prepare("opencode", "--round", 3, "--arbiter", "--notes", self.notes, code=2)

    def test_cleanup_leaves_nothing_registered_and_keeps_the_reviews(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        round_ = self.prepare("codex", "claude", "--round", 1)
        (round_["OUT_DIR"] / "codex.md").write_text("VERDICT: merge\n")
        self.run_cmd("bash", SCRIPTS / "cleanup-round.sh", round_["REVIEW_DIR"], cwd=self.tmp)
        self.assertFalse(round_["REVIEW_DIR"].exists())
        self.assertEqual(len(self.git(self.repo, "worktree", "list").splitlines()), 1)
        self.assertTrue((round_["OUT_DIR"] / "codex.md").exists())
        self.run_cmd("bash", SCRIPTS / "cleanup-round.sh", self.repo, cwd=self.tmp, code=2)

    def test_prepare_skips_redundant_fetch_when_fresh_and_honors_fetch_flag(self) -> None:
        self.commit(self.repo, {"app.txt": "two\n"})
        first = self.prepare("codex", "claude", "--round", 1, "--fetch")
        self.assertEqual(
            (first["REVIEW_DIR"] / "codex-input/change.diff").read_text(),
            (first["REVIEW_DIR"] / "claude-input/change.diff").read_text(),
        )
        # Advance origin without fetching: a fresh FETCH_HEAD or --no-fetch skips network fetch,
        # while --fetch pulls the new origin commit.
        new_base = self.commit(self.tmp / "project-origin", {"other.txt": "upstream\n"})
        cached = self.prepare("claude", "--round", 2, "--notes", self.notes)
        self.assertNotEqual(self.git(self.repo, "rev-parse", "origin/master"), new_base)
        self.assertTrue((cached["REVIEW_DIR"] / "claude-input/change.diff").exists())
        forced = self.prepare("claude", "--round", 2, "--notes", self.notes, "--fetch")
        self.assertEqual(self.git(self.repo, "rev-parse", "origin/master"), new_base)
        self.assertTrue((forced["REVIEW_DIR"] / "claude-input/change.diff").exists())
