---
name: repomem-sync
description: Capture durable decisions, user corrections, troubleshooting findings, and investigation-only Q&A from an active coding session into the repository's authoritative memory cards, promote reusable cross-project lessons, and repair affected routing and pointers. Use during work or at session close-out after code changes, debugging detours, or design discussions. Do not use for 0-to-1 full repository onboarding (use repomem-xray), collection-wide deduplication or splitting oversized cards (use repomem-compact), or implementing application code fixes.
---

# repomem-sync

在开发过程中或会话收尾时，把“只存在于本次对话、不落盘就会永久丢失”的工程记忆沉淀进对应的权威卡片，并同步修复指针与路由。

## 1. 过滤真正值得沉淀的记忆

回顾本轮会话，只捞取**能帮下一个 Agent 避开非显而易见错误或重复绕路**的内容：

- **用户拍板与纠偏**：明确的需求裁决、否定掉的方案、纠正的默认假设、显式覆盖旧文档的新结论（区分持久约束与临时范围/未采纳建议）。
- **排障绕路与根因**：失败路径、真实根因、验证有效的修法与验证命令（丢弃毫无信息量的偶发工具报错）。
- **纯 Q&A 与正向范式**：即便是纯调研/问答没有改代码，只要产出了新确认的业务规则、隐性约束或可复用验证范式，也应落盘。
- **失效与矛盾**：本次变更导致过时的旧结论、新暴露的文档矛盾，以及本该查到却漏写或写错的卡。

跳过纯代码复述、Git commit 流水账、已存在且无新增信息的重复内容。若本轮确实没有新的持久记忆，直接说明无需更新，不强行改文档；若环境明确禁止写文档，仅汇报未落盘条目。

## 2. 路由到唯一权威位置（区分本地 vs 跨项目）

先读根 `AGENTS.md` 路由表，再把每条记忆分流到正确归宿：

| 记忆类型 | 归宿 |
|---|---|
| 全仓级铁律、构建/测试入口变更 | 根 `AGENTS.md` 对应章节 |
| 某业务域的流程、红线、入口或测试陷阱 | 对应 `docs/domains/<domain>/{overview,flows,invariants,entrypoints,testing}.md` |
| 跨多域复用的公共技术机制 | 对应 `docs/mechanisms/<name>.md` |
| 运维、排障、压测等操作步骤 | `docs/runbooks/<name>.md` |
| 脱离本仓库仍成立的通用工程/平台经验 | 环境声明的跨项目共享规范或对应 Skill（本仓仅保留本地参数与指向） |

优先更新已有权威卡，不随意新建零散文件。若某条可复用经验找不到已声明的共享落点，明确汇报缺失绑定，临时记在本地并注明待提升，绝不凭空编造共享路径。

## 3. 并发保护与现态优先写入

- **多 Agent 并发防冲突**：写共享文档前，若装有 `corral` 先运行 `corral peers` 避开正在编辑同一文档的并发会话；未安装时先看 `git status --short` 与 `git diff -- <target-doc>`，合并保留已有未提交修改，绝不覆盖。
- **现态优先（Current-State-First）**：直接把最新结论改写进卡片的现态章节，不要按时间线追加成日记。用户明确推翻旧源码或旧文档时，写清现行裁决、原因与适用范围；未核实推断标 `[INFERRED]`，经当前 `HEAD` 源码核实的硬红线标 `[FACT]` 并附完整 `repo相对路径:行号`。
- **不劫持当前任务做大重构**：单次更新只改本次受影响的卡片，不借机重写全仓或顺手大改无关文档。

## 4. 确定性门禁与收尾闭环

优先使用 `repomem` CLI（若不在 `PATH`，尝试仓库/技能同级 `bin/repomem`）：

1. 运行 `repomem manifest <repo>` 刷新 `docs/.repomem-manifest.json`（若仓库尚未接入 `repomem` 体系且没有 `docs/.repomem-manifest.json`，仅在修改现有文档与索引后手动核验相对链接与代码锚点，不强行重构目录）。
2. 运行 `repomem lint <repo> --fix` 与 `repomem drift <repo>`：确保 `PASSED (errors=0)`。
3. **膨胀预警交接**：若 `lint` 报某张卡片超过行数上限（L0/L1 > 120、L2 > 250），在本次局部精简或直接在收尾汇报中给出具体的 `repomem-compact` 后续信号（指明超行卡片），不要把单次同步扩张成全仓大清理。

最后简明汇报：更新了哪些权威卡、纠正或提升了什么结论、以及任何未落盘/待核实/建议 `repomem-compact` 处理的项。
