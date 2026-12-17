# repomem

[中文文档](README.zh-CN.md)

**Language-agnostic repository memory CLI & Agent Skills suite** for coding agents (Claude Code, Codex, Cursor, Windsurf, Pi, etc.).

`repomem` turns an unfamiliar codebase into a verified, progressive-disclosure memory layer (`AGENTS.md` + `docs/domains/**` + `docs/.repomem-manifest.json`), keeps it in sync as you work, and compacts it as the project matures—with **zero external Python dependencies** and **zero framework-specific adapters**.

## Three Orthogonal Skills + One Deterministic CLI

| Component | Lifecycle Stage | What It Does |
| :--- | :--- | :--- |
| **`repomem-xray`** | **0 → 1 & Drift Refresh** | Reverse-engineers unfamiliar or large repos into progressive-disclosure memory cards (`AGENTS.md`, `docs/domains/**`) using Git change intelligence, co-change clustering, and verified `file:line` pointers. Re-runs incrementally via `repomem drift`. |
| **`repomem-sync`** | **In-Session & Close-Out** | Captures hard-won decisions, user corrections, troubleshooting detours, and recurring Q&A during active development. Enforces a `corral peers` guard for sibling projects and closes every edit with `repomem manifest` + `repomem lint --fix`. |
| **`repomem-compact`** | **Mid / Late-Stage Governance** | Splits oversized cards, deduplicates overlapping rules, and retires obsolete notes—protected by an anti-over-compression guard that forbids erasing verified invariants, red lines, or `file:line` anchors. |
| **`bin/repomem`** | **Deterministic Guardrail** | Pure Python 3 stdlib CLI (9 subcommands) that handles all mechanical indexing, Git archaeology, manifest tracking, drift detection, and `file:line` / link / hygiene linting. |

## Architecture: Progressive Disclosure

```text
repo-root/
├── AGENTS.md                       # Tier-0 router: key boundaries, build/test, links to domain cards
├── CLAUDE.md                       # Optional symlink or @AGENTS.md shim
└── docs/
    ├── .repomem-manifest.json      # Machine-tracked watched_paths & last_verified_sha per card
    └── domains/
        └── <domain>/
            ├── overview.md         # Domain entry points, state machines, key dependencies
            ├── flows.md            # Core end-to-end call chains with verified file:line pointers
            └── invariants.md       # Non-obvious business rules, concurrency/security red lines, landmines
```

Every factual claim is anchored to a verified repo-relative `path/to/file:line` pointer. `repomem lint` fails on dead paths, out-of-range lines, unbackticked broken pointers, orphan docs missing from the manifest, and leftover scratch notes.

## Quick Start

### 1. Install the Agent Skills

Install all three skills globally via the Skills CLI:

```bash
npx skills add x0c/repomem -g
```

Or install selectively:

```bash
npx skills add x0c/repomem -g --skill repomem-xray repomem-sync repomem-compact
```

### 2. Put the `repomem` CLI on your `PATH`

Clone this repository locally and symlink `bin/repomem` (requires Python 3.9+, zero `pip install`):

```bash
git clone git@github.com:x0c/repomem.git ~/.local/share/repomem
mkdir -p ~/.local/bin
ln -sf ~/.local/share/repomem/bin/repomem ~/.local/bin/repomem
repomem --version
```

## CLI Reference

| Command | Purpose |
| :--- | :--- |
| `repomem scout [path]` | Fast 1-shot recon: repo size, stack, entry points, recent commits, warning comments |
| `repomem preflight [path]` | Check repo readiness, existing docs, and manifest state |
| `repomem inventory [path]` | Module roots, shared libraries, build/CI hooks, production vs. test census |
| `repomem domains [path]` | Cluster codebase into business domains via naming + Git co-change affinity (Union-Find) |
| `repomem trace [path] <query>` | Locate symbol definitions, call sites, and cross-module references |
| `repomem archaeology [path] [scope]` | Mine Git history for fix-heavy hotspots, reverts, hidden co-change pairs, and warning comments |
| `repomem manifest [path] [--write]` | Scan `docs/domains/**` pointers and generate/update `docs/.repomem-manifest.json` |
| `repomem drift [path]` | Diff each card's `watched_paths` against `last_verified_sha` to list stale vs. fresh cards |
| `repomem lint [path] [--fix]` | Verify all `file:line` pointers, Markdown links, manifest bidirectionality, and doc hygiene (`--fix` auto-repairs unique bare filenames) |

> **Backward Compatibility**: `repomem drift` and `repomem lint` automatically fall back to reading legacy `docs/.xray-manifest.json` if `docs/.repomem-manifest.json` does not yet exist. Running `repomem manifest --write` migrates cleanly to `docs/.repomem-manifest.json`.

## Verified Cross-Language Benchmarks

Evaluated on real production repositories across 4 languages/ecosystems:

| Codebase Type | Scale | Measured Impact |
| :--- | :--- | :--- |
| **Go Monorepo** | 1,786 files | Task completion `0% → 100%`; LLM turns `-50% to -78%`; total input tokens `-68% to -70%`; uncached input tokens `-75%` |
| **Java Multi-Module PaaS** | 8,032 files | `0` line-number hallucinations; independently surfaced dynamic sharding, PostgreSQL conflict retry, isolation rules, and outbox invariants |
| **Vue 3 + TypeScript Micro-Frontend** | Multi-app workspace | `-46.3%` elapsed time; `-55.9%` tool calls; `-51.4%` total input tokens |
| **C# / .NET 6 Payment Center** | 2,861 files, 33 `.csproj`, ~0 existing docs | `9/9 (100%)` recall of pre-verified Git historical landmines; `10/10` exact `file:line` spot-checks; 7+ additional production security & consistency red lines surfaced (`lint PASSED`, `drift 23/23 fresh`) |

## License

[MIT](LICENSE)
