"""Shared utilities: subprocess runners, production-file classifier, manifest-based module resolver, CBM wrapper."""

from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

# Generic source extensions (language-agnostic classification, zero framework adapters)
SOURCE_EXTS = {
    ".java", ".kt", ".scala", ".groovy",
    ".py", ".go", ".rs",
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
    ".cs", ".fs", ".vb",
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp",
    ".rb", ".php", ".swift", ".m", ".mm", ".dart", ".ex", ".exs", ".lua",
}

CONFIG_EXTS = {".sql", ".xml", ".yml", ".yaml", ".json", ".toml", ".properties", ".proto", ".graphql"}

IGNORED_DIRS = {
    ".git", ".svn", ".hg", ".idea", ".vscode", ".gradle", ".mvn",
    "node_modules", "target", "build", "dist", "out", "bin", "obj",
    "__pycache__", ".venv", "venv", "vendor", ".next", ".nuxt",
}

# Path segments indicating non-production code (tests, benchmarks, docs, scripts, vendored static assets)
NON_PROD_SEGMENTS = {
    "test", "tests", "__tests__", "spec", "specs", "it", "e2e", "integration-test",
    "benchmark", "benchmarks", "perf", "loadtest", "k6", "jmeter", "stress",
    "docs", "doc", "documentation", "examples", "example", "sample", "samples",
    "demo", "demos", "fixture", "fixtures", "mock", "mocks", "scripts", "script",
    "tools", "ops", "deploy", "k8s", "helm", "terraform", ".github", ".gitlab",
    "wwwroot", "third_party", "thirdparty", "3rdparty", "bower_components",
}

# Build/package manifest filenames used to detect real physical modules across any language
MODULE_MANIFEST_NAMES = {
    "pom.xml", "build.gradle", "build.gradle.kts",
    "package.json", "pyproject.toml", "setup.py",
    "go.mod", "Cargo.toml", "CMakeLists.txt",
}

# Generic architectural/layer directory names stripped during structural bucketing
TECH_LAYER_SEGMENTS = {
    "src", "source", "main", "java", "kotlin", "scala", "python", "pkg", "cmd", "internal", "lib", "app",
    "packages", "modules", "services", "apps",
    "com", "org", "net", "io", "cn", "co",
    "controller", "controllers", "rest", "web", "http", "api", "rpc", "grpc", "endpoint", "endpoints",
    "service", "services", "impl", "biz", "manager", "managers", "handler", "handlers",
    "repository", "repositories", "repo", "dao", "mapper", "mappers", "store", "storage",
    "model", "models", "entity", "entities", "domain", "dto", "dtos", "vo", "vos", "bo", "po",
    "pojo", "pojos", "req", "res", "request", "response", "param", "params", "query", "command",
    "util", "utils", "helper", "helpers", "common", "shared", "core", "base", "support",
    "config", "configs", "configuration", "constant", "constants", "enums", "enum", "type", "types",
    "exception", "exceptions", "error", "errors", "event", "events", "listener", "listeners",
    "converter", "converters", "assembler", "assemblers", "adapter", "adapters", "client", "clients",
    "aspect", "aspects", "filter", "filters", "interceptor", "interceptors", "middleware",
    "annotation", "annotations", "validator", "validators", "builder", "builders", "factory",
    "infrastructure", "application", "interfaces", "facade", "port", "ports",
}

VENDOR_JS_RE = re.compile(
    r"(\.min\.(js|css)$|^jquery|^bootstrap|^moment|^lodash|^echarts|^laydate|^layui|^ztree|^ueditor)",
    re.IGNORECASE,
)


def augmented_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_paths = [
        "/opt/homebrew/bin",
        "/usr/local/bin",
        os.path.expanduser("~/.local/bin"),
        os.path.expanduser("~/go/bin"),
        os.path.expanduser("~/.cargo/bin"),
    ]
    cur = env.get("PATH", "")
    parts = [p for p in extra_paths if p and p not in cur.split(":")]
    if parts:
        env["PATH"] = ":".join(parts) + (":" + cur if cur else "")
    return env


def which_tool(name: str) -> str | None:
    return shutil.which(name, path=augmented_env().get("PATH"))


