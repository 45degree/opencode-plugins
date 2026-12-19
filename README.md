# 45degree skills（`tech-docs` 插件）

面向开发者的 skills 集合：技术文档与 C++ 工程。仓库根 `skills/` 下的全部 skill 同时进入 CodeBuddy 与 OpenCode 插件：

- 技术文档：`docs-research`、`docs-write`、`docs-review`（下表）。
- C++ 工程：`code-construction`、`cpp-architecture-check`、`cpp-architecture-setup`（沿用各自 `SKILL.md`；`cpp-architecture-setup` 保留 `disable-model-invocation` / `opencode/autoinvoke: false`，不自动触发）。

三个技术文档 skill 的概要：

| Skill | Modes | 用途 |
|---|---|---|
| `docs-research` | `landscape`（默认）、`verify`、`poc` | 候选池/基线/证据地图（五态台账）、断言与数据核验、评测协议与小规模 PoC |
| `docs-write` | `selection`、`evaluation` | 结论先行的技术选型报告、算法分析/评测长文；C 轻量 ADR/RFC 只提供模板 |
| `docs-review` | `selection`、`evaluation` | 五层审查、证据四态核验（与调研五态台账映射）、BLOCKER/MAJOR/MINOR/NIT 报告；确认后才修订 |

动笔前先问输出格式：

- **Markdown**：只交付 `.md` 源码，图表只用 Mermaid 代码块，不导出 PDF/HTML。
- **Typst**：交付 `.typ` 源码并编译 PDF；使用自维护薄模板与固定版本包 Lilaq 0.6.0、Fletcher 0.6.0、algorithmic 1.0.7、codly 2.0.0；需要 Typst 0.15.1 与 Noto CJK 字体。

## 安装

### CodeBuddy

```text
/plugin marketplace add 45degree/skills
/plugin install tech-docs@45degree-skills
/reload-plugins
```

安装后可用 `/tech-docs:docs-research`、`/tech-docs:docs-write`、`/tech-docs:docs-review`，模型也可以按描述自动触发。CodeBuddy 根插件会扫描仓库根 `skills/`，因此仓库现有的工程 skills（`code-construction`、`cpp-architecture-check`、`cpp-architecture-setup`）也随同一插件提供，可按 `/tech-docs:<skill-name>` 调用。CodeBuddy 更新按版本缓存，发版时需递增 `tech-docs/VERSION`。

### OpenCode

```sh
opencode plugin add 'github:45degree/skills#main::path:.opencode'
```

需要固定版本时把 `main` 换成 tag 或完整 commit SHA。插件 ID 为 `45degree.tech-docs`，内联仓库根 `skills/` 下全部技能（当前 6 个：`docs-research`、`docs-write`、`docs-review`、`code-construction`、`cpp-architecture-check`、`cpp-architecture-setup`），并注册同名命令 `tech-docs:<skill-id>`。`cpp-architecture-setup` 不自动触发，仍可通过命令或显式加载使用。

`.opencode` 包只包含 `package.json` 与打包后的 `dist/index.js`；技能内容在构建时内联。插件启动时会把 `references/`、`templates/` 等辅助文件物化到 `$XDG_CACHE_HOME/opencode/tech-docs-skills/<hash>/<skill-id>/`（默认 `~/.cache/opencode/...`）。如果 OpenCode 配置了 `external_directory` 为 `ask`/`deny`，需要放行该缓存目录。

## 目录结构

```text
skills/                                         # 根 skills/：全部手写源（中文）
  docs-research|docs-write|docs-review/         # 技术文档三个 skill
  code-construction|cpp-architecture-*/         # 仓库现有工程 skills
.codebuddy-plugin/marketplace.json              # CodeBuddy Git 市场清单（source: "./"）
.codebuddy-plugin/plugin.json                   # CodeBuddy 根插件清单（扫描根 skills/）
.opencode/package.json                          # OpenCode 插件包（exports -> dist/index.js）
.opencode/src/                                  # OpenCode 插件 TypeScript 源码
.opencode/dist/index.js                         # esbuild 单文件产物（提交到 git）
tech-docs/VERSION                               # 单一版本源
scripts/build-tech-docs.mjs                     # 构建与 --check
```

CodeBuddy 使用根插件，直接读取仓库根 `skills/`；OpenCode 插件也内联根 `skills/` 下全部技能；两边都不再需要插件副本目录。`.agents/skills/` 与 `skills-lock.json` 不参与打包。

## 开发

```sh
npm install
npm run build:tech-docs
npm run check:tech-docs
npm test
```

`npm run build:tech-docs` 会：

1. 读取 `tech-docs/VERSION` 并同步到根 `.codebuddy-plugin/plugin.json`、市场条目与 OpenCode `package.json`。
2. 将根 `skills/` 下全部技能（当前 6 个）的正文、frontmatter 与辅助文件内联进 OpenCode 源码，保留 `autoinvoke` 标记，并用 esbuild 打包到 `.opencode/dist/index.js`（`@opencode/plugin` 外部化）。

修改 `skills/docs-*`、插件源码或版本后重新运行构建并提交生成产物；`npm run check:tech-docs` 检查漂移。

## Typst 环境

```sh
typst --version            # 0.15.1
TYPST_FONT_PATHS=/path/to/noto-cjk typst compile report.typ report.pdf
```

- 字体：Noto Serif CJK SC / Noto Sans CJK SC（或替代中文字体）。
- Typst 包首次编译按需从 Universe 下载并缓存，必需版本已写在模板与指南中。
- 模板与写作规范见 `skills/docs-write/templates/typst/tech-doc.typ` 与 `skills/docs-write/references/typst-guide.md`。

## 许可与归属

本仓库新增内容采用 MIT 许可证（见 `LICENSE`）。上游灵感来源与改动说明见 `NOTICE.md`。

本 v1 不移植 Claude Code hooks，也不提供 Markdown 导出 PDF/HTML 或学术论文/期刊评审流程。
