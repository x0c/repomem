---
name: repomem-compact
description: Audit, split, deduplicate, and compress bloated or drifting repository memory docs while preserving every adopted invariant, exception, and routing anchor. Use when repo memory cards exceed line limits, duplicate rules accumulate across domains, retired features pollute active docs, or after major refactors. Do not use for 0-to-1 repository onboarding (use repomem-xray) or capturing a single session's new findings (use repomem-sync).
---

# repomem-compact

对中后期膨胀、重复或漂移的项目记忆卡片做无损减法、拆分与归档，同时确保不误删任何决定 Agent 行为的红线、边界与例外条款。

> 压缩判据、结构化转换表与五项防漂移/反过度压缩检查细则见 [references/compression-guide.md](./references/compression-guide.md)。

## 1. 先用确定性工具诊断，不盲目删改

优先运行 `repomem` CLI（不在 `PATH` 时试同级 `bin/repomem`；均无则用 `wc -l` + `rg` + `git diff` 替代）：

- 运行 `repomem lint <repo>`：直接锁定超行卡片（`capacity_limit`）、死指针（`dead_pointer_*`）、断链（`broken_link`）、孤儿文档（`unregistered_manifest_doc`）与违规命名/残留草稿。
- 运行 `repomem drift <repo>`：锁定长期未同步的 `stale_cards`。
- 若用户只要求“只读审计”，到此输出诊断清单与拆分/去重建议即停止，不改任何文件。

## 2. 卡片级结构减法（动手前读 [compression-guide.md](./references/compression-guide.md)）

按以下优先级处理，每删除或改写一段必须通过**“删掉它是否会改变 Agent 的路由、决策或验证动作”**测试：

1. **超行卡片无损拆分**：单卡逼近或超过上限（L0/L1 ≤ 120、L2 ≤ 250）时，先做形态压缩（长段叙述 → `A → B → C` 调用链 / 决策表 / 单行配置注释）；若仍超行，把跨域复用的技术约束抽成 `docs/mechanisms/<name>.md`，或将已退役功能/历史迁移流水移出活性卡片。
2. **易变事实单一事实源（去重收敛）**：同一阈值、红线或边界在多张卡片重复出现时，只在唯一权威卡保留完整细节，其余卡片提炼为稳定结论或单行指针，避免多点维护漂移。
3. **发现即修不延期**：压缩过程中发现的错误路径、已删类/方法、断裂链接或重复编号，直接对照当前 `HEAD` 源码当场修清；无法靠源码裁决的业务矛盾标 `[INFERRED]` / 待核实并回报用户，绝不猜测。
4. **反过度压缩护栏审计（必查）**：对照改前 diff 逐条复核被删句子，严禁误删四类伪装成普通散文的高价值护栏——**反合理化/反豁免条款**、**防越界范围声明**、**跨规则例外豁免**、**生命周期/并发安全护栏**；同时核对标识符、阈值数字、因果链（`因为 A 所以必须 B`）与可执行验证命令是否被泛化丢失。

## 3. 确定性门禁与停止条件

1. 运行 `repomem manifest <repo>`、`repomem lint <repo> --fix` 与 `repomem drift <repo>`，确认 `PASSED (errors=0)` 且 `stale=0`（兼容非 `repomem` 结构的旧仓则手动核对全部受影响相对链接与代码锚点）。
2. 满足以下任一停止条件即结束交付，不做无休止的二次润色：卡片已达最小 Agent 可用密度（再删会逼着 Agent 回头翻代码）、结构化表格/命令占比 > 80%、或全部门禁已通过且无未解实质缺陷。

最后简明汇报：每张受影响卡片的前后行数变化、拆分/收敛去向、已修异常、以及需用户拍板的未解矛盾。
