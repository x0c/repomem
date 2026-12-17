# repomem

[中文文档](README.zh-CN.md)

**Language-agnostic repository memory CLI & Agent Skills suite** for coding agents (Claude Code, Codex, Cursor, Windsurf, Pi, etc.).

`repomem` turns an unfamiliar codebase into a verified, progressive-disclosure memory layer (`AGENTS.md` + `docs/domains/**` + `docs/.repomem-manifest.json`), keeps it in sync as you work, and compacts it as the project matures—with **zero external Python dependencies** and **zero framework-specific adapters**.

## Three Orthogonal Skills + One Deterministic CLI

| Component | Lifecycle Stage | What It Does |
| :--- | :--- | :--- |
| **`repomem-xray`** | **0 → 1 & Drift Refresh** | Reverse-engineers unfamiliar or large repos into progressive-disclosure memory cards (`AGENTS.md`, `docs/domains/**`) using Git change intelligence, co-change clustering, and verified `file:line` pointers. Re-runs incrementally via `repomem drift`. |
| **`repomem-sync`** | **In-Session & Close-Out** | Captures hard-won decisions, user corrections, troubleshooting detours, and recurring Q&A during active development. Guards against concurrent edits and closes every update with `repomem manifest` + `repomem lint --fix`. |
| **`repomem-compact`** | **Mid / Late-Stage Governance** | Splits oversized cards, deduplicates overlapping rules, and retires obsolete notes—protected by an anti-over-compression guard that forbids erasing verified invariants, red lines, or `file:line` anchors. |
| **`repomem` CLI** | **Deterministic Guardrail** | Pure Python 3 stdlib CLI (9 subcommands) that handles all mechanical indexing, Git archaeology, manifest tracking, drift detection, and `file:line` / link / hygiene linting. |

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

Clone over HTTPS (no SSH key required) and symlink `bin/repomem` (requires Python 3.9+, zero `pip install`):

```bash
git clone https://github.com/x0c/repomem ~/.local/share/repomem
mkdir -p ~/.local/bin
ln -sf ~/.local/share/repomem/bin/repomem ~/.local/bin/repomem
repomem --version
```

Or install as a standalone Python CLI via `uv` / `pipx` after cloning:

```bash
uv tool install ~/.local/share/repomem   # or: pipx install ~/.local/share/repomem
```

> **Note:** The skills still work without the CLI (falling back to `rg` + `git log`), but installing the CLI unlocks deterministic `manifest`, `lint --fix`, and `drift` verification.

## Your First 60 Seconds

You do **not** need to memorize the CLI subcommands—**talk to your coding agent in natural language**, and the agent invokes `repomem` under the hood:

- **Onboard an unfamiliar repo (`repomem-xray`):**
  > "Use `repomem-xray` to build repository memory for this codebase."
- **Refresh stale memory after merges (`repomem-xray`):**
  > "Check if our repo memory has drifted and refresh only the stale cards."
- **Capture decisions & debugging lessons (`repomem-sync`):**
  > "Run `repomem-sync` to record today's architecture decision and root cause."
- **Trim bloated docs (`repomem-compact`):**
  > "Run `repomem-compact` to split oversized cards and deduplicate rules."

When the agent finishes, `repomem lint --fix` verifies every `file:line` pointer, relative link, and manifest entry:

```text
# lint: PASSED (docs=12 errors=0 warnings=0)
  - [OK] L0 AGENTS.md (68/120 lines)
  - [OK] L1 docs/domains/order/overview.md (74/120 lines)
```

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

## CLI Reference

All commands default `[repo]` to `.` (the current working directory) and output compact text (`--format json` for structured JSON).

### Core Workflow

| Command | Purpose |
| :--- | :--- |
| `repomem scout [repo]` | One-shot recon: preflight, inventory, suggested domain groups, entrypoints, and top archaeology |
| `repomem manifest [repo] [--dry-run]` | Scan `docs/**/*.md` pointers and generate/update `docs/.repomem-manifest.json` (`--dry-run` previews without writing) |
| `repomem drift [repo]` | Diff each card's `watched_paths` against `last_verified_sha` to list stale vs. fresh cards |
| `repomem lint [repo] [--fix]` | Verify L0/L1/L2 line caps, `file:line` pointers, Markdown links, manifest bidirectionality, and hygiene (`--fix` auto-expands unique bare filenames) |

### Deep Recon (Used by Agents on Demand)

| Command | Purpose |
| :--- | :--- |
| `repomem preflight [repo] [--write-cbmignore]` | Check >2MB non-source files, `.cbmignore`, optional `codebase-memory-mcp` status, and build skeleton |
| `repomem inventory [repo]` | Module roots, structural buckets, decorator/attribute frequency, and prod vs. test census |
| `repomem domains [repo]` | Cluster codebase into business domains via naming + Git co-change affinity (Union-Find) |
| `repomem trace [repo] --symbol <Symbol>` | Filtered call skeleton, persistence sinks, and paired tests for a symbol |
| `repomem archaeology [repo] [--domain <stem> \| --mechanism <name> \| --path <dir>]` | Mine Git history for fix-heavy hotspots, reverts, hidden co-change pairs, and warning comments |

> **Backward Compatibility**: `repomem drift` and `repomem lint` automatically fall back to reading legacy `docs/.xray-manifest.json` if `docs/.repomem-manifest.json` does not yet exist. Running `repomem manifest` migrates cleanly to `docs/.repomem-manifest.json`.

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
