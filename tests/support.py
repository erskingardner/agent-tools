"""Shared helpers: throwaway git repositories that ignore the user's git config."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class RepoTest(unittest.TestCase):
    """A test with a scratch directory, and git that never signs or asks."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        (self.tmp / "bin").mkdir()
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "TMPDIR": str(self.tmp),
            "XDG_STATE_HOME": str(self.tmp / "state"),
            "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
        }

    def run_cmd(self, *args: object, cwd: Path, code: int = 0) -> subprocess.CompletedProcess:
        """Run a command and require the exit code the test expects."""
        done = subprocess.run([str(a) for a in args], cwd=cwd, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, f"{args}\n{done.stdout}\n{done.stderr}")
        return done

    def git(self, repo: Path, *args: str) -> str:
        return self.run_cmd("git", *args, cwd=repo).stdout.strip()

    def commit(self, repo: Path, files: dict[str, str], message: str = "Change") -> str:
        for name, text in files.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-m", message)
        return self.git(repo, "rev-parse", "HEAD")

    def clone_of(self, name: str, files: dict[str, str]) -> Path:
        """A clone whose origin/master holds `files`."""
        origin = self.tmp / f"{name}-origin"
        self.run_cmd("git", "init", "-q", "-b", "master", origin, cwd=self.tmp)
        self.commit(origin, files, "Base")
        self.git(origin, "config", "receive.denyCurrentBranch", "ignore")
        self.run_cmd("git", "clone", "-q", origin, name, cwd=self.tmp)
        return self.tmp / name

    def fake_cli(self, name: str, script: str) -> None:
        path = self.tmp / "bin" / name
        path.write_text(f"#!/usr/bin/env bash\n{script}\n")
        path.chmod(0o755)
