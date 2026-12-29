# 验证

## 最小相关检查

```powershell
python3 -X utf8 -B -m unittest discover -s "wenxu-ai/tests" -v
python3 -X utf8 -B -m unittest discover -s "tools/tests" -v
python3 -X utf8 "wenxu-ai/scripts/project_docs.py" audit --root .
```

钩子测试使用真实临时 Git 仓库和等价宿主 payload；覆盖异常输入、中文空格路径、只读性、非阻断输出、去重及子进程错误。worktree 测试在真实 Git 仓库上走 create→commit→merge→remove 全流程，断言已合并分支的空间目录被删除、变空父目录被清理、`--delete-branch` 连分支引用一起删除、脏工作区与未合并分支被拒绝且默认分支引用保留。Windows 下还执行清单中的 PowerShell、pwsh 和 cmd 启动命令。

## 技能留档与场景

- [项目管理审查案例](../../wenxu-ai/skills/project-code-review/evals/evals.json)覆盖只读审查、明确要求整改、成本缺证、制品路径与普通产品开发的分流。核对是否区分计划、实际验证和签收，授权整改时复验实际入口。仅验证文件与元数据不能证明自然语言请求会自动命中。
- 用 `python3 -X utf8 -B -m unittest discover -s wenxu-ai/tests -p test_project_review_prompt.py -v` 检查清单命令。同步后在 Codex 和 ZCode 各开新会话，在只读示例项目逐字提交案例 5，不附加技能名或选择提示。检查工具记录是否实际加载 `project-code-review/SKILL.md` 和 `references/project-management.md`，记录直接选中、从工作方式复盘转入及钩子信任状态。案例 4 和 6 分别验证产品开发和只解释引用时不启动审查。注册成功、提示出现和回答提到技能名均不足以证明已使用技能。

- 对照[模块地图](module-map.md)检查插件技能的目录名、SKILL.md 名称、界面提示中的技能名与本地引用。分发后按路径核实有效副本数，保留其他宿主所需文件。对有界面配置的技能，另查 Codex 的 skills/list 是否读到中文名称、默认提示和声明的图标。技能已启用时也可能缺少界面信息。
- 在仓库根运行 `python3 -X utf8 -B -m unittest discover -s tools/tests -p test_ready_batch.py -v`。用[调度协议](../../wenxu-ai/skills/multi-ai/references/execution.md)里的计划和 `--preview` 检查依赖和集成顺序，覆盖异常占用、路径冲突、独占资源、并发上限、重复字段和只读输出。同步后在两端新会话核对[调度案例](../../wenxu-ai/skills/multi-ai/evals/evals.json)的命中与排除。多助手开发默认无人值守，只看方案时不发送任务，单项审查走 agent-cast。
- 在仓库根运行 `python3 -X utf8 -B -m unittest tools.tests.test_ready_batch tools.tests.test_scheduler tools.tests.test_agent_cast tools.tests.test_history_cleanup`。覆盖结构化回执、失败换人、独立审查、按文件返修、下游重算、超时、预算和安全清理。[跨轮清理用例](../../tools/tests/test_history_cleanup.py)核实占用释放后只回收一次，保护其他输入根、已改动文件、未交付成果及无法核验的记录。按[无人值守协议](../../wenxu-ai/skills/multi-ai/references/automatic.md)另做获准的真实客户端验证，检查失败与通过版本的摘要、返修范围、回收结果及原始输入。区分注入故障、模拟客户端与实际模型行为。
- 临时联调通过标准输入传入计划，直接指定保留结果的目录。核对工作、审查和验收子进程使用独立临时区，成功和阻塞两条路径都回收已确认的临时文件。覆盖短时占用、内容被替换、未知文件、硬链接、未交付成果和超时现场，逐项比对清理记录与磁盘实际残留。
- 在仓库根目录运行 `python3 -X utf8 -B -m unittest discover -s tools/tests -p 'test_agent_cast.py' -v`。临时 Git 仓库验证子目录差异与整仓快照。模拟调用覆盖 Codex 和 Claude Code 首轮及续聊权限、非零退出后的残留输出和部分写入、ACP 永久授权拒绝、告警和轮次、Windows 发现与互调、ZCode 选模和跨会话消息过滤。单元测试不访问真实模型。
- 实测多助手协作时使用已授权的真实客户端和独立的合成项目。记录推荐批次、实际调用时间、结果及文件变化。一个客户端失败时，保留已交付的任务并检查下游是否继续等待。按依赖集成后运行组合用例，比对只读复核前后的候选文件。区分插件加载、模型可用性和最终验收。
- 工作系统审查可用脱敏的两次交付记录、一次复核纠错、一条未证实使用的脚本和一个计划测试。应区分已运行、已实现与仅规划，保留必要复核，给出一项七天内可完成的实验，不改源文件。
- [文件大小检查测试](../../tools/tests/test_file_size.py)覆盖行数和字节边界、中文路径、未跟踪源码、忽略规则、生成物、空目录与拆分后复查。用 [深度工程案例](../../wenxu-ai/skills/deep-engineer/evals/evals.json)核对只读建议和授权拆分的区别。检查项库仍为 48 项，文件长度只提供核查线索。
- tools/tests 中的报告测试直接运行 Node 生成器并核对导出单元格。覆盖独立复制审查技能后读取本地权重和项目名称、拒绝异常权重、48 项清单、计划留白、实际零分、缺证、区间、合并计分、跨范围隔离、原表红线、工程阻断、旧数据和错误输入。默认使用 Codex 主运行环境的 Node 与 node_modules，也可用 CODEX_NODE_MODULES 指定依赖目录。缺少依赖时单列跳过项。
- 复评需固定模型、检查项库、Profile 和适用范围，分别记录修复与补证效果。用 Excel 抽查变更一个子项后，检查项库、工程明细、维度和首页分数连动。切勿覆盖原始输入或已交付报告。

## 分发校验

```powershell
python3 -X utf8 -B -m unittest discover -s tools/tests -p test_sync_plugin.py -v
python3 -X utf8 "tools/sync-plugin.py" --check
```

更新后 Codex 和 ZCode 必须分别通过完整插件源、安装版本与实际缓存校验。隔离分发测试还覆盖双端联动、单端故障、只读诊断、同版本更新、来源不符和不可运行的钩子。单端 --check --only 仅用于诊断。

升级后核对 12 个技能名，确认工程评分与代码审查只保留 `project-code-review`。在隔离目录验证旧版评分目录归档、自定义副本保护、重复同步及只读检查。按[深度工程案例](../../wenxu-ai/skills/deep-engineer/evals/evals.json)核对已有明确约定、仅一个关键分歧、持续修复有新证据等场景。

## 验证边界

宿主加载、隔离测试和真实环境验证分别记录。打包测试使用临时目录与合成数据，遵守目标环境的授权范围。
