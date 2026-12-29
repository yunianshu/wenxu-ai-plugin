# wenxu-ai-plugin

面向 AI 编程助手的 `wenxu-ai` 插件，包含 12 个技能，覆盖工程协作、开发、工程评分与项目审查、文档、图表和发布。

## 项目概述

技能、脚本、钩子与平台清单统一放在 [wenxu-ai/](wenxu-ai/)，使用同一个插件版本分发。

Codex、ZCode 和 Claude Code 加载完整插件，使用 `wenxu-ai:技能名` 调用。Kimi CLI、Kimi Code 和 OpenCode 从插件源码同步技能目录，使用技能短名，例如 `project-doc-manager`。

### 技能

| 场景 | 技能 | 调用示例 |
| --- | --- | --- |
| 维护项目文档 | [项目文档维护](wenxu-ai/skills/project-doc-manager/SKILL.md) | `$wenxu-ai:project-doc-manager` 审计项目文档和引用。 |
| 更新架构图 | [项目图表](wenxu-ai/skills/project-diagrams/SKILL.md) | `$wenxu-ai:project-diagrams` 更新并验证 Archify 图表。 |
| 交付发布产物 | [项目打包](wenxu-ai/skills/project-packager/SKILL.md) | `$wenxu-ai:project-packager` 检查打包部署流程和发布产物。 |
| 多助手分工开发与集成 | [多 AI 任务调度](wenxu-ai/skills/multi-ai/SKILL.md) | `$wenxu-ai:multi-ai` 先确定接口，再安排前后端并行开发，集成后验收。 |
| 查询模型、单项派活或独立评审 | [agent-cast](wenxu-ai/skills/agent-cast/README.md) | `$wenxu-ai:agent-cast` 让 ZCode 审查改动，再让 Kimi 独立复核。 |
| 审查个人或团队的工作方式 | [工作系统审查](wenxu-ai/skills/work-system-review/SKILL.md) | `$wenxu-ai:work-system-review` 对照近期交付记录，找出重复劳动，只设计一个七天实验。 |
| 文件行数核查、工程评分与项目审查 | [项目代码审查与工程评分](wenxu-ai/skills/project-code-review/SKILL.md) | `$wenxu-ai:project-code-review` 评估本项目，给出可复算的分数、证据覆盖度、风险和整改建议。 |
| 复杂开发与根因排查 | [深度工程](wenxu-ai/skills/deep-engineer/SKILL.md) | `$wenxu-ai:deep-engineer` 按改动复杂度组织规格、实现和验证。 |
| 持续修复与验收 | [自主循环迭代](wenxu-ai/skills/iterate-until-verified/SKILL.md) | `$wenxu-ai:iterate-until-verified` 修复导出并从最终文件读回验证。 |
| 定位和优化性能瓶颈 | [系统性能优化](wenxu-ai/skills/perf-100x/SKILL.md) | `$wenxu-ai:perf-100x` 实测查询瓶颈并验证优化后的结果。 |
| 对照已交付软件 | [原版对照与流程验证](wenxu-ai/skills/rea-craft/SKILL.md) | `$wenxu-ai:rea-craft` 对照原版行为和当前实现，验证授权范围内的差异。 |
| 检查或精简提示词 | [提示词逻辑审核](wenxu-ai/skills/review-prompt-logic/SKILL.md) | `$wenxu-ai:review-prompt-logic` 找出会改变结果的条件冲突。 |

### 工程评分与审查

原 `code-engineering-score` 已合并到 `wenxu-ai:project-code-review`。同一项目快照共用一份证据，按请求决定交付范围。

- **核查超长文件**。请求“找出超过 500 行的源码文件，分析哪些值得拆分”会列出路径、物理行、非空行、字节数和职责依据。用户和项目未指定上限时，超过 500 行只提示复核。若要实际拆分，可用 `$wenxu-ai:deep-engineer` 指定文件与目标，核对改动前后行数并回归测试。详见[核查说明](wenxu-ai/skills/project-code-review/SKILL.md#源码文件大小与行数)。
- **筛选检查项**。请求“列出本项目适用的检查项”会保留全部 48 行并标明适用性，得分留空。
- **评分或横评**。请求“给这个工程打分”直接在对话中返回分数或区间、覆盖度和风险。横向比较先核对评分口径。
- **项目审查与复审**。请求“检查上线风险”会核对关键路径和阻断条件。复审沿用原发现编号，区分修复与补证。
- **[项目管理审查](wenxu-ai/skills/project-code-review/references/project-management.md)**。可以直接说“从项目管理的各个角度，审查当前项目哪些没做好的，进行优化补充，最后形成经验记录在wenxu-ai-plugin的技能里”。由 `project-code-review` 沿原计划核对范围、进度、资源、成本、外部依赖和交付证据。只要求审查时保持只读。
- **Excel 报告**。请求“生成完整的 Excel 审查报告”会交付含检查要点、评分、整改和复验记录的工作簿。依赖及输入格式见[工作簿规范](wenxu-ai/skills/project-code-review/references/report-format.md)。

### 开发协作

多个助手共同交付一个功能时，`multi-ai` 默认[无人值守执行](wenxu-ai/skills/multi-ai/references/automatic.md)，按 STRICT 验收。获准使用其他客户端时，由 [agent-cast 分派单项任务](wenxu-ai/skills/multi-ai/references/skill-routing.md)。协调者管理依赖、写入范围和集成顺序，在授权候选中自动换人、审查返修。只有同一版本的固定检查和独立审查均通过才交付。

只看方案时明确说“只给分工方案，先别执行”。**已有只读脚本调用请加 `--preview`**，省略时完整计划会实际派发。原有 `--run DIR` 仍可指定结果目录。执行收尾时回收已确认的临时副本和客户端缓存，自动复核同一输入根下登记的历史残留。保留未交付成果、未知条目和未确认结束的调用现场。

`review-prompt-logic` 只追问会改变结果且无法从上下文解决的问题。`deep-engineer` 复用已有结论，负责技术设计、实现和验证。要求持续修复或断点续做时，`iterate-until-verified` 统一判断重试和停止条件，遵守已指定的预算。重试需要新证据、新假设或条件变化。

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

从旧版升级时，工具会先核对合并后的技能，再将原版评分技能移出扫描目录并打印备份位置。自定义副本会保留并报告，`--check` 只读。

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
