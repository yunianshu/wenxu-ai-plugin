# wenxu-ai-plugin

面向 AI 编程助手的 `wenxu-ai` 插件，包含 12 个技能，覆盖工程协作、开发与评审、项目文档、图表和发布。

## 项目概述

技能、脚本、钩子与平台清单统一放在 [wenxu-ai/](wenxu-ai/)，使用同一个插件版本分发。

Codex、ZCode 和 Claude Code 加载完整插件，使用 `wenxu-ai:技能名` 调用。Kimi CLI、Kimi Code 和 OpenCode 从插件源码同步技能目录，使用技能短名，例如 `project-doc-manager`。

### 技能

| 场景 | 技能 | 调用示例 |
| --- | --- | --- |
| 维护项目文档 | [项目文档维护](wenxu-ai/skills/project-doc-manager/SKILL.md) | `$wenxu-ai:project-doc-manager` 审计项目文档和引用。 |
| 更新架构图 | [项目图表](wenxu-ai/skills/project-diagrams/SKILL.md) | `$wenxu-ai:project-diagrams` 更新并验证 Archify 图表。 |
| 交付发布产物 | [项目打包](wenxu-ai/skills/project-packager/SKILL.md) | `$wenxu-ai:project-packager` 检查打包部署流程和发布产物。 |
| 多个编程助手协作 | [agent-cast](wenxu-ai/skills/agent-cast/README.md) | `$wenxu-ai:agent-cast` 让 ZCode 审查改动，再让 Kimi 独立复核。 |
| 审查个人或团队的工作方式 | [工作系统审查](wenxu-ai/skills/work-system-review/SKILL.md) | `$wenxu-ai:work-system-review` 对照近期交付记录，找出重复劳动，只设计一个七天实验。 |
| 判断软件工程质量和证据覆盖度 | [代码工程评分](wenxu-ai/skills/code-engineering-score/SKILL.md) | `$wenxu-ai:code-engineering-score` 评估当前工程，给出可复算分数、风险和待补证项。 |
| 交付项目审查报告 | [项目代码审查](wenxu-ai/skills/project-code-review/SKILL.md) | `$wenxu-ai:project-code-review` 审查本项目并生成包含检查要点、评分与整改清单的 Excel。 |
| 复杂开发与根因排查 | [深度工程](wenxu-ai/skills/deep-engineer/SKILL.md) | `$wenxu-ai:deep-engineer` 按改动复杂度组织规格、实现和验证。 |
| 持续修复与验收 | [自主循环迭代](wenxu-ai/skills/iterate-until-verified/SKILL.md) | `$wenxu-ai:iterate-until-verified` 修复导出并从最终文件读回验证。 |
| 定位和优化性能瓶颈 | [系统性能优化](wenxu-ai/skills/perf-100x/SKILL.md) | `$wenxu-ai:perf-100x` 实测查询瓶颈并验证优化后的结果。 |
| 对照已交付软件 | [原版对照与流程验证](wenxu-ai/skills/rea-craft/SKILL.md) | `$wenxu-ai:rea-craft` 对照原版行为和当前实现，验证授权范围内的差异。 |
| 检查或精简提示词 | [提示词逻辑审核](wenxu-ai/skills/review-prompt-logic/SKILL.md) | `$wenxu-ai:review-prompt-logic` 找出会改变结果的条件冲突。 |

项目代码审查复用代码工程评分的规则。只要评分时可单独使用评分技能。工作系统审查默认只读，聚焦流程、决策和投入产出。

## 目录结构

- `wenxu-ai/` — 已托管的插件内容（第三方插件，默认不应改动其内部）
- `wenxu-ai/skills/` — 技能源码、参考资料、脚本和评估用例
- `tools/` — 插件分发与校验工具
- `.spec-workflow/` — spec-workflow 元数据工作区
- `docs/ai/` — AI 可读项目文档（入口见[模块/插件地图](docs/ai/module-map.md)）
- `AGENTS.md` — 给改动仓库内容的 agent / 贡献者的规则

## 快速开始

按[本地分发指南](docs/ai/development-guide.md#插件本地分发)在宿主中登记并安装插件后，在仓库根目录同步和复核 Codex、ZCode。

```powershell
python3 -X utf8 tools/sync-plugin.py
python3 -X utf8 tools/sync-plugin.py --check
```

同步其他宿主时，在上述命令中追加 `--only codex,zcode,claude,kimi,kimi-code,opencode`。Claude Code 需启用插件后才能在常规会话中调用技能。

修改前先读 [`AGENTS.md`](AGENTS.md) 与[项目概述](docs/ai/project-overview.md)。版本变更见[变更日志](CHANGELOG.md)。

## 项目文档

- [插件 wenxu-ai 中文说明](docs/ai/modules/wenxu-ai.md)
- [项目概述](docs/ai/project-overview.md)
- [模块/插件地图](docs/ai/module-map.md)
- [业务规则](docs/ai/business-rules.md)
- [开发指南](docs/ai/development-guide.md)
- [验证](docs/ai/verification.md)
- [已知问题](docs/ai/known-issues.md)
- [图表索引](docs/ai/diagram-index.md)
- [变更日志](CHANGELOG.md)

## 开发约定

改动代码的 agent 与贡献者请先阅读 [`AGENTS.md`](AGENTS.md)。
