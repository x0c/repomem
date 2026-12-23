"""outline: language-agnostic structural outline, method line spans, attribute census, and risk markers for oversized files."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from .common import read_text_auto

# Class / type declarations across C#, Java, Kotlin, TS/JS, Go, Rust, Python, PHP, C++
TYPE_DECL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:public|private|protected|internal|abstract|sealed|static|final|partial|open|data|\s)*"
    r"(?:class|interface|struct|enum|record|trait)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|^\s*type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface)\b"
)

# Brace-delimited method/function declarations (C#, Java, Kotlin, TS/JS, Go, Rust, PHP, C++)
BRACE_METHOD_RE = re.compile(
    r"^\s*(?:"
    r"(?:export\s+)?(?:default\s+)?(?:public|private|protected|internal|static|virtual|override|abstract|sealed|async|extern|readonly|unsafe|inline|final|synchronized|suspend|pub(?:\([^)]*\))?|\s)+"
    r"(?:func\s+(?:\([^)]*\)\s+)?|fn\s+|fun\s+|function\s+|(?:[A-Za-z_][A-Za-z0-9_<>,.\[\]\?\s]*?)\s+)"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\s*\("
    r"|(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\s*\("
    r"|func\s+(?:\([^)]*\)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\s*\("
    r")"
)

PY_DEF_RE = re.compile(r"^(\s*)(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
PY_CLASS_RE = re.compile(r"^(\s*)class\s+([A-Za-z_][A-Za-z0-9_]*)\b")

# Attributes / decorators directly preceding methods ([HttpPost], @GetMapping, #[test])
ATTR_RE = re.compile(r"^\s*(?:\[([A-Za-z_][A-Za-z0-9_]*)|@([A-Za-z_][A-Za-z0-9_]*)|#\[([A-Za-z_][A-Za-z0-9_]*))")

CONTROL_KEYWORDS = {
    "if", "else", "for", "foreach", "while", "switch", "catch", "using", "lock",
    "return", "throw", "new", "sizeof", "typeof", "nameof", "when", "match", "try",
}

# Language-agnostic control-flow branch keywords (decision-density proxy, zero domain heuristics)
BRANCH_KW_RE = re.compile(r"\b(?:if|elif|case|catch|except|when)\b")
HIGH_BRANCH_THRESHOLD = 10

# Language-agnostic high-signal risk markers inside method bodies
RISK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("sync_over_async", re.compile(r"\.(?:Result|Wait\s*\(|GetAwaiter\s*\(\s*\)\s*\.GetResult\s*\()")),
    ("thread_sleep", re.compile(r"\b(?:Thread\.Sleep|time\.sleep|Thread\.sleep)\s*\(")),
    ("empty_catch", re.compile(r"\bcatch\b[^{]*\{\s*(?://[^\n]*)?\s*\}")),
    (
        "hardcoded_bypass",
        re.compile(
            r"(?:vcode|code|otp|sms|token|password|passwd|secret|mobile|phone|bypass)\s*==\s*[\"'][0-9A-Za-z]{4,16}[\"']",
            re.IGNORECASE,
        ),
    ),
    ("todo_warn", re.compile(r"(?:FIXME|HACK|WORKAROUND|DO NOT|MUST NOT|禁止|不要|严禁)")),
]


def _count_branches(lines: list[str], start_idx: int, end_idx: int) -> int:
    count = 0
    for raw in lines[start_idx:end_idx + 1]:
        s = raw.strip()
        if not s or s.startswith(("//", "/*", "*", "#")):
            continue
        cleaned = re.sub(r"//.*$", "", raw)
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', cleaned)
        count += len(BRANCH_KW_RE.findall(cleaned))
    return count


def _scan_risks(lines: list[str], start_idx: int, end_idx: int) -> tuple[list[str], int]:
    chunk = "\n".join(lines[start_idx:end_idx + 1])
    flags: list[str] = []
    for name, pat in RISK_PATTERNS:
        if pat.search(chunk):
            flags.append(name)
    branches = _count_branches(lines, start_idx, end_idx)
    if branches >= HIGH_BRANCH_THRESHOLD:
        flags.append("high_branch")
    return flags, branches


def _collect_preceding_attrs(lines: list[str], idx: int) -> list[str]:
    attrs: list[str] = []
    j = idx - 1
    while j >= 0:
        s = lines[j].strip()
        if not s or s.startswith(("//", "///", "#", "/*", "*")):
            j -= 1
            continue
        m = ATTR_RE.match(s)
        if m:
            name = next(g for g in m.groups() if g)
            attrs.append(name)
            j -= 1
            continue
        break
    attrs.reverse()
    return attrs


def _outline_python(lines: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    types: list[dict[str, Any]] = []
    methods: list[dict[str, Any]] = []
    n = len(lines)

    for i, line in enumerate(lines):
        cm = PY_CLASS_RE.match(line)
        if cm:
            types.append({"name": cm.group(2), "line": i + 1})
            continue
        dm = PY_DEF_RE.match(line)
        if dm:
            indent = len(dm.group(1))
            name = dm.group(2)
            attrs = _collect_preceding_attrs(lines, i)
            end = i
            for k in range(i + 1, n):
                raw = lines[k]
                if not raw.strip() or raw.lstrip().startswith("#"):
                    continue
                cur_indent = len(raw) - len(raw.lstrip(" \t"))
                if cur_indent <= indent:
                    break
                end = k
            risks, branches = _scan_risks(lines, i, end)
            if re.search(r"except\b[^:]*:\s*\n\s*pass\b", "\n".join(lines[i:end + 1])):
                if "empty_catch" not in risks:
                    risks.append("empty_catch")
            methods.append({
                "name": name,
                "start_line": i + 1,
                "end_line": end + 1,
                "lines": end - i + 1,
                "branches": branches,
                "attributes": attrs,
                "risks": risks,
            })
    return types, methods


def _find_brace_block_end(lines: list[str], start_idx: int) -> int:
    """Find closing brace line index for a method starting at start_idx."""
    depth = 0
    seen_open = False
    n = len(lines)
    # Limit header scan to 12 lines before giving up on finding '{'
    for k in range(start_idx, n):
        line = lines[k]
        # Strip simple single-line comments and quoted strings for cleaner brace balance
        cleaned = re.sub(r"//.*$", "", line)
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", cleaned)
        opens = cleaned.count("{")
        closes = cleaned.count("}")
        if opens > 0:
            seen_open = True
        depth += opens - closes
        if seen_open and depth <= 0:
            return k
        if not seen_open:
            if ";" in cleaned:
                return k
            if k - start_idx > 60:
                return start_idx
    return n - 1


def _outline_brace_lang(lines: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    types: list[dict[str, Any]] = []
    methods: list[dict[str, Any]] = []

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*", "#")):
            continue

        tm = TYPE_DECL_RE.match(line)
        if tm:
            tname = next((g for g in tm.groups() if g), None)
            if tname:
                types.append({"name": tname, "line": i + 1})
            continue

        if re.match(r"^(?:throw|return|new|else|case|yield|await|assert|delete|goto)\b", stripped):
            continue
        mm = BRACE_METHOD_RE.match(line)
        if mm:
            mname = next((g for g in mm.groups() if g), None)
            if not mname or mname in CONTROL_KEYWORDS:
                continue
            attrs = _collect_preceding_attrs(lines, i)
            end = _find_brace_block_end(lines, i)
            risks, branches = _scan_risks(lines, i, end)
            methods.append({
                "name": mname,
                "start_line": i + 1,
                "end_line": end + 1,
                "lines": end - i + 1,
                "branches": branches,
                "attributes": attrs,
                "risks": risks,
            })

    return types, methods


def run_outline(repo: Path, file_path: str, top_n: int = 30) -> dict[str, Any]:
    """Generate a structural outline for a large source file to avoid linear blind reading."""
    rel = file_path.lstrip("./")
    full = (repo / rel).resolve()
    repo_res = repo.resolve()
    try:
        full.relative_to(repo_res)
    except ValueError:
        return {"file": rel, "error": f"Path escapes repository root: {file_path}"}

    if not full.is_file():
        return {"file": rel, "error": f"File does not exist: {rel}"}

    text = read_text_auto(full)
    lines = text.splitlines()
    ext = full.suffix.lower()

    if ext == ".py":
        types, methods = _outline_python(lines)
    else:
        types, methods = _outline_brace_lang(lines)

    attr_counts: Counter[str] = Counter()
    risk_counts: Counter[str] = Counter()
    for m in methods:
        for a in m["attributes"]:
            attr_counts[a] += 1
        for r in m["risks"]:
            risk_counts[r] += 1

    longest = sorted(methods, key=lambda m: (-m["lines"], m["start_line"]))[:top_n]
    risky = sorted(
        [m for m in methods if m["risks"]],
        key=lambda m: (-m.get("branches", 0), -m["lines"], m["start_line"]),
    )
    methods_with_attrs = sum(1 for m in methods if m["attributes"])

    return {
        "repo": str(repo_res),
        "file": rel,
        "total_lines": len(lines),
        "type_count": len(types),
        "types": types[:20],
        "method_count": len(methods),
        "methods_with_attributes": methods_with_attrs,
        "attribute_counts": [{"attribute": a, "count": c} for a, c in attr_counts.most_common(15)],
        "risk_summary": dict(risk_counts),
        "longest_methods": longest,
        "risky_methods": risky[:top_n],
    }
