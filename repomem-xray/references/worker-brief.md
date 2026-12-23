# Parallel Worker Brief & Acceptance Contract

Use only when `repomem-xray` delegates disjoint domains or mechanisms to parallel workers permitted by the host environment. Defines behavior and handoff boundaries only; runtime and model policies belong to the host.

## Rules

1. **Confirm, don't re-explore**: Main agent already ran `repomem scout`. Workers start from the brief's pre-filtered paths and signals—never re-scan the whole repo.
2. **Write directly, return receipt only**: Workers write assigned L1/L2 cards to disk in one pass and return only the compact receipt below (no read-only prose reports for serial rewriting; no `.repomem-notes/` or `*-work/` clutter).
3. **Coarse ownership**: One worker owns a full domain (all its L1+L2 cards) or 2–3 related mechanisms (never 1 worker per card; cap at **2–4** workers for `26–80` prod files, **4–6** for larger repos).

## Required Brief Template

Include every section (write `none` if empty):

```markdown
### 1. Assignment & Target Paths
- Role: repomem-xray writer for "<domain or mechanism>"
- Write ONLY:
  - `docs/domains/<domain>/overview.md` (L1, <= 120 lines, <= 12 pointers)
  - `docs/domains/<domain>/flows.md` (L2, <= 250 lines, target 12-22 pointers, hard cap 35)
  - `docs/domains/<domain>/invariants.md` (L2, <= 250 lines, target 12-22 pointers, hard cap 35)
  (or `docs/mechanisms/<name>.md`, L2, <= 250 lines, target 12-22 pointers, hard cap 35)
- Hard boundary: NEVER edit root `AGENTS.md`, `docs/.repomem-manifest.json`, `.repomem-notes/`, or files outside assigned paths.

### 2. Scope Boundary
- Scope: <one-sentence definition>
- Includes: <owned responsibilities>
- Excludes: <neighboring responsibilities owned by other domains/workers>

### 3. Pre-Filtered Source Inventory & Signals (from `scout`)
- Assigned files / `work_units`: `<path/to/file>` — <role / LOC>
- Oversized (>1,000 LOC) or `external_boundaries` files (run `repomem outline --file <path>` first; read highest-branch methods): `<path/to/file>`
- Archaeology hotspots / reverts / co-changes: `<path/to/file>` — <signal>

### 4. Canonical Terms & Cross-Boundary Interfaces
- Canonical terms: `<term> (= <code/table aliases>)`
- Cross-boundary dependencies to verify: `<Domain A> -> <this domain> via <interface/event>`

### 5. Writing & Quality Contract
- Non-obvious knowledge only (boundaries, call chains, concurrency/idempotency/auth red lines, historical traps, *why*); never paraphrase CRUD or field lists.
- 1–2 crisp sentences per bullet (<= 2 lines, ~180 chars); 1 core `path/to/file:line` pointer per rule (max 2, full repo-relative path).
- Tag HEAD-verified rules `[FACT]` and unverified deductions `[INFERRED]` on both `invariants.md` and `docs/mechanisms/*.md`; list gaps under `Known Blind Spots`.
- Verify via `repomem archaeology`, `repomem trace`, `repomem outline`, `rg`, and `git`.

### 6. Compact Receipt (Return Only This)
- Written paths (line count & pointer count per file)
- Top 3–5 invariants discovered
- Cross-boundary dependencies / shared mechanism candidates
- Open blind spots or excluded files needing another owner
```

## Main-Agent Acceptance & Fallback

Accept each worker's cards as soon as it returns:

| Check | If Failed |
| :--- | :--- |
| Assigned cards written to disk (not chat prose) | Re-dispatch with write-directly instruction or write from verified source |
| Zero edits to `AGENTS.md` or other domains' files | Revert out-of-scope edits; main agent reconciles |
| Within line/pointer budgets (L1 `<= 12`, L2 `<= 35`), no CRUD paraphrasing | Trim before Phase 3 so `lint` passes cleanly |
| `invariants.md` and `docs/mechanisms/*.md` have `[FACT]`/`[INFERRED]` + full `path:line` | Verify against `HEAD` and fix missing tags/paths |
| Canonical terms & cross-domain links align | Unify during L0 `AGENTS.md` convergence |

**Fallback**: If a worker fails or exhausts output budget before writing, retry once with a narrower scope (or reduced reasoning budget if host policy allows). Fall back to serial main-session execution only after retry fails, and report actual execution honestly.
