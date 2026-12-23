"""scout: single-command high-level reconnaissance bundling preflight + inventory + domains + entrypoints + top archaeology."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from stat import S_ISREG
from typing import Any

from .archaeology import git_change_intelligence, git_hotspots, scan_warning_comments
from .common import classify_file, detect_module_roots, git_history_coverage, list_repo_files
from .domains import run_domains
from .inventory import run_inventory
from .preflight import run_preflight

_ENTRYPOINT_FILENAMES = {
    "program.cs", "startup.cs", "main.go", "main.py", "app.py", "manage.py",
    "index.ts", "index.tsx", "main.ts", "main.tsx", "app.ts", "app.tsx",
    "server.ts", "server.js", "application.java", "main.rs", "lib.rs",
}


def _find_entrypoint_samples(all_files: list[str], limit: int = 20) -> list[str]:
    hits: list[str] = []
    for f in all_files:
        p = Path(f)
        low = p.name.lower()
        if low in _ENTRYPOINT_FILENAMES or low.endswith(("application.java", ".sln")):
            hits.append(f)
        elif low.startswith(("vite.config.", "webpack.config.", "next.config.", "nuxt.config.")):
            hits.append(f)
        if len(hits) >= limit:
            break
    return hits



_WORK_UNIT_MAX_BYTES = 32_000
_WORK_UNIT_MAX_FILES = 24
_WORKSPACE_CONTAINERS = {"src", "source", "packages", "apps", "modules"}


def _work_unit_scope(path: Path, roots: set[str]) -> str:
    """Return the physical root path, avoiding collisions between same-named modules."""
    for parent in path.parents:
        if parent.as_posix() in roots:
            return parent.as_posix()
    for index, part in enumerate(path.parts[:-1]):
        if part.lower() not in _WORKSPACE_CONTAINERS:
            return Path(*path.parts[:index + 1]).as_posix()
    return "."


def build_work_units(
    repo: Path, all_files: list[str],
    max_source_bytes: int = _WORK_UNIT_MAX_BYTES,
    max_files: int = _WORK_UNIT_MAX_FILES,
) -> dict[str, Any]:
    """Build bounded, disjoint path batches over Scout-classified production sources."""
    if max_source_bytes < 1 or max_files < 1:
        raise ValueError("work unit limits must be positive")

    roots = detect_module_roots(all_files)
    repo = repo.resolve()
    scopes: dict[str, list[tuple[str, int]]] = defaultdict(list)
    oversized: list[dict[str, Any]] = []
    omitted: list[dict[str, str]] = []
    production = sorted({rel for rel in all_files if classify_file(rel) == "prod_source"})

    for rel in production:
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts:
            omitted.append({"path": rel, "reason": "invalid_relative_path"})
            continue
        candidate = repo / path
        try:
            if candidate.resolve() != candidate:
                omitted.append({"path": rel, "reason": "symlink_or_noncanonical_path"})
                continue
            info = candidate.lstat()
        except (OSError, RuntimeError):
            omitted.append({"path": rel, "reason": "unavailable"})
            continue
        if not S_ISREG(info.st_mode):
            omitted.append({"path": rel, "reason": "not_regular_file"})
            continue
        scope = _work_unit_scope(path, roots)
        if info.st_size > max_source_bytes:
            oversized.append({"path": rel, "scope": scope, "source_bytes": info.st_size})
            continue
        scopes[scope].append((rel, info.st_size))

    units: list[dict[str, Any]] = []
    for scope, files in sorted(scopes.items()):
        batch_limit = len(units)
        paths: list[str] = []
        size = 0
        for rel, file_size in files:
            if len(paths) >= max_files or size + file_size > max_source_bytes:
                units.append({"scope": scope, "batch": len(units) - batch_limit + 1,
                              "source_bytes": size, "paths": paths})
                paths, size = [], 0
            paths.append(rel)
            size += file_size
        if paths:
            units.append({"scope": scope, "batch": len(units) - batch_limit + 1,
                          "source_bytes": size, "paths": paths})

    covered = len(production) - len(oversized) - len(omitted)
    return {
        "limits": {"max_source_bytes": max_source_bytes, "max_files": max_files},
        "coverage": {
            "classified_production_paths": len(production),
            "batched_paths": covered,
            "oversized_indivisible_paths": len(oversized),
            "other_omitted_paths": len(omitted),
            "batched_pct": round(100 * covered / len(production), 1) if production else 0.0,
        },
        "units": units,
        "oversized": oversized,
        "omitted": omitted,
    }

def run_scout(repo: Path, months: int = 12, arch_months: int = 6) -> dict[str, Any]:
    """Run deterministic 1-shot reconnaissance for main-agent orchestration."""
    all_files = list_repo_files(repo)
    preflight = run_preflight(repo)
    inventory = run_inventory(repo)
    domains = run_domains(repo, months=months)
    git_intel = git_change_intelligence(repo, months=arch_months)
    hotspots = git_hotspots(repo, months=arch_months, top_n=10)
    warnings = scan_warning_comments(repo, limit=12, max_per_file=1)
    history_cov = git_history_coverage(repo, months=months)

    return {
        "repo": str(repo.resolve()),
        "git_head": preflight.get("git_head"),
        "preflight": preflight,
        "inventory": inventory,
        "domains": domains,
        "work_units": build_work_units(repo, all_files),
        "entrypoint_samples": _find_entrypoint_samples(all_files),
        "repo_archaeology": {
            "window_months": arch_months,
            "history_coverage": history_cov,
            "fix_heavy_files": git_intel["fix_heavy_files"][:8],
            "revert_commits": git_intel["revert_commits"][:6],
            "hidden_cochange_pairs": git_intel["hidden_cochange_pairs"][:6],
            "hotspots_top10": hotspots[:10],
            "warning_comments_sample": warnings[:10],
        },
    }
