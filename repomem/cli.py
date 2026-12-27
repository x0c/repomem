"""CLI entrypoint for repomem."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .archaeology import run_archaeology
from .branches import run_branches
from .common import clean_run_cache, emit_json, run_cache_dir
from .coverage import run_coverage, run_handoff
from .docs_ops import (
    cleanup_verify_cache, run_drift, run_lint, run_manifest, run_verify,
    run_verify_batch, run_verify_list_pointers, run_verify_list_pointers_batch,
)
from .domains import run_domains
from .formatter import FORMATTERS
from .inventory import run_inventory
from .outline import run_outline
from .preflight import run_preflight
from .scout import run_scout
from .trace import run_trace

_EPILOG = """workflow groups:
  Core workflow:  scout, manifest, verify, drift, lint, coverage, handoff
  Deep recon:     preflight, inventory, domains, trace, outline, archaeology, branches

quick start:
  repomem scout                   # 1-shot recon of current repo
  repomem outline --file src/Big.cs  # method spans, attributes & risk flags for giant files
  repomem manifest                # register docs without marking them verified
  repomem verify --card docs/file.md --anchor src/file.ts:42=Symbol
  repomem lint --fix              # verify file:line pointers, links & hygiene
  repomem coverage                # audit recall gaps against giant & high-churn files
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
        help="Verify source anchors for one or more registered cards against committed source",
    )
    _add_repo_arg(s_verify)
    s_verify.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root")
    s_verify.add_argument("--card", default=None, help="Card path relative to the documentation root (omit with --list-pointers or --batch-file for batch mode)")
    s_verify.add_argument("--anchor", action="append", default=[], help="PATH:LINE[-END]=IDENTIFIER; repeat for every pointer")
    s_verify.add_argument(
        "--anchors-file", type=str, default=None,
        help="Read PATH:LINE[-END]=IDENTIFIER anchors for --card from a file (one per line, '-' for stdin; ignores blanks and # comments)",
    )
    s_verify.add_argument(
        "--batch-file", type=str, default=None,
        help="Batch verify multiple cards from a JSON file ('-' for stdin) mapping card path -> list of PATH:LINE[-END]=IDENTIFIER anchors",
    )
    s_verify.add_argument(
        "--list-pointers", action="store_true",
        help="Read-only: list documented pointers with committed source lines and code identifiers (for --card, or all pending cards if --card is omitted)",
    )
    s_verify.add_argument(
        "--save", action="store_true",
        help="With --list-pointers: save full output to CLI-managed cache (~/.cache/repomem/<repo>/) and print a compact summary + path",
    )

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
    s_ln.add_argument(
        "--check-loss",
        nargs="?",
        const="HEAD",
        default=None,
        metavar="REF",
        help="Warn on env/const, numeric threshold, or source-path anchors dropped vs git REF (default: HEAD)",
    )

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
        help="Structural census, hotspots, fix/revert/race commits, warning comments, and paired tests (use --months 0 for all-time)",
    )
    _add_repo_arg(s_arc)
    s_arc.add_argument("--path", default=None, help="Optional repo-relative directory scope")
    s_arc.add_argument("--domain", default=None, help="Optional logical domain stem(s) (comma-separated, e.g. order or cust,customer)")
    s_arc.add_argument("--mechanism", default=None, help="Optional cross-cutting mechanism name (e.g. auth-permission or envguard)")
    s_arc.add_argument("--months", type=int, default=6, help="Lookback window in months anchored to HEAD (0 = all-time history)")

    s_cov = sub.add_parser(
        "coverage",
        parents=[fmt_parent],
        help="Audit recall gaps against top giant files, all-time churn hotspots, and physical modules",
    )
    _add_repo_arg(s_cov)
    s_cov.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for read-only audits)")
    s_cov.add_argument("--top", type=int, default=20, help="Top-N giant and churn files to audit (default: 20)")

    s_out = sub.add_parser(
        "outline",
        parents=[fmt_parent],
        help="Structural outline, method line spans, attribute census, and risk flags for oversized source files",
    )
    _add_repo_arg(s_out)
    s_out.add_argument("--file", required=True, help="Repo-relative path to the source file to outline")
    s_out.add_argument("--top", type=int, default=30, help="Maximum longest/risky methods to display (default: 30)")

    s_br = sub.add_parser(
        "branches",
        parents=[fmt_parent],
        help="Audit remote branches for unmerged work and long-lived forks relative to base ref",
    )
    _add_repo_arg(s_br)
    s_br.add_argument("--base", default=None, help="Base ref to compare against (default: origin/main, origin/master, or HEAD)")
    s_br.add_argument("--top", type=int, default=20, help="Top-N ahead remote branches to list (default: 20)")

    s_clean = sub.add_parser(
        "clean",
        parents=[fmt_parent],
        help="Remove CLI-managed temporary process files (~/.cache/repomem/<repo>/) for this repository",
    )
    _add_repo_arg(s_clean)

    s_ho = sub.add_parser(
        "handoff",
        parents=[fmt_parent],
        help="Emit a compact, deterministic session handoff receipt (HEAD freshness, drift, recall gaps, next targets)",
    )
    _add_repo_arg(s_ho)
    s_ho.add_argument("--docs-root", type=Path, default=None, help="Optional external docs root (for read-only audits)")
    s_ho.add_argument("--top", type=int, default=10, help="Top-N targets to consider (default: 10)")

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
        if args.list_pointers:
            if args.card:
                res = run_verify_list_pointers(repo, args.card, docs_root=args.docs_root)
            else:
                res = run_verify_list_pointers_batch(repo, docs_root=args.docs_root)
            if args.save and not res.get("error"):
                cache_dir = run_cache_dir(repo, create=True)
                ext = "json" if args.format == "json" else "txt"
                out_file = cache_dir / f"verify-pointers.{ext}"
                if args.format == "json":
                    out_file.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
                else:
                    out_file.write_text(FORMATTERS["verify"](res) + "\n", encoding="utf-8")
                summary = {
                    "mode": "list-pointers-saved",
                    "verified": False,
                    "git_head": res.get("git_head", ""),
                    "saved_path": str(out_file),
                    "cache_dir": str(cache_dir),
                    "cards_count": res.get("cards_count", 1 if args.card else 0),
                    "total_pointers": res.get("total_pointers", res.get("pointer_count", 0)),
                    "unanchorable_count": res.get("unanchorable_count", 0),
                }
                _emit("verify", summary, args.format)
                return 0
            _emit("verify", res, args.format)
            return 1 if res.get("error") else 0
        if args.batch_file:
            batch_path: Path | None = None
            try:
                if args.batch_file == "-":
                    raw_json = sys.stdin.read()
                else:
                    batch_path = Path(args.batch_file).expanduser()
                    raw_json = batch_path.read_text(encoding="utf-8")
                payload = json.loads(raw_json)
            except (OSError, ValueError) as exc:
                res = {"mode": "batch", "verified": False, "error": f"invalid --batch-file: {exc}"}
                _emit("verify", res, args.format)
                return 1
            res = run_verify_batch(repo, payload, docs_root=args.docs_root)
            if res.get("verified"):
                cleaned = cleanup_verify_cache(repo, batch_file_path=batch_path)
                if cleaned:
                    res["cleaned_cache_files"] = cleaned
            _emit("verify", res, args.format)
            return 0 if res.get("verified") else 1
        if not args.card:
            res = {
                "card": "",
                "verified": False,
                "error": "provide --card (with --anchor/--anchors-file/--list-pointers), --list-pointers (all pending cards), or --batch-file <json|->",
            }
            _emit("verify", res, args.format)
            return 1
        anchors = list(args.anchor or [])
        if args.anchors_file:
            if args.anchors_file == "-":
                raw_lines = sys.stdin.read().splitlines()
            else:
                raw_lines = Path(args.anchors_file).read_text(encoding="utf-8").splitlines()
            for line in raw_lines:
                s = line.strip()
                if s and not s.startswith("#"):
                    anchors.append(s)
        if not anchors:
            res = {"card": args.card, "verified": False, "error": "provide --anchor, --anchors-file, or --list-pointers"}
        else:
            res = run_verify(repo, args.card, anchors, docs_root=args.docs_root)
        _emit("verify", res, args.format)
        return 0 if res["verified"] else 1
    elif args.command == "drift":
        res = run_drift(repo, docs_root=args.docs_root)
        _emit("drift", res, args.format)
        return 0 if res.get("passed") else 1
    elif args.command == "lint":
        res = run_lint(repo, docs_root=args.docs_root, fix=args.fix, check_loss=args.check_loss)
        _emit("lint", res, args.format)
        return 0 if res["passed"] else 1
    elif args.command == "coverage":
        _emit("coverage", run_coverage(repo, docs_root=args.docs_root, top_n=args.top), args.format)
    elif args.command == "outline":
        res = run_outline(repo, file_path=args.file, top_n=args.top)
        _emit("outline", res, args.format)
        if res.get("error"):
            return 1
    elif args.command == "branches":
        res = run_branches(repo, base=args.base, top_n=args.top)
        _emit("branches", res, args.format)
        if res.get("error"):
            return 1
    elif args.command == "clean":
        _emit("clean", clean_run_cache(repo), args.format)
    elif args.command == "handoff":
        _emit("handoff", run_handoff(repo, docs_root=args.docs_root, top_n=args.top), args.format)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
