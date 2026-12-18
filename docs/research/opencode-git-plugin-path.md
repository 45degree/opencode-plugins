# OpenCode V2 插件包与 `.opencode` 子目录安装调研

调研对象：本机 `opencode v2.6.3`（`/usr/bin/opencode`）、npm `@opencode/plugin@2.6.3`、官方文档。实测均使用 `/tmp/opencode` 下的隔离 `HOME` 与 `XDG_CONFIG_HOME` / `XDG_CACHE_HOME` / `XDG_DATA_HOME` / `XDG_STATE_HOME`，未改动用户真实 OpenCode 配置，也未改动主工作树。

标记约定：

- **已实测**：在隔离环境里实际执行命令、启动隔离 server 或调用本地 API 得到的结果。
- **仅文档/源码依据**：来自官方文档、npm 类型定义或 `opencode v2.6.3` 二进制内嵌源码，未做端到端实测。

## 结论摘要

1. `.opencode/package.json` 可以作为 V2 插件包，`opencode plugin add 'git+file:///...#main::path:.opencode'` 实测成功，`::path:.opencode` 接受点目录。远端 `github:45degree/skills#main::path:.opencode` 未实际拉取，因为 `main` 上目前没有 `.opencode/` 包。
2. 插件包只需要 `.opencode/package.json` 中存在有效的 `name` 与 `version`；缺少 `package.json` 或 `{}` 会让 `plugin add` 失败。`type: "module"`、`exports`、`files`、`@opencode/plugin` 依赖属于官方文档推荐字段，v2.6.3 运行时对缺失 `type`/`exports`/依赖有回退能力，但发布包应按文档写全。
3. 安装结果落在全局配置与缓存：配置写入 `$XDG_CONFIG_HOME/opencode/opencode.json` 的 `plugins` 数组，规格原样保存；代码装在 `$XDG_CACHE_HOME/opencode/npm/git-<repo>-<hash>/<timestamp>/node_modules/<package-name>/`，`package-lock.json` 的 `resolved` 固定到完整 commit SHA 并保留 `::path:.opencode`。
4. 分支、tag、commit 都能安装；`resolved` 总是记录完整 commit SHA。分支是否自动跟进更新仅见文档（分支启动时与每 24 小时检查；tag、完整 commit、精确版本固定），`plugin check/update` 在隔离环境未成功枚举包插件，属于未实测项。
5. `.opencode` 作为 npm 包根只打包它自己的目录。`npm pack` 会忽略 `files` 里的 `../...`，仓库根目录现有的 `skills/` 不会随 `::path:.opencode` 安装。共享技能文件必须放在 `.opencode/` 内（推荐 `.opencode/skills/<id>/`），或增加构建复制步骤。
6. 插件代码要用模块自身路径（`import.meta.url` 推导包根）解析 `SKILL.md`、`references/`、`scripts/`，不要用 `process.cwd()`。实测安装后同目录辅助文件保留，脚本可执行位保留。
7. `ctx.skill.transform(editor => editor.add(...))` 实测可用；命令用 `ctx.command.transform(editor => editor.add(...))`，agent 用 `ctx.agent.transform(editor => editor.update(id, ...))`。注册后 `/api/skill`、`/api/command`、`/api/agent` 与 `opencode debug agents --standalone` 均能看到。
8. `Skill.Info.content` 应传 `SKILL.md` 正文（去掉 frontmatter）。实测把整份含 frontmatter 的文件传给 `content`，上下文里就原样出现 frontmatter。
9. 插件新增技能的 `path` 必须指向真实存在的 `SKILL.md` 绝对路径。二进制源码显示模型加载时会用 `dirname(path)` 作为 base directory，并在 `basename(path) === "SKILL.md"` 时扫描同目录文件（最多 10 个）写入 `<skill_files>`；但实验性接口 `/api/experimental/skill/:id/file/*` 对 transform 注册的技能只能读 `SKILL.md`，读 `references/guide.md` 返回 404（实测）。
10. `.opencode/` 同时是项目配置目录：`.opencode/package.json` 本身不会被当成配置插件自动加载；但项目内的 `.opencode/skills/` 会被自动发现。实测在仓库根运行 OpenCode 时，磁盘技能与插件注册的同 ID 技能只保留一个条目，磁盘副本覆盖插件副本，没有报错。不要把插件入口再放进 `.opencode/plugins/`，否则项目内会额外自动加载。

