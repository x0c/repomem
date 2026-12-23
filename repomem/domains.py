"""domains (v0.3.1): Manifest-based cross-module logical domains + topology cross-cutting mechanism promotion."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .common import (
    TECH_LAYER_SEGMENTS,
    classify_file,
    detect_module_roots,
    git_since_arg,
    list_repo_files,
    resolve_module,
    run_cmd,
)

# Language-agnostic technical, CRUD, and boilerplate tokens stripped when extracting business domain stems
GENERIC_STEM_TOKENS = TECH_LAYER_SEGMENTS | {
    "abstract", "default", "standard", "generic", "simple", "global", "local", "native", "custom",
    "auto", "manual", "async", "sync", "batch", "bulk", "single", "multi", "dynamic", "static",
    "add", "create", "insert", "save", "update", "modify", "edit", "change", "set", "put", "patch",
    "delete", "remove", "clear", "reset", "get", "fetch", "load", "read", "list", "page", "paged",
    "search", "find", "select", "count", "check", "validate", "verify", "assert", "ensure", "guard",
    "process", "execute", "exec", "run", "do", "handle", "dispatch", "publish", "emit", "send", "push",
    "pull", "consume", "produce", "import", "export", "parse", "format", "convert", "transform", "map",
    "build", "resolve", "calc", "calculate", "compute", "evaluate", "eval", "apply", "init", "start", "stop",
    "open", "close", "enable", "disable", "lock", "unlock", "freeze", "unfreeze", "retry", "refresh",
    "info", "detail", "details", "data", "item", "items", "record", "records", "log", "logs", "history",
    "summary", "report", "stat", "stats", "metric", "metrics", "status", "state", "type", "types",
    "mode", "level", "kind", "flag", "code", "codes", "name", "names", "key", "keys", "id", "ids",
    "result", "results", "output", "input", "context", "ctx", "meta", "metadata", "spec", "schema",
    "option", "options", "setting", "settings", "prop", "props", "properties", "field", "fields",
    "table", "column", "row", "index", "view", "tree", "node", "edge", "graph",
    "cmp", "task", "job", "worker", "scheduler", "runner", "executor", "consumer", "producer",
    "publisher", "subscriber", "trigger", "hook", "callback", "proxy", "wrapper", "delegate",
    "cache", "cached", "redis", "mysql", "sql", "db", "jdbc", "mybatis", "mongo", "es", "mq", "kafka", "rabbit",
    "http", "https", "rest", "feign", "retrofit", "grpc", "rpc", "json", "xml", "csv", "excel", "file",
    "css", "html", "style", "styles", "theme", "icon", "icons", "asset", "assets", "tsdown", "vite", "webpack",
    "host", "contract", "appconfig", "assembly", "assemblyinfo", "program", "startup", "bootstrap",
    "plugin", "mall", "biz", "sys", "system", "ext", "extension", "external", "openapi", "open",
    "cms", "admin", "manage", "management", "ops", "op", "operator", "user", "tenant", "project",
    "business", "mapping", "objmapping", "advice", "interface", "definition", "property", "invariant",
    "root", "cli", "main", "version", "messages", "message", "flags", "args", "usage",
    "v1", "v2", "v3", "new", "old", "all", "one", "by", "for", "with", "from", "to", "in", "on", "of", "and", "or",
}

CAMEL_SPLIT_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+")


def tokenize_identifier(text: str) -> list[str]:
    """Split CamelCase, snake_case, and kebab-case into lowercase tokens."""
    tokens: list[str] = []
    for part in re.split(r"[^A-Za-z0-9]+", text):
        if not part:
            continue
        for tok in CAMEL_SPLIT_RE.findall(part):
            low = tok.lower()
            if len(low) >= 3 and not low.isdigit():
                tokens.append(low)
    return tokens


def extract_candidate_stems(rel_path: str) -> tuple[list[str], list[str]]:
    """Return (filename_business_tokens, dir_business_tokens) for a production source file."""
    p = Path(rel_path)
    fn_tokens = [t for t in tokenize_identifier(p.stem) if t not in GENERIC_STEM_TOKENS]

    parts = list(p.parts[:-1])
    dir_tokens: list[str] = []
    for seg in reversed(parts):
        for t in tokenize_identifier(seg):
            if t not in GENERIC_STEM_TOKENS and t not in {"com", "org", "net", "io"}:
                dir_tokens.append(t)

    return fn_tokens, dir_tokens


def parse_file_level_git_history(
    repo: Path,
    months: int = 12,
    max_files_per_commit: int = 20,
) -> tuple[Counter[str], list[list[str]], int]:
    """Return (per_file_commits, list_of_commit_prod_file_lists, total_commits_analyzed)."""
    since_arg = git_since_arg(repo, months)
    rc, out, _ = run_cmd(
        [
            "git", "log",
            *([since_arg] if since_arg else []),
            "--no-merges",
            "--name-only",
            "--pretty=format:===COMMIT===",
        ],
        cwd=repo,
        timeout=30,
    )
    if rc != 0:
        return Counter(), [], 0

    file_commits: Counter[str] = Counter()
    commit_file_sets: list[list[str]] = []
    commits_analyzed = 0

    for block in out.split("===COMMIT==="):
        files = [line.strip() for line in block.splitlines() if line.strip()]
        prod = sorted({f for f in files if classify_file(f) == "prod_source"})
        if not prod or len(prod) > max_files_per_commit:
            continue
        commits_analyzed += 1
        for f in prod:
            file_commits[f] += 1
        if len(prod) >= 2:
            commit_file_sets.append(prod)

    return file_commits, commit_file_sets, commits_analyzed


def assign_stem_domains(prod_files: list[str]) -> tuple[dict[str, str], list[str]]:
    """Assign initial logical domain stem per production file (filename stem first, then nearest dir stem)."""
    total_prod = len(prod_files)
    file_tokens_map: dict[str, tuple[list[str], list[str]]] = {}
    token_df: Counter[str] = Counter()
    for f in prod_files:
        fn_toks, dir_toks = extract_candidate_stems(f)
        file_tokens_map[f] = (fn_toks, dir_toks)
        for t in set(fn_toks + dir_toks):
            token_df[t] += 1

    min_df = max(5, int(total_prod * 0.002))
    max_df = int(total_prod * 0.35)
    valid_stems = {t for t, df in token_df.items() if min_df <= df <= max_df}

    file_domain: dict[str, str] = {}
    unassigned: list[str] = []
    for f in prod_files:
        fn_toks, dir_toks = file_tokens_map[f]
        chosen = next((t for t in fn_toks if t in valid_stems), None)
        if not chosen:
            chosen = next((t for t in dir_toks if t in valid_stems), None)
        if chosen:
            file_domain[f] = chosen
        else:
            unassigned.append(f)
    return file_domain, unassigned


def resolve_domain_files(repo: Path, domain_spec: str) -> tuple[list[str], int, list[str]]:
    """Resolve one or more comma-separated domain stems to matching prod files, module count, and top stems."""
    targets = {d.strip().lower() for d in domain_spec.split(",") if d.strip()}
    all_files = list_repo_files(repo)
    module_roots = detect_module_roots(all_files)
    prod_files = [f for f in all_files if classify_file(f) == "prod_source"]
    file_domain, _ = assign_stem_domains(prod_files)

    matched = sorted(f for f, d in file_domain.items() if d in targets)
    mods = {resolve_module(f, module_roots) for f in matched}
    top_stems = [d for d, _ in Counter(file_domain.values()).most_common(12)]
    return matched, len(mods), top_stems


def run_domains(repo: Path, months: int = 12, min_cochange: int = 3) -> dict[str, Any]:
    all_files = list_repo_files(repo)
    module_roots = detect_module_roots(all_files)
    prod_files = [f for f in all_files if classify_file(f) == "prod_source"]
    total_prod = len(prod_files)

    # Pass 1 & 2: compute global token frequencies & assign initial logical domain stem per file
    file_domain, unassigned = assign_stem_domains(prod_files)

    # Pass 3: file-level Git co-change analysis with shared-infra guard
    file_commits, commit_file_sets, commits_analyzed = parse_file_level_git_history(repo, months=months)

    unassigned_votes: dict[str, Counter[str]] = defaultdict(Counter)
    domain_pair_cochanges: Counter[tuple[str, str]] = Counter()
    domain_commits: Counter[str] = Counter()
    domain_cross_module_commits: Counter[str] = Counter()

    for cfiles in commit_file_sets:
        present_domains = {file_domain[f] for f in cfiles if f in file_domain}
        for f in cfiles:
            if f not in file_domain:
                for d in present_domains:
                    unassigned_votes[f][d] += 1

    git_attached_count = 0
    shared_infra_files: list[str] = []
    still_unassigned: list[str] = []
    for f in unassigned:
        votes = unassigned_votes.get(f)
        if votes:
            total_votes = sum(votes.values())
            top_dom, top_cnt = votes.most_common(1)[0]
            if len(votes) >= 3 and (top_cnt / total_votes) < 0.55:
                shared_infra_files.append(f)
                continue
            if top_cnt >= 2 and (top_cnt / total_votes) >= 0.55:
                file_domain[f] = top_dom
                git_attached_count += 1
                continue
        still_unassigned.append(f)

    # Recompute cross-domain co-change and cross-module commit counts after attachment
    for cfiles in commit_file_sets:
        dom_to_mods: dict[str, set[str]] = defaultdict(set)
        for f in cfiles:
            d = file_domain.get(f)
            if d:
                dom_to_mods[d].add(resolve_module(f, module_roots))
        doms = sorted(dom_to_mods.keys())
        for d in doms:
            domain_commits[d] += 1
            if len(dom_to_mods[d]) >= 2:
                domain_cross_module_commits[d] += 1
        for i in range(len(doms)):
            for j in range(i + 1, len(doms)):
                domain_pair_cochanges[(doms[i], doms[j])] += 1

    # Aggregate logical domains with cross-module breakdown
    dom_files: dict[str, list[str]] = defaultdict(list)
    for f, d in file_domain.items():
        dom_files[d].append(f)

    logical_domains: list[dict[str, Any]] = []
    for d, files in dom_files.items():
        mod_counter: Counter[str] = Counter(resolve_module(f, module_roots) for f in files)
        mod_samples: dict[str, str] = {}
        total_bytes = 0
        for f in sorted(files):
            m = resolve_module(f, module_roots)
            if m not in mod_samples:
                mod_samples[m] = f
            p = repo / f
            if p.exists():
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
        total_file_churn = sum(file_commits.get(f, 0) for f in files)
        logical_domains.append({
            "domain": d,
            "files": len(files),
            "est_tokens": total_bytes // 4,
            "modules_spanned": len(mod_counter),
            "cross_module": len(mod_counter) >= 2,
            "git_commits_12m": domain_commits.get(d, 0),
            "cross_module_commits_12m": domain_cross_module_commits.get(d, 0),
            "total_file_churn_12m": total_file_churn,
            "status": "active" if total_file_churn > 0 else "stable_zero_churn",
            "module_breakdown": [
                {"module": m, "files": c, "sample": mod_samples[m]}
                for m, c in mod_counter.most_common(6)
            ],
        })

    logical_domains.sort(key=lambda x: (x["files"], x["modules_spanned"]), reverse=True)

    # Topology-based custom cross-cutting mechanism discovery (language-agnostic):
    # A stem spanning >=50% of all physical modules (with >=5 modules) is a cross-cutting mechanism (e.g. envguard, telemetry),
    # not a single vertical business domain.
    mod_count = len(module_roots)
    promoted_mechanisms: list[dict[str, Any]] = []
    vertical_domains: list[dict[str, Any]] = []
    for item in logical_domains:
        if mod_count >= 6 and item["modules_spanned"] >= max(5, int(mod_count * 0.5)):
            item["suggested_doc"] = f"docs/mechanisms/{item['domain']}.md"
            promoted_mechanisms.append(item)
        else:
            vertical_domains.append(item)

    affinities: list[dict[str, Any]] = []
    for (d1, d2), cnt in domain_pair_cochanges.most_common(40):
        if cnt < min_cochange:
            continue
        union = domain_commits[d1] + domain_commits[d2] - cnt
        jacc = round(cnt / union, 3) if union > 0 else 0.0
        if jacc >= 0.12 or cnt >= 15:
            affinities.append({
                "domain_a": d1,
                "domain_b": d2,
                "shared_commits": cnt,
                "jaccard": jacc,
            })

    suggested_groups = suggest_domain_groups(vertical_domains[:20], affinities)

    phys_counts = Counter(resolve_module(f, module_roots) for f in prod_files)
    unassigned_by_mod = Counter(resolve_module(f, module_roots) for f in still_unassigned)

    return {
        "repo": str(repo.resolve()),
        "algorithm": "v0.4.0 manifest-based cross-module logical domains + co-change group clustering",
        "window_months": months,
        "commits_analyzed": commits_analyzed,
        "coverage": {
            "total_prod_files": total_prod,
            "detected_physical_modules": len(module_roots),
            "assigned_to_logical_domain": len(file_domain),
            "assigned_via_git_cochange": git_attached_count,
            "shared_infra_detected": len(shared_infra_files),
            "unclassified_misc": len(still_unassigned),
            "logical_coverage_pct": round(100.0 * (len(file_domain) + len(shared_infra_files)) / total_prod, 1) if total_prod else 0.0,
            "physical_denominator_pct": 100.0 if total_prod else 0.0,
            "logical_domain_count": len(vertical_domains),
            "promoted_mechanism_count": len(promoted_mechanisms),
            "cross_module_domain_count": sum(1 for d in vertical_domains if d["cross_module"]),
        },
        "promoted_cross_cutting_mechanisms": promoted_mechanisms[:15],
        "suggested_domain_groups": suggested_groups,
        "top_logical_domains": vertical_domains[:25],
        "shared_infra_samples": sorted(shared_infra_files)[:15],
        "domain_cochange_affinities": affinities[:20],
        "unclassified_by_module_top10": [
            {"module": m, "files": c} for m, c in unassigned_by_mod.most_common(10)
        ],
        "physical_modules_denominator_top15": [
            {"module": m, "files": c} for m, c in phys_counts.most_common(15)
        ],
    }


def suggest_domain_groups(
    vertical_domains: list[dict[str, Any]],
    affinities: list[dict[str, Any]],
    min_jaccard: float = 0.15,
    max_groups: int = 8,
) -> list[dict[str, Any]]:
    """Deterministically cluster tightly coupled stems into suggested subagent workgroups via union-find."""
    by_name = {d["domain"]: d for d in vertical_domains}
    parent = {name: name for name in by_name}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if by_name[ra]["est_tokens"] >= by_name[rb]["est_tokens"]:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for aff in affinities:
        a, b = aff["domain_a"], aff["domain_b"]
        if a in by_name and b in by_name and (aff["jaccard"] >= min_jaccard or aff["shared_commits"] >= 15):
            union(a, b)

    comp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for name, item in by_name.items():
        comp[find(name)].append(item)

    groups: list[dict[str, Any]] = []
    for _root, members in comp.items():
        members.sort(key=lambda x: (-x["est_tokens"], -x["files"]))
        stems = [m["domain"] for m in members]
        groups.append({
            "group": stems[0],
            "stems": stems,
            "files": sum(m["files"] for m in members),
            "est_tokens": sum(m["est_tokens"] for m in members),
            "max_modules_spanned": max(m["modules_spanned"] for m in members),
            "archaeology_arg": ",".join(stems),
        })
    groups.sort(key=lambda g: (-g["est_tokens"], -g["files"]))
    return groups[:max_groups]
