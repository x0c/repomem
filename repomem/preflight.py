"""preflight: Large-file OOM guard, .cbmignore audit (gitignore-style glob matching), CBM status, build skeleton."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path
from typing import Any

from .common import IGNORED_DIRS, SOURCE_EXTS, cbm_cli, cbm_project_name, run_cmd

BUILD_MARKERS = {
    "pom.xml": "maven",
    "build.gradle": "gradle",
    "build.gradle.kts": "gradle-kts",
    "package.json": "node",
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "go.mod": "go",
    "Cargo.toml": "rust",
    "Makefile": "make",
    "CMakeLists.txt": "cmake",
}


def scan_large_files(repo: Path, threshold_mb: float = 2.0) -> list[dict[str, Any]]:
    threshold_bytes = int(threshold_mb * 1024 * 1024)
    large: list[dict[str, Any]] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for fn in files:
            full = Path(root) / fn
            try:
                size = full.stat().st_size
            except OSError:
                continue
            if size >= threshold_bytes:
                rel = str(full.relative_to(repo))
                large.append({
                    "path": rel,
                    "size_mb": round(size / (1024 * 1024), 2),
                    "is_source": full.suffix.lower() in SOURCE_EXTS,
                })
    large.sort(key=lambda x: x["size_mb"], reverse=True)
    return large


def detect_build_skeleton(repo: Path) -> dict[str, Any]:
    root_markers: list[str] = []
    submodules: list[str] = []

    for name, kind in BUILD_MARKERS.items():
        if (repo / name).exists():
            root_markers.append(f"{name} ({kind})")

    wrapper_dirs = {"src", "source", "packages", "apps", "modules", "services"}
    for p in repo.iterdir():
        if p.is_file() and p.suffix.lower() in {".sln", ".csproj"}:
            root_markers.append(f"{p.name} (dotnet)")
        elif p.is_dir() and p.name not in IGNORED_DIRS and not p.name.startswith("."):
            has_root_manifest = any((p / m).exists() for m in BUILD_MARKERS) or any(
                child.suffix.lower() == ".csproj" for child in p.iterdir() if child.is_file()
            )
            if has_root_manifest:
                submodules.append(p.name)
            elif p.name.lower() in wrapper_dirs:
                for child in p.iterdir():
                    if child.is_file() and child.suffix.lower() in {".sln", ".csproj"}:
                        root_markers.append(f"{p.name}/{child.name} (dotnet)")
                    elif child.is_dir() and child.name not in IGNORED_DIRS and not child.name.startswith("."):
                        if any((child / m).exists() for m in BUILD_MARKERS) or any(
                            gc.suffix.lower() == ".csproj" for gc in child.iterdir() if gc.is_file()
                        ):
                            submodules.append(f"{p.name}/{child.name}")

    return {
        "root_build_files": sorted(set(root_markers)),
        "top_level_submodules": sorted(set(submodules)),
    }


def read_cbmignore(repo: Path) -> list[str]:
    p = repo / ".cbmignore"
    if not p.exists():
        return []
    lines = []
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            lines.append(s)
    return lines


def matches_ignore_rule(rel_path: str, rule: str) -> bool:
    """Match gitignore/cbmignore-style patterns including **, trailing /, and basename globs."""
    norm_path = rel_path.replace("\\", "/").lstrip("/")
    r = rule.replace("\\", "/").strip()
    if not r or r.startswith("!"):
        return False

    # Directory rule (e.g., docs/perf/runs/ or **/arthas-output/)
    dir_only = r.endswith("/")
    r_clean = r.strip("/")

    # Direct prefix match for directory rules without wildcards
    if dir_only and "*" not in r_clean and "?" not in r_clean:
        if norm_path.startswith(r_clean + "/") or f"/{r_clean}/" in f"/{norm_path}":
            return True

    # Handle **/ prefix or /** suffix
    candidates = [r_clean]
    if r_clean.startswith("**/"):
        candidates.append(r_clean[3:])
    if r_clean.endswith("/**"):
        prefix = r_clean[:-3].rstrip("/")
        if norm_path.startswith(prefix + "/") or f"/{prefix}/" in f"/{norm_path}":
            return True
    if "/**/" in r_clean:
        candidates.append(r_clean.replace("/**/", "/"))

    parts = norm_path.split("/")
    for pat in candidates:
        if fnmatch.fnmatch(norm_path, pat):
            return True
        if fnmatch.fnmatch(parts[-1], pat):
            return True
        # Match any suffix path (for unanchored rules like docs/perf/runs/**)
        for i in range(len(parts)):
            sub = "/".join(parts[i:])
            if fnmatch.fnmatch(sub, pat):
                return True
            if dir_only and fnmatch.fnmatch(parts[i], pat):
                return True
    return False


def run_preflight(repo: Path, threshold_mb: float = 2.0, write_cbmignore: bool = False) -> dict[str, Any]:
    large_files = scan_large_files(repo, threshold_mb=threshold_mb)
    non_source_large = [f for f in large_files if not f["is_source"]]
    cbmignore_rules = read_cbmignore(repo)

    uncovered: list[dict[str, Any]] = []
    for f in non_source_large:
        if not any(matches_ignore_rule(f["path"], rule) for rule in cbmignore_rules):
            uncovered.append(f)

    cbmignore_updated = False
    if write_cbmignore and uncovered:
        p = repo / ".cbmignore"
        existing = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
        additions = ["\n# Added by repo-xray preflight (>2MB non-source OOM guard)"]
        additions.extend(f["path"] for f in uncovered)
        p.write_text(existing.rstrip() + "\n" + "\n".join(additions) + "\n", encoding="utf-8")
        cbmignore_updated = True

    rc, sha, _ = run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=repo)
    head_sha = sha.strip() if rc == 0 else None

    proj_name = cbm_project_name(repo)
    cbm_projects = cbm_cli("list_projects", {}, cwd=repo, timeout=15)
    cbm_indexed = False
    if cbm_projects.get("ok"):
        raw_str = str(cbm_projects.get("data", ""))
        cbm_indexed = proj_name in raw_str

    return {
        "repo": str(repo.resolve()),
        "git_head": head_sha,
        "cbm_project": proj_name,
        "cbm_available": cbm_projects.get("available", False),
        "cbm_indexed": cbm_indexed,
        "recommended_index_cmd": (
            f"codebase-memory-mcp cli index_repository "
            f"'{{\"repo_path\": \"{repo.resolve()}\", \"async\": true}}'"
        ),
        "build_skeleton": detect_build_skeleton(repo),
        "cbmignore_exists": (repo / ".cbmignore").exists(),
        "cbmignore_rule_count": len(cbmignore_rules),
        "cbmignore_updated": cbmignore_updated,
        "large_files_over_mb": threshold_mb,
        "large_non_source_count": len(non_source_large),
        "uncovered_large_count": len(uncovered),
        "uncovered_large_files": uncovered[:30],
    }
