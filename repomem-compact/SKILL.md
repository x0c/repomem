---
name: repomem-compact
description: Audit, split, deduplicate, and compress bloated or drifting repository memory docs while preserving non-derivable invariants, exceptions, and routing anchors. Use when memory cards exceed line caps, duplicate rules accumulate across domains, retired features pollute active docs, or after major refactors. Do not use for 0-to-1 onboarding (use repomem-xray) or capturing a single session's findings (use repomem-sync).
---

# repomem-compact

Optimize repository memory cards for **signal density to an unfamiliar next-session agent**—eliminating bloat, duplication, and drift without minimizing line count for its own sake. Because source code is searchable, cards earn their space by preserving **non-derivable knowledge** that prevents detours, regressions, and wrong assumptions.

> Decision rubric, form-conversion patterns, and the four preservation classes: [references/compression-guide.md](./references/compression-guide.md).

## 1. Diagnose & Bound Risk

Prefer `repomem` on `PATH` (or sibling `bin/repomem`; if unavailable, fall back to `wc -l`, `rg`, and `git diff`, noting `x0c/repomem` enables automated gates):

- **Defects & drift**: Run `repomem lint [repo]` and `repomem drift [repo]` to locate capacity violations, dead pointers, broken links, orphan docs, and stale cards.
- **Rollback baseline**: Check `git rev-parse --is-inside-work-tree` before editing; without Git, `--check-loss` has no baseline and edits lack a rollback net—warn or snapshot first.
- **External couplings**: Scan doc-coupled tests/scripts (`rg -n "docs/|AGENTS\.md" tests/ scripts/`) to re-run at close-out, and grep inbound section anchors (`<card>.md#`) before splitting any card.
- For a read-only audit, report findings and the split/dedup plan without modifying files.

## 2. Lossless Structural Subtraction

Read [references/compression-guide.md](./references/compression-guide.md) first. Judge every cut by one test: **"Would removing or shortening this change an unfamiliar agent's routing, decision, or verification?"** Stop trimming once a card is cleanly under cap.

1. **Reshape before splitting**: When approaching caps (L0/L1 `<= 120`, L2 `<= 250`), convert verbose prose into denser structure (call chains, decision tables, annotated keys) only when shorter and lossless.
2. **Split & archive cleanly**: Move cross-domain mechanisms to `docs/mechanisms/<name>.md` (leave a 1-line parent pointer, preserve inbound anchors, tag `[FACT]`/`[INFERRED]`, fix shifted relative links). Before archiving or trimming chronological history, promote any durable regression invariant buried inside. When sinking a recipe from L0/L1 to L2, keep a 1-line inline trap warning at the entry layer.
3. **Deduplicate to one authority**: Keep volatile thresholds, red lines, and boundaries in one owning card; replace copies with a stable conclusion or 1-line pointer.
4. **Repair against `HEAD`**: Fix stale paths, deleted symbols, broken links (write external non-repo paths as inline code), and numbering against current `HEAD`. Never resurrect dead paths; mark unresolved contradictions `[INFERRED]` for the user.
5. **Two-layer anti-over-compression audit (mandatory)**:
   - **Mechanical**: Run `repomem lint [repo] --fix --check-loss` to catch dropped anchors across edited and split cards; restore or confirm intentional retirement against `HEAD`.
   - **Semantic**: Inspect `git diff` deleted hunks (`-` lines) across L0 (`AGENTS.md`) and L2 cards as a first-time agent to verify all four preservation classes in [compression-guide.md](./references/compression-guide.md) survived intact.

## 3. Deterministic Gates & Stopping Criteria

1. Run `repomem manifest [repo]` and `repomem lint [repo] --fix --check-loss`. Confirm touched `file:line` pointers land on exact symbol lines, then certify only reviewed cards via `repomem verify [repo] --card <path> --anchor <file:line=Symbol>` (or `--batch-file -`). Run `repomem drift [repo]` to report remaining stale/unverified cards, and re-run doc-coupled tests from Step 1.
2. Stop once cards are under cap with high agent-usable density, structured tables/commands dominate (>80%), or all gates pass cleanly—do not shrink healthy cards further.

Close with a concise summary: before/after line counts, split/archive destinations, repaired defects, and unresolved contradictions.
