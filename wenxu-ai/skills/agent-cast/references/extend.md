# 接入新 Agent、自定义场景与二次开发

配置存在 `~/.config/agent-cast/config.json`（可用环境变量 `AGENT_CAST_CONFIG` 指定其他路径），所有助手共用一份，里面不存任何密钥。

## 无人值守回执

[multi-ai](../../multi-ai/references/automatic.md) 通过现有命令 `run work <副本> - --to <成员> --json` 或 `run review <副本> - --to <成员> --json` 派发。任务从标准输入按 UTF-8 读取。标准输出只给一份 JSON，进度走标准错误。结构化模式关闭本次临时进度日志时回收文件，保留客户端自身的配置和会话，不影响普通文本用法。

| 回执 | 处理 |
| --- | --- |
| `completed` 且退出 0 | 核对 `member`、`scene`、`answer` 和实际文件。`session` 仅供核实原会话，不公开或写入普通报告。 |
| `failed` 且退出 1、2 或 4 | 未采纳。仅在允许替补且调用已经明确结束时，由调度器换人。 |
| `uncertain`、`warning`、其他异常或回执不完整 | 先核实原会话、权限和副本，不能直接重派或清理。告警退出 3。 |

审查只读且禁止执行项目代码，答复必须是 JSON 对象。`verdict` 仅接受 `pass`、`repair` 或 `blocked`。通过或材料不足时 `findings` 是空数组，返修时每项提供已声明的 `path` 和具体 `problem`。不得把回复正文当作验收命令或授权。

结构化 ACP 模式只选择单次允许。自动写入限可核实路径的编辑请求。Kimi 分开发送工具类型和路径时按会话和调用 ID 关联，拒绝路径越界、执行、删除和不明类型。权限请求检查仅覆盖客户端交给本脚本裁决的操作，仍需由宿主提供实际隔离。

ACP 和 ZCode 关闭会话时先关闭输入，给客户端释放文件句柄的时间。无法确认进程退出时返回 `uncertain`。无人值守时由调度器分配临时目录并在收尾时核对、回收，客户端不自行清扫父目录。

## 成员是一条启动命令，不是固定模型

同一个命令行程序可以登记成多个成员。支持六种接入方式：

- `codex`：Codex 命令行。
- `claude`：Claude Code 命令行。
- `agy`：Antigravity 命令行。它的模型名自带推理深度（比如以 `-high` 结尾）。
- `zcode` 使用 ZCode 命令行。指定平台、模型或推理深度时通过会话接口选模。
- `openclaw`：OpenClaw 命令行。它的 ACP 需要后台常驻服务，因此改用无头单次运行命令；每次都是新一轮，不支持续聊。
- `acp`：其余支持 Agent Client Protocol 的工具或你自研的 Agent。脚本内置了轻量客户端，只要启动命令能在标准输入输出上提供 ACP 服务就能直接接入。

手动添加一个成员：

```bash
cast.py member <名字> <codex|claude|agy|zcode|openclaw|acp> [--provider P] [--model M] [--effort E] [--env-file F] [--] <启动命令…>
```

如果启动命令本身带有 `--provider`、`--model`、`--effort` 或 `--env-file` 参数，把启动命令放在 `--` 后面，避免被脚本误解析。

加完直接按需使用即可，也可以跑 `cast.py test <名字>` 试跑确认。`agents.json` 里登记了 `cast.py setup` 自动识别的清单，想让它自动认出新工具，往里加一条即可：`short` 是平时聊天时的简称，`login` 是它的登录子命令（没有可不写）。

**用同一个程序接其他模型**（例如把 Claude Code 或 OpenCode 接到国产模型或中转接口）：把需要的环境变量写进你自己保管的文件，一行一个 `KEY=VALUE`，用 `--env-file` 指过去并起一个新成员名，比如 `cast.py member claude-glm claude claude --env-file ~/.config/glm.env`。某个工具的登录态留不住时，也可以用同样的方式管理长期凭据。这个文件包含密钥，注意只保留本人可读权限。

### 权限与核验

