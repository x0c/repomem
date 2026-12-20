# repomem

[English README](README.md)

**给你的编程 Agent 装上真正的工程记忆——而不是又一堆迅速过时的 Markdown 垃圾场。**

每次把 AI 编程 Agent 丢进一个严肃的业务仓库，你都在重复交一笔昂贵的"失忆税"：它盲目 grep 几百个文件、狂烧几万 token 重新理解架构、编造根本不存在的行号、踩破没人写在纸上的业务红线——然后会话一关，全部清零。

`repomem` 用一套简洁、语言无关的工具链，打通**代码仓库记忆的全生命周期**：

- **0 → 1 逆向建档**：把陌生大仓库蒸馏成高密度、渐进式披露的记忆层（`AGENTS.md` + `docs/domains/**`）。
- **会话中持续沉淀**：开发过程中把架构决策、用户纠偏、排障弯路和高频问答实时同步回仓库。
- **中后期无损治理**：拆分膨胀卡片、去重合并、清理过期内容，同时严防 LLM "过度压缩"抹掉真正救命的坑点。
- **确定性门禁校验**：纯 Python 3 标准库 CLI 兜底——**零外部依赖、零框架适配器、零幻觉 `file:line` 指针**。

---

## 为什么需要 `repomem`？

市面上大多数 "Agent 文档方案" 都死在同一个坑里：

1. **巨无霸 `AGENTS.md`**：一口气塞满目录树和废话，上下文瞬间爆炸，迭代两周就全面过期，关键红线被淹没在噪音里。
2. **纯提示词 Skill**：只能礼貌地恳求模型"请核对行号""保持整洁"，模型一偷懒就全线失守，毫无确定性约束。

`repomem` 的解法是：**3 个正交 Agent Skill + 1 个确定性 CLI 引擎**：

| 核心痛点 | `repomem` 如何解决 |
| :--- | :--- |
| Agent 每次开工都要狂烧 60%+ token 盲搜仓库 | 渐进式披露路由（`AGENTS.md` → `docs/domains/<domain>/`），按任务精准加载最小切片 |
| 行号幻觉、路径写错、文档悄悄失效 | `repomem lint` 确定性拦截失效路径、越界行号、未反引号化的错误指针与孤儿文档 |
| 代码改了几轮，文档却停在三个月前 | `docs/.repomem-manifest.json` 精确追踪每张卡片的 `watched_paths` 与 `last_verified_sha`，`repomem drift` 一眼列出哪些过期 |
| 隐性业务规则和历史雷区反复踩坑 | `repomem archaeology` 自动挖掘 Git 回滚记录、高频修复热点、隐性共变文件对与警示注释，直接沉淀进 `invariants.md` |
| 文档瘦身时把关键踩坑记录顺手压缩没了 | `repomem-compact` 内置反过度压缩守卫，严禁删除已验证的不变量、业务红线与源码锚点 |

---

## 跨语言真实生产仓库实测

在 **4 个不同技术栈的真实生产仓库**上完成对照与盲测（非玩具项目，非 cherry-pick）：

| 仓库类型 | 规模 | 实测效果 |
| :--- | :--- | :--- |
| **Go Monorepo** | 1,786 个文件 | 任务完成率 **`0% → 100%`** · LLM 轮次 **`-50% ~ -78%`** · 总输入 Token **`-68% ~ -70%`** · 非缓存输入 Token **`-75%`** |
| **Java 多模块 PaaS** | 8,032 个文件 | **`0`** 行号幻觉 · 独立挖出动态分表、PostgreSQL 冲突重试、隔离规则与 Outbox 不变量 |
| **Vue 3 + TypeScript 微前端** | 多应用工作区 | 总耗时 **`-46.3%`** · 工具调用次数 **`-55.9%`** · 总输入 Token **`-51.4%`** |
| **C# / .NET 6 支付中心** | 2,861 个文件 · 33 个 `.csproj` · 近乎零文档 | 预验证 Git 历史雷区召回率 **`9/9 (100%)`** · **`10/10`** 精确 `file:line` 抽检通过 · 额外挖出 **`7+`** 条真实生产安全与一致性红线（`lint PASSED`，`drift 23/23 fresh`） |

> **盲测亮点：** 在一个几乎零文档的 2,861 文件支付中心仓库里，`repomem` 不只是概括目录结构——它直接从 Git 历史里精准召回了 100% 的预验证雷区，还额外揪出了 7 条以上真实的并发与安全红线，并且所有源码指针抽检 10/10 精确命中。

