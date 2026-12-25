"""sync-instructions.py: the block is ours, the rest of the file is the user's."""

from __future__ import annotations

import shutil

from support import ROOT, RepoTest

FILES = {
    "claude": ".claude/CLAUDE.md",
    "codex": ".codex/AGENTS.md",
    "opencode": ".config/opencode/AGENTS.md",
    "pi": ".pi/agent/AGENTS.md",
    "antigravity": ".gemini/AGENTS.md",
}
PUBLIC = (ROOT / "instructions.md").read_text(encoding="utf-8")


class SyncInstructionsTest(RepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "home"
        self.env["HOME"] = str(self.home)
        self.claude = self.home / FILES["claude"]
        self.claude.parent.mkdir(parents=True)
        self.private = self.home / ".config/agent-tools/instructions"

    def sync(self, code: int = 0) -> str:
        done = self.run_cmd(ROOT / "scripts/sync-instructions.py", cwd=self.tmp, code=code)
        return done.stdout + done.stderr

    def test_every_agent_gets_the_instructions_and_a_second_run_changes_nothing(self) -> None:
        self.sync()
        texts = {agent: (self.home / name).read_text() for agent, name in FILES.items()}
        self.assertEqual(len(set(texts.values())), 1)
        self.assertIn("Never wait for somebody else's review", texts["codex"])
        self.assertIn(f"{ROOT}/scripts/sync-skills.sh", texts["codex"])
        self.assertNotIn("<agent-tools>", texts["codex"])
        self.assertEqual(self.sync().count("(ok)"), len(FILES))

    def test_the_users_own_text_stays(self) -> None:
        above, below = b"# Mine\n\nWith a Windows line end \r\n", b"\nBelow, with a trailing space \n"
        self.claude.write_bytes(above)
        self.sync()
        self.claude.write_bytes(self.claude.read_bytes() + below)
        self.add_private("all.md", "- A new rule\n")
        self.sync()
        text = self.claude.read_bytes()
        self.assertTrue(text.startswith(above + b"\n<!-- agent-tools: start"))
        self.assertTrue(text.endswith(b"- A new rule\n<!-- agent-tools: end -->\n" + below))
        self.assertEqual(text.count(b"Never wait for"), 1)

    def test_a_file_without_a_final_newline(self) -> None:
        self.claude.write_text("# Mine")
        self.sync()
        self.assertTrue(self.claude.read_text().startswith("# Mine\n\n<!-- agent-tools: start"))

    def test_private_rules_come_last_in_the_order_of_their_names(self) -> None:
        self.add_private("machine.md", "- Only here\n")
        self.add_private("all.md", "- Everywhere\n")
        self.add_private("notes.txt", "- Not a rule\n")
        self.sync()
        text = self.claude.read_text()
        order = [text.index(part) for part in ("# Standing instructions", "- Everywhere", "- Only here")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("Not a rule", text)

    def test_a_rule_that_is_gone_disappears_again(self) -> None:
        self.add_private("all.md", "- Everywhere\n")
        self.sync()
        (self.private / "all.md").unlink()
        self.sync()
        self.assertNotIn("Everywhere", self.claude.read_text())

    def test_damaged_markers_stop_that_file_only(self) -> None:
        self.sync()
        whole = self.claude.read_text()
        start, end = whole.splitlines()[0], whole.splitlines()[-1]
        self.add_private("all.md", "- New\n")
        cases = {
            "no end": whole.replace(end, ""),
            "no start": whole.replace(start, ""),
            "two blocks": whole + whole,
            "wrong order": f"{end}\n{start}\n",
            "a second end": f"{end}\n{whole}",
            "a comment behind the start": whole.replace(start, f"{start} <!-- Mine -->"),
            "a comment behind the end": whole.replace(end, f"{end} <!-- Mine -->"),
        }
        for case, damaged in cases.items():
            with self.subTest(case):
                self.claude.write_text(damaged)
                self.assertIn("marker lines are damaged", self.sync(code=1))
                self.assertEqual(self.claude.read_bytes(), damaged.encode())
                self.assertIn("- New", (self.home / FILES["codex"]).read_text())

    def test_white_space_behind_a_marker_does_no_harm(self) -> None:
        self.sync()
        self.claude.write_bytes(self.claude.read_bytes().replace(b" -->\n", b" --> \t\r\n") + b"Mine\r\n")
        self.add_private("all.md", "- New\n")
        self.sync()
        text = self.claude.read_bytes()
        self.assertEqual(text.count(b"Never wait for"), 1)
        self.assertTrue(text.endswith(b"- New\n<!-- agent-tools: end --> \t\r\nMine\r\n"))
        self.assertEqual(self.sync().count("(ok)"), len(FILES))

    def test_a_marker_in_the_users_own_text_is_text(self) -> None:
        mine = "It begins with <!-- agent-tools: start -->\nMine\n<!-- agent-tools: end --> closes it.\n"
        self.claude.write_text(mine)
        for _ in range(2):
            self.sync()
            text = self.claude.read_text()
            self.assertTrue(text.startswith(mine))
            self.assertEqual(text.count("Never wait for"), 1)

    def test_a_link_stays_a_link_and_the_mode_stays(self) -> None:
        real = self.home / "dotfiles.md"
        real.write_text("# Mine\n")
        real.chmod(0o640)
        self.claude.symlink_to(real)
        self.sync()
        self.assertTrue(self.claude.is_symlink())
        self.assertIn("# Mine\n\n<!-- agent-tools: start", real.read_text())
        self.assertEqual(real.stat().st_mode & 0o777, 0o640)
        self.assertEqual([p.name for p in self.claude.parent.iterdir()], ["CLAUDE.md"])

    def test_the_skill_sync_does_it_too(self) -> None:
        self.run_cmd(ROOT / "scripts/sync-skills.sh", cwd=self.tmp)
        self.assertIn("Never wait for", self.claude.read_text())
        self.assertTrue((self.home / ".claude/skills/land-change/SKILL.md").exists())

    def test_the_skill_sync_does_it_even_without_a_skill(self) -> None:
        repo = self.tmp / "repo"
        shutil.copytree(ROOT / "scripts", repo / "scripts")
        shutil.copy(ROOT / "instructions.md", repo)
        (repo / "skills").mkdir()
        self.run_cmd(repo / "scripts/sync-skills.sh", cwd=self.tmp)
        self.assertIn("Never wait for", self.claude.read_text())

    def add_private(self, name: str, text: str) -> None:
        self.private.mkdir(parents=True, exist_ok=True)
        (self.private / name).write_text(text)


class PublicTextTest(RepoTest):
    def test_the_text_is_short_and_names_nobody(self) -> None:
        self.assertLess(len(PUBLIC), 2500, "every session of every agent reads this")
        self.assertNotRegex(PUBLIC, r"@\w|/Users/|/home/|/mnt/|/Volumes/|\w+\.(local|ts\.net)\b")
