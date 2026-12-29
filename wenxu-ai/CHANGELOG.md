# Changelog

All notable changes to AI Project Steward are documented here.

## [Unreleased]

### Added

- 2026-12-29 [无人值守调度](skills/multi-ai/references/automatic.md)在成功或阻塞时复核同一输入根的历史登记。符合清单且已释放的临时条目自动回收，历史结果单列在 `cleanup.history`。

- 2026-12-29 [无人值守调度](skills/multi-ai/references/automatic.md)增加一次性计划标准输入、客户端临时区和回收结果明细。完成与阻塞时都按所有权、回执和内容清单回收，保留未交付成果和异常现场。

- 2026-12-29 [多 AI 任务调度](skills/multi-ai/SKILL.md)支持按依赖和资源占用推荐批次、隔离集成、三级验证和断点续接。原入口新增[无人值守模式](skills/multi-ai/references/automatic.md)，通过 agent-cast 的结构化回执自动换人、审查返修、复验并按清单回收副本。计划读取兼容 UTF-8 BOM，拒绝重复字段。

- 2026-12-27 [项目管理审查](skills/project-code-review/references/project-management.md)补充范围、进度、成本与交付证据的核对方法，记录权限、升级、异步测试和中文发布路径的复验经验。

- Windows one-click `dev.bat` in `scaffold` output: a foreground local debug launcher that streams logs to the double-click window, stops on Ctrl+C or window close, embeds stack-aware commands (`call npm run start`, `java -jar app.jar`, the built executable, foreground `docker compose up`), stays out of the `start.bat`/`stop.bat` PID lifecycle, and keeps the only-create-missing rule with `TODO(project)` markers.
- Subdirectory doc sets for plugin-collection repositories: `project_docs.py --subdir <plugin>` initializes, syncs, and audits a doc set inside a plugin subdirectory; without `--subdir`, `sync` and `audit` also discover and cover every subdirectory doc set marked by `.project-docs.json`, and `impact` filters changed paths to the selected subdirectory.
- Windows one-click `start.bat`/`stop.bat` in `scaffold` output: CRLF line endings, PID-file idempotency, `run.log` output capture, optional `HEALTH_URL` readiness probing, error `pause` for double-click visibility, and `docker compose up/down` for Docker projects.
- `release_artifacts.py scaffold`: generates stack-aware deployment script templates (package/backup/restore/start/stop/upgrade) for exactly the missing files when a repository has no packaging files, records a user-confirmed initial version into `VERSION`, and reports remaining `TODO(project)` markers. `bundle` now scaffolds missing scripts automatically and flags them in its result.
- Versioned tar.gz deployment packaging with a single top-level directory, stack detection, checksums, and package/backup/restore/start/stop/upgrade script contracts.
- Archify-compatible diagram workspaces with typed JSON sources, validated HTML outputs, and receipts.
- Root `CHANGELOG.md` creation and synchronization for managed projects.
- Synchronization that supplements missing baseline documentation.

### Changed

- 2026-12-29 [多 AI 调度](skills/multi-ai/references/automatic.md)默认执行完整计划并返回独立结果目录。只看方案时使用 `--preview`，不调用客户端或清理历史残留。保留 `--run DIR` 指定位置的用法。

- [项目代码审查](skills/project-code-review/SKILL.md)整合工程评分、检查项筛选、横评和复审，插件现有 11 个技能。工作簿从内置规则表取值。复杂开发复用需求澄清结论，持续迭代按证据和预算管理重试。

- 插件更名为 `wenxu-ai`，当时合并为 12 个插件技能，调用统一使用 `wenxu-ai:技能名`，移除并行分支交付技能。

- 面向自主模型收窄技能触发、审批与完成条件：文档维护不自动扩展图表/打包，原生产物与服务部署包分开，常规合并冲突按授权自行分析处理。
- Stop 钩子改为只读、非阻断的文档影响提示，不再调用 sync 自动补文件，不以固定措辞作为完成口令；宿主数据目录可用于提示去重。

- Release package versions are now resolved from the project's authoritative version file or build manifest; conflicting versions block packaging.
- Architecture and flow diagrams now use the `tt-a1i/archify` model instead of Mermaid as the primary format.

### Fixed

- 2026-12-29 [agent-cast](skills/agent-cast/references/extend.md#权限与核验) 修正 Codex、Claude Code 读写权限与 ACP 持久授权，命令行执行失败时拒收残留回复。[深度工程](skills/deep-engineer/SKILL.md) 按实际影响分级，快速请求保留必要验证。恢复自主循环迭代与提示词逻辑审核的 Codex 中文名称、图标和默认提示。

- 2026-12-28 [项目管理审查](skills/project-code-review/SKILL.md)支持按原句提示技能，先选到工作方式复盘时按审查对象转入项目交付核查。补充引用和普通功能开发的排除测试。

- `release_artifacts.py` `bundle`/`collect` resolve the project root before path math, so direct library calls with unresolved Windows paths (e.g. short-form `ADMINI~1` temp roots) no longer crash on `relative_to`.
- `parallel-feature-workflow` no longer leaves per-branch worktree directories behind after integration: `worktree_flow.py` gained a `remove` command that refuses dirty or unmerged worktrees (`--force` only discards a clean one), prunes the `.worktrees` parent once empty, and can also delete the branch ref via `--delete-branch`; the skill now asks the user after integration and cleans worktree plus branch only on confirmation, keeping and reporting anything unresolved.
- Windows 钩子在 Python 内解析插件环境变量，兼容 PowerShell 与 cmd；异常 cwd、非字符串消息、Git 缺失与超时不再导致未捕获异常。新增隔离回归测试。

- ZCode hook startup now uses the cross-compatible `CLAUDE_PLUGIN_ROOT` path variable instead of Codex-only `PLUGIN_ROOT`, with a native ZCode plugin manifest included.
- The `doc_guard.py` Stop hook no longer crashes with exit code 1 when a host feeds it a literal `null` or non-object hook payload; it now passes through with `continue`. Hook JSON output is ASCII-escaped so non-ASCII block reasons survive Windows pipe encoding.
