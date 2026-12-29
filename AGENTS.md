# 仓库规则（AGENTS.md）

## 项目语境

本仓库托管 AI 编程助手插件 `wenxu-ai/`，技能统一维护在 `wenxu-ai/skills/`，具体职责见模块地图。

相关文档：

- 项目概述：`docs/ai/project-overview.md`
- 模块/插件地图：`docs/ai/module-map.md`
- 业务规则：`docs/ai/business-rules.md`
- 开发指南：`docs/ai/development-guide.md`
- 验证：`docs/ai/verification.md`
- 已知问题：`docs/ai/known-issues.md`
- 变更日志：`CHANGELOG.md`

仓库无应用构建链。插件主要使用 Python 3 和 Markdown，部分技能使用 Node.js 脚本。

## 12 个插件技能的使用说明

按用户要的交付结果选择主技能。完整插件使用表中的调用名，按目录安装的宿主使用冒号后的短名。下表链接指向对应技能的实际说明。

| 调用名 | 用途与适用范围 |
| --- | --- |
| [`wenxu-ai:project-code-review`](wenxu-ai/skills/project-code-review/SKILL.md) | 只读核查文件大小、代码行数和拆分方案，也负责工程评分、项目审查、上线评审、整改复审与 Excel 报告。 |
| [`wenxu-ai:deep-engineer`](wenxu-ai/skills/deep-engineer/SKILL.md) | 处理复杂开发、跨模块变更、根因排查和已授权的超长文件拆分，验证原有行为。 |
| [`wenxu-ai:iterate-until-verified`](wenxu-ai/skills/iterate-until-verified/SKILL.md) | 用户要求持续推进、修到通过或断点续做时，管理重试、回归验证和停止条件。 |
| [`wenxu-ai:review-prompt-logic`](wenxu-ai/skills/review-prompt-logic/SKILL.md) | 审核或改写提示词，识别会影响结果的矛盾和歧义，只澄清未决问题。 |
| [`wenxu-ai:perf-100x`](wenxu-ai/skills/perf-100x/SKILL.md) | 通过实测定位延迟、吞吐或资源瓶颈，比较优化前后的性能和正确性。 |
| [`wenxu-ai:project-doc-manager`](wenxu-ai/skills/project-doc-manager/SKILL.md) | 核对代码与文档，按需初始化、同步或审计项目文档和接口说明。 |
| [`wenxu-ai:project-diagrams`](wenxu-ai/skills/project-diagrams/SKILL.md) | 依据仓库证据绘制或维护架构、流程、时序、数据流和生命周期图。 |
| [`wenxu-ai:project-packager`](wenxu-ai/skills/project-packager/SKILL.md) | 检查打包部署流程、构建和校验制品。发布遵守授权范围。 |
| [`wenxu-ai:multi-ai`](wenxu-ai/skills/multi-ai/SKILL.md) | 多助手分工开发默认无人值守，在授权范围内自动分派、失败换人、集成、审查返修、严格验收和安全回收。明确只看方案或暂不执行时才只读预览。 |
| [`wenxu-ai:agent-cast`](wenxu-ai/skills/agent-cast/SKILL.md) | 按用户要求查询模型、分派单项任务或征求独立意见。也负责多助手调度中已获准的跨客户端调用。 |
| [`wenxu-ai:rea-craft`](wenxu-ai/skills/rea-craft/SKILL.md) | 对照获授权的原版软件、界面或行为证据，核实差异并按要求修复。 |
| [`wenxu-ai:work-system-review`](wenxu-ai/skills/work-system-review/SKILL.md) | 审查个人或团队的工作方式，识别重复劳动并设计可验证的改进。 |

“找出超过 500 行的文件，看看怎么拆”由 `project-code-review` 只读处理。“把这个文件按职责拆小并验证”由 `deep-engineer` 实施。沿用项目或用户指定的统计口径，没有约定时以超过 500 个物理行筛选候选。行数本身不授权修改，也不直接扣分。

## 改动前必读

阅读本文件与任务相关文档，先确认根因与受影响范围再修改。保持既有目录语义，不做无关重构。

## 约束

- `wenxu-ai/` 是**已托管的第三方插件内容**：本仓库文档只描述它，除非任务针对该插件本身，否则不要改动其内部，也不要把它当作自有业务模块重构。
- `.spec-workflow/` 是 spec-workflow 元数据工作区，勿随意改动。
- 不编造业务规则。依据本次用户要求与仓库证据修正陈旧事实；只有尚不能判定且影响结果的业务取舍才询问，并继续独立工作。
- 不改变插件公共清单（`wenxu-ai/.codex-plugin/`、`wenxu-ai/.zcode-plugin/` 等）而不评估影响。
- 每次更新技能都要同步 Codex 和 ZCode，分别验证实际启用的副本。插件内技能、脚本或钩子改动后，在仓库根执行 `python3 -X utf8 tools/sync-plugin.py` 和 `python3 -X utf8 tools/sync-plugin.py --check`。任一端缺失、失败或未验证必须单列，不得宣称双端完成。
- 保留任务范围外的用户改动。

## 完成标准（Definition of done）

- 先运行最小相关验证；未运行的部分要明确报告。
- 代码改动后评估文档影响。
- 行为、接口、数据结构、命令、模块边界或持久约束变化时，就地更新相关权威文档；否则简述无影响的原因，不要求固定措辞。普通修复不自动初始化完整文档、图表或发布脚本。
- 已明确要求优化/修复时，必要多文件修改、隔离测试和本地插件更新直接执行，不再审批同一计划；未经授权不提交/推送，不修改宿主钩子信任记录。
