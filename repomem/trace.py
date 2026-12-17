"""trace: High-precision call skeleton via CBM (CALLS ∩ IMPORTS + USAGE Sinks) with static fallback."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .common import cbm_cli, cbm_project_name, classify_file, list_repo_files

SINK_SUFFIXES = (
    "Mapper", "Repository", "Repo", "Dao", "Store", "Client", "Api",
    "Publisher", "Producer", "Gateway", "Helper", "Validator", "Service", "Manager", "Handler",
)


def find_symbol_files(repo: Path, symbol: str) -> list[str]:
    """Locate files matching a class/symbol name (stem match or substring)."""
    target = symbol.split(".")[-1]
    all_files = list_repo_files(repo)
    exact: list[str] = []
    partial: list[str] = []
    for rel in all_files:
        if classify_file(rel) != "prod_source":
            continue
        stem = Path(rel).stem
        if stem == target:
            exact.append(rel)
        elif target.lower() in stem.lower():
            partial.append(rel)
    return exact if exact else partial[:10]


def pair_tests_for_symbol(repo: Path, symbol: str) -> list[str]:
    """Filename-based test pairing (replaces CBM TESTS edge which misses unit tests)."""
    target = symbol.split(".")[-1].lower()
    matches: list[str] = []
    for rel in list_repo_files(repo):
        if classify_file(rel) != "test_source":
            continue
        if target in Path(rel).stem.lower():
            matches.append(rel)
    return sorted(matches)[:20]


def static_dependency_fallback(repo: Path, rel_file: str) -> dict[str, Any]:
    """Language-agnostic static import & collaborator/sink extraction when CBM is unavailable."""
    p = repo / rel_file
    if not p.exists():
        return {"error": f"File not found: {rel_file}"}
    text = p.read_text(encoding="utf-8", errors="ignore")

    imports: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("import ", "from ", "using ", "use ")):
            imports.append(s)

    # Extract referenced capitalized collaborator types matching common sink/service suffixes
    tokens = set(re.findall(r"\b([A-Z][A-Za-z0-9_]{3,60})\b", text))
    sinks = sorted(t for t in tokens if t.endswith(SINK_SUFFIXES) and t != Path(rel_file).stem)

    # Extract uppercase error/constant codes (e.g. TIER_ACCOUNT_NOT_FOUND, CONCURRENT_CONFLICT)
    constants = sorted(set(re.findall(r"\b([A-Z][A-Z0-9_]{5,50})\b", text)))[:30]

    return {
        "file": rel_file,
        "import_count": len(imports),
        "collaborators_and_sinks": sinks[:40],
        "domain_constants": constants,
    }


def run_trace(repo: Path, symbol: str) -> dict[str, Any]:
    proj = cbm_project_name(repo)
    matched_files = find_symbol_files(repo, symbol)
    paired_tests = pair_tests_for_symbol(repo, symbol)
    primary_file = matched_files[0] if matched_files else None

    cypher_calls_filtered = (
        f"MATCH (a)-[r:CALLS]->(b) "
        f"WHERE (a.qualified_name CONTAINS '{symbol}' OR a.file_path CONTAINS '{symbol}') "
        f"AND NOT b.file_path CONTAINS '/test/' "
        f"OPTIONAL MATCH (fa:File {{file_path: a.file_path}})-[:IMPORTS]->(fb:File {{file_path: b.file_path}}) "
        f"WITH a, b, fb WHERE a.file_path = b.file_path OR fb IS NOT NULL "
        f"RETURN a.name AS caller, b.name AS callee, b.file_path AS callee_file LIMIT 60"
    )
    cypher_usage_sinks = (
        f"MATCH (a)-[:USAGE]->(b) "
        f"WHERE a.file_path CONTAINS '{symbol}' AND NOT b.file_path CONTAINS '/test/' "
        f"RETURN DISTINCT b.name AS used_symbol, b.file_path AS file LIMIT 60"
    )

    cbm_calls = cbm_cli("query_graph", {"project": proj, "query": cypher_calls_filtered}, cwd=repo, timeout=25)
    if cbm_calls.get("available"):
        cbm_usage = cbm_cli("query_graph", {"project": proj, "query": cypher_usage_sinks}, cwd=repo, timeout=25)
        cbm_section: dict[str, Any] = {
            "cbm_available": True,
            "filtered_calls": cbm_calls.get("data") if cbm_calls.get("ok") else {"error": cbm_calls.get("error")},
            "usage_sinks": cbm_usage.get("data") if cbm_usage.get("ok") else {"error": cbm_usage.get("error")},
        }
    else:
        cbm_section = {
            "cbm_available": False,
            "fallback_queries": {
                "filtered_calls": cypher_calls_filtered,
                "usage_sinks": cypher_usage_sinks,
            },
        }

    static_info = static_dependency_fallback(repo, primary_file) if primary_file else None

    return {
        "repo": str(repo.resolve()),
        "symbol": symbol,
        "matched_files": matched_files,
        "paired_tests": paired_tests,
        "static_collaborators": static_info,
        "cbm_trace": cbm_section,
    }
