# wenxu-ai

## Project overview

`wenxu-ai` 提供 12 个技能，覆盖项目文档、Archify 图表、打包部署、代码审查、协作和工程验证。各技能的入口、职责和依赖见[模块地图](docs/ai/module-map.md)。

## Technology

插件源码主要使用 Python 3 和 Markdown。项目代码审查的 Excel 生成器使用 Node.js 和 @oai/artifact-tool。

## Quick start

在 Codex、ZCode 或 Claude Code 中安装并启用插件后，使用完整调用名，例如 `wenxu-ai:project-doc-manager`、`wenxu-ai:project-diagrams` 或 `wenxu-ai:project-packager`。Kimi CLI、Kimi Code 和 OpenCode 使用同步目录中的短名，例如 `project-packager`。

在仓库根目录检查文档引用。

```bash
py wenxu-ai/scripts/project_docs.py audit --root .
```

## Project structure

See [`docs/ai/module-map.md`](docs/ai/module-map.md) for module responsibilities, entry points, and dependencies.

## Project documentation

- [Changelog](CHANGELOG.md)
- [Project overview](docs/ai/project-overview.md)
- [Business rules](docs/ai/business-rules.md)
- [Development guide](docs/ai/development-guide.md)
- [Verification](docs/ai/verification.md)
- [Known issues](docs/ai/known-issues.md)
- [Diagram index](docs/ai/diagram-index.md)

## Development conventions

Coding agents and contributors should read [`AGENTS.md`](AGENTS.md) before changing code.
