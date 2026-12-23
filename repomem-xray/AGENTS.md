# repomem-xray Maintenance Notes

## Core Behavioral Invariants to Preserve

- **Progressive-disclosure budget**: Keep `SKILL.md` concise and keep detailed tables/templates in `references/doc-templates.md` and `references/worker-brief.md` (single source of truth—avoid duplicating pointer caps, CLI flag lists, or worker templates across files).
- **Host-agnostic skill body**: Never embed host runtime internals, subagent dispatch tool names, CLI model flags, or local machine paths in `SKILL.md` or `references/`.
- **Structural-first discovery**: Pair `hotspots` with `external_boundaries` (adapters, providers, agents, tactics, gateways) and `outline` branch counts (`B` / `high_branch`) so LLMs read high-complexity boundary methods directly instead of relying on per-language business regexes.
- **Deterministic gate integrity**: Never allow certification of unreviewed cards, never hand-write `docs/.repomem-manifest.json`, and never permit scratch clutter in `.repomem-notes/`, `../`, or `/tmp`.

## Design Trade-Offs & Drift Risks

- **Description token budget**: Keep `description` <= 120 estimated tokens (~450 English chars); generalize problem categories rather than listing synonym chains or full sibling-skill matrices.
- **Coarse fan-out**: Small repos (`<= 25` prod files or 1–2 domains) stay in the main session; never let revisions lower the threshold to 1 worker per card.
- **English-only skill bodies**: Matches repo-level `AGENTS.md` constraint; keep all examples anonymized.

## Required Regression Checks After Edits

1. **Literal & structural check**: Run `skill_file.py check repomem-xray` and `compare_literals.py <old> repomem-xray` to confirm zero unintended drops of CLI flags, thresholds, or negative rules.
2. **Repo test suite & lint**: Run `python3 -m unittest discover -s tests -v` and `./bin/repomem lint .` from repo root.
3. **Scoped behavioral regression**: Run a fresh agent with only the updated skill against a bounded module (normal 0-to-1 + external `--docs-root` + `lint` gate) and verify it uses `archaeology` + `outline` (`external_boundaries`/`high_branch`) without scanning outside scope; confirm negative requests (in-session capture -> `repomem-sync`, doc compaction -> `repomem-compact`) do not route here.
