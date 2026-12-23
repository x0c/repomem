from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from repomem.cli import main
from repomem.common import cbm_cli
from repomem.docs_ops import run_lint, run_manifest, run_verify, run_verify_list_pointers
from repomem.freshness import MAX_ANCHORS


class VerifyAndLintFixesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        (self.repo / "src").mkdir()
        (self.repo / "docs/domains/core").mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "RepoMem Test")
        self.git("config", "user.email", "repomem-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")

        lines = ["# comment only line"] + [f"def func_{i}(): return {i}" for i in range(1, 85)]
        (self.repo / "src/app.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "init")

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", *args], cwd=self.repo, text=True
        ).strip()

    def test_ipv4_and_host_ports_ignored_by_lint_and_manifest(self) -> None:
        (self.repo / "AGENTS.md").write_text(
            "# Demo\n\nListen on `127.0.0.1:4001`, `0.0.0.0:8080`, `api.example.com:443`, `v1.2.3:80`, "
            "and entry `src/app.py:2`.\n",
            encoding="utf-8",
        )
        (self.repo / "docs/domains/core/invariants.md").write_text(
            "# Invariants\n\n- [FACT] Binds `127.0.0.1:4001` and calls `src/app.py:2`.\n",
            encoding="utf-8",
        )
        man = run_manifest(self.repo)
        self.assertTrue(man["written"])
        lint = run_lint(self.repo)
        self.assertTrue(lint["passed"], lint["errors"])
        self.assertEqual(lint["errors"], [])

    def test_verify_list_pointers_read_only_and_flags_comments(self) -> None:
        card = self.repo / "docs/domains/core/invariants.md"
        card.write_text(
            "# Invariants\n\n- [FACT] Comment line `src/app.py:1` and code `src/app.py:2`.\n",
            encoding="utf-8",
        )
        run_manifest(self.repo)
        res = run_verify_list_pointers(self.repo, "docs/domains/core/invariants.md")
        self.assertFalse(res["verified"])
        self.assertEqual(res["pointer_count"], 2)
        self.assertEqual(res["unanchorable_count"], 1)
        by_ptr = {r["pointer"]: r for r in res["pointers"]}
        self.assertIn("no code identifier", by_ptr["src/app.py:1"]["warning"])
        self.assertIn("func_1", by_ptr["src/app.py:2"]["identifiers"])

    def test_verify_mismatch_reports_missing_and_extra(self) -> None:
        card = self.repo / "docs/domains/core/invariants.md"
        card.write_text("# Invariants\n\n- [FACT] `src/app.py:2` and `src/app.py:3`.\n", encoding="utf-8")
        run_manifest(self.repo)
        res = run_verify(self.repo, "docs/domains/core/invariants.md", ["src/app.py:2=func_1", "src/app.py:4=func_3"])
        self.assertFalse(res["verified"])
        self.assertIn("missing(1): src/app.py:3", res["error"])
        self.assertIn("extra(1): src/app.py:4", res["error"])

    def test_verify_supports_over_64_anchors_and_anchors_file(self) -> None:
        self.assertGreaterEqual(MAX_ANCHORS, 128)
        ptrs = ", ".join(f"`src/app.py:{i}`" for i in range(2, 74))  # 72 pointers (>64)
        card = self.repo / "docs/domains/core/invariants.md"
        card.write_text(f"# Invariants\n\n- [FACT] Covers: {ptrs}\n", encoding="utf-8")
        run_manifest(self.repo)

        anchors_file = Path(self.temp.name) / "anchors.txt"
        lines = ["# reviewed anchors", ""] + [f"src/app.py:{i}=func_{i - 1}" for i in range(2, 74)]
        anchors_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["verify", "--card", "docs/domains/core/invariants.md", "--anchors-file", str(anchors_file), str(self.repo)])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("VERIFIED", out.getvalue())
        self.assertIn("anchors=72", out.getvalue())

    def test_cbm_cli_uses_quiet_and_stdin_json(self) -> None:
        captured: dict[str, object] = {}

        def fake_run_cmd(args, cwd, timeout=30, stdin_text=None):
            captured["args"] = args
            captured["stdin_text"] = stdin_text
            return 0, json.dumps({"rows": [["1"]]}), ""

        with mock.patch("repomem.common.which_tool", return_value="/usr/local/bin/codebase-memory-mcp"), \
             mock.patch("repomem.common.run_cmd", side_effect=fake_run_cmd):
            res = cbm_cli("query_graph", {"project": "demo", "query": "MATCH (n) RETURN count(n)"})
        self.assertTrue(res["ok"])
        self.assertEqual(captured["args"], ["/usr/local/bin/codebase-memory-mcp", "cli", "--quiet", "query_graph"])
        payload = json.loads(str(captured["stdin_text"]))
        self.assertEqual(payload["format"], "json")
        self.assertEqual(payload["project"], "demo")



    def test_lint_warns_on_pointer_stuffing_and_mechanism_evidence_tags(self) -> None:
        (self.repo / "docs/domains/core/overview.md").write_text(
            "# Overview\n\n" + ", ".join(f"`src/app.py:{i}`" for i in range(2, 16)) + "\n",
            encoding="utf-8",
        )
        (self.repo / "docs/mechanisms").mkdir(parents=True, exist_ok=True)
        (self.repo / "docs/mechanisms/sync.md").write_text(
            "# Sync\n\n" + "\n".join(f"- rule {i} `src/app.py:{i}` `src/app.py:{i+1}`" for i in range(2, 22)) + "\n",
            encoding="utf-8",
        )
        run_manifest(self.repo)
        lint = run_lint(self.repo)
        self.assertTrue(lint["passed"], lint["errors"])
        rules = {(w["doc"], w["rule"]) for w in lint["warnings"]}
        self.assertIn(("docs/domains/core/overview.md", "pointer_stuffing"), rules)
        self.assertIn(("docs/mechanisms/sync.md", "pointer_stuffing"), rules)
        self.assertIn(("docs/mechanisms/sync.md", "missing_evidence_tags"), rules)

    def test_lint_warns_on_card_bloat_for_small_repo(self) -> None:
        # 1 prod file -> budget max(10, 0) = 10; create 11 cards under docs/
        (self.repo / "docs/mechanisms").mkdir(parents=True, exist_ok=True)
        for i in range(11):
            (self.repo / f"docs/mechanisms/m{i}.md").write_text(
                f"# M{i}\n\n- [FACT] `src/app.py:2`\n", encoding="utf-8"
            )
        run_manifest(self.repo)
        lint = run_lint(self.repo)
        self.assertTrue(lint["passed"], lint["errors"])
        self.assertIn("card_bloat", {w["rule"] for w in lint["warnings"]})



    def test_verify_list_pointers_and_batch_file(self) -> None:
        (self.repo / "src" / "alpha.py").write_text("def run_alpha():\n    return 1\n", encoding="utf-8")
        (self.repo / "src" / "beta.py").write_text("def run_beta():\n    return 2\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "init")

        docs = self.repo / "docs" / "domains" / "core"
        (docs / "overview.md").write_text("# Core\n- [FACT] Alpha `src/alpha.py:1`\n", encoding="utf-8")
        (docs / "invariants.md").write_text("# Invariants\n- [FACT] Beta `src/beta.py:1`\n", encoding="utf-8")
        run_manifest(self.repo, write=True)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["verify", str(self.repo), "--list-pointers", "--format", "json"])
        self.assertEqual(rc, 0)
        listed = json.loads(buf.getvalue())
        self.assertEqual(listed["mode"], "list-pointers-batch")
        self.assertEqual(listed["cards_count"], 2)
        self.assertEqual(listed["total_pointers"], 2)

        bad_payload = json.dumps({
            "docs/domains/core/overview.md": ["src/alpha.py:1=run_alpha"],
            "docs/domains/core/invariants.md": ["src/beta.py:1=wrong_symbol"],
        })
        buf_bad = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(bad_payload)), contextlib.redirect_stdout(buf_bad):
            rc_bad = main(["verify", str(self.repo), "--batch-file", "-", "--format", "json"])
        self.assertEqual(rc_bad, 1)
        bad_res = json.loads(buf_bad.getvalue())
        self.assertEqual(bad_res["verified_count"], 1)
        self.assertEqual(bad_res["failed_count"], 1)

        buf_rem = io.StringIO()
        with contextlib.redirect_stdout(buf_rem):
            rc_rem = main(["verify", str(self.repo), "--list-pointers", "--format", "json"])
        self.assertEqual(rc_rem, 0)
        rem = json.loads(buf_rem.getvalue())
        self.assertEqual(rem["cards_count"], 1)
        self.assertEqual(rem["cards"][0]["card"], "docs/domains/core/invariants.md")

        good_payload = json.dumps({
            "docs/domains/core/invariants.md": ["src/beta.py:1=run_beta"],
        })
        buf_ok = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(good_payload)), contextlib.redirect_stdout(buf_ok):
            rc_ok = main(["verify", str(self.repo), "--batch-file", "-", "--format", "json"])
        self.assertEqual(rc_ok, 0)
        ok_res = json.loads(buf_ok.getvalue())
        self.assertTrue(ok_res["verified"])
        self.assertEqual(ok_res["verified_count"], 1)


    def test_verify_save_auto_clean_and_clean_cmd(self) -> None:
        (self.repo / "src" / "app.py").write_text("def handle_req():\n    return 200\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "init")

        doc = self.repo / "docs" / "domains" / "core" / "invariants.md"
        doc.write_text("# Invariants\n- [FACT] Handler `src/app.py:1`\n", encoding="utf-8")
        run_manifest(self.repo, write=True)

        fake_xdg = Path(self.temp.name) / "xdg_cache"
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(fake_xdg)}):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["verify", str(self.repo), "--list-pointers", "--save", "--format", "json"])
            self.assertEqual(rc, 0)
            saved = json.loads(buf.getvalue())
            self.assertEqual(saved["mode"], "list-pointers-saved")
            saved_path = Path(saved["saved_path"])
            cache_dir = Path(saved["cache_dir"])
            self.assertTrue(saved_path.is_file())
            self.assertIn(fake_xdg, saved_path.parents)

            # Write batch file inside cache_dir; failing verify must KEEP cache files
            batch_file = cache_dir / "anchors.json"
            batch_file.write_text(
                json.dumps({"docs/domains/core/invariants.md": ["src/app.py:1=wrong_sym"]}),
                encoding="utf-8",
            )
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = main(["verify", str(self.repo), "--batch-file", str(batch_file), "--format", "json"])
            self.assertEqual(rc_fail, 1)
            self.assertTrue(saved_path.exists())
            self.assertTrue(batch_file.exists())

            # Passing verify must AUTO-CLEAN both verify-pointers.json and cached anchors.json
            batch_file.write_text(
                json.dumps({"docs/domains/core/invariants.md": ["src/app.py:1=handle_req"]}),
                encoding="utf-8",
            )
            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                rc_ok = main(["verify", str(self.repo), "--batch-file", str(batch_file), "--format", "json"])
            self.assertEqual(rc_ok, 0)
            ok_res = json.loads(buf_ok.getvalue())
            self.assertTrue(ok_res["verified"])
            self.assertIn("verify-pointers.json", ok_res.get("cleaned_cache_files", []))
            self.assertIn("anchors.json", ok_res.get("cleaned_cache_files", []))
            self.assertFalse(saved_path.exists())
            self.assertFalse(batch_file.exists())
            self.assertFalse(cache_dir.exists())

            # Explicit `repomem clean` removes any remaining files
            cache_dir.mkdir(parents=True, exist_ok=True)
            extra = cache_dir / "notes.txt"
            extra.write_text("temp", encoding="utf-8")
            buf_clean = io.StringIO()
            with contextlib.redirect_stdout(buf_clean):
                rc_clean = main(["clean", str(self.repo), "--format", "json"])
            self.assertEqual(rc_clean, 0)
            clean_res = json.loads(buf_clean.getvalue())
            self.assertTrue(clean_res["existed"])
            self.assertEqual(clean_res["removed_files"], 1)
            self.assertFalse(cache_dir.exists())


if __name__ == "__main__":
    unittest.main()