## 包结构与字段

### 官方文档要求

`https://opencode.ai/docs/build/plugins.md` 给出 V2 包结构：

```json title=".opencode/package.json"
{
  "name": "opencode-acme-plugin",
  "version": "1.0.0",
  "type": "module",
  "exports": {
    ".": "./src/index.ts",
    "./tui": "./src/tui.tsx",
    "./gui-experimental": "./gui/plugin.toml",
    "./rpc": "./src/rpc.ts"
  },
  "files": ["src", "gui"],
  "dependencies": {
    "@opencode/plugin": "latest"
  }
}
```

文档要点：

- Server 入口可以是 `exports` 的 `"."` 或 `"./server"`。
- 一个包可以同时导出 server、TUI、GUI、RPC；只要 server 部分时，提供 `.` 即可。
- 本地插件目录有 `package.json` 的 `name` 和 `exports` 时按 exports 加载；没有时按根目录文件名回退：`server` 否则 `index`，以及 `tui`、`rpc`、`plugin.toml`。
- 插件 `id` 来自 server 部分的 `Plugin.define({ id, ... })`；包名不是插件 ID。
- 文档要求已发布插件依赖与目标 OpenCode 版本兼容的 `@opencode/plugin`。

`https://opencode.ai/docs/build/plugins/migrate-v1.md` 补充：

- V1 的 `@opencode-ai/plugin` 函数式插件不能在 V2 运行；V2 用 `@opencode/plugin` 与 `Plugin.define`。
- 每个 V2 插件必须有稳定 `id`，storage 与诊断信息都按它区分。
- V2 扫描 `.opencode/plugin/` 与 `.opencode/plugins/`，新插件放 `.opencode/plugins/`；配置里的本地路径必须是目录，单文件会被跳过。

### 版本与依赖

- 本机 `opencode v2.6.3`；npm 上 `@opencode/plugin` 最新版本同为 `2.6.3`（`npm view @opencode/plugin versions`）。
- `@opencode/plugin@2.6.3` 的 `package.json` 导出 `.` 对应 `dist/promise/index.d.ts`，另有 `./effect`、`./tui`、`./gui-experimental/*` 等。
- **已实测**：不声明 `@opencode/plugin` 依赖的插件包仍能加载。二进制内嵌源码包含 `@opencode/plugin`、`@opencode/plugin/promise/*`、`effect` 等宿主模块映射，并报错提示插件必须使用宿主提供的 `effect` 和 `@opencode/plugin`。但官方文档要求声明依赖，TypeScript 类型检查也需要它；建议声明与 OpenCode 版本一致的 `2.6.3`（或用 `^2.6.3`；若要严格跟随本机运行时，精确到 `2.6.3`）。

### 运行时字段兼容性实测

以本地 git 仓库的 `.opencode/` 子目录执行 `opencode plugin add 'git+file:///...#main::path:.opencode'`，然后运行 `opencode debug agents --standalone` 判断是否加载：

| 变体 | 结果 |
| --- | --- |
| 缺少 `.opencode/package.json` | 安装失败：`NpmInstallFailedError`，`Could not read package.json .../.opencode/package.json` |
| `.opencode/package.json` 为 `{}` | 安装失败：npm reify 抛 `TypeError` |
| 只有 `name`、`version`，根目录有 `index.ts` | 安装并加载成功（回退根文件） |
| 缺少 `type: "module"`，`exports` 指向 `.ts` 或 ESM `.js` | 加载成功（Bun 转译；文档仍要求写 `type: "module"`） |
| 缺少 `exports`，根目录有 `index.ts` | 加载成功（回退根文件） |
| 只有 `main`，没有 `exports` | 加载成功 |
| `exports` 只提供 `"./server": "./index.ts"` | 加载成功 |
| 没有 `@opencode/plugin` 依赖 | 加载成功（宿主注入模块） |

