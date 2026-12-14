# 模块/插件地图

仓库托管插件与独立技能。下表列出当前托管对象。

| 托管对象 | 职责 | 位置 | 入口 | 依赖 |
| --- | --- | --- | --- | --- |
| `ai-project-steward`（v0.1.0，Wenxu） | 项目文档维护、Archify 图表、并行分支交付、发布产物 | `ai-project-steward/` | `ai-project-steward/.codex-plugin/plugin.json` 与 `ai-project-steward/.zcode-plugin/plugin.json`（平台清单）；`ai-project-steward/skills/*/SKILL.md`（能力） | 无外部运行时依赖；内部含 Python 3 脚本 |
| 独立技能 `agent-cast` | 调用本机编程助手出方案、评审、派活或问答，支持 ZCode 和 Kimi Code 双向协作 | `skills/agent-cast/` | `skills/agent-cast/SKILL.md` 与 `skills/agent-cast/cast.py` | Python 3.9+、Git、对应的 CLI，Windows 内置 ZCode 脚本还需 Node.js |

## 其他顶层目录

- `tools/` — 仓库级运维工具：`tools/sync-plugin.py` 把 `ai-project-steward/` 的最新内容统一同步到本机各 AI CLI 宿主（ZCode、Claude Code、Codex、Kimi CLI、共享的 `~/.agents/skills` 技能目录）并逐宿主校验，用法见开发指南。
- `.spec-workflow/` — spec-workflow 的规格/决策/审批存放区，非托管插件。
- `docs/ai/` — 本仓库的 AI 可读文档。

当前托管插件的中文速览：[`docs/ai/modules/ai-project-steward.md`](modules/ai-project-steward.md)。

新增托管插件时在此表增加一行，说明其职责、入口与依赖。仅当某插件存在难以从代码推断的边界、兼容约束或验证要求时，才在 `docs/ai/modules/` 下补充详情。
