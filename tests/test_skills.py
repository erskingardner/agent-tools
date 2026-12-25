"""Every skill loads, says where it comes from, and points only at files it has."""

import os
import re
import unittest

from support import ROOT

SKILLS = sorted(path.parent for path in ROOT.glob("skills/*/SKILL.md"))
# `](url)` is a placeholder in an example.
LINK = re.compile(r"\]\((?!https?:|#|url\))([^)#\s]+)")
SCRIPT = re.compile(r"(?<![\w./-])scripts/[\w.-]+\.(?:sh|py)")


def frontmatter(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    key = ""
    for line in text.split("---\n")[1].splitlines():
        if line[0].isspace():
            fields[key] += " " + line.strip()
        else:
            key, value = line.split(":", 1)
            fields[key] = value.strip().removeprefix(">-").strip("'\"")
    return {key: value.strip() for key, value in fields.items()}


class SkillsTest(unittest.TestCase):
    def test_every_folder_is_a_skill(self) -> None:
        self.assertEqual(SKILLS, sorted(path for path in ROOT.glob("skills/*") if path.is_dir()))

    def test_frontmatter_fits_what_the_agents_load(self) -> None:
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                fields = frontmatter((skill / "SKILL.md").read_text())
                self.assertEqual(fields["name"], skill.name)
                self.assertTrue(0 < len(fields["description"]) <= 1024, len(fields["description"]))

    def test_a_repository_can_add_its_own_rules(self) -> None:
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                text = (skill / "SKILL.md").read_text()
                source = f"Source: https://github.com/erskingardner/agent-tools/tree/master/skills/{skill.name}\n"
                self.assertTrue(source in text, f"missing: {source}")
                self.assertTrue(f"`.agents/{skill.name}.md`" in text, "does not say where a repository's rules go")

    def test_every_file_a_skill_points_at_exists(self) -> None:
        for skill in SKILLS:
            for doc in skill.rglob("*.md"):
                text = doc.read_text()
                for target in LINK.findall(text):
                    with self.subTest(doc=str(doc.relative_to(ROOT)), target=target):
                        self.assertTrue((doc.parent / target).exists())
                for target in SCRIPT.findall(text):
                    with self.subTest(doc=str(doc.relative_to(ROOT)), target=target):
                        self.assertTrue((skill / target).exists() or (ROOT / target).exists())

    def test_scripts_can_be_run(self) -> None:
        for script in ROOT.glob("skills/*/scripts/*"):
            if script.is_file() and script.read_bytes().startswith(b"#!"):
                with self.subTest(script=str(script.relative_to(ROOT))):
                    self.assertTrue(os.access(script, os.X_OK))