def run_cmd(
    args: list[str],
    cwd: str | Path,
    timeout: int = 30,
    stdin_text: str | None = None,
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            env=augmented_env(),
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    except subprocess.TimeoutExpired as exc:
        return 124, exc.stdout or "", f"Command timed out after {timeout}s"


from datetime import datetime, timedelta, timezone


def read_text_auto(path: Path) -> str:
    """Read a text file with UTF-8 fast path and GB18030 fallback for legacy repos."""
    raw = path.read_bytes()
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def git_since_arg(repo: Path, months: int) -> str | None:
    """Anchor a Git lookback window to HEAD's commit date (not wall-clock now). Returns None when months <= 0 (all-time)."""
    if months <= 0:
        return None
    rc, out, _ = run_cmd(["git", "log", "-1", "--format=%ct", "HEAD"], cwd=repo, timeout=10)
    if rc == 0 and out.strip().isdigit():
        head_ts = int(out.strip())
        cutoff = datetime.fromtimestamp(head_ts, tz=timezone.utc) - timedelta(days=months * 30)
        return f"--since={cutoff.strftime('%Y-%m-%d')}"
    return f"--since={months} months ago"


def git_head_status(repo: Path) -> dict[str, Any]:
    """Inspect HEAD SHA, commit date, branch, and offline ahead/behind count vs upstream or origin default branch."""
    rc_sha, sha, _ = run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=repo, timeout=10)
    head_sha = sha.strip() if rc_sha == 0 else None
    rc_dt, dt, _ = run_cmd(["git", "log", "-1", "--format=%cs", "HEAD"], cwd=repo, timeout=10)
    head_date = dt.strip() if rc_dt == 0 else None
    rc_br, br, _ = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, timeout=10)
    branch = br.strip() if rc_br == 0 else None

    upstream: str | None = None
    rc_up, up, _ = run_cmd(["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], cwd=repo, timeout=10)
    if rc_up == 0 and up.strip():
        upstream = up.strip()
    else:
        for cand in ("origin/main", "origin/master"):
            rc_c, _, _ = run_cmd(["git", "rev-parse", "--verify", "--quiet", cand], cwd=repo, timeout=10)
            if rc_c == 0:
                upstream = cand
                break

    ahead = 0
    behind = 0
    if head_sha and upstream:
        rc_ab, ab, _ = run_cmd(["git", "rev-list", "--left-right", "--count", f"HEAD...{upstream}"], cwd=repo, timeout=10)
        if rc_ab == 0 and ab.strip():
            parts = ab.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                ahead, behind = int(parts[0]), int(parts[1])

    return {
        "head_sha": head_sha,
        "head_date": head_date,
        "branch": branch,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "is_stale_head": behind > 0,
    }


def git_history_coverage(repo: Path, months: int) -> dict[str, Any]:
    """Compare non-merge commit count in the lookback window vs all-time history."""
    rc_all, out_all, _ = run_cmd(["git", "rev-list", "--count", "--no-merges", "HEAD"], cwd=repo, timeout=15)
    all_time = int(out_all.strip()) if rc_all == 0 and out_all.strip().isdigit() else 0
    since_arg = git_since_arg(repo, months)
    if since_arg is None:
        window_commits = all_time
    else:
        rc_w, out_w, _ = run_cmd(["git", "rev-list", "--count", "--no-merges", since_arg, "HEAD"], cwd=repo, timeout=15)
        window_commits = int(out_w.strip()) if rc_w == 0 and out_w.strip().isdigit() else 0
    pct = round(100.0 * window_commits / all_time, 1) if all_time > 0 else 100.0
    return {
        "window_months": months,
        "window_commits": window_commits,
        "all_time_commits": all_time,
        "window_pct": pct,
    }


def same_language_family(ext_a: str, ext_b: str) -> bool:
    """Check whether two source extensions belong to the same language ecosystem (prevents cross-language test pairing)."""
    a, b = ext_a.lower(), ext_b.lower()
    if a == b:
        return True
    families = (
        {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"},
        {".java", ".kt", ".scala", ".groovy"},
        {".cs", ".fs", ".vb"},
        {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp"},
        {".m", ".mm", ".swift"},
    )
    return any(a in fam and b in fam for fam in families)


def is_test_filename(name: str) -> bool:
    low = name.lower()
    stem = Path(low).stem
    return (
        stem.endswith("test")
        or stem.endswith("tests")
        or stem.endswith("spec")
        or stem.endswith("it")
        or stem.startswith("test_")
        or ".test." in low
        or ".spec." in low
    )


def is_build_or_vendor_file(name: str) -> bool:
    low = name.lower()
    if VENDOR_JS_RE.search(low):
        return True
    if low.endswith((".config.ts", ".config.js", ".config.mjs", ".config.cjs", ".d.ts")):
        return True
    return False


def classify_file(rel_path: str) -> str:
    """Classify a repo-relative file path into prod_source, test_source, config, doc, or other."""
    p = Path(rel_path)
    ext = p.suffix.lower()
    parts_low = [part.lower() for part in p.parts[:-1]]

    if ext in {".md", ".rst", ".adoc", ".txt"}:
        return "doc"

    if any(seg in NON_PROD_SEGMENTS or seg.endswith((".tests", ".test", "-tests", "-test")) for seg in parts_low):
        if ext in SOURCE_EXTS:
            return "test_source"
        return "other"

    if ext in SOURCE_EXTS:
        if is_test_filename(p.name):
            return "test_source"
        if is_build_or_vendor_file(p.name):
            return "other"
        return "prod_source"

    if ext in CONFIG_EXTS:
        return "config"

    return "other"


def list_repo_files(repo: Path) -> list[str]:
    """List repo-relative files quickly via git ls-files (falls back to os.walk)."""
    rc, out, _ = run_cmd(["git", "ls-files", "-co", "--exclude-standard"], cwd=repo, timeout=20)
    if rc == 0 and out.strip():
        files = []
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            if any(part in IGNORED_DIRS for part in Path(line).parts):
                continue
            files.append(line)
        return files

    files = []
    for root, dirs, filenames in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        rel_root = Path(root).relative_to(repo)
        for fn in filenames:
            rel = str(rel_root / fn) if str(rel_root) != "." else fn
            files.append(rel)
    return files


def detect_module_roots(all_files: list[str]) -> set[str]:
    """Language-agnostic module detection via build/package manifests (pom.xml, *.csproj, package.json, etc.)."""
    roots: set[str] = set()
    for rel in all_files:
        p = Path(rel)
        name = p.name
        if name in MODULE_MANIFEST_NAMES or p.suffix.lower() in {".csproj", ".fsproj", ".vbproj"}:
            parent = str(p.parent)
            if parent != ".":
                roots.add(parent)
    return roots


def resolve_module(rel_path: str, module_roots: set[str]) -> str:
    """Resolve a file's physical module using nearest ancestor manifest directory (works across Java/.NET/TS/Py/Go/Rust)."""
    p = Path(rel_path)
    for anc in p.parents:
        s = str(anc)
        if s in module_roots:
            return anc.name
    # Fallback when no nested manifest exists: deepest meaningful top folder (skipping generic 'src'/'source')
    parts = p.parts[:-1]
    for seg in parts:
        if seg.lower() not in {"src", "source", "packages", "apps", "modules"}:
            return seg
    return parts[0] if parts else "<root>"


def structural_bucket(rel_path: str) -> str:
    """Language-agnostic structural bucketing: strip tech layers and keep module + domain anchor."""
    parts = list(Path(rel_path).parts[:-1])
    if not parts:
        return "<root>"

    module = parts[0]
    meaningful: list[str] = []
    for idx, seg in enumerate(parts):
        low = seg.lower()
        if idx == 0:
            continue
        if low in TECH_LAYER_SEGMENTS:
            continue
        if idx <= 5 and low in {"app", "paas", "crm", "core", "platform"} and len(parts) > idx + 1:
            continue
        meaningful.append(seg)

    if not meaningful:
        return module
    return f"{module}/{'/'.join(meaningful[:2])}"


def cbm_project_name(repo: Path) -> str:
    """Derive CBM's canonical project name from absolute path (/a/b/c -> a-b-c)."""
    resolved = str(repo.resolve()).lstrip("/")
    return re.sub(r"[/\\]", "-", resolved)


def cbm_cli(tool_name: str, payload: dict[str, Any] | None = None, cwd: Path | None = None, timeout: int = 30) -> dict[str, Any]:
    """Invoke codebase-memory-mcp CLI mode if available; return structured status otherwise."""
    cbm_bin = which_tool("codebase-memory-mcp")
    eff_payload = dict(payload) if payload is not None else None
    if tool_name == "query_graph" and eff_payload is not None and "format" not in eff_payload:
        eff_payload["format"] = "json"
    if not cbm_bin:
        return {
            "available": False,
            "error": "codebase-memory-mcp not found in PATH",
            "command": f"codebase-memory-mcp cli --quiet {tool_name}",
        }

    args = [cbm_bin, "cli", "--quiet", tool_name]
    stdin_text = json.dumps(eff_payload, ensure_ascii=False) if eff_payload else None
    rc, out, err = run_cmd(args, cwd=cwd or Path.cwd(), timeout=timeout, stdin_text=stdin_text)
    if rc != 0:
        return {
            "available": True,
            "ok": False,
            "rc": rc,
            "error": (err or out).strip()[:500],
        }

    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        data = {"raw": out.strip()}
    return {"available": True, "ok": True, "data": data}


def emit_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def run_cache_dir(repo: Path, create: bool = False) -> Path:
    """Return the CLI-managed per-repo cache directory outside the repo and outside /tmp."""
    resolved = repo.resolve()
    xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".cache")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", resolved.name).strip("-") or "repo"
    short_hash = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:8]
    target = base / "repomem" / f"{slug}-{short_hash}"
    if create:
        target.mkdir(parents=True, exist_ok=True)
    return target


def clean_run_cache(repo: Path) -> dict[str, Any]:
    """Remove all CLI-managed process files for the target repository."""
    target = run_cache_dir(repo, create=False)
    if not target.exists():
        return {"cache_dir": str(target), "existed": False, "removed_files": 0}
    removed = 0
    for item in sorted(target.rglob("*"), reverse=True):
        try:
            if item.is_file() or item.is_symlink():
                item.unlink()
                removed += 1
            elif item.is_dir():
                item.rmdir()
        except OSError:
            pass
    try:
        target.rmdir()
    except OSError:
        pass
    return {"cache_dir": str(target), "existed": True, "removed_files": removed}
