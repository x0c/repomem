# repomem

[English README](README.md)

**语言无关的代码仓库记忆 CLI 与 Agent Skills 套件**，适用于 Claude Code、Codex、Cursor、Windsurf、Pi 等编程 Agent。

`repomem` 将陌生代码库转化为经过验证的渐进式披露记忆层（`AGENTS.md` + `docs/domains/**` + `docs/.repomem-manifest.json`），在日常开发中持续同步决策与踩坑记录，并在项目中后期进行结构化治理——**零外部 Python 依赖**，**零框架专用适配器**。

## 三个正交 Skill + 一个确定性 CLI

| 组件 | 生命周期阶段 | 核心职责 |
| :--- | :--- | :--- |
| **`repomem-xray`** | **0 → 1 逆向建档与增量刷新** | 基于 Git 变更情报、隐性共变聚类与真实 `file:line` 锚点，将陌生或大型仓库沉淀为渐进式披露记忆卡片（`AGENTS.md`、`docs/domains/**`）；后续通过 `repomem drift` 增量刷新过期卡片。 |
| **`repomem-sync`** | **会话中 / 结束前沉淀** | 捕获开发过程中的架构决策、用户纠偏、排障弯路与高频问答；内置并发修改防冲突守卫，每次写入后以 `repomem manifest` + `repomem lint --fix` 闭环校验。 |
| **`repomem-compact`** | **中后期文档治理** | 拆分超长卡片、合并重复规则、清理过时内容；内置反过度压缩守卫，严禁抹除已验证的不变量、业务红线或 `file:line` 源码指针。 |
| **`repomem` CLI** | **确定性底层引擎** | 纯 Python 3 标准库 CLI（9 个子命令），负责所有机械化的盘点、Git 考古、清单追踪、漂移检测以及 `file:line` / 链接 / 卫生检查。 |

## 快速开始

### 1. 安装 Agent Skills

使用 Skills CLI 一键全局安装三个 Skill：

```bash
npx skills add x0c/repomem -g
```

或按需选择安装：

```bash
npx skills add x0c/repomem -g --skill repomem-xray repomem-sync repomem-compact
```

### 2. 将 `repomem` CLI 加入 `PATH`

通过 HTTPS 克隆本仓库（无需配置 SSH key）并软链 `bin/repomem`（仅需 Python 3.9+，无需 `pip install`）：

```bash
git clone https://github.com/x0c/repomem ~/.local/share/repomem
mkdir -p ~/.local/bin
ln -sf ~/.local/share/repomem/bin/repomem ~/.local/bin/repomem
repomem --version
```

也可以在克隆后使用 `uv` / `pipx` 安装为独立 CLI：

```bash
uv tool install ~/.local/share/repomem   # 或：pipx install ~/.local/share/repomem
```

> **说明**：即使未安装 CLI，三个 Skill 也会自动降级为 `rg` + `git log` 工作；安装 CLI 后可开启确定性的 `manifest`、`lint --fix` 与 `drift` 自动门禁。

## 60 秒上手

你**不需要**手敲下面的 CLI 子命令——**直接用自然语言对你的编程 Agent 提需求**，Agent 会在底层自动调用 `repomem`：

- **给陌生仓库建立项目记忆（`repomem-xray`）：**
  > “用 `repomem-xray` 给这个仓库建立项目记忆。”
- **合入代码后检查并增量刷新过期卡片（`repomem-xray`）：**
  > “检查一下项目记忆有没有漂移，只刷新过期卡片。”
- **沉淀本次会话的决策与排障结论（`repomem-sync`）：**
  > “用 `repomem-sync` 把今天拍板的方案和排障根因记进权威卡片。”
- **给膨胀的文档瘦身拆分（`repomem-compact`）：**
  > “用 `repomem-compact` 审计并拆分超行卡片，去掉重复规则。”

完成后，Agent 会通过 `repomem lint --fix` 校验每一条 `file:line` 锚点、相对链接与清单一致性：

```text
# lint: PASSED (docs=12 errors=0 warnings=0)
  - [OK] L0 AGENTS.md (68/120 lines)
  - [OK] L1 docs/domains/order/overview.md (74/120 lines)
```

## 架构：渐进式披露记忆层

