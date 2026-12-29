# 并行执行协议

## 任务包与回执

协调者用宿主任务状态或会话记录维护一份清单。需要持久化时只写入获准位置，不保存密钥或敏感原文。每个任务包只给本项所需内容。

- 身份与输入包括 `goal_id`、`task_id`、`revision`、`base_sha` 或快照摘要、`depends_on` 和不可变契约。
- 范围包括目标、`read_paths`、`write_paths`、`exclusive_resources`、隔离目录、实际负责人和禁止的副作用。
- 交付约定包括验收编号、方法、验证等级、风险、剩余预算和交付方式。审查者必须拿到明确的候选版本或内容摘要。
- 执行者返回任务编号和修订、基线和候选、变更路径及摘要、实际检查、剩余缺口、后台进程与外部操作回执。无法确认的值标为未知。跨客户端派发按[协作与技能路由](skill-routing.md)核对实际场景与会话。

## 隔离与集成

1. 检查仓库状态、分支、HEAD、已有工作区和未提交改动。非 Git 项目记录文件快照。任务需要未提交内容时核对归属和可共享范围，保留原件。不得自行 stash、reset、提交或复制凭据、真实业务数据。
2. 并行写入使用独立、可核实的宿主工作区或隔离快照。不同子目录仍可能共用一个 Git 仓库、数据库、端口、缓存、构建目录和后台进程。检查链接、别名和实际资源，不能隔离就串行。一个执行者持有一项写入范围直至集成或核实交接。
3. 仅在用户授权对应 Git 工作流时创建分支或 worktree。完整插件可按需复用 [worktree_flow.py](../../../scripts/worktree_flow.py) 的 `inspect`、`create` 和 `preflight-merge`。创建会同时新建分支，合并预检要求源分支已有提交且工作区干净。处理未提交差异时直接核对并整合补丁，不为预检额外提交。
4. 协调者核对实际变更，包含新增、删除、重命名、未跟踪文件与越界写入。按依赖顺序逐项整合到共同候选，记录新版本或内容摘要。冲突交给唯一负责人，不能覆盖用户改动。只有合并授权覆盖时才执行分支合并。若仅获准交付补丁，保持待集成状态。
5. 确认本次临时工作区无运行进程、未提交成果和占用后，才按授权回收。保留未集成分支、人工文件与其他工作区。清理工作区不包含删除分支或项目缓存。

## 只读批次检查

仅当用户明确只看方案或暂不执行时，使用 `python3 -X utf8 -B scripts/ready_batch.py plan.json --preview --limit 3`。该命令只读取计划，不写任务状态、不创建工作区、不启动助手、不清理。下面的 JSON 仅适用于预览。省略 `--preview` 会默认进入[无人值守调度](automatic.md)，需要完整的待执行任务、成员、文件、预算和验收条件。

```json
{"tasks":[
 {"id":"contract","status":"integrated","depends_on":[],"read_paths":[],"write_paths":["api/schema.json"],"exclusive_resources":[]},
 {"id":"backend","status":"pending","depends_on":["contract"],"read_paths":["api/schema.json"],"write_paths":["server/"],"exclusive_resources":["db:test-backend"]},
 {"id":"frontend","status":"pending","depends_on":["contract"],"read_paths":["api/schema.json"],"write_paths":["web/"],"exclusive_resources":["port:dev-web"]},
 {"id":"e2e","status":"pending","depends_on":["backend","frontend"],"read_paths":["server/","web/"],"write_paths":["tests/e2e/"],"exclusive_resources":["db:test-e2e"]}
]}
```

此例的 `recommended_batch` 为 `backend` 与 `frontend`，`waiting` 中的 `e2e` 等待两者集成。按输入顺序选择，`--limit` 默认 3，包含 `active` 中仍占用资源的任务。每次核实任务状态后重算。没有推荐项时检查在途任务、待集成项、依赖与阻塞原因，不能据此判定全部完成。

| 任务状态 | 资源与依赖 |
| --- | --- |
| `pending` | 仅在所有依赖已集成、无冲突且有空位时可推荐。 |
| `running`、`reviewing`、`ready_to_merge` | 执行中、审查中、待集成，均保留资源和名额。 |
| `uncertain` | 停止或写入情况不明，保留占用，同时列入 `blocked_or_failed`。 |
| `failed`、`blocked` | 已核实停止并释放资源后才能使用，记录原因，不满足下游依赖。 |
| `integrated` | 已核实进入共同候选，释放资源，唯一满足下游依赖的状态。 |

输入使用 UTF-8，允许 BOM。任务 ID 唯一，字段不可重复，四个列表字段不能省略。路径相对项目根，目录可有尾部斜杠，`.` 覆盖整个项目，禁止绝对路径、上级跳转和通配符。按路径分段、忽略大小写比较相同或父子路径，允许只读共享。独占资源以忽略大小写的完整名称匹配。脚本依赖声明，无法识别真实路径别名或获取执行锁。无效计划返回 2，先核对依赖、环路、冲突或字段错误再派发。

## 验收与恢复

按验收编号记录任务修订、基线和候选、输入、依赖、配置、环境、检查命令、退出码、实际结果、检查人、时间和证据位置。区分真实依赖和模拟验证。结果只在相关内容和前提未变时复用，最终集成检查针对整合后的候选执行。失败历史和未覆盖项保留。整体验收的 `pending_user` 或 `verified` 单独记录，不能填入任务的 `status`。

恢复时核对原会话、工作区、实际版本、运行进程、外部回执、资源占用、授权和剩余预算。先确认在途操作是否已生效，未查明时维持 `uncertain`。上游变更后先暂停并核清在途下游，更新受影响任务修订和依赖后重算。无后台能力时给出可恢复的状态与下一步，不承诺自动唤醒。
