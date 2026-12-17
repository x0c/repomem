---
name: repomem-xray
description: Reverse-engineer an unfamiliar or complex codebase into concise, navigable repository memory docs for AI coding agents, or incrementally refresh drifted cards from Git HEAD. Use when onboarding to an unfamiliar repository, auditing a legacy codebase to map domain boundaries, core flows, cross-cutting mechanisms, and historical pitfalls from source code and Git history, initializing or rebuilding agent-oriented project memory, or checking whether existing repo memory has drifted. Do not use for capturing in-session decisions or troubleshooting findings (use repomem-sync), compressing or deduplicating bloated docs (use repomem-compact), one-off code Q&A without writing docs, end-user READMEs/changelogs, or implementing application code changes.
---

# repomem-xray

把陌生或复杂代码库逆向提炼为供 AI Coding Agent 渐进式消费的项目记忆（L0 入口、L1/L2 业务域与横切机制卡片、保鲜清单），或对已有记忆做增量漂移刷新。

> 分层路径、行数上限、`repomem` CLI 速查与 `lint` 门禁细则见 [references/doc-templates.md](./references/doc-templates.md)。

## 前置检查与分支路由

1. **工具依赖**：优先使用 `PATH` 中的 `repomem` CLI（默认紧凑文本输出，加 `--format json` 取完整 JSON）。若不在 `PATH`，先尝试本仓库或技能同级的 `bin/repomem`；若均不可用，降级为 `rg` 与 `git log` 执行同等测绘，并在交付说明中注明未运行 CLI 门禁。`codebase-memory-mcp` 与 `ast-grep` 为可选增强，缺失不阻断。
2. **首次建档 vs 增量刷新**：
   - 若 `docs/.repomem-manifest.json`（或旧版 `docs/.xray-manifest.json`）已存在且任务是检查/同步过期记忆：直接运行 `repomem drift <repo>`，只重挖并更新 `stale_cards` 对应的卡片，随后跑 `repomem manifest <repo>` 与 `repomem lint <repo> --fix` 即可停止，不要推倒重建全仓。
   - 否则按下方完整流程建档。

## 首次建档流程（按执行顺序）

1. **一步高维测绘**：主 Agent 运行 `repomem scout <repo>`，单次拿到 `preflight`、`inventory`、`domains`（含 `suggested_domain_groups`）、入口样本与全仓高熵考古。主 Agent 仅基于该情报划定业务域与横切机制，不在派发前深读具体业务实现。
2. **隔离深挖并直接落盘 L1/L2**：
   - 仓库规模大且宿主支持 Subagent 时，将全局事实骨架与明确目标路径并行派发给 Subagent；小仓或无 Subagent 宿主则按域顺序直接执行。
   - 每个执行单元按需调用 `repomem archaeology <repo> --domain <stem[,stem2]>`（或 `--mechanism <name>` / `--path <dir>`）、`repomem trace <repo> --symbol <Symbol>`、`rg` 与 `git`，**直接写入**目标 `docs/domains/<domain>/*.md` 或 `docs/mechanisms/<name>.md`，严禁写 `.repomem-notes/` 中间草稿，最后向主 Agent 返回精简回执（已写路径、Top 红线、跨边界依赖、未解盲区）。
3. **收敛 L0 与确定性门禁闭环**：
   - 主 Agent 汇合回执做跨边界对账，写 L0 `AGENTS.md`（局部断口才定向补查）。
   - 运行 `repomem manifest <repo>` 自动生成 `docs/.repomem-manifest.json`（不手写 JSON）。
   - 运行 `repomem lint <repo> --fix` 与 `repomem drift <repo>`。`--fix` 自动补全唯一候选简写路径；若仍有报错（多候选、行号越界或超行），必须回读真实源码修正，严禁删指针凑通过。直到 `lint` 返回 `PASSED (errors=0)` 且 `drift` 为 `stale=0` 时停止交付。

## 写作铁律

- **只写代码里一眼看不出来的认知**：不复述目录树、文件清单或把普通 CRUD 翻译成中文；只沉淀域边界与概念消歧、跨模块真实主干、外部动态编排映射、并发/事务/幂等/权限红线，以及“为什么必须这样”。
- **证据分层（历史仅作线索，源码决定存活性）**：Git 提交、回滚与共变只用于定位暗线，不能直接当现行结论。凡经当前 `HEAD` 源码核实的硬约束标 `[FACT]` 并附 **repo 根目录起的完整相对路径:行号**（禁止裸文件名或 `.../` 缩写）；无法直接证实的判断标 `[INFERRED]` 并在卡末列“已知盲区”，绝不把未核实线索写成 `[FACT]`。
