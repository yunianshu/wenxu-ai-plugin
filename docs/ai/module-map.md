# 模块/插件地图

插件以平台清单为入口，各项技能及依赖见[插件技能模块地图](../../wenxu-ai/docs/ai/module-map.md)。

| 托管对象 | 职责 | 位置 | 入口 | 依赖 |
| --- | --- | --- | --- | --- |
| 插件 `wenxu-ai` | 项目文档维护、Archify 图表、发布产物 | `wenxu-ai/` | `wenxu-ai/.codex-plugin/plugin.json` 与 `wenxu-ai/.zcode-plugin/plugin.json` | Python 3、Git，生成图表时需要 Node.js 和 Archify，分析部署 YAML 结构时需要 PyYAML |

## 其他顶层目录

- `tools/` — 仓库级运维工具：`tools/sync-plugin.py` 把 `wenxu-ai/` 的最新内容统一同步到本机各 AI CLI 宿主（ZCode、Claude Code、Codex、Kimi CLI、共享的 `~/.agents/skills` 技能目录）并逐宿主校验，用法见开发指南。
- `.spec-workflow/` — spec-workflow 的规格/决策/审批存放区，非托管插件。
- `docs/ai/` — 本仓库的 AI 可读文档。

当前托管插件的中文速览：[`docs/ai/modules/wenxu-ai.md`](modules/wenxu-ai.md)。

新增托管插件时在此表增加一行，说明其职责、入口与依赖。仅当某插件存在难以从代码推断的边界、兼容约束或验证要求时，才在 `docs/ai/modules/` 下补充详情。
