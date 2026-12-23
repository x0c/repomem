# Parallel Worker Brief & Acceptance Contract

Use this brief only when `repomem-xray` delegates disjoint domains or mechanisms to parallel workers permitted by the active environment. This file defines behavior and handoff boundaries only; runtime and model policies belong to the host environment.

## Core Principles

1. **No re-exploration**: The main agent already ran `repomem scout` (inventory, domain groups, `work_units`, entrypoint samples, repo-wide archaeology). Workers must not re-scan the whole repo from scratch—start from the pre-filtered paths and signals in the brief, doing **confirming reads** and **targeted incremental discovery** only.
2. **Input determines depth**: A vague prompt ("analyze the config domain") yields slow, bloated prose. Pass concrete file paths, hotspot signals, `Includes`/`Excludes` boundaries, and canonical terms so the worker can verify and write immediately.
3. **Constraints determine consistency**: Parallel workers diverge unless every brief carries the exact same output paths, pointer/line budgets, evidence-tag rules, and write boundaries.
4. **Investigate and write in one pass**: Workers must write their assigned L1/L2 cards directly to disk and return a compact receipt. Never dispatch read-only analysis workers that return long reports for the main agent to rewrite serially.
5. **Coarse ownership & zero scratch clutter**: Assign each worker an entire domain (all its L1+L2 cards) or a bundle of 2–3 related mechanisms—never 1 worker per single card (cap at **2–4 total workers** for `26–80` prod files, **4–6** for larger repos). Pass briefs inline; never leave external scratch folders (`*-work/`) behind.

## Required Brief Structure

Include every section below in each worker's brief (write `none` if a section has no items):

```markdown
### 1. Assignment & Target Paths
- Role: repomem-xray domain/mechanism writer for "<domain or mechanism>"
- Write ONLY these files:
  - `docs/domains/<domain>/overview.md` (L1, <= 120 lines, <= 12 pointers)
  - `docs/domains/<domain>/flows.md` (L2, <= 250 lines, target 12-22 pointers, hard cap 35)
  - `docs/domains/<domain>/invariants.md` (L2, <= 250 lines, target 12-22 pointers, hard cap 35)
  (or `docs/mechanisms/<name>.md`, L2, <= 250 lines, target 12-22 pointers, hard cap 35)
- Hard write boundary: NEVER edit root `AGENTS.md`, `docs/.repomem-manifest.json`, `.repomem-notes/`, or any file outside your assigned paths.

### 2. Scope Boundary
- Business/technical scope: <one-sentence definition>
- Includes: <owned responsibilities>
- Excludes: <neighboring responsibilities owned by other domains/workers>

### 3. Pre-Filtered Source Inventory & Signals (from `scout`)
- Assigned files / `work_units`:
  - `<path/to/file>` — <role / LOC>
- Oversized files (>1,000 LOC; run `repomem outline --file <path>` first, never read linearly):
  - `<path/to/giant_file>`
- Known archaeology hotspots / reverts / co-changes:
  - `<path/to/file>` — <fix count or historical signal>

### 4. Canonical Terms & Known Cross-Boundary Interfaces
- Canonical terms: `<term> (= <code/table aliases>)`
- Cross-boundary dependencies to verify: `<Domain A> -> <this domain> via <interface/event>`

### 5. Writing & Quality Contract
- Capture ONLY non-obvious knowledge (boundaries, call chains, concurrency/idempotency/auth red lines, historical traps, *why*). Never paraphrase CRUD, directory trees, or field lists.
- Keep each bullet to **1–2 crisp sentences (<= 2 lines, ~180 chars)**—one invariant or trap per bullet; split multi-clause rules into separate bullets instead of dense 4-line paragraphs.
- Tag verified current-HEAD constraints `[FACT]` with full repo-relative `path/to/file:line` (1 core pointer per invariant, max 2; no bare filenames or `.../` abbreviations) on both `invariants.md` and `docs/mechanisms/*.md`. Tag unverified deductions `[INFERRED]`.
- Record genuine unresolved gaps or trivial/low-risk omitted files in `Known Blind Spots` instead of padding prose.
- Use `repomem archaeology`, `repomem trace`, `repomem outline`, `rg`, and `git` as needed for scoped verification.

### 6. Compact Receipt Format (Return Only This)
- Written paths (with line count & pointer count per file)
- Top 3-5 invariants discovered
- Cross-boundary dependencies / shared mechanism candidates
- Open blind spots or excluded files needing another owner
```

## Main-Agent Acceptance & Fallback

Inspect each worker's written cards as soon as the worker returns—do not wait for the whole wave blindly:

| Check | If Failed |
| :--- | :--- |
| Assigned cards actually written to disk (not returned as chat prose) | Re-dispatch with explicit write-directly instruction or write from verified source |
| No unauthorized edits to `AGENTS.md` or other domains' files | Revert out-of-scope edits; main agent reconciles |
| Pointer count within budget (L1 <= 12, L2 <= 35) & no code paraphrasing | Trim/tighten before Phase 3 so `lint` passes cleanly |
| `invariants.md` and `docs/mechanisms/*.md` carry `[FACT]` / `[INFERRED]` + full repo-relative `path:line` | Verify against `HEAD` source and fix missing tags/paths |
| Canonical terms and cross-domain links align across shards | Main agent unifies during L0 `AGENTS.md` convergence |

**Delegation fallback**: If a worker fails to start or exhausts its output budget before writing its assigned cards, retry that shard once with a narrower scope (or reduced reasoning budget when host policy permits). Only fall back to direct serial execution in the main session after a retry fails, and report the actual execution honestly rather than claiming parallel completion.
