# wenxu-ai

## Project overview

`wenxu-ai` 提供 12 个技能，覆盖项目文档、Archify 图表、打包部署、工程评分与代码审查、协作和工程验证。各技能的入口、职责和依赖见[模块地图](docs/ai/module-map.md)。

## Technology

插件源码主要使用 Python 3 和 Markdown。项目代码审查的 Excel 生成器使用 Node.js 和 @oai/artifact-tool。

## Quick start

在 Codex、ZCode 或 Claude Code 中安装并启用插件后，使用完整调用名，例如 `wenxu-ai:project-doc-manager`、`wenxu-ai:project-diagrams` 或 `wenxu-ai:project-packager`。Kimi CLI、Kimi Code 和 OpenCode 使用同步目录中的短名，例如 `project-packager`。

工程评分已并入 [`wenxu-ai:project-code-review`](skills/project-code-review/SKILL.md)。可以只筛选检查项、在对话中打分或横评、审查上线风险、复核整改，也可以要求导出 [Excel 报告](skills/project-code-review/references/report-format.md)。同一快照的评分和审查共用证据。

要求[项目管理审查](skills/project-code-review/references/project-management.md)时，同一技能沿需求编号核对范围、进度、资源、成本、责任、风险和交付验收。仅审查时列出证据与缺口，明确要求优化时在授权范围内整改并复验。

可以直接说“从项目管理的各个角度，审查当前项目哪些没做好的”。支持并启用 `UserPromptSubmit` 的宿主会补充技能提示。Codex 需由用户审阅并信任该钩子才能运行它。钩子未运行时，由模型根据可见技能选择，若先选到工作方式复盘，其说明会引导转入项目管理审查。

要[检查源码文件大小](skills/project-code-review/SKILL.md#源码文件大小与行数)，可以说“列出超过 500 行的源码文件，说明哪些值得拆分，先不修改”。若需实施，指定文件并要求 `wenxu-ai:deep-engineer` 按职责拆分、比较前后行数并验证行为。

开发任务中，`review-prompt-logic` 处理会改变结果的需求分歧。`deep-engineer` 复用已确认的要求，负责设计、实现与验证。持续推进时由 `iterate-until-verified` 根据证据、验收条件和剩余预算决定重试或停止。

要求多个助手分工开发并统一验收时，[`wenxu-ai:multi-ai`](skills/multi-ai/SKILL.md) 默认[无人值守调度](skills/multi-ai/references/automatic.md)。在授权范围内自动派发、失败换人，按检查和审查结果定向返修，严格验收通过后才交付。明确只看方案时使用[只读批次检查](skills/multi-ai/references/execution.md)。查询模型、单项委派和独立评审直接用 [`wenxu-ai:agent-cast`](skills/agent-cast/SKILL.md)。两者配合时按[协作规则](skills/multi-ai/references/skill-routing.md)核对权限和候选版本。

旧的只读调用需加 `--preview`。省略时原批次命令会执行完整计划，自动创建结果目录并返回 `result_dir`，也可用 `--run DIR` 指定位置。一次性计划可以从标准输入读取。结束时自动回收已核实的副本和客户端临时文件，并复核同一输入根的历史登记，在 `cleanup.history` 中报告结果。保留交付文件、运行记录和异常现场，不清理原项目。

在仓库根目录检查文档引用。

```bash
py wenxu-ai/scripts/project_docs.py audit --root .
```

## Project structure

See [`docs/ai/module-map.md`](docs/ai/module-map.md) for module responsibilities, entry points, and dependencies.

## Project documentation

- [Changelog](CHANGELOG.md)
- [Project overview](docs/ai/project-overview.md)
- [Business rules](docs/ai/business-rules.md)
- [Development guide](docs/ai/development-guide.md)
- [Verification](docs/ai/verification.md)
- [Known issues](docs/ai/known-issues.md)
- [Diagram index](docs/ai/diagram-index.md)

## Development conventions

Coding agents and contributors should read [`AGENTS.md`](AGENTS.md) before changing code.
