"""Tests for v1.1 xray ergonomics: coverage, outline, branches, handoff, HEAD staleness, and --months 0."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from repomem.archaeology import run_archaeology
from repomem.branches import run_branches
from repomem.cli import main as cli_main
from repomem.common import git_head_status, git_history_coverage, git_since_arg
from repomem.coverage import run_coverage, run_handoff
from repomem.docs_ops import run_manifest
from repomem.formatter import FORMATTERS
from repomem.outline import run_outline


def _git(repo: Path, *args: str, env_extra: dict[str, str] | None = None) -> str:
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "tester")
    env.setdefault("GIT_AUTHOR_EMAIL", "tester@example.com")
    env.setdefault("GIT_COMMITTER_NAME", "tester")
    env.setdefault("GIT_COMMITTER_EMAIL", "tester@example.com")
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


class TestXrayErgonomicsV2(unittest.TestCase):
    def _init_repo(self, path: Path) -> None:
        _git(path, "init", "-b", "main")

    def test_coverage_and_handoff_with_external_docs_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            ext_docs = root / "external-docs"
            repo.mkdir()
            ext_docs.mkdir()
            self._init_repo(repo)

            # Create two modules: core (covered) and ops (uncovered giant + high churn)
            (repo / "mod-core").mkdir()
            (repo / "mod-core" / "pom.xml").write_text("<project/>", encoding="utf-8")
            (repo / "mod-core" / "OrderService.java").write_text(
                "public class OrderService {\n" + "    // line\n" * 30 + "}\n",
                encoding="utf-8",
            )
            (repo / "mod-ops").mkdir()
            (repo / "mod-ops" / "pom.xml").write_text("<project/>", encoding="utf-8")
            giant = repo / "mod-ops" / "GiantController.java"
            giant.write_text(
                "public class GiantController {\n" + "    // logic\n" * 120 + "}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "initial")

            # Add extra commits on GiantController to make it #1 churn
            for i in range(3):
                giant.write_text(giant.read_text(encoding="utf-8") + f"// fix {i}\n", encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", f"fix: giant patch {i}")

            # External read-only docs only cover OrderService
            (ext_docs / "docs" / "domains" / "order").mkdir(parents=True)
            (ext_docs / "docs" / "domains" / "order" / "flows.md").write_text(
                "# Order\n- [FACT] `mod-core/OrderService.java:1`\n",
                encoding="utf-8",
            )
            run_manifest(repo, docs_root=ext_docs, write=True)

            cov = run_coverage(repo, docs_root=ext_docs, top_n=5)
            self.assertEqual(cov["summary"]["covered_prod_files"], 1)
            self.assertEqual(cov["summary"]["total_prod_files"], 2)
            self.assertEqual(cov["uncovered_giants"][0]["file"], "mod-ops/GiantController.java")
            self.assertEqual(cov["uncovered_churn"][0]["file"], "mod-ops/GiantController.java")
            self.assertEqual(cov["priority_targets"][0]["file"], "mod-ops/GiantController.java")
            self.assertEqual([m["module"] for m in cov["uncovered_modules"]], ["mod-ops"])

            cov_text = FORMATTERS["coverage"](cov)
            self.assertIn("mod-ops/GiantController.java", cov_text)
            self.assertIn("uncovered_modules (0%): mod-ops", cov_text)

            ho = run_handoff(repo, docs_root=ext_docs)
            self.assertTrue(ho["read_only_external_docs"])
            self.assertEqual(ho["next_priority_targets"][0]["file"], "mod-ops/GiantController.java")
            ho_text = FORMATTERS["handoff"](ho)
            self.assertIn("--docs-root", ho_text)
            self.assertIn("repomem outline --file mod-ops/GiantController.java", ho_text)

    def test_outline_brace_and_python_with_attributes_and_risks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            cs_file = repo / "BigService.cs"
            cs_file.write_text(
                "public class BigService\n"
                "{\n"
                "    [HttpPost]\n"
                "    [Authorize]\n"
                "    public async Task<int> SafeLogin(string vcode)\n"
                "    {\n"
                "        if (vcode == \"123456\") return 1;\n"
                "        Thread.Sleep(500);\n"
                "        var x = GetAsync().Result;\n"
                "        try { return x; } catch (Exception ex) { }\n"
                "    }\n"
                "\n"
                "    public void CleanHelper()\n"
                "    {\n"
                "        var a = 1;\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            res = run_outline(repo, "BigService.cs")
            self.assertEqual(res["type_count"], 1)
            self.assertEqual(res["method_count"], 2)
            self.assertEqual(res["methods_with_attributes"], 1)
            self.assertEqual(res["longest_methods"][0]["name"], "SafeLogin")
            risks = set(res["longest_methods"][0]["risks"])
            self.assertTrue({"hardcoded_bypass", "thread_sleep", "sync_over_async", "empty_catch"}.issubset(risks))
            rendered = FORMATTERS["outline"](res)
            self.assertIn("SafeLogin", rendered)
            self.assertIn("hardcoded_bypass", rendered)

            py_file = repo / "worker.py"
            py_file.write_text(
                "class Worker:\n"
                "    @retry\n"
                "    def run_job(self):\n"
                "        try:\n"
                "            time.sleep(1)\n"
                "        except Exception:\n"
                "            pass\n",
                encoding="utf-8",
            )
            py_res = run_outline(repo, "worker.py")
            self.assertEqual(py_res["type_count"], 1)
            self.assertEqual(py_res["method_count"], 1)
            self.assertIn("thread_sleep", py_res["risky_methods"][0]["risks"])
            self.assertIn("empty_catch", py_res["risky_methods"][0]["risks"])

    def test_stale_head_branches_and_all_time_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin = root / "origin.git"
            origin.mkdir()
            _git(origin, "init", "--bare", "-b", "main")

            repo = root / "local"
            repo.mkdir()
            self._init_repo(repo)
            _git(repo, "remote", "add", "origin", str(origin))

            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(
                repo, "commit", "-m", "fix: ancient bug",
                env_extra={"GIT_AUTHOR_DATE": "2022-01-10T00:00:00Z", "GIT_COMMITTER_DATE": "2022-01-10T00:00:00Z"},
            )
            _git(repo, "push", "-u", "origin", "main")

            # Create a remote fork branch with changes in fork/dir
            _git(repo, "checkout", "-b", "feat-fork")
            (repo / "fork_mod").mkdir()
            (repo / "fork_mod" / "custom.py").write_text("x = 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "feat: custom fork change")
            _git(repo, "push", "-u", "origin", "feat-fork")

            # Advance origin/main via a new commit, then reset local main back 1 commit to simulate stale HEAD
            _git(repo, "checkout", "main")
            (repo / "src" / "app.py").write_text("def run():\n    return 2\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(
                repo, "commit", "-m", "feat: recent change",
                env_extra={"GIT_AUTHOR_DATE": "2026-12-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-01T00:00:00Z"},
            )
            _git(repo, "push", "origin", "main")

            # Test --months 0 vs windowed history coverage on up-to-date main
            self.assertIsNone(git_since_arg(repo, 0))
            hc = git_history_coverage(repo, months=12)
            self.assertEqual(hc["all_time_commits"], 2)
            self.assertEqual(hc["window_commits"], 1)
            self.assertEqual(hc["window_pct"], 50.0)

            arc_all = run_archaeology(repo, months=0)
            self.assertEqual(len(arc_all["fix_and_risk_commits"]), 1)
            self.assertIn("ancient bug", arc_all["fix_and_risk_commits"][0]["subject"])

            # Test branches audit
            br = run_branches(repo, base="origin/main")
            self.assertEqual(br["ahead_count"], 1)
            self.assertEqual(br["top_ahead_branches"][0]["branch"], "origin/feat-fork")
            self.assertEqual(br["top_ahead_branches"][0]["top_changed_dirs"][0]["dir"], "fork_mod")
            self.assertIn("origin/feat-fork", FORMATTERS["branches"](br))

            # Reset local main behind origin/main and verify stale HEAD detection
            _git(repo, "reset", "--hard", "HEAD~1")
            gs = git_head_status(repo)
            self.assertTrue(gs["is_stale_head"])
            self.assertEqual(gs["behind"], 1)

            # Verify CLI dispatch returns 0 for new commands
            self.assertEqual(cli_main(["coverage", str(repo)]), 0)
            self.assertEqual(cli_main(["outline", str(repo), "--file", "src/app.py"]), 0)
            self.assertEqual(cli_main(["branches", str(repo)]), 0)
            self.assertEqual(cli_main(["handoff", str(repo)]), 0)


if __name__ == "__main__":
    unittest.main()