结论：`.opencode/package.json` 本身和有效 npm 包元数据（`name`、`version`）是实测必需；其余字段按官方文档写全最稳妥。源码中的入口解析函数会先尝试包 `name` 的 `server` 子路径、再尝试 `.`，失败后回退根目录 `server`/`index` 文件。

## 安装命令与 ref 固定

### 命令

```sh
# 跟踪 main 分支（官方语法；本仓库 main 目前尚无 .opencode/，尚未对真实远端执行）
opencode plugin add 'github:45degree/skills#main::path:.opencode'

# 固定到 tag
opencode plugin add 'github:45degree/skills#v1.0.0::path:.opencode'

# 固定到完整 commit（推荐发布/复现）
opencode plugin add 'github:45degree/skills#<40位commit-sha>::path:.opencode'
```

官方文档说明：`plugin add` 支持 npm 版本/标签/范围与 npm 兼容 Git 规格，Git 仓库支持 hosted shortcut、HTTPS、SSH 和 `::path:` 仓库子目录选择器；不支持 tarball 与 npm alias。`plugin add` 写入全局配置（`~/.config/opencode/opencode.json`，可由 `XDG_CONFIG_HOME` 改变位置）。

其它管理命令（文档 `/docs/plugins.md`）：`opencode plugin list`、`list --builtin`、`check`、`update [target]`、`remove <target>`。

### 实测的本地等价安装

```sh
HOME=/tmp/opencode/iso/home \
XDG_CONFIG_HOME=/tmp/opencode/iso/config \
XDG_CACHE_HOME=/tmp/opencode/iso/cache \
XDG_DATA_HOME=/tmp/opencode/iso/data \
XDG_STATE_HOME=/tmp/opencode/iso/state \
opencode plugin add 'git+file:///tmp/opencode/plugin-src#main::path:.opencode'
```

输出：`Plugin "git+file:///tmp/opencode/plugin-src#main::path:.opencode" installed and added to /tmp/opencode/iso/config/opencode/opencode.json`。

### 落盘位置（已实测）

- 全局配置：`$XDG_CONFIG_HOME/opencode/opencode.json`

```json
{
  "plugins": [
    "git+file:///tmp/opencode/plugin-src#main::path:.opencode"
  ]
}
```

配置中保存用户输入的原规格，不把分支改写成 SHA。

- npm 安装缓存：`$XDG_CACHE_HOME/opencode/npm/git-<repo>-<hash>/<timestamp>/`
  - `package.json`：依赖项为 `<包名>: <原始git规格>`
  - `package-lock.json`：`node_modules/<包名>` 的 `resolved` 固定为 `git+...#<完整40位SHA>::path:.opencode`
  - `node_modules/<包名>/`：实际执行代码和随包文件；OpenCode 日志中的 `entrypoint=file://...` 指向这里
- 缓存目录按规格和缓存包名分桶，同一规格重装/升级会出现新的时间戳目录；旧目录可能保留。

### ref 行为

**已实测**（本地仓库，`main` 先有两个提交 `c1`、`c2`）：

- `#main::path:.opencode` 安装后 lock 的 `resolved` 是 `c2` 的完整 SHA。
- `#v1::path:.opencode`（tag 指向 `c1`）安装后 `resolved` 是 `c1` 的完整 SHA。
- `#<c1完整SHA>::path:.opencode` 安装后 `resolved` 是 `c1` 的完整 SHA。
- 在 `main` 新增 `c3` 后，在隔离环境执行 `opencode plugin check --standalone` 返回 `No package plugins found`，`plugin update --standalone` 返回 `No plugin updates available`，未触发更新；这可能与 standalone 实例未加载该位置插件库存有关。**分支自动更新、check/update 行为属于未实测项。**

