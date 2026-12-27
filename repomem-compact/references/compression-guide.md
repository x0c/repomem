# Compression Playbook (Agent-First)

**Intended reader: an unfamiliar AI coding agent**, not a human brochure reader.

## Core Rubric

Ask of every clause: **"Would deleting or shortening this change an unfamiliar agent's action or judgment?"**

1. **Routing**: Locates the right file, symbol, or config → keep (prefer structured form).
2. **Decision**: Flips plan A vs. B, prevents a regression, or averts a wasted detour → keep as an explicit invariant.
3. **Verification**: Gives an executable check or invalidates a false shortcut → keep verbatim.

Hits none of the three → safe to delete. **Optimize for eliminating bloat, duplication, and drift—not minimizing line count**: stop trimming once a card is cleanly under cap.

## Form Conversion (Denser Without Losing Signal)

| Original form | Compressed form | Why |
|---|---|---|
| Narrative call flow (≥ 3 lines) | `A.method() → B.method() → C.method()` | Direct routing |
| Prose explaining fields/branches | Compact Markdown table (`\| condition \| branch \| result \|`) | Faster scanning, fewer tokens |
| Paragraph explaining one config key | `` `config.key = value` // effect `` | Code-level precision |
| Repeated prose across cards | Full detail in one owning card; stable conclusion or 1-line pointer elsewhere | Single source of truth |

Keep the original if conversion is not both shorter and lossless.

## Safe to Delete

Brochure filler, polite transitions, empty placeholders, manual TOCs restating headings, symbols/diagrams contradicted by `HEAD`, low-value code mirrors (trivial CRUD lists or exhaustive `Test*` inventories already covered by one runnable command), and chronological diary shells of resolved releases/migrations—**after** scanning them and promoting any durable regression invariant buried inside.

## Four Preservation Classes (Must Keep)

Compaction must preserve non-derivable knowledge that reading a single source file or running naive search cannot reveal:

1. **Negative & Causal Knowledge**: Ruled-out dead ends, disproved test/verification shortcuts, explicit absences of a capability/tool, temporary OS/toolchain workarounds with their removal condition, and `because A, must B` rationale (dropping `A` invites future agents to delete `B`).
2. **Hidden Contracts & Sequencing**: Cross-file or cross-repo invariants, intentional post-rename legacy compatibility IDs, mandatory execution or migration ordering, complete multi-phase state definitions (never leave dangling later-phase references), and external/sandbox noise attributions that must not leak into defaults.
3. **Prose-Disguised Guardrails**: Clauses that look like commentary but govern agent discipline—anti-rationalization / anti-exemption rules, anti-scope-creep boundaries, cross-rule carve-outs (where rule B overrides rule A), lifecycle/concurrency ordering guards, and 1-line L0/L1 inline trap warnings for recipes sunk to L2.
4. **Non-Inferable Anchors & Runnable Checks**: Exact literal env vars, constants, config keys, `HEAD`-valid paths, and CLI invocations with distinct semantics (never collapse them with `/`, `|`, or `{}`), numeric thresholds with units, and verbatim executable verification commands.

## Two-Layer Audit Before Closing

1. **Mechanical (`repomem lint [repo] --fix --check-loss`)**: Catches dropped Class 4 anchors across edited and split cards. Verify each warning against `HEAD` before restoring so dead paths are never resurrected.
2. **Semantic (`git diff` `-` lines across L0 and L2)**: Read every deleted hunk as a first-time agent to verify Classes 1–3 survived intact.

If any class degraded, restore exact facts from source or pre-edit text—never keep compressing summaries of summaries.
