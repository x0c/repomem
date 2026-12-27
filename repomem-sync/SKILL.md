---
name: repomem-sync
description: Capture durable decisions, user corrections, troubleshooting findings, and investigation-only Q&A from an active coding session into the repository's authoritative memory cards, promote reusable cross-project lessons, and repair affected routing and pointers. Use during work or at session close-out after code changes, debugging detours, or design discussions. Do not use for 0-to-1 full repository onboarding (use repomem-xray), collection-wide deduplication or splitting oversized cards (use repomem-compact), or implementing application code fixes.
---

# repomem-sync

Capture durable engineering memory during active work or at session close-out—the decisions, corrections, and detours that exist only in conversation and would otherwise be lost—into the owning authoritative cards, while keeping pointers and routing healthy.

## 1. Filter What Deserves Persistence

Review the session and keep only findings that **prevent the next agent from making a non-obvious mistake or repeating a costly detour**:

- **User decisions & corrections**: Explicit requirements rulings, rejected approaches, overturned default assumptions, and new conclusions that supersede older docs (distinguish durable rules from one-off scope or unadopted ideas).
- **Troubleshooting detours & root causes**: Dead ends, verified root causes, working fixes, and verification commands (drop noisy one-off tool glitches).
- **Investigation-only Q&A & positive patterns**: Even when no code changed, persist newly confirmed business rules, hidden constraints, or reusable verification patterns.
- **Staleness & contradictions**: Prior claims invalidated by this session, newly exposed doc contradictions, or cards that should have surfaced a constraint but missed it.

Skip code paraphrases, chronological commit logs, and duplicates of already-recorded facts. If the session produced no durable new memory, say so and leave docs untouched; if the environment forbids doc writes, report the unpersisted items only.

## 2. Route to One Authoritative Home (Local vs. Cross-Project)

Read root `AGENTS.md` first, then route each item to its single owning location:

| Memory Type | Authoritative Home |
| :--- | :--- |
| Repo-wide invariants, build/test entry changes | Matching section in root `AGENTS.md` |
| Domain flows, red lines, entrypoints, or test traps | `docs/domains/<domain>/{overview,flows,invariants,entrypoints,testing}.md` |
| Shared technical mechanism spanning multiple domains | `docs/mechanisms/<name>.md` |
| Operational, troubleshooting, or load-test procedures | `docs/runbooks/<name>.md` |
| Reusable cross-project engineering/platform lessons | Environment-declared shared guide or skill (keep only local parameters & pointers in this repo) |

Prefer updating existing authoritative cards over creating scattered files. If a reusable cross-project lesson has no declared shared destination, report the missing binding, record it locally as pending promotion, and never invent a shared path.

## 3. Concurrency Safety & Current-State-First Edits

- **Multi-session conflict guard**: Before editing shared docs, if the optional multi-session peer tool `corral` is installed, run `corral peers` to avoid colliding with concurrent sessions editing the same doc; otherwise check `git status --short` and `git diff -- <target-doc>` and merge/preserve any uncommitted edits instead of overwriting them.
- **Current-state-first**: Rewrite the card's current-state section directly rather than appending dated diary entries. When the user explicitly overturns legacy code or docs, state the current ruling, rationale, and scope; mark unverified deductions `[INFERRED]` and `HEAD`-verified red lines `[FACT]` with full repo-relative `path/to/file:line`.
- **Detour-prevention guard (do not mirror code, preserve what prevents mistakes)**: Docs exist to keep the next agent from taking detours, not to mirror the codebase. When rewriting a current-state section or trimming a card, preserve four high-value signals that cannot be inferred from reading one source file: (1) **ruled-out dead ends & rejected approaches** (`tried/rejected X because Y`), (2) **symptom -> root-cause shortcuts & counter-intuitive traps**, (3) **cross-file / cross-repo invisible contracts & ordering invariants**, and (4) **exact `ENV_VAR`/config keys, numeric thresholds with units, and runnable verification commands** (never slash-abbreviate full env/path tokens like `FOO_A / B`). Do not bloat cards with exhaustive `Test*` inventories (when one runnable test command covers the suite) or trivial CRUD helper lists easily found via search.
- **Stay bounded**: Edit only the cards affected by this session; do not hijack the task into a repo-wide doc rewrite.

## 4. Deterministic Gate & Close-Out

Prefer `repomem` on `PATH` (or sibling `bin/repomem`; if unavailable, verify affected links/anchors manually and note that installing the `repomem` CLI from `x0c/repomem` enables automated `manifest`/`lint`/`drift` gates):

1. Run `repomem manifest [repo]` to refresh `docs/.repomem-manifest.json` (if the repo has not adopted `repomem` yet and lacks a manifest, verify edited relative links and code anchors manually without restructuring the repo).
2. Run `repomem lint [repo] --fix --check-loss` and inspect every `dropped_identifier` warning: restore any unintentionally dropped identifier before closing, or explicitly state why it was retired. After reading the source and checking the claim, record only the reviewed card with `repomem verify [repo] --card docs/card.md --anchor src/file.ts:42=Symbol` (one `--anchor` per pointer). Report stale or unverified cards from `repomem drift [repo]`; registration and lint alone do not certify any card.
3. **Bloat handoff**: If `lint` flags a card exceeding line caps (L0/L1 > 120, L2 > 250), trim locally only when it stays lossless (zero unintentional `dropped_identifier` warnings); otherwise report the exact oversized card(s) for `repomem-compact` instead of over-trimming during sync.

Close with a brief report: updated cards, corrected/promoted conclusions, and any unpersisted, unverified, or `repomem-compact` follow-up items.
