# CodeBuddy 插件市场与 OpenCode 共存调研

- 调研日期：2026-12-18
- 调研对象：CodeBuddy Code CLI `2.191.3`（npm `@tencent-ai/codebuddy-code@2.191.3`）
- 结论级别说明：`[实测]` 为在隔离 `HOME=/tmp/opencode/cb-home*` 下运行 CLI 验证；`[源码]` 为检查同一 npm 包内类型定义与打包代码；`[文档]` 为仅依据官方文档，未在认证会话中实测。
- 约束：本机原本未安装 `codebuddy`，本次未修改用户真实 `~/.codebuddy` 或仓库主工作区。

## 结论摘要

1. 市场清单必须位于仓库根目录 `.codebuddy-plugin/marketplace.json`；插件本体可以在根目录（`source: "./"`）或任意子目录（`source: "./plugins/tech-docs"`）。
2. 本仓库已有根级 `skills/`，并且会加入 `.opencode/package.json`。推荐保留市场清单在仓库根，把技术文档插件放在独立子目录 `plugins/tech-docs/`，避免根级插件自动把现有 `skills/*` 全部纳入插件并把 `.opencode/` 一起复制进插件缓存。
3. 插件清单 `.codebuddy-plugin/plugin.json` 中只有 `name` 是硬性必填字段；建议提供 `name`、`version`、`description`，组件默认放在插件根 `skills/<skill>/SKILL.md`。
4. 安装流程为两步：`codebuddy plugin marketplace add 45degree/skills` 后执行 `codebuddy plugin install tech-docs@45degree-skills`；市场名默认取 `marketplace.json` 的 `name`。
5. 更新按版本缓存：只改文件不改版本，`plugin update` 不会刷新缓存；提升 `version` 后才生成新缓存目录并切换。
6. 文档声称 Git 市场 URL 可用 `#v1.0.0` 固定 tag，但 CLI `2.191.3` 实测 `owner/repo#ref` 被拒绝，`https://github.com/...#main` 克隆失败；当前可靠固定方式是插件条目使用 `git-subdir` 的 `ref` 或 40 位 `sha`，或在仓库发布 tag 并依赖版本提升。
7. CLI `2.191.3` 不读取 `.opencode/package.json` 和 `.agents/skills/`；项目级技能只扫 `.codebuddy/skills/`。但插件根若为 `./`，根级 `skills/` 会被当作插件技能扫描。
8. 插件技能文档口径是 `/plugin-name:skill-name` 命名空间化并可由模型自动触发；CLI 源码在无重名时保留原名、重名时加插件前缀，已认证交互会话中的实际斜杠调用仍需后续实测。

## 一、清单结构与字段

### 1.1 `.codebuddy-plugin/marketplace.json`

官方文档位置：<https://www.codebuddy.cn/docs/cli/plugin-marketplaces>（“创建自己的市场”“插件条目配置”“插件来源类型”）。

`[文档]` 顶层必需字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string | 市场标识符，建议 kebab-case；安装时 `<plugin>@<marketplace>` 使用此名 |
| `owner` | object | 维护者信息，示例包含 `name`、`email`；公开仓库也有写 `url` |
| `plugins` | array | 插件条目列表 |

可选顶层字段：`description`、`version`、`allowCrossMarketplaceDependenciesOn`、`metadata`、`provider`。

`[文档]` 插件条目字段：

- 必需：`name`、`source`、`description`。
- 可选元数据：`version`、`author`、`homepage`、`repository`、`license`、`keywords`、`category`、`strict`（默认 `true`）、`defaultEnabled`、`dependencies`。
- 当 `strict: false` 时，条目可直接写 `commands`、`agents`、`skills`、`hooks`、`mcpServers` 作为完整清单；`strict: true`（默认）要求插件目录里有 `plugin.json`。
- `allowCrossMarketplaceDependenciesOn` 仅对根市场生效，用于允许跨市场自动安装依赖。

`source` 取值：

