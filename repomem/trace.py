"""Bounded source evidence for trace, with an optional CBM call graph."""

from __future__ import annotations

import heapq
import json
import os
import re
import select
import stat
import subprocess
import time
from pathlib import Path
from typing import Any

from .common import IGNORED_DIRS, cbm_cli, cbm_project_name, classify_file, same_language_family

MAX_QUERY_CHARS = 256
MAX_ENTRIES = 30_000
MAX_FILES = 7_000
MAX_FILE_BYTES = 256 * 1024
MAX_SCAN_BYTES = 32 * 1024 * 1024
MAX_EVIDENCE = 8
MAX_EXCERPT_BYTES = 180
MAX_GRAPH_BYTES = 24 * 1024
SYMBOL_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:(?:\.|::)[A-Za-z_$][A-Za-z0-9_$]*)*\Z")
WORDS_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
STOP_WORDS = set(
    "a an and are as at be by can do does for from how in is it of on or that the this "
    "to what when where which who why will with would".split()
)
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
SAFE_OPEN = all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_NONBLOCK", "O_DIRECTORY")) and os.open in os.supports_dir_fd
OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
SINK_SUFFIXES = (
    "Mapper", "Repository", "Repo", "Dao", "Store", "Client", "Api",
    "Publisher", "Producer", "Gateway", "Helper", "Validator", "Service", "Manager", "Handler",
    "Business", "Agent", "Util", "Utils", "Engine", "Facade", "Consumer", "Dispatcher", "Processor",
)


def _safe_rel(rel: str) -> bool:
    path = Path(rel)
    return bool(
        rel
        and len(rel.encode("utf-8", errors="replace")) <= 320
        and not CONTROL_RE.search(rel)
        and not path.is_absolute()
        and ".." not in path.parts
        and not any(part in IGNORED_DIRS for part in path.parts)
    )


def _repo_paths(repo: Path) -> tuple[list[str], bool]:
    """List tracked files in Git roots, or bounded regular entries in source archives."""
    if any((parent / ".git").exists() for parent in (repo, *repo.parents)):
        try:
            with subprocess.Popen(
                ["git", "ls-files", "-z", "--cached", "--"], cwd=repo,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            ) as proc:
                assert proc.stdout is not None
                raw, cut = _read_index(proc)
                status = proc.wait(timeout=3)
                if cut or status == 0:
                    return _indexed_paths(raw, cut)
        except (OSError, subprocess.TimeoutExpired):
            return [], True
        return [], True

    paths: list[str] = []
    pending: list[tuple[str, ...]] = [()]
    count = 0
    try:
        root_fd = os.open(repo, OPEN_FLAGS | os.O_DIRECTORY)
    except OSError:
        return [], True
    try:
        while pending:
            directory = pending.pop()
            children = []
            try:
                fd = _open_dir(root_fd, directory)
                try:
                    with os.scandir(fd) as entries:
                        for entry in entries:
                            count += 1
                            if count > MAX_ENTRIES:
                                return sorted(paths), True
                            if entry.name.startswith(".") or entry.name in IGNORED_DIRS:
                                continue
                            child = (*directory, entry.name)
                            if entry.is_dir(follow_symlinks=False):
                                children.append(child)
                            elif entry.is_file(follow_symlinks=False):
                                rel = str(Path(*child))
                                if _safe_rel(rel):
                                    paths.append(rel)
                finally:
                    os.close(fd)
            except OSError:
                continue
            pending.extend(sorted(children, reverse=True))
    finally:
        os.close(root_fd)
    return sorted(paths), False


