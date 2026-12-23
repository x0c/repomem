---
name: repomem-xray
description: Reverse-engineer an unfamiliar or complex codebase into progressive-disclosure agent memory (L0/L1/L2 cards and freshness manifest), or refresh drifted cards from Git HEAD. Use when onboarding to a repo, auditing legacy architecture, invariants, or pitfalls, initializing project memory, or checking memory drift. Do not use for capturing in-session findings (repomem-sync), compressing bloated docs (repomem-compact), one-off code Q&A, end-user READMEs, or implementing code changes.
---

# repomem-xray

Build or incrementally refresh progressive-disclosure repository memory for AI coding agents: L0 router (`AGENTS.md`), L1/L2 domain and mechanism cards, and a freshness manifest (`docs/.repomem-manifest.json`).

> Tier paths, line caps, CLI reference, and `lint` gates: [references/doc-templates.md](./references/doc-templates.md).
> Parallel worker dispatch brief & acceptance contract: [references/worker-brief.md](./references/worker-brief.md).

## Preflight & Mode Routing

1. **CLI & optional tools**: Prefer `repomem` on `PATH` (default compact text; `--format json` for JSON; `[repo]` defaults to `.`). If missing, try sibling `bin/repomem`; otherwise fall back to `rg` + `git log` and state in the final summary that deterministic `manifest`/`lint`/`drift` gates did not run (point to `x0c/repomem` Quick Start). `codebase-memory-mcp` and `ast-grep` are optional accelerators—never block on them.
2. **External read-only audit (`--docs-root`)**: When the target repo must stay clean (zero untracked files), write all memory under an external workspace and pass `--docs-root <workspace>` consistently to `manifest`, `verify`, `drift`, `lint`, `coverage`, and `handoff`.
3. **Baseline freshness**: Before a 0-to-1 scan, check `scout`/`preflight` for `WARN_STALE_HEAD` (local `HEAD` behind `origin/<default>`). Pull (`git pull --ff-only`) or confirm the exact target SHA before writing cards.
4. **Incremental drift vs. 0-to-1**:
   - If `docs/.repomem-manifest.json` (or legacy `docs/.xray-manifest.json`) exists and the goal is checking/refreshing stale memory: run `repomem drift [repo]`, update only `stale_cards`, then run `manifest`, `lint --fix`, and `verify` only for reviewed cards. Report unverified cards separately; do not rebuild the whole repo.
   - Otherwise run the 0-to-1 workflow below.

## 0-to-1 Workflow

### Phase 1: High-Level Recon
- Run `repomem scout [repo]` once for `preflight`, `inventory`, `domains` (`suggested_domain_groups`), entrypoint samples, and top archaeology.
- If `history_coverage` in `scout` is `<60%` on a mature repo, run `repomem archaeology [repo] --months 0` to mine older incident invariants.
- On multi-fork or long-lived enterprise repos, run `repomem branches [repo]` to surface unmerged `develop` work or customer forks before assuming `HEAD` is complete.
- Treat lexical groups and physical batches in `scout --format json` as bounded work slices, not architectural findings.

### Phase 2: Deep Dive & Direct Card Authoring
- **Direct by default**: Work in the main session for small repos (`<= 25` prod files) or `1–2` domains/mechanisms.
- **When to fan out**: Delegate parallel workers only when `>= 3` disjoint domains/mechanisms exist (or `scout` `work_units` exceed one session) and the host permits parallel workers. Cap at **2–4 workers** (`26–80` prod files) or **4–6** (`> 80`), assigning each worker an entire domain (all its L1+L2 cards) or 2–3 related mechanisms—never 1 worker per card. Read [references/worker-brief.md](./references/worker-brief.md) before dispatching; pass bounded inline briefs, have workers write cards directly and return only a compact receipt, and accept each card as it returns.
- **Targeted investigation**: Use `repomem archaeology` (`--domain`/`--mechanism`/`--path`, `--months 0`), `repomem trace --symbol`, `repomem outline`, `rg`, and `git`. Write directly to `docs/domains/<domain>/*.md` or `docs/mechanisms/<name>.md`—never leave scratch drafts in `.repomem-notes/`.
- **Giant files & boundary-first reading**: Never read a `>1,000 LOC` file linearly. Run `repomem outline [repo] --file <path>` first for method spans, branch counts (`B`), attribute coverage, and risk markers (`high_branch`, `sync_over_async`, `empty_catch`, `hardcoded_bypass`, `thread_sleep`). Treat `external_boundaries` files (adapters, providers, agents, tactics, gateways) from `structural_map` as co-equal `outline` targets alongside `hotspots` even when recent churn is low, and read their highest-branch and flagged method bodies to extract implicit business rules, literal status/error codes, status rewrites, and bypasses into `invariants.md`.

### Phase 3: Converge L0 & Close Deterministic Gates
1. Reconcile receipts and write root L0 `AGENTS.md` (spot-check source only for unresolved gaps).
2. Run `repomem manifest [repo]` (never hand-write manifest JSON), then `repomem lint [repo] --fix` and fix any unresolved pointer against real source.
3. Run `repomem verify [repo] --list-pointers --save` once without `--card` (omit `--save` on small repos; `--save` writes to CLI-managed `~/.cache/repomem/<repo>/`), fix any `[WARN]` comment/blank pointers in one pass, then submit all reviewed cards in one call via `repomem verify [repo] --batch-file -` (auto-cleans cache on pass; run `repomem clean [repo]` if leftovers remain). Never redirect scratch files to `../` or `/tmp`.
4. Run `repomem drift [repo]` and report any stale or unverified cards without certifying unreviewed ones.
5. Run `repomem coverage [repo]` as a blind-spot check (not 100% LOC prose coverage): capture genuine uncovered pitfalls, or list straightforward low-risk files in one line under `Known Blind Spots`. For multi-session continuation, run `repomem handoff [repo]`.

## Writing Rules

- **Non-obvious knowledge only**: Never paraphrase CRUD, directory trees, file listings, or field tables. Capture boundaries/disambiguation, cross-module call chains, external/dynamic orchestration, concurrency/transaction/idempotency/auth red lines, historical traps, and *why*.
- **Card budget**: Small repos (`<= 25` prod files): **4–8 cards**; medium (`26–80`): **8–16 cards**; larger: scale by real domain boundaries, never 1-to-1 with files. Merge overlapping topics; create `entrypoints.md`/`testing.md` only when non-trivial.
- **Pointer discipline**: Attach **1 canonical `file:line` pointer per rule** (max 2) and keep each bullet to **1–2 crisp sentences (`<= 2` lines, ~180 chars)**. Keep L1 `overview.md` sparse (`<= 12` pointers) and target **12–22 pointers** per L2 card (hard lint cap `35`). Run `repomem lint` after the first 2 cards to calibrate; never scrape identifiers or remap comment lines just to pass `verify`.
- **Evidence tiering**: Tag `HEAD`-verified hard constraints `[FACT]` with full repo-relative `path/to/file:line` (no bare filenames or `.../` abbreviations) on both `invariants.md` and `docs/mechanisms/*.md`. Tag unverified deductions `[INFERRED]`. Put open gaps and transient local breakage under `Known Blind Spots`.