**仅文档依据**（`https://opencode.ai/docs/plugins.md` Manage / Reload）：

- 分支（如 `github:acme/plugin#main`）、npm 范围（如 `name@^1.2.0`）会在启动时与每 24 小时检查并更新，更新失败保留旧版本。
- 裸包名、裸仓库、npm tag（如 `@next`）、Git tag、完整 commit SHA 固定；精确版本固定。
- `plugin check` 报告更新，`plugin update` 安装更新；本地插件与精确版不自动更新。

## 插件 API（v2.6.3）

### 生命周期与上下文

官方 `/docs/build/plugins/server.md` 与 `@opencode/plugin@2.6.3` 的 `dist/promise/plugin.d.ts`：

```ts
import { Plugin } from "@opencode/plugin"

export default Plugin.define({
  id: "skills.technical-docs",
  async setup(ctx) {
    // ctx.location.directory 是当前项目目录
    // 可返回 cleanup 函数
  },
})
```

- `Plugin` 接口：`{ id: string; setup(ctx): Promise<Cleanup | void> | Cleanup | void }`。
- `ctx.location.directory` 是插件实例加载所在项目目录；实测插件在 `/tmp/opencode/iso/project` 启动时打印该路径。
- `ctx.options` 对应配置中对象形式的 `options`。
- 插件 ID 重复会导致加载失败（源码中 `Duplicate plugin ID`）。

### 技能：`ctx.skill.transform`

类型定义（`@opencode/plugin@2.6.3` `dist/promise/skill.d.ts`）：

```ts
interface SkillEditor {
  list(): readonly Types.DeepMutable<Skill.Info>[]
  get(id: string): Types.DeepMutable<Skill.Info> | undefined
  add(skill: Skill.Info): void
  update(id: string, update: (skill: Types.DeepMutable<Skill.Info>) => void): void
  remove(id: string): void
}
interface SkillDomain {
  list(...): Promise<...>
  transform(callback: (editor: SkillEditor) => void): Promise<Registration>
  reload(): Promise<void>
}
```

`Skill.Info`（`@opencode/schema@2.6.3` `dist/skill.js`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `Skill.ID`，品牌化 string | 技能 ID；`Skill.ID.make(...)` |
| `name` | `Skill.Name`，品牌化 string | 显示名；`Skill.Name.make(...)` |
| `description` | 可选 string | 展示给模型的摘要；没有则不会出现在可用技能列表 |
| `autoinvoke` | 可选 boolean | `false` 隐藏于模型自动可用列表，但技能仍注册、可显式加载 |
| `path` | 品牌化绝对路径 string | 实测必须指向真实 `SKILL.md` 文件；`Skill.Info.fields.path.make(absPath)` |
| `content` | string | 技能正文；应去掉 frontmatter。空字符串用于 MCP 等按需加载技能 |

文档示例：

```ts
import { Skill } from "@opencode/plugin"

await ctx.skill.transform((editor) => {
  editor.add({
    id: Skill.ID.make("review"),
    name: Skill.Name.make("Review"),
    description: "Review the current changes",
    path: Skill.Info.fields.path.make("/workspace/.opencode/skills/review/SKILL.md"),
    content: "Review the current changes for correctness and missing tests.",
  })
})
```

**已实测**：注册后 `/api/skill?location[directory]=...` 返回该技能，`path` 与 `content` 原样保存。把一个含 frontmatter 的 `SKILL.md` 整文件传入 `content`，API 与 `POST /api/experimental/session/{id}/skill` 生成的技能消息文本都包含 frontmatter；应在插件里解析 frontmatter 后只传正文。

**辅助文件行为**：

