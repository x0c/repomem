# repomem

<!-- no-claude-badge:start -->
[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-dc2626.svg)](./LICENSE) [![Anthropic Claude: Prohibited](https://img.shields.io/badge/Anthropic_Claude-Prohibited-dc2626.svg)](./LICENSE)
<!-- no-claude-badge:end -->

[中文文档](README.zh-CN.md)

**Give your coding agent an actual engineering memory—not another bloated wall of stale Markdown.**

Every time you drop an AI coding agent into a serious codebase, the same tax gets paid: it greps blindly through hundreds of files, burns tens of thousands of tokens rediscovering architecture, hallucinates line numbers, breaks unwritten business invariants, and forgets everything the moment the session ends.

`repomem` solves the full lifecycle of **repository memory** in one cohesive, language-agnostic toolkit:

- **Reverse-engineer** an unfamiliar codebase from `0 → 1` into a sharp, verified, progressive-disclosure memory layer (`AGENTS.md` + `docs/domains/**`).
- **Sync** hard-won decisions, user corrections, troubleshooting detours, and Q&A right back into the repo as you build.
- **Compact** mature docs without letting an over-eager LLM summarize away the landmines that actually matter.
- **Verify** every single claim deterministically with a pure Python 3 stdlib CLI—zero external dependencies, zero framework adapters, zero hallucinated `file:line` pointers.

---

## Why `repomem`?

Most "agent doc" setups fail in one of two ways:

1. **Giant `AGENTS.md` dumps** that blow up context budgets, rot within two sprints, and bury critical red lines under boilerplate folder trees.
2. **Pure-prompt skills** that ask an LLM nicely to "check line numbers" or "keep things clean"—with zero deterministic enforcement when the model gets lazy.

`repomem` pairs **3 orthogonal Agent Skills** with **1 deterministic CLI guardrail**:

| Pain Point | How `repomem` Fixes It |
| :--- | :--- |
| Agent burns 60%+ of tokens exploring the repo every task | Progressive-disclosure routing (`AGENTS.md` → `docs/domains/<domain>/`) loads only the slice a task needs |
| Hallucinated paths & stale line numbers | `repomem lint` deterministically fails on dead paths, out-of-range lines, unbackticked broken pointers, and orphan docs |
| Docs silently rot after refactors | `docs/.repomem-manifest.json` tracks `watched_paths` + `last_verified_sha` per card; `repomem drift` tells you exactly what went stale |
| Unwritten business red lines keep causing regressions | `repomem archaeology` mines Git reverts, fix-heavy hotspots, hidden co-change pairs, and warning comments straight into `invariants.md` |
| Over-compression wipes out hard-earned gotchas | `repomem-compact` enforces an anti-over-compression guard that forbids dropping verified invariants, red lines, or source anchors |

---

## Measured Impact on Real Production Codebases

Benchmarked on **4 real-world production repositories** across Go, Java, Vue/TypeScript, and C# / .NET 6—no toy repos, no cherry-picked snippets:

| Codebase | Scale | Verified Impact |
| :--- | :--- | :--- |
| **Go Monorepo** | 1,786 files | Task completion **`0% → 100%`** · LLM turns **`-50% to -78%`** · Total input tokens **`-68% to -70%`** · Uncached input tokens **`-75%`** |
| **Java Multi-Module PaaS** | 8,032 files | **`0`** line-number hallucinations · Independently surfaced dynamic sharding, PostgreSQL conflict retry, isolation rules, and outbox invariants |
| **Vue 3 + TypeScript Micro-Frontend** | Multi-app workspace | Elapsed time **`-46.3%`** · Tool calls **`-55.9%`** · Total input tokens **`-51.4%`** |
| **C# / .NET 6 Payment Center** | 2,861 files · 33 `.csproj` · ~0 existing docs | **`9/9 (100%)`** recall of pre-verified Git historical landmines · **`10/10`** exact `file:line` spot-checks · **`7+`** additional production security & consistency red lines uncovered (`lint PASSED`, `drift 23/23 fresh`) |

> **What stands out in blind eval:** On a nearly undocumented 2,861-file payment center, `repomem` didn't just summarize folder names—it caught 100% of pre-verified historical production landmines from Git archaeology and flagged 7+ extra real concurrency/security invariants with 10/10 pointer accuracy.

---

## The Memory Lifecycle: 3 Skills + 1 CLI

```text
  0 → 1 Onboarding           Active Development            Mid / Late-Stage Maturity
  ┌──────────────┐           ┌──────────────────┐          ┌───────────────────────┐
  │ repomem-xray │ ────────► │   repomem-sync   │ ───────► │    repomem-compact    │
  │ reverse-eng  │           │ capture decisions│          │ split, dedup, retire  │
  │ + drift sync │ ◄──────── │ & troubleshooting│          │ + anti-loss guardrail │
  └──────┬───────┘           └────────┬─────────┘          └───────────┬───────────┘
         │                            │                                │
         └────────────────────────────┼────────────────────────────────┘
                                      ▼
                    ┌───────────────────────────────────┐
                    │   repomem CLI (pure Python 3)     │
                    │  scout · inventory · domains      │
                    │  trace · archaeology · manifest   │
                    │  drift · lint --fix               │
                    └───────────────────────────────────┘
```

| Component | Lifecycle Stage | What It Owns |
| :--- | :--- | :--- |
| **`repomem-xray`** | **0 → 1 & Drift Refresh** | Reverse-engineers unfamiliar or massive repos into progressive-disclosure cards using Git change intelligence, co-change clustering, and verified `file:line` pointers. Re-runs incrementally via `repomem drift`—review stale or unverified cards without rebuilding the repository. |
| **`repomem-sync`** | **In-Session & Close-Out** | Captures architectural decisions, user corrections, troubleshooting detours, and recurring Q&A while context is still hot. Guards against concurrent edits and registers and lints updates, then records evidence for the cards actually reviewed. |
| **`repomem-compact`** | **Mid / Late-Stage Governance** | Splits oversized cards, deduplicates overlapping rules, and retires obsolete docs—protected by a strict anti-over-compression guard that refuses to delete verified invariants, red lines, or source anchors. |
| **`repomem` CLI** | **Deterministic Engine** | Pure Python 3 stdlib CLI. Handles indexing, Git archaeology, manifest tracking, drift detection, and `file:line` / link / hygiene enforcement—zero external dependencies, works anywhere Python 3.9+ exists. |

---

## Quick Start

### 1. Install the Agent Skills

Works with Claude Code, Codex, Cursor, Windsurf, Pi, and any agent supporting the Skills format:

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

---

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

---

## Memory Layout: Progressive Disclosure

```text
repo-root/
├── AGENTS.md                       # Tier-0 router: boundaries, build/test commands, domain index
└── docs/
    ├── .repomem-manifest.json      # Machine-tracked watched_paths & last_verified_sha per card
    └── domains/
        └── <domain>/
            ├── overview.md         # Entry points, state machines, key dependencies
            ├── flows.md            # Core end-to-end call chains with verified file:line pointers
            └── invariants.md       # Non-obvious business rules, red lines, historical landmines
```

Your coding agent reads **only `AGENTS.md`** at task start (~100 lines), jumps directly into the one domain card that matters, and can check each `path/to/file:line` pointer. Lint validates pointer structure; a separate review establishes freshness.

---

## CLI Reference

All commands default `[repo]` to `.` (the current working directory) and output compact text (`--format json` for structured JSON).

### Core Workflow

| Command | Purpose |
| :--- | :--- |
| `repomem scout [repo]` | One-shot recon: preflight, inventory, directional domain groups, entrypoints, archaeology, and budgeted physical work units |
| `repomem manifest [repo] [--dry-run]` | Scan `docs/**/*.md` pointers and generate/update `docs/.repomem-manifest.json` (`--dry-run` previews without writing) |
| `repomem verify [repo] --card docs/card.md --anchor path.ts:42=Symbol` | Record source evidence for one reviewed card; repeat `--anchor` for each pointer |
| `repomem drift [repo]` | Report fresh, stale and unverified cards against committed, staged and working-tree changes |
| `repomem lint [repo] [--fix]` | Verify L0/L1/L2 line caps, `file:line` pointers, Markdown links, manifest bidirectionality, and hygiene (`--fix` auto-expands unique bare filenames) |

### Deep Recon (Used by Agents on Demand)

| Command | Purpose |
| :--- | :--- |
| `repomem preflight [repo] [--write-cbmignore]` | Check >2MB non-source files, `.cbmignore`, optional `codebase-memory-mcp` status, and build skeleton |
| `repomem inventory [repo]` | Module roots, structural buckets, decorator/attribute frequency, and prod vs. test census |
| `repomem domains [repo]` | Cluster codebase into business domains via naming + Git co-change affinity (Union-Find) |
| `repomem trace [repo] --symbol <symbol-or-question>` | Ranked source spans and explicit ambiguity/no-match, with optional CBM call evidence for exact identifiers |
| `repomem archaeology [repo] [--domain <stem> \| --mechanism <name> \| --path <dir>]` | Mine Git history for fix-heavy hotspots, reverts, hidden co-change pairs, and warning comments |

> **Migration:** Legacy `docs/.xray-manifest.json` is still readable. `manifest` registers cards without advancing their verification commits. A legacy SHA without explicit anchor proof is unverified; changes to its watched paths can still make it stale.

`verify` requires the exact identifier at each source pointer on one card, with the source matching Git HEAD. This checks lexical evidence, not the meaning of a prose claim. Link-only router cards may remain unverified. `drift` exits 1 if any card is stale or unverified, or evidence cannot be read. A passed lint is not a freshness verdict.

**Reading trace evidence.** Without CBM, `trace` prefers declarations to matching filenames and reports their source spans. A multiword question can yield lexical hints: these are leads, not a verified call chain. If a question has no matching code terms, narrow it to an identifier or 2–3 terms from the code. Check the scan bounds before treating a miss as exhaustive.

---

## Design Principles

- **Language-agnostic by default** — zero hardcoded framework adapters; works across Go, Java, TypeScript/Vue, C#/.NET, Python, and polyglot monorepos.
- **Deterministic over hopeful** — mechanical verification belongs in Python, not in polite prompt reminders.
- **High-signal, zero-bloat** — every fact earns its line; historical landmines and invariants take priority over auto-generated directory listings.
- **Single-repo safe** — explicit guards prevent mixing decisions across sibling repos or polluting docs with leftover scratch notes.

## License

[MITNC-1.0](LICENSE)
