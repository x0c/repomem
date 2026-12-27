# Compression Playbook (Agent-First)

**Intended reader: an AI coding agent**, not a human brochure reader.

## Core Criterion

**Would deleting or shortening this sentence change the agent's action or judgment?** Check three sub-criteria:

1. **Routing:** Helps locate the right file/class/method/config? Keep (prefer structured).
2. **Decision:** Flips whether the agent chooses plan A vs plan B, or prevents a bug or wasted detour? Keep as an explicit rule/invariant.
3. **Verification:** Gives an executable command/check or invalidates a false shortcut? Keep verbatim.

Hits none of the three → safe to delete. **Goal is removing bloat/duplication/drift, not minimizing line count**: once a card is well under its cap and clean, stop trimming rather than compressing away context.

## Form Conversion (Compress Without Losing Signal)

| Original form | Compressed form | Why |
|---|---|---|
| Narrative call flow (≥ 3 lines) | `A.method() → B.method() → C.method()` | Direct routing |
| Prose explaining fields/branches | Compact Markdown table (`\| condition \| branch \| result \|`) | Faster scanning, fewer tokens |
| Paragraph explaining one config key | `` `config.key = value` // effect `` | Code-level precision |
| Repeated prose across multiple cards | Keep full detail in the single authoritative card; distill others to a stable conclusion | Single source of truth |

Conversion must be shorter and information-preserving; if it gets longer, keep the original.

## Safe to Delete vs. Must Keep

- **Safe to delete**: product-brochure filler ("This module is responsible for..."), polite transitions ("it is worth noting that"), empty placeholders ("TBD", "None yet"), manual TOCs restating headings, obsolete symbols/diagrams contradicted by `HEAD`, and chronological diary logs of resolved one-off releases/migrations (keep the durable rule, drop the one-off UUID/checksum diary).
- **Must keep**:
  - Exact identifiers (`file:line`, class/method/table/field/config keys), concrete numbers/thresholds, boundary conditions, exceptions, safety invariants, causal "why" sentences, and executable verification commands.
  - **Four detour-prevention categories** commonly mistaken for "prose filler":
    1. **Post-rename / legacy compatibility invariants**: external IDs that intentionally retain an older name after rebranding (bundle IDs, signing/keychain accounts, config keys, legacy update feeds).
    2. **Disproved test / verification shortcuts**: approaches proven not to work or to mask release-only failures (e.g., launch flags that do not actually switch appearance, debug builds omitting hardened runtime).
    3. **Explicit absences & reference boundaries**: stating what does not exist (e.g., no global hotkey, no logging framework—inspect `stderr`) and cross-repo reference boundaries ("reuse API pattern only, do not copy domain behavior").
    4. **OS / toolchain version floors & temporary workarounds**: minimum OS version fallbacks and compiler/packaging flags kept to avoid toolchain bugs, together with their removal condition.

## Five Mandatory Drift & Anti-Over-Compression Checks

Before finalizing any compaction, run `repomem lint [repo] --fix --check-loss` **and** inspect all deleted hunks (`git diff` `-` lines) against the pre-edit text:

1. **Non-inferable anchors preserved (not symbol dumps)**: `PaymentService.CompleteOrder()` must not degrade into "payment completion logic", and never slash-abbreviate full env vars, constants, config keys, or file paths (e.g., `FOO_A / B`, `app.window.origin.x / y / size`, or `dir/a.sh / b.sh`). Verify env/const, numeric threshold, and path anchors with `repomem lint --check-loss`, while keeping cards free of low-value symbol mirrors (e.g., exhaustive `Test*` inventories already covered by a single runnable test command).
2. **Numbers & thresholds intact**: `timeout 30s` or `batch size 100` must not degrade into "may time out" or "batched".
3. **Causal chains intact**: `because A, must B` must not lose `because A` (otherwise a future agent removes `B`).
4. **Verification commands runnable**: real CLI/SQL/test commands must not degrade into "test the endpoint".
5. **Anti-over-compression guard & deleted-hunk audit**: review every deleted prose block as a first-time agent to verify you did not silently trim detour-prevention items above or the four prose-disguised guardrails:
   - **Anti-rationalization / anti-exemption guards** (e.g., "urgent hotfixes are not exempt from X", "do not extrapolate dark mode from light screenshots"),
   - **Anti-scope-creep boundaries** (e.g., "do not refactor unrelated modules during this step"),
   - **Cross-rule carve-outs** (explicit exceptions where rule B overrides rule A),
   - **Lifecycle / concurrency safety guards** (e.g., "never ack before persistence", "check Paid before Expired").

If any of the five degraded, restore the exact information from the source code or pre-edit text—never keep compressing summaries of summaries.
