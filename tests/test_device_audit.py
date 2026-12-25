"""device_audit.py: says what an export covers and what is missing in it, and finds rows by the user's own names."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from support import ROOT, RepoTest

SCRIPT = ROOT / "skills/whitenoise-reader/scripts/device_audit.py"
PHONE, MAC = "aa11" * 8, "bb22" * 8
RUN, LATER = "c3" * 16, "d4" * 16
GROUP = "e5f6" * 16


def at(time: str) -> int:
    return int(datetime.fromisoformat(f"2026-12-04T{time}+00:00").timestamp() * 1000)


def row(seq: int, time: str, kind: str, account: str = PHONE, session: str = RUN, group: str | None = None, **event: object) -> dict:
    """One line of an audit file. All numbers of the envelope are strings there."""
    return {
        "schema_version": "marmot-forensics-audit/v5", "source_ref": account, "session_id": session, "seq": str(seq),
        "wall_time_ms": str(at(time)), "mono_us": "1", "producer": {"platform": "ios"}, "group_ref": group,
        "event": {"type": kind, **event},
    }


def run(start: str, end: str, build: str = "1.0+7", session: str = RUN, account: str = PHONE, member: str = "0a" * 16) -> list[dict]:
    """A session that begins, says where it runs, and stops."""
    about = {"app_version": build, "platform": "ios", "hardware_model": "iPhone17,2", "local_member_ref": member}
    return [
        row(1, start, "recording_session_started", account, session),
        row(2, start, "source_context", account, session, source=about),
        row(3, end, "recording_session_stopped", account, session),
    ]


def damaged(whole: object):
    """The same with something odd in one place, for every place in it."""
    yield from (None, True, 10**30, float("inf"), "x", [], [[]], {"x": 1})
    if isinstance(whole, dict):
        yield from ({**whole, name: odd} for name, part in whole.items() for odd in damaged(part))
    if isinstance(whole, list):
        yield from ([odd] for odd in damaged(whole[0]))


class DeviceAuditTest(RepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.env["TZ"] = "Asia/Tokyo"  # all times are UTC, wherever the reader sits

    def file(self, name: str, *rows: dict | str) -> Path:
        path = self.tmp / name
        path.write_text("".join((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in rows))
        return path

    def zip(self, name: str, **files: tuple) -> Path:
        path = self.tmp / name
        with zipfile.ZipFile(path, "w") as archive:
            for member, rows in files.items():
                archive.write(self.file("member", *rows), f"white-noise-audit-logs/{member}.jsonl")
        return path

    def ask(self, command: str, *args: object, code: int = 0) -> str:
        """What the script prints, first the result and then the notes."""
        done = self.run_cmd(SCRIPT, command, *args, cwd=self.tmp, code=code)
        self.assertNotIn("Traceback", done.stderr)
        return done.stdout + done.stderr

    # overview

    def test_overview_says_what_the_export_covers_and_how_much_of_each_build(self) -> None:
        export = self.zip("x.zip", old=run("07:00:00", "07:00:20"), new=run("08:00:00", "08:03:45", "1.1+8", LATER))
        text = self.ask("overview", export)
        self.assertIn(f"account {PHONE}  local_member_ref {'0a' * 16}\n  device    ios iPhone17,2\n", text)
        self.assertIn("covers    2026-12-04 07:00:00 to 2026-12-04 08:03:45 UTC, 6 rows", text)
        self.assertIn("build     1.0+7: 12-04 07:00:00 to 12-04 07:00:20, sessions 1, 20.0s in all", text)
        self.assertIn("build     1.1+8: 12-04 08:00:00 to 12-04 08:03:45, sessions 1, 3m45s in all", text)
        self.assertIn("sessions  1 under 30 s, 1 under 5 min, 0 longer", text)
        self.assertNotIn("look at", text)

    def test_overview_keeps_the_accounts_of_one_device_apart(self) -> None:
        export = self.zip("x.zip", a=run("07:00:00", "07:00:01"), b=run("07:00:00", "07:00:01", account=MAC, member="0b" * 16))
        text = self.ask("overview", export)
        self.assertIn(f"account {PHONE}  local_member_ref {'0a' * 16}\n", text)
        self.assertIn(f"account {MAC}  local_member_ref {'0b' * 16}\n", text)
        self.assertEqual(text.count("3 rows"), 2)

    def test_overview_says_which_accounts_are_one_person_and_what_each_file_gave(self) -> None:
        phone, mac = self.file("phone", *run("07:00:00", "07:00:01")), self.file("mac", *run("07:00:00", "07:00:01", account=MAC)[:2])
        text = self.ask("overview", phone, mac)
        self.assertIn(f"local_member_ref {'0a' * 16}, the same person as {MAC[:8]}\n", text)
        self.assertIn(f"local_member_ref {'0a' * 16}, the same person as {PHONE[:8]}\n", text)
        self.assertRegex(text, rf"rows from\n +3  {phone}\n +2  {mac}\n")
        unknown = self.file("unknown", row(4, "07:00:00", "sync_drain"), row(4, "07:00:00", "sync_drain", MAC))
        self.assertNotIn("the same person", self.ask("overview", unknown))

    def test_at_most_five_other_devices_are_named_and_the_rest_counted(self) -> None:
        devices = [f"{n:08x}" * 4 for n in range(1, 8)]
        rows = [one for device in devices for one in run("07:00:00", "07:00:01", account=device)]
        known = row(4, "07:00:00", "sync_drain", devices[0], group=GROUP)
        named = [f", the same person as {device[:8]}" for device in devices[1:]]
        self.assertIn(f"{'0a' * 16}{''.join(named[:5])} and 1 more\n", self.ask("overview", self.file("seven", *rows)))
        self.assertIn(f"{'0a' * 16}{''.join(named[:5])}\n", self.ask("overview", self.file("six", *rows[:-3])))
        named = [f"  [{device[:8]}, the same person, has no row about it]" for device in devices[1:]]
        self.assertIn(f"07:00:00{''.join(named[:5])}  [and 1 more]\n", self.ask("groups", self.file("seven", *rows, known)))
        self.assertIn(f"07:00:00{''.join(named[:5])}\n", self.ask("groups", self.file("six", *rows[:-3], known)))

    def test_overview_gathers_the_rows_that_report_a_problem(self) -> None:
        text = self.ask("overview", self.file(
            "a", *run("07:00:00", "07:00:01"),
            *(row(n + 20, f"07:00:0{n}", "ingest_error", error_kind="storage") for n in (2, 3, 1)),
            row(6, "07:00:04", "subscription_refused", refusals=[{"refusal_category": "auth_required"}]),
            row(7, "07:00:05", "welcome_withdrawn", reason="expired"),
            row(8, "07:00:06", "epoch_state_changed", new_state="unrecoverable", reason="hydrate_unrecoverable_group"),
            row(9, "07:00:07", "publish_failure"),
            row(10, "07:00:08", "epoch_state_changed", new_state="stable", reason="hydrate_stable_group"),
        ))
        self.assertIn(
            "  problems  ingest_error: storage 3 (last 12-04 07:00:03), subscription_refused: auth_required 1 (last 12-04 07:00:04),"
            " welcome_withdrawn: expired 1 (last 12-04 07:00:05), epoch_state_changed: unrecoverable 1 (last 12-04 07:00:06),"
            " publish_failure: no reason given 1 (last 12-04 07:00:07)\n",
            text,
        )
        self.assertNotIn("problems", self.ask("overview", self.file("b", *run("07:00:00", "07:00:01"))))

    def test_rows_that_two_exports_share_count_once(self) -> None:
        rows = run("07:00:00", "07:00:01")
        first, both = self.zip("x.zip", a=rows), self.zip("y.zip", a=rows + run("08:00:00", "08:00:01", session=LATER))
        text = self.ask("overview", first, both, first)
        self.assertIn("UTC, 6 rows", text)
        self.assertIn("6 rows are in more than one file and count once", text)
        self.assertRegex(text, rf"rows from\n +3  {first}\n +3  {both}\n")

    def test_two_versions_of_a_row_both_count_and_are_named(self) -> None:
        first = self.file("first", *run("07:00:00", "07:00:09"), row(4, "07:00:05", "publish_outcome", outcome="accepted"))
        second = self.file("second", row(4, "07:00:05", "publish_outcome", outcome="failed"))
        for paths in (first, second), (second, first):
            text = self.ask("rows", "--kind", "publish_outcome", *paths)
            self.assertIn("outcome=accepted", text)
            self.assertIn("outcome=failed", text)
            self.assertIn(f"files disagree about a row, every version counts: {PHONE[:8]} {RUN[:8]}:4\n", text)
            self.assertIn("UTC, 5 rows", self.ask("overview", *paths))
        many = [row(n, "07:00:05", "publish_outcome", outcome=outcome) for n in range(1, 11) for outcome in ("a", "b", "c")]
        text = self.ask("rows", self.file("many", *many))
        self.assertIn(f"{RUN[:8]}:7, {PHONE[:8]} {RUN[:8]}:8 and 2 more\n", text)

    def test_another_spelling_of_a_row_is_the_same_row(self) -> None:
        one = row(4, "07:00:05", "publish_outcome", outcome="accepted")
        text = self.ask("overview", self.file("a", one, {**dict(reversed(one.items())), "seq": 4}))
        self.assertIn("1 rows are in more than one file and count once", text)
        self.assertNotIn("disagree", text)

    def test_overview_names_what_is_missing(self) -> None:
        cut, hole = run("07:00:00", "07:00:09"), run("08:00:00", "08:00:09", session=LATER)
        text = self.ask("overview", self.file("a", *cut[1:2], hole[0], hole[1], {**hole[2], "seq": "9"}))
        self.assertIn(f"session {RUN[:8]} from 12-04 07:00:00: its beginning is not in the files; no stop row", text)
        self.assertIn(f"session {LATER[:8]} from 12-04 08:00:00: rows 3-8 are missing\n", text)

    def test_the_last_session_may_be_open(self) -> None:
        self.assertNotIn("no stop row", self.ask("overview", self.file("a", *run("07:00:00", "07:00:09")[:2])))

    def test_the_order_of_files_and_rows_does_not_matter(self) -> None:
        first, last = run("07:00:00", "07:00:09"), run("08:00:00", "08:00:09", session=LATER)[:2]
        text = self.ask("overview", self.file("a", *last[::-1], *first[::-1]))
        self.assertIn("covers    2026-12-04 07:00:00 to 2026-12-04 08:00:00 UTC", text)
        self.assertNotIn("look at", text)
        text = self.ask("sessions", self.file("a", *last, *first[::-1]))
        self.assertLess(text.index(RUN[:8]), text.index(LATER[:8]))
        self.assertIn("longest pause   9.0s from 07:00:00", text)

    def test_overview_shows_failures_of_the_recorder(self) -> None:
        health = {"write_failures": 2, "flush_failures": 0, "serialization_failures": 0}
        whole = self.ask("overview", self.file("a", *run("07:00:00", "07:00:09"), row(4, "07:00:09", "recorder_health", **{**health, "write_failures": 0})))
        self.assertNotIn("recorder  ", whole)
        text = self.ask("overview", self.file("b", *run("07:00:00", "07:00:09"), row(4, "07:00:09", "recorder_health", **health)))
        self.assertIn("recorder  write_failures 2: rows are missing", text)

    def test_what_every_start_writes_is_counted_apart(self) -> None:
        rows = [
            row(4, "07:00:00", "epoch_state_changed", group=GROUP, reason="hydrate_stable_group"),
            row(5, "07:00:00", "group_baseline", group=GROUP, reason="opened"),
            row(6, "07:00:00", "epoch_state_changed", group=GROUP, reason="publish_confirmed"),
        ]
        text = self.ask("overview", self.file("a", *run("07:00:00", "07:00:09"), *rows))
        self.assertIn("start-up rows 2", text)
        self.assertIn("epoch_state_changed 1", text)
        self.assertIn("groups    1 appear in rows", text)

    # other files

    def test_files_without_audit_rows_are_named_and_mac_leftovers_are_not(self) -> None:
        old = {**row(4, "07:00:00", "sync_drain"), "schema_version": "marmot-forensics-audit/v4"}
        export = self.zip("x.zip", audit=run("07:00:00", "07:00:01"), dictation=("a", "", "b"), old=(old,))
        with zipfile.ZipFile(export, "a") as archive:
            archive.writestr("__MACOSX/._audit.jsonl", b"\x00\x05\n\x16")
        text = self.ask("overview", export)
        self.assertIn("UTC, 3 rows", text)
        self.assertIn("rows: dictation.jsonl (2 lines), old.jsonl (1 lines)\n", text)
        self.assertNotIn("._", text)

    def test_a_damaged_row_does_not_stop_the_others(self) -> None:
        good = row(4, "07:00:00", "sync_drain")
        damaged = [{**good, "source_ref": None}, {**good, "session_id": {}}, {**good, "event": {"type": 5}}]
        damaged += [{**good, "group_ref": wrong} for wrong in (7, 0, False, [], {})]
        text = self.ask("overview", self.file("a", *damaged, "[" * 1_000_000, *run("07:00:00", "07:00:01")))
        self.assertIn("UTC, 3 rows", text)
        self.assertIn("rows: a (9 lines)\n", text)

    def test_whatever_stands_in_a_field_the_other_rows_are_read(self) -> None:
        rows = [odd for good in (
            row(4, "07:00:00", "source_context", source={"app_version": "1.0+7", "platform": "ios", "local_member_ref": "0a" * 16}),
            row(4, "07:00:00", "recorder_health", write_failures=1),
            row(4, "07:00:00", "send_refused", refusals=[{"refusal_category": "stale"}]),
            row(4, "07:00:00", "group_context", group=GROUP, context={"epoch": "1", "member_count": 2}),
            row(4, "07:00:00", "human_action", record_context={"human_action": {"origin": "user", "action": "send"}}),
        ) for odd in damaged(good)]
        for number, odd in enumerate(rows):  # each from another device, so that none hides another
            if isinstance(odd, dict) and odd.get("source_ref") == PHONE:
                odd["source_ref"] = f"{number:032x}"
        file = self.file("a", *rows, row(4, "07:00:00", "sync_drain", MAC, group=GROUP))
        for command in ("overview", "builds", "groups", "sessions", "rows"):
            with self.subTest(command):
                self.assertIn(MAC[:8], self.ask(command, file, *(("--limit", 0) if command == "rows" else ())))

    def test_an_endless_line_in_an_archive_does_not_fill_the_memory(self) -> None:
        export = self.zip("x.zip", audit=run("07:00:00", "07:00:01"))
        with zipfile.ZipFile(export, "a", zipfile.ZIP_DEFLATED, compresslevel=1) as archive, archive.open("one-line", "w") as line:
            for _ in range(256):
                line.write(b"a" * (1 << 20))
        with subprocess.Popen([SCRIPT, "overview", export], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as process:
            text = process.stdout.read()
            _, status, used = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
        self.assertIn("UTC, 3 rows", text)
        self.assertLess(used.ru_maxrss * (1 if sys.platform == "darwin" else 1024), 128 << 20)

    def test_work_and_output_grow_with_the_file_and_not_faster(self) -> None:
        """Whatever compares everything with everything needs more than ten seconds or 20 MB for these files."""
        def many(count: int, *rows: dict) -> Path:
            path, text = self.tmp / str(count), "".join(json.dumps(one) + "\n" for one in rows)
            path.write_text("".join(text.replace("#", f"{n:08x}") for n in range(count)))
            return path

        def ask(task: tuple[str, Path]) -> str:
            limits = 'ulimit -t 10 && "$0" "$@" | head -c 20000000'
            return self.run_cmd("bash", "-c", limits, SCRIPT, *task, cwd=self.tmp).stdout

        versions = many(100_000, row(4, "07:00:00", "sync_drain", detail="#"))
        devices = many(
            20_000, row(1, "07:00:00", "source_context", "#" * 4, source={"local_member_ref": "0a" * 16}),
            row(2, "07:00:00", "sync_drain", "#" * 4, group="#" * 8), row(3, "07:00:00", "sync_drain", "#" * 4, group=GROUP),
        )
        builds = many(
            30_000, row(1, "07:00:00", "source_context", session="#" * 4, source={"app_version": "1.0+#"}),
            row(2, "07:00:00", "kind_#", session="#" * 4),
        )
        with builds.open("a") as file:
            wide = {"app_version": "9" * 100_000}
            rows = [row(1, "07:00:00", "source_context", MAC, source=wide), *(row(n, "07:00:00", f"k{n}", MAC) for n in range(2, 900))]
            file.writelines(json.dumps(one) + "\n" for one in rows)
        with ThreadPoolExecutor() as pool:
            tasks = ("overview", versions), ("overview", devices), ("groups", devices), ("overview", builds), ("builds", builds)
            of_versions, of_devices, of_groups, of_builds, table = pool.map(ask, tasks)
        self.assertIn("UTC, 100000 rows", of_versions)
        self.assertEqual(of_devices.count(" and 19994 more\n"), 20_000)
        self.assertEqual(of_groups.count("  [and 19994 more]\n"), 20_000)
        self.assertEqual(of_groups.count("\n"), 40_000)
        self.assertEqual(of_builds.count("  build     1.0+"), 30_000)
        self.assertIn("  30000 builds and 30001 kinds are too many for a table, so name fewer files\n", table)
        self.assertEqual(table.count("\n  k"), 898)
        self.assertLess(len(table), 200_000)

    def test_more_than_a_gigabyte_is_refused(self) -> None:
        large = self.file("large", *run("07:00:00", "07:00:01"))
        os.truncate(large, (1 << 30) + 1)  # zeros that take no room on the disk
        text = self.ask("overview", large, code=1)
        self.assertEqual(text, "cannot read everything: there is more than 1 GiB in these files, so name only those that you need\n")

    def test_a_folder_and_a_file_with_any_name_will_do(self) -> None:
        (self.tmp / "logs").mkdir()
        self.file("logs/audit-v5.jsonl-2.json", *run("07:00:00", "07:00:01"))
        self.file("logs/._audit-v5.jsonl-2.json", "left by a Mac")
        text = self.ask("overview", self.tmp / "logs")
        self.assertIn("UTC, 3 rows", text)
        self.assertNotIn("._", text)
        self.assertIn("UTC, 3 rows", self.ask("overview", self.tmp / "logs/audit-v5.jsonl-2.json"))

    def test_every_command_explains_the_filters(self) -> None:
        for command in ("overview", "builds", "groups", "sessions", "rows"):
            self.assertIn("--group also takes an MLS group ID", self.ask(command, "--help"))

    def test_an_export_without_a_row_is_an_error(self) -> None:
        self.assertIn("no audit rows found", self.ask("overview", self.file("a", "[]", "3", {**row(1, "07:00:00", ""), "event": {}}), code=1))
        self.assertIn("cannot read everything", self.ask("rows", self.tmp / "none", code=1))
        for packing, start in (zipfile.ZIP_STORED, b"{"), (zipfile.ZIP_DEFLATED, b"\xff"):
            damaged = self.tmp / f"{packing}.zip"
            with zipfile.ZipFile(damaged, "w", packing) as archive:
                archive.writestr("a", json.dumps(run("07:00:00", "07:00:01")[0]))
            data = bytearray(damaged.read_bytes())
            data[31:33] = start * 2  # the member's own bytes begin at 31: its header has 30 and its name one
            damaged.write_bytes(data)
            self.assertIn("cannot read everything", self.ask("overview", damaged, code=1))
        data[data.index(b"PK\1\2") + 8] |= 1  # needs a password
        damaged.write_bytes(data)
        self.assertIn("password required", self.ask("overview", damaged, code=1))

    # builds

    def test_builds_compares_by_the_time_that_each_build_ran(self) -> None:
        drains = [row(n, "07:00:30", "sync_drain") for n in range(4, 10)] + [row(n, "08:00:30", "sync_drain", session=LATER) for n in (4, 5, 6)]
        rows = [*run("07:00:00", "07:02:00"), *run("08:00:00", "08:00:30", "1.1+8", LATER), *drains, row(4, "09:00:00", "sync_drain", session="ee" * 16)]
        text = self.ask("builds", self.file("a", *rows))
        for line in (
            r"rows \(per minute\) +1\.0\+7 +1\.1\+8 +unknown build", r"sessions +1 +1 +1", r"minutes in sessions +2\.0 +0\.5 +0\.0",
            r"sync_drain +6 \(3\.0\) +3 \(6\.0\) +1", r"recording_session_stopped +1 \(0\.5\) +1 \(2\.0\) +0",
        ):
            self.assertRegex(text, rf"(?m)^  {line}$")
        self.assertEqual(self.ask("builds", self.file("b", *run("07:00:00", "07:00:01"), *run("07:00:00", "07:00:01", account=MAC))).count("account"), 2)

    # groups

    def group_rows(self, account: str, group: str, *, first: int = 10, epoch: int = 5) -> list[dict]:
        """A start with the group, and an hour later one commit."""
        context = {"epoch": epoch, "member_count": 4, "admin_count": 1, "required_app_component_count": 7}
        return [
            row(first, "07:00:00", "epoch_state_changed", account, group=group, new_state="seeded", reason="hydrate_seed_group", epoch=epoch),
            row(first + 1, "07:00:00", "epoch_state_changed", account, group=group, new_state="stable", reason="hydrate_stable_group", epoch=epoch),
            row(first + 2, "07:00:00", "group_context", account, group=group, reason="hydrate_stable_group", context=context),
            row(first + 3, "07:00:00", "group_baseline", account, group=group, reason="opened", epoch=str(epoch), member_count=3),
            row(first + 4, "08:00:00", "human_action", account, group=group, action="epoch_changed", from_epoch=epoch, to_epoch=epoch + 2),
        ]

    def test_groups_shows_what_each_account_knows_about_a_group(self) -> None:
        other = "0b" * 16
        export = self.zip(
            "x.zip", a=[*self.group_rows(PHONE, GROUP)[::-1], *run("07:00:00", "07:00:01")],
            b=[*self.group_rows(MAC, GROUP, epoch=6)[:2], *run("07:00:00", "07:00:01", account=MAC, member=other)],
        )
        self.assertEqual(
            self.ask("groups", export),
            f"{GROUP[:8]} {PHONE[:8]}  epoch 5 to 7, stable, 4 devices, 3 accounts, 1 admins, 7 required components, 1 rows, last 12-04 08:00:00\n"
            f"{GROUP[:8]} {MAC[:8]}  epoch 6, stable, 0 rows, last 12-04 07:00:00\n",
        )

    def test_groups_tells_a_group_that_was_left_from_one_that_was_not_opened(self) -> None:
        left = row(20, "07:00:00", "epoch_state_changed", group="1a" * 32, new_state="stable", reason="hydrate_removed_group", epoch=3)
        named = row(21, "07:00:00", "recovery_runner_fetched", group="2b" * 32)
        text = self.ask("groups", self.file("a", *self.group_rows(PHONE, GROUP)[:1], left, named))
        self.assertIn("1a1a1a1a aa11aa11  epoch 3, removed, 0 rows", text)
        self.assertIn("2b2b2b2b aa11aa11  epoch unknown, not opened, 1 rows", text)
        self.assertIn(f"{GROUP[:8]} aa11aa11  epoch 5, not opened, 0 rows", text)

    def test_groups_marks_a_group_that_another_device_of_the_person_does_not_have(self) -> None:
        third = "cc33" * 8
        export = self.file(
            "a", *run("07:00:00", "07:00:01"), *run("07:00:00", "07:00:01", account=MAC), *run("07:00:00", "07:00:01", account=third, member="0b" * 16),
            *self.group_rows(PHONE, GROUP), *self.group_rows(PHONE, "1a" * 32, first=20), *self.group_rows(MAC, "1a" * 32),
        )
        on_both, on_mac, on_phone_only = self.ask("groups", export).splitlines()
        self.assertTrue(on_phone_only.startswith(f"{GROUP[:8]} {PHONE[:8]}"))
        self.assertTrue(on_phone_only.endswith(f"  [{MAC[:8]}, the same person, has no row about it]"))
        self.assertNotIn("the same person", on_both + on_mac)
        self.assertEqual(self.ask("groups", "--account", PHONE, "--group", "1a1a", export).splitlines(), [on_both])
        strangers = self.file("b", *self.group_rows(PHONE, GROUP), *self.group_rows(MAC, "1a" * 32))
        self.assertNotIn("the same person", self.ask("groups", strangers))

    # sessions

    def test_a_session_shows_its_longest_time_without_a_row(self) -> None:
        rows = run("07:00:00", "07:02:00") + [row(4, "07:02:01", "sync_drain"), row(5, "07:02:03", "sync_drain")]
        text = self.ask("sessions", self.file("a", *rows))
        self.assertRegex(text, rf"^{PHONE[:8]} {RUN[:8]}  12-04 07:00:00 +2m03s  longest pause +2m00s from 07:00:00 +5 rows  1\.0\+7  sync_drain 2, ")
        clock_set_back = [row(1, "07:00:10", "sync_drain"), row(2, "07:00:00", "sync_drain")]
        self.assertIn("longest pause   0.0s from 07:00:10", self.ask("sessions", self.file("b", *clock_set_back)))

    def test_a_filter_chooses_sessions_but_does_not_cut_them(self) -> None:
        export = self.file("a", *run("07:00:00", "07:00:20"), *run("08:00:00", "08:01:00", session=LATER))
        text = self.ask("sessions", "--kind", "recording_session_stopped", "--from", "2026-12-04T08:00:30", export)
        self.assertRegex(text, rf"^{PHONE[:8]} {LATER[:8]}  12-04 08:00:00 +60\.0s .* 3 rows ")
        self.assertNotIn("missing", text)
        self.assertNotIn(RUN[:8], text)
        self.assertNotIn(RUN[:8], self.ask("sessions", "--longer", "30", export))

    # rows

    def test_rows_of_several_accounts_are_in_the_order_of_their_time(self) -> None:
        export = self.file("a", row(8, "07:00:03", "send_entry"), row(9, "07:00:01", "ingest_entry", MAC), row(7, "07:00:02", "sync_drain"))
        kinds = [line.split()[6] for line in self.ask("rows", export).splitlines()]
        self.assertEqual(kinds, ["ingest_entry", "sync_drain", "send_entry"])
        rows = [json.loads(line) for line in self.ask("rows", "--json", export).splitlines()]
        self.assertEqual([one["event"]["type"] for one in rows], kinds)

    def test_filters(self) -> None:
        export = self.file(
            "a", row(4, "07:00:00", "welcome_observed"), row(5, "07:00:01", "welcome_unwrapped", group=GROUP),
            row(6, "07:00:02", "ingest_outcome", MAC), row(7, "07:00:03", "sync_drain", session=LATER),
        )
        for args, kinds in (
            (("--kind", "welcome_*, sync_drain"), ["welcome_observed", "welcome_unwrapped", "sync_drain"]),
            (("--account", MAC[:6].upper()), ["ingest_outcome"]),
            (("--group", GROUP[:8].upper()), ["welcome_unwrapped"]),
            (("--session", LATER[:4]), ["sync_drain"]),
            (("--from", "2026-12-04T07:00:01Z", "--until", "2026-12-04T07:00:02"), ["welcome_unwrapped"]),
            (("--from", "2026-12-04T09:00:02+02:00"), ["ingest_outcome", "sync_drain"]),
        ):
            with self.subTest(args):
                self.assertEqual([line.split()[6] for line in self.ask("rows", *args, export).splitlines()], kinds)
        self.assertEqual(self.ask("rows", "--kind", "welcome", export), "none of the 4 rows matches\n")

    def test_a_group_can_be_named_by_its_mls_group_id(self) -> None:
        raw = bytes(range(16)).hex()
        group = "2a04bbc43f7a064c151bf521ccd6023a84454b6128e305a22052c7742a3f3633"
        export = self.file("a", row(4, "07:00:00", "sync_drain", group=group), row(5, "07:00:00", "send_entry", group=GROUP), row(6, "07:00:00", "send_entry"))
        for name in (raw, raw.upper(), group, group[:6]):
            with self.subTest(name):
                self.assertEqual([line.split()[6] for line in self.ask("rows", "--group", name, export).splitlines()], ["sync_drain"])

    def test_a_row_is_short_but_loses_nothing_that_was_set(self) -> None:
        event = {
            "message_ref": "ab12" * 16, "receive_id": "2a".rjust(32, "0"), "attempt_id": "0" * 32, "reason": None,
            "met": True, "results": [{"status": "failed"}], "members": [1, 2, 3, 4, 5],
            "record_context": {"operation_ref": "cd34" * 16, "human_action": {"action": "send_message", "origin": "local_user"}},
        }
        text = self.ask("rows", self.file("a", row(12, "07:00:00.045", "publish_outcome", group=GROUP, **event)))
        self.assertEqual(
            text,
            f"12-04 07:00:00.045 {PHONE[:8]} {RUN[:8]}:12 group {GROUP[:8]} publish_outcome message_ref=ab12ab12 receive_id=2a"
            " attempt_id=0 met=true results=[{status=failed}] members=[5 entries] action=send_message operation_ref=cd34cd34\n",
        )
        event["record_context"]["human_action"]["origin"] = "system"
        self.assertNotIn("send_message", self.ask("rows", self.file("a", row(12, "07:00:00", "publish_outcome", **event))))

    def test_rows_stop_at_the_limit_and_say_so(self) -> None:
        export = self.file("a", *(row(n, "07:00:00", "sync_drain", deliveries=n) for n in range(1, 6)))
        text = self.ask("rows", "--limit", "2", export)
        self.assertEqual(text.count("sync_drain"), 2)
        self.assertIn("3 more rows match", text)
        self.assertEqual(self.ask("rows", "--limit", "0", export).count("sync_drain"), 5)

    def test_two_hundred_rows_are_shown_but_json_has_all(self) -> None:
        written = [row(n, "07:00:00", "sync_drain", message_ref="ab" * 32) for n in range(1, 206)]
        export = self.file("a", *written)
        text = self.ask("rows", export)
        self.assertEqual(text.count("sync_drain"), 200)
        self.assertIn("5 more rows match", text)
        self.assertEqual([json.loads(line) for line in self.ask("rows", "--json", export).splitlines()], written)
        self.assertEqual(self.ask("rows", "--limit", "0", export).count("sync_drain"), 205)
        first, note = self.ask("rows", "--json", "--limit", "1", export).splitlines()
        self.assertEqual((json.loads(first), note[:22]), (written[0], "204 more rows match: n"))

    def test_a_reader_may_stop_early(self) -> None:
        export = self.file("a", *(row(n, "07:00:00", "sync_drain", message_ref="ab" * 32) for n in range(1, 5000)))
        done = self.run_cmd("bash", "-c", '"$0" rows --json "$1" | head -1', SCRIPT, export, cwd=self.tmp)
        self.assertEqual((done.stdout.count("\n"), done.stderr), (1, ""))

    # refs

    def test_references_are_those_of_mdk(self) -> None:
        """The values come from MDK's crates/marmot-forensics: its tests, and diagnostic_ref() called with this ID."""
        text = self.ask("refs", bytes(range(32)).hex())
        for value, field in (
            ("e88b59057994eb345e54fba5bf20c87227010c7bb362dbed5bb292a780cdc4aa", "group_ref"),
            ("0d18a440cc8dbffcf0c801b38038f27d03233c7189e802c25be9fbf513a9bcd2", "outer_event_ref"),
            ("d211a69516cf7893cf4866f8c5b12f32ebfb2b602d2a615778df5bccad6e9ef9", "message_ref"),
            ("9eb8f6f60ce663616720f94a34aae5c8ce3f6c0b36461aa0206aed3a06972a8c", "member_ref"),
            ("8e66aded45480108db05bdf8af61c8d8", "local_member_ref"),
            ("569e0a73efd1615ef4bb1ed3eefce4d0af06ebccfd3cb5f47114ba6a9ece2d1f", "nostr_event_diagnostic_ref"),
            ("6cc40d85b2941b04b4443d00776449b35a96f3f7e841d1bda11dc9f255932206", "gift_wrap_event_diagnostic_ref"),
            ("49bc531ea0f211e0ffee236df57bd55fb5a6154293ee11da33a80655a04664aa", "transport_group_ref"),
        ):
            self.assertIn(f"  {value}  {field}", text)
        text = self.ask("refs", bytes(range(16)).hex())
        self.assertIn("2a04bbc43f7a064c151bf521ccd6023a84454b6128e305a22052c7742a3f3633  group_ref", text)
        self.assertNotIn("account", text)

    def test_an_npub_is_the_same_account_as_its_hex_key(self) -> None:
        """The pair is the example of NIP-19."""
        named = self.ask("refs", "npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptg").splitlines()[1:]
        by_key = self.ask("refs", "7e7e9c42a91bfef19fa929e5fda1b72e0ebc1a4c1141673e2794234d86addf4e").splitlines()
        self.assertEqual(len(named), 2)
        self.assertEqual(by_key[-2:], named)

    def test_a_relay_is_found_as_mdk_defines_it_and_as_its_rows_have_it(self) -> None:
        """MDK's tests/fixtures/v5/endpoints.json has the first value of each, its from_normalized_url() gave the second."""
        plain = "8ccb9ad2be51b0e5451c601f0779066317e4b3da583d8906e107bc5bb648498e"
        for url, *expected in (
            ("wss://RELAY.invalid", "03ed2da7d8811cb3c4caa9e866af1950c3a9f6843f05daab52194e16ee413d10", plain),
            ("wss://relay.invalid:443/", "03ed2da7d8811cb3c4caa9e866af1950c3a9f6843f05daab52194e16ee413d10", plain),
            ("ws://relay.invalid:80", "9cb5feea4b8de5468db8c860e00611b276d00d5be5ce1a6fc3803405c4b50834",
             "1d8f7174b902b6b4f24abbe379e70fb90fc1d315e5a6444449ee3872f7cfadba"),
            ("wss://relay.invalid/a", "ada92165b49ffd35c678dbca72e33900809258702afba0c965c7b6dc9498b2b4"),
            ("wss://relay.invalid/a/", "e25a865a07807ec2e6580c858e95a3e870d32fc9f20252954f49df6125100d83"),
            ("wss://relay.invalid/a?x=1", "adb18415691080f237c1b6629c1a24611aaf16edb07ca89169ef008096781f86"),
            ("wss://relay.invalid/a?x=2", "92c66bc53e2868c767a1b7db6653385ff362843aa5c1de48c242806d23937ec1"),
        ):
            self.assertEqual([line.split()[0] for line in self.ask("refs", url).splitlines()[1:]], expected, url)
        short, whole = (self.ask("refs", f"wss://relay.invalid{path}").splitlines()[1:] for path in ("?x=1", "/?x=1"))
        self.assertEqual(short, whole)
        self.assertNotIn(plain, self.ask("refs", "wss://relay.invalid:80"))

    def test_a_typing_error_is_not_answered(self) -> None:
        self.assertIn("a character is wrong", self.ask("refs", "npub10elfcs4fr0l0r8af98jlmgdh9c8tcxjvz9qkw038js35mp4dma8qzvjptq", code=2))
        for text in ("abc", "xyz1", "/some/file.zip", "https://relay.example", "wss://r\u00e9lais.example"):
            self.assertIn(f"{text}: not an npub, a hex ID or a relay URL", self.ask("refs", text, code=2))

    def test_a_secret_key_is_refused_and_not_repeated(self) -> None:
        text = self.ask("refs", "aa" * 16, "nsec1secret", code=2)
        self.assertIn("secret key", text)
        self.assertNotIn("nsec1secret", text)
        self.assertNotIn("aa" * 16, text)