def _open_dir(root_fd: int, parts: tuple[str, ...]) -> int:
    fd = os.dup(root_fd)
    try:
        for part in parts:
            child = os.open(part, OPEN_FLAGS | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
    except OSError:
        os.close(fd)
        raise
    return fd


def _read_index(proc: subprocess.Popen) -> tuple[bytes, bool]:
    """Hard-size and wall-clock bounds for Git path enumeration."""
    assert proc.stdout is not None
    fd = proc.stdout.fileno()
    data = bytearray()
    deadline = time.monotonic() + 3
    while len(data) <= 4 * 1024 * 1024:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            break
        block = os.read(fd, 64 * 1024)
        if not block:
            return bytes(data), False
        data.extend(block)
    proc.kill()
    return bytes(data[:4 * 1024 * 1024]).rpartition(b"\0")[0], True


def _indexed_paths(raw: bytes, clipped: bool) -> tuple[list[str], bool]:
    items = raw.rstrip(b"\0").split(b"\0") if raw else []
    paths: list[str] = []
    for item in items[:MAX_ENTRIES]:
        try:
            rel = item.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if _safe_rel(rel):
            paths.append(rel)
    return sorted(set(paths)), clipped or len(items) > MAX_ENTRIES


def _read_source(root_fd: int, rel: str, budget: int) -> tuple[bytes, str]:
    """Open below the selected root without following symlinks at any component."""
    if not _safe_rel(rel):
        return b"", "unsafe"
    try:
        parts = Path(rel).parts
        fd = _open_dir(root_fd, parts[:-1])
        try:
            with os.fdopen(os.open(parts[-1], OPEN_FLAGS, dir_fd=fd), "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode):
                    return b"", "unsafe"
                if info.st_size > MAX_FILE_BYTES:
                    return b"", "file_size"
                if budget < info.st_size:
                    return b"", "byte_budget"
                limit = min(MAX_FILE_BYTES, budget)
                raw = stream.read(limit)
                if len(raw) == limit and os.fstat(stream.fileno()).st_size > limit:
                    return raw, "file_size" if limit == MAX_FILE_BYTES else "byte_budget"
        finally:
            os.close(fd)
    except OSError:
        return b"", "unreadable"
    return raw, "binary" if b"\x00" in raw else "ok"


def _snippet(line: str) -> str:
    line = CONTROL_RE.sub(" ", line.strip())
    raw = line.encode("utf-8")
    if len(raw) <= MAX_EXCERPT_BYTES:
        return line
    return raw[:MAX_EXCERPT_BYTES - 3].decode("utf-8", errors="ignore") + "…"


def _symbol_patterns(symbol: str) -> tuple[re.Pattern, re.Pattern, re.Pattern, re.Pattern]:
    token = re.escape(symbol)
    end = r"(?![A-Za-z0-9_$])"
    start = r"(?<![A-Za-z0-9_$])"
    return (
        re.compile(start + token + end),
        re.compile(
            r"\b(?:class|struct|interface|enum|namespace|object|protocol|trait|record|type|"
            r"def|fn|func|function|const|let|var|mod|val)\s+" + token + end
        ),
        re.compile(r"^\s*(?:(?:public|private|protected|internal|static|final|async|override)\s+)*"
                   + token + r"\s*(?:<[^>]{1,100}>)?\([^;]{0,150}\)"
                   r"\s*(?:->\s*[^\n{]{1,80})?\s*(?::|\{)"),
        re.compile(r"""['"](?:@[\w.-]+/|[\w.-]+(?::|/))""" + token + r"""['"]"""),
    )


def _symbol_hit(line: str, target: str, patterns: tuple[re.Pattern, ...]) -> tuple[str, int] | None:
    token, declared, function, service = patterns
    stripped = line.lstrip()
    if stripped.startswith(("//", "#", "/*", "*", "<!--", "-- ")):
        return None
    if service.search(line) and re.search(r"\b(?:class|const|let|var|struct|interface)\s+\w+", line):
        return "service_declaration", 120
    if not token.search(line):
        return None
    if re.search(r"\b(?:const|let|var|val)\s+" + re.escape(target)
                 + r"\s*(?::[^=]{1,100})?=\s*[\w.$]+\." + re.escape(target) + r"\b", line):
        return "alias", 35
    if declared.search(line) or function.search(line):
        return "declaration", 100
    if re.match(r"(?:export\s+\{|export\s+\*|import\b|from\b|use\b|using\b)", stripped):
        return "import_or_export", 20
    if re.search(r"(?<![A-Za-z0-9_$])" + re.escape(target) + r"\s*\(", line):
        return "call_site", 50
    return "reference", 30


def _collaborators(rel_file: str, text: str) -> dict[str, Any]:
    imports = sum(
        line.strip().startswith(("import ", "from ", "using ", "use ")) for line in text.splitlines()
    )
    tokens = set(re.findall(r"\b([A-Z][A-Za-z0-9_]{3,60})\b", text))
    sinks = sorted(t for t in tokens if t.endswith(SINK_SUFFIXES) and t != Path(rel_file).stem)
    constants = sorted(set(re.findall(r"\b([A-Z][A-Z0-9_]{5,50})\b", text)))[:30]
    return {
        "file": rel_file, "import_count": imports, "collaborators_and_sinks": sinks[:40],
        "domain_constants": constants,
    }


def _scan(repo: Path, query: str, identifier: bool) -> tuple[list[dict[str, Any]], dict[str, Any], list[str], dict[str, Any] | None]:
    if not SAFE_OPEN:
        # Optional graph remains functional; local fallback cannot safely open repo-relative files here.
        return [], {"files_read": 0, "bytes_read": 0, "files_skipped": 0, "truncated": True,
                    "unavailable": "Secure repository-relative reads are unavailable on this platform."}, [], None
    files, truncated = _repo_paths(repo)
    scope = re.split(r"::|\.", query)[:-1] if identifier else []
    target = re.split(r"::|\.", query)[-1] if identifier else ""
    stats = {"files_read": 0, "bytes_read": 0, "files_skipped": 0, "truncated": truncated}
    tests = [
        rel for rel in files if target and target.lower() in Path(rel).stem.lower()
        and classify_file(rel) == "test_source"
    ][:20]
    source = [
        rel for rel in files if classify_file(rel) == "prod_source"
        and not {"storybook", "__fixtures__"}.intersection(Path(rel).parts)
    ]
    words = list(dict.fromkeys(w.lower() for w in WORDS_RE.findall(query)
                               if len(w) >= 3 and w.lower() not in STOP_WORDS))[:8]
    words = list(dict.fromkeys(w[:-3] if w.endswith("ing") and len(w) > 6 else w for w in words))
    full = query.encode("utf-8")
    token = target.encode("ascii")
    if identifier:
        source.sort(key=lambda rel: (Path(rel).stem.lower() != target.lower(), rel))
    elif words:
        source.sort(key=lambda rel: (-sum(w in rel.lower() for w in words), rel))
    pattern = _symbol_patterns(target) if identifier else ()
    words_bytes = [w.encode("ascii") for w in words]
    ranked: list[tuple[tuple, dict[str, Any]]] = []
    best_definition: tuple[int, str, str] | None = None
    ambiguous = False
    try:
        root_fd = os.open(repo, OPEN_FLAGS | os.O_DIRECTORY)
    except OSError:
        stats["truncated"] = True
        return [], stats, tests, None
    try:
        for i, rel in enumerate(source):
            if i >= MAX_FILES or stats["bytes_read"] >= MAX_SCAN_BYTES:
                stats["truncated"] = True
                break
            raw, status = _read_source(root_fd, rel, MAX_SCAN_BYTES - stats["bytes_read"])
            stats["bytes_read"] += len(raw)
            if status != "ok":
                stats["files_skipped"] += 1
                if status in {"file_size", "byte_budget", "unreadable"}:
                    stats["truncated"] = True
                continue
            stats["files_read"] += 1
            if identifier:
                if token not in raw:
                    continue
            else:
                low = raw.lower() if words_bytes else b""
                if full not in raw and sum(w in low for w in words_bytes) < min(2, len(words_bytes)):
                    continue
                if full not in raw and not words_bytes:
                    continue
            body = raw.decode("utf-8", errors="replace")
            if identifier:
                stem_bonus = 3 if Path(rel).stem.lower() == target.lower() else 0
                parts = [part.lower() for part in Path(rel).with_suffix("").parts]
                scope_bonus = 24 * sum(s.lower() in parts for s in scope)
                hits_in_file = []
                for lineno, line in enumerate(body.splitlines(), 1):
                    if target not in line:
                        continue
                    hit = _symbol_hit(line, target, pattern)
                    if hit is None:
                        continue
                    kind, strength = hit
                    if strength >= 100 and scope and not scope_bonus and not any(
                        re.search(r"\b" + re.escape(s) + r"\b", body) for s in scope
                    ):
                        strength -= 1
                    hits_in_file.append((strength, lineno, kind, line))
                for strength, lineno, kind, line in sorted(hits_in_file, key=lambda item: (-item[0], item[1]))[:4]:
                    if kind in {"declaration", "service_declaration"}:
                        rank = strength + scope_bonus
                        if best_definition is None or rank > best_definition[0]:
                            best_definition = (rank, rel, body)
                            ambiguous = False
                        elif rank == best_definition[0] and rel != best_definition[1]:
                            ambiguous = True
                    score = (strength + scope_bonus + stem_bonus, -lineno, rel)
                    _add_evidence(ranked, score, rel, lineno, kind, line)
            else:
                path_terms = {w for w in words if w in rel.lower()}
                stem_score = 12 if Path(rel).stem.lower() in path_terms else 0
                lines = body.splitlines()
                line_terms = [{w for w in words if w in low_line} for low_line in (line.lower() for line in lines)] if words else []
                focus_terms = set(words[-2:]) if len(words) >= 4 else set()
                line_hits = []
                for index, line in enumerate(lines):
                    if query in line:
                        line_hits.append((200 + len(path_terms), index + 1, "literal", line))
                    elif words and (terms := line_terms[index]):
                        nearby = set().union(*line_terms[max(0, index - 8):index + 9])
                        if len(nearby | path_terms) < min(len(words), 2):
                            continue
                        strength = (len(terms) * 9 + len(path_terms) * 4 + len(nearby | path_terms) * 6
                                    + len(terms & focus_terms) * 10 + stem_score)
                        # Prefer executable expressions over names or prose when terms tie.
                        if re.search(r"\b(?:[A-Za-z_$][\w$]*\.)+[\w$]+\(", line):
                            strength += 3
                        if line.lstrip().startswith(("import ", "from ", "using ", "use ", "//", "#")):
                            strength -= 4
                        line_hits.append((strength, index + 1, "lexical", line))
                for strength, lineno, kind, line in sorted(line_hits, key=lambda item: (-item[0], item[1]))[:2]:
                    _add_evidence(ranked, (strength, -lineno, rel), rel, lineno, kind, line)
    finally:
        os.close(root_fd)
    hits = [item for _, item in sorted(ranked, reverse=True)]
    stats["ambiguous"] = ambiguous
    details = _collaborators(best_definition[1], best_definition[2]) if best_definition and not ambiguous else None
    return hits, stats, tests, details


def _add_evidence(
    ranked: list[tuple[tuple, dict[str, Any]]], score: tuple, rel: str, lineno: int, kind: str, line: str,
) -> None:
    item = (score, {"file": rel, "line_start": lineno, "line_end": lineno, "kind": kind, "text": _snippet(line)})
    if len(ranked) < MAX_EVIDENCE:
        heapq.heappush(ranked, item)
    elif score > ranked[0][0]:
        heapq.heapreplace(ranked, item)


def _graph_answer(result: dict[str, Any]) -> Any:
    if not result.get("ok"):
        return {"error": _snippet(str(result.get("error", "CBM query failed")))}
    data = result.get("data")
    if len(json.dumps(data, ensure_ascii=False).encode("utf-8", errors="replace")) > MAX_GRAPH_BYTES:
        return {"error": "CBM response exceeded the output limit"}
    return data


def _graph(repo: Path, query: str) -> dict[str, Any]:
    # Caller validates query as a plain ASCII identifier before using a Cypher string literal.
    proj = cbm_project_name(repo)
    calls = (
        "MATCH (a)-[r:CALLS]->(b) "
        f"WHERE (a.qualified_name CONTAINS '{query}' OR a.file_path CONTAINS '{query}') "
        "AND NOT b.file_path CONTAINS '/test/' "
        "OPTIONAL MATCH (fa:File {file_path: a.file_path})-[:IMPORTS]->(fb:File {file_path: b.file_path}) "
        "WITH a, b, fb WHERE a.file_path = b.file_path OR fb IS NOT NULL "
        "RETURN a.name AS caller, b.name AS callee, b.file_path AS callee_file LIMIT 60"
    )
    usage = (
        "MATCH (a)-[:USAGE]->(b) "
        f"WHERE a.file_path CONTAINS '{query}' AND NOT b.file_path CONTAINS '/test/' "
        "RETURN DISTINCT b.name AS used_symbol, b.file_path AS file LIMIT 60"
    )
    cbm_calls = cbm_cli("query_graph", {"project": proj, "query": calls}, cwd=repo, timeout=25)
    if not cbm_calls.get("available"):
        return {"cbm_available": False, "fallback_queries": {"filtered_calls": calls, "usage_sinks": usage}}
    return {
        "cbm_available": True, "filtered_calls": _graph_answer(cbm_calls),
        "usage_sinks": _graph_answer(cbm_cli("query_graph", {"project": proj, "query": usage}, cwd=repo, timeout=25)),
    }


def run_trace(repo: Path, symbol: str) -> dict[str, Any]:
    query = symbol.strip()
    invalid = not query or len(query) > MAX_QUERY_CHARS or bool(CONTROL_RE.search(symbol))
    identifier = not invalid and bool(SYMBOL_RE.fullmatch(query))
    graph = {"cbm_available": False, "skipped": "CBM graph queries require an exact identifier."}
    hits: list[dict[str, Any]] = []
    stats: dict[str, Any] = {}
    tests: list[str] = []
    details = None
    suggestions = []
    if invalid:
        status = "invalid_query"
        suggestions = ["Use one short identifier or a question of at most 256 characters on a single line."]
    else:
        hits, stats, tests, details = _scan(repo.resolve(), query, identifier)
        if identifier:
            graph = _graph(repo, query)
        if stats.get("ambiguous"):
            status = "ambiguous"
            suggestions = ["Qualify the identifier with its module or type; inspect the competing declaration spans."]
        elif details:
            status = "declaration"
        elif hits:
            status = "references" if identifier else "lexical"
            suggestions = ["Use a declaration name from these spans for a more precise trace. These are source hints, not a call chain."]
        else:
            status = "no_match"
            suggestions = ["Try an exact class or function identifier, or 2–3 code terms from a known module, UI label, or error."]
        if stats.get("unavailable"):
            suggestions.append(stats["unavailable"])
        elif stats.get("truncated"):
            suggestions.append("The source scan was limited. Rerun against a narrower module if the result is incomplete.")
    return {
        "repo": str(repo.resolve()),
        "symbol": _snippet(query[:MAX_QUERY_CHARS]),
        "evidence_status": status,
        "source_evidence": hits,
        "next_steps": suggestions,
        "scan": stats,
        "primary_file": details["file"] if details else None,
        "matched_files": list(dict.fromkeys(hit["file"] for hit in hits)),
        "paired_tests": tests,
        "static_collaborators": details,
        "cbm_trace": graph,
    }
