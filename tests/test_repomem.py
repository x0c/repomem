"""Unit and integration tests for repomem CLI v1.0.0."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from repomem import __version__
from repomem.archaeology import build_structural_census, git_change_intelligence
from repomem.common import classify_file, detect_module_roots
from repomem.docs_ops import run_drift, run_lint, run_manifest
from repomem.domains import suggest_domain_groups
from repomem.formatter import FORMATTERS
from repomem.inventory import discover_shared_libs_and_build_hooks
from repomem.scout import run_scout


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


class TestCommonAndInventory(unittest.TestCase):
    def test_classify_file(self) -> None:
        self.assertEqual(classify_file("src/main/FooService.java"), "prod_source")
        self.assertEqual(classify_file("src/test/FooServiceTest.java"), "test_source")
        self.assertEqual(classify_file("internal/cmd/root_test.go"), "test_source")
        self.assertEqual(classify_file("docs/README.md"), "doc")

    def test_shared_libs_and_build_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = [
                "cli-common/go.mod",
                "cli-common/envguard/guard.go",
                "cli-common/output/envelope.go",
                "autoupdate/go.mod",
                "autoupdate/update.go",
                "autoupdate/worker.go",
                "app-cli/go.mod",
                "app-cli/main.go",
                ".githooks/pre-push",
                "build.mk",
                "scripts/check-dist.py",
                "scripts/tests/test_check_dist.py",
            ]
            for rel in files:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("package x\n" * 10, encoding="utf-8")

            mods = detect_module_roots(files)
            self.assertIn("cli-common", mods)
            self.assertIn("autoupdate", mods)
            prod = [f for f in files if classify_file(f) == "prod_source"]
            res = discover_shared_libs_and_build_hooks(root, files, prod, mods)
            lib_names = [x["module"] for x in res["shared_libraries"]]
            self.assertIn("cli-common", lib_names)
            self.assertIn("autoupdate", lib_names)
            self.assertNotIn("app-cli", lib_names)
            self.assertIn(".githooks/pre-push", res["build_and_hooks"])
            self.assertIn("build.mk", res["build_and_hooks"])
            self.assertIn("scripts/check-dist.py", res["build_and_hooks"])
            self.assertNotIn("scripts/tests/test_check_dist.py", res["build_and_hooks"])


class TestArchaeologyAndGitIntel(unittest.TestCase):
    def test_structural_census_skips_dto_boilerplate(self) -> None:
        files = [
            "a/OrderStatusEnum.java",
            "a/OrderController.java",
            "a/OrderService.java",
            "a/OrderRepository.java",
            "a/OrderCreateRequest.java",
            "a/OrderResponse.java",
        ]
        smap = build_structural_census(files)
        self.assertIn("OrderStatusEnum", smap["enums_states"])
        self.assertIn("OrderController", smap["entrypoints_api"])
        self.assertIn("OrderService", smap["services_handlers"])
        self.assertIn("OrderRepository", smap["persistence_sinks"])
        flat = [item for vals in smap.values() for item in vals]
        self.assertNotIn("OrderCreateRequest", flat)
        self.assertNotIn("OrderResponse", flat)

    def test_git_change_intelligence_denoising(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")

            def _commit(msg: str, rels: dict[str, str]) -> None:
                for rel, body in rels.items():
                    p = repo / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(body, encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", msg)

            for i in range(3):
                _commit(f"fix(core): race guard {i}", {
                    "pkg_a/core.py": f"v={i}\n",
                    "pkg_b/validator.py": f"v={i}\n",
                })
            _commit("revert: rollback broken cache change", {"pkg_a/core.py": "v=rollback\n"})
            _commit("feat(value): revoke issuance logic", {"pkg_c/revoke.py": "v=1\n"})
            bulk = {f"bulk/f{i}.py": "x=1\n" for i in range(30)}
            _commit("style: autoformat all files", bulk)

            intel = git_change_intelligence(repo, months=6, max_files_per_commit=25)
            fh_files = [x["file"] for x in intel["fix_heavy_files"]]
            self.assertIn("pkg_a/core.py", fh_files)
            self.assertEqual(len(intel["revert_commits"]), 1)
            self.assertIn("revert:", intel["revert_commits"][0]["subject"])
            pairs = [(p["file_a"], p["file_b"]) for p in intel["hidden_cochange_pairs"]]
            self.assertIn(("pkg_a/core.py", "pkg_b/validator.py"), pairs)
            self.assertFalse(any("bulk/" in a or "bulk/" in b for a, b in pairs))


class TestLintAndDrift(unittest.TestCase):
    def test_lint_and_drift_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")

            src = repo / "pkg/service.py"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("def run():\n    return 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")
            head = _git(repo, "rev-parse", "--short", "HEAD")

            (repo / "AGENTS.md").write_text(
                "# Map\n- [Svc](docs/domains/svc/overview.md)\n", encoding="utf-8"
            )
            inv_dir = repo / "docs/domains/svc"
            inv_dir.mkdir(parents=True, exist_ok=True)
            (inv_dir / "overview.md").write_text(
                "# Svc\n- [Invariants](invariants.md)\n", encoding="utf-8"
            )
            (inv_dir / "invariants.md").write_text(
                "# Invariants\n- [FACT] guard at [pkg/service.py:1-2](pkg/service.py:1-2)\n",
                encoding="utf-8",
            )
            manifest = {
                "schema_version": "1.0",
                "base_commit": head,
                "cards": [
                    {
                        "doc": "docs/domains/svc/overview.md",
                        "last_verified_sha": head,
                        "watched_paths": ["pkg/service.py"],
                        "key_symbols": ["run"],
                    },
                    {
                        "doc": "docs/domains/svc/invariants.md",
                        "last_verified_sha": head,
                        "watched_paths": ["pkg/service.py"],
                        "key_symbols": ["run"],
                    },
                ],
            }
            (repo / "docs/.repomem-manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )

            lint_res = run_lint(repo, repo)
            self.assertTrue(lint_res["passed"], lint_res)
            self.assertEqual(lint_res["error_count"], 0)
            self.assertEqual(lint_res["warning_count"], 0)

            drift_fresh = run_drift(repo, repo)
            self.assertEqual(drift_fresh["stale_count"], 0)

            src.write_text("def run():\n    return 2\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "change service")
            drift_stale = run_drift(repo, repo)
            self.assertEqual(drift_stale["stale_count"], 2)

            self.assertIn("PASSED", FORMATTERS["lint"](lint_res))
            self.assertIn("STALE", FORMATTERS["drift"](drift_stale))

    def test_legacy_xray_manifest_read_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")

            src = repo / "pkg/service.py"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("def run():\n    return 1\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")
            head = _git(repo, "rev-parse", "--short", "HEAD")

            inv_dir = repo / "docs/domains/svc"
            inv_dir.mkdir(parents=True, exist_ok=True)
            (inv_dir / "invariants.md").write_text(
                "# Invariants\n- [FACT] `pkg/service.py:1`\n", encoding="utf-8"
            )
            (repo / "docs/.xray-manifest.json").write_text(
                json.dumps({
                    "schema_version": "1.0",
                    "base_commit": head,
                    "cards": [
                        {
                            "doc": "docs/domains/svc/invariants.md",
                            "last_verified_sha": head,
                            "watched_paths": ["pkg/service.py"],
                        }
                    ],
                }),
                encoding="utf-8",
            )
            drift_res = run_drift(repo, repo)
            self.assertEqual(drift_res["stale_count"], 0)
            lint_res = run_lint(repo, repo)
            self.assertTrue(lint_res["passed"], lint_res)

    def test_lint_catches_short_paths_and_line_oob(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            src = repo / "pkg/service.py"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("line1\nline2\nline3\n", encoding="utf-8")

            inv_dir = repo / "docs/domains/svc"
            inv_dir.mkdir(parents=True, exist_ok=True)
            (inv_dir / "invariants.md").write_text(
                "# Invariants\n"
                "- [FACT] short path `service.py:1` must fail\n"
                "- [FACT] oob range `pkg/service.py:1-10` must fail\n"
                "- [FACT] bare unbackticked oob pkg/service.py:99 must fail\n",
                encoding="utf-8",
            )
            res = run_lint(repo, repo)
            self.assertFalse(res["passed"])
            rules = [e["rule"] for e in res["errors"]]
            self.assertIn("dead_pointer_file", rules)
            self.assertEqual(rules.count("dead_pointer_line"), 2)

    def test_archaeology_formatter_prioritizes_high_entropy_signals(self) -> None:
        sample = {
            "scope_path": "domain:demo",
            "window_months": 6,
            "domain_file_count": 20,
            "domain_modules_spanned": 2,
            "fix_heavy_files": [{"file": "a/b.py", "fix_commits": 3, "total_commits": 3, "fix_ratio": 1.0}],
            "revert_commits": [{"sha": "abc1234", "date": "2026-12-01", "files_changed": 2, "subject": "revert: bad"}],
            "hidden_cochange_pairs": [{"file_a": "a/b.py", "file_b": "c/d.py", "co_commits": 4, "confidence": 0.8}],
            "warning_comment_invariants": [{"pointer": "a/b.py:10", "text": "MUST keep lock"}],
            "hotspots_top25": [{"commits": 5, "file": "a/b.py"}],
            "fix_and_risk_commits": [{"sha": "def5678", "date": "2026-12-02", "subject": "fix: guard"}],
            "structural_map": {"services_handlers": [f"Svc{i}" for i in range(15)]},
        }
        out = FORMATTERS["archaeology"](sample)
        self.assertLess(out.index("## fix_heavy_files"), out.index("## structural_map"))
        self.assertLess(out.index("## hidden_cochange_pairs"), out.index("## structural_map"))
        self.assertIn("(+7 more)", out)

    def test_lint_emits_fix_candidates_and_checks_manifest_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            src = repo / "src/pages/customer/detail.vue"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("<template/>\n<script/>\n", encoding="utf-8")

            inv_dir = repo / "docs/domains/customer"
            inv_dir.mkdir(parents=True, exist_ok=True)
            (inv_dir / "invariants.md").write_text(
                "# Invariants\n"
                "- [FACT] bare name `detail.vue:1`\n"
                "- [FACT] ellipsis `.../customer/detail.vue:2`\n",
                encoding="utf-8",
            )
            (repo / "docs/.repomem-manifest.json").write_text(
                json.dumps({
                    "schema_version": "1.0",
                    "base_commit": "HEAD",
                    "cards": [
                        {"doc": "docs/domains/customer/invariants.md", "watched_paths": ["src/pages/customer/"]},
                        {"doc": "docs/domains/missing/overview.md", "watched_paths": ["src/pages/missing/"]},
                    ],
                }),
                encoding="utf-8",
            )
            res = run_lint(repo, repo)
            self.assertFalse(res["passed"])
            dead_errs = [e for e in res["errors"] if e["rule"] == "dead_pointer_file"]
            self.assertEqual(len(dead_errs), 2)
            for err in dead_errs:
                self.assertEqual(err.get("candidates"), ["src/pages/customer/detail.vue"])
                self.assertIn("did you mean: src/pages/customer/detail.vue", err["message"])
            missing_errs = [e for e in res["errors"] if e["rule"] == "missing_manifest_doc"]
            self.assertEqual(len(missing_errs), 1)
            self.assertIn("docs/domains/missing/overview.md", missing_errs[0]["message"])

    def test_lint_fix_hygiene_and_manifest_autogen(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")

            src = repo / "src/pages/order/pay.py"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("class PayService:\n    pass\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            inv_dir = repo / "docs/domains/order"
            inv_dir.mkdir(parents=True, exist_ok=True)
            inv_file = inv_dir / "invariants.md"
            inv_file.write_text(
                "# Order\n"
                "- [FACT] `PayService` at `pay.py:1`\n"
                "- [FACT] unbackticked src/pages/order/pay.py:2\n",
                encoding="utf-8",
            )
            (repo / ".repomem-notes").mkdir()
            (repo / "docs/ORDER_GUIDE.md").write_text("# Guide\n", encoding="utf-8")

            res_fix = run_lint(repo, repo, fix=True)
            self.assertEqual(res_fix["fixed_count"], 1)
            self.assertIn("`src/pages/order/pay.py:1`", inv_file.read_text(encoding="utf-8"))
            rules = {e["rule"] for e in res_fix["errors"]}
            self.assertIn("leftover_scratch_notes", rules)
            self.assertIn("forbidden_doc_name", rules)
            self.assertNotIn("dead_pointer_file", rules)

            (repo / ".repomem-notes").rmdir()
            (repo / "docs/ORDER_GUIDE.md").unlink()
            man = run_manifest(repo, repo, write=True)
            self.assertEqual(man["cards_count"], 1)
            self.assertIn("WRITTEN", FORMATTERS["manifest"](man))
            self.assertTrue((repo / "docs/.repomem-manifest.json").exists())

            res_clean = run_lint(repo, repo)
            self.assertTrue(res_clean["passed"], res_clean)
            drift_res = run_drift(repo, repo)
            self.assertEqual(drift_res["stale_count"], 0)

            # Unregistered orphan doc must fail lint
            (inv_dir / "flows.md").write_text("# Flows\n", encoding="utf-8")
            res_orphan = run_lint(repo, repo)
            self.assertFalse(res_orphan["passed"])
            self.assertIn("unregistered_manifest_doc", {e["rule"] for e in res_orphan["errors"]})

    def test_suggest_domain_groups_and_scout(self) -> None:
        domains = [
            {"domain": "payment", "files": 40, "est_tokens": 80000, "modules_spanned": 4},
            {"domain": "refund", "files": 20, "est_tokens": 30000, "modules_spanned": 3},
            {"domain": "merchant", "files": 15, "est_tokens": 25000, "modules_spanned": 2},
        ]
        affs = [{"domain_a": "payment", "domain_b": "refund", "shared_commits": 10, "jaccard": 0.25}]
        groups = suggest_domain_groups(domains, affs)
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["group"], "payment")
        self.assertEqual(groups[0]["stems"], ["payment", "refund"])

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")
            (repo / "main.py").write_text("# WARNING: keep order\nprint(1)\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")
            sc = run_scout(repo)
            out = FORMATTERS["scout"](sc)
            self.assertIn("# scout:", out)
            self.assertIn("main.py", sc["entrypoint_samples"])

    def test_version_present(self) -> None:
        self.assertEqual(__version__, "1.0.0")

    def test_cli_no_args_prints_help_and_exits_zero(self) -> None:
        from contextlib import redirect_stdout
        import io
        from repomem.cli import main

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Core workflow:", out)
        self.assertIn("repomem scout", out)

    def test_cli_defaults_repo_to_cwd(self) -> None:
        from contextlib import redirect_stdout
        import io
        import os
        from repomem.cli import main

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")
            (repo / "AGENTS.md").write_text("# Demo\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            prev_cwd = Path.cwd()
            try:
                os.chdir(repo)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc_dry = main(["manifest", "--dry-run"])
                self.assertEqual(rc_dry, 0)
                self.assertFalse((repo / "docs/.repomem-manifest.json").exists())

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc_lint = main(["lint"])
                self.assertEqual(rc_lint, 0)
                self.assertIn("PASSED", buf.getvalue())
            finally:
                os.chdir(prev_cwd)

    def test_agent_ergonomics_optimizations(self) -> None:
        import os
        from repomem.archaeology import git_hotspots, paired_tests_in_scope, scan_warning_comments
        from repomem.formatter import _format_cbm_signal
        from repomem.preflight import detect_build_skeleton

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")

            # 1. Nested source/*.sln + subproject detection
            (repo / "source").mkdir()
            (repo / "source/Demo.sln").write_text("", encoding="utf-8")
            (repo / "source/Core").mkdir()
            (repo / "source/Core/Core.csproj").write_text("<Project/>", encoding="utf-8")
            skel = detect_build_skeleton(repo)
            self.assertIn("source/Demo.sln (dotnet)", skel["root_build_files"])
            self.assertIn("source/Core", skel["top_level_submodules"])

            # 2. GB18030 warning comment decoding + benign bare '回滚' noise filtering
            gbk_file = repo / "source/Core/CardService.cs"
            gbk_file.write_bytes(
                "/// 积分回滚接口\n// 禁止并发修改余额\npublic class CardService {}\n".encode("gb18030")
            )
            # 3. Cross-language test file must not pair with C# hotspot
            (repo / "web/tests").mkdir(parents=True)
            (repo / "web/tests/cardservice.test.js").write_text("// js test\n", encoding="utf-8")
            (repo / "source/Core.Tests").mkdir(parents=True)
            (repo / "source/Core.Tests/CardServiceTests.cs").write_text("// cs test\n", encoding="utf-8")

            # 4. Stalled branch commit dated 2 years ago must still be returned by HEAD-anchored window
            old_env = os.environ.copy()
            old_env["GIT_AUTHOR_DATE"] = "2024-01-15T10:00:00+0000"
            old_env["GIT_COMMITTER_DATE"] = "2024-01-15T10:00:00+0000"
            _git(repo, "add", ".")
            subprocess.run(
                ["git", "commit", "-m", "fix: guard card balance"],
                cwd=str(repo),
                env=old_env,
                capture_output=True,
                check=True,
            )

            hotspots = git_hotspots(repo, months=6)
            self.assertTrue(any(h["file"] == "source/Core/CardService.cs" for h in hotspots))

            warns = scan_warning_comments(repo, allowed_files={"source/Core/CardService.cs"})
            self.assertEqual(len(warns), 1)
            self.assertIn("禁止并发修改余额", warns[0]["text"])
            self.assertNotIn("积分回滚", warns[0]["text"])

            paired = paired_tests_in_scope(repo, [{"file": "source/Core/CardService.cs", "commits": 1}])
            self.assertEqual(paired.get("CardService"), ["source/Core.Tests/CardServiceTests.cs"])

            # 5. L1 overview.md aggregates sibling L2 watched_paths so drift does not miss changes
            dom = repo / "docs/domains/card"
            dom.mkdir(parents=True)
            (dom / "overview.md").write_text("# Card Overview\n- [Invariants](invariants.md)\n", encoding="utf-8")
            (dom / "invariants.md").write_text(
                "# Invariants\n- [FACT] `source/Core/CardService.cs:2`\n", encoding="utf-8"
            )
            man = run_manifest(repo, repo, write=True)
            self.assertEqual(man["empty_watched_cards"], [])
            manifest_data = json.loads((repo / "docs/.repomem-manifest.json").read_text(encoding="utf-8"))
            overview_entry = next(c for c in manifest_data["cards"] if c["doc"] == "docs/domains/card/overview.md")
            self.assertEqual(overview_entry["watched_paths"], ["source/Core/CardService.cs"])
            gbk_file.write_bytes(
                "/// 积分回滚接口\n// 禁止并发修改余额\npublic class CardService { int x; }\n".encode("gb18030")
            )
            drift = run_drift(repo, repo)
            stale_docs = {c["doc"] for c in drift["stale_cards"]}
            self.assertIn("docs/domains/card/overview.md", stale_docs)
            self.assertIn("docs/domains/card/invariants.md", stale_docs)

            # 6. Clean CBM signal formatting
            formatted = _format_cbm_signal({"rows": [{"decorator": "Service", "cnt": 12}]})
            self.assertEqual(formatted, "Service:12")


    def test_outline_branch_density_and_external_boundaries(self) -> None:
        from repomem.archaeology import run_archaeology
        from repomem.outline import run_outline

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            mod = repo / "src/sync"
            mod.mkdir(parents=True)

            # Long parameter list (>12 lines), high branch count (>=10), and `throw new` must not become fake methods
            adapter = mod / "VendorAdapter.java"
            params = ",\n".join(f"            int p{i}" for i in range(18))
            branches = "\n".join(f"        if (x == {i}) {{ throw new RuntimeException(\"e\"); }}" for i in range(12))
            adapter.write_text(
                "public class VendorAdapter {\n"
                "    public void handle(\n"
                + params
                + ")\n    {\n"
                + branches
                + "\n    }\n"
                "}\n",
                encoding="utf-8",
            )

            out = run_outline(repo, "src/sync/VendorAdapter.java")
            self.assertEqual(out["method_count"], 1)
            m = out["longest_methods"][0]
            self.assertEqual(m["name"], "handle")
            self.assertGreaterEqual(m["branches"], 12)
            self.assertIn("high_branch", m["risks"])

            arc = run_archaeology(repo, scope_path="src/sync")
            self.assertIn("VendorAdapter", arc.get("structural_map", {}).get("external_boundaries", []))


    def test_lint_ipv4_port_not_dead_pointer_and_check_loss(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
            subprocess.run(["git", "config", "user.name", "test"], cwd=str(repo), check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)

            (repo / "src").mkdir()
            (repo / "src/app.py").write_text("def handle_req():\n    return 1\n", encoding="utf-8")
            (repo / "src/other.py").write_text("X = 1\n", encoding="utf-8")
            (repo / "docs").mkdir()
            (repo / "AGENTS.md").write_text("# Repo\n- [Card](docs/card.md)\n", encoding="utf-8")
            card = repo / "docs/card.md"
            card.write_text(
                "# Card\n"
                "- Default listen: `127.0.0.1:18765` and `127.0.0.1:7681`\n"
                "- Env: `MY_SECRET_TIMEOUT`, `MY_RETRY_LIMIT`\n"
                "- Thresholds: quiet window 80ms, max payload 500KB, split 15 min\n"
                "- Func: `handle_req()` guarded by `TestHandleReq`\n"
                "- Source: `src/app.py` and `src/other.py`\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(repo), check=True)

            # IPv4:port must not trigger dead_pointer_file
            res0 = run_lint(repo)
            self.assertTrue(res0["passed"], res0)
            self.assertEqual(res0["error_count"], 0)

            # Edit card: drop MY_SECRET_TIMEOUT, 80ms, src/other.py (should warn),
            # drop TestHandleReq + handle_req() (should NOT nag),
            # move 15min + 500KB into split card (should NOT warn)
            (repo / "docs/mechanisms").mkdir()
            (repo / "docs/mechanisms/split.md").write_text(
                "# Split\n- Keep payload under 500KB and renew every 15min\n",
                encoding="utf-8",
            )
            card.write_text(
                "# Card\n"
                "- Default listen: `127.0.0.1:18765`\n"
                "- Env: `MY_RETRY_LIMIT`\n"
                "- Source: `src/app.py`\n",
                encoding="utf-8",
            )
            res = run_lint(repo, check_loss="HEAD")
            self.assertTrue(res["passed"], res)
            dropped = [w for w in res["warnings"] if w["rule"] == "dropped_identifier"]
            by_kind = {w["kind"]: w["missing"] for w in dropped}
            self.assertEqual(by_kind.get("const"), ["MY_SECRET_TIMEOUT"])
            self.assertEqual(by_kind.get("threshold"), ["80ms"])
            self.assertEqual(by_kind.get("path"), ["src/other.py"])
            self.assertNotIn("test", by_kind)
            self.assertNotIn("func", by_kind)

if __name__ == "__main__":
    unittest.main()
