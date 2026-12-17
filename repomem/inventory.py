"""inventory (v0.3.3): 100% prod-file inventory, cross-language annotation/attribute spread, cross-cutting mechanisms, shared libs & build hooks."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .common import (
    cbm_cli,
    cbm_project_name,
    classify_file,
    detect_module_roots,
    list_repo_files,
    resolve_module,
    run_cmd,
    structural_bucket,
    which_tool,
)

# Extensions where `[Attr]` syntax represents attributes (C#/F#/Rust), NOT JS/TS computed properties
BRACKET_ATTR_EXTS = {".cs", ".fs", ".vb", ".rs"}

AT_PATTERN = re.compile(r"^\s*@([A-Z][A-Za-z0-9_]{1,50})\b")
BRACKET_ATTR_PATTERN = re.compile(r"^\s*\[([A-Z][A-Za-z0-9_]{1,50})(?:\(|\])")

# High-noise stdlib / serialization / validation annotations to separate from architectural markers
STD_NOISE_MARKERS = {
    "Override", "Deprecated", "SuppressWarnings", "Nullable", "NonNull", "NotNull", "NotBlank", "NotEmpty",
    "Slf4j", "Data", "Getter", "Setter", "Builder", "NoArgsConstructor", "AllArgsConstructor",
    "RequiredArgsConstructor", "EqualsAndHashCode", "ToString", "Accessors", "Valid", "Validated",
    "JsonProperty", "JsonIgnore", "JsonFormat", "Schema", "ApiModelProperty", "Tag", "Operation",
    "Param", "Autowired", "Resource", "Value", "Service", "Component", "Repository", "Configuration",
    "Bean", "Mapper", "TableField", "TableId", "Mapping", "RestController", "Controller",
    "RequestMapping", "PostMapping", "GetMapping", "PutMapping", "DeleteMapping", "PatchMapping",
    "Test", "DisplayName", "BeforeEach", "AfterEach", "Mock", "InjectMocks",
    "Serializable", "DataContract", "DataMember", "Description",
}

# Purely generic software-architecture cross-cutting mechanism patterns (zero project-specific terms)
MECHANISM_PATTERNS: dict[str, re.Pattern[str]] = {
    "auth-permission": re.compile(r"(permission|auth|rbac|acl|token|security|privilege|rowperm)", re.IGNORECASE),
    "outbox-messaging": re.compile(r"(outbox|mq|kafka|rabbit|rocketmq|pubsub|eventbus|dispatcher|deadletter|dlq)", re.IGNORECASE),
    "caching": re.compile(r"(cache|caffeine|redis|memoiz)", re.IGNORECASE),
    "db-sharding-dialect": re.compile(r"(shard|dialect|datasource|routingds|dbprofile|tenantdb|tablewrite|tablesplit)", re.IGNORECASE),
    "concurrency-locking": re.compile(r"(lock|semaphore|ratelimit|throttle|circuitbreaker|breaker|idempoten|striped)", re.IGNORECASE),
    "i18n-multilang": re.compile(r"(i18n|multilang|locale|translat)", re.IGNORECASE),
    "excel-export": re.compile(r"(excel|export|csvwriter|sheetwriter)", re.IGNORECASE),
    "aop-interceptors": re.compile(r"(aspect|interceptor|middleware|filter|advice|metaobjecthandler)", re.IGNORECASE),
    "observability-tracing": re.compile(r"(trace|tracing|metric|telemetry|audit|monitor|diagnostic)", re.IGNORECASE),
    "job-scheduling": re.compile(r"(quartz|cron|scheduler|scheduled|xxljob)", re.IGNORECASE),
}

SHARED_LIB_RE = re.compile(
    r"(^|[-_/])(common|shared|framework|sdk|kit|base|core-lib|autoupdate|skeleton|template|platform)([-_/]|$)",
    re.IGNORECASE,
)

BUILD_HOOK_EXACT = {
    "Makefile", "build.mk", "Justfile", "Taskfile.yml", "docker-compose.yml",
    "docker-compose.yaml", ".gitlab-ci.yml", "Jenkinsfile",
}


def discover_markers(
    repo: Path,
    prod_files: list[str],
    module_roots: set[str],
    top_n: int = 40,
) -> dict[str, Any]:
    """Self-discover top annotation/attribute tokens and their cross-module spread."""
    counts: Counter[str] = Counter()
    marker_modules: dict[str, set[str]] = defaultdict(set)
    marker_samples: dict[str, str] = {}
    rg_bin = which_tool("rg")

    def _record(token: str, fpath: str) -> None:
        counts[token] += 1
        marker_modules[token].add(resolve_module(fpath, module_roots))
        if token not in marker_samples:
            marker_samples[token] = fpath

    if rg_bin and prod_files:
        prod_set = set(prod_files)
        rc, out, _ = run_cmd(
            [
                rg_bin,
                "--no-heading",
                "--with-filename",
                "--no-line-number",
                "-o",
                r"^\s*(?:@[A-Z][A-Za-z0-9_]{1,50}|\[[A-Z][A-Za-z0-9_]{1,50}(?:\(|\]))",
                ".",
            ],
            cwd=repo,
            timeout=30,
        )
        if rc in (0, 1):
            for line in out.splitlines():
                if ":" not in line:
                    continue
                fpath, match = line.split(":", 1)
                fpath = fpath.removeprefix("./")
                if fpath not in prod_set:
                    continue
                token = match.strip()
                if token.startswith("@"):
                    _record("@" + token[1:], fpath)
                elif token.startswith("["):
                    if Path(fpath).suffix.lower() not in BRACKET_ATTR_EXTS:
                        continue
                    ident = token[1:].rstrip("([]")
                    _record(f"[{ident}]", fpath)
    else:
        for rel in prod_files:
            p = repo / rel
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            allow_bracket = p.suffix.lower() in BRACKET_ATTR_EXTS
            for line in text.splitlines():
                m1 = AT_PATTERN.match(line)
                if m1:
                    _record("@" + m1.group(1), rel)
                elif allow_bracket:
                    m2 = BRACKET_ATTR_PATTERN.match(line)
                    if m2:
                        _record(f"[{m2.group(1)}]", rel)

    all_top = [
        {"marker": k, "count": v, "modules": len(marker_modules[k])}
        for k, v in counts.most_common(top_n)
    ]
    architectural = [
        {
            "marker": k,
            "count": v,
            "modules_spanned": len(marker_modules[k]),
            "sample": marker_samples[k],
        }
        for k, v in counts.most_common(top_n * 4)
        if k.strip("@[]") not in STD_NOISE_MARKERS
    ][:top_n]

    cross_cutting_markers = [
        m for m in architectural if m["modules_spanned"] >= 2 and m["count"] >= 5
    ][:20]

    return {
        "top_architectural_markers": architectural,
        "cross_cutting_markers": cross_cutting_markers,
        "top_all_markers": all_top[:20],
    }


def discover_cross_cutting_mechanisms(
    repo: Path,
    prod_files: list[str],
    module_roots: set[str],
) -> list[dict[str, Any]]:
    """Detect candidate cross-cutting technical mechanisms (docs/mechanisms/<name>.md)."""
    buckets: dict[str, list[str]] = defaultdict(list)
    for rel in prod_files:
        stem = Path(rel).stem
        for mech, pat in MECHANISM_PATTERNS.items():
            if pat.search(stem):
                buckets[mech].append(rel)

    results: list[dict[str, Any]] = []
    for mech, files in buckets.items():
        mods = Counter(resolve_module(f, module_roots) for f in files)
        if len(files) < 3:
            continue
        total_bytes = 0
        for f in files:
            p = repo / f
            if p.exists():
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
        results.append({
            "mechanism": mech,
            "files": len(files),
            "est_tokens": total_bytes // 4,
            "modules_spanned": len(mods),
            "suggested_doc": f"docs/mechanisms/{mech}.md",
            "top_modules": [{"module": m, "files": c} for m, c in mods.most_common(4)],
            "samples": sorted(files)[:4],
        })
    results.sort(key=lambda x: (x["modules_spanned"], x["files"]), reverse=True)
    return results


def discover_shared_libs_and_build_hooks(
    repo: Path,
    all_files: list[str],
    prod_files: list[str],
    module_roots: set[str],
) -> dict[str, Any]:
    """Surface monorepo shared library packages and repo-level build/hook/release scripts."""
    mod_files: dict[str, list[str]] = defaultdict(list)
    for f in prod_files:
        mod = resolve_module(f, module_roots)
        mod_files[mod].append(f)

    shared_libs: list[dict[str, Any]] = []
    for mod, files in sorted(mod_files.items()):
        if not mod or mod == "<root>" or len(files) < 2:
            continue
        if not SHARED_LIB_RE.search(mod):
            continue
        subpkgs: Counter[str] = Counter()
        total_bytes = 0
        prefix = mod.rstrip("/") + "/"
        for f in files:
            p = repo / f
            if p.exists():
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
            rel_in_mod = f[len(prefix):] if f.startswith(prefix) else f
            parts = rel_in_mod.split("/")
            if len(parts) >= 2:
                subpkgs[parts[0]] += 1
        shared_libs.append({
            "module": mod,
            "files": len(files),
            "est_tokens": total_bytes // 4,
            "top_subpackages": [k for k, _ in subpkgs.most_common(12)],
        })
    shared_libs.sort(key=lambda x: (-x["est_tokens"], -x["files"]))

    build_hooks: list[str] = []
    for f in sorted(all_files):
        p = Path(f)
        if f in BUILD_HOOK_EXACT or p.name in ("build.mk",):
            build_hooks.append(f)
        elif f.startswith((".githooks/", ".husky/", ".github/workflows/")):
            build_hooks.append(f)
        elif f.startswith("scripts/") and p.suffix.lower() in (".py", ".sh", ".bash", ".js", ".ts") and "/test" not in f.lower():
            build_hooks.append(f)

    return {
        "shared_libraries": shared_libs[:12],
        "build_and_hooks": build_hooks[:20],
    }


def resolve_mechanism_files(repo: Path, mechanism_name: str) -> tuple[list[str], int, list[str]]:
    """Resolve a mechanism name (built-in pattern or custom stem) to matching prod files."""
    key = mechanism_name.strip().lower()
    all_files = list_repo_files(repo)
    module_roots = detect_module_roots(all_files)
    prod_files = [f for f in all_files if classify_file(f) == "prod_source"]

    pat = MECHANISM_PATTERNS.get(key)
    if pat:
        matched = sorted(f for f in prod_files if pat.search(Path(f).stem))
    else:
        matched = sorted(f for f in prod_files if key in f.lower())

    mods = {resolve_module(f, module_roots) for f in matched}
    return matched, len(mods), sorted(MECHANISM_PATTERNS.keys())


def query_cbm_signals(repo: Path) -> dict[str, Any]:
    proj = cbm_project_name(repo)
    queries = {
        "top_decorators": (
            "MATCH (t)-[:DECORATES]->(d) "
            "WHERE NOT t.file_path CONTAINS '/test/' AND NOT t.file_path CONTAINS 'Test.' "
            "RETURN d.name AS decorator, count(t) AS cnt ORDER BY cnt DESC LIMIT 30"
        ),
        "top_base_types": (
            "MATCH (c)-[:INHERITS]->(p) "
            "WHERE NOT c.file_path CONTAINS '/test/' "
            "RETURN p.name AS parent, count(c) AS cnt ORDER BY cnt DESC LIMIT 25"
        ),
        "status_enums": (
            "MATCH (e:Enum) "
            "WHERE NOT e.file_path CONTAINS '/test/' "
            "AND (e.name CONTAINS 'Status' OR e.name CONTAINS 'State' OR e.name CONTAINS 'Stage' OR e.name CONTAINS 'Phase') "
            "RETURN e.name AS name, e.file_path AS file LIMIT 40"
        ),
        "top_exceptions": (
            "MATCH (f)-[:THROWS]->(ex) "
            "WHERE NOT f.file_path CONTAINS '/test/' "
            "RETURN ex.name AS exception, count(f) AS cnt ORDER BY cnt DESC LIMIT 25"
        ),
    }
    results: dict[str, Any] = {}
    for key, cypher in queries.items():
        res = cbm_cli("query_graph", {"project": proj, "query": cypher}, cwd=repo, timeout=25)
        if not res.get("available"):
            return {
                "cbm_available": False,
                "fallback_queries": queries,
            }
        results[key] = res.get("data") if res.get("ok") else {"error": res.get("error")}
    return {"cbm_available": True, "signals": results}


def run_inventory(repo: Path, top_n: int = 35) -> dict[str, Any]:
    all_files = list_repo_files(repo)
    module_roots = detect_module_roots(all_files)
    class_counts: Counter[str] = Counter()
    ext_counts: Counter[str] = Counter()
    prod_files: list[str] = []
    bucket_counts: Counter[str] = Counter()

    for rel in all_files:
        cls = classify_file(rel)
        class_counts[cls] += 1
        ext = Path(rel).suffix.lower() or "<none>"
        ext_counts[ext] += 1
        if cls == "prod_source":
            prod_files.append(rel)
            bucket_counts[structural_bucket(rel)] += 1

    markers = discover_markers(repo, prod_files, module_roots, top_n=top_n)
    mechanisms = discover_cross_cutting_mechanisms(repo, prod_files, module_roots)
    shared_and_hooks = discover_shared_libs_and_build_hooks(repo, all_files, prod_files, module_roots)
    cbm = query_cbm_signals(repo)

    return {
        "repo": str(repo.resolve()),
        "detected_module_count": len(module_roots),
        "file_counts": {
            "total": len(all_files),
            "by_class": dict(class_counts),
            "top_extensions": [{"ext": k, "count": v} for k, v in ext_counts.most_common(12)],
        },
        "structural_coverage": {
            "prod_source_files": len(prod_files),
            "bucket_count": len(bucket_counts),
            "coverage_pct": 100.0 if prod_files else 0.0,
            "top_buckets": [
                {"bucket": k, "files": v} for k, v in bucket_counts.most_common(top_n)
            ],
        },
        "marker_discovery": markers,
        "cross_cutting_mechanisms": mechanisms,
        "shared_libraries": shared_and_hooks["shared_libraries"],
        "build_and_hooks": shared_and_hooks["build_and_hooks"],
        "cbm_graph": cbm,
    }
