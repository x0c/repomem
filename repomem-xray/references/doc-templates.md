# repomem 项目记忆契约与 CLI 速查

所有卡片服务于下游 Coding Agent 的渐进式消费：**只写代码里一眼看不出来的东西，信息密度优先于篇幅**。

## 共同硬标准
- **禁止水字数**：不列目录树、不翻译普通 CRUD、不在 L0 堆砌历史流水账。
- **证据分层**：硬红线标 `[FACT]` + 真实 `repo相对路径:行号`（**严禁裸文件名或 `.../` 省略号缩写**）；语义推断标 `[INFERRED]`；文末诚实列出 `已知盲区`。

## 各层路径、职责与行数上限（禁用 `*_GUIDE.md` 与 `.repomem-notes/`）

| 层级与路径 | 行数上限 | 核心职责（只放什么） |
| :--- | :---: | :--- |
| **L0** `AGENTS.md` | ≤ 120 | 一句话定位与骨架、构建/单测命令、3–5 条全仓铁律、纵向域与横向机制路由表、L3 实时查询入口 |
| **L1** `docs/domains/<domain>/overview.md` | ≤ 120 | 域边界与易混淆概念消歧、核心入口/Sink/配对单测锚点、Top 5 红线速览、L2 路由 |
| **L2 纵向** `docs/domains/<domain>/flows.md` | ≤ 250 | Top 核心业务主干、状态机流转、外部动态编排映射、同步/异步事务边界 |
| **L2 纵向** `docs/domains/<domain>/invariants.md` | ≤ 250 | 带 `file:line` 与历史事故根因（可附 commit sha）的业务/并发/幂等/权限红线 + 已知盲区 |
| **L2 纵向** `docs/domains/<domain>/entrypoints.md` | ≤ 250 | 关键 HTTP/RPC/CLI/MQ/定时任务入口、鉴权与入参契约（仅当入口复杂时生成） |
| **L2 纵向** `docs/domains/<domain>/testing.md` | ≤ 250 | 局部运行命令、核心造数/Mock 陷阱与回归验证口径（仅当测试有特殊门槛时生成） |
| **L2 横向** `docs/mechanisms/<name>.md` | ≤ 250 | 触发条件（改什么代码必读）、机制原理与执行顺序（带 `file:line`）、红线踩坑、接入/豁免标准范式 |
| **L2 运维** `docs/runbooks/<name>.md` | ≤ 250 | 面向具体运维/排障/压测场景的可执行步骤与安全红线（按需） |
| **保鲜清单** `docs/.repomem-manifest.json` | — | 由 `repomem manifest <repo>` 自动生成，记录 `base_commit` 与每张卡的 `watched_paths`、`key_symbols` |
| **L3 实时层** | 不落盘 | 函数级调用链与临时影响面，留待下游用 `repomem trace` / `rg` 实时查询 |

## `repomem` CLI 子命令速查
- `repomem scout <repo>`：一键高维测绘（`preflight + inventory + domains + 入口样本 + 全仓高熵考古`）。
- `repomem preflight <repo> [--write-cbmignore]` / `inventory <repo>` / `domains <repo>`：按需单项测绘。
- `repomem archaeology <repo> --domain <stem[,stem2]>`（或 `--mechanism <name>` / `--path <dir>`）：单域/机制的 `fix_heavy`、Revert、去噪共变、警示注释与结构普查。
- `repomem trace <repo> --symbol <Symbol>`：单符号干净调用骨架、持久化 Sink 与配对单测。
- `repomem manifest <repo>`：扫描 `docs/**/*.md` 自动生成/刷新 `docs/.repomem-manifest.json`。
- `repomem lint <repo> --fix` / `repomem drift <repo>`：硬门禁自动修复校验与增量漂移检测。

## `repomem lint` 确定性门禁清单
1. **行数上限**：L0 ≤ 120，L1 ≤ 120，L2 ≤ 250。
2. **指针可达性（带/不带反引号全检）**：所有 `path:line` 必须是从 repo 根目录起的完整相对路径、文件存在且行号不越界；`--fix` 自动原地补全唯一候选简写路径。
3. **相对链接有效**：Markdown 内相对链接必须指向存在文件。
4. **证据标签**：`invariants.md` 必须显式包含 `[FACT]` / `[INFERRED]` 标记。
5. **清单双向一致**：manifest 中每张卡必须在磁盘存在，且磁盘上每篇 `docs/**/*.md` 必须登记在 manifest 中。
6. **命名与卫生**：拦截残留的 `.repomem-notes/` / `.xray-notes/` 与模糊的 `*_GUIDE.md` 命名。
