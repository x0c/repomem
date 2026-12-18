"""Compact, Agent-friendly output renderer (~80% fewer tokens than indented JSON, zero signal loss)."""

from __future__ import annotations

from typing import Any


def format_preflight(d: dict[str, Any]) -> str:
    lines = [
        f"# preflight: {d['repo']} (HEAD={d.get('git_head')})",
        f"- cbm_project: `{d['cbm_project']}` | cbm_available={d['cbm_available']} | cbm_indexed={d['cbm_indexed']}",
        f"- build_root: {', '.join(d['build_skeleton']['root_build_files']) or '(none)'}",
        f"- top_submodules ({len(d['build_skeleton']['top_level_submodules'])}): {', '.join(d['build_skeleton']['top_level_submodules'][:20])}",
        f"- cbmignore: exists={d['cbmignore_exists']} rules={d['cbmignore_rule_count']} | large_non_source(>{d['large_files_over_mb']}MB)={d['large_non_source_count']} | uncovered={d.get('uncovered_large_count', len(d['uncovered_large_files']))}",
    ]
    if not d["cbm_indexed"]:
        lines.append(f"- index_cmd: `{d['recommended_index_cmd']}`")
    if d["uncovered_large_files"]:
        lines.append("## uncovered_large_files (top 10)")
        for f in d["uncovered_large_files"][:10]:
            lines.append(f"  - {f['size_mb']}MB  {f['path']}")
    return "\n".join(lines)


def format_inventory(d: dict[str, Any]) -> str:
    fc = d["file_counts"]
    exts = ", ".join(f"{x['ext']}:{x['count']}" for x in fc["top_extensions"][:8])
    lines = [
        f"# inventory: {d['repo']}",
        f"- files: total={fc['total']} prod={fc['by_class'].get('prod_source', 0)} test={fc['by_class'].get('test_source', 0)} config={fc['by_class'].get('config', 0)} doc={fc['by_class'].get('doc', 0)}",
        f"- detected_modules: {d.get('detected_module_count', 0)} | top_exts: {exts}",
    ]
    cc_markers = d["marker_discovery"].get("cross_cutting_markers", [])
    top_markers = d["marker_discovery"].get("top_architectural_markers", [])
    if cc_markers:
        lines.append("## cross_cutting_markers (marker:count/modules)")
        lines.append("  " + ", ".join(f"{m['marker']}:{m['count']}/{m['modules_spanned']}m" for m in cc_markers[:18]))
    elif top_markers:
        lines.append("## top_architectural_markers")
        lines.append("  " + ", ".join(f"{m['marker']}:{m['count']}/{m['modules_spanned']}m" for m in top_markers[:15]))
    else:
        lines.append("## markers: none (annotation-less language -> use ast-grep / CBM for entrypoints)")

    mechs = d.get("cross_cutting_mechanisms", [])
    if mechs:
        lines.append("## cross_cutting_mechanisms (docs/mechanisms/ candidates)")
        for g in mechs[:12]:
            mods = ", ".join(f"{m['module']}({m['files']})" for m in g["top_modules"][:3])
            tok_k = round(g.get("est_tokens", 0) / 1000, 1)
            lines.append(f"  - {g['mechanism']:22s} files={g['files']:3d} tok={tok_k:5.1f}k mods={g['modules_spanned']:2d} -> `{g['suggested_doc']}` | {mods}")

    shared_libs = d.get("shared_libraries", [])
    if shared_libs:
        lines.append("## shared_libraries (monorepo cross-cutting packages)")
        for s in shared_libs[:10]:
            tok_k = round(s.get("est_tokens", 0) / 1000, 1)
            subs = ", ".join(s.get("top_subpackages", [])[:10])
            sub_str = f" | subpkgs: {subs}" if subs else ""
            lines.append(f"  - {s['module']:28s} files={s['files']:3d} tok={tok_k:5.1f}k{sub_str}")

    hooks = d.get("build_and_hooks", [])
    if hooks:
        lines.append("## build_and_hooks (release/CI/pre-push discipline)")
        lines.append("  " + ", ".join(hooks[:18]))

    cbm = d.get("cbm_graph", {})
    lines.append(f"## cbm_graph: available={cbm.get('cbm_available', False)}")
    if cbm.get("cbm_available") and "signals" in cbm:
        for k, v in cbm["signals"].items():
            lines.append(f"  - {k}: {_format_cbm_signal(v)}")
    return "\n".join(lines)


