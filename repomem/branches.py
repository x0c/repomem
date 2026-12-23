"""branches: remote branch divergence census and fork hotspot classifier."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from .common import run_cmd


def _resolve_base_ref(repo: Path, base: str | None = None) -> str:
    if base:
        return base
    for cand in ("origin/main", "origin/master", "HEAD"):
        rc, _, _ = run_cmd(["git", "rev-parse", "--verify", "--quiet", cand], cwd=repo, timeout=10)
        if rc == 0:
            return cand
    return "HEAD"


def _top_changed_dirs(repo: Path, base: str, ref: str, limit: int = 3) -> list[dict[str, Any]]:
    rc, out, _ = run_cmd(["git", "diff", "--name-only", f"{base}...{ref}"], cwd=repo, timeout=20)
    if rc != 0 or not out.strip():
        return []
    dirs: Counter[str] = Counter()
    for line in out.splitlines():
        p = line.strip()
        if not p:
            continue
        parts = p.split("/")
        key = "/".join(parts[:2]) if len(parts) >= 3 else (parts[0] if len(parts) >= 2 else "<root>")
        dirs[key] += 1
    return [{"dir": d, "files": c} for d, c in dirs.most_common(limit)]


def run_branches(
    repo: Path,
    base: str | None = None,
    top_n: int = 20,
    diff_top: int = 8,
) -> dict[str, Any]:
    """Audit remote branches for unmerged work and long-lived forks relative to base ref."""
    base_ref = _resolve_base_ref(repo, base=base)
    rc, out, _ = run_cmd(
        [
            "git", "for-each-ref",
            "--sort=-committerdate",
            "--format=%(refname:short)\t%(committerdate:short)\t%(objectname:short)",
            "refs/remotes",
        ],
        cwd=repo,
        timeout=20,
    )
    if rc != 0:
        return {"repo": str(repo.resolve()), "base_ref": base_ref, "error": "git for-each-ref failed"}

    all_remote: list[dict[str, Any]] = []
    ahead_branches: list[dict[str, Any]] = []
    merged_or_behind = 0

    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        ref, date, sha = parts
        if ref.endswith("/HEAD") or ref == base_ref:
            continue
        rc_ab, ab, _ = run_cmd(
            ["git", "rev-list", "--left-right", "--count", f"{base_ref}...{ref}"],
            cwd=repo,
            timeout=10,
        )
        if rc_ab != 0 or not ab.strip():
            continue
        nums = ab.strip().split()
        if len(nums) != 2 or not (nums[0].isdigit() and nums[1].isdigit()):
            continue
        behind, ahead = int(nums[0]), int(nums[1])
        entry = {
            "branch": ref,
            "date": date,
            "sha": sha,
            "ahead": ahead,
            "behind": behind,
            "status": "diverged" if (ahead > 0 and behind > 0) else ("ahead_only" if ahead > 0 else "merged_or_behind"),
        }
        all_remote.append(entry)
        if ahead > 0:
            ahead_branches.append(entry)
        else:
            merged_or_behind += 1

    ahead_branches.sort(key=lambda x: (-x["ahead"], x["branch"]))
    top_ahead = ahead_branches[:top_n]

    for idx, item in enumerate(top_ahead):
        if idx < diff_top:
            item["top_changed_dirs"] = _top_changed_dirs(repo, base_ref, item["branch"])
        else:
            item["top_changed_dirs"] = []

    return {
        "repo": str(repo.resolve()),
        "base_ref": base_ref,
        "total_remote_branches": len(all_remote),
        "ahead_count": len(ahead_branches),
        "merged_or_behind_count": merged_or_behind,
        "top_ahead_branches": top_ahead,
    }
