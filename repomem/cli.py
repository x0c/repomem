"""CLI entrypoint for repomem."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .archaeology import run_archaeology
from .common import emit_json
from .docs_ops import run_drift, run_lint, run_manifest, run_verify
from .domains import run_domains
from .formatter import FORMATTERS
from .inventory import run_inventory
from .preflight import run_preflight
from .scout import run_scout
from .trace import run_trace

_EPILOG = """workflow groups:
  Core workflow:  scout, manifest, verify, drift, lint
  Deep recon:     preflight, inventory, domains, trace, archaeology

quick start:
  repomem scout                   # 1-shot recon of current repo
  repomem manifest                # register docs without marking them verified
  repomem verify --card docs/file.md --anchor src/file.ts:42=Symbol
  repomem lint --fix              # verify file:line pointers, links & hygiene
  repomem drift                   # list stale vs. fresh memory cards
"""


def _emit(command: str, data: dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        emit_json(data)
    else:
        print(FORMATTERS[command](data))


def _add_repo_arg(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "repo",
        nargs="?",
        default=Path("."),
        type=Path,
        help="Target repository path (default: current directory)",
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="repomem",
        description="Language-agnostic repository memory & progressive-disclosure doc CLI.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"repomem {__version__}")

    fmt_parent = argparse.ArgumentParser(add_help=False)
    fmt_parent.add_argument(
        "--format",
        choices=["compact", "json"],
        default="compact",
        help="Output format: compact (default, ~80%% fewer tokens for Agents) or json",
    )

    sub = p.add_subparsers(dest="command")

    # Core workflow
    s_sc = sub.add_parser(
        "scout",
        parents=[fmt_parent],
        help="1-shot high-level recon: preflight + inventory + suggested domain groups + entrypoints + top archaeology",
    )
    _add_repo_arg(s_sc)
    s_sc.add_argument("--months", type=int, default=12)
    s_sc.add_argument("--arch-months", type=int, default=6)

    s_man = sub.add_parser(
        "manifest",
        parents=[fmt_parent],
        help="Deterministically generate/update docs/.repomem-manifest.json from docs/**/*.md pointers",
    )
    _add_repo_arg(s_man)
    s_man.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for pilot runs)")
    s_man.add_argument("--dry-run", action="store_true", help="Compute manifest summary without writing file")

    s_verify = sub.add_parser(
        "verify", parents=[fmt_parent],
        help="Verify source anchors for one registered card against committed source",
    )
    _add_repo_arg(s_verify)
    s_verify.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root")
    s_verify.add_argument("--card", required=True, help="Card path relative to the documentation root")
    s_verify.add_argument("--anchor", required=True, action="append", help="PATH:LINE[-END]=IDENTIFIER; repeat for every pointer")

    s_dr = sub.add_parser(
        "drift",
        parents=[fmt_parent],
        help="Report fresh, stale and unverified cards against Git HEAD, index and working tree",
    )
    _add_repo_arg(s_dr)
    s_dr.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for pilot runs)")

    s_ln = sub.add_parser(
        "lint",
        parents=[fmt_parent],
        help="Validate L0/L1/L2 line caps, file:line pointers, links, manifest, and hygiene",
    )
    _add_repo_arg(s_ln)
    s_ln.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for pilot runs)")
    s_ln.add_argument("--fix", action="store_true", help="Auto-fix unambiguous short/ellipsis file:line pointers in place")

    # Deep recon
    s_pre = sub.add_parser(
        "preflight",
        parents=[fmt_parent],
        help="Check >2MB non-source files, .cbmignore, optional codebase-memory-mcp status, and build skeleton",
    )
    _add_repo_arg(s_pre)
    s_pre.add_argument("--threshold-mb", type=float, default=2.0)
    s_pre.add_argument("--write-cbmignore", action="store_true", help="Append uncovered >2MB non-source files to .cbmignore")

    s_inv = sub.add_parser(
        "inventory",
        parents=[fmt_parent],
        help="100%% prod structural buckets, decorator/attribute frequency discovery, optional graph signals",
    )
    _add_repo_arg(s_inv)
    s_inv.add_argument("--top", type=int, default=35)

    s_dom = sub.add_parser(
        "domains",
        parents=[fmt_parent],
        help="Manifest-based cross-module logical domains + co-change group clustering",
    )
    _add_repo_arg(s_dom)
    s_dom.add_argument("--months", type=int, default=12)
    s_dom.add_argument("--min-cochange", type=int, default=3)

    s_tr = sub.add_parser(
        "trace",
        parents=[fmt_parent],
        help="Filtered call skeleton (calls/imports + persistence sinks) and paired tests for a symbol",
    )
    _add_repo_arg(s_tr)
    s_tr.add_argument("--symbol", required=True, help="Class or qualified symbol name")

    s_arc = sub.add_parser(
        "archaeology",
        parents=[fmt_parent],
        help="Structural census, hotspots, fix/revert/race commits, warning comments, and paired tests",
    )
    _add_repo_arg(s_arc)
    s_arc.add_argument("--path", default=None, help="Optional repo-relative directory scope")
    s_arc.add_argument("--domain", default=None, help="Optional logical domain stem(s) (comma-separated, e.g. order or cust,customer)")
    s_arc.add_argument("--mechanism", default=None, help="Optional cross-cutting mechanism name (e.g. auth-permission or envguard)")
    s_arc.add_argument("--months", type=int, default=6)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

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
        res = run_manifest(repo, docs_root=args.docs_root, write=not args.dry_run)
        _emit("manifest", res, args.format)
        return 1 if res.get("error") else 0
    elif args.command == "verify":
        res = run_verify(repo, args.card, args.anchor, docs_root=args.docs_root)
        _emit("verify", res, args.format)
        return 0 if res["verified"] else 1
    elif args.command == "drift":
        res = run_drift(repo, docs_root=args.docs_root)
        _emit("drift", res, args.format)
        return 0 if res.get("passed") else 1
    elif args.command == "lint":
        res = run_lint(repo, docs_root=args.docs_root, fix=args.fix)
        _emit("lint", res, args.format)
        return 0 if res["passed"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