- 本地相对路径字符串：`"./plugins/tech-docs"` 或 `"./"`，相对于市场根目录。
- `{ "source": "github", "repo": "owner/repo" }`
- `{ "source": "url", "url": "https://..." }`
- `{ "source": "git-subdir", "url": "https://github.com/owner/repo.git", "path": "plugins/tech-docs", "ref": "v1.0.0" }`，也可用 `sha`（40 位完整 SHA，优先级高于 `ref`）；`repo` 可替代 `url`；`subdir` 是 `path` 的历史别名。
- 同一包类型定义还列出 `local`、`archive`、`provider`、`npm`、`pip` 等来源类型。

`[源码]` 类型定义：npm 包内 `dist-server/types/vendor/cbc-plugins/node/plugins/plugin-protocol.d.ts` 中的 `MarketplaceManifest`、`MarketplacePluginEntry`、`PluginSource`、`PluginSourceType`。

`[实测]` CLI `plugin validate` 的实际校验较文档宽松：只硬性要求 `plugins` 为数组且每项有 `name`、`source`；缺少 `plugins[].description`、`plugins[].version` 只给 warning。它没有强制校验顶层 `name`、`owner`。但运行时和示例都依赖 `name`，建议完整填写。

### 1.2 `.codebuddy-plugin/plugin.json`

官方文档位置：<https://www.codebuddy.cn/docs/cli/plugins-reference>（“三、插件清单架构（plugin.json）”“五、插件目录结构”）、<https://www.codebuddy.cn/docs/cli/plugins>（“plugin.json 清单格式”）。

`[文档]` `[源码]` `[实测]`：

- 位置：插件根目录 `.codebuddy-plugin/plugin.json`；兼容 `.workbuddy-plugin/plugin.json` 和 `.claude-plugin/plugin.json`。
- 清单本身可选；包含清单时只有 `name` 是必填字段。`name` 同时是插件技能/代理的命名空间前缀。
- 元数据字段：`version`（semver，强烈建议写；影响更新缓存键）、`description`、`author{name,email?,url?}`、`homepage`、`repository`、`license`、`keywords`、`category`、`defaultEnabled`（默认 `true`）、`dependencies`、`userConfig`、`settings`。
- 组件路径字段：`commands`、`agents`、`skills`（string 或 string[]），`hooks`（路径/对象/数组），`mcpServers`，`lspServers`，`outputStyles`，`experimental.themes/monitors`。
- 默认目录：

```text
<plugin-root>/
├── .codebuddy-plugin/
│   └── plugin.json          # 只有清单放在这里
├── skills/<name>/SKILL.md   # 推荐
├── commands/*.md            # 旧式斜杠命令
├── agents/*.md
├── hooks/hooks.json
├── mcp.json | .mcp.json     # mcp.json 优先
├── .lsp.json
├── bin/
├── settings.json
├── scripts/ / references/   # 插件自用辅助文件
├── LICENSE
└── CHANGELOG.md
```

- 路径规则：组件路径必须相对插件根，文档要求以 `./` 开头；`.codebuddy-plugin/` 只能放清单，`skills/`、`commands/`、`agents/`、`hooks/` 必须位于插件根目录。
- `[文档]` 称 `commands`、`agents`、`skills` 自定义路径会替换默认目录；`[源码]` CLI `2.191.3` 的 `SkillExtensionLoader.load` 实际会先加载自定义 `skills` 路径，再扫描默认 `<plugin-root>/skills/`（按路径去重），并额外支持 `<plugin-root>/SKILL.md`。因此不要把自定义路径当作排除根 `skills/` 的手段；其他组件未逐项验证。
- 插件安装后位于只读快照缓存，无法引用插件根目录外的文件（`../shared` 不会被复制）；指向同一市场内其他位置的符号链接在缓存复制时会解引用并复制目标内容，指向市场外的符号链接被跳过（文档“插件缓存和文件解析”）。

### 1.3 公开仓库实例

`[文档]` 抽样自 GitHub，已核对清单内容：

