# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Add current work under `Unreleased`; create a dated version section only when a release is confirmed.

## [Unreleased]

### Fixed

- 2026-12-29 [无人值守调度](wenxu-ai/skills/multi-ai/references/automatic.md)为派发与验收分配专属临时目录，支持标准输入传入计划。阻塞时回收已核实的临时文件，保留未交付和未确认的工作。Windows 共享冲突按文件身份重新核实并限时重试。

- 2026-12-29 [agent-cast](wenxu-ai/skills/agent-cast/README.md) 按场景设置客户端权限，拒收非零退出进程的残留回复。[deep-engineer](wenxu-ai/skills/deep-engineer/SKILL.md) 保留快速请求中的高风险检查。修复自主循环迭代和提示词逻辑审核在 Codex 中缺少界面信息的问题。

- 2026-12-28 修复[项目管理审查](wenxu-ai/skills/project-code-review/SKILL.md)在同时要求整改和记录经验时漏选的问题，补充原句与反例的双端验证方法。

- 2026-12-16 更新 [agent-cast](wenxu-ai/skills/agent-cast/README.md) `0.1.0+wenxu.4`，基于本仓库 `wenxu.3`。按任务目录收集差异，按仓库根核对快照，失败与告警不再误记成功。修复大差异选模、ACP 只读授权、续聊选模及跨会话回复混入，明确独立副本和复核基线的职责。目录摘要 `4a0fdf82e151`。

- `parallel-feature-workflow` 集成完成后分支 worktree 目录残留：`worktree_flow.py` 新增 `remove` 子命令（拒绝未合并/脏工作区，`--force` 仅限放弃干净工作区，变空 `.worktrees` 父目录一并清理，`--delete-branch` 连分支引用一起删除），技能约定改为完成后先询问用户、确认后才清理目录与分支，新增真实 Git 流程回归测试。

### Changed

- 2026-12-29 [multi-ai](wenxu-ai/skills/multi-ai/references/automatic.md) 默认无人值守执行并严格验收。旧的只读调用需显式添加 `--preview`，原 `--run DIR` 继续指定结果目录。

- 将工程评分并入[项目代码审查](wenxu-ai/skills/project-code-review/SKILL.md)，插件现有 11 个技能。工作簿和对话评分共用规则表，分发时归档可核实的旧评分副本。需求澄清按实际分歧提问，持续修复按证据和预算决定是否继续。

- 插件更名为 `wenxu-ai`，当时合并为 12 个插件技能，调用统一使用 `wenxu-ai:技能名`，移除并行分支交付技能。
- 更新 Codex、ZCode、Claude Code、Kimi 和 OpenCode 的分发与校验配置。

- 2026-12-14 更新 [agent-cast](wenxu-ai/skills/agent-cast/README.md) `0.1.0+wenxu.3`。ZCode 支持指定平台和模型、限定平台自动选模及跨平台按任务选模。预览不发送任务，执行时核对会话选择和本轮回复。目录摘要 `711876895749`。

- 2026-12-14 更新 [agent-cast](wenxu-ai/skills/agent-cast/README.md) `0.1.0+wenxu.2`。派发给其他助手前检查型号、推理深度和已知能力，按平台列出 ZCode 的模型与开关状态，区分配置默认、请求值和本次会话选择。目录摘要 `529f5c7ed1e9`。

- Codex 分发改为同步 CLI 确认的本地插件源并执行官方 plugin add，验证安装版本与完整缓存，修复只复制 Skills 导致钩子仍旧的问题。
- 同步目录不再先递归删除目标，保留额外文件并报告差异。优化项目规则及技能的自主性、澄清、授权与完成边界。

### Added

- 2026-12-29 [无人值守调度](wenxu-ai/skills/multi-ai/references/automatic.md)收尾时复核同项目已登记的历史临时文件及目录，自动回收解除占用且身份、内容不变的条目。新增[跨轮回收测试](tools/tests/test_history_cleanup.py)。

- 2026-12-29 收录 `wenxu-multi-ai`，以 [`wenxu-ai:multi-ai`](wenxu-ai/skills/multi-ai/SKILL.md) 提供多助手开发调度。复用 `agent-cast` 的结构化回执，支持[无人值守执行](wenxu-ai/skills/multi-ai/references/automatic.md)、失败换人、验收与审查返修及按清单回收临时副本。增加[批次检查](tools/tests/test_ready_batch.py)与[调度回归](tools/tests/test_scheduler.py)。

- 2026-12-27 [项目管理审查](wenxu-ai/skills/project-code-review/references/project-management.md)沿用项目审查技能，支持从需求追溯到交付验收，按授权整改并复验。提供管理审查与普通功能开发的分流案例。

- 2026-12-14 收录并扩展 [agent-cast](wenxu-ai/skills/agent-cast/README.md) `0.1.0+wenxu.1`，基于 [上游 d7d6b2b](https://github.com/KKKKhazix/khazix-skills/tree/d7d6b2b20e6372e9be012d57897b7113d49b4f96/agent-cast)，保留 MIT 许可。支持 Windows 自定义目录中的 ZCode、Kimi Code 命令查找和两个宿主的会话识别，修正混合日志中的 JSON 结果解析。11 个文件，目录摘要 `1541dcaab519`。
- `project-packager` 脚手架新增 Windows 本地一键调试脚本 `dev.bat`：前台启动、实时日志流到双击窗口、Ctrl+C/关窗即停，按技术栈生成命令（Node `call npm run start`、JVM `java -jar app.jar`、二进制、Docker 前台 `docker compose up`），不写 `app.pid`、不干扰 `start.bat`/`stop.bat` 的服务生命周期，沿用只补缺失与 `TODO(project)` 契约；另修复 `bundle`/`collect` 直接库调用时未规范项目根导致 Windows 短路径下 `relative_to` 崩溃。
- `tools/sync-plugin.py`：一条命令把 `ai-project-steward/` 最新内容统一同步到本机各宿主（ZCode 插件市场+缓存+注册表、Claude Code 市场+缓存+注册表并自动维护 `.claude-plugin` 清单、Codex/Kimi CLI/共享 `.agents/skills` 技能目录分发），`--check` 只读校验、`--only` 指定宿主，内容变化时自动升构建戳/版本号，并输出逐宿主 PASS/FAIL。
- 初始化 AI 可读项目文档：根 `README.md`、`CHANGELOG.md`、`AGENTS.md` 与 `docs/ai/` 文档集（项目概述、插件地图、业务规则、开发指南、验证、已知问题、图表索引）。
- 初始化 Archify 图表工作区（`docs/ai/diagrams/`）。
