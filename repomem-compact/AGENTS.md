# repomem-compact Maintenance Notes

## Core Behavioral Invariants to Preserve

- **Metacognitive abstraction over case accumulation**: Keep `SKILL.md` focused on high-level workflow phases and governing principles, and `references/compression-guide.md` as the single source of truth for preservation classes and form conversion. Never append one-off project war stories or parenthetical domain examples; when a failure pattern recurs, generalize it into an existing orthogonal class (follow `delete -> merge -> rewrite -> add`).
- **Single source of truth**: Never duplicate the preservation taxonomy or guardrail list across `SKILL.md` and `references/compression-guide.md`.
- **Two-layer anti-over-compression**: Preserve both deterministic anchor gating (`repomem lint --fix --check-loss`) and semantic reverse-diff (`git diff` `-` lines) auditing—mechanical checks cannot catch prose-only negative knowledge or guardrails.
- **Host-agnostic & English-only**: Keep skill bodies free of host runtime internals, personal paths, or non-English text.

## Design Trade-Offs & Drift Risks

- **Signal density, not line-count minimization**: Line caps (L0/L1 `<= 120`, L2 `<= 250`) are ceilings, not targets. Guard against revisions that encourage shrinking already-healthy cards or turning docs into exhaustive `Test*`/CRUD symbol mirrors.
- **Rollback & coupling checks stay lightweight**: Pre-edit checks (`git rev-parse`, doc-coupled tests, inbound anchors) should stay one-line operational guards, not multi-paragraph procedures.
- **Description budget**: Keep `description` concise (~400–450 chars) with clear capability, trigger categories, and sibling exclusions (`repomem-xray`, `repomem-sync`), with zero execution instructions.

## Required Regression Checks After Edits

1. **Structural check**: Validate frontmatter, required files, and references with `skill-designer/scripts/skill_file.py check repomem-compact`.
2. **Repo tests & lint**: Run `python3 -m unittest discover -s tests -v` and `./bin/repomem lint .` from repo root.
3. **Behavioral regression**: Verify on a bounded oversized card that compaction preserves all four preservation classes, keeps inbound anchors intact on split, passes `repomem lint --fix --check-loss`, and that negative requests (0-to-1 onboarding -> `repomem-xray`, single-session capture -> `repomem-sync`) do not route here.
