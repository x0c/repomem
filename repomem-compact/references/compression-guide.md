# Compression Playbook (Agent-First)

**Intended reader: an AI coding agent**, not a human brochure reader.

## Core Criterion

**Would deleting or shortening this sentence change the agent's action or judgment?** Check three sub-criteria:

1. **Routing:** Helps locate the right file/class/method/config? Keep (prefer structured).
2. **Decision:** Flips whether the agent chooses plan A vs plan B, or prevents a bug? Keep as an explicit rule/invariant.
3. **Verification:** Gives an executable command/check to confirm correctness? Keep verbatim.

Hits none of the three → safe to delete.

## Form Conversion (Compress Without Losing Signal)

| Original form | Compressed form | Why |
|---|---|---|
| Narrative call flow (≥ 3 lines) | `A.method() → B.method() → C.method()` | Direct routing |
| Prose explaining fields/branches | Compact Markdown table (`\| condition \| branch \| result \|`) | Faster scanning, fewer tokens |
| Paragraph explaining one config key | `` `config.key = value` // effect `` | Code-level precision |
| Repeated prose across multiple cards | Keep full detail in the single authoritative card; distill others to a stable conclusion | Single source of truth |

Conversion must be shorter and information-preserving; if it gets longer, keep the original.

## Safe to Delete vs. Must Keep

- **Safe to delete**: product-brochure filler ("This module is responsible for..."), polite transitions ("it is worth noting that"), empty placeholders ("TBD", "None yet"), restating headings, chronological diary logs of resolved migrations (belong in Git log).
- **Must keep**: exact identifiers (`file:line`, class/method/table/field/config keys), concrete numbers/thresholds, boundary conditions, exceptions, safety invariants, causal "why" sentences whose removal would make a future agent delete a necessary workaround, and executable verification commands.

## Five Mandatory Drift & Anti-Over-Compression Checks

Before finalizing any compaction, inspect your diff against the pre-edit text:

1. **Non-inferable anchors preserved (not symbol dumps)**: `PaymentService.CompleteOrder()` must not degrade into "payment completion logic", and never slash-abbreviate full env vars, constants, or file paths (e.g., `FOO_A / B` or `dir/a.sh / b.sh`). Verify env/const, numeric threshold, and path anchors with `repomem lint --check-loss`, while keeping cards free of low-value symbol mirrors (e.g., exhaustive `Test*` inventories already covered by a single runnable test command).
2. **Numbers & thresholds intact**: `timeout 30s` or `batch size 100` must not degrade into "may time out" or "batched".
3. **Causal chains intact**: `because A, must B` must not lose `because A` (otherwise a future agent removes `B`).
4. **Verification commands runnable**: real CLI/SQL/test commands must not degrade into "test the endpoint".
5. **Anti-over-compression guard audit**: verify deleted clauses did not silently trim:
   - **Anti-rationalization / anti-exemption guards** (e.g., "urgent hotfixes are not exempt from X"),
   - **Anti-scope-creep boundaries** (e.g., "do not refactor unrelated modules during this step"),
   - **Cross-rule carve-outs** (explicit exceptions where rule B overrides rule A),
   - **Lifecycle / concurrency safety guards** (e.g., "never ack before persistence", "check Paid before Expired").

If any of the five degraded, restore the exact information from the source code or pre-edit text—never keep compressing summaries of summaries.