def _format_cbm_signal(val: Any) -> str:
    """Format CBM graph query results concisely without raw Python dict repr noise."""
    if isinstance(val, dict):
        if "error" in val:
            return f"error: {str(val['error'])[:120]}"
        rows = val.get("rows") or val.get("results") or val.get("data")
        if isinstance(rows, list):
            val = rows
        else:
            return ", ".join(f"{k}={v}" for k, v in list(val.items())[:8])[:200]
    if isinstance(val, list):
        if not val:
            return "(none)"
        items: list[str] = []
        for row in val[:10]:
            if isinstance(row, dict):
                vals = [str(x) for x in row.values() if x is not None]
                items.append(":".join(vals[:2]) if len(vals) >= 2 else (vals[0] if vals else ""))
            elif isinstance(row, (list, tuple)):
                items.append(":".join(str(x) for x in row[:2]))
            else:
                items.append(str(row))
        suffix = f" (+{len(val) - 10} more)" if len(val) > 10 else ""
        return ", ".join(i for i in items if i) + suffix
    return str(val)[:200]


def format_domains(d: dict[str, Any]) -> str:
    c = d["coverage"]
    lines = [
        f"# domains: {d['repo']} (window={d['window_months']}m, commits={d['commits_analyzed']})",
        f"- coverage: prod={c['total_prod_files']} modules={c['detected_physical_modules']} logical_cov={c['logical_coverage_pct']}% (assigned={c['assigned_to_logical_domain']}, shared_infra={c['shared_infra_detected']}, misc={c['unclassified_misc']})",
    ]
    groups = d.get("suggested_domain_groups", [])
    if groups:
        lines.append("## suggested_domain_groups (directional hints; not dispatch batches)")
        for i, g in enumerate(groups, 1):
            tok_k = round(g.get("est_tokens", 0) / 1000, 1)
            lines.append(
                f"  {i}. {g['group']:16s} files={g['files']:3d} tok={tok_k:5.1f}k max_mods={g['max_modules_spanned']:2d} | --domain {g['archaeology_arg']}"
            )

    promoted = d.get("promoted_cross_cutting_mechanisms", [])
    if promoted:
        lines.append("## promoted_cross_cutting_mechanisms (span >=50% modules -> docs/mechanisms/)")
        for x in promoted:
            tok_k = round(x.get("est_tokens", 0) / 1000, 1)
            lines.append(f"  - {x['domain']:16s} files={x['files']:3d} tok={tok_k:5.1f}k mods={x['modules_spanned']:2d} xmod={x['cross_module_commits_12m']:2d} -> `{x['suggested_doc']}`")

    lines.append("## top_logical_domains (raw stems)")
    for i, x in enumerate(d["top_logical_domains"][:20], 1):
        mods = ", ".join(f"{m['module']}({m['files']})" for m in x["module_breakdown"][:4])
        tok_k = round(x.get("est_tokens", 0) / 1000, 1)
        lines.append(f"  {i:2d}. {x['domain']:15s} files={x['files']:3d} tok={tok_k:5.1f}k mods={x['modules_spanned']:2d} xmod={x['cross_module_commits_12m']:2d} churn={x['total_file_churn_12m']:3d} | {mods}")

    affs = d.get("domain_cochange_affinities", [])
    if affs:
        lines.append("## domain_cochange_affinities (for synonym merge review)")
        lines.append("  " + "; ".join(f"{a['domain_a']}<->{a['domain_b']}({a['shared_commits']}/j={a['jaccard']})" for a in affs[:12]))

    misc = d.get("unclassified_by_module_top10", [])
    if misc:
        lines.append("## unclassified_misc_by_module: " + ", ".join(f"{m['module']}({m['files']})" for m in misc[:8]))
    return "\n".join(lines)