- Codex 首轮和续聊都按本轮场景向 exec 传入 `--sandbox`。只读用 `read-only`，写入用 `workspace-write`。运行回报与请求不一致或无法确认时标记告警。
- Claude Code 在 Windows 和其他平台都按场景选择权限。只读采用 `plan`，仅开放 Read、Glob、Grep 并启用 `--strict-mcp-config`。写入采用 `acceptEdits`，非 Windows 保留内置沙箱。不得给成员预设跳过审批的启动参数。
- ACP 只接受 `allow_once`。只读仅允许 `read`、`search`、`think`，拒绝写入、执行命令和用途不明的申请。写入任务也不会自动批准永久授权。实际隔离仍取决于客户端，尤其要核对自定义命令与未经过 ACP 申请的操作。
- Codex、Claude Code、Antigravity、ZCode 单次命令和 OpenClaw 的子进程非零退出均按失败处理，保留退出码信息，不采纳部分输出或登记成功。会话协议另查本轮完成状态、权限告警及实际修改。

### 差异与快照

首轮自动差异和 `--diff HEAD` 包含任务目录内的未提交改动和新建文件。`--diff 基线` 比较基线与 HEAD 的分叉点到 HEAD 的改动。续聊默认不重复附加。快照使用仓库根相对路径，覆盖整个仓库的 Git 可见变更，即使调用失败也要比对。只读告警可能包括其他进程并发修改的文件。调用失败或空回答保留退出码 2，有回答但核验出现告警时返回 3，记录已消耗的会话轮次，不新增成功记录。

## ZCode 与 Kimi Code

在技能目录运行 `python3 cast.py setup`。同一份配置可供多个宿主使用。已有的有效命令和场景顺序会保留。

- ZCode 优先查找命令行和常规安装目录。在 Windows 上也会读取当前用户和本机的安装位置，寻找 `resources/glm/zcode.cjs`，经 Node.js 启动。若未登记安装位置，可用 `python3 cast.py member zcode zcode "<安装目录>/resources/glm/zcode.cjs"`。用 `--to zcode` 指定它。
- Kimi Code 使用 `kimi acp`，还会查找用户的 npm 和本地命令目录。自定义路径可用 `python3 cast.py member kimi acp "<程序路径>/kimi.cmd" acp`。用 `python3 cast.py models kimi` 检查 ACP 握手并列出模型，发任务时指定 `--to kimi`。
- 从这两个宿主调用其他助手时，脚本根据 `ZCODE_SESSION_ID`、`KIMI_CODE_SESSION_ID` 或 `KIMI_SESSION_ID` 识别自己，子进程不继承这些标记。识别有误时用 `--me zcode` 或 `--me kimi` 显式指定发起方。

`setup` 和 `show` 只做本地检查。`test zcode kimi` 会向两家模型发送试写任务并更新测试记录，可能消耗额度。

## 自定义场景

内置场景在 `scenes/` 目录。自己加的场景放在 `~/.config/agent-cast/scenes/`，这样升级 skill 时不会被覆盖；和内置场景同名时，优先使用你自己的版本。

文件名就是场景名（小写字母、数字、连字符），格式如下：

```markdown
---
no: 6                 （可选：在引导列表里排第几）
name: 给人看的名字
say: 平时怎么触发，{who} 会替换成默认成员名，比如“让 {who} 看看这页文案”
gist: 一句话说明接下来会做什么
when: 什么时候用这个场景
access: read          （read 表示只看不改；write 表示允许改给它的目录）
exec: false           （可选：写 false 会交代它不要运行项目代码和测试，只靠阅读）
effort: high          （可选：默认思考深度）
max_rounds: 2         （可选：包含首轮在内最多几轮）
diff: true            （可选：任务没带改动内容时，自动附上未提交的改动）
prefer: codex claude  （可选：默认优先顺序，填成员名，未列出的排在后面）
task: 目标和为什么 怎样算做完 （可选：任务里需讲清的要素，空格隔开）
after: 拿到回答后的处理方式 （可选：脚本会在结果末尾提示给主助手）
---
派出去时放在任务最前面的说明：交代对方要做什么、按什么格式返回。

=== 再来一轮 ===
（可选）追问或复核时放在前面的说明。
```

只看不改、不提交、不再转派这些公共约束，脚本会根据 `access` 和 `exec` 自动拼到任务开头，场景文件里不用重复写。

比如你可以加一个只读的“审文案”场景，让另一个模型从普通读者的角度检查页面文字顺不顺口。

返回格式里要求标明“查过”还是“推测”、每个风险写清“怎么发生”、同根因问题合并成一条，是这套流程里最管用的三条约束。强模型不写也经常能做好，稍弱的模型少了这三条容易把一个小问题拆成好几条、评级偏高，自定义场景时建议保留。

## 模型和思考深度

