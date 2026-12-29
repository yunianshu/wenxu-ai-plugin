# agent-cast

本目录基于 [KKKKhazix/khazix-skills 的 agent-cast](https://github.com/KKKKhazix/khazix-skills/tree/d7d6b2b20e6372e9be012d57897b7113d49b4f96/agent-cast) 扩展，保留 [MIT 许可](LICENSE)。本版补充 Windows 自定义安装路径发现、ZCode 与 Kimi Code 宿主识别和混合日志解析。

让你正在用的 AI 编程助手，随时叫电脑上装的其他 AI 过来配合：一起独立出方案、帮着挑毛病、接一块活去写，或者改完代码审一遍。

你只管像平时一样开口。找谁、怎么交代、回来怎么核对，主助手自己会处理好。

前提很简单：想叫来配合的 AI 工具，得先在电脑上装好它的命令行版本并登录好（只有网页版的不行）。

## 平时怎么用

需要多个助手自动分工、替补、审查返修和统一验收时，交给 [multi-ai 无人值守调度](../multi-ai/references/automatic.md)。它通过本技能的[结构化回执](references/extend.md#无人值守回执)核对每次调用。单独叫一位助手仍可直接使用下面的说法。

直接按日常说话的方式提需求就行：

- **“这个方案也让 Gemini 独立出一份”** — 它不看当前方案，各出各的思路；主助手核对完合出一份给你。
- **“让 GPT 看看我的方案”** — 帮忙查查漏洞和风险，说说换它会怎么做。
- **“这块交给 Codex 来做”** — 在你授权的目录执行，由主助手核实结果。需要隔离时，主助手先按约定准备独立副本。
- **“让 GPT 审一下刚才的改动”** — 自动带上未提交的改动，按轻重列出问题，主助手回代码核实后再处理。
- **“问问 Gemini 怎么看”** — 卡壳或拿不准时，随口听听另一个模型的意见。
- **“让 GPT 和 Gemini 都看看我的方案”** — 两个模型同时独立看，互不干扰，主助手对照核实后一起汇报。
- **“让 ZCode 审一下改动，再问问 Kimi 有没有遗漏”** — 分别交由智谱 ZCode 和 Kimi Code 检查，主助手核实后汇总。

多个助手分别实现一个功能的不同部分时，由 [multi-ai](../multi-ai/SKILL.md) 先核对依赖和独立工作区，再按[协作规则](../multi-ai/references/skill-routing.md)逐项派发。协调者核对文件并集成后，才交给独立审查者复核。

无论你主力用的是 Claude Code、Codex 还是 Antigravity，电脑上装的其他工具都能随时叫来配合。国产工具（Kimi Code、通义千问、DeepSeek Harness、ZCode、MiniMax、CodeBuddy）和开源工具（OpenCode、Hermes、OpenClaw、pi）也一样支持。哪怕电脑上只装了一个工具，它也会另开一段全新对话换个视角再查一遍。

## 安装

安装 `wenxu-ai` 插件后，在宿主中调用 `wenxu-ai:agent-cast`。如果当前会话尚未刷新技能列表，可开启新会话。

在技能目录运行 `python3 cast.py setup` 扫描和修复失效的程序路径，再用 `python3 cast.py show` 查看成员。Windows 可用 `py -3`。ZCode 桌面版内置的 `zcode.cjs` 需要 Node.js，Kimi Code 需要支持 `kimi acp` 的命令行版本。配置、路径排查及测试方法见[扩展说明](references/extend.md)。

## 派发前评估

可以直接说“列出 ZCode 配置的各个平台和模型”或“看看 Kimi 是否适合审查这个大改动”。技能会先查询目标助手，再对照输入类型、上下文容量、推理要求、工具和写入需求，说明判断依据与未知项。

```powershell
python3 cast.py models zcode --scene review
python3 cast.py models kimi --scene work --cwd .
```

`models` 不发送任务。ACP 客户端可能创建空会话或联网读取模型目录。ZCode 按“平台 → 模型”展示本机配置，跨平台同名项分别保留，停用项会标出。没有明确默认选择时显示“未确认”。派发后可通过该次会话的记录核对具体平台与型号。

上下文上限表示模型容量，实际可用空间还受历史消息和工具输出影响。模型能力、客户端支持的输入、实际写入权限和账号额度需要分别判断。

## 让 ZCode 指定或自动选择平台与模型

可以说“让 ZCode 用平台甲的模型 A 检查方案”，也可以说“让 ZCode 根据任务自动选，优先考虑长上下文”。只指定平台时，自动选择的范围限于该平台。命令中的平台名、模型 ID 请替换成 `models zcode` 列出的实际值。

```powershell
python3 cast.py models zcode --scene plan --cwd . --model auto --task "分析整个仓库的架构"
python3 cast.py run plan . "分析整个仓库的架构" --to zcode --model auto
python3 cast.py run ask . "定位失败根因" --to zcode --provider "平台甲" --model "模型A"
python3 cast.py run review . "审查这次改动" --to zcode --provider "平台甲" --model auto
```

预览只在本地用任务摘要做选择。正式执行会查询当前会话的候选，按输入类型、容量、推理档位等条件选择并说明理由。手动选择遇到重名、停用或切换未生效时会在派发前停止。任务结束后按本轮回复核对平台和型号。

新任务没有选模偏好时，主助手会使用 `--model auto`。直接运行脚本时，若没有选模参数或已保存的偏好，仍使用 ZCode 原有默认设置。选模需要 ZCode 支持 `app-server --stdio`，不会改写平台密钥或全局默认选择。持久化场景偏好见[扩展说明](references/extend.md)。

## 改设置、自定义场景和二次开发

装完不是固定的，怎么顺手怎么调：

**1. 随时改默认设置和模型**

直接跟助手说就能调整默认安排，也可以只改一次。

- “看看现在默认都是怎么安排的”
- “以后审改动默认找 Gemini”
- “出方案时让 Gemini 用最强的模型，想仔细一点”
- “这次让 GPT 用最强的模型看一下”（只管这一次，不改默认）
- “看看 Gemini 有哪些模型能选”
- “帮我重置 agent-cast 的设置”

**2. 自定义你自己的场景**

内置了出方案、看方案、派活、审改动、随便问五个场景。你也可以在 `~/.config/agent-cast/scenes/` 下放一个自己的 Markdown 文件，比如加一个“审文案”或“查安全”的专属场景，以后升级 skill 也不会被覆盖。

**3. 接入自己的 Agent 或做二次开发**

如果你有自己写的 Agent、没在内置列表里的命令行工具，或者想把 Claude Code / OpenCode 接到国产模型和其他接口上，只要说一声“我装了某某，帮我接进来”，或者直接按 [references/extend.md](references/extend.md) 里的说明扩进去就行。

## 支持哪些工具

脚本使用 Python 3.9+ 标准库，工作区变更检查需要 Git。配置和自定义场景保存在 `~/.config/agent-cast/`，不要在配置里存密钥。

内置 15 个工具的自动识别（2026 年 12 月于 macOS 实测通过，登记在 `agents.json`）：

- **直接调用命令行**：Codex、Claude Code、Antigravity、智谱 ZCode（选模时使用其会话接口）、OpenClaw（每次新开一轮，不支持续聊）
- **通过 ACP 协议接入**（内置轻量客户端）：Gemini CLI、Grok Build（原 Cursor）、OpenCode、Hermes Agent、pi（需另装 `pi-acp`）、DeepSeek Harness、CodeBuddy、Qwen Code、Kimi Code、MiniMax Code

名录里的 macOS 验证记录来自上游。本仓库的回归测试使用模拟 CLI 和 ACP 服务，实际模型可用性取决于各工具的登录状态与服务配置。

## 机制与边界（技术说明）

- **主助手负责核实和拍板**：另一个模型返回的结论都当作线索，主助手会对照真实代码核实后再采纳。
- **只读场景**下，Codex 请求只读沙箱，Claude Code 使用计划模式并限制为读取和搜索工具。ACP 只允许明确的单次读取、搜索和思考请求，所有场景都拒绝永久授权。工具的隔离能力各有差异，仍须核实实际工作区和权限，详见[权限与核验](references/extend.md#权限与核验)。
- **派活目录**由主助手根据用户授权选择。`work` 默认拦截所在 Git 仓库已有的未提交改动，不创建或验证独立副本。干净的原工作区也可能被直接修改。
- **审核范围**以传入的任务目录为准。自动附加的差异及 `--diff` 都只覆盖该目录，工作区检查仍覆盖整个 Git 仓库。续聊可列出改动文件，确需重新附加时用 `--diff HEAD` 或指定原基线。
- **结果核验**在超时、失败或空回答时仍检查工作区。命令行进程非零退出时，已有回复文件或可解析的 JSON 也按失败处理，先核实部分写入。收到有告警的回答会消耗会话轮次，但不会登记为试用成功。
- **防空转与防递归**：被派出的子助手禁止继续往下派；自动跳过当前正在使用的主助手；审改动会自动附上未提交的变更和新建文件；看方案与审改动默认最多两轮；某个工具失败后会短时间冷却避免反复撞墙。
- **配置里不存密钥**：需要单独配置接口密钥或长期凭据时，写在自己保管的环境文件里，配置只记录文件路径。

不想用了直接让助手删掉这个 skill 目录即可；想连配置一起清干净，顺便删掉 `~/.config/agent-cast/`。

## 协议

本技能采用 [MIT 协议](LICENSE)。