def format_scout(d: dict[str, Any]) -> str:
    """Compact 1-shot dossier combining preflight, inventory, domains, entrypoints, and top archaeology."""
    parts = [
        f"# scout: {d['repo']} (HEAD={d.get('git_head')})",
        format_preflight(d["preflight"]),
        format_inventory(d["inventory"]),
        format_domains(d["domains"]),
    ]
    work = d.get("work_units")
    if work:
        limits, coverage, units = work["limits"], work["coverage"], work["units"]
        plan = [
            f"## Scout work units ({len(units)} physical path batches; see scout --format json for full paths)",
            f"- max per batch: {limits['max_files']} paths / {limits['max_source_bytes']} source bytes",
            f"- production paths: {coverage['batched_paths']}/{coverage['classified_production_paths']} "
            f"({coverage['batched_pct']}%); oversized indivisible={coverage['oversized_indivisible_paths']}; "
            f"other omitted={coverage['other_omitted_paths']}",
        ]
        for u in units[:6]:
            examples = ", ".join(p[:180] for p in u["paths"][:2])
            plan.append(
                f"  - {u['scope'][:180]} #{u['batch']}: {len(u['paths'])} paths, "
                f"{u['source_bytes']} B | e.g. {examples}"
            )
        for f in work["oversized"][:3]:
            plan.append(f"  - oversized, unbatched: {f['path'][:180]} ({f['source_bytes']} B)")
        parts.insert(1, "\n".join(plan))
    eps = d.get("entrypoint_samples", [])
    if eps:
        parts.append("## entrypoint_and_solution_samples\n" + "\n".join(f"  - {e}" for e in eps))

    ra = d.get("repo_archaeology", {})
    arch_lines = [f"## repo_archaeology_highlights (window={ra.get('window_months', 6)}m)"]
    for x in ra.get("fix_heavy_files", [])[:6]:
        arch_lines.append(f"  - [fix {x['fix_commits']}/{x['total_commits']}] {x['file']}")
    for r in ra.get("revert_commits", [])[:5]:
        arch_lines.append(f"  - [revert] {r['sha']} {r['date']} {r['subject']}")
    for p in ra.get("hidden_cochange_pairs", [])[:5]:
        arch_lines.append(f"  - [co={p['co_commits']} conf={int(p['confidence']*100)}%] {p['file_a']} <-> {p['file_b']}")
    for w in ra.get("warning_comments_sample", [])[:8]:
        arch_lines.append(f"  - [warn] `{w['pointer']}` {w['text'][:120]}")
    parts.append("\n".join(arch_lines))
    output = "\n\n".join(parts)
    limit = 25 * 1024 - 2  # Leave room for the CLI's trailing newline.
    if len(output.encode("utf-8")) <= limit:
        return output
    suffix = "\n- Compact output capped; scout --format json has the full legacy data and work units."
    remaining = limit - len(suffix.encode("utf-8"))
    lines = []
    for line in output.splitlines(keepends=True):
        size = len(line.encode("utf-8"))
        if size > remaining:
            break
        lines.append(line)
        remaining -= size
    return "".join(lines).rstrip() + suffix


def format_trace(d: dict[str, Any]) -> str:
    lines = [f"# trace: {d['symbol']}"]
    lines.append(f"- matched_files: {', '.join(d['matched_files'][:5]) or '(none)'}")
    lines.append(f"- paired_tests: {', '.join(d['paired_tests'][:5]) or '(none)'}")
    lines.append(f"- evidence_status: {d.get('evidence_status', 'unknown')}")
    for hit in d.get("source_evidence", [])[:3]:
        lines.append(f"  {hit['file']}:{hit['line_start']} [{hit['kind']}] {hit['text']}")
    for step in d.get("next_steps", []):
        lines.append(f"- next: {step}")
    st = d.get("static_collaborators")
    if st and "error" not in st:
        lines.append(f"- collaborators_and_sinks ({len(st['collaborators_and_sinks'])}): {', '.join(st['collaborators_and_sinks'][:25])}")
        if st.get("domain_constants"):
            lines.append(f"- domain_constants: {', '.join(st['domain_constants'][:20])}")
    cbm = d.get("cbm_trace", {})
    lines.append(f"- cbm_available: {cbm.get('cbm_available', False)}")
    if cbm.get("cbm_available"):
        lines.append(f"  filtered_calls: {str(cbm.get('filtered_calls'))[:400]}")
        lines.append(f"  usage_sinks: {str(cbm.get('usage_sinks'))[:400]}")
    return "\n".join(lines)


