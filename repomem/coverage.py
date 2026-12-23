"""coverage & handoff: recall/blind-spot audit against top giant & all-time churn files, plus deterministic session handoff."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .common import (
    classify_file,
    detect_module_roots,
    git_head_status,
    list_repo_files,
    resolve_module,
    run_cmd,
)
from .docs_ops import _iter_pointers, _resolve_manifest_path, run_drift


def _collect_documented_paths(docs_root: Path) -> tuple[set[str], int]:
    """Collect all repo-relative source paths referenced by manifest watched_paths and docs/**/*.md pointers."""
    covered: set[str] = set()
    docs_count = 0

    manifest_path = _resolve_manifest_path(docs_root, for_write=False)
    if manifest_path.exists():
        try:
            obj = json.loads(manifest_path.read_text(encoding="utf-8"))
            for card in obj.get("cards", []):
                for p in card.get("watched_paths", []) or []:
                    if isinstance(p, str) and p:
                        covered.add(p)
        except (OSError, json.JSONDecodeError):
            pass

    doc_files: list[Path] = []
    if (docs_root / "AGENTS.md").exists():
        doc_files.append(docs_root / "AGENTS.md")
    docs_dir = docs_root / "docs"
    if docs_dir.exists():
        doc_files.extend(sorted(docs_dir.rglob("*.md")))

    for dp in doc_files:
        if ".repomem-notes" in dp.parts or ".xray-notes" in dp.parts:
            continue
        docs_count += 1
        try:
            text = dp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for fpath, _, _, _ in _iter_pointers(text):
            covered.add(fpath)

    return covered, docs_count


def _all_time_prod_churn(repo: Path, prod_set: set[str]) -> Counter[str]:
    """Count all-time non-merge commits touching each production source file."""
    rc, out, _ = run_cmd(
        ["git", "log", "--no-merges", "--name-only", "--pretty=format:"],
        cwd=repo,
        timeout=40,
    )
    counts: Counter[str] = Counter()
    if rc != 0:
        return counts
    for line in out.splitlines():
        f = line.strip()
        if f and f in prod_set:
            counts[f] += 1
    return counts


def _fast_line_count(path: Path) -> int:
    try:
        raw = path.read_bytes()
    except OSError:
        return 0
    if not raw:
        return 0
    return raw.count(b"\n") + (0 if raw.endswith(b"\n") else 1)


def run_coverage(
    repo: Path,
    docs_root: Path | None = None,
    top_n: int = 20,
) -> dict[str, Any]:
    """Audit documentation recall against top giant files, all-time churn hotspots, and physical modules."""
    root = docs_root or repo
    all_files = list_repo_files(repo)
    module_roots = detect_module_roots(all_files)
    prod_files = [f for f in all_files if classify_file(f) == "prod_source"]
    prod_set = set(prod_files)

    documented_paths, docs_scanned = _collect_documented_paths(root)
    covered_prod = documented_paths & prod_set

    # Compute LOC & module aggregates
    file_lines: dict[str, int] = {}
    mod_total_loc: Counter[str] = Counter()
    mod_cov_loc: Counter[str] = Counter()
    mod_total_files: Counter[str] = Counter()
    mod_cov_files: Counter[str] = Counter()

    for rel in prod_files:
        loc = _fast_line_count(repo / rel)
        file_lines[rel] = loc
        mod = resolve_module(rel, module_roots)
        mod_total_loc[mod] += loc
        mod_total_files[mod] += 1
        if rel in covered_prod:
            mod_cov_loc[mod] += loc
            mod_cov_files[mod] += 1

    churn = _all_time_prod_churn(repo, prod_set)

    # Top-N giant files
    giants_sorted = sorted(prod_files, key=lambda f: (-file_lines[f], f))[:top_n]
    giant_covered = sum(1 for f in giants_sorted if f in covered_prod)
    uncovered_giants = [
        {
            "file": f,
            "lines": file_lines[f],
            "commits": churn.get(f, 0),
            "module": resolve_module(f, module_roots),
        }
        for f in giants_sorted
        if f not in covered_prod
    ]

    # Top-N all-time churn hotspots
    churn_sorted = [f for f, _ in churn.most_common(top_n)]
    churn_covered = sum(1 for f in churn_sorted if f in covered_prod)
    uncovered_churn = [
        {
            "file": f,
            "commits": churn[f],
            "lines": file_lines.get(f, 0),
            "module": resolve_module(f, module_roots),
        }
        for f in churn_sorted
        if f not in covered_prod
    ]

    # Priority uncovered targets ranked by lines * (commits + 1)
    uncovered_all = [f for f in prod_files if f not in covered_prod]
    uncovered_all.sort(key=lambda f: (-(file_lines[f] * (churn.get(f, 0) + 1)), -file_lines[f], f))
    priority_targets = [
        {
            "file": f,
            "lines": file_lines[f],
            "commits": churn.get(f, 0),
            "score": file_lines[f] * (churn.get(f, 0) + 1),
            "module": resolve_module(f, module_roots),
        }
        for f in uncovered_all[:top_n]
    ]

    # Uncovered or low-coverage modules (sorted by total LOC desc)
    module_gaps: list[dict[str, Any]] = []
    for mod, tot_loc in mod_total_loc.most_common(15):
        cov_loc = mod_cov_loc.get(mod, 0)
        pct = round(100.0 * cov_loc / tot_loc, 1) if tot_loc else 0.0
        module_gaps.append({
            "module": mod,
            "files": mod_total_files[mod],
            "covered_files": mod_cov_files.get(mod, 0),
            "total_loc": tot_loc,
            "covered_loc": cov_loc,
            "loc_coverage_pct": pct,
        })
    uncovered_modules = [m for m in module_gaps if m["loc_coverage_pct"] == 0.0]

    total_loc = sum(file_lines.values())
    covered_loc = sum(file_lines[f] for f in covered_prod)

    return {
        "repo": str(repo.resolve()),
        "docs_root": str(root.resolve()),
        "top_n": top_n,
        "docs_scanned": docs_scanned,
        "summary": {
            "total_prod_files": len(prod_files),
            "covered_prod_files": len(covered_prod),
            "file_coverage_pct": round(100.0 * len(covered_prod) / len(prod_files), 1) if prod_files else 0.0,
            "total_prod_loc": total_loc,
            "covered_prod_loc": covered_loc,
            "loc_coverage_pct": round(100.0 * covered_loc / total_loc, 1) if total_loc else 0.0,
            "top_giant_covered": giant_covered,
            "top_giant_total": len(giants_sorted),
            "top_giant_pct": round(100.0 * giant_covered / len(giants_sorted), 1) if giants_sorted else 100.0,
            "top_churn_covered": churn_covered,
            "top_churn_total": len(churn_sorted),
            "top_churn_pct": round(100.0 * churn_covered / len(churn_sorted), 1) if churn_sorted else 100.0,
        },
        "uncovered_giants": uncovered_giants,
        "uncovered_churn": uncovered_churn,
        "priority_targets": priority_targets,
        "module_coverage": module_gaps,
        "uncovered_modules": uncovered_modules,
    }


def run_handoff(
    repo: Path,
    docs_root: Path | None = None,
    top_n: int = 10,
) -> dict[str, Any]:
    """Produce a concise, deterministic handoff receipt for multi-session or multi-agent continuation."""
    root = docs_root or repo
    git_status = git_head_status(repo)
    drift = run_drift(repo, docs_root=docs_root)
    cov = run_coverage(repo, docs_root=docs_root, top_n=top_n)

    next_targets = cov["priority_targets"][:5]
    return {
        "repo": str(repo.resolve()),
        "docs_root": str(root.resolve()),
        "read_only_external_docs": root.resolve() != repo.resolve(),
        "git_status": git_status,
        "drift_summary": {
            "exists": drift.get("exists", True),
            "total_cards": drift.get("total_cards", 0),
            "fresh_count": drift.get("fresh_count", 0),
            "stale_count": drift.get("stale_count", 0),
            "unverified_count": drift.get("unverified_count", 0),
            "stale_cards": [c["doc"] for c in drift.get("stale_cards", [])[:5]],
            "error": drift.get("error"),
        },
        "coverage_summary": cov["summary"],
        "next_priority_targets": next_targets,
        "uncovered_modules": [m["module"] for m in cov["uncovered_modules"][:5]],
    }