---

## 全生命周期架构：3 个 Skill + 1 个 CLI

```text
  0 → 1 逆向建档              日常开发沉淀                中后期无损治理
  ┌──────────────┐           ┌──────────────────┐          ┌───────────────────────┐
  │ repomem-xray │ ────────► │   repomem-sync   │ ───────► │    repomem-compact    │
  │ 逆向建模与    │           │ 捕获决策、纠偏    │          │ 拆分、去重、退役      │
  │ drift 增量刷新│ ◄──────── │ 与排障踩坑       │          │ + 反过度压缩守卫      │
  └──────┬───────┘           └────────┬─────────┘          └───────────┬───────────┘
         │                            │                                │
         └────────────────────────────┼────────────────────────────────┘
                                      ▼
                    ┌───────────────────────────────────┐
                    │   repomem CLI（纯 Python 3）      │
                    │  scout · inventory · domains      │
                    │  trace · archaeology · manifest   │
                    │  drift · lint --fix               │
                    └───────────────────────────────────┘
```

| 组件 | 生命周期阶段 | 核心职责 |
| :--- | :--- | :--- |
| **`repomem-xray`** | **0 → 1 建档与增量刷新** | 结合 Git 变更情报、隐性共变聚类与真实 `file:line` 锚点，把陌生/大型仓库沉淀为渐进式披露记忆卡片；后续配合 `repomem drift` 只复核过期或未核验的卡片，不必全仓重建。 |
| **`repomem-sync`** | **会话中 / 结束前沉淀** | 趁上下文还热，把架构决策、用户纠偏、排障弯路和高频问答写回对应卡片；内置并发编辑防护，更新后先登记、检查格式，再对实际复核的卡片记录源码证据。 |
| **`repomem-compact`** | **中后期文档治理** | 拆分超长卡片、合并重复规则、退役过时内容；内置反过度压缩守卫，严禁抹除已验证的不变量、业务红线或源码指针。 |
| **`repomem` CLI** | **确定性底层引擎** | 纯 Python 3 标准库 CLI。负责盘点、Git 考古、清单追踪、漂移检测以及 `file:line` / 链接 / 卫生门禁校验——零外部依赖，有 Python 3.9+ 就能跑。 |

---

## 快速开始

### 1. 安装 Agent Skills

支持 Claude Code、Codex、Cursor、Windsurf、Pi 等所有兼容 Skills 规范的编程 Agent：

```bash
npx skills add x0c/repomem -g
```

或按需安装：

```bash
npx skills add x0c/repomem -g --skill repomem-xray repomem-sync repomem-compact
```

### 2. 将 `repomem` CLI 加入 `PATH`

通过 HTTPS 克隆（无需 SSH 密钥）并软链 `bin/repomem`（仅需 Python 3.9+，零 `pip install`）：

```bash
git clone https://github.com/x0c/repomem ~/.local/share/repomem
mkdir -p ~/.local/bin
ln -sf ~/.local/share/repomem/bin/repomem ~/.local/bin/repomem
repomem --version
```

或者在克隆后使用 `uv` / `pipx` 安装为独立 CLI：

```bash
uv tool install ~/.local/share/repomem   # 或：pipx install ~/.local/share/repomem
```

> **提示：** 即使不装 CLI，3 个 Skill 也能降级使用 `rg` + `git log` 工作；安装 CLI 后可解锁确定性的 `manifest`、`lint --fix` 与 `drift` 校验。

---

## 前 60 秒上手

你**不需要**背诵任何 CLI 子命令——直接**用自然语言告诉你的编程 Agent**，它会在底层自动调用 `repomem`：

- **接手陌生仓库（`repomem-xray`）：**
  > "用 `repomem-xray` 给这个项目建立仓库记忆。"
- **合并代码后刷新过期记忆（`repomem-xray`）：**
  > "检查一下仓库记忆有没有漂移，只刷新过期的卡片。"
- **沉淀决策与排障踩坑（`repomem-sync`）：**
  > "运行 `repomem-sync`，把今天拍板的架构决策和根因沉淀下来。"
- **给膨胀文档瘦身（`repomem-compact`）：**
  > "运行 `repomem-compact`，拆分超长卡片并去重合并规则。"

Agent 完成后，`repomem lint --fix` 会自动核验所有 `file:line` 指针、相对链接与清单记录：

```text
# lint: PASSED (docs=12 errors=0 warnings=0)
  - [OK] L0 AGENTS.md (68/120 lines)
  - [OK] L1 docs/domains/order/overview.md (74/120 lines)
```