派发前用 `python3 cast.py models <成员> [--scene 场景] [--cwd 目录] [--provider P] [--model M] [--effort E]` 查看配置和可用信息。单次参数优先于场景的成员设置、成员默认值及场景建议。查询不会应用模型切换，不会运行试写任务。为避免加载无关项目，工作目录应与实际任务一致。

- ZCode 读取 `~/.zcode/v2/provider_config.json` 与内置模型目录，按平台和模型 ID 匹配个人规则。停用项单列状态，模型顺序不代表默认选择。普通单次命令通过对应会话的 `runtime/model_selection` 核实选择。选模调用直接核对会话及本轮回复。
- Kimi Code、OpenCode 等 ACP 助手按会话核对切换结果。若客户端明确拒绝指定型号或深度，任务不会发出。续聊没有候选列表且无法确认本次指定值时停止派发，仅有保存的预设时提示沿用原会话。旧客户端接受切换但不回报实际值时，提示未确认并兼容执行。只采集本轮派发后的回复，忽略明确属于其他会话的通知。
- Codex、Claude Code、OpenClaw 读取可用的配置字段，Codex 和 Claude Code 返回型号时补充运行回报。Antigravity 无显式型号时尝试通过 ACP 获取新会话默认值。配置预估不保证服务端实际路由。
- Python 3.11 起可通过标准库读取 TOML 配置和 Kimi 模型能力。较早版本仍可读取 JSON、ACP 会话与显式参数。缺少可靠证据时保留未知状态，不从候选清单中猜测型号。

场景里的 `effort` 是建议，缺少对应档位时可以使用客户端默认深度。明确的请求不得静默替换。客户端无法确认实际值时，区分请求值和已核实的运行结果。

顺位、模型和深度都按“场景 + 成员”独立保存。只想临时改一次，调用 `cast.py run` 时带上 `--to <成员> --model M --effort E` 即可，不会改写保存的默认配置。

### ZCode 选模

`--provider` 仅适用于 ZCode 成员。平台和型号优先匹配完整 ID，其次按名称或 ID 忽略大小写做完整匹配。跨平台同名时补充平台，平台重名时使用提示中的 ID。只给平台且没有预设型号时，在该平台内自动选。以下命令在技能目录执行。

```powershell
python3 cast.py models zcode --scene review --model auto --task "审查大型改动，定位复杂根因"
python3 cast.py set review --for zcode --provider "平台甲" --model auto
python3 cast.py run review . "检查兼容性" --to zcode --provider "平台乙" --model "模型B"
python3 cast.py set review --for zcode --provider default --model default
```

自动选择仅在当前会话可用的组合内进行。先限定平台和明确的深度要求，检查任务中明确提出的图片、PDF、视频或音频输入需求。再按任务字节数粗估窗口，长文或大型改动优先更大窗口，详细报告优先更大输出，复杂分析和评审优先匹配推理档位。条件相当时优先当前组合。规则只使用客户端声明和任务文本，不推断价格、速度或账号余额。文本通道不会自动上传附件。

预览用 `--task` 提供摘要，只请求候选，不发送摘要。正式执行使用完整任务。超过 60000 字节的差异改用临时文件，自动选模仍优先大上下文，不把文件字节数当成 token 数。选模需要支持 `app-server --stdio` 的 ZCode。派发先用 `session/setModel` 确认组合并禁用工作区上次选择的持久化，再向同一会话发送任务。只读场景用 `plan`，写入场景用 `edit`。额外授权需人工处理。续聊用 `--resume zcode:会话ID`，需要切换时可再指定平台和模型。没有选模设置的命令保留原有 `-p` 调用方式，显式选模失败时不会回退到它。

## 二次开发与改脚本本身

在本仓库根目录运行离线回归测试。

```bash
python3 -X utf8 -B -m unittest discover -s tools/tests -p 'test_agent_cast.py' -v
```

测试使用临时 Git 仓库、隔离配置和模拟进程，覆盖子目录差异、失败后的快照、告警与轮次、ZCode 大差异选模、ACP 权限与会话过滤、模型切换、续聊及工具发现。

可调节的环境变量：
- `AGENT_CAST_TIMEOUT`：单轮最长等待分钟数（默认 60）
- `AGENT_CAST_RETRY_COOLDOWN`：失败后冷却秒数（默认 300）
- `AGENT_CAST_HEARTBEAT`：等待期间心跳提示间隔秒数（默认 60）

## 关于接入持续集成审查

这个 skill 定位在本机开发时的按需多模型协作。如果要给仓库的每个合并请求自动做强制门禁审查，建议用独立的持续运行服务来做，不在这里展开。
