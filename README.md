# 45degree skills

面向开发者的 skills 集合与统一 OpenCode V2 插件。仓库根 `skills/` 下的全部 skill 会内联进 OpenCode 插件：

- 技术文档：`docs-research`、`docs-write`、`docs-review`。
- C++ 工程：`code-construction`。

三个技术文档 skill 的概要：

| Skill | Modes | 用途 |
|---|---|---|
| `docs-research` | `landscape`（默认）、`verify`、`poc` | 候选池/基线/证据地图（五态台账）、断言与数据核验、评测协议与小规模 PoC |
| `docs-write` | `selection`、`evaluation` | 结论先行的技术选型报告、算法分析/评测长文；C 轻量 ADR/RFC 只提供模板 |
| `docs-review` | `selection`、`evaluation` | 五层审查、证据四态核验（与调研五态台账映射）、BLOCKER/MAJOR/MINOR/NIT 报告；确认后才修订 |

动笔前先问输出格式：

- **Markdown**：只交付 `.md` 源码，图表只用 Mermaid 代码块，不导出 PDF/HTML。
- **Typst**：交付 `.typ` 源码并编译 PDF；使用自维护薄模板与固定版本包 Lilaq 0.6.0、Fletcher 0.6.0、algorithmic 1.0.7、codly 2.0.0；需要 Typst 0.15.1 与 Noto CJK 字体。

## OpenCode 插件

```sh
opencode plugin add 'github:45degree/skills#main'
```

需要固定版本时把 `main` 换成 tag 或完整 commit SHA。插件 ID 为 `45degree.opencode-plugins`，内联仓库根 `skills/` 下全部技能，并注册命令 `tech-docs:<skill-id>`。

### 统一配置

插件读取 `~/.config/opencode/agent-plugins.json`（遵循 `OPENCODE_CONFIG_DIR` 与 `XDG_CONFIG_HOME`）。文件缺失时全部模块按默认值启用；文件修改后自动热重载，非法 JSON 或字段保留上次有效配置并告警。

```json
{
  "claude-mcp": {
    "enable": true,
    "readProject": true,
    "globalDirectories": ["~/.config/mcp"]
  },
  "skill-override": { "enable": true },
  "newapi-provider": {
    "enable": true,
    "cache": true,
    "providers": [
      {
        "base_url": "https://cf.api.fan",
        "groups": [{ "id": "packycode-claude", "name": "PackyCode Claude" }]
      }
    ]
  },
  "system-prompt-templates": { "enable": true },
  "skills": {
    "enable": true,
    "inject": {
      "docs-research": true,
      "docs-write": true,
      "docs-review": false,
      "code-construction": true
    }
  },
  "opencode-local": { "enable": true }
}
```

- 每个模块的 `enable` 默认 `true`；设为 `false` 时不加载该模块。
- `claude-mcp` 读取 Claude 格式的 MCP 配置；`skill-override` 继续读取全局与项目 `.opencode/skill-override.json`；`system-prompt-templates` 保留模板渲染 hook。
- `newapi-provider` 的 `providers` 与 `cache` 含义见原插件说明；缺少 `providers` 时跳过该模块并告警，不影响其他模块。
- `skills.inject` 按 skill ID 控制是否注入，省略的 skill 默认注入；未注入的 skill 不注册，对应 `tech-docs:<skill-id>` 命令也不注册。
- `opencode-local` 读取本地覆盖文件，字段见下一节。

### opencode-local

#### 文件发现

- `opencode.local.json`：先读全局配置目录下的文件，再从项目根/home 到当前工作目录逐级读取每级的 `opencode.local.json` 与 `.opencode/opencode.local.json`。对象深合并，后加载覆盖先加载。
- `AGENTS.local.md`：读取全局配置目录与当前工作目录到项目根/home 各层的同名文件，按 `AGENTS.md` 的全局在前、工作目录在后的顺序，以 `Instructions from: <path>` 块追加到 `core/instructions` system part 中；找不到该 part 时追加新的 text part。文件按 mtime 缓存，编辑后下一次请求生效。
- 本地配置文件变化后自动重新注册 transform 并刷新对应域；非法内容保留上次有效状态并告警。