- 官方 `/docs/skills.md`：Skill 内部引用的路径相对于包含 `SKILL.md` 的目录；模型加载目录形式 `SKILL.md` 时，OpenCode 提供 base directory 和最多 10 个辅助文件路径；扁平 Markdown 文件没有邻居文件列表。
- 二进制源码（`openCode v2.6.3` 的 `Skill.prepare`）：非 `skill://` 路径的 base directory 为 `dirname(path)`；仅当 `basename(path) === "SKILL.md"` 时扫描该目录下文件，排除 `SKILL.md`，按字母序取最多 10 个绝对路径写入 `<skill_files>`，同时在上下文写入 `Base directory for this skill: ...` 与相对路径说明。
- **已实测限制**：`GET /api/experimental/skill/shared-demo/file/references/guide.md` 返回 404 `FileNotFoundError`，尽管该文件在安装包同目录存在；`SKILL.md` 请求返回 200 内容。源码显示 transform 通过插件 API `editor.add(skill)` 只写入空 files map，非 `SKILL.md` 文件只能靠磁盘路径被模型访问，不走该文件接口。辅助文件必须实际存在于安装后的包目录中，并依赖模型的文件读取工具（默认权限 `external_directory` 允许读取缓存目录外部路径；如用户加了 `external_directory` 限制，需要放行 `~/.cache/opencode/npm/*`）。

### 命令：`ctx.command.transform`

类型定义（`dist/promise/command.d.ts`）：

```ts
interface CommandDefinition {
  readonly name: string
  readonly description?: string
  readonly execute: (input: CommandInvocation) => Promise<void>
}
interface CommandInvocation {
  readonly sessionID: Session.ID
  readonly prompt: PromptInput.Prompt
  readonly delivery: SessionInbox.Delivery
}
interface CommandEditor {
  add(definition: CommandDefinition): void
}
interface CommandDomain {
  list(...): Promise<...>
  transform(callback: (editor: CommandEditor) => void): Promise<Registration>
  reload(): Promise<void>
}
```

- 只有 `add`，没有 `get`/`update`/`remove`；命令名是普通字符串，没有自动命名空间。
- **已实测**：`editor.add({ name: "shared-demo-cmd", description, execute })` 后 `/api/command` 列表出现该命令。未实测 `execute` 的真实会话调用。

文档示例：

```ts
await ctx.command.transform((editor) => {
  editor.add({
    name: "security-review",
    description: "Review changes for security issues",
    execute: async ({ sessionID, prompt, delivery }) => {
      await ctx.session.prompt({
        ...prompt,
        sessionID,
        text: `Review these changes for security issues.\n\n${prompt.text}`,
        delivery,
      })
    },
  })
})
```

### Agent：`ctx.agent.transform`

类型定义（`dist/promise/agent.d.ts`）：

```ts
interface AgentEditor {
  list(): readonly Types.DeepMutable<Agent.Info>[]
  get(id: string): Types.DeepMutable<Agent.Info> | undefined
  default(id: string | undefined): void
  update(id: string, update: (agent: Types.DeepMutable<Agent.Info>) => void): void
  remove(id: string): void
}
interface AgentDomain {
  list(...): Promise<...>
  get(...): Promise<...>
  transform(callback: (editor: AgentEditor) => void): Promise<Registration>
  reload(): Promise<void>
}
```

- `editor.update(id, ...)` 在 ID 不存在时用 `Agent.Info.default(id)` 创建；`Agent.Info` 关键字段含 `id`、`name`、`description?`、`mode`（`"subagent" | "primary" | "all"`）、`system?`、`instructions?`、`hidden`、`permissions`、`model?` 等。
- **已实测**：`editor.update("shared-demo-agent", agent => { agent.description = ...; agent.mode = "subagent"; agent.system = ... })` 后 `/api/agent` 与 `opencode debug agents --standalone` 都出现该 agent；ID 为普通字符串，无自动命名空间。

### ID 与命名规则

