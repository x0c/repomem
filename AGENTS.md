# repomem

Language-agnostic repository memory CLI and Agent Skills suite (`repomem-xray`, `repomem-sync`, `repomem-compact`).

## Repository Layout

- `bin/repomem` & `pyproject.toml` — executable wrapper and zero-dependency PEP 621 package metadata for the pure Python 3 stdlib CLI.
- `repomem/` — CLI package (`cli.py`, `scout.py`, `preflight.py`, `inventory.py`, `domains.py`, `trace.py`, `archaeology.py`, `coverage.py`, `outline.py`, `branches.py`, `docs_ops.py`, `freshness.py`, `common.py`, `formatter.py`).
- `repomem-xray/` — Skill for 0→1 unfamiliar repo reverse-engineering and incremental `drift` refresh.
- `repomem-sync/` — Skill for in-session / close-out capture of decisions, corrections, troubleshooting detours, and Q&A.
- `repomem-compact/` — Skill for mid/late-stage card splitting, deduplication, and retiring obsolete content with anti-over-compression guards.
- `tests/test_repomem.py` — unit and integration test suite.
- `README.md` / `README.zh-CN.md` — English and Chinese documentation.

## Hard Constraints

- **Zero external dependencies**: keep `repomem/` pure Python 3 stdlib only. Never add framework-specific adapters or third-party pip packages.
- **Structural signals over business-pattern regexes**: keep CLI recon strictly language-agnostic and structural (Git history, `external_boundaries` role census, control-flow branch counts, accurate method span parsing). Never add per-language or business-field regex heuristics (e.g., magic status-code or tenant-ID matchers) to hunt business invariants—let the LLM extract semantic rules by reading high-branch and boundary method bodies.
- **Identity**: all commits must use `x0c <x0c@users.noreply.github.com>` for both author and committer. Never commit with a personal or corporate git identity.
- **Privacy**: never push company names, internal platform names, personal names, phone numbers, or internal hostnames/URLs. Keep all examples and benchmarks anonymized.
- **Verification**: after any code or skill change, run `python3 -m unittest discover -s tests -v` and `./bin/repomem lint .` before pushing.
- **Language**: skill bodies (`SKILL.md`, `references/`) are English-only; `README.md` and `README.zh-CN.md` are bilingual.
