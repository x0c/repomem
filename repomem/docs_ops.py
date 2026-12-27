"""drift, lint (--fix), & manifest: deterministic doc manifest builder, staleness detection, and linter."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .common import run_cache_dir, classify_file, list_repo_files, read_text_auto, run_cmd
from .freshness import (
    MAX_ANCHORS, NON_CODE_RE, anchor_text, bounded_read, digest, git_changed, git_head,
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
_IPV4_OR_VERSION_RE = re.compile(r"^v?\d+(?:\.\d+)+$")
_NON_SOURCE_HOST_TLDS = (".com", ".org", ".cn", ".gov", ".edu", ".local", ".internal", ".localhost")
_CODE_IDENT_RE = re.compile(r"(?<![\w$])([^\W\d]\w*)(?![\w$])")


def _is_non_source_pointer(fpath: str) -> bool:
    """Return True for IPv4:port, dotted version:num, or bare hostname:port tokens that are not source paths."""
    low = fpath.lower()
    if _IPV4_OR_VERSION_RE.fullmatch(low):
        return True
    if "/" not in low and any(low.endswith(tld) for tld in _NON_SOURCE_HOST_TLDS):
        return True
    return False
FORBIDDEN_GUIDE_RE = re.compile(r"_GUIDE\.md$", re.IGNORECASE)
BACKTICK_TOKEN_RE = re.compile(r"`([^`\n]+)`")
LOSS_CONST_RE = re.compile(r"^[A-Z][A-Z0-9_]{4,}$")
LOSS_THRESHOLD_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?\s*(?:ms|sec|min|KiB|MiB|KB|MB|GB|px|s|h|%))(?![A-Za-z0-9_])")
LOSS_CONST_IGNORE = {
    "README", "HTTPS", "HTTP", "JSON", "HTML", "YAML", "TOML", "SQLITE",
    "POSTGRES", "MYSQL", "ERROR", "WARN", "PASSED", "FAILED", "INFERRED",
    "FACT", "ASCII", "UTF8", "REGEX", "STDIN", "STDOUT", "STDERR",
}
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
        fpath = m.group(1)
        if _is_non_source_pointer(fpath):
            continue
        start_l = int(m.group(2))
        end_l = int(m.group(3)) if m.group(3) else start_l
        span = m.span(1)
        found.append((fpath, start_l, end_l, span))
        seen_spans.append(m.span(0))

    for m in BARE_PATH_POINTER_RE.finditer(text):
        s0, e0 = m.span(0)
        if any(bs <= s0 and e0 <= be for bs, be in seen_spans):
            continue
        # Skip URLs like https://host/a.com:8080
        prefix = text[max(0, s0 - 10):s0]
        if "://" in prefix:
            continue
        fpath = m.group(1)
        if _is_non_source_pointer(fpath):
            continue
        start_l = int(m.group(2))
        end_l = int(m.group(3)) if m.group(3) else start_l
        found.append((fpath, start_l, end_l, m.span(1)))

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
            if not _is_non_source_pointer(path):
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
        supplied = {a[:3] for a in parsed}
        if len(parsed) != len(pointers) or supplied != pointers:
            def _fmt_ptr(p: tuple[str, int, int]) -> str:
                return f"{p[0]}:{p[1]}" if p[1] == p[2] else f"{p[0]}:{p[1]}-{p[2]}"
            missing = [_fmt_ptr(p) for p in sorted(pointers - supplied)]
            extra = [_fmt_ptr(p) for p in sorted(supplied - pointers)]
            parts = []
            if missing:
                parts.append(f"missing({len(missing)}): {', '.join(missing[:8])}")
            if extra:
                parts.append(f"extra({len(extra)}): {', '.join(extra[:8])}")
            if len(parsed) != len(supplied):
                parts.append("duplicate anchors supplied")
            detail = f" ({'; '.join(parts)})" if parts else ""
            raise ValueError(
                f"explicit anchors must cover each documented file:line pointer exactly once{detail}"
            )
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


def run_verify_list_pointers(repo: Path, card: str, docs_root: Path | None = None) -> dict[str, Any]:
    """Read-only helper: list documented pointers in one card with committed source lines and code identifiers."""
    root = docs_root or repo
    try:
        doc = safe_relative(root, card)
        data = bounded_read(doc)
        pointers = sorted(_pointers(data))
        head_sha = git_head(repo)
        if not head_sha:
            raise ValueError("no check-out commit to inspect against")
        cache: dict[str, tuple[list[str], list[str]]] = {}
        rows: list[dict[str, Any]] = []
        unanchorable = 0
        for fpath, first, last in pointers:
            ptr_str = f"{fpath}:{first}" if first == last else f"{fpath}:{first}-{last}"
            row: dict[str, Any] = {"pointer": ptr_str, "path": fpath, "start": first, "end": last}
            try:
                if fpath not in cache:
                    blob = tracked_bytes(repo, fpath, head_sha)
                    raw_text = blob.decode("utf-8", errors="replace")
                    stripped = NON_CODE_RE.sub(lambda m: " " + "\n" * m[0].count("\n"), raw_text)
                    cache[fpath] = (raw_text.splitlines(), stripped.splitlines())
                raw_lines, code_lines = cache[fpath]
                if not (1 <= first <= last <= len(raw_lines)):
                    row["warning"] = f"line out of range (file has {len(raw_lines)} lines)"
                    row["identifiers"] = []
                    unanchorable += 1
                else:
                    row["source_line"] = raw_lines[first - 1].strip()[:120]
                    idents: list[str] = []
                    for ln in code_lines[first - 1:last]:
                        for m in _CODE_IDENT_RE.finditer(ln):
                            tok = m.group(1)
                            if tok not in idents:
                                idents.append(tok)
                            if len(idents) >= 5:
                                break
                        if len(idents) >= 5:
                            break
                    row["identifiers"] = idents
                    if not idents:
                        row["warning"] = "no code identifier on line (comment/blank/literal only)"
                        unanchorable += 1
            except ValueError as exc:
                row["warning"] = str(exc)
                row["identifiers"] = []
                unanchorable += 1
            rows.append(row)
        return {
            "card": card,
            "mode": "list-pointers",
            "verified": False,
            "git_head": head_sha,
            "pointer_count": len(rows),
            "max_anchors": MAX_ANCHORS,
            "unanchorable_count": unanchorable,
            "pointers": rows,
        }
    except (OSError, ValueError) as exc:
        return {"card": card, "mode": "list-pointers", "verified": False, "error": str(exc)}


def run_verify_list_pointers_batch(repo: Path, docs_root: Path | None = None) -> dict[str, Any]:
    """Read-only helper: list documented pointers across all unverified or stale registered cards."""
    root = docs_root or repo
    try:
        drift = run_drift(repo, docs_root=docs_root)
        if drift.get("error"):
            raise ValueError(drift["error"])
        head_sha = drift.get("git_head") or git_head(repo)
        if not head_sha:
            raise ValueError("no check-out commit to inspect against")
        pending_docs: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in drift.get("stale_cards", []):
            doc = item["doc"]
            if doc not in seen:
                pending_docs.append((doc, "stale"))
                seen.add(doc)
        for item in drift.get("unverified_cards", []):
            doc = item["doc"]
            if doc not in seen:
                pending_docs.append((doc, "unverified"))
                seen.add(doc)
        cards_out: list[dict[str, Any]] = []
        total_ptrs = 0
        total_unanchorable = 0
        for doc, status in pending_docs:
            res = run_verify_list_pointers(repo, doc, docs_root=docs_root)
            res["status"] = status
            cards_out.append(res)
            total_ptrs += int(res.get("pointer_count", 0))
            total_unanchorable += int(res.get("unanchorable_count", 0))
        return {
            "mode": "list-pointers-batch",
            "verified": False,
            "git_head": head_sha,
            "cards_count": len(cards_out),
            "total_pointers": total_ptrs,
            "unanchorable_count": total_unanchorable,
            "cards": cards_out,
        }
    except (OSError, ValueError) as exc:
        return {"mode": "list-pointers-batch", "verified": False, "error": str(exc)}


def run_verify_batch(
    repo: Path, card_anchors: dict[str, list[str]], docs_root: Path | None = None
) -> dict[str, Any]:
    """Verify multiple registered cards in one call using the exact same explicit-anchor proof rules."""
    if not isinstance(card_anchors, dict) or not card_anchors:
        return {
            "mode": "batch",
            "verified": False,
            "error": "batch input must be a non-empty JSON object mapping card paths to anchor lists",
        }
    results: list[dict[str, Any]] = []
    verified_count = 0
    failed_count = 0
    head_sha = git_head(repo) or ""
    for card, anchors in card_anchors.items():
        if not isinstance(card, str) or not isinstance(anchors, list) or not all(isinstance(a, str) for a in anchors):
            results.append({
                "card": str(card),
                "verified": False,
                "error": "each entry must map a card path string to a list of PATH:LINE[-END]=IDENTIFIER strings",
            })
            failed_count += 1
            continue
        res = run_verify(repo, card, anchors, docs_root=docs_root)
        results.append(res)
        if res.get("verified"):
            verified_count += 1
            if res.get("git_head"):
                head_sha = res["git_head"]
        else:
            failed_count += 1
    return {
        "mode": "batch",
        "verified": failed_count == 0 and verified_count > 0,
        "git_head": head_sha,
        "total_cards": len(results),
        "verified_count": verified_count,
        "failed_count": failed_count,
        "results": results,
    }


def cleanup_verify_cache(repo: Path, batch_file_path: Path | None = None) -> list[str]:
    """Auto-remove CLI-managed verify pointer lists (and cached batch file) after a passing verify."""
    cache_dir = run_cache_dir(repo, create=False)
    if not cache_dir.exists():
        return []
    cache_resolved = cache_dir.resolve()
    removed: list[str] = []
    for p in sorted(cache_dir.glob("verify-pointers.*")):
        if p.is_file():
            try:
                p.unlink()
                removed.append(p.name)
            except OSError:
                pass
    if batch_file_path is not None:
        try:
            bf_resolved = batch_file_path.resolve()
            if bf_resolved.is_file() and cache_resolved in bf_resolved.parents:
                bf_resolved.unlink()
                if bf_resolved.name not in removed:
                    removed.append(bf_resolved.name)
        except OSError:
            pass
    try:
        if not any(cache_dir.iterdir()):
            cache_dir.rmdir()
    except OSError:
        pass
    return removed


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


def _extract_loss_identifiers(text: str, repo: Path) -> dict[str, set[str]]:
    consts: set[str] = set()
    paths: set[str] = set()
    thresholds: set[str] = set()
    for raw in BACKTICK_TOKEN_RE.findall(text):
        tok = raw.strip()
        if not tok or " " in tok:
            continue
        if LOSS_CONST_RE.match(tok) and tok not in LOSS_CONST_IGNORE:
            consts.add(tok)
        elif "/" in tok and not tok.startswith(("/", "http://", "https://", "~")):
            clean = re.sub(r":\d+(?:-\d+)?$", "", tok)
            if (repo / clean).exists():
                paths.add(clean)
    # Extract concrete numeric thresholds with units (skip fenced code blocks to avoid log noise)
    prose_only = re.sub(r"```[\s\S]*?```", "", text)
    for m in LOSS_THRESHOLD_RE.finditer(prose_only):
        val = re.sub(r"\s+", "", m.group(1))
        if val in {"0s", "0ms", "0px", "0%", "100%"}:
            continue
        thresholds.add(val)
    return {"const": consts, "threshold": thresholds, "path": paths}


def _check_dropped_identifiers(
    repo: Path, root: Path, doc_files: list[Path], base_ref: str
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    current_texts: dict[str, str] = {}
    for dp in doc_files:
        if ".repomem-notes" in dp.parts or ".xray-notes" in dp.parts:
            continue
        rel = str(dp.relative_to(root))
        current_texts[rel] = dp.read_text(encoding="utf-8", errors="ignore")
    combined_corpus = "\n".join(current_texts.values())
    combined_compact = re.sub(r"\s+", "", combined_corpus)

    rc_diff, diff_out, _ = run_cmd(["git", "diff", "--name-only", base_ref], cwd=root)
    changed_rels = (
        {line.strip() for line in diff_out.splitlines() if line.strip()}
        if rc_diff == 0
        else set(current_texts.keys())
    )

    for rel in sorted(changed_rels & current_texts.keys()):
        new_text = current_texts[rel]
        rc, old_text, _ = run_cmd(["git", "show", f"{base_ref}:{rel}"], cwd=root)
        if rc != 0 or old_text == new_text:
            continue
        extracted = _extract_loss_identifiers(old_text, repo)
        for kind, symbols in extracted.items():
            if kind == "threshold":
                missing = sorted(s for s in symbols if s not in combined_compact)
            else:
                missing = sorted(
                    s for s in symbols
                    if s not in combined_corpus
                    and not (kind == "path" and s.startswith("docs/") and s.removeprefix("docs/") in combined_corpus)
                )
            if missing:
                preview = ", ".join(missing[:12])
                extra = f" (+{len(missing) - 12} more)" if len(missing) > 12 else ""
                warnings.append({
                    "doc": rel,
                    "rule": "dropped_identifier",
                    "kind": kind,
                    "missing": missing,
                    "message": (
                        f"Dropped {len(missing)} {kind} identifier(s) vs {base_ref}: "
                        f"{preview}{extra} (restore or verify intentionally retired)"
                    ),
                })
    return warnings


def run_lint(
    repo: Path,
    docs_root: Path | None = None,
    fix: bool = False,
    check_loss: str | None = None,
) -> dict[str, Any]:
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
        doc_pointers = _iter_pointers(text)
        non_empty_lines = sum(1 for ln in lines if ln.strip())
        if tier == "L1" and len(doc_pointers) > 12:
            warnings.append({
                "doc": rel_doc,
                "rule": "pointer_stuffing",
                "message": (
                    f"L1 card has {len(doc_pointers)} file:line pointers (recommended <= 12); "
                    "keep L1 high-level and move granular line anchors to L2"
                ),
            })
        elif tier == "L2" and (
            len(doc_pointers) > 35 or (len(doc_pointers) >= 25 and non_empty_lines > 0 and len(doc_pointers) > non_empty_lines * 0.7)
        ):
            warnings.append({
                "doc": rel_doc,
                "rule": "pointer_stuffing",
                "message": (
                    f"High pointer density ({len(doc_pointers)} pointers in {non_empty_lines} non-empty lines); "
                    "anchor only 1-2 key file:line pointers per invariant to avoid brittle drift"
                ),
            })
        for fpath, start_l, end_l, _span in doc_pointers:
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

        # Check evidence tags on invariants and mechanism cards
        if doc_path.name == "invariants.md" or rel_doc.startswith("docs/mechanisms/"):
            has_tags = ("[FACT]" in text) or ("[INFERRED]" in text)
            if not has_tags:
                warnings.append({
                    "doc": rel_doc,
                    "rule": "missing_evidence_tags",
                    "message": f"{rel_doc} should distinguish [FACT] and [INFERRED] claims",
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

    # Check progressive-disclosure card budget against production file count
    if disk_docs_under_docs:
        prod_count = sum(1 for f in list_repo_files(repo) if classify_file(f) == "prod_source")
        if prod_count > 0:
            card_budget = max(10, prod_count // 2)
            if len(disk_docs_under_docs) > card_budget:
                warnings.append({
                    "doc": "docs/",
                    "rule": "card_bloat",
                    "message": (
                        f"Card count ({len(disk_docs_under_docs)}) exceeds progressive-disclosure budget "
                        f"for {prod_count} production files (recommended <= {card_budget}); "
                        "merge thin/overlapping cards instead of writing one card per file"
                    ),
                })

    if check_loss:
        warnings.extend(_check_dropped_identifiers(repo, root, doc_files, check_loss))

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
