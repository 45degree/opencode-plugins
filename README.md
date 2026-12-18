# 技术文档 skills（`tech-docs`）

面向开发者的技术文档 skills 插件，面向技术选型/方案对比与算法分析评测长文。包含三个 skill：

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

安装后可用 `/tech-docs:docs-research`、`/tech-docs:docs-write`、`/tech-docs:docs-review`，模型也可以按描述自动触发。CodeBuddy 更新按版本缓存，发版时需递增 `tech-docs/VERSION`。

### OpenCode

```sh
opencode plugin add 'github:45degree/skills#main::path:.opencode'
```

需要固定版本时把 `main` 换成 tag 或完整 commit SHA。插件 ID 为 `45degree.tech-docs`，注册技能 ID `docs-research`、`docs-write`、`docs-review`，并注册同名命令 `tech-docs:docs-research`、`tech-docs:docs-write`、`tech-docs:docs-review`。

`.opencode` 包只包含 `package.json` 与打包后的 `dist/index.js`；技能内容在构建时内联。插件启动时会把 `references/`、`templates/` 等辅助文件物化到 `$XDG_CACHE_HOME/opencode/tech-docs-skills/<hash>/<skill-id>/`（默认 `~/.cache/opencode/...`）。如果 OpenCode 配置了 `external_directory` 为 `ask`/`deny`，需要放行该缓存目录。

## 目录结构

```text
skills/docs-research|docs-write|docs-review/   # 手写源（中文）
plugins/tech-docs/                              # CodeBuddy 子目录插件（skills 为生成副本）
.codebuddy-plugin/marketplace.json              # CodeBuddy Git 市场清单
.opencode/package.json                          # OpenCode 插件包（exports -> dist/index.js）
.opencode/src/                                  # OpenCode 插件 TypeScript 源码
.opencode/dist/index.js                         # esbuild 单文件产物（提交到 git）
tech-docs/VERSION                               # 单一版本源
scripts/build-tech-docs.mjs                     # 构建、同步与 --check
```

现有 `skills/` 下的其它工程 skills、`.agents/skills/` 与 `skills-lock.json` 不纳入本插件。

## 开发

```sh
npm install
npm run build:tech-docs
npm run check:tech-docs
npm test
```

`npm run build:tech-docs` 会：

1. 读取 `tech-docs/VERSION` 并同步到 CodeBuddy 清单、OpenCode `package.json`。
2. 将三个 `skills/docs-*` 复制到 `plugins/tech-docs/skills/`（只限这三个，不复制根目录其它 skills）。
3. 将技能正文、frontmatter 与辅助文件内联进 OpenCode 源码并用 esbuild 打包到 `.opencode/dist/index.js`（`@opencode/plugin` 外部化）。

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
