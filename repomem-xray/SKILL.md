---
name: repomem-xray
description: Reverse-engineer an unfamiliar or complex codebase into concise, navigable repository memory docs for AI coding agents, or incrementally refresh drifted cards from Git HEAD. Use when onboarding to an unfamiliar repository, auditing a legacy codebase to map domain boundaries, core flows, cross-cutting mechanisms, and historical pitfalls from source code and Git history, initializing or rebuilding agent-oriented project memory, or checking whether existing repo memory has drifted. Do not use for capturing in-session decisions or troubleshooting findings (use repomem-sync), compressing or deduplicating bloated docs (use repomem-compact), one-off code Q&A without writing docs, end-user READMEs/changelogs, or implementing application code changes.
---

# repomem-xray

Reverse-engineer an unfamiliar or complex codebase into progressive-disclosure repository memory for AI coding agents (L0 router, L1/L2 domain and cross-cutting mechanism cards, freshness manifest), or incrementally refresh drifted cards.

> Tier paths, line caps, CLI quick reference, and `lint` gates: [references/doc-templates.md](./references/doc-templates.md).

## Preflight & Routing

1. **CLI dependency**: Prefer `repomem` on `PATH` (defaults to compact text output; pass `--format json` for full JSON; `[repo]` defaults to `.`). If missing from `PATH`, check a sibling `bin/repomem`; if unavailable, fall back to `rg` and `git log` for equivalent recon, and note in the final summary that deterministic `manifest`/`lint`/`drift` gates did not run because the `repomem` CLI is not installed yet (point the user to the `x0c/repomem` Quick Start). `codebase-memory-mcp` and `ast-grep` are optional accelerators—never block on them.
2. **Initial build vs. incremental drift refresh**:
   - If `docs/.repomem-manifest.json` (or legacy `docs/.xray-manifest.json`) already exists and the task is checking or refreshing stale memory: run `repomem drift [repo]`, re-investigate and update only cards listed in `stale_cards`, then register, lint, and explicitly verify only reviewed cards. Report any unverified cards separately; do not rebuild the entire repo.
   - Otherwise follow the full 0-to-1 workflow below.

## 0-to-1 Onboarding Workflow (In Order)

1. **One-shot high-level recon**: Main agent runs `repomem scout [repo]` to get `preflight`, `inventory`, `domains` (with `suggested_domain_groups`), entrypoint samples, and repo-wide archaeology in a single call. Use logical groups as rough directions. For large repos, inspect bounded physical batches in `repomem scout --format json` and handle oversized files separately. Use these to plan focused source reading; neither a lexical group nor a path batch is an architectural finding.
2. **Isolated deep dive, writing L1/L2 directly**:
   - For large repos when the host supports subagents, dispatch parallel subagents with the global skeleton and explicit target file paths; for small repos or single-agent hosts, work domain-by-domain sequentially.
   - Each worker uses `repomem archaeology [repo] --domain <stem[,stem2]>` (or `--mechanism <name>` / `--path <dir>`), `repomem trace [repo] --symbol <Symbol>`, `rg`, and `git`, **writing directly** to `docs/domains/<domain>/*.md` or `docs/mechanisms/<name>.md`. Never leave scratch drafts in `.repomem-notes/`. Return a compact receipt (written paths, top invariants, cross-boundary dependencies, open blind spots).
3. **Converge L0 & deterministic gate closure**:
   - Reconcile cross-boundary receipts and write L0 `AGENTS.md` (spot-check source only for unresolved gaps).
   - Run `repomem manifest [repo]` to generate `docs/.repomem-manifest.json` (never hand-write the manifest JSON).
   - Run `repomem lint [repo] --fix`. Re-read the actual source and fix any unresolved pointer, then use `repomem verify [repo] --card docs/card.md --anchor src/file.ts:42=Symbol` for each explicitly reviewed card (one anchor per pointer). Run `repomem drift [repo]` and report any stale or unverified cards; do not certify an unreviewed card to clear the gate.

## Writing Rules

- **Capture only non-obvious knowledge**: Never restate directory trees, file listings, or trivial CRUD. Record domain boundaries and disambiguation, true cross-module call chains, external/dynamic orchestration mappings, concurrency/transaction/idempotency/auth red lines, and *why* things must work that way.
- **Evidence tiering (history is a lead; HEAD source is truth)**: Git commits, reverts, and co-changes locate hidden traps, not current behavior. Tag every hard constraint verified against current `HEAD` source as `[FACT]` with a **full repo-relative `path/to/file:line` pointer** (no bare filenames or `.../` abbreviations). Tag unverified deductions as `[INFERRED]` and list open blind spots at the bottom of the card—never promote an unverified lead to `[FACT]`.