def format_archaeology(d: dict[str, Any]) -> str:
    lines = [f"# archaeology: scope={d['scope_path']} (window={d['window_months']}m)"]
    if d.get("error"):
        lines.append(f"- ERROR: {d['error']}")
        return "\n".join(lines)
    if d.get("domain_file_count"):
        lines.append(f"- matched_files: {d['domain_file_count']} across {d.get('domain_modules_spanned', 0)} modules (compact top-N; --format json for full)")

    fh = d.get("fix_heavy_files", [])
    if fh:
        lines.append(f"## fix_heavy_files (minefields: fix_ratio >= 60%, n={len(fh)})")
        for x in fh[:8]:
            lines.append(f"  - [fix {x['fix_commits']}/{x['total_commits']} ({int(x['fix_ratio']*100)}%)] {x['file']}")

    revs = d.get("revert_commits", [])
    if revs:
        lines.append(f"## revert_commits (rejected approaches, n={len(revs)})")
        for r in revs[:6]:
            lines.append(f"  - {r['sha']} {r['date']} (f={r['files_changed']}) {r['subject']}")

    pairs = d.get("hidden_cochange_pairs", [])
    if pairs:
        lines.append(f"## hidden_cochange_pairs (cross-dir prod/config co-change, denoised, n={len(pairs)})")
        for p in pairs[:8]:
            lines.append(f"  - [co={p['co_commits']} conf={int(p['confidence']*100)}%] {p['file_a']} <-> {p['file_b']}")

    lines.append(f"## warning_comment_invariants ({len(d['warning_comment_invariants'])})")
    for w in d["warning_comment_invariants"][:15]:
        lines.append(f"  - `{w['pointer']}` {w['text'][:140]}")

    lines.append(f"## hotspots (top {len(d['hotspots_top25'])})")
    for h in d["hotspots_top25"][:10]:
        lines.append(f"  - [{h['commits']:2d}] {h['file']}")

    lines.append(f"## fix_and_risk_commits ({len(d['fix_and_risk_commits'])})")
    for c in d["fix_and_risk_commits"][:10]:
        lines.append(f"  - {c['sha']} {c['date']} {c['subject']}")

    if d.get("hotspot_paired_tests"):
        lines.append("## hotspot_paired_tests")
        for sym, tests in list(d["hotspot_paired_tests"].items())[:6]:
            lines.append(f"  - {sym}: {', '.join(tests[:2])}")

    smap = d.get("structural_map")
    if smap:
        lines.append("## structural_map (full-domain census, top 8/role)")
        for role, items in smap.items():
            more = f" (+{len(items)-8} more)" if len(items) > 8 else ""
            lines.append(f"  - {role}: {', '.join(items[:8])}{more}")
    return "\n".join(lines)


def format_manifest(d: dict[str, Any]) -> str:
    if d.get("error"):
        return f"# manifest: ERROR - {d['error']}"
    action = "WRITTEN" if d.get("written") else "DRY-RUN"
    lines = [
        f"# manifest: {action} {d['manifest']} (HEAD={d['base_commit'][:12]}, cards={d['cards_count']})"
    ]
    empty = d.get("empty_watched_cards", [])
    if empty:
        lines.append(f"  - note: {len(empty)} cards have no direct file:line pointers (e.g. L1 overviews): {', '.join(empty[:6])}")
    if d.get("unverified_cards"):
        lines.append(f"  - {len(d['unverified_cards'])} cards have no explicit anchor verification. Use repomem verify per card.")
    return "\n".join(lines)


def format_verify(d: dict[str, Any]) -> str:
    if not d["verified"]:
        return f"# verify: FAILED {d['card']} - {d['error']}"
    return f"# verify: VERIFIED {d['card']} (HEAD={d['git_head'][:12]}, anchors={d['anchors_checked']})"


def format_drift(d: dict[str, Any]) -> str:
    if d.get("error"):
        return f"# drift: ERROR - {d['error']}"
    lines = [
        f"# drift: HEAD={d['git_head']} base={d['base_commit']} | fresh={d['fresh_count']} stale={d['stale_count']} unverified={d.get('unverified_count', 0)} / {d['total_cards']}"
    ]
    for s in d["stale_cards"]:
        lines.append(f"  - STALE `{s['doc']}` (changed={s.get('changed_count', 0)}, reason={s.get('reason', 'diff')}): {', '.join(s.get('changed_files', [])[:5])}")
    for card in d.get("unverified_cards", []):
        lines.append(f"  - UNVERIFIED `{card['doc']}` ({card['reason']})")
    if d.get("passed") and d["total_cards"]:
        lines.append("  - All registered cards are fresh.")
    return "\n".join(lines)


def format_lint(d: dict[str, Any]) -> str:
    status = "PASSED" if d["passed"] else "FAILED"
    fixed_str = f" fixed={d['fixed_count']}" if d.get("fixed_count") else ""
    lines = [
        f"# lint: {status} (docs={d['docs_checked']} errors={d['error_count']} warnings={d['warning_count']}{fixed_str})"
    ]
    for doc in d["docs"]:
        mark = "OK" if doc["ok"] else "OVER"
        lines.append(f"  - [{mark}] {doc['tier']} {doc['doc']} ({doc['lines']}/{doc['limit']} lines)")
    for item in d.get("fixed_items", [])[:15]:
        lines.append(f"  - FIXED {item['doc']}: {item['from']} -> {item['to']}")
    for e in d["errors"]:
        lines.append(f"  - ERROR [{e['rule']}] {e['doc']}: {e['message']}")
    for w in d["warnings"]:
        lines.append(f"  - WARN  [{w['rule']}] {w['doc']}: {w['message']}")
    return "\n".join(lines)


FORMATTERS = {
    "scout": format_scout,
    "preflight": format_preflight,
    "inventory": format_inventory,
    "domains": format_domains,
    "trace": format_trace,
    "archaeology": format_archaeology,
    "manifest": format_manifest,
    "verify": format_verify,
    "drift": format_drift,
    "lint": format_lint,
}
