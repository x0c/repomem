"""archaeology: structural census + git intelligence (fix-heavy/revert/co-change) + hotspots + risk commits + warning comments + paired tests."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .common import classify_file, git_since_arg, list_repo_files, read_text_auto, run_cmd, same_language_family, which_tool
from .domains import resolve_domain_files
from .inventory import resolve_mechanism_files

FIX_COMMIT_RE = re.compile(
    r"(fix|revert|bug|hotfix|race|deadlock|concurrent|lock|idempoten|retry|rollback|oom|leak|"
    r"修复|回滚|并发|竞态|死锁|幂等|防重|乱序|越权|兜底|止损)",
    re.IGNORECASE,
)

# True revert/rollback commits (avoid business-domain words like '撤销发放')
REVERT_COMMIT_RE = re.compile(
    r"(\brevert\b|\brollback\b|restore:\s*revert|回滚)",
    re.IGNORECASE,
)

COCHANGE_IGNORE_EXTS = {
    ".md", ".txt", ".csv", ".lock", ".sum", ".jmx", ".jtl",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".zip", ".gz",
}

# High-signal invariant/warning markers (excluding noisy bare nouns like '幂等' or bare '回滚' that flood Javadocs)
WARNING_COMMENT_PATTERN = (
    r"(FIXME|HACK|WORKAROUND|DO NOT|MUST NOT|CAUTION|WARNING|IMPORTANT:|INVARIANT|"
    r"不要|禁止|严禁|切勿|注意：|坑|竞态|死锁|不能删除|兜底|强制回滚|禁止回滚|回滚失败|事务回滚|防回滚|防死锁|防重入|防复活|fail-fast)"
)
WARNING_COMMENT_RE = re.compile(WARNING_COMMENT_PATTERN, re.IGNORECASE)

# Universal, language-agnostic architectural role patterns for domain/mechanism structural census
ROLE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("enums_states", re.compile(r"(enum|status|state|errorcode|errcode|constant|stage|phase)", re.IGNORECASE)),
    ("external_boundaries", re.compile(r"(provider|adapter|agent|gateway|tactic|tac|strategy|connector|client|proxy|callback|notify)", re.IGNORECASE)),
    ("entrypoints_api", re.compile(r"(controller|endpoint|router|api|cmd|cli|listener|consumer|job|task|schedule)", re.IGNORECASE)),
    ("persistence_sinks", re.compile(r"(repository|repo|mapper|dao|store)", re.IGNORECASE)),
    ("services_handlers", re.compile(r"(service|handler|manager|usecase|engine|builder|facade|component|cmp|aspect|interceptor|guard|filter|validator|calculator|resolver|publisher)", re.IGNORECASE)),
    ("entities_models", re.compile(r"(entity|model|record|detail|bill|account|setting|config|rule|transaction|transfer|merge|schema|table|pojo)", re.IGNORECASE)),
]


def build_structural_census(files: list[str]) -> dict[str, list[str]]:
    """Group all domain/mechanism files into universal architectural roles to eliminate hotspot recency bias."""
    buckets: dict[str, list[str]] = defaultdict(list)
    seen_stems: dict[str, set[str]] = defaultdict(set)
    for rel in sorted(files):
        p = Path(rel)
        stem = p.stem
        if re.search(r"(Request|Response|Req|Resp|DTO|Dto|VO|Vo|Param|Query|Cmd|Convert|Converter)$", stem):
            continue
        low_path = rel.lower()
        assigned = False
        for role, pat in ROLE_PATTERNS:
            if pat.search(stem) or (role == "entities_models" and "/entity/" in low_path) or (role == "enums_states" and "/enums/" in low_path):
                if stem not in seen_stems[role]:
                    seen_stems[role].add(stem)
                    buckets[role].append(stem)
                assigned = True
                break
        if not assigned and stem not in seen_stems["other_core"]:
            seen_stems["other_core"].add(stem)
            buckets["other_core"].append(stem)

    return {k: v[:25] for k, v in buckets.items() if v}


def git_hotspots(
    repo: Path,
    months: int = 6,
    scope_path: str | None = None,
    allowed_files: set[str] | None = None,
    top_n: int = 25,
) -> list[dict[str, Any]]:
    since_arg = git_since_arg(repo, months)
    cmd = ["git", "log"] + ([since_arg] if since_arg else []) + ["--no-merges", "--name-only", "--pretty=format:"]
    if scope_path:
        cmd.extend(["--", scope_path])
    rc, out, _ = run_cmd(cmd, cwd=repo, timeout=25)
    if rc != 0:
        return []
    counts: Counter[str] = Counter()
    for line in out.splitlines():
        f = line.strip()
        if not f:
            continue
        if allowed_files is not None:
            if f in allowed_files:
                counts[f] += 1
        elif classify_file(f) == "prod_source":
            counts[f] += 1
    return [{"file": f, "commits": c} for f, c in counts.most_common(top_n)]


def git_fix_archaeology(
    repo: Path,
    months: int = 6,
    scope_path: str | None = None,
    allowed_files: set[str] | None = None,
    limit: int = 35,
) -> list[dict[str, Any]]:
    since_arg = git_since_arg(repo, months)
    since_opts = [since_arg] if since_arg else []
    if allowed_files is not None:
        cmd = [
            "git", "log",
            *since_opts,
            "--no-merges",
            "--name-only",
            "--date=short",
            "--pretty=format:===COMMIT===%h\t%ad\t%s",
        ]
        rc, out, _ = run_cmd(cmd, cwd=repo, timeout=30)
        if rc != 0:
            return []
        hits: list[dict[str, Any]] = []
        for block in out.split("===COMMIT==="):
            lines = [l.strip() for l in block.splitlines() if l.strip()]
            if len(lines) < 2:
                continue
            header = lines[0].split("\t", 2)
            if len(header) != 3:
                continue
            sha, date, subj = header
            if not FIX_COMMIT_RE.search(subj):
                continue
            if any(f in allowed_files for f in lines[1:]):
                hits.append({"sha": sha, "date": date, "subject": subj[:120]})
                if len(hits) >= limit:
                    break
        return hits

    cmd = [
        "git", "log",
        *since_opts,
        "--no-merges",
        "--date=short",
        "--pretty=format:%h\t%ad\t%s",
    ]
    if scope_path:
        cmd.extend(["--", scope_path])
    rc, out, _ = run_cmd(cmd, cwd=repo, timeout=25)
    if rc != 0:
        return []
    hits = []
    for line in out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        sha, date, subj = parts
        if FIX_COMMIT_RE.search(subj):
            hits.append({"sha": sha, "date": date, "subject": subj[:120]})
            if len(hits) >= limit:
                break
    return hits


def git_change_intelligence(
    repo: Path,
    months: int = 6,
    scope_path: str | None = None,
    allowed_files: set[str] | None = None,
    max_files_per_commit: int = 25,
    max_commits: int = 600,
) -> dict[str, Any]:
    """Mine denoised fix-heavy files, true revert commits, and hidden cross-dir co-change pairs."""
    since_arg = git_since_arg(repo, months)
    cmd = [
        "git", "log",
        f"-n{max_commits}",
        *([since_arg] if since_arg else []),
        "--no-merges",
        "--name-only",
        "--date=short",
        "--pretty=format:===COMMIT===%h\t%ad\t%s",
    ]
    if scope_path and allowed_files is None:
        cmd.extend(["--", scope_path])
    rc, out, _ = run_cmd(cmd, cwd=repo, timeout=30)
    if rc != 0:
        return {"fix_heavy_files": [], "revert_commits": [], "hidden_cochange_pairs": []}

    file_total: Counter[str] = Counter()
    file_fix: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    reverts: list[dict[str, Any]] = []

    def _is_signal_file(f: str) -> bool:
        if "/dist/" in f or f.startswith("dist/"):
            return False
        ext = Path(f).suffix.lower()
        if ext in COCHANGE_IGNORE_EXTS:
            return False
        cls = classify_file(f)
        return cls in ("prod_source", "config") or f.startswith("scripts/")

    for block in out.split("===COMMIT==="):
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if len(lines) < 2:
            continue
        header = lines[0].split("\t", 2)
        if len(header) != 3:
            continue
        sha, date, subj = header
        raw_files = sorted(set(lines[1:]))
        sig_files = [f for f in raw_files if _is_signal_file(f)]
        if not sig_files:
            continue

        in_scope_files = [f for f in sig_files if allowed_files is None or f in allowed_files]
        if not in_scope_files:
            continue

        if REVERT_COMMIT_RE.search(subj) and len(reverts) < 10:
            reverts.append({"sha": sha, "date": date, "subject": subj[:120], "files_changed": len(sig_files)})

        if len(sig_files) > max_files_per_commit:
            continue

        is_fix = bool(FIX_COMMIT_RE.search(subj))
        for f in sig_files:
            file_total[f] += 1
            if is_fix:
                file_fix[f] += 1

        for i in range(len(sig_files)):
            a = sig_files[i]
            da = a.rsplit("/", 1)[0] if "/" in a else ""
            for j in range(i + 1, len(sig_files)):
                b = sig_files[j]
                db = b.rsplit("/", 1)[0] if "/" in b else ""
                if da == db:
                    continue
                if allowed_files is not None and (a not in allowed_files and b not in allowed_files):
                    continue
                pair_counts[(a, b)] += 1

    fix_heavy: list[dict[str, Any]] = []
    for f, tot in file_total.items():
        if allowed_files is not None and f not in allowed_files:
            continue
        if tot >= 3 and (file_fix[f] / tot) >= 0.6:
            fix_heavy.append({
                "file": f,
                "fix_commits": file_fix[f],
                "total_commits": tot,
                "fix_ratio": round(file_fix[f] / tot, 2),
            })
    fix_heavy.sort(key=lambda x: (-x["fix_commits"], -x["fix_ratio"], x["file"]))

    min_co = 2 if allowed_files is not None else 3
    hidden_pairs: list[dict[str, Any]] = []
    for (a, b), cnt in pair_counts.items():
        if cnt < min_co:
            continue
        denom = min(file_total[a], file_total[b])
        if denom <= 0:
            continue
        conf = cnt / denom
        if conf >= 0.4:
            hidden_pairs.append({
                "file_a": a,
                "file_b": b,
                "co_commits": cnt,
                "confidence": round(conf, 2),
            })
    hidden_pairs.sort(key=lambda x: (-x["co_commits"], -x["confidence"], x["file_a"]))

    return {
        "fix_heavy_files": fix_heavy[:15],
        "revert_commits": reverts[:8],
        "hidden_cochange_pairs": hidden_pairs[:12],
    }


def scan_warning_comments(
    repo: Path,
    scope_path: str | None = None,
    allowed_files: set[str] | None = None,
    limit: int = 50,
    max_per_file: int = 2,
) -> list[dict[str, Any]]:
    """Scan production source files for explicit invariant/warning comments with GB18030 fallback and per-file dedup."""
    target = scope_path or "."
    rg_bin = which_tool("rg")
    hits: list[dict[str, Any]] = []
    per_file: Counter[str] = Counter()
    comment_tokens = ("//", "/*", "*", "#", "--", "///", '"""')

    # Use Python auto-decoding directly for scoped domain/mechanism scans (or when rg is missing) so GB18030/GBK comments are never lost.
    if allowed_files is not None or not rg_bin:
        scan_list = sorted(allowed_files) if allowed_files is not None else [
            f for f in list_repo_files(repo)
            if classify_file(f) == "prod_source" and (not scope_path or f.startswith(scope_path.rstrip("/") + "/") or f == scope_path)
        ]
        for fpath in scan_list:
            full = repo / fpath
            if not full.is_file():
                continue
            try:
                content = read_text_auto(full)
            except OSError:
                continue
            for idx, raw_line in enumerate(content.splitlines(), 1):
                stripped = raw_line.strip()
                if not any(tok in stripped for tok in comment_tokens):
                    continue
                if not WARNING_COMMENT_RE.search(stripped):
                    continue
                per_file[fpath] += 1
                hits.append({
                    "pointer": f"{fpath}:{idx}",
                    "text": stripped[:120],
                })
                if per_file[fpath] >= max_per_file or len(hits) >= limit:
                    break
            if len(hits) >= limit:
                break
        return hits

    rc, out, _ = run_cmd(
        [
            rg_bin,
            "--no-heading",
            "--with-filename",
            "--line-number",
            "-i",
            WARNING_COMMENT_PATTERN,
            target,
        ],
        cwd=repo,
        timeout=25,
    )
    if rc in (0, 1):
        decoded_cache: dict[str, list[str]] = {}
        for line in out.splitlines():
            parts = line.split(":", 2)
            if len(parts) != 3:
                continue
            fpath, lno, text = parts
            fpath = fpath.removeprefix("./")
            if classify_file(fpath) != "prod_source":
                continue
            if per_file[fpath] >= max_per_file:
                continue
            stripped = text.strip()
            if "\ufffd" in stripped and lno.isdigit():
                if fpath not in decoded_cache:
                    try:
                        decoded_cache[fpath] = read_text_auto(repo / fpath).splitlines()
                    except OSError:
                        decoded_cache[fpath] = []
                li = int(lno) - 1
                if 0 <= li < len(decoded_cache[fpath]):
                    stripped = decoded_cache[fpath][li].strip()
            if not any(tok in stripped for tok in comment_tokens):
                continue
            per_file[fpath] += 1
            hits.append({
                "pointer": f"{fpath}:{lno}",
                "text": stripped[:120],
            })
            if len(hits) >= limit:
                break
    return hits


