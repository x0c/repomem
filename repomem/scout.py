"""scout: single-command high-level reconnaissance bundling preflight + inventory + domains + entrypoints + top archaeology."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .archaeology import git_change_intelligence, git_hotspots, scan_warning_comments
from .common import list_repo_files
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


def run_scout(repo: Path, months: int = 12, arch_months: int = 6) -> dict[str, Any]:
    """Run deterministic 1-shot reconnaissance for main-agent orchestration."""
    all_files = list_repo_files(repo)
    preflight = run_preflight(repo)
    inventory = run_inventory(repo)
    domains = run_domains(repo, months=months)
    git_intel = git_change_intelligence(repo, months=arch_months)
    hotspots = git_hotspots(repo, months=arch_months, top_n=10)
    warnings = scan_warning_comments(repo, limit=12, max_per_file=1)

    return {
        "repo": str(repo.resolve()),
        "git_head": preflight.get("git_head"),
        "preflight": preflight,
        "inventory": inventory,
        "domains": domains,
        "entrypoint_samples": _find_entrypoint_samples(all_files),
        "repo_archaeology": {
            "window_months": arch_months,
            "fix_heavy_files": git_intel["fix_heavy_files"][:8],
            "revert_commits": git_intel["revert_commits"][:6],
            "hidden_cochange_pairs": git_intel["hidden_cochange_pairs"][:6],
            "hotspots_top10": hotspots[:10],
            "warning_comments_sample": warnings[:10],
        },
    }