```text
repo-root/
├── AGENTS.md                       # Tier-0 导航入口：关键边界、构建/测试命令、各业务域卡片索引
├── CLAUDE.md                       # 可选软链或 @AGENTS.md 垫片
└── docs/
    ├── .repomem-manifest.json      # 机器维护的卡片清单（watched_paths 与 last_verified_sha）
    └── domains/
        └── <domain>/
            ├── overview.md         # 域入口、状态机与关键依赖
            ├── flows.md            # 核心端到端调用链与已验证的 file:line 锚点
            └── invariants.md       # 非显性业务规则、并发/安全红线与历史雷区
```

每条事实陈述都锚定到仓库相对路径的 `path/to/file:line`。`repomem lint` 会自动拦截失效路径、越界行号、漏登记的孤儿文档以及残留的临时草稿目录。

## CLI 命令速查

所有子命令的 `[repo]` 默认均为当前目录 `.`，默认输出紧凑文本（加 `--format json` 获取结构化 JSON）。

### 核心工作流

| 命令 | 作用 |
| :--- | :--- |
| `repomem scout [repo]` | 一次快扫：前置状态、目录盘点、推荐业务域分组、入口采样与全仓高熵考古 |
| `repomem manifest [repo] [--dry-run]` | 扫描 `docs/**/*.md` 源码指针并生成/更新 `docs/.repomem-manifest.json`（`--dry-run` 仅预览不落盘） |
| `repomem drift [repo]` | 对比每张卡片的 `watched_paths` 与 `last_verified_sha`，列出过期与新鲜卡片 |
| `repomem lint [repo] [--fix]` | 校验 L0/L1/L2 行数上限、`file:line` 指针、Markdown 链接、清单双向一致性与卫生门禁（`--fix` 自动补全唯一短文件名） |

### 深度测绘（由 Agent 按需调用）

| 命令 | 作用 |
| :--- | :--- |
| `repomem preflight [repo] [--write-cbmignore]` | 检查 >2MB 非源码文件、`.cbmignore`、可选 `codebase-memory-mcp` 状态与构建骨架 |
| `repomem inventory [repo]` | 识别模块根目录、结构桶、注解/属性频次及生产/测试代码分布 |
| `repomem domains [repo]` | 基于命名与 Git 共变亲和度（Union-Find）将仓库聚类为业务域 |
| `repomem trace [repo] --symbol <Symbol>` | 定位单符号的过滤调用骨架、持久化 Sink 与配对单测 |
| `repomem archaeology [repo] [--domain <stem> \| --mechanism <name> \| --path <dir>]` | 挖掘 Git 历史中的高频修复热点、回滚记录、隐性共变文件对与警示注释 |

> **向后兼容**：若仓库尚无 `docs/.repomem-manifest.json`，`repomem drift` 与 `repomem lint` 会自动兼容读取旧版 `docs/.xray-manifest.json`；运行 `repomem manifest` 即可无损迁移至 `docs/.repomem-manifest.json`。

## 跨语言真实仓库实测数据

在 4 种不同技术栈的真实生产仓库上进行了盲测与对照评估：

| 仓库类型 | 规模 | 实测效果 |
| :--- | :--- | :--- |
| **Go Monorepo** | 1,786 个文件 | 任务完成率 `0% → 100%`；LLM 轮次 `-50% ~ -78%`；总输入 Token `-68% ~ -70%`；非缓存输入 Token `-75%` |
| **Java 多模块 PaaS** | 8,032 个文件 | `0` 行号幻觉；独立挖出动态分表、PostgreSQL 冲突重试、隔离规则与 Outbox 不变量 |
| **Vue 3 + TypeScript 微前端** | 多应用工作区 | 总耗时 `-46.3%`；工具调用次数 `-55.9%`；总输入 Token `-51.4%` |
| **C# / .NET 6 支付中心** | 2,861 个文件、33 个 `.csproj`、近乎零文档 | 预验证 Git 历史雷区召回率 `9/9 (100%)`；`10/10` 精确 `file:line` 抽检通过；额外挖出 7+ 条生产安全与一致性红线（`lint PASSED`，`drift 23/23 fresh`） |

## 开源协议

[MIT](LICENSE)