def paired_tests_in_scope(repo: Path, hotspots: list[dict[str, Any]]) -> dict[str, list[str]]:
    all_tests = [f for f in list_repo_files(repo) if classify_file(f) == "test_source"]
    test_meta = [(f, Path(f).stem.lower(), Path(f).suffix) for f in all_tests]
    mapping: dict[str, list[str]] = {}
    for item in hotspots[:15]:
        src_path = Path(item["file"])
        stem = src_path.stem
        low = stem.lower()
        src_ext = src_path.suffix
        found = [f for f, tstem, text in test_meta if low in tstem and same_language_family(src_ext, text)]
        if found:
            mapping[stem] = sorted(found)[:5]
    return mapping


def run_archaeology(
    repo: Path,
    scope_path: str | None = None,
    domain: str | None = None,
    mechanism: str | None = None,
    months: int = 6,
) -> dict[str, Any]:
    if scope_path and not (repo / scope_path).exists():
        return {
            "repo": str(repo.resolve()),
            "scope_path": scope_path,
            "window_months": months,
            "error": f"scope_path does not exist inside repo: {scope_path}",
            "hotspots_top25": [],
            "fix_heavy_files": [],
            "revert_commits": [],
            "hidden_cochange_pairs": [],
            "fix_and_risk_commits": [],
            "warning_comment_invariants": [],
            "hotspot_paired_tests": {},
        }

    allowed_files: set[str] | None = None
    matched_list: list[str] = []
    spanned_mods = 0

    if mechanism:
        matched_list, spanned_mods, known_mechs = resolve_mechanism_files(repo, mechanism)
        if not matched_list:
            return {
                "repo": str(repo.resolve()),
                "scope_path": f"mechanism:{mechanism}",
                "window_months": months,
                "error": f"No files matched mechanism '{mechanism}'. Known: {', '.join(known_mechs)}",
                "hotspots_top25": [],
                "fix_heavy_files": [],
                "revert_commits": [],
                "hidden_cochange_pairs": [],
                "fix_and_risk_commits": [],
                "warning_comment_invariants": [],
                "hotspot_paired_tests": {},
            }
        allowed_files = set(matched_list)
    elif domain:
        matched_list, spanned_mods, top_stems = resolve_domain_files(repo, domain)
        if not matched_list:
            return {
                "repo": str(repo.resolve()),
                "scope_path": f"domain:{domain}",
                "window_months": months,
                "error": f"No files matched domain '{domain}'. Top stems: {', '.join(top_stems)}",
                "hotspots_top25": [],
                "fix_heavy_files": [],
                "revert_commits": [],
                "hidden_cochange_pairs": [],
                "fix_and_risk_commits": [],
                "warning_comment_invariants": [],
                "hotspot_paired_tests": {},
            }
        allowed_files = set(matched_list)

    hotspots = git_hotspots(repo, months=months, scope_path=scope_path, allowed_files=allowed_files)
    fixes = git_fix_archaeology(repo, months=months, scope_path=scope_path, allowed_files=allowed_files)
    warnings = scan_warning_comments(repo, scope_path=scope_path, allowed_files=allowed_files)
    tests = paired_tests_in_scope(repo, hotspots)
    git_intel = git_change_intelligence(repo, months=months, scope_path=scope_path, allowed_files=allowed_files)

    if mechanism:
        scope_label = f"mechanism:{mechanism}"
    elif domain:
        scope_label = f"domain:{domain}"
    else:
        scope_label = scope_path or "<entire-repo>"

    res: dict[str, Any] = {
        "repo": str(repo.resolve()),
        "scope_path": scope_label,
        "window_months": months,
        "hotspots_top25": hotspots,
        "fix_heavy_files": git_intel["fix_heavy_files"],
        "revert_commits": git_intel["revert_commits"],
        "hidden_cochange_pairs": git_intel["hidden_cochange_pairs"],
        "fix_and_risk_commits": fixes,
        "warning_comment_invariants": warnings,
        "hotspot_paired_tests": tests,
    }
    if allowed_files is not None:
        res["domain_file_count"] = len(allowed_files)
        res["domain_modules_spanned"] = spanned_mods
        res["structural_map"] = build_structural_census(matched_list)
    elif scope_path:
        prefix = scope_path.rstrip("/") + "/"
        scoped_prod = [
            f for f in list_repo_files(repo)
            if classify_file(f) == "prod_source" and (f == scope_path or f.startswith(prefix))
        ]
        if scoped_prod:
            res["structural_map"] = build_structural_census(scoped_prod)
    return res
