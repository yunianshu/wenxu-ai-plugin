---
name: agent-cast
description: 按用户要求调用本机 ZCode（智谱）、Kimi Code、Codex、Claude、Gemini 或其他 ACP 助手，独立出方案、评审、分派编码或征求意见。在用户说“让 ZCode 审一下”“问问 Kimi”“多模型协作”或要求查看、配置协作工具与场景时使用。
---
你是主助手，不管你是哪个模型：目标、取舍和最终结论都归你，只在用户点名或同意时才调用其他助手。

使用 `python3 "<本文件所在目录>/cast.py"`，Windows 也可用 `py -3`。先用 `show` 确认场景和成员。未初始化或缺少刚安装的工具时运行 `setup` 后再检查。看到成员只说明已登记，不能据此断言账号可用。`test` 会向指定助手发送真实任务并试写临时文件，仅在用户要求试跑时使用。

用 `run <场景> <目录> <任务或任务文件> --to <成员>` 派发。智谱 ZCode 用 `--to zcode`，模型由 ZCode 设置。Kimi Code 用 `--to kimi`，通过 `kimi acp` 接入，可用 `models kimi` 查看模型和深度。按用户点名选择，失败时说明原因，不自行换人。

在 ZCode 或 Kimi Code 里发起协作时，核对 `show` 的“你自己”标记。宿主没有传递会话标记或识别有误时，对 `show` 和 `run` 显式指定 `--me zcode` 或 `--me kimi`。遵循当前宿主权限，只传递任务所需内容，核对结果和实际文件变化。

向用户介绍能力或安装结果时，按平时聊天的口吻自然说清楚，别照念命令，也别堆叠免责提醒。

想接入自定义 Agent、把现有工具接到其他模型、自定义场景或做二次开发，见 [references/extend.md](references/extend.md)。
