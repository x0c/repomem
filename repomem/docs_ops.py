"""drift, lint (--fix), & manifest: deterministic doc manifest builder, staleness detection, and linter."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .common import read_text_auto, run_cmd
from .freshness import (
    MAX_ANCHORS, anchor_text, bounded_read, digest, git_changed, git_head,
    parse_anchor, proof_metadata, resolve_commit, safe_relative, tracked_bytes, write_manifest,
)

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
LINK_POINTER_RE = re.compile(r"([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8}):(\d+)(?:-(\d+))?")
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


def _read_cards(root: Path) -> dict[str, Any]:
    path = _resolve_manifest_path(root)
    safe_relative(root, path.relative_to(root).as_posix())
    if not path.exists():
        return {"cards": []}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("manifest is unreadable; existing verification data was left untouched") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("cards"), list):
        raise ValueError("manifest cards must be an array")
    docs: set[str] = set()
    for card in obj["cards"]:
        doc = card.get("doc") if isinstance(card, dict) else None
        if not isinstance(doc, str) or not doc.startswith("docs/") or doc in docs:
            raise ValueError("manifest has missing or duplicate documentation paths")
        docs.add(doc)
    return obj


def _watched(card: dict[str, Any]) -> set[str]:
    paths = card.get("watched_paths", [])
    return {p for p in paths if isinstance(p, str) and p} if isinstance(paths, list) else set()


def _pointers(data: bytes) -> set[tuple[str, int, int]]:
    text = data.decode("utf-8", errors="replace")
    pointers = {(path, first, last) for path, first, last, _ in _iter_pointers(text)}
    for target in MD_LINK_RE.findall(text):
        m = LINK_POINTER_RE.fullmatch(target.strip())
        if m:
            path, first, last = m.groups()
            pointers.add((path, int(first), int(last or first)))
    return pointers


def _changed_hits(paths: set[str], changes: set[str]) -> list[str]:
    return sorted(p for p in changes if any(p == x or p.startswith(x.rstrip("/") + "/") for x in paths))


def run_manifest(repo: Path, docs_root: Path | None = None, write: bool = True) -> dict[str, Any]:
    """Rebuild card registration without certifying or resetting any card."""
    root = docs_root or repo
    manifest_path = _resolve_manifest_path(root, for_write=True)
    head_sha = git_head(repo) or "UNKNOWN"
    cards: list[dict[str, Any]] = []
    try:
        safe_relative(root, manifest_path.relative_to(root).as_posix())
        previous = _read_cards(root)
        existing = {c["doc"]: c for c in previous["cards"]}
        docs_dir = safe_relative(root, "docs")
        for doc_path in sorted(docs_dir.rglob("*.md")):
            if ".repomem-notes" in doc_path.parts or ".xray-notes" in doc_path.parts:
                continue
            rel_doc = doc_path.relative_to(root).as_posix()
            data = bounded_read(safe_relative(root, rel_doc))
            old_card = existing.get(rel_doc, {})
            watched_paths = sorted({f for f, _, _ in _pointers(data)} or _watched(old_card))
            syms = list(dict.fromkeys(
                s for s in SYMBOL_TOKEN_RE.findall(data.decode("utf-8", errors="replace"))
                if s not in {"FACT", "INFERRED", "TODO", "FIXME", "HEAD", "HTTP", "HTTPS", "JSON", "YAML", "SQL", "CORS", "API"}
            ))[:12]
            card = {**old_card, "doc": rel_doc, "watched_paths": watched_paths, "key_symbols": syms}
            card.setdefault("last_verified_sha", None)
            if old_card and previous.get("schema_version") != "1.1" and not old_card.get("last_verified_sha") and "legacy_base_commit" not in card:
                card["legacy_base_commit"] = previous.get("base_commit")
            cards.append(card)
        # Aggregate sibling L2 watched_paths into L1 overview/INDEX cards that have no direct file:line pointers
        dir_watched: dict[str, set[str]] = {}
        for c in cards:
            parent_dir = str(Path(c["doc"]).parent)
            if c["watched_paths"]:
                dir_watched.setdefault(parent_dir, set()).update(c["watched_paths"])
        for c in cards:
            tier, _ = _line_limit_for(c["doc"])
            if tier == "L1" and not c["watched_paths"]:
                parent_dir = str(Path(c["doc"]).parent)
                if parent_dir in dir_watched:
                    c["watched_paths"] = sorted(dir_watched[parent_dir])
        if write:
            write_manifest(manifest_path, {"schema_version": "1.1", "base_commit": head_sha, "cards": cards})
    except (OSError, ValueError) as exc:
        return {"manifest": str(manifest_path), "written": False, "error": str(exc)}
    return {
        "repo": str(repo.resolve()), "manifest": str(manifest_path), "base_commit": head_sha,
        "cards_count": len(cards), "written": write,
        "empty_watched_cards": [c["doc"] for c in cards if not c["watched_paths"]],
        "unverified_cards": [c["doc"] for c in cards if proof_metadata(c) is None],
    }


def run_verify(repo: Path, card: str, anchors: list[str], docs_root: Path | None = None) -> dict[str, Any]:
    """Record explicitly supplied pointer evidence for exactly one registered card."""
    root = docs_root or repo
    path = _resolve_manifest_path(root, for_write=True)
    try:
        safe_relative(root, path.relative_to(root).as_posix())
        obj = _read_cards(root)
        entry = next((c for c in obj["cards"] if c["doc"] == card), None)
        if entry is None:
            raise ValueError("card is not registered; generate the manifest first")
        if not 1 <= len(anchors) <= MAX_ANCHORS:
            raise ValueError(f"supply 1 to {MAX_ANCHORS} source anchors")
        doc = safe_relative(root, card)
        data = bounded_read(doc)
        pointers = _pointers(data)
        parsed = [parse_anchor(a) for a in anchors]
        if len(parsed) != len(pointers) or {a[:3] for a in parsed} != pointers:
            raise ValueError("explicit anchors must cover each documented file:line pointer exactly once")
        head_sha = git_head(repo)
        if not head_sha:
            raise ValueError("no check-out commit to verify against")
        dirty = git_changed(repo) | git_changed(repo, "HEAD", cached=True)
        watched = {a[0] for a in parsed} | _watched(entry)
        if _changed_hits(watched, dirty):
            raise ValueError("watched source changed in the index or worktree; verify against committed source")
        by_path: dict[str, tuple[bytes, str]] = {}
        items = []
        for f, first, last, symbol in parsed:
            if f not in by_path:
                current = bounded_read(safe_relative(repo, f))
                if current != tracked_bytes(repo, f, head_sha):
                    raise ValueError(f"{f}: working source does not match committed evidence")
                by_path[f] = (current, digest(current))
            source, source_sha = by_path[f]
            snippet = anchor_text(source, first, last, symbol)
            items.append({
                "path": f, "start": first, "end": last, "symbol": symbol,
                "source_sha256": source_sha, "snippet_sha256": digest(snippet),
            })
        if git_head(repo) != head_sha or bounded_read(doc) != data:
            raise ValueError("HEAD or documentation changed during verification; retry")
        entry["last_verified_sha"] = head_sha
        entry["proof"] = {
            "kind": "explicit-lexical-anchor-v1", "card_sha256": digest(data),
            "anchors": sorted(items, key=lambda x: (x["path"], x["start"], x["end"], x["symbol"])),
        }
        entry["watched_paths"] = sorted(watched)
        obj["schema_version"] = "1.1"
        write_manifest(path, obj)
    except (OSError, ValueError) as exc:
        return {"card": card, "verified": False, "error": str(exc)}
    return {"card": card, "verified": True, "git_head": head_sha, "anchors_checked": len(items)}


def run_drift(repo: Path, docs_root: Path | None = None) -> dict[str, Any]:
    root = docs_root or repo
    manifest_path = _resolve_manifest_path(root)
    if not manifest_path.exists():
        return {
            "repo": str(repo.resolve()), "manifest": str(manifest_path), "exists": False, "passed": False,
            "error": "docs/.repomem-manifest.json not found (run `repomem manifest` to register cards)",
        }
    try:
        manifest = _read_cards(root)
    except (OSError, ValueError) as exc:
        return {"manifest": str(manifest_path), "exists": True, "passed": False, "error": str(exc)}
    head = git_head(repo)
    unknown_git = not head
    try:
        dirty = git_changed(repo) | git_changed(repo, "HEAD", cached=True)
    except ValueError:
        dirty, unknown_git = set(), True

    stale: list[dict[str, Any]] = []
    unverified: list[dict[str, Any]] = []
    fresh: list[str] = []
    diffs: dict[str, set[str] | None] = {}
    resolved: dict[str, str | None] = {}
    source_cache: dict[str, tuple[bytes, str]] = {}
    for card in manifest["cards"]:
        doc = card["doc"]
        proof = proof_metadata(card)
        last = card.get("last_verified_sha")
        # A legacy base commit can detect staleness, but cannot prove freshness.
        raw_base = last or card.get("legacy_base_commit")
        if not raw_base and manifest.get("schema_version") != "1.1":
            raw_base = manifest.get("base_commit")
        if isinstance(raw_base, str) and raw_base not in resolved:
            resolved[raw_base] = resolve_commit(repo, raw_base)
        base = resolved.get(raw_base) if isinstance(raw_base, str) else None
        current_watched = _watched(card)
        if proof:
            current_watched.update(a["path"] for a in proof["anchors"])
        record = {"doc": doc, "last_verified_sha": last}
        if not unknown_git and base and base not in diffs:
            try:
                diffs[base] = set() if head == base else git_changed(repo, f"{base}..{head}")
            except ValueError:
                diffs[base] = None
        changes = _changed_hits(current_watched, dirty | (diffs.get(base) or set()) if base else dirty)
        if changes:
            stale.append({**record, "reason": "watched_source_changed", "changed_count": len(changes), "changed_files": changes[:15]})
            continue
        if not proof or not base or last != base or unknown_git or diffs.get(base) is None:
            reason = "git_or_verified_commit_unavailable" if unknown_git or (base and diffs.get(base) is None) else "explicit_anchor_proof_missing"
            unverified.append({**record, "reason": reason, "changed_files": []})
            continue
        try:
            data = bounded_read(safe_relative(root, doc))
            if digest(data) != proof["card_sha256"] or _pointers(data) != {
                (a["path"], a["start"], a["end"]) for a in proof["anchors"]
            }:
                raise ValueError("document content or source pointers changed")
            for anchor in proof["anchors"]:
                f = anchor["path"]
                if f not in source_cache:
                    current = bounded_read(safe_relative(repo, f))
                    source_cache[f] = (current, digest(current))
                source, source_sha = source_cache[f]
                if anchor["source_sha256"] != source_sha:
                    raise ValueError(f"{f}: verified source content changed")
                snippet = anchor_text(source, anchor["start"], anchor["end"], anchor["symbol"])
                if digest(snippet) != anchor["snippet_sha256"]:
                    raise ValueError(f"{f}: verified source snippet changed")
        except (OSError, ValueError) as exc:
            stale.append({**record, "reason": str(exc), "changed_files": []})
            continue
        fresh.append(doc)
    return {
        "repo": str(repo.resolve()), "docs_root": str(root.resolve()), "git_head": head[:12] if head else "UNKNOWN",
        "base_commit": manifest.get("base_commit"), "total_cards": len(manifest["cards"]),
        "fresh_count": len(fresh), "stale_count": len(stale), "unverified_count": len(unverified),
        "stale_cards": stale, "unverified_cards": unverified, "fresh_cards": fresh,
        "passed": bool(head) and not stale and not unverified,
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
            line_cache[target] = len(read_text_auto(repo / target).splitlines())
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
                line_cache[fpath] = len(read_text_auto(src).splitlines())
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
