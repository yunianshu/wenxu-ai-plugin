# Module map

| Module | Responsibility | Code location | Entry point | Dependencies |
| --- | --- | --- | --- | --- |
| project-doc-manager | init/sync/impact/audit 被管项目文档基线；支持 `--subdir` 管理插件集合仓库的子目录文档集 | `scripts/project_docs.py` | SKILL.md + CLI init / sync / impact / audit 子命令 | Python 3, git |
| project-diagrams | 管理与校验 Archify 图表工作区 | `scripts/diagram_docs.py` | SKILL.md + CLI | Python 3 |
| project-packager | 探测/收集/审计发布产物；scaffold 部署脚本与 Windows 一键脚本（dev.bat 本地前台调试、start/stop.bat 服务生命周期）；bundle 单顶层 tar.gz | `scripts/release_artifacts.py` | SKILL.md + CLI detect / version / scaffold / collect / bundle / audit 子命令 | Python 3, 目标项目工具链 |
| [`multi-ai`](../../skills/multi-ai/SKILL.md) | 多助手开发的依赖、资源互斥、集成及三级验证，[无人值守执行](../../skills/multi-ai/references/automatic.md)复用 agent-cast | `skills/multi-ai/` | [批次预览与执行入口](../../skills/multi-ai/scripts/ready_batch.py)、[派发与返修](../../skills/multi-ai/scripts/scheduler.py)、[副本核验与回收](../../skills/multi-ai/scripts/staging.py)、[历史残留复核](../../skills/multi-ai/scripts/history_cleanup.py) | 自动执行使用 Python 3.9+、Git、获准的助手和隔离环境 |
| `agent-cast` | 调用本机编程助手出方案、评审、派活或问答，支持 ZCode 和 Kimi Code 双向协作 | `skills/agent-cast/` | `skills/agent-cast/SKILL.md` 与 `skills/agent-cast/cast.py` | Python 3.9+、Git、对应的 CLI，Windows 内置 ZCode 脚本还需 Node.js |
| `work-system-review` | 只读审查工作流程，比较架构，设计一个七天实验 | `skills/work-system-review/` | `skills/work-system-review/SKILL.md` | 已授权的流程和结果证据 |
| `project-code-review` | 文件行数与大小核查、检查项筛选、工程评分与横评、[项目管理与交付审查](../../skills/project-code-review/references/project-management.md)、上线评审和整改复审 | `skills/project-code-review/` | [审查与评分](../../skills/project-code-review/SKILL.md) | [文件检查](../../skills/project-code-review/scripts/check_file_size.py)使用 Python 3，Git 仓库通过 Git 选取文件。评分规则内置，Excel 生成器使用 Node.js 与 @oai/artifact-tool |
| `deep-engineer` | 技术设计、复杂开发、超长文件拆分、根因排查与验证 | `skills/deep-engineer/` | `skills/deep-engineer/SKILL.md` | 随附规格、设计和排查参考资料 |
| `iterate-until-verified` | 统一管理持续执行、失败重试、恢复、整体验收与停止条件 | `skills/iterate-until-verified/` | `skills/iterate-until-verified/SKILL.md` | 按任务使用宿主的验证与等待能力 |
| `perf-100x` | 采集基线、定位瓶颈并验证优化 | `skills/perf-100x/` | `skills/perf-100x/SKILL.md` | 可复测的指标与基准环境 |
| `rea-craft` | 对照授权软件行为并验证差异 | `skills/rea-craft/` | `skills/rea-craft/SKILL.md` | 按场景使用授权证据、REA 或 Craft Anything |
| `review-prompt-logic` | 审核或改写提示词，识别关键需求分歧并按需澄清 | `skills/review-prompt-logic/` | `skills/review-prompt-logic/SKILL.md` | 待审文本及用户提供的约束 |
| skill_prompt（UserPromptSubmit 钩子） | 识别项目管理审查请求，返回技能及专项说明路径，不读取项目或保存提示词 | [脚本](../../scripts/skill_prompt.py) 与 [清单](../../hooks/hooks.json) | 宿主 UserPromptSubmit 事件 | Python 3，插件根环境变量与宿主授权 |
| doc_guard（Stop 钩子） | 只读文档影响提示；异常放行、不阻断、不自动建文档 | `scripts/doc_guard.py` + `hooks/hooks.json` | 宿主 Stop 事件（PLUGIN_ROOT 或 CLAUDE_PLUGIN_ROOT） | Python 3, git |
| 钩子回归 | 隔离验证输入、只读边界、去重及 Windows shell 启动 | `tests/test_doc_guard.py` | unittest discover | Python 3, git；Windows shell 用例仅在 Windows 执行 |
| 平台清单 | 向宿主声明插件名/版本/能力 | `.codex-plugin/plugin.json`、`.zcode-plugin/plugin.json` | 宿主插件加载器 | 无 |

Add detail documents under `docs/ai/modules/` only when a module has non-obvious boundaries, compatibility constraints, or verification requirements.