- **插件 ID**：`Plugin.define` 提供的普通字符串，稳定且全局唯一；V2 会检测重复插件 ID 并报失败（源码）；内置插件用点号分隔，如 `opencode.agent`。自定义可用点号，例如 `company.skills`。
- **技能 ID**：`Skill.ID.make(...)` 无运行时格式校验；文档 `/docs/skills.md` 推荐小写 kebab：`^[a-z0-9]+(-[a-z0-9]+)*$`，1 到 64 字符，V2 当前不强制。ID 精确、大小写敏感；技能按 ID 覆盖，不存在自动命名空间。MCP 技能为 `<server>:<skill>`。
- **技能显示名**：`Skill.Name` 只是显示标签，不决定 ID；磁盘发现时 frontmatter `name` 也只是显示名，文件名/目录名决定 ID。
- **命令/Agent**：名字/ID 为普通字符串，无自动前缀；插件应自行用唯一名称（如 `docs-...`）避免与内置命令/agent 冲突。

## `.opencode/` 作为项目配置目录的冲突

**已实测**：在测试仓库 `/tmp/opencode/plugin-src`（含 `.opencode/package.json`、`.opencode/index.ts`、`.opencode/skills/demo/...`）中运行：

- `opencode debug config --standalone` 只列出配置文档 `/tmp/opencode/iso/config/opencode/opencode.json` 与配置目录 `/tmp/opencode/plugin-src/.opencode`；`.opencode/package.json` 不会被当作配置或插件自动加载。只有存在 `.opencode/opencode.json(c)`、`.opencode/plugins/` 等内容时才参与项目配置/自动发现。
- 项目 `.opencode/skills/` 会被自动发现。实验在项目里新增 `.opencode/skills/shared-demo/SKILL.md`，同时全局插件注册同 ID `shared-demo`（路径指向缓存中的 `.opencode/skills/demo/SKILL.md`）；`/api/skill` 只有一个 `shared-demo` 条目，其 `path` 指向项目磁盘文件，说明磁盘版本覆盖了插件版本，没有报错或重复条目。项目里原有的 `.opencode/skills/demo/SKILL.md` 也以 ID `demo` 出现。
- 因此在本仓库开发/打开 OpenCode 时，`.opencode/skills` 中的共享技能会被项目自动发现；在其他仓库消费插件时，则由插件 `ctx.skill.transform` 注册安装包内路径。若两处内容保持一致并无功能问题；若只在仓库内修改未提交，缓存中的安装包仍是旧版本。插件入口不要放在 `.opencode/plugins/`，否则项目内会额外自动加载造成插件重复/ID 冲突风险。

## 打包边界与推荐形态

### 不能引用父目录

**已实测**：`.opencode/package.json` 的 `files` 写 `["index.ts", "skills", "../root-skill"]` 时，`npm pack --dry-run` 只包含 `index.ts`、`package.json`、`skills/...`；`../root-skill` 被忽略。`::path:.opencode` 安装后的 `node_modules/<包>` 中也没有仓库根目录的 `skills/`。

当前仓库共享技能在根目录 `skills/`。若要保留“插件包在 `.opencode/package.json`”这一约束，需要二选一：

1. 把共享技能移入或复制到 `.opencode/skills/<id>/`（推荐作为安装包内唯一来源）；或在发布/提交前用脚本把根 `skills/` 同步进 `.opencode/skills/`。
2. 把插件包根改到仓库根（`::path:.`），但这与指定的 `.opencode/package.json` 位置不一致，不推荐。

### 推荐包结构

```text
.opencode/
├── package.json
├── index.ts                    # 或 src/index.ts + 编译产物
└── skills/
    ├── code-construction/
    │   ├── SKILL.md
    │   ├── references/
    │   └── scripts/
    └── ...
```

`.opencode/package.json` 建议：

```json
{
  "name": "skills-opencode-plugin",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "exports": {
    ".": "./index.ts"
  },
  "files": [
    "index.ts",
    "skills"
  ],
  "dependencies": {
    "@opencode/plugin": "2.6.3"
  }
}
```

