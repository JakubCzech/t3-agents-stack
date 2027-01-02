"""Exercise review-context in disposable repositories without network access."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


STACK = Path(__file__).resolve().parents[1]
TOOL = STACK / "bin/review-context"
BASE = "refs/remotes/origin/main"


class ReviewContext(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Test", GIT_COMMITTER_NAME="Test",
                        GIT_AUTHOR_EMAIL="test@example.org", GIT_COMMITTER_EMAIL="test@example.org")
        self.git("init", "-q", "-b", "feature")
        self.start = self.commit("base")
        self.git("update-ref", BASE, self.start)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, env=self.env, text=True, timeout=10).strip()

    def commit(self, content, path="sample"):
        (self.repo / path).write_text(content + "\n")
        self.git("add", path)
        self.git("commit", "-qm", "test")
        return self.git("rev-parse", "HEAD")

    def invoke(self, *args, cwd=None, fail=False):
        result = subprocess.run([TOOL, *args], cwd=cwd or self.repo, env=self.env, text=True,
                                capture_output=True, timeout=10)
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_login_shell_can_run_the_shipped_review_commands_after_path_reset(self):
        head = self.commit("change")
        # Model the read-only Compose mount and the image's link without requiring Docker.
        local = self.root / "usr/local"
        (local / "lib").mkdir(parents=True)
        (local / "lib/agents").symlink_to(TOOL.parent)
        (local / "bin").mkdir()
        link = re.search(r"^RUN ln -s (\S+) /usr/local/bin/review-context$",
                         (STACK / "Dockerfile").read_text(), re.MULTILINE)
        self.assertIsNotNone(link)
        (local / "bin/review-context").symlink_to(link[1])
        for path, action in (("rules/AGENTS.md", "record-author"), ("skills/t3-review/SKILL.md", "prepare")):
            commands = re.findall(r"`([^`\s]*review-context) " + action + r"\b", (STACK / path).read_text())
            self.assertEqual(set(commands), {"/usr/local/lib/agents/review-context"}, path)
        result = subprocess.run(["bash", "-lc", """
            set -eu
            export PATH="$1/bin:/usr/bin:/bin"
            review-context --help >/dev/null
            export PATH=/usr/bin:/bin
            "$1/lib/agents/review-context" record-author codex
            "$1/lib/agents/review-context" prepare origin/main
        """, "login-test", str(local)], cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        snapshot = json.loads(result.stdout)
        self.assertEqual(snapshot["head"], head)
        self.assertEqual(snapshot["authors"], ["codex"])

    def test_pins_tips_and_reads_only_markers_in_range_across_worktrees(self):
        self.invoke("record-author", "grok")
        first = self.commit("first")
        head = self.commit("second")
        base = self.git("commit-tree", "HEAD^{tree}", "-p", self.start, "-m", "remote update")
        self.git("update-ref", BASE, base)
        linked = self.root / "linked"
        self.git("worktree", "add", "-q", "--detach", str(linked), first)
        for _ in range(2):
            self.invoke("record-author", "copilot", cwd=linked)
        self.invoke("record-author", "codex", first)
        common = self.repo / ".git"
        marker = common / "agents-review" / "authors" / first / "copilot"
        self.assertEqual(marker.stat().st_mode & 0o077, 0)
        legacy = common / "pr-review" / "authors" / head
        (legacy / "claude").mkdir(parents=True)
        (legacy / "unknown").mkdir()
        (self.repo / "sample").write_text("uncommitted")
        self.assertEqual(json.loads(self.invoke("prepare", "origin/main")),
                         dict(branch="feature", head=head, base="origin/main", base_sha=base,
                              merge_base=self.start, authors=["claude", "codex", "copilot"]))
        self.assertEqual((self.repo / "sample").read_text(), "uncommitted")
        self.assertFalse((common / "agents-review" / "authors" / head).exists())

    def test_needs_valid_family_commit_branch_and_history(self):
        self.invoke("record-author", "unknown", fail=True)
        self.invoke("record-author", "codex", "HEAD:sample", fail=True)
        self.assertFalse((self.repo / ".git/agents-review").exists())
        self.assertIn("no commits", self.invoke("prepare", "origin/main", fail=True))
        head = self.commit("next")
        self.git("branch", "origin/local", self.start)
        for base in ("main", "HEAD", "refs/remotes/origin/main", "origin/local", "origin/main~1", "origin/absent"):
            with self.subTest(base=base):
                self.invoke("prepare", base, fail=True)
        self.git("switch", "-q", "--detach")
        self.assertIn("local branch", self.invoke("prepare", "origin/main", fail=True))
        self.git("switch", "-q", "feature")
        (self.repo / ".git/shallow").write_text(head + "\n")
        self.assertIn("full history", self.invoke("prepare", "origin/main", fail=True))

    def test_refuses_unrelated_or_ambiguous_bases(self):
        left = self.commit("left")
        right = self.git("commit-tree", "HEAD^{tree}", "-m", "other root")
        self.git("update-ref", BASE, right)
        self.assertIn("merge base", self.invoke("prepare", "origin/main", fail=True))
        for ref, first, second in (("HEAD", left, right), (BASE, right, left)):
            merge = self.git("commit-tree", "HEAD^{tree}", "-p", first, "-p", second, "-m", "merge")
            self.git("update-ref", ref, merge)
        self.assertIn("single merge base", self.invoke("prepare", "origin/main", fail=True))

    def test_scan_covers_side_branches_and_merge_additions_removed_before_head(self):
        token = "ghp_" + "Z" * 36
        self.git("switch", "-qc", "side")
        side = self.commit("++ " + token, "side")
        self.commit("removed", "side")
        self.git("switch", "-q", "feature")
        self.commit("sample -diff", ".gitattributes")
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        merge = self.commit("merged\0" + token)
        self.commit("gone")
        message = self.invoke("prepare", "origin/main", fail=True)
        self.assertIn(side, message)
        self.assertIn(merge, message)
        self.assertNotIn(token, message)
        self.assertNotIn("sample", message)

    def after_log(self, command):
        fake = self.root / "git"
        fake.write_text('#!/bin/sh\n/usr/bin/git "$@" || exit 1\ncase " $* " in *" log "*) ' + command + ';; esac\n')
        fake.chmod(0o700)
        self.env["PATH"] = str(self.root) + os.pathsep + self.env["PATH"]

    def test_scan_failure_discards_even_complete_looking_output(self):
        self.commit("change")
        self.after_log("exit 7")
        self.assertIn("scan", self.invoke("prepare", "origin/main", fail=True))

    def test_refuses_a_moving_base(self):
        self.commit("change")
        self.after_log("/usr/bin/git update-ref refs/remotes/origin/main HEAD")
        self.assertIn("moved", self.invoke("prepare", "origin/main", fail=True))


if __name__ == "__main__":
    unittest.main()
