from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from repomem.cli import main
from repomem.docs_ops import run_drift, run_manifest, run_verify


class CardFreshnessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.root = Path(self.temp.name) / "pilot"
        self.repo.mkdir()
        (self.root / "docs").mkdir(parents=True)
        self.git("init", "-q", "-b", "base")
        self.git("config", "user.name", "RepoMem Test")
        self.git("config", "user.email", "repomem-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / "src").mkdir()
        self.src = self.repo / "src/one.py"
        self.src.write_text("def Alpha():\n    pass\n")
        (self.repo / "src/two.py").write_text("def Beta():\n    pass\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base evidence")
        self.one = self.root / "docs/one.md"
        self.two = self.root / "docs/two.md"
        self.anchor = chr(96)
        self.note(self.one, "src/one.py:1")
        self.note(self.two, "src/two.py:1")
        self.man = self.root / "docs/.repomem-manifest.json"

    def git(self, *args: str) -> str:
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=self.repo, text=True).strip()

    def note(self, doc: Path, pointer: str) -> None:
        doc.write_text(f"# Evidence\n\n{self.anchor}{pointer}{self.anchor}\n")

    def register(self) -> None:
        self.assertTrue(run_manifest(self.repo, self.root)["written"])

    def verified(self) -> None:
        self.register()
        self.assertTrue(run_verify(self.repo, "docs/one.md", ["src/one.py:1=Alpha"], self.root)["verified"])
        self.assertTrue(run_verify(self.repo, "docs/two.md", ["src/two.py:1=Beta"], self.root)["verified"])

    def status(self, fresh: int, stale: int, unknown: int) -> dict:
        result = run_drift(self.repo, self.root)
        self.assertEqual((result["fresh_count"], result["stale_count"], result["unverified_count"]), (fresh, stale, unknown))
        self.assertEqual(result["passed"], not stale and not unknown)
        return result

    def test_unverified_and_failed_proof_never_marked_fresh(self) -> None:
        self.register()
        self.status(0, 0, 2)
        before = self.man.read_bytes()
        for candidate in ("src/one.py:2=Alpha", "src/one.py:1=Missing", "src/one.py:1=Alph", "../one.py:1=Alpha"):
            self.assertFalse(run_verify(self.repo, "docs/one.md", [candidate], self.root)["verified"])
            self.assertEqual(before, self.man.read_bytes())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["drift", "--docs-root", str(self.root), str(self.repo)])
        self.assertEqual(rc, 1)
        self.assertIn("UNVERIFIED", out.getvalue())
        self.assertNotIn("All registered cards are fresh", out.getvalue())

    def test_branch_worktree_commit_and_unrelated_manifest_preserve_proof(self) -> None:
        self.verified()
        self.status(2, 0, 0)
        before = json.loads(self.man.read_text())["cards"][0]
        self.git("switch", "-qc", "changed")
        self.src.write_text("# Alpha is only a comment\n" + self.src.read_text())
        self.status(1, 1, 0)  # unstaged
        self.git("add", "src/one.py")
        self.status(1, 1, 0)  # staged
        self.git("commit", "-qm", "shift source anchor")
        self.status(1, 1, 0)  # committed
        self.git("switch", "-q", "base")
        self.status(2, 0, 0)
        self.git("switch", "-q", "changed")
        self.status(1, 1, 0)
        self.two.write_text(self.two.read_text() + "\nUnrelated editorial change.\n")
        self.register()
        self.assertEqual(before, json.loads(self.man.read_text())["cards"][0])
        self.assertTrue(run_verify(self.repo, "docs/two.md", ["src/two.py:1=Beta"], self.root)["verified"])
        self.assertFalse(run_verify(self.repo, "docs/one.md", ["src/one.py:1=Alpha"], self.root)["verified"])
        self.status(1, 1, 0)
        self.note(self.one, "src/one.py:2")
        self.register()
        self.assertTrue(run_verify(self.repo, "docs/one.md", ["src/one.py:2=Alpha"], self.root)["verified"])
        self.status(2, 0, 0)

    def test_renames_and_deletes_worktree_and_commit(self) -> None:
        self.verified()
        moved = self.src.with_name("moved.py")
        self.src.rename(moved)
        self.assertIn("src/one.py", self.status(1, 1, 0)["stale_cards"][0]["changed_files"])
        self.git("add", "-A")
        self.status(1, 1, 0)
        self.git("commit", "-qm", "rename evidence")
        self.status(1, 1, 0)
        self.note(self.one, "src/moved.py:1")
        self.register()
        self.assertTrue(run_verify(self.repo, "docs/one.md", ["src/moved.py:1=Alpha"], self.root)["verified"])
        self.status(2, 0, 0)
        moved.unlink()
        self.status(1, 1, 0)
        self.git("add", "-A")
        self.git("commit", "-qm", "delete evidence")
        self.status(1, 1, 0)

    def test_legacy_unknown_and_manifest_preserves_old_verified_sha(self) -> None:
        old = self.git("rev-parse", "HEAD")
        (self.root / "docs/.xray-manifest.json").write_text(json.dumps({
            "base_commit": old, "cards": [
                {"doc": "docs/one.md", "last_verified_sha": old, "watched_paths": ["src/one.py"]},
                {"doc": "docs/two.md", "last_verified_sha": old, "watched_paths": ["src/two.py"]},
            ],
        }))
        self.status(0, 0, 2)
        self.src.write_text("def Zeta():\n    pass\n")
        self.git("add", ".")
        self.git("commit", "-qm", "change public fixture")
        self.register()
        self.assertEqual(old, json.loads(self.man.read_text())["cards"][0]["last_verified_sha"])
        self.status(0, 1, 1)

    def test_wrong_source_and_symlinks_not_verified(self) -> None:
        self.verified()
        self.src.write_text('message = "Alpha" # Alpha\n')
        self.git("add", ".")
        self.git("commit", "-qm", "string and comment only")
        self.assertFalse(run_verify(self.repo, "docs/one.md", ["src/one.py:1=Alpha"], self.root)["verified"])
        self.src.unlink()
        self.src.symlink_to(self.repo / "src/two.py")
        self.assertFalse(run_verify(self.repo, "docs/one.md", ["src/one.py:1=Beta"], self.root)["verified"])
        self.status(1, 1, 0)

    def test_verify_clickable_pointer_and_git_assume_unchanged(self) -> None:
        self.one.write_text("# Evidence\n\n[Source](src/one.py:1)\n")
        self.verified()
        self.git("update-index", "--assume-unchanged", "src/one.py")
        self.src.write_text(self.src.read_text() + "# appended away from the anchor\n")
        self.assertEqual(self.git("diff", "HEAD", "--name-only"), "")
        self.assertIn("source content changed", self.status(1, 1, 0)["stale_cards"][0]["reason"])

    def test_link_only_card_and_corruption_are_not_certified(self) -> None:
        self.two.write_text("# Overview\n\nNo direct anchors.\n")
        self.register()
        self.status(0, 0, 2)
        self.assertFalse(run_verify(self.repo, "docs/two.md", ["src/two.py:1=Beta"], self.root)["verified"])
        self.man.write_text("{invalid")
        self.assertFalse(run_manifest(self.repo, self.root)["written"])
        self.assertEqual("{invalid", self.man.read_text())
        self.assertFalse(run_drift(self.repo, self.root)["passed"])


if __name__ == "__main__":
    unittest.main()
