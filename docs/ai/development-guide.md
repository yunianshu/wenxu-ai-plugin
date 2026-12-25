# 开发指南

仓库托管 Python 脚本、Markdown Skills 与宿主插件清单。无应用构建链。先读相关 AGENTS 与实际脚本，工具命令以 --help 和本次验证为准。

## 开发与验证

- Python 3 与 Git。Windows 可用 py -3，跨平台可用 python3。启动钩子显式选择 UTF-8，不按历史记录假定某个解释器仍损坏。
- 在仓库根运行 python3 -X utf8 -B -m unittest discover -s wenxu-ai/tests -v，验证四类脚本及钩子行为。评审报告与分发工具的测试在 tools/tests，详见[验证](verification.md)。
- 文档检查：python3 -X utf8 wenxu-ai/scripts/project_docs.py audit --root .；这是路径/结构检查，不代替语义审查。

## 技能源码

技能源码位于 `wenxu-ai/skills/`，每个技能目录都有一个 SKILL.md 入口。插件使用 `wenxu-ai:` 命名空间，例如 `wenxu-ai:project-packager`。将技能的界面元数据、参考资料、脚本和评估用例放在同一目录下。

`project-code-review` 在[参考资料目录](../../wenxu-ai/skills/project-code-review/references/)内维护[工程评分模型](../../wenxu-ai/skills/project-code-review/references/scoring-model-v1.md)、检查项库、原表映射和校准案例。Excel 生成器直接读取规则表，依赖 Node.js 和 @oai/artifact-tool，见[报告结构](../../wenxu-ai/skills/project-code-review/references/report-format.md)。调整表格列、权重或编号时运行工作簿回归测试。

变更日志的目录摘要用于区分未发布快照。以单个技能或插件的根目录为准，跳过 .git 和 __pycache__，将文件内容的 CRLF 归一为 LF 后计算 SHA-256。按正斜杠相对路径升序排列，每行写入小写十六进制摘要、两个空格、相对路径和 LF。对整份 UTF-8 清单计算 SHA-256，取前 12 位。精确恢复以完整文件和 Git 历史为准。

## 插件本地分发

更新插件内的技能、脚本或钩子后，在仓库根执行以下命令。第一条更新 Codex 和 ZCode 并逐端校验，第二条独立复核两端。

```powershell
python3 -X utf8 "tools/sync-plugin.py"
python3 -X utf8 "tools/sync-plugin.py" --check
```

Codex 从 CLI 获取 wenxu-ai@personal 的实际本地源路径，复制完整插件后由 codex plugin add 刷新缓存。Windows 兼容 codex.exe 与 codex.cmd。ZCode 校验 wenxu-ai@local-project-docs 的目录源和市场条目，经宿主 plugins validate、update、list 刷新安装并核对加载结果。Windows 优先从安装记录定位 ZCode 内置 CLI，需要 Node.js。

从旧插件名迁移时，在现有本地市场登记并安装 `wenxu-ai`，确认新安装可以加载后再卸载旧插件。Claude Code 沿用原市场标识，完整插件 ID 为 `wenxu-ai@ai-project-steward`。部署脚本标记与产物格式标识沿用原值，以便继续识别已生成的脚本和归档。

两端分别使用自己的清单版本，同版本也会刷新。校验比较源码、市场源及实际缓存的文件清单和 SHA-256，检查启用状态和 ZCode 可运行钩子。单端失败仍尝试另一端，整体返回失败。更新时 --only codex 或 --only zcode 都会包含两端，单端诊断使用 --check --only codex 或 --check --only zcode。

本工具不手改 Codex 市场或 trusted_hash。钩子定义变化后，宿主可能要求 /hooks 审阅并信任；重新打开会话验证实际加载。同步本身不授权 Git 提交/推送。

同步全部已适配的宿主时，在以上命令和复核命令追加 `--only codex,zcode,claude,kimi,kimi-code,opencode`。Kimi CLI、Kimi Code 和 OpenCode 读取由同一插件源码导出的技能目录，调用时使用技能短名。共享目录 `agents` 用于没有专用安装的宿主。复制保留额外文件并由校验报告。

## Skills 来源

从旧版独立安装迁移时，先同步新插件，再将本仓库的旧 `wenxu-<技能名>` 目录移到宿主扫描范围之外留档。改动后检查技能列表和实际加载路径。

旧版 `code-engineering-score` 并入 `project-code-review` 后，分发工具先校验新技能，再按完整目录摘要核对旧版。仅匹配原版 `065b583da6ff` 的目录会移到宿主扫描范围外的备份目录，目录名以 `backup-sync-` 开头，完整路径见同步输出。内容有变动或含链接时保留并报告。`--check` 不归档，检查当前市场、安装缓存及已选技能目录是否仍有旧入口。

插件源码内不得包含本机备份、密钥或运行时缓存。变更以源码为准，经分发进入宿主；项目文档与插件文档分别维护其所属范围。
