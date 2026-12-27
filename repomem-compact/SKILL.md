---
name: repomem-compact
description: Audit, split, deduplicate, and compress bloated or drifting repository memory docs while preserving every adopted invariant, exception, and routing anchor. Use when repo memory cards exceed line limits, duplicate rules accumulate across domains, retired features pollute active docs, or after major refactors. Do not use for 0-to-1 repository onboarding (use repomem-xray) or capturing a single session's new findings (use repomem-sync).
---

# repomem-compact

Perform lossless subtraction, splitting, and archiving on bloated, duplicated, or drifting repository memory cards while guaranteeing that no behavior-shaping invariant, boundary, or exception is erased.

> Compression criteria, form-conversion patterns, and the five anti-drift / anti-over-compression checks: [references/compression-guide.md](./references/compression-guide.md).

## 1. Diagnose Deterministically First

Prefer `repomem` on `PATH` (or sibling `bin/repomem`; if unavailable, fall back to `wc -l`, `rg`, and `git diff`, and note that installing the `repomem` CLI from `x0c/repomem` enables automated `lint`/`drift` gates):

- Run `repomem lint [repo]` to pinpoint oversized cards (`capacity_limit`), dead pointers (`dead_pointer_*`), broken links (`broken_link`), orphan docs (`unregistered_manifest_doc`), and naming/hygiene violations.
- Run `repomem drift [repo]` to identify long-unverified `stale_cards`.
- Check `git rev-parse --is-inside-work-tree` before editing standalone or shared doc trees—without Git, `--check-loss` has no baseline and mistakes have no rollback net; warn the user or snapshot first.
- Check doc-coupled tests/scripts before editing: run `rg -n "docs/|AGENTS\\.md" tests/ scripts/` to catch tests that assert version strings, forbid legacy versions, or parse embedded recipes; record them to re-run in Step 3.
- If the user asked for a read-only audit, report the findings and split/dedup plan and stop without modifying files.

## 2. Card-Level Structural Subtraction (Read [compression-guide.md](./references/compression-guide.md) First)

Apply in priority order. Every deletion or rewrite must pass the test: **"Would removing this change an agent's routing, decision, or verification action?"** Optimize for **eliminating bloat, duplication, and drift—not minimizing line count**; once a card is comfortably under cap and clean, stop trimming.

1. **Lossless splitting of oversized cards**: When a card approaches or exceeds its cap (L0/L1 <= 120, L2 <= 250), first convert form (prose paragraphs -> `A -> B -> C` call chains, decision tables, or single-line annotated configs). If still over cap, extract cross-domain constraints into `docs/mechanisms/<name>.md` (removing moved prose from the parent card to leave a 1-line routing pointer, and tagging `[FACT]`/`[INFERRED]` claims so `missing_evidence_tags` lint stays clean) or archive retired features/historical migrations out of active cards—rewrite shifted relative links (`../`) in moved sections, and when sinking recipes from L0/L1 to L2, keep 1-line "never use X / X fails because Y" trap guards inline so agents do not hit the trap before opening L2.
2. **Single source of truth for volatile facts**: When the same threshold, red line, or boundary appears in multiple cards, keep full detail in the one authoritative card and replace copies with a stable summary or one-line pointer.
3. **Fix defects on sight**: Immediately verify and repair wrong paths, deleted symbols, broken links (write external `~/...` standard paths as inline code rather than relative Markdown links), or duplicate numbering against current `HEAD` source; mark unresolved business contradictions `[INFERRED]` / needs confirmation and report to the user—never guess.
4. **Anti-over-compression audit (mandatory)**:
   - Run `repomem lint [repo] --fix --check-loss` to deterministically catch dropped env/const names, numeric thresholds, and source-path anchors across edited and split cards.
   - Then perform a **reverse-diff deleted-hunk audit** (`git diff` `-` lines) from a first-time agent's perspective: automated identifier checks cannot catch prose-only **detour-prevention knowledge**. Restore any trimmed ruled-out dead ends, disproved test shortcuts, post-rename/legacy compatibility IDs, explicit feature absences, toolchain/OS workarounds, symptom-to-root-cause shortcuts, cross-boundary contracts, causal chains (`because A, must B`), or the four prose-disguised guardrails (**anti-rationalization / anti-waiver clauses**, **anti-scope-creep boundaries**, **cross-rule exceptions**, and **lifecycle/concurrency safety guards**). Collapsing exhaustive `Test*` lists covered by one runnable command or trivial helper enumerations is fine when it improves signal density.

## 3. Deterministic Gates & Stopping Criteria

1. Run `repomem manifest [repo]` and `repomem lint [repo] --fix --check-loss` (resolve every `dropped_identifier` warning by restoring the symbol or verifying it was intentionally retired). Recheck affected source so every `file:line` pointer lands on the exact symbol line, then run `repomem verify [repo] --card docs/card.md --anchor src/file.ts:42=Symbol` only for reviewed cards, repeating the anchor flag for all pointers. Use `repomem drift [repo]` to report any remaining stale or unverified cards, and re-run any doc-coupled tests discovered in Step 1.
2. Stop as soon as any stopping criterion is met—do not endlessly polish or aggressively shrink healthy cards: cards are under cap with high agent-usable density (further cuts would force agents back to raw source or strip detour prevention), structured tables/commands exceed 80%, or all gates pass with no remaining substantive defects.

Close with a concise summary: before/after line counts per card, split/dedup destinations, repaired defects, and any unresolved contradictions requiring user judgment.