#### 支持字段

| 字段 | 写法 |
| --- | --- |
| `providers` | 与 `opencode.json` 的 `providers` 相同；支持 `aisdk:@ai-sdk/...` 与原生 `@opencode/ai/providers/...` 包名，`models` 下可定义模型 |
| `models` | 顶层覆盖已有模型，键为 `providerID/modelID`，值支持 `name`、`limit`、`cost`、`capabilities`、`variants`、`settings`、`headers`、`body`、`disabled` 等 |
| `agents` | 支持 `model`、`system`/`prompt`、`description`、`mode`、`hidden`、`color`、`steps`/`maxSteps`、`request`、`permissions`/`permission`、`tools`、`disabled`/`disable` 等 |
| `mcp.servers` | 与 `opencode.json` 的 `mcp.servers` 相同，支持 `local` 与 `remote` |
| `commands` | 支持 `template`、`description`、`agent`、`model`、`subagent`/`subtask`；模板支持 `$ARGUMENTS`、位置参数、无占位符追加与 `` !`命令` `` 块 |
| `skills` | 额外 skill 来源，支持本地目录与 HTTP catalog；写法为数组或 `{ "paths": [], "urls": [] }` |
| `references` | 名称到路径字符串、`{ path }` 或 `{ repository, branch }` 的映射 |
| `websearch` | `false` 关闭；`{ "provider": "<id>" }` 指定 provider；`{ "provider": "random" }` 从可用 provider 中随机选择 |

`opencode.local.json` 的字段在 `opencode.json` 生效之后由插件应用，适合放个人覆盖配置。`skills` 中 HTTP catalog 的文件物化到 `$XDG_CACHE_HOME/opencode/opencode-local-skills/<hash>/<skill-id>/`。

### 技能物化与权限

仓库根 `package.json` 声明插件入口 `dist/index.js`，`files` 只包含 `dist/`；技能内容在构建时内联。插件启动时会把 `references/`、`templates/` 等辅助文件物化到 `$XDG_CACHE_HOME/opencode/tech-docs-skills/<hash>/<skill-id>/`（默认 `~/.cache/opencode/...`）。如果 OpenCode 配置了 `external_directory` 为 `ask`/`deny`，需要放行该缓存目录。

## 目录结构

```text
skills/                                         # 根 skills/：全部手写源（中文）
  docs-research|docs-write|docs-review/         # 技术文档三个 skill
  code-construction/                           # C++ 工程 skill
package.json                                    # 统一 OpenCode 插件包（exports -> dist/index.js）
src/
  index.ts                                      # 插件入口
  config.ts                                     # agent-plugins.json 解析与校验
  manager.ts                                    # 模块启停与热重载
  shared/                                       # 路径、轮询、frontmatter 工具
  modules/
    claude-mcp.ts
    skill-override/
    newapi-provider/
    system-prompt-templates/
    skills.ts                                   # 内联 skills 注册与命令
    opencode-local/                             # 本地配置与 AGENTS.local.md 支持
test/                                           # 插件与构建脚本测试
dist/index.js                                   # esbuild 单文件产物（提交到 git）
dist/THIRD-PARTY-LICENSES                       # 内联依赖许可证
scripts/build-plugin.mjs                        # 构建与 --check
```

`.agents/skills/` 与 `skills-lock.json` 不参与打包。

## 开发

```sh
npm install
npm run build:plugin
npm run check:plugin
npm test
```

`npm run build:plugin` 会：

1. 将根 `skills/` 下全部技能的正文、frontmatter 与辅助文件内联进插件源码。
2. 用 esbuild 打包 `src/` 下全部模块到 `dist/index.js`（`@opencode/plugin` 外部化，`nunjucks`、`fast-fuzzy` 等依赖内联），并生成 `dist/THIRD-PARTY-LICENSES`。

修改 `skills/`、插件源码或版本后重新运行构建并提交生成产物；`npm run check:plugin` 检查漂移。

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

本仓库不提供 Markdown 导出 PDF/HTML 或学术论文/期刊评审流程。
