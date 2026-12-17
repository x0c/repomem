"""drift, lint (--fix), & manifest: deterministic doc manifest builder, staleness detection, and linter."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .common import run_cmd

# Capacity limits from M5 contract
LIMIT_L0_LINES = 120
LIMIT_L1_LINES = 120
LIMIT_L2_LINES = 250

# Matches pointers with OR without backticks:
#   `path/to/File.java:83` / `File.cs:11` / `path/to/File.cs:83-90` / path/to/File.cs:278,283
# Without backticks, requires at least one '/' (prevents matching URLs, timestamps, or prose like 'http://a:80').
BACKTICK_POINTER_RE = re.compile(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8}):(\d+)(?:-(\d+))?`")
BARE_PATH_POINTER_RE = re.compile(
    r"(?<![A-Za-z0-9_./:`(\[])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.[A-Za-z0-9]{1,8}):(\d+)(?:-(\d+))?(?![A-Za-z0-9_./])"
)
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)")
SYMBOL_TOKEN_RE = re.compile(r"`([A-Z][A-Za-z0-9_]{2,40})`")
FORBIDDEN_GUIDE_RE = re.compile(r"_GUIDE\.md$", re.IGNORECASE)
_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "target", "__pycache__"}

MANIFEST_FILENAME = ".repomem-manifest.json"
LEGACY_MANIFEST_FILENAME = ".xray-manifest.json"


def _resolve_manifest_path(root: Path, for_write: bool = False) -> Path:
    primary = root / "docs" / MANIFEST_FILENAME
    legacy = root / "docs" / LEGACY_MANIFEST_FILENAME
    if for_write or primary.exists():
        return primary
    if legacy.exists():
        return legacy
    return primary



def _build_repo_file_index(repo: Path) -> tuple[list[str], dict[str, list[str]]]:
    """Return (all_rel_paths, basename -> [rel_paths]) using git ls-files with rglob fallback."""
    rc, out, _ = run_cmd(["git", "ls-files"], cwd=repo)
    if rc == 0 and out.strip():
        rel_paths = [line.strip() for line in out.splitlines() if line.strip()]
    else:
        rel_paths = []
        for p in repo.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(repo)
            if any(part in _SKIP_DIRS for part in rel.parts):
                continue
            rel_paths.append(str(rel))
    by_name: dict[str, list[str]] = {}
    for rp in rel_paths:
        by_name.setdefault(Path(rp).name, []).append(rp)
    return rel_paths, by_name


def _suggest_pointer_candidates(
    fpath: str, rel_paths: list[str], by_name: dict[str, list[str]], limit: int = 3
) -> list[str]:
    """Find deterministic repo-relative candidate paths for bare/short/ellipsis pointers."""
    cleaned = re.sub(r"^(\.\.\./|\./)+", "", fpath).lstrip("/")
    if not cleaned:
        return []
    suffix_matches = [rp for rp in rel_paths if rp == cleaned or rp.endswith("/" + cleaned)]
    if suffix_matches:
        return sorted(suffix_matches)[:limit]
    name_matches = by_name.get(Path(cleaned).name, [])
    return sorted(name_matches)[:limit]


def _iter_pointers(text: str) -> list[tuple[str, int, int, tuple[int, int]]]:
    """Extract all (fpath, start_line, end_line, span) pointers from both backticked and bare path:line forms."""
    found: list[tuple[str, int, int, tuple[int, int]]] = []
    seen_spans: list[tuple[int, int]] = []

    for m in BACKTICK_POINTER_RE.finditer(text):
        start_l = int(m.group(2))
        end_l = int(m.group(3)) if m.group(3) else start_l
        span = m.span(1)
        found.append((m.group(1), start_l, end_l, span))
        seen_spans.append(m.span(0))

    for m in BARE_PATH_POINTER_RE.finditer(text):
        s0, e0 = m.span(0)
        if any(bs <= s0 and e0 <= be for bs, be in seen_spans):
            continue
        # Skip URLs like https://host/a.com:8080
        prefix = text[max(0, s0 - 10):s0]
        if "://" in prefix:
            continue
        start_l = int(m.group(2))
        end_l = int(m.group(3)) if m.group(3) else start_l
        found.append((m.group(1), start_l, end_l, m.span(1)))

    return found


def run_manifest(repo: Path, docs_root: Path | None = None, write: bool = True) -> dict[str, Any]:
    """Deterministically generate/update docs/.repomem-manifest.json from existing docs/**/*.md pointers."""
    root = docs_root or repo
    docs_dir = root / "docs"
    manifest_path = _resolve_manifest_path(root, for_write=True)

    rc, head_out, _ = run_cmd(["git", "rev-parse", "HEAD"], cwd=repo)
    head_sha = head_out.strip() if rc == 0 and head_out.strip() else "UNKNOWN"

    existing_cards: dict[str, dict[str, Any]] = {}
    if manifest_path.exists():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            for c in old.get("cards", []):
                if isinstance(c, dict) and c.get("doc"):
                    existing_cards[c["doc"]] = c
        except json.JSONDecodeError:
            pass

    cards: list[dict[str, Any]] = []
    if docs_dir.exists():
        for doc_path in sorted(docs_dir.rglob("*.md")):
            rel_doc = str(doc_path.relative_to(root))
            if ".repomem-notes" in doc_path.parts or ".xray-notes" in doc_path.parts:
                continue
            text = doc_path.read_text(encoding="utf-8", errors="ignore")

            watched_files: set[str] = set()
            for fpath, _s, _e, _span in _iter_pointers(text):
                if (repo / fpath).exists():
                    watched_files.add(fpath)

            # Fallback to existing watched_paths if a card (e.g. L1 overview) has no direct file:line pointers
            if not watched_files and rel_doc in existing_cards:
                watched = list(existing_cards[rel_doc].get("watched_paths", []))
            else:
                watched = sorted(watched_files)

            # Extract top CamelCase code symbols from backticks
            syms: list[str] = []
            seen_sym: set[str] = set()
            for sm in SYMBOL_TOKEN_RE.finditer(text):
                tok = sm.group(1)
                if tok in {"FACT", "INFERRED", "TODO", "FIXME", "HEAD", "HTTP", "HTTPS", "JSON", "YAML", "SQL", "CORS", "API"}:
                    continue
                if tok not in seen_sym:
                    seen_sym.add(tok)
                    syms.append(tok)
                if len(syms) >= 12:
                    break

            cards.append({
                "doc": rel_doc,
                "last_verified_sha": head_sha,
                "watched_paths": watched,
                "key_symbols": syms,
            })

    manifest = {
        "schema_version": "1.0",
        "base_commit": head_sha,
        "cards": cards,
    }
    if write:
        docs_dir.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "repo": str(repo.resolve()),
        "manifest": str(manifest_path),
        "base_commit": head_sha,
        "cards_count": len(cards),
        "written": write,
        "empty_watched_cards": [c["doc"] for c in cards if not c["watched_paths"]],
    }


def run_drift(repo: Path, docs_root: Path | None = None) -> dict[str, Any]:
    root = docs_root or repo
    manifest_path = _resolve_manifest_path(root, for_write=False)
    if not manifest_path.exists():
        return {
            "repo": str(repo.resolve()),
            "manifest": str(manifest_path),
            "exists": False,
            "error": "docs/.repomem-manifest.json not found (run `repomem manifest .` to generate it automatically)",
        }

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rc, head_out, _ = run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=repo)
    head_sha = head_out.strip() if rc == 0 else "UNKNOWN"

    stale_cards: list[dict[str, Any]] = []
    fresh_cards: list[str] = []

    for card in manifest.get("cards", []):
        doc = card.get("doc", "")
        last_sha = card.get("last_verified_sha") or manifest.get("base_commit")
        watched = card.get("watched_paths", [])

        if not last_sha:
            stale_cards.append({"doc": doc, "reason": "missing_last_verified_sha", "changed_files": []})
            continue

        rc, diff_out, err = run_cmd(["git", "diff", "--name-only", f"{last_sha}..HEAD"], cwd=repo)
        if rc != 0:
            stale_cards.append({"doc": doc, "reason": f"git_diff_error: {err.strip()}", "changed_files": []})
            continue

        changed = [line.strip() for line in diff_out.splitlines() if line.strip()]
        hits = [
            f for f in changed
            if any(f.startswith(wp.rstrip("/") + "/") or f == wp.rstrip("/") for wp in watched)
        ]
        if hits:
            stale_cards.append({
                "doc": doc,
                "last_verified_sha": last_sha,
                "changed_count": len(hits),
                "changed_files": hits[:15],
            })
        else:
            fresh_cards.append(doc)

    return {
        "repo": str(repo.resolve()),
        "docs_root": str(root.resolve()),
        "git_head": head_sha,
        "base_commit": manifest.get("base_commit"),
        "total_cards": len(manifest.get("cards", [])),
        "fresh_count": len(fresh_cards),
        "stale_count": len(stale_cards),
        "stale_cards": stale_cards,
        "fresh_cards": fresh_cards,
    }


def _line_limit_for(rel_doc: str) -> tuple[str, int]:
    if rel_doc == "AGENTS.md":
        return "L0", LIMIT_L0_LINES
    if rel_doc.endswith(("/overview.md", "/INDEX.md")) or rel_doc in {"docs/overview.md", "docs/INDEX.md"}:
        return "L1", LIMIT_L1_LINES
    return "L2", LIMIT_L2_LINES


def _apply_unique_pointer_fixes(
    repo: Path,
    doc_path: Path,
    repo_index: tuple[list[str], dict[str, list[str]]],
    line_cache: dict[str, int],
) -> list[dict[str, str]]:
    """Deterministically rewrite unambiguous bare/ellipsis pointers in-place when target line is valid."""
    text = doc_path.read_text(encoding="utf-8", errors="ignore")
    pointers = _iter_pointers(text)
    replacements: list[tuple[int, int, str, str]] = []

    for fpath, start_l, end_l, (s, e) in pointers:
        if (repo / fpath).exists():
            continue
        cands = _suggest_pointer_candidates(fpath, repo_index[0], repo_index[1])
        if len(cands) != 1:
            continue
        target = cands[0]
        if target not in line_cache:
            line_cache[target] = len((repo / target).read_text(encoding="utf-8", errors="ignore").splitlines())
        if start_l < 1 or end_l > line_cache[target]:
            continue
        replacements.append((s, e, fpath, target))

    if not replacements:
        return []

    # Apply from right to left so offsets remain valid
    replacements.sort(key=lambda r: r[0], reverse=True)
    new_text = text
    fixed: list[dict[str, str]] = []
    for s, e, old_p, new_p in replacements:
        new_text = new_text[:s] + new_p + new_text[e:]
        fixed.append({"from": old_p, "to": new_p})

    doc_path.write_text(new_text, encoding="utf-8")
    fixed.reverse()
    return fixed


def run_lint(repo: Path, docs_root: Path | None = None, fix: bool = False) -> dict[str, Any]:
    """Validate L0/L1/L2 line caps, file:line pointers (backticked & bare, with --fix), links, manifest, and hygiene."""
    root = docs_root or repo
    doc_files: list[Path] = []
    if (root / "AGENTS.md").exists():
        doc_files.append(root / "AGENTS.md")
    docs_dir = root / "docs"
    if docs_dir.exists():
        doc_files.extend(sorted(docs_dir.rglob("*.md")))

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    checked_docs: list[dict[str, Any]] = []
    fixed_items: list[dict[str, str]] = []

    line_cache: dict[str, int] = {}
    repo_index: tuple[list[str], dict[str, list[str]]] | None = None

    # Check leftover scratch notes directories (.xray-notes/)
    for scratch in (root / ".repomem-notes", docs_dir / ".repomem-notes", root / ".xray-notes", docs_dir / ".xray-notes"):
        if scratch.exists():
            errors.append({
                "doc": str(scratch.relative_to(root)),
                "rule": "leftover_scratch_notes",
                "message": f"Leftover scratch directory must be removed: {scratch.relative_to(root)}",
            })

    if fix and doc_files:
        repo_index = _build_repo_file_index(repo)
        for doc_path in doc_files:
            if ".repomem-notes" in doc_path.parts or ".xray-notes" in doc_path.parts:
                continue
            fixes = _apply_unique_pointer_fixes(repo, doc_path, repo_index, line_cache)
            rel_doc = str(doc_path.relative_to(root))
            for item in fixes:
                fixed_items.append({"doc": rel_doc, **item})

    disk_docs_under_docs: set[str] = set()

    for doc_path in doc_files:
        if ".repomem-notes" in doc_path.parts or ".xray-notes" in doc_path.parts:
            continue
        rel_doc = str(doc_path.relative_to(root))
        if rel_doc.startswith("docs/"):
            disk_docs_under_docs.add(rel_doc)

        if FORBIDDEN_GUIDE_RE.search(doc_path.name):
            errors.append({
                "doc": rel_doc,
                "rule": "forbidden_doc_name",
                "message": f"Avoid vague *_GUIDE.md naming; use orthogonal L1/L2 card names: {rel_doc}",
            })

        text = doc_path.read_text(encoding="utf-8", errors="ignore")
        lines = text.splitlines()
        tier, limit = _line_limit_for(rel_doc)

        checked_docs.append({
            "doc": rel_doc,
            "tier": tier,
            "lines": len(lines),
            "limit": limit,
            "ok": len(lines) <= limit,
        })

        if len(lines) > limit:
            errors.append({
                "doc": rel_doc,
                "rule": "capacity_limit",
                "message": f"{tier} doc has {len(lines)} lines (limit {limit})",
            })

        # Check relative markdown links
        for match in MD_LINK_RE.finditer(text):
            target = match.group(1).strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "file://")):
                continue
            target_path = re.sub(r":\d+(?:-\d+)?$", "", target)
            resolved_doc = (doc_path.parent / target_path).resolve()
            resolved_repo = (repo / target_path).resolve()
            if not resolved_doc.exists() and not resolved_repo.exists():
                errors.append({
                    "doc": rel_doc,
                    "rule": "broken_link",
                    "message": f"Broken relative link: {target}",
                })

        # Check both backticked and bare file:line pointers against actual source repo
        for fpath, start_l, end_l, _span in _iter_pointers(text):
            src = repo / fpath
            if not src.exists():
                if repo_index is None:
                    repo_index = _build_repo_file_index(repo)
                candidates = _suggest_pointer_candidates(fpath, repo_index[0], repo_index[1])
                msg = f"Referenced source file does not exist: {fpath}:{start_l}"
                err_obj: dict[str, Any] = {
                    "doc": rel_doc,
                    "rule": "dead_pointer_file",
                    "message": msg,
                }
                if candidates:
                    err_obj["candidates"] = candidates
                    err_obj["message"] = f"{msg} (did you mean: {', '.join(candidates)})"
                errors.append(err_obj)
                continue
            if fpath not in line_cache:
                line_cache[fpath] = len(src.read_text(encoding="utf-8", errors="ignore").splitlines())
            max_lines = line_cache[fpath]
            if start_l < 1 or end_l > max_lines:
                errors.append({
                    "doc": rel_doc,
                    "rule": "dead_pointer_line",
                    "message": f"Line range {start_l}-{end_l} out of bounds for {fpath} ({max_lines} lines)",
                })

        # Check evidence tags on invariants cards
        if doc_path.name == "invariants.md":
            has_tags = ("[FACT]" in text) or ("[INFERRED]" in text)
            if not has_tags:
                warnings.append({
                    "doc": rel_doc,
                    "rule": "missing_evidence_tags",
                    "message": "invariants.md should distinguish [FACT] and [INFERRED] claims",
                })

    # Bidirectional manifest <-> disk check
    manifest_path = _resolve_manifest_path(root, for_write=False)
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            registered_docs: set[str] = set()
            for card in manifest.get("cards", []):
                card_doc = card.get("doc", "")
                if card_doc:
                    registered_docs.add(card_doc)
                    if not (root / card_doc).exists():
                        errors.append({
                            "doc": "docs/.repomem-manifest.json",
                            "rule": "missing_manifest_doc",
                            "message": f"Manifest card doc does not exist on disk: {card_doc}",
                        })
            for orphan in sorted(disk_docs_under_docs - registered_docs):
                errors.append({
                    "doc": orphan,
                    "rule": "unregistered_manifest_doc",
                    "message": f"Doc exists on disk but is missing from docs/.repomem-manifest.json (run `repomem manifest .`): {orphan}",
                })
        except json.JSONDecodeError as exc:
            errors.append({
                "doc": "docs/.repomem-manifest.json",
                "rule": "invalid_manifest_json",
                "message": f"Invalid JSON in manifest: {exc}",
            })

    return {
        "repo": str(repo.resolve()),
        "docs_root": str(root.resolve()),
        "passed": len(errors) == 0,
        "docs_checked": len(checked_docs),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "fixed_count": len(fixed_items),
        "fixed_items": fixed_items,
        "docs": checked_docs,
        "errors": errors,
        "warnings": warnings,
    }
