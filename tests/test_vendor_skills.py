"""vendor-skills.sh: exact copies of published skills, and no lost local edits."""

import os
import shutil

from support import ROOT, RepoTest


class VendorSkillsTest(RepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.tools = self.clone_of("tools", {
            "skills/land/SKILL.md": "v1\n",
            "skills/land/scripts/run.sh": "#!/bin/sh\n",
            "skills/review/SKILL.md": "v1\n",
            "scripts/.keep": "",
        })
        shutil.copy(ROOT / "scripts/vendor-skills.sh", self.tools / "scripts")
        (self.tools / "skills/land/scripts/run.sh").chmod(0o755)
        (self.tools / "skills/review/shared.md").symlink_to("../land/SKILL.md")
        self.publish({}, "Add the script")
        self.target = self.clone_of("target", {"README.md": "hi\n"})
        self.skills = self.target / ".agents/skills"

    def publish(self, files: dict[str, str], message: str) -> str:
        commit = self.commit(self.tools, files, message)
        self.git(self.tools, "push", "-q", "origin", "master")
        return commit

    def vendor(self, *skills: str, code: int = 0) -> str:
        return self.run_cmd("bash", self.tools / "scripts/vendor-skills.sh", self.target, *skills,
                            cwd=self.tmp, code=code).stderr

    def test_copies_are_exact_and_say_where_they_came_from(self) -> None:
        commit = self.git(self.tools, "rev-parse", "HEAD")
        self.vendor("land", "review")
        self.assertTrue(os.access(self.skills / "land/scripts/run.sh", os.X_OK))
        self.assertFalse((self.skills / "review/shared.md").is_symlink())
        self.assertEqual((self.skills / "review/shared.md").read_text(), "v1\n")
        recorded = [line for line in (self.skills / ".vendored").read_text().splitlines() if line[0] != "#"]
        self.assertEqual(recorded, [f"commit {commit}", "skill land", "skill review"])

    def test_an_update_brings_every_vendored_skill_to_what_is_published(self) -> None:
        self.vendor("land", "review")
        self.publish({"skills/land/SKILL.md": "v2\n"}, "Improve land")
        (self.tools / "skills/land/SKILL.md").write_text("half-finished\n")
        self.vendor()
        self.assertEqual((self.skills / "land/SKILL.md").read_text(), "v2\n")
        self.assertTrue((self.skills / "review/SKILL.md").exists())

    def test_an_edited_copy_is_refused_and_kept(self) -> None:
        self.vendor("land")
        (self.skills / "land/SKILL.md").write_text("v1 plus a local rule\n")
        self.publish({"skills/land/SKILL.md": "v2\n"}, "Improve land")
        self.assertIn(".agents/land.md", self.vendor(code=1))
        self.assertEqual((self.skills / "land/SKILL.md").read_text(), "v1 plus a local rule\n")

    def test_a_skill_the_repository_wrote_itself_is_refused_and_kept(self) -> None:
        self.commit(self.target, {".agents/skills/land/SKILL.md": "our own\n"})
        self.vendor("land", code=1)
        self.assertEqual((self.skills / "land/SKILL.md").read_text(), "our own\n")

    def test_a_symlink_out_of_the_repository_is_not_followed(self) -> None:
        shared = self.tmp / "shared"
        (shared / "land").mkdir(parents=True)
        (self.target / ".agents").mkdir()
        self.skills.symlink_to(shared)
        self.vendor("review", code=1)
        self.assertEqual([path.name for path in shared.iterdir()], ["land"])

    def test_an_unknown_skill_changes_nothing(self) -> None:
        self.vendor("land")
        before = (self.skills / ".vendored").read_text()
        for name in ("nope", "review/", "."):
            self.vendor(name, code=1)
        self.assertEqual((self.skills / ".vendored").read_text(), before)
