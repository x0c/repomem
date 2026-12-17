"""CLI entrypoint for repomem (9 deterministic, language-agnostic subcommands)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .archaeology import run_archaeology
from .common import emit_json
from .docs_ops import run_drift, run_lint, run_manifest
from .domains import run_domains
from .formatter import FORMATTERS
from .inventory import run_inventory
from .preflight import run_preflight
from .scout import run_scout
from .trace import run_trace


def _emit(command: str, data: dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        emit_json(data)
    else:
        print(FORMATTERS[command](data))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="repomem",
        description="Language-agnostic codebase reverse-engineering & progressive-disclosure doc CLI.",
    )
    p.add_argument("--version", action="version", version=f"repomem {__version__}")

    fmt_parent = argparse.ArgumentParser(add_help=False)
    fmt_parent.add_argument(
        "--format",
        choices=["compact", "json"],
        default="compact",
        help="Output format: compact (default, ~80%% fewer tokens for Agents) or json",
    )

    sub = p.add_subparsers(dest="command", required=True)

    # 1. scout (1-shot high-level recon)
    s_sc = sub.add_parser("scout", parents=[fmt_parent], help="1-shot high-level recon: preflight + inventory + suggested domain groups + entrypoints + top archaeology")
    s_sc.add_argument("repo", type=Path)
    s_sc.add_argument("--months", type=int, default=12)
    s_sc.add_argument("--arch-months", type=int, default=6)

    # 2. preflight
    s_pre = sub.add_parser("preflight", parents=[fmt_parent], help="Check >2MB non-source files, .cbmignore, CBM status, build skeleton")
    s_pre.add_argument("repo", type=Path)
    s_pre.add_argument("--threshold-mb", type=float, default=2.0)
    s_pre.add_argument("--write-cbmignore", action="store_true", help="Append uncovered >2MB non-source files to .cbmignore")

    # 3. inventory
    s_inv = sub.add_parser("inventory", parents=[fmt_parent], help="100%% prod structural buckets, @/[Attr] frequency discovery, CBM signals")
    s_inv.add_argument("repo", type=Path)
    s_inv.add_argument("--top", type=int, default=35)

    # 4. domains
    s_dom = sub.add_parser("domains", parents=[fmt_parent], help="Manifest-based cross-module logical domains + co-change group clustering")
    s_dom.add_argument("repo", type=Path)
    s_dom.add_argument("--months", type=int, default=12)
    s_dom.add_argument("--min-cochange", type=int, default=3)

    # 5. trace
    s_tr = sub.add_parser("trace", parents=[fmt_parent], help="Filtered call skeleton (CALLS ∩ IMPORTS + USAGE Sinks) and paired tests")
    s_tr.add_argument("repo", type=Path)
    s_tr.add_argument("--symbol", required=True, help="Class or qualified symbol name")

    # 6. archaeology
    s_arc = sub.add_parser("archaeology", parents=[fmt_parent], help="Structural census, hotspots, fix/revert/race commits, warning comments, paired tests")
    s_arc.add_argument("repo", type=Path)
    s_arc.add_argument("--path", default=None, help="Optional repo-relative directory scope")
    s_arc.add_argument("--domain", default=None, help="Optional logical domain stem(s) (comma-separated, e.g. tier or cust,customer)")
    s_arc.add_argument("--mechanism", default=None, help="Optional cross-cutting mechanism name (e.g. auth-permission or envguard)")
    s_arc.add_argument("--months", type=int, default=6)

    # 7. manifest
    s_man = sub.add_parser("manifest", parents=[fmt_parent], help="Deterministically generate/update docs/.repomem-manifest.json from docs/**/*.md pointers")
    s_man.add_argument("repo", type=Path)
    s_man.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for pilot runs)")
    s_man.add_argument("--dry-run", action="store_true", help="Compute manifest summary without writing file")

    # 8. drift
    s_dr = sub.add_parser("drift", parents=[fmt_parent], help="Detect stale doc cards via docs/.repomem-manifest.json vs Git HEAD")
    s_dr.add_argument("repo", type=Path)
    s_dr.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for pilot runs)")

    # 9. lint
    s_ln = sub.add_parser("lint", parents=[fmt_parent], help="Validate L0/L1/L2 line caps, file:line pointers, links, manifest, and hygiene")
    s_ln.add_argument("repo", type=Path)
    s_ln.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for pilot runs)")
    s_ln.add_argument("--fix", action="store_true", help="Auto-fix unambiguous short/ellipsis file:line pointers in place")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo: Path = args.repo.resolve()
    if not repo.exists():
        print(f"Error: repo path does not exist: {repo}", file=sys.stderr)
        return 2

    if args.command == "scout":
        _emit("scout", run_scout(repo, months=args.months, arch_months=args.arch_months), args.format)
    elif args.command == "preflight":
        _emit("preflight", run_preflight(repo, threshold_mb=args.threshold_mb, write_cbmignore=args.write_cbmignore), args.format)
    elif args.command == "inventory":
        _emit("inventory", run_inventory(repo, top_n=args.top), args.format)
    elif args.command == "domains":
        _emit("domains", run_domains(repo, months=args.months, min_cochange=args.min_cochange), args.format)
    elif args.command == "trace":
        _emit("trace", run_trace(repo, symbol=args.symbol), args.format)
    elif args.command == "archaeology":
        res = run_archaeology(repo, scope_path=args.path, domain=args.domain, mechanism=args.mechanism, months=args.months)
        _emit("archaeology", res, args.format)
        if res.get("error"):
            return 1
    elif args.command == "manifest":
        _emit("manifest", run_manifest(repo, docs_root=args.docs_root, write=not args.dry_run), args.format)
    elif args.command == "drift":
        _emit("drift", run_drift(repo, docs_root=args.docs_root), args.format)
    elif args.command == "lint":
        res = run_lint(repo, docs_root=args.docs_root, fix=args.fix)
        _emit("lint", res, args.format)
        return 0 if res["passed"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
