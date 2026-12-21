# opencode-plugins

面向开发者的 skills 集合与统一 OpenCode V2 插件。`skills/` 下的全部 skill 在构建时内联进插件。

## 安装

```sh
opencode plugin add 'github:45degree/opencode-plugins#main'
```

需要固定版本时，把 `main` 换成 tag 或完整 commit SHA。插件 ID 为 `45degree.opencode-plugins`。

## Skills

| Skill | 模式 | 用途 |
| --- | --- | --- |
| `docs-research` | `landscape`（默认）、`verify`、`poc` | 候选池、基线、五态证据台账；断言与数据核验；评测协议与小规模 PoC |
| `docs-write` | `selection`、`evaluation` | 结论先行的技术选型报告、算法分析与评测长文；轻量 ADR/RFC 提供模板 |
| `docs-review` | `selection`（默认）、`evaluation` | 五层审查、证据四态核验（映射调研五态台账），输出 BLOCKER/MAJOR/MINOR/NIT 报告；确认后修订 |
| `code-construction` | - | C++ 构造层判断题，含能力卡、术语表与检查清单 |

技术文档 skill 覆盖开发者文档；学术论文与期刊评审不在范围内。动笔前先确认源格式：

- **Markdown**：交付 `.md` 源码，图表用 Mermaid 代码块，不导出 PDF/HTML。
- **Typst**：交付 `.typ` 源码并编译 PDF；使用仓库薄模板与固定包版本 Lilaq 0.6.0、Fletcher 0.6.0、algorithmic 1.0.7、codly 2.0.0。

Typst 分支需要 Typst 0.15.1 与 Noto Serif/Sans CJK SC 字体：

```sh
TYPST_FONT_PATHS=/path/to/noto-cjk typst compile report.typ report.pdf
```

模板见 [tech-doc.typ](skills/docs-write/templates/typst/tech-doc.typ)，包与字体细节见 [typst-guide.md](skills/docs-write/references/typst-guide.md)。

## 插件配置

插件读取 `~/.config/opencode/agent-plugins.json`，路径遵循 `OPENCODE_CONFIG_DIR` 与 `XDG_CONFIG_HOME`。文件缺失时全部模块默认启用；修改后自动热重载。非法 JSON 或字段保留上次有效配置并告警。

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

每个模块都有 `enable`，默认 `true`；设为 `false` 时跳过该模块。

| 模块 | 作用 |
| --- | --- |
| `claude-mcp` | 读取 `globalDirectories` 下各目录的 `mcp.json` 与项目根 `.mcp.json`（由 `readProject` 控制），将 Claude 格式 `mcpServers` 注册为 OpenCode MCP；已有同名 server 保留原配置 |
| `skill-override` | 读取全局配置目录下的 `skill-override.json` 与项目 `.opencode/skill-override.json`，按 skill 名称覆盖 `description` 与 `autoinvoke` |
| `newapi-provider` | `providers` 列出 `{ base_url, groups: [{ id, name }] }`；`cache: true` 从缓存启动并在后台刷新，`false` 每次联网拉取。缺少 `providers` 时跳过该模块并告警 |
| `system-prompt-templates` | 渲染系统提示中的 Nunjucks 模板块，上下文提供 `provider`、`model`、`agent`；标签写成 `<!-- {% ... %} -->`，渲染失败的片段保留原文 |
| `skills` | 内联并注册 `skills/` 下全部 skill，注册 `tech-docs:<skill-id>` 命令；`inject` 按 ID 开关单个 skill，省略时默认注入，未注入的 skill 与命令都不注册 |
| `opencode-local` | 应用本地覆盖配置与 `AGENTS.local.md`，见下节 |

### opencode-local

#### 文件发现

- `opencode.local.json`：先读全局配置目录，再从项目根或 home 到当前工作目录逐级读取每级的 `opencode.local.json` 与 `.opencode/opencode.local.json`。对象深合并，后加载覆盖先加载；非法 JSON 的文件跳过并告警。
- `AGENTS.local.md`：读取全局配置目录与当前工作目录到项目根或 home 各层的同名文件，顺序与 `AGENTS.md` 一致。文件以 `Instructions from: <path>` 块追加到 `core/instructions` system part；找不到该 part 时追加新的 text part。文件按 mtime 缓存，编辑后下一次请求生效。
- 配置文件变化后自动重新注册 transform；非法字段跳过并告警。

#### 支持字段

| 字段 | 写法 |
| --- | --- |
| `providers` | 与 `opencode.json` 的 `providers` 相同；支持 `aisdk:@ai-sdk/...` 与原生 `@opencode/ai/providers/...` 包名，`models` 下可定义模型 |
| `models` | 顶层覆盖已有模型，键为 `providerID/modelID`，值支持 `name`、`limit`、`cost`、`capabilities`、`variants`、`settings`、`headers`、`body`、`disabled` 等 |
| `agents` | 支持 `model`、`system`/`prompt`、`description`、`mode`、`hidden`、`color`、`steps`/`maxSteps`、`request`、`permissions`/`permission`、`tools`、`disabled`/`disable` 等 |
| `mcp.servers` | 与 `opencode.json` 的 `mcp.servers` 相同，支持 `local` 与 `remote` |
| `commands` | 支持 `template`、`description`、`agent`、`model`、`subagent`/`subtask`；模板支持 `$ARGUMENTS`、位置参数、无占位符追加与 `` !`命令` `` 块 |
| `skills` | 额外 skill 来源，支持本地目录与 HTTP catalog；写法为数组或 `{ "paths": [], "urls": [] }` |
| `references` | 名称到路径字符串、`{ path }` 或 `{ repository, branch }` 的映射；对象可带 `description`、`hidden` |
| `websearch` | `false` 关闭；`{ "provider": "<id>" }` 指定 provider；`{ "provider": "random" }` 从可用 provider 中随机选择 |

`opencode.local.json` 的字段在 `opencode.json` 生效之后由插件应用，适合放个人覆盖配置。HTTP catalog 入口为 `<url>/index.json`，`skills` 每项提供 `name`、`files` 与可选 `version`；skill 文件物化到 `$XDG_CACHE_HOME/opencode/opencode-local-skills/<hash>/<skill-id>/`。

### 技能缓存与权限

仓库根 `package.json` 声明插件入口 `dist/index.js`，`files` 只包含 `dist/`；skill 内容在构建时内联。插件启动时把 `SKILL.md`、`references/`、`templates/` 等文件物化到 `$XDG_CACHE_HOME/opencode/tech-docs-skills/<hash>/<skill-id>/`（默认 `~/.cache/opencode/...`）。OpenCode 的 `external_directory` 为 `ask` 或 `deny` 时，放行该缓存目录。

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

`npm run build:plugin` 将 `skills/` 下全部 skill 的正文、frontmatter 与辅助文件内联进插件源码，用 esbuild 打包 `src/` 到 `dist/index.js`，并生成 `dist/THIRD-PARTY-LICENSES`。`@opencode/plugin` 保持外部依赖，`nunjucks`、`fast-fuzzy` 等依赖内联。

`npm test` 运行构建脚本测试、插件测试与产物漂移检查。修改 `skills/`、插件源码或版本后，重新构建并提交 `dist/`。

## 许可与归属

本仓库新增内容采用 MIT 许可证，见 [LICENSE](LICENSE)。上游灵感来源与改动说明见 [NOTICE.md](NOTICE.md)。
