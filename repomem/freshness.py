"""Local, conservative evidence checks for per-card Git freshness."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .common import run_cmd

COMMIT_RE = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
ABBREVIATED_COMMIT_RE = re.compile(r"[0-9a-f]{4,64}\Z")
HASH_RE = re.compile(r"[0-9a-f]{64}\Z")
ANCHOR_RE = re.compile(r"([^:=]+):(\d+)(?:-(\d+))?=([^\W\d]\w*)\Z")
MAX_EVIDENCE_BYTES = 2 * 1024 * 1024
MAX_ANCHORS = 128
# Remove common comments and quoted literals without changing line numbers.
NON_CODE_RE = re.compile(
    r'/\*[\s\S]*?(?:\*/|\Z)|<!--[\s\S]*?(?:-->|\Z)'
    r'|"""[\s\S]*?(?:"""|\Z)|"(?:\\.|[^"\\\n])*"'
    r"|'(?:\\.|[^'\\\n])*'|\x60(?:\\.|[^\x60\\])*\x60"
    r"|//[^\n]*|(?m:^[ \t]*(?:\#|--)[^\n]*)|[ \t]\#[^\n]*"
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_relative(root: Path, rel: str) -> Path:
    relative = Path(rel)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("path must be repository-relative")
    resolved = root / relative
    if resolved.resolve() != root.resolve() / relative:
        raise ValueError("linked paths cannot be source evidence")
    return resolved


def bounded_read(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError("evidence file is missing")
    with path.open("rb") as fd:
        data = fd.read(MAX_EVIDENCE_BYTES + 1)
    if len(data) > MAX_EVIDENCE_BYTES:
        raise ValueError(f"evidence exceeds {MAX_EVIDENCE_BYTES} bytes")
    return data


def git_head(repo: Path) -> str | None:
    rc, value, _ = run_cmd(["git", "rev-parse", "--verify", "HEAD"], repo)
    sha = value.strip()
    return sha if rc == 0 and COMMIT_RE.fullmatch(sha) else None


def resolve_commit(repo: Path, value: object) -> str | None:
    if not isinstance(value, str) or not ABBREVIATED_COMMIT_RE.fullmatch(value):
        return None
    if COMMIT_RE.fullmatch(value):
        return value
    rc, output, _ = run_cmd(["git", "rev-parse", "--verify", f"{value}^{{commit}}"], repo)
    sha = output.strip()
    return sha if rc == 0 and COMMIT_RE.fullmatch(sha) else None


def git_changed(repo: Path, *revisions: str, cached: bool = False) -> set[str]:
    args = ["git", "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z"]
    if cached:
        args.append("--cached")
    rc, value, _ = run_cmd([*args, *revisions, "--"], repo)
    if rc:
        raise ValueError("Git diff unavailable; refresh the checkout or restore the verified commit")
    return set(value.rstrip("\0").split("\0")) - {""}


def tracked_bytes(repo: Path, path: str, head: str) -> bytes:
    rc, size, _ = run_cmd(["git", "cat-file", "-s", f"{head}:{path}"], repo)
    if rc or not size.strip().isdigit():
        raise ValueError("evidence file is not readable at verified HEAD")
    if int(size) > MAX_EVIDENCE_BYTES:
        raise ValueError(f"Git evidence exceeds {MAX_EVIDENCE_BYTES} bytes")
    try:
        blob = subprocess.run(
            ["git", "cat-file", "blob", f"{head}:{path}"], cwd=repo,
            capture_output=True, timeout=15, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("evidence file is not readable at verified HEAD") from exc
    if len(blob) > MAX_EVIDENCE_BYTES:
        raise ValueError(f"Git evidence exceeds {MAX_EVIDENCE_BYTES} bytes")
    return blob


def parse_anchor(value: str) -> tuple[str, int, int, str]:
    match = ANCHOR_RE.fullmatch(value)
    if not match:
        raise ValueError("use PATH:LINE[-END]=IDENTIFIER for each source pointer")
    path, start, end, symbol = match.groups()
    first, last = int(start), int(end or start)
    if not (1 <= first <= last and last - first < 50):
        raise ValueError("anchor ranges must cover 1 to 50 lines")
    return path, first, last, symbol


def anchor_text(source: bytes, first: int, last: int, symbol: str) -> bytes:
    lines = source.splitlines()
    if not 1 <= first <= last <= len(lines) or last - first >= 50:
        raise ValueError("source anchor is out of bounds")
    snippet = b"\n".join(lines[first - 1:last])
    matches = re.compile(rf"(?<![\w$]){re.escape(symbol)}(?![\w$])")
    text = source.decode("utf-8", errors="replace")
    code = NON_CODE_RE.sub(lambda m: " " + "\n" * m[0].count("\n"), text)
    if any(matches.search(line) for line in code.splitlines()[first - 1:last]):
        return snippet
    raise ValueError(f"identifier {symbol!r} not found on the specified source lines")


def proof_metadata(card: dict[str, Any]) -> dict[str, Any] | None:
    proof = card.get("proof")
    if not isinstance(proof, dict) or proof.get("kind") != "explicit-lexical-anchor-v1":
        return None
    if not isinstance(proof.get("card_sha256"), str) or not HASH_RE.fullmatch(proof["card_sha256"]):
        return None
    anchors = proof.get("anchors")
    if not isinstance(anchors, list) or not 1 <= len(anchors) <= MAX_ANCHORS:
        return None
    for item in anchors:
        if not isinstance(item, dict):
            return None
        path, first, last, symbol = (item.get(k) for k in ("path", "start", "end", "symbol"))
        if not isinstance(path, str) or not isinstance(symbol, str) or not symbol.isidentifier():
            return None
        if type(first) is not int or type(last) is not int or not 1 <= first <= last < first + 50:
            return None
        for key in ("snippet_sha256", "source_sha256"):
            sha = item.get(key)
            if not isinstance(sha, str) or not HASH_RE.fullmatch(sha):
                return None
    return proof


def write_manifest(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    old_mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    stage = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False,
        ) as out:
            stage = Path(out.name)
            json.dump(obj, out, ensure_ascii=False, indent=2)
            out.write("\n")
        stage.chmod(old_mode)
        os.replace(stage, path)
    finally:
        if stage is not None and stage.exists():
            stage.unlink()