- 若入口放 `src/`，把 `src` 加进 `files`，并将 `exports["."]` 指向 `./src/index.ts`（或编译后的 `./dist/index.js`）。
- 所有技能辅助文件放在对应技能目录内，随 `files` 打包。
- `@opencode/plugin` 版本按目标 OpenCode 发布版本对齐；当前目标 `2.6.3`。

### 最小可用插件示例

以下结构已实测能通过 `git+file::path:.opencode` 安装并在 `opencode v2.6.3` 注册技能、命令和 agent：

```ts
// .opencode/index.ts
import { Plugin, Skill } from "@opencode/plugin"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const packageRoot = dirname(fileURLToPath(import.meta.url))

function stripFrontmatter(raw: string): string {
  return raw.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, "")
}

export default Plugin.define({
  id: "skills.technical-docs",
  async setup(ctx) {
    await ctx.skill.transform((editor) => {
      const skillDir = join(packageRoot, "skills", "code-construction")
      const skillFile = join(skillDir, "SKILL.md")
      editor.add({
        id: Skill.ID.make("code-construction"),
        name: Skill.Name.make("code-construction"),
        description: "Building and reviewing C++ functions and routines",
        autoinvoke: true,
        path: Skill.Info.fields.path.make(skillFile),
        content: stripFrontmatter(readFileSync(skillFile, "utf8")),
      })
    })

    await ctx.command.transform((editor) => {
      editor.add({
        name: "docs-code-construction",
        description: "Open the code-construction skill",
        execute: async ({ sessionID, prompt, delivery }) => {
          await ctx.session.prompt({
            ...prompt,
            sessionID,
            text: `Use the code-construction skill.\n\n${prompt.text}`,
            delivery,
          })
        },
      })
    })

    await ctx.agent.transform((editor) => {
      editor.update("docs-reviewer", (agent) => {
        agent.description = "Reviews changes using shared technical docs"
        agent.mode = "subagent"
        agent.system = "Load and follow the shared technical-doc skills."
      })
    })
  },
})
```

实际实现通常要遍历 `.opencode/skills/*/SKILL.md`，解析 frontmatter 的 `name`/`description`/`metadata.opencode/autoinvoke`/`disable-model-invocation`；`description` 用于技能可用列表，`opencode/autoinvoke: false` 或 `disable-model-invocation: true` 映射为 `autoinvoke: false`。

安装与验证：

```sh
opencode plugin add 'github:45degree/skills#<commit-sha>::path:.opencode'
opencode plugin list
opencode debug agents --standalone | grep docs-reviewer
```

## 未实测项与风险

- **真实远端安装未验证**：没有执行 `github:45degree/skills#main::path:.opencode` 的远端 clone；本地 `git+file://` 走同一安装器并验证了 `::path:.opencode` 与缓存布局。`main` 上没有 `.opencode` 包前该命令会失败；私有仓库凭据复用也未实测。
- **分支自动更新与 `plugin check/update` 未验证**：隔离环境 standalone 命令未列出包插件；自动更新频率与失败保留旧版本仅依据文档。
- **模型端辅助文件加载未做真实 LLM 会话验证**：已实测技能注册、磁盘路径与 `/api/skill`，辅助文件扫描/base dir 行为依据 v2.6.3 二进制源码；实验性 `/api/experimental/skill/:id/file/*` 对 transform 技能只服务 `SKILL.md`（已实测 404）。
- **外部缓存路径读取权限**：默认 `external_directory` 允许，但若用户配置为 `ask`/`deny`，模型读安装缓存里的 `references/`、`scripts/` 可能被拦；需要放行缓存目录或改用用户项目内技能源。
- **跨平台/其他插件类型**：仅在 Linux 测试 server 部分；TUI/GUI/RPC、Windows、旧版 OpenCode 未测。V2 插件 API 与 `@opencode/plugin` 版本仍在演进，升级 OpenCode 后应回归测试。
- **仓库根 `skills/` 与包根 `.opencode/` 分离**：不移动/同步文件直接发布，安装包不会包含现有共享技能。
