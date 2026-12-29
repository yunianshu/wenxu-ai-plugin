# Verification

## Fast checks

- 钩子行为：在插件目录执行 python3 -X utf8 -B -m unittest discover -s tests -v；覆盖真实临时 Git 仓库、中文/空格路径、异常输入、只读边界、提示去重、缺少 Git/超时以及 Windows PowerShell/pwsh/cmd 启动。

- 语法：`py -c "import ast; ast.parse(open('<script>',encoding='utf-8').read())"` 逐脚本。
- 文档：`py scripts/project_docs.py audit --root .`（0 issues 为过）。

## Full checks

- 上层仓库可按目标执行 py tools/sync-plugin.py --check --only codex：核对本地插件源、实际安装版本与完整缓存，包含 hooks/scripts/skills；其他宿主单独检查，不把未执行宿主标记通过。
- project_docs.py 行为验证在沙箱集合仓库完成：--subdir init 落位、集合 audit 自动发现、impact 按子目录过滤、sync 自愈补齐、doc_guard JSON 形状兼容。

## Manual or real-environment checks

- 同步后在 Codex 和 ZCode 新会话分别用[多助手调度案例](../../skills/multi-ai/evals/evals.json)核对实际技能加载。多任务分工默认走 multi-ai [无人值守执行](../../skills/multi-ai/references/automatic.md)，单项委派或同一改动的独立复核走 agent-cast。明确只看方案时按[执行协议](../../skills/multi-ai/references/execution.md)使用 `--preview`，核对无派发、无写入、无历史清理。
- 同一份完整合成计划省略模式参数，核实自动派发、独立复审和回收，另测换人和返修。核对 `result_dir` 指向独立目录，检查、审查和交付摘要一致。验证 `--run DIR` 保留指定位置，阻塞时保留未交付写入及未结束的任务。技能加载、真实派发和最终验收分开记录。
- 验证跨轮清理时，第一轮让一个临时文件保持占用，核对 `cleanup` 中的 `retry_id`。第二轮仍占用，确认保留。解除占用后以同一输入根和新结果目录再次运行，核对 `cleanup` 中的 `history`、磁盘残留及登记注销情况。旧候选和旧运行记录应保持原样。
- scaffold 生成的部署脚本模板面向 POSIX/Linux 部署，本机仅做 bash -n 与 cmd 生命周期验证，未在真实生产环境执行。
