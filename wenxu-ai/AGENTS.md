# Repository instructions

## Project context

本目录是 wenxu-ai 插件本体，由上层插件集合仓库托管并分发到多个宿主。

- Overview: `docs/ai/project-overview.md`
- Module map: `docs/ai/module-map.md`
- Business rules: `docs/ai/business-rules.md`
- Development: `docs/ai/development-guide.md`
- Verification: `docs/ai/verification.md`
- Known issues: `docs/ai/known-issues.md`
- Changelog: `CHANGELOG.md`

Detected stack: Python 3 (standard library), Markdown skills

## 技能选择

本插件有 12 个技能，完整调用名为 `wenxu-ai:技能短名`。各入口和依赖见[技能模块地图](docs/ai/module-map.md)。按用户需求选择主流程，复用已有证据。

- **查文件大小、行数、工程质量或上线风险**用 [project-code-review](skills/project-code-review/SKILL.md)。只问行数或拆分建议时只读，不自动评分、写报告或改代码。工程评分已包含在此技能内。
- **缩短文件、按职责拆分、复杂开发与排错**用 [deep-engineer](skills/deep-engineer/SKILL.md)。先核对调用方，改动后比较所有受影响文件并回归原入口。需要持续修复或断点恢复时由 `iterate-until-verified` 管理重试，需求歧义按 `review-prompt-logic` 处理。
- **多助手分工开发与集成**由 [multi-ai](skills/multi-ai/SKILL.md) 默认[无人值守执行](skills/multi-ai/references/automatic.md)。在授权范围内自动派发、换人、审查返修、严格验收并按清单回收临时副本。明确只看方案或暂不执行时才只读预览。查询模型、单项派活或征求意见使用 [agent-cast](skills/agent-cast/SKILL.md)，调度中的跨客户端调用也复用它。
- **性能瓶颈**交给 `perf-100x` 做实测。**原版软件差异**用 `rea-craft` 对照行为。**工作流程改进**用 `work-system-review`。
- **项目说明与接口文档**用 `project-doc-manager`。**架构及流程图**用 `project-diagrams`。**构建、部署和制品校验**用 `project-packager`，与单个源文件过长分开处理。

## Before changing code

Read this file and the documents relevant to the task. Confirm the root cause and affected callers before editing. Preserve existing architecture and avoid unrelated refactors.

## Constraints

- `.codex-plugin/` 与 `.zcode-plugin/` 是插件公共清单：改动前必须评估对各宿主加载的影响，并同步上层仓库的统一分发工具。
- 本目录会被整体复制分发到各宿主安装缓存：新增文件会随分发落地，勿放置密钥、缓存或本机私有内容。
- 不编造业务规则；可据用户目标与证据修正陈旧事实，仅对尚不能确定且实质影响行为的业务取舍澄清，继续独立工作。

- 更新技能、脚本或钩子后，使用上层仓库的同步工具分别核验 Codex 和 ZCode。

## Definition of done

- Run the smallest relevant verification first; report anything not run.
- Assess documentation impact after code changes.
- Update the authoritative document when behavior, interfaces, structures, commands, boundaries, or durable constraints change.
- Otherwise briefly explain the lack of documentation impact; no fixed passphrase or unrelated baseline initialization is required.
- 复用会话内已有授权；局部实现调整不触发整份计划的重新审批。验证按影响范围选择，完成原验收后不继续扩大任务。