| 仓库 | 结构 | 关键点 |
| --- | --- | --- |
| [Tencent-RTC/agent-skills](https://github.com/Tencent-RTC/agent-skills) | 根市场 + 根插件 | `.codebuddy-plugin/marketplace.json` 条目 `source: "./"`；同一仓库还包含 `.claude-plugin/`、`.agents/plugins/marketplace.json` 等宿主目录 |
| [tanweai/pua](https://github.com/tanweai/pua) | 根市场 + 根插件 | `source: "./"`；根 `.codebuddy-plugin/plugin.json`；根 `skills/*`。`[实测]` 从 GitHub 添加并安装成功 |
| [Tencent/tencent-edgeone-agent-plugins](https://github.com/Tencent/tencent-edgeone-agent-plugins) | 根市场 + 根插件 | `source: "./"`；根 `.codebuddy-plugin/plugin.json`；带有 Claude 的 `$schema` 字段 |
| [EveryInfra/everyinfra-agent-plugins](https://github.com/everyinfra/everyinfra-agent-plugins) | 多宿主目录 + 子目录插件 | 条目 `source: "./plugins/everyinfra"`；插件清单含 `"skills": "./skills/"`、`defaultEnabled: false`、`userConfig` |
| [labring/sealos-skills](https://github.com/labring/sealos-skills) | 子目录插件 | 条目 `source: "./plugins/sealos"` 且 `strict: false`；没有 `.codebuddy-plugin/plugin.json`，靠市场条目补齐。`[实测]` 从 GitHub 添加并安装成功 |
| [nowledge-co/community](https://github.com/nowledge-co/community) | 子目录插件 | 条目 `source: "./nowledge-mem-codebuddy-plugin"`；插件清单靠默认 `skills/` 目录 |
| [zilliztech/memsearch](https://github.com/zilliztech/memsearch) | 子目录插件 + 自定义路径 | 条目 `source: "./plugins/claude-code"`；插件清单里 `"hooks": "./.codebuddy-plugin/hooks.json"` |

## 二、单插件与多插件声明方式

- 单插件、根目录插件：市场清单仍在 `.codebuddy-plugin/marketplace.json`，条目写 `"source": "./"`，插件根就是仓库根，`.codebuddy-plugin/plugin.json` 与 `skills/` 也在根。`[实测]` 该模式可从 GitHub 安装（以 `tanweai/pua` 验证，写入缓存 `~/.codebuddy/plugins/cache/pua-skills/pua/3.5.1` 并记录 `gitCommitSha`）。
- 单插件放子目录：市场清单在仓库根，条目写 `"source": "./plugins/<name>"`；子目录是插件根，有自己的 `.codebuddy-plugin/plugin.json` 与 `skills/`。`[实测]` 本地目录市场同时声明根插件与子目录插件并分别安装成功；子目录插件缓存只包含该子目录内容，没有带出仓库根其他目录。
- 多插件：同一个根 `marketplace.json` 的 `plugins` 数组放多个条目，每个条目 `source` 指向不同子目录或远端源。公开仓库里 `zilliztech/memsearch`、`EveryInfra` 采用子目录插件；`labring/sealos-skills` 用 `strict: false` 省略了 `.codebuddy-plugin/plugin.json`，但本例存在多宿主清单文件，建议新仓库直接用独立 `.codebuddy-plugin/plugin.json` + 默认 `strict: true`，避免“插件清单与市场条目冲突”错误。
- 市场根必须是仓库根：`[文档]` `owner/repo` 方式添加的仓库需在根包含 `.codebuddy-plugin/marketplace.json`；`[源码]` CLI 克隆后只在检出根依次查找 `.codebuddy-plugin/`、`.workbuddy-plugin/`、`.claude-plugin/` 下的 `marketplace.json`。无法通过 `owner/repo` 指向仓库子目录里的市场清单。本地路径可直接添加包含清单的目录，或直接传 `marketplace.json` 文件路径；HTTP URL 市场只能拉清单和相对清单，包含本地技能文件的插件应改用 Git/ZIP 或远端插件源（文档“URL 型市场的相对路径问题”）。插件目录则可以在任意子目录。

## 三、技能：命名空间、调用与自动触发

官方文档位置：<https://www.codebuddy.cn/docs/cli/skills>、<https://www.codebuddy.cn/docs/cli/plugins>。

- 目录与格式：`skills/<skill-name>/SKILL.md`，支持子目录递归（源码最大深度 5），也支持插件根直接放 `SKILL.md`。`SKILL.md` 使用 YAML frontmatter，字段包括 `name`（未写时用目录名）、`description`、`allowed-tools`、`disable-model-invocation`、`user-invocable`、`context`、`agent`、`model`、`hooks`。
- 变量：`${CODEBUDDY_PLUGIN_ROOT}` 指向插件安装根，`${CODEBUDDY_SKILL_DIR}` 指向当前 `SKILL.md` 目录；兼容 `${CLAUDE_PLUGIN_ROOT}` 等别名。`${CODEBUDDY_PLUGIN_ROOT}` 仅在插件来源技能中可用。
- 调用名称：`[文档]` 明确说明插件技能始终以 `/plugin-name:skill-name` 形式命名空间化，前缀是 `plugin.json` 的 `name`；例如插件名 `tech-docs`、技能目录 `docs-write` 对应 `/tech-docs:docs-write`。修改 `plugin.json` 的 `name` 会改变命名空间前缀。
- `[源码]` CLI `2.191.3` 的行为细节：加载的插件技能带有 `source: "plugin"` 和 `pluginInfo { pluginName, marketplaceName }`，技能 id 为 `plugin:<plugin>@<marketplace>`；`findSkillByName` 支持用 `pluginName:原名` 限定名查找（工具调用侧）；`qualifyConflictingPluginSkills` 仅在多个插件技能原名冲突时把内部 `name` 改成 `pluginName:原名`，无冲突时仍保持原名；斜杠命令处理函数按技能 `name` 精确匹配。由于未在已认证交互会话中实际输入验证，`/tech-docs:docs-write` 与裸 `/docs-write` 在交互界面的最终可用形式建议安装后实测；文档口径以 `/plugin-name:skill-name` 为准。
- 自动触发：`[文档]` 技能由模型根据任务与 `description` 自动选择调用，项目级优先于用户级；`disable-model-invocation: true` 让技能不进入模型 Skill 工具，只能手动 `/skill-name` 调用；`user-invocable: false` 让技能从 `/` 菜单隐藏，仅供模型/其他技能调用。插件技能不受 `skillOverrides` 设置影响，在 `/skills` 中显示为 `locked by plugin`，通过 `/plugin` 管理。`[源码]` 解析了上述 frontmatter 开关，但自动触发效果未做真实模型会话实测。
- 辅助文件：技能目录里的 `references/`、`scripts/` 等必须位于插件根内。安装到市场插件缓存后，插件不能引用根之外的共享文件；同一市场内其他位置的符号链接会在复制时解引用（文档已说明，源码缓存复制也确认仅复制插件根，子目录插件只带自己的文件）。

## 四、安装、更新与固定版本

### 4.1 命令

`[实测]` CLI 帮助确认的命令（官方文档“六、CLI 命令参考”）：

```bash
# 添加市场；GitHub 简写或显式 Git URL 均可
codebuddy plugin marketplace add 45degree/skills
codebuddy plugin marketplace add https://github.com/45degree/skills.git
codebuddy plugin marketplace add /path/to/repo --name 45degree-skills

# 查看/刷新/删除市场
codebuddy plugin marketplace list
codebuddy plugin marketplace update 45degree-skills
codebuddy plugin marketplace remove 45degree-skills

# 安装插件，默认 scope 为 user
codebuddy plugin install tech-docs@45degree-skills
codebuddy plugin install tech-docs@45degree-skills --scope project

# 管理已安装插件
codebuddy plugin list --json
codebuddy plugin update tech-docs@45degree-skills
codebuddy plugin uninstall tech-docs@45degree-skills
codebuddy plugin enable tech-docs@45degree-skills
codebuddy plugin disable tech-docs@45degree-skills
codebuddy plugin validate /path/to/repo

# 交互模式会话内对应命令
/plugin marketplace add 45degree/skills
/plugin install tech-docs@45degree-skills
/reload-plugins
```

- 作用域：`user`（默认，`~/.codebuddy/settings.json`）、`project`（`.codebuddy/settings.json`）、`local`（`.codebuddy/settings.local.json`）。
- 市场源存放在 `~/.codebuddy/plugins/marketplaces/<marketplace-name>`，插件运行使用版本化缓存 `~/.codebuddy/plugins/cache/<marketplace>/<plugin>/<version>`，注册表为 `~/.codebuddy/plugins/installed_plugins.json`（`[实测]` 隔离 HOME 中确认）。
- 市场名默认来自 `marketplace.json` 的 `name`：实测添加 `tanweai/pua` 得到市场名 `pua-skills`，安装命令为 `pua@pua-skills`；添加 `labring/sealos-skills` 得到 `sealos`，安装命令为 `sealos@sealos`。

### 4.2 更新行为

`[文档]` 与 `[实测]`：

- 缓存键优先级：`plugin.json` 的 `version` > 市场条目的 `version` > Git commit SHA（无显式版本时取 12 位 SHA）> `unknown`；Git 来源安装后 registry 记录 `gitCommitSha`。
- 同版本不刷新内容：修改本地插件文件但保持 `0.2.0`，执行 `marketplace update` + `plugin update` 后命令输出成功，但缓存 `0.2.0` 中仍是旧内容，没有新目录。
- 提升版本才切换：将 `plugin.json` 版本改为 `0.3.0`，执行 `marketplace update` + `plugin update` 后新增 `0.3.0` 缓存目录并更新 registry，旧 `0.2.0` 目录仍留在磁盘。
- 修改插件内容后必须递增 `version`，否则老用户更新不会拿到变更；更新/安装后运行 `/reload-plugins` 使会话生效。
- 第三方和本地市场默认不开启自动更新；官方市场默认开启。`--no-plugin-management` 为只读宿主开关，普通 CLI 默认具备管理权限。

### 4.3 分支/tag/commit 固定

- `[文档]` 示例：`/plugin marketplace add https://gitlab.com/company/plugins.git#v1.0.0`。
- `[实测]` CLI `2.191.3`：
  - `codebuddy plugin marketplace add 'Tencent-RTC/agent-skills#main'` 失败：`Unsupported source format ... Invalid URL`。`owner/repo` 简写不接受 `#ref`。
  - `codebuddy plugin marketplace add 'https://github.com/labring/sealos-skills.git'` 成功（`type: git`）。
  - 同一 URL 加 `#main` 或 `#v2.0.0` 均失败：`Failed to install GitHub marketplace: Failed to clone repository: 重定向：https://github.com/labring/sealos-skills`。直接执行 `git ls-remote 'https://github.com/45degree/skills.git#main'` 也报仓库不存在。原因是源码把带 `#ref` 的 URL 原样传给 `git clone --depth 1`，Git 不支持 URL fragment。结论：当前版本 `#ref` 市场固定不可靠，不要把文档示例当作可用能力。
- `[实测]` 插件条目级固定可用：在 `marketplace.json` 里把插件 `source` 写成对象并带 `ref` 或 `sha`：

```json
{
  "name": "tech-docs",
  "source": {
    "source": "git-subdir",
    "url": "https://github.com/45degree/skills.git",
    "path": "plugins/tech-docs",
    "ref": "v1.0.0"
  },
  "description": "Developer technical documentation skills"
}
```

  - `git-subdir` 使用 `git clone --filter=tree:0 --no-checkout --depth 1 [--branch ref]` 做 sparse checkout；`sha` 会 fetch 并校验 40 位 commit SHA，优先级高于 `ref`。`[实测]` 用本地 bare 仓库 `file://` 验证了 `git-subdir` 的 `ref` 和 `sha`，以及 `{ "source": "url", "url": "...", "ref": "..." }` 三种写法均安装成功，registry 的 `gitCommitSha` 与目标 tag 对应。
  - 若坚持用本地 `source: "./plugins/tech-docs"`，插件内容随市场仓库 checkout 走；当前无法可靠用 `#tag` 固定市场 checkout，需要硬固定时改用 `git-subdir`（或 `url`/`github`）插件源的 `sha` 字段。文档提到的依赖 semver 解析使用 `{plugin-name}--v{version}` Git tag，仅适用于插件依赖版本约束，不是市场 checkout 固定。

## 五、与 `.opencode/package.json`、现有 `skills/` 和 `.agents/skills/` 共存

- `.opencode/package.json`：`[源码]` 在 CLI 打包代码中未找到任何 `.opencode` 引用；市场与插件只读取 `.codebuddy-plugin`/`.workbuddy-plugin`/`.claude-plugin`。`[实测]` 本地市场根插件安装时把 `.opencode/package.json` 原样复制进了插件缓存，但不会被 CodeBuddy 解析；子目录插件安装时缓存里没有根 `.opencode`。
- 现有根 `skills/`：
  - `[源码]` CodeBuddy 项目级技能扫描目录是 `.codebuddy/skills`（由 `getProjectSkillsDir` 拼出 `.codebuddy` + `skills`），用户级是 `~/.codebuddy/skills`；仓库根 `skills/` 不会作为项目技能自动加载，也不存在 `.agents/skills` 发现逻辑（打包代码中 `.agents/skills` 只出现在文件系统写入白名单路径里）。
  - 但如果 CodeBuddy 插件的 `source` 是 `./`，插件根就是仓库根；插件加载器会扫描插件根 `skills/`，现有 `code-construction`、`cpp-architecture-check`、`cpp-architecture-setup` 等都会成为该插件技能，并随插件安装一起复制到缓存。`[实测]` 在临时根插件夹具中，安装后缓存同时包含根 `skills/existing`、`skills/hello`、`.agents/skills/agenthelp` 和 `.opencode/package.json`。
  - 又因为 `2.191.3` 的技能加载器会合并自定义 `skills` 路径与默认 `skills/`，即使在 `plugin.json` 里把 `skills` 指到别处，根 `skills/` 仍会被扫描（除非不使用根插件）。
- `.agents/skills/`：当前仓库 `.gitignore` 忽略了 `.agents/skills` 和 `.codebuddy/skills`，`main` 分支并未跟踪它们（仅本地存在）；CodeBuddy 不将其作为项目技能目录，也不会在插件根下自动扫描 `.agents/skills/`。`[实测]` 根插件夹具把 `.agents/skills/agenthelp/SKILL.md` 复制进缓存，但加载器只遍历 `skills/`、根 `SKILL.md` 和 manifest `skills` 路径，不会读取 `.agents/skills/`。
- 因此：把插件放到 `plugins/tech-docs/` 可同时隔离现有 `skills/`、`.agents/skills/` 和 `.opencode/`，不改变现有仓库技能安装方式；根插件模式不适合本仓库。
- 共享源注意：CodeBuddy 安装插件时会复制插件根目录；若插件引用 `../../skills/...` 或 `.opencode/` 之外文件，安装后路径遍历会失效。跨宿主共享技能源的方式（生成副本、符号链接、构建步骤）由 ticket 03/05 决定；CodeBuddy 侧要求最终技能文件与 `references/`/`scripts/` 位于插件根内，或用指向同市场内的符号链接。

## 六、推荐目录与清单草案

推荐：市场清单留在仓库根，插件放子目录，三个技能源文件都放进插件根，现有根 `skills/` 不动。

```text
/home/qijinwen/skills
├── .codebuddy-plugin/
│   └── marketplace.json
├── .opencode/
│   └── package.json                # OpenCode 侧由 ticket 03 确定；CodeBuddy 忽略
├── plugins/
│   └── tech-docs/
│       ├── .codebuddy-plugin/
│       │   └── plugin.json
│       └── skills/
│           ├── docs-research/
│           │   └── SKILL.md
│           ├── docs-write/
│           │   └── SKILL.md
│           └── docs-review/
│               └── SKILL.md
├── skills/                         # 现有技能，保持原样，不被 tech-docs 插件暴露
├── skills-lock.json
└── .gitignore
```

根 `.codebuddy-plugin/marketplace.json` 草案（已在临时目录通过 `codebuddy plugin validate`、`marketplace add`、`install` 验证）：

```json
{
  "name": "45degree-skills",
  "description": "45degree skills for developer technical documentation",
  "owner": {
    "name": "45degree"
  },
  "version": "0.1.0",
  "plugins": [
    {
      "name": "tech-docs",
      "source": "./plugins/tech-docs",
      "description": "Developer technical documentation skills: research, writing, and review with Markdown/Mermaid and Typst workflows.",
      "version": "0.1.0",
      "author": {
        "name": "45degree"
      },
      "repository": "https://github.com/45degree/skills",
      "license": "CC-BY-NC-4.0",
      "keywords": [
        "technical-writing",
        "documentation",
        "mermaid",
        "typst"
      ],
      "strict": true
    }
  ]
}
```

`plugins/tech-docs/.codebuddy-plugin/plugin.json` 草案：

```json
{
  "name": "tech-docs",
  "version": "0.1.0",
  "description": "Developer technical documentation skills: research, writing, and review.",
  "author": {
    "name": "45degree"
  },
  "homepage": "https://github.com/45degree/skills",
  "repository": "https://github.com/45degree/skills",
  "license": "CC-BY-NC-4.0",
  "keywords": [
    "technical-writing",
    "documentation",
    "mermaid",
    "typst"
  ],
  "skills": "./skills/"
}
```

说明：

- `license` 使用上游约束对应的 `CC-BY-NC-4.0`（SPDX 标识）；如仓库另有统一许可证，以最终仓库决定为准。
- 市场条目 `name` 与插件 `plugin.json` 的 `name` 保持一致，避免名称不一致导致安装查找失败；实测中一个公开仓库条目名与 `.claude-plugin/plugin.json` 名称不同，`plugin install` 报 `Plugin ... is not found in marketplace ...`，原因未进一步定位，建议避免。
- 安装命令：

```bash
codebuddy plugin marketplace add 45degree/skills
codebuddy plugin install tech-docs@45degree-skills
/reload-plugins
```

- 若以后需要硬固定版本，可将市场条目 `source` 换成 `git-subdir` 对象并加 `sha`/`ref`，命令不变；本地 `source: "./plugins/tech-docs"` 的更新通过提升 `version` 控制。
- 若选择根插件方案（不推荐），需要根 `.codebuddy-plugin/plugin.json` 并接受现有 `skills/` 全部进入插件、且 `.opencode/`/`.agents/` 被复制进缓存。

## 七、验证记录与未实测项

### 已实测（隔离 HOME，不自修改全局配置）

- `codebuddy plugin validate`：临时市场与插件清单通过；缺 `version` 仅有 warning；完整草案通过。
- 本地目录市场添加 + 安装根插件与子目录插件：两者均成功；子目录插件缓存只包含子目录内容。
- GitHub 远端市场：`tanweai/pua` 添加并安装 `pua@pua-skills` 成功；`labring/sealos-skills` 添加并安装 `sealos@sealos` 成功；缓存目录与 `gitCommitSha` 已核对。
- 本地 bare Git 仓库验证 `git-subdir` + `ref`/`sha`、`url` + `ref` 安装成功，commit 与 tag 对应。
- 更新：同版本不刷新缓存；提升版本后新增版本缓存目录。
- `#ref`：`owner/repo#main` 报格式错误；Git URL 加 `#main`/`#v2.0.0` 克隆失败，不加 fragment 成功。
- 共存：根插件缓存包含 `.opencode`、`.agents/skills` 和根 `skills`；子目录插件只含插件根文件。

### 仅文档/源码依据或未实测

- 已认证交互会话中 `/tech-docs:docs-write` 与 `/docs-write` 哪个可用、模型自动触发效果、`disable-model-invocation`/`user-invocable` 的端到端行为：仅文档 + 源码检查，未实测。
- Git URL 的 `#ref` 在 GitLab/Bitbucket 或其他版本 CLI 的行为：只验证 GitHub CLI `2.191.3` 失败；没有测试其他主机或其他 CLI 版本。
- `git-subdir` 的 `ref`/`sha` 只用本地 `file://` bare 仓库验证，尚未用 GitHub 私有/公有仓库验证鉴权与稀疏检出。
- 自定义 `commands`/`agents` 路径是否真的替换默认目录、`.claude-plugin` 兼容清单的细节、hooks/MCP 路径行为：主要依据文档，未逐项实测。
- `strict: false` 的完整行为：仅参考公开仓库与文档，未单独构造夹具验证。
- 跨宿主共享技能源方案（CodeBuddy 插件目录与 OpenCode `.opencode` 包如何共享 `SKILL.md`）：取决于 ticket 03/05，本报告只给出 CodeBuddy 侧隔离布局约束。
