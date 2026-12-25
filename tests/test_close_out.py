"""close_out.py: what landed goes, and nothing that would be lost does."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from support import ROOT, RepoTest

SCRIPT = ROOT / "skills/close-out/scripts/close_out.py"


class CloseOutTest(RepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.clone_of("project", {"app.txt": "one\n", ".gitignore": "build/\n"})
        self.origin = self.tmp / "project-origin"
        self.pull_requests()

    def pull_requests(self, merged: dict[int, str] | None = None, stacked: dict[int, str] | None = None,
                      meanwhile: str = "") -> None:
        """What GitHub knows: merged pull requests, and open ones based on the branch, by number and head.

        `meanwhile` runs during each lookup, as another agent would."""
        answers = ""
        for query, prs in (("--state merged --head", merged), ("--state open --base", stacked)):
            listing = [{"number": n, "headRefOid": head, "baseRefName": "master"} for n, head in (prs or {}).items()]
            answers += f"*'{query}'*) echo '{json.dumps(listing)}' ;;\n"
        self.fake_cli("gh", f'{{ {meanwhile or ":"}; }} > /dev/null 2>&1\ncase "$*" in\n{answers}*) exit 1 ;;\nesac')

    def branch(self, name: str, text: str = "two\n") -> Path:
        """A pushed branch with one commit, in its own worktree."""
        tree = self.tmp / name
        self.git(self.repo, "worktree", "add", "-q", "-b", name, str(tree))
        self.commit(tree, {"app.txt": text})
        self.git(tree, "push", "-q", "origin", name)
        return tree

    def squash_merge(self, tree: Path, number: int = 7) -> None:
        """Land the branch as GitHub does: one new commit, and a merged pull request."""
        self.pull_requests(merged={number: self.git(tree, "rev-parse", "HEAD")})
        self.git(self.origin, "reset", "-q", "--hard", "master")
        self.commit(self.origin, {"app.txt": (tree / "app.txt").read_text()}, f"Change (#{number})")

    def close_out(self, *args: str, cwd: Path | None = None, code: int = 0) -> str:
        return self.run_cmd("python3", SCRIPT, *args, cwd=cwd or self.repo, code=code).stdout

    def branches(self, repo: Path) -> list[str]:
        return self.git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()

    def test_a_squash_merged_branch_goes_everywhere(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        (tree / "build").mkdir()
        (tree / "build/out").write_text("ignored\n")
        shown = self.close_out("feature")
        self.assertIn("CAN GO feature: in #7", shown)
        self.assertIn("build/", shown)
        self.assertTrue(tree.exists(), "only --remove may change anything")

        self.close_out("--remove", "feature")
        self.assertFalse(tree.exists())
        self.assertEqual(self.branches(self.repo), ["master"])
        self.assertEqual(self.branches(self.origin), ["master"])

    def test_work_that_did_not_land_is_kept(self) -> None:
        unmerged = self.branch("unmerged")
        later = self.branch("later", "three\n")
        self.squash_merge(later)
        self.commit(later, {"app.txt": "one commit after the merge\n"})
        dirty = self.branch("dirty", "four\n")
        self.git(self.origin, "merge", "-q", "-s", "ours", "-m", "Land dirty", "dirty")
        (dirty / "note.txt").write_text("untracked\n")
        shown = self.close_out("--remove", "unmerged", "later", "dirty", "master", code=1)
        for branch in ("unmerged", "later", "dirty", "master"):
            self.assertIn(f"KEEP {branch}:", shown)
        self.assertTrue(unmerged.exists() and later.exists() and dirty.exists())
        self.assertEqual(self.branches(self.repo), ["dirty", "later", "master", "unmerged"])

    def test_the_main_checkout_goes_back_to_the_default_branch(self) -> None:
        self.git(self.repo, "switch", "-q", "-c", "feature")
        self.commit(self.repo, {"app.txt": "two\n"})
        self.git(self.repo, "push", "-q", "origin", "feature")
        self.squash_merge(self.repo)
        self.close_out("--remove", "feature")
        self.assertEqual(self.git(self.repo, "status", "-sb"), "## master...origin/master")
        self.assertEqual(self.branches(self.repo), ["master"])

    def test_it_does_not_remove_the_directory_it_runs_in(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        self.assertIn("KEEP feature: you are inside its worktree", self.close_out("--remove", "feature", cwd=tree, code=1))
        self.assertTrue(tree.exists())

    def test_a_remote_branch_with_newer_commits_stays(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        self.git(self.origin, "switch", "-q", "feature")
        self.commit(self.origin, {"other.txt": "pushed by somebody else\n"})
        self.git(self.origin, "switch", "-q", "master")
        for args in (["feature"], ["--remove", "feature"]):
            self.assertIn("origin/feature stays: it has commits", self.close_out(*args))
        self.assertEqual(self.branches(self.origin), ["feature", "master"])
        self.assertEqual(self.branches(self.repo), ["master"])

    def test_a_branch_left_on_the_remote_only_goes_if_it_landed(self) -> None:
        unmerged = self.branch("unmerged")
        tree = self.branch("feature", "three\n")
        self.squash_merge(tree)
        for name in ("unmerged", "feature"):
            self.git(self.repo, "worktree", "remove", str(self.tmp / name))
            self.git(self.repo, "branch", "-q", "-D", name)
        self.assertFalse(unmerged.exists())
        shown = self.close_out("--remove", "unmerged", "feature", code=1)
        self.assertIn("KEEP unmerged: its last commit", shown)
        self.assertIn("REMOVE feature: in #7", shown)
        self.assertEqual(self.branches(self.origin), ["master", "unmerged"])

    def test_a_name_that_is_no_branch_does_not_stop_the_others(self) -> None:
        self.squash_merge(self.branch("feature"))
        self.assertIn("NOT FOUND mistyped", self.close_out("--remove", "mistyped", "feature", code=1))
        self.assertEqual(self.branches(self.origin), ["master"])

    def test_a_local_branch_named_like_the_remote_one_proves_nothing(self) -> None:
        tree = self.branch("feature")
        self.git(self.repo, "branch", "origin/master", "feature")
        self.assertIn("is not on master or in a merged", self.close_out("--remove", "feature", code=1))
        self.assertTrue(tree.exists())

    def test_a_worktree_with_another_one_inside_is_kept(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        self.git(self.repo, "worktree", "add", "-q", "-b", "nested", str(tree / "build/nested"))
        self.assertIn("another worktree is inside", self.close_out("--remove", "feature", code=1))
        self.assertTrue((tree / "build/nested/app.txt").exists())

    def test_a_worktree_created_inside_during_the_check_is_kept(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        nested = tree / "build/nested"
        self.pull_requests(merged={7: self.git(tree, "rev-parse", "HEAD")}, meanwhile=(
            f'git -C "{self.repo}" worktree add -b nested "{nested}"; echo "not committed" > "{nested}/note.txt"'))
        self.assertIn("another worktree is inside", self.close_out("--remove", "feature", code=1))
        self.assertEqual((nested / "note.txt").read_text(), "not committed\n")

    def test_a_symbolic_branch_goes_without_its_target(self) -> None:
        self.git(self.repo, "switch", "-q", "-c", "other")
        self.git(self.repo, "symbolic-ref", "refs/heads/alias", "refs/heads/master")
        self.close_out("--remove", "alias")
        self.assertEqual(self.branches(self.repo), ["master", "other"])

    def test_a_commit_made_after_the_checks_is_not_deleted(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        git = shutil.which("git")
        self.fake_cli("git", f'[[ "$1 $2" != "worktree remove" ]] || {git} -C "{tree}" commit -q --allow-empty -m "Late"\n'
                             f'exec {git} "$@"')
        self.close_out("--remove", "feature", code=1)
        self.assertEqual(self.git(self.repo, "log", "-1", "--format=%s", "feature"), "Late")

    def test_a_branch_checked_out_during_the_check_is_not_deleted(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        head = self.git(tree, "rev-parse", "HEAD")
        self.git(self.repo, "worktree", "remove", str(tree))
        self.pull_requests(merged={7: head}, meanwhile=f'git -C "{self.repo}" worktree add "{tree}" feature')
        self.close_out("--remove", "feature", code=1)
        self.assertEqual(self.git(tree, "rev-parse", "HEAD"), head)

    def test_a_commit_made_during_the_check_is_not_deleted(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        head = self.git(tree, "rev-parse", "HEAD")
        self.pull_requests(merged={7: head}, meanwhile=f'git -C "{tree}" commit --allow-empty -m "Made meanwhile"')
        self.close_out("--remove", "feature", code=1)
        self.assertEqual(self.git(tree, "log", "-1", "--format=%s", "feature"), "Made meanwhile")

    def test_a_commit_pushed_during_the_check_is_not_deleted(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        head = self.git(tree, "rev-parse", "HEAD")
        self.git(self.repo, "clone", "-q", "-b", "feature", str(self.origin), str(self.tmp / "other"))
        self.pull_requests(merged={7: head}, meanwhile=(
            f'[[ "$*" != *"--state open"* ]] || {{ git -C "{self.tmp}/other" commit --allow-empty -m "Pushed meanwhile";'
            f' git -C "{self.tmp}/other" push origin feature; git -C "{self.repo}" fetch origin; }}'))
        self.close_out("--remove", "feature", code=1)
        self.assertEqual(self.git(self.origin, "log", "-1", "--format=%s", "feature"), "Pushed meanwhile")

    def test_an_ignored_file_in_the_main_checkout_is_not_overwritten(self) -> None:
        self.git(self.repo, "switch", "-q", "-c", "feature")
        self.commit(self.repo, {"app.txt": "two\n"})
        self.squash_merge(self.repo)
        (self.origin / "build").mkdir()
        (self.origin / "build/local").write_text("tracked by now\n")
        self.git(self.origin, "add", "-f", "build/local")
        self.git(self.origin, "commit", "-q", "-m", "Track it")
        (self.repo / "build").mkdir()
        (self.repo / "build/local").write_text("the only copy\n")
        self.close_out("--remove", "feature", code=1)
        self.assertEqual((self.repo / "build/local").read_text(), "the only copy\n")

    def test_a_remote_branch_that_an_open_pull_request_is_based_on_stays(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        head = self.git(tree, "rev-parse", "HEAD")
        self.pull_requests(merged={7: head}, stacked={8: head})
        self.assertIn("origin/feature stays: #8", self.close_out("--remove", "feature"))
        self.assertEqual(self.branches(self.repo), ["master"])
        self.assertIn("KEEP feature: #8", self.close_out("--remove", "feature", code=1), "now it is all that is left")
        self.assertEqual(self.branches(self.origin), ["feature", "master"])

    def test_a_worktree_on_an_unmounted_disk_is_kept(self) -> None:
        tree = self.branch("feature")
        self.squash_merge(tree)
        tree.rename(self.tmp / "elsewhere")
        self.assertIn(f"KEEP feature: its worktree {tree} is not there", self.close_out("--remove", "feature", code=1))
        self.assertIn("feature", self.branches(self.repo))