---

## 记忆分层：渐进式披露结构

```text
repo-root/
├── AGENTS.md                       # Tier-0 路由入口：边界、构建/测试命令、各业务域索引
├── CLAUDE.md                       # 可选 @AGENTS.md 垫片或软链
└── docs/
    ├── .repomem-manifest.json      # 机器维护的卡片清单（watched_paths 与 last_verified_sha）
    └── domains/
        └── <domain>/
            ├── overview.md         # 域入口、状态机与关键依赖
            ├── flows.md            # 核心端到端调用链与已验证的 file:line 锚点
            └── invariants.md       # 非显性业务规则、红线与历史雷区
```

Agent 开工时**只读 `AGENTS.md`**（约百行），按需跳转到当前任务对应的那一张域卡片，再对照相应的 `path/to/file:line` 源码指针。格式检查和内容核验应分开。

---

## CLI 命令速查

所有命令的 `[repo]` 参数默认指向 `.`（当前目录），默认输出紧凑文本（加 `--format json` 可输出结构化 JSON）。

### 核心工作流

| 命令 | 作用 |
| :--- | :--- |
| `repomem scout [repo]` | 一次快扫：前置状态、目录盘点、推荐业务域分组、入口采样、考古和有预算的文件批次 |
| `repomem manifest [repo] [--dry-run]` | 扫描 `docs/**/*.md` 源码指针并生成/更新 `docs/.repomem-manifest.json`（`--dry-run` 仅预览不落盘） |
| `repomem verify [repo] --card docs/card.md --anchor path.ts:42=Symbol` | 对照已提交源码核验单张卡片；每个指针传一个 `--anchor` |
| `repomem drift [repo]` | 检查提交、暂存区及工作区，区分新鲜、陈旧和未核验 |
| `repomem lint [repo] [--fix]` | 校验 L0/L1/L2 行数上限、`file:line` 指针、Markdown 链接、清单双向一致性与卫生门禁（`--fix` 自动补全唯一短文件名） |

### 深度侦察（Agent 按需调用）

| 命令 | 作用 |
| :--- | :--- |
| `repomem preflight [repo] [--write-cbmignore]` | 检查 >2MB 非源码大文件、`.cbmignore`、可选 `codebase-memory-mcp` 状态与构建骨架 |
| `repomem inventory [repo]` | 识别模块根目录、结构分桶、注解/装饰器频次及生产/测试代码分布 |
| `repomem domains [repo]` | 基于命名与 Git 共变亲和度（Union-Find）将仓库聚类为业务域 |
| `repomem trace [repo] --symbol <标识符或问题>` | 返回排序后的源码片段，明确提示歧义或无命中；精确标识符可选用 CBM 调用证据 |
| `repomem archaeology [repo] [--domain <stem> \| --mechanism <name> \| --path <dir>]` | 挖掘 Git 历史中的高频修复热点、回滚记录、隐性共变文件对与警示注释 |

> **迁移**：仍可读取旧版 `docs/.xray-manifest.json`。`manifest` 只登记卡片，不推进单卡验证提交。带日期但没有显式锚点证明的旧卡会标为未核验；源码确已变化的旧卡仍可判为陈旧。

`verify` 要求给同一张卡的每个源码指针提供准确的标识符，提交后的源码与工作区必须一致。它只证明对应位置确有该标识符；文档结论仍须人或 Agent 复核。没有直接源码锚点的目录卡可保留为未核验。`drift` 在陈旧、未核验或无法读取证据时退出 1，不能将格式检查通过当作内容已核验。

**怎么读 trace 的结果。** 无 CBM 时优先找声明并给出源码位置，不用首个同名文件代替声明。整句问题可以返回基于关键词的线索，不能据此断言完整调用链。遇到无命中，换成准确标识符或代码里出现的 2–3 个关键词；先确认扫描上限，再判断是否能排除整个仓库。


---

## 设计原则

- **原生语言无关**：不写死任何框架适配器，通吃 Go、Java、TypeScript/Vue、C#/.NET、Python 及多语言 Monorepo。
- **能用代码卡死，绝不靠提示词祈祷**：机械校验交给确定性 Python CLI，LLM 只做高价值推理。
- **高信噪比、拒绝注水**：每一行都要有信息密度，历史雷区和业务不变量永远排在目录清单前面。
- **单仓安全隔离**：内置守卫防止跨仓库串台，自动拦截遗留草稿与命名污染。

## 开源协议

[MITNC-1.0](LICENSE)
