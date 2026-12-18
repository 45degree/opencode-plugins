# OpenCode V2 插件内联技能运行时契约调研

调研对象：本机 `opencode v2.6.3`（`/usr/bin/opencode`）、npm `@opencode/plugin@2.6.3`、`@opencode/schema@2.6.3`、官方文档。所有实测均在 `/tmp/opencode/inline-exp/` 下的隔离 `HOME` 与 `XDG_CONFIG_HOME` / `XDG_CACHE_HOME` / `XDG_DATA_HOME` / `XDG_STATE_HOME` 中进行，未改动用户真实 OpenCode 配置，未在主工作树提交，未修改 `/home/qijinwen/skills` 的业务文件。

标记约定：

- **已实测**：在隔离环境实际执行安装、启动 `opencode serve`、调用 HTTP API，或读取生成的缓存文件得到的结果。
- **仅源码/文档依据**：来自 `opencode v2.6.3` 二进制内嵌源码、`@opencode/plugin@2.6.3` 类型定义、官方文档，未做端到端实测（例如真实模型触发权限弹窗、交互式 TUI 输入）。

## 结论摘要

1. **单文件打包可行，推荐外部化 `@opencode/plugin`。** 用 esbuild `0.28.2` 将 `.opencode/src/index.ts` 打成单文件 ESM `.opencode/dist/index.js`，`--external:@opencode/plugin` 的产物只保留 `@opencode/plugin` 导入和 Node 内置模块导入，实测可被 `opencode plugin add 'git+file:///...#main::path:.opencode'` 安装并加载；最小变体产物 563 B，而把 `@opencode/plugin` 打进 bundle 的产物 950.4 KB，也实测可加载，但不推荐。Bun 未安装，未实测 Bun build。
2. **`.opencode/package.json` 按最终布局写即可。** `type: "module"`、`exports: { ".": "./dist/index.js" }`、`files: ["dist"]` 实测生效；安装后的包目录只有 `package.json` 与 `dist/index.js`，没有 `src` 或 `skills`。声明 `dependencies: { "@opencode/plugin": "2.6.3" }`、省略依赖、以及不带依赖的 bundled 变体都能加载；运行时 v2.6.3 宿主会注入 `@opencode/plugin`，但官方文档与类型检查要求声明依赖，建议保留与运行时对齐的版本声明。
3. **不需要 `.opencode/skills` 或其它包内副本。** 技能正文与 `references/`、`scripts/` 可在构建时嵌入 bundle；插件在 `setup` 中把嵌入文件写进用户缓存目录，再以真实 `SKILL.md` 绝对路径注册。已实测从 `skills/docs-write/` 构建、安装、启动后，缓存目录出现 `SKILL.md`、`references/style.md`、可执行 `scripts/check.sh`（755），且 `/api/skill` 与带技能附件的 `/api/session/:id/prompt` 正确返回正文和 `<skill_files>` 列表。
4. **`path` 有两种被运行时识别的形态：`skill://` 虚拟路径与普通磁盘路径。** `skill://docs-virtual/SKILL.md` 实测可注册、可通过 `/api/experimental/skill/:id/file/SKILL.md` 取正文，且 prompt 材料化后 `Base directory for this skill: skill://docs-virtual`；该机制同样是内置技能（`opencode`、`report`、`browser`、`codemode-agents`）使用的形态。
5. **仅 `SKILL.md` 的技能可以用 `skill://` 零落盘；有辅助文件时必须落盘或改动约定。** 插件 API 的 `ctx.skill.transform` 编辑器 `add(skill)` 只接收一个 `Skill.Info` 参数。实测试图通过 `editor.add(info, filesMap)` 传入 `references/guide.md` 不会生效：文件接口返回 404，prompt 的 `<skill_files>` 为空；源码中插件上下文包装为 `add:(s$)=>H$.add(schema.decode(s$))`，第二参数被丢弃。因此 `references/`、`scripts/` 只能通过真实磁盘目录交给模型，运行时物化是当前契约下可靠方案。
6. **磁盘 `path` 不校验文件是否存在，但不存在目录会导致辅助文件契约失效。** 实测把 `path` 指向不存在的 `/tmp/.../SKILL.md` 仍可注册并成功材料化 prompt，`<skill_files>` 为空且 `Base directory` 是假路径；不会抛错，但模型按该目录读辅助文件会失败。普通磁盘路径的 `Skill.prepare` 会扫描 `dirname(path)` 下所有文件（排除 `SKILL.md`，按绝对路径排序取前 10 个）。
7. **虚拟 `skill://` 路径的文件接口只回显正文。** 对 transform 注册技能，`GET /api/experimental/skill/:id/file/references/guide.md` 返回 404，即使该文件在磁盘同目录存在；`SKILL.md` 返回内存正文。辅助文件由模型通过普通 Read 工具按绝对路径读取。
8. **落盘路径与权限：** `ctx.storage` 只是 JSON 键值存储（`get/set/remove/scan`），没有文件系统路径；`ctx.app` 也只有 `name/version/channel`。插件可用 `process.env.XDG_CACHE_HOME ?? join(homedir(), ".cache")` 或 `os.tmpdir()` 建缓存；实测写入隔离 `XDG_CACHE_HOME/opencode/tech-docs-skills/<hash>/docs-write/` 并保留脚本执行位。缓存目录在会话 workspace 外，模型读取时走 `FileAccess` 的 `external_directory` 检查；官方文档说明默认策略为允许（allow），若用户配置了 `ask`/`deny`，读 `references/` 或执行 `scripts/` 会被询问或拦截，需要放行该缓存目录或以其它方式分发辅助文件。
9. **命令名 `tech-docs:docs-write` 与 `tech-docs/docs-write` 均被 API 接受。** 实测 `/api/command` 同时列出两者，`POST /api/session/:id/command` 对两者均返回 204（未知命令返回 404 `CommandNotFoundError`）。TUI 内嵌源码（仅源码依据，未真实交互输入）的斜杠解析按空白切分，`/` 之后到首个空白之间的任意字符都作为命令名，不做字符白名单校验；提交时用命令列表精确匹配名称并调用 `session.command`。冒号命令名已用于内置 MCP prompt 命令（`<server>:<prompt>`），因此 `tech-docs:docs-write` 可调用；`tech-docs/docs-write` 也能精确匹配，但推荐保留与 CodeBuddy 一致的冒号命名。
10. **最终布局需注意 `.gitignore` 的 `dist/` 规则。** 当前仓库根 `.gitignore` 含 `dist/`，实测 `git check-ignore -v .opencode/dist/index.js` 命中 `.gitignore:10:dist/`。若按 ticket 05 方案把 `.opencode/dist/index.js` 提交到 git 供 `opencode plugin add` 直接安装，需要为该产物添加否定规则（如 `!.opencode/dist/` 与 `!.opencode/dist/index.js`）或显式追踪，否则构建产物会被忽略。

## 结构与实测过程

### 构建与包字段

实测仓库与结果位于 `/tmp/opencode/inline-exp/`：

| 变体 | 构建方式 | `.opencode/package.json` 差异 | 产物大小 | 安装后包内容 | 结果 |
| --- | --- | --- | --- | --- | --- |
| A | esbuild external `@opencode/plugin` | 声明依赖 `@opencode/plugin@2.6.3` | 3.5 KB（含测试辅助代码） | `package.json`、`dist/index.js` | 已实测安装并加载，技能、命令可查询，命令 API 返回 204 |
| B | esbuild 全打包 | 无 `dependencies` | 950.4 KB | `package.json`、`dist/index.js` | 已实测安装并加载，技能可查询 |
| C | esbuild external | 无 `dependencies` | 563 B | `package.json`、`dist/index.js` | 已实测安装并加载，技能可查询（宿主注入 `@opencode/plugin`） |
| D | esbuild JS API + `define` 嵌入技能，external | 声明依赖 `@opencode/plugin@2.6.3` | 3.0 KB（一个示例技能） | `package.json`、`dist/index.js` | 已实测安装、加载、缓存落盘、技能材料化、命令列表与命令 API |

共同使用的 `package.json` 字段：

```json
{
  "name": "inline-var-d",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "exports": { ".": "./dist/index.js" },
  "files": ["dist"],
  "dependencies": { "@opencode/plugin": "2.6.3" }
}
```

- **已实测**：`opencode plugin add 'git+file:///tmp/opencode/inline-exp/repoD#main::path:.opencode'` 成功，输出安装到隔离配置的 `opencode.json`；安装缓存中的包目录只包含 `package.json` 与 `dist/index.js`。`files: ["dist"]` 不包含 `.opencode/src/` 或仓库根 `skills/`。
- **已实测**：变体 C 不声明 `@opencode/plugin` 依赖也能加载，说明 v2.6.3 宿主模块解析确实提供了 `@opencode/plugin`；这与先前报告一致。但这不是文档承诺，实际发布仍应声明依赖并与目标 OpenCode 版本对齐。
- **已实测**：变体 B 将 `@opencode/plugin` 及其依赖（schema/effect 等）打入单文件后仍能运行，但体积从 563 B 增至 950.4 KB，且包含一份可能与宿主不同的 Effect/schema 运行时；推荐外部化。
- **已实测**：变体 A 声明依赖后，npm 安装会在插件缓存 `node_modules/` 中拉取 `@opencode/plugin` 的依赖树（包含 `@opencode/schema`、`effect`、`@ai-sdk/*` 等许多包）。这是声明依赖的实际安装成本；但不建议因此省掉依赖声明。
- **未实测**：Bun 未安装（`which bun` 无结果），未验证 `bun build`。esbuild 0.28.2 的 CLI 与 JS API 均已实测。
- **仅文档依据**：官方 V2 插件包指南要求 `type: "module"`、`exports`、`files`、`dependencies.@opencode/plugin`，入口可取 `exports["."]` 或 `"./server"`（先前报告已摘录 `https://opencode.ai/docs/build/plugins.md`）。本报告验证的是最终布局所需的 `"."` 指向 `./dist/index.js`。

### 最小可用示例（已实测）

以下形态由变体 D 实测：`.opencode/src/index.ts` 使用 esbuild `define` 注入的嵌入数据，构建时把根 `skills/docs-*` 内容打进 `.opencode/dist/index.js`，包内不生成 `.opencode/skills`，插件在 `setup` 中将嵌入文件物化到用户缓存并注册技能与冒号命令。

`.opencode/src/index.ts`：

```ts
import { Plugin, Skill } from "@opencode/plugin"
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs"
import { homedir } from "node:os"
import { dirname, join, resolve, sep } from "node:path"

type EmbeddedFile = { path: string; content: string; mode: number }
type EmbeddedSkill = { id: string; name: string; description: string; body: string; files: EmbeddedFile[] }
type Bundle = { hash: string; skills: EmbeddedSkill[] }
declare const __TECH_DOCS_BUNDLE__: Bundle

function cacheBase() {
  const xdg = process.env.XDG_CACHE_HOME
  return xdg ? xdg : join(process.env.HOME || homedir(), ".cache")
}

function materialize(skill: EmbeddedSkill) {
  const root = join(cacheBase(), "opencode", "tech-docs-skills", __TECH_DOCS_BUNDLE__.hash, skill.id)
  const all = [{ path: "SKILL.md", content: skill.body, mode: 0o644 }, ...skill.files]
  for (const file of all) {
    const dest = resolve(root, file.path)
    if (dest !== root && !dest.startsWith(root + sep)) throw new Error(`unsafe embedded path: ${file.path}`)
    mkdirSync(dirname(dest), { recursive: true, mode: 0o700 })
    if (existsSync(dest)) {
      const old = readFileSync(dest, "utf8")
      if (old === file.content) {
        chmodSync(dest, file.mode)
        continue
      }
    }
    const tmp = `${dest}.${process.pid}.${Math.random().toString(36).slice(2)}.tmp`
    writeFileSync(tmp, file.content, { encoding: "utf8", mode: file.mode })
    renameSync(tmp, dest)
    chmodSync(dest, file.mode)
  }
  return join(root, "SKILL.md")
}

export default Plugin.define({
  id: "45degree.tech-docs",
  async setup(ctx) {
    const dirs = new Map<string, string>()
    for (const skill of __TECH_DOCS_BUNDLE__.skills) dirs.set(skill.id, materialize(skill))

    await ctx.skill.transform((editor) => {
      for (const skill of __TECH_DOCS_BUNDLE__.skills) {
        editor.add({
          id: Skill.ID.make(skill.id),
          name: Skill.Name.make(skill.name),
          description: skill.description,
          autoinvoke: true,
          path: Skill.Info.fields.path.make(dirs.get(skill.id)!),
          content: skill.body,
        })
      }
    })

    await ctx.command.transform((editor) => {
      editor.add({
        name: "tech-docs:docs-write",
        description: "Open the tech-docs docs-write skill",
        execute: async ({ sessionID, prompt, delivery }) => {
          await ctx.session.prompt({
            ...prompt,
            sessionID,
            text: `Use the docs-write skill.\n\n${prompt.text}`,
            delivery,
          })
        },
      })
    })
  },
})
```

`scripts/build-tech-docs.mjs` 的核心（变体 D 实测脚本；正式脚本可加入 YAML frontmatter 解析与二进制文件支持）：

```js
import { createHash } from "node:crypto"
import { readFileSync, readdirSync, statSync, mkdirSync } from "node:fs"
import { join } from "node:path"
import { build } from "esbuild"

const frontmatter = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/
const skills = []
for (const dir of readdirSync("skills", { withFileTypes: true }).filter((d) => d.isDirectory() && d.name.startsWith("docs-"))) {
  const skillDir = join("skills", dir.name)
  const raw = readFileSync(join(skillDir, "SKILL.md"), "utf8")
  const match = raw.match(frontmatter)
  const meta = match ? match[1] : ""
  const body = match ? raw.slice(match[0].length) : raw
  const name = meta.match(/^name:\s*(.+)$/m)?.[1]?.trim() ?? dir.name
  const description = meta.match(/^description:\s*(.+)$/m)?.[1]?.trim() ?? ""
  const files = []
  const walk = (rel) => {
    for (const entry of readdirSync(join(skillDir, rel), { withFileTypes: true })) {
      const childRel = rel ? `${rel}/${entry.name}` : entry.name
      if (entry.isDirectory()) { walk(childRel); continue }
      if (childRel === "SKILL.md") continue
      const mode = statSync(join(skillDir, childRel)).mode & 0o111 ? 0o755 : 0o644
      files.push({ path: childRel, content: readFileSync(join(skillDir, childRel), "utf8"), mode })
    }
  }
  walk("")
  files.sort((a, b) => a.path.localeCompare(b.path))
  skills.push({ id: dir.name, name, description, body, files })
}
skills.sort((a, b) => a.id.localeCompare(b.id))
const hash = createHash("sha256").update(JSON.stringify(skills)).digest("hex").slice(0, 16)
mkdirSync(".opencode/dist", { recursive: true })
await build({
  entryPoints: [".opencode/src/index.ts"],
  bundle: true,
  format: "esm",
  platform: "node",
  target: "node22",
  external: ["@opencode/plugin"],
  outfile: ".opencode/dist/index.js",
  define: { __TECH_DOCS_BUNDLE__: JSON.stringify({ hash, skills }) },
})
```

变体 D 实测结果摘要：

- 安装后服务加载成功；`/api/skill` 返回 `docs-write`，`path` 为隔离环境下缓存的绝对路径，`content` 为去掉 frontmatter 后的正文。
- 缓存目录实际生成：`SKILL.md`（644）、`references/style.md`（644）、`scripts/check.sh`（755）。
- `POST /api/session/:id/prompt` 传 `skills: [{"id":"docs-write"}]`、`resume: false` 后，返回的技能消息文本包含 `Base directory for this skill: <缓存目录>/docs-write` 以及 `<skill_files>` 下两个文件的绝对路径；HTTP 200。
- `/api/command` 列出 `tech-docs:docs-write`；`POST /api/session/:id/command` 调用它返回 HTTP 204。

注意：最小示例用简单正则解析 frontmatter，只适用于单行 `name`/`description`；正式 `scripts/build-tech-docs.mjs` 应使用 YAML frontmatter 解析，并明确二进制辅助文件的编码策略（本示例按 UTF-8 文本处理，未测二进制文件）。

## 技能注册：`path`、`content` 与辅助文件契约

### 实测矩阵

隔离环境中启动 `opencode serve`，用变体 A 注册 5 个技能，然后逐个查询 `/api/skill`、`/api/experimental/skill/:id/file/*`，并通过 `POST /api/session/:id/prompt`（带 `skills` 附件、`resume: false`）读取材料化后的 `<skill_content>` 文本：

| 技能 ID | `path` | 附加参数/磁盘情况 | `/api/skill` | `file/SKILL.md` | `file/references/guide.md` | prompt 材料化结果 |
| --- | --- | --- | --- | --- | --- | --- |
| `docs-nonexistent` | `/tmp/opencode-inline-exp-does-not-exist-{should-not-exist}/SKILL.md` | 无 | 200，列出 | 200，正文 | 404 | HTTP 200；`Base directory` 为不存在的路径；`<skill_files>` 空 |
| `docs-virtual` | `skill://docs-virtual/SKILL.md` | 无 | 200，列出 | 200，正文 | 404 | HTTP 200；`Base directory` 为 `skill://docs-virtual`；`<skill_files>` 空 |
| `docs-virtual-files` | `skill://docs-virtual-files/SKILL.md` | 额外传给 `editor.add` 的 files map（`references/guide.md`、`scripts/echo.sh`） | 200，列出 | 200，正文 | 404 | HTTP 200；`Base directory` 为 `skill://docs-virtual-files`；`<skill_files>` 仍为空 |
| `docs-disk-real` | 物化的真实磁盘路径 `/tmp/opencode-inline-exp-materialized/disk-real/SKILL.md` | 同目录真实存在 `references/guide.md` | 200，列出 | 200，正文 | 404 | HTTP 200；`Base directory` 为真实目录；`<skill_files>` 列出绝对路径 `.../references/guide.md` |
| `docs-disk-missing-files` | 同 `docs-disk-real` 的磁盘路径 | 额外传 files map | 200，列出 | 200，正文 | 404 | HTTP 200；扫描同目录得到同一个 `references/guide.md` |

上表文件接口对 `references/guide.md` 全部返回 404，即使磁盘真实存在；`docs-disk-real` 的辅助文件是在 prompt 材料化文本里出现，而不是文件接口返回。

### 源码契约说明（仅源码/类型依据，辅助实测）

来自本机 `opencode v2.6.3` 内嵌源码与 `@opencode/plugin@2.6.3` / `@opencode/schema@2.6.3` 类型：

- `@opencode/schema/dist/skill.js`：`Skill.Info.path` 只是 `Schema.String.pipe(Schema.brand("AbsolutePath"))`，运行时没有绝对路径或存在性校验；`content` 是必填字符串，注释要求为 `SKILL.md` 正文。
- `Skill.prepare`（内嵌源码）：先判断 `AeH(skill)`，若 `path.startsWith("skill://")` 则视为 virtual，`Base directory` 使用 `skill://<id>`，辅助文件列表来自技能注册的文件 map（过滤 `SKILL.md`、排序、取前 10 个），并拼成 `skill://<id>/<file>`；否则 `directory = dirname(path)`，仅当 `basename(path) === "SKILL.md"` 时用 `**/*` 递归扫描该目录，排除名为 `SKILL.md` 的文件，绝对路径排序后取前 10 个写入 `<skill_files>`。目录不存在时扫描结果为空，不会阻止 prompt 材料化（与实测 nonexistent 一致）。
- 虚拟路径同样用于内置技能：`opencode` 注册 `skill://opencode/SKILL.md`，`report` 注册 `skill://report/SKILL.md`，`browser` 注册 `skill://browser/SKILL.md`，`codemode-agents` 注册 `skill://codemode-agents/SKILL.md`。
- `SkillTool.Plugin` 与 `SessionPrompt.materialize` 都调用同一个 `Skill.prepare`，并传入 `Skill.instructions(id)` 与 `Skill.files(id)`；有技能附件时，`<skill_content>` 会进入用户消息 payload 的 `skills[].text`。
- `Skill.read`：请求 `SKILL.md` 时返回 `Skill.content(id)`（已注册的内存正文）；其它文件只查该技能的文件 map。因此 `/api/experimental/skill/:id/file/*` 读不到磁盘辅助文件，只返回 `FileNotFoundError`。
- 插件侧 `SkillEditor.add` 类型只有一个参数 `add(skill: Skill.Info): void`；Effect 插件上下文包装中实际实现为 `add:(s$)=>H$.add(decode(s$))`，不会转发第二个 files map 参数，这解释了实测中 `docs-virtual-files` 的辅助文件丢失。核心内部 `SkillEditor` 的 `add(skill, files, origin)` 虽可接受 files map（内置/MCP 技能使用），但插件 API 未暴露且已实测无法经插件调用传入；不要依赖这条未文档化路径。
- Read 工具虚拟技能分支（内嵌源码 `ReadTool.Plugin`）：当路径以 `skill://` 开头时，解析 `skill://<id>/<file>`，要求该技能存在且其 `path` 也是虚拟路径；检查 `skill` 审批与 `read` 权限后，把 `SKILL.md` 与技能 files map 写入内存虚拟文件环境再返回内容。此分支不经过磁盘 `FileAccess.authorizeRead`，因此不触发 `external_directory` 检查；但插件 API 无法填 files map，所以只有 `SKILL.md` 能受益于虚拟路径。
- `Skill.instructions` 与 `SessionPrompt.materialize` 使用已注册 `content`；此前调研已实测 `content` 若包含 frontmatter 会原样进入上下文，因此构建时应剥离 frontmatter，只传正文（本报告的变体 D 构建脚本也按此处理）。

## 运行时落盘、权限与清理策略

### 可用路径与实测

- `@opencode/plugin@2.6.3` 的 `Context` 类型中，`ctx.storage` 是 JSON 存储域：`get(key)` / `set(key, json)` / `remove(key)` / `scan({prefix, after, limit})`，没有文件系统路径；`ctx.app` 只有 `{ name, version, channel }`；`ctx.location` 是当前项目/位置信息。插件不能从上下文拿到官方缓存目录 API。
- 插件运行在服务器进程中，可直接使用 Node 内置模块。本报告建议用 `process.env.XDG_CACHE_HOME ?? join(process.env.HOME || homedir(), ".cache")` 拼出 `opencode/tech-docs-skills/<bundleHash>/<skillId>/`，或退化用 `os.tmpdir()`。
- **已实测**：在隔离环境把 `XDG_CACHE_HOME` 指向临时目录后，插件 `setup` 调用 `materialize` 在该目录写出 `SKILL.md`、`references/style.md`、`scripts/check.sh`，脚本保持 `755`，其它文件 `644`；`Skill.prepare` 扫描该目录并在 prompt 中列出绝对路径。用 `/tmp` 目录作为物化根同样实测可用（变体 A 的 `docs-disk-real`）。
- 不建议写进 `import.meta.url` 推导的包目录（安装后通常位于 `$XDG_CACHE_HOME/opencode/npm/git-<repo>-<hash>/<timestamp>/node_modules/<pkg>/`）：那会改动安装缓存包，且重装/升级会切换缓存目录；`ctx.storage` 也不能当作文件路径使用。

### 权限与 `external_directory` 影响

- **仅源码依据**：`ReadTool.Plugin` 对普通绝对/相对路径调用 `FileAccess.authorizeRead`；`FileAccess.resolve` 在路径位于会话当前目录与项目 worktree 之外时返回 `externalDirectory`（资源通常是边界目录的 `dir/*`），`authorizeExternal` 进而触发 `action: "external_directory"` 的权限检查，再做 `read` 检查。
- **官方文档依据**（`https://opencode.ai/docs/permissions.md`）：路径位于 active Location 与项目 worktree 之外时，先检查 `external_directory` 再检查 `read`/`edit`；默认策略允许 `external_directory`，所以默认不会弹出外部目录询问。若用户在配置中为 `external_directory` 加 `ask` 或 `deny` 规则（例如 `resource: "*"`），模型读缓存里的 `references/`、`scripts/` 会被询问或拒绝；需要给该缓存目录（如 `~/.cache/opencode/tech-docs-skills/*`）配置 `allow` 规则，或接受功能受限。执行缓存中的脚本同样会涉及外部目录/`shell` 权限检查；`ask`/`deny` 下可能被拦（此权限链未用真实模型会话触发，仅源码与文档依据）。
- **虚拟 `skill://` 例外**：Read 工具的虚拟分支只检查 `skill` 审批与 `read` 资源 `skill://...`，不做磁盘 `external_directory` 检查；因此纯正文技能用 `skill://` 可避免外部目录权限问题。但如第 2 节所证实，插件 API 无法为虚拟技能附加 references/scripts 文件，辅助文件仍需磁盘物化。

### 更新与清理策略

推荐做法（变体 D 已实现核心部分）：

- **按内容哈希分目录**：构建时对所有嵌入技能内容计算哈希，路径包含 `<bundleHash>/<skillId>`；每次插件版本更新自然得到新目录，避免旧同名文件残留，也让同一版本的多个进程/位置可安全共享。
- **单技能独立子目录**：每个技能 `SKILL.md` 放在自己的目录，`Skill.prepare` 扫描 `dirname(path)` 不会把其它技能的文件列进本技能 `<skill_files>`（变体 A 中两个技能共用同一目录时，两者都看到了同一 `references/guide.md`，说明共用目录会互相污染）。
- **幂等与原子写**：写文件前存在且内容相同则只修权限；否则写同目录临时文件再 `rename`。目录创建用 `0o700`，文件按源文件执行位恢复 `0o644`/`0o755`；校验嵌入相对路径解析后仍在技能目录内，防路径穿越。
- **旧版本清理**：可在 `setup` 成功后枚举 `tech-docs-skills/` 下非当前哈希的旧目录，按目录 mtime 超过若干天再清理；不要无条件删除当前或很新的目录，因为其它 OpenCode 服务器实例或尚未结束的会话可能仍引用旧版本绝对路径。磁盘占用通常为所有技能文本与脚本大小之和，体积很小；若写入缓存失败（只读 HOME/限制环境），可记录日志并对纯正文技能退化为 `skill://<id>/SKILL.md`，但此兜底未实测。
- **文件列表上限**：`Skill.prepare` 每个技能最多把 10 个辅助文件写入 `<skill_files>`；超过 10 个时按绝对路径排序截断。正式技能若 `references/` 文件多于 10 个，模型未必看到全部路径，应在 `SKILL.md` 中给出目录或关键入口说明，避免依赖完整清单。

## 命令名：冒号与斜杠

### API 实测

在变体 A 的隔离 server 中注册：

```ts
await ctx.command.transform((editor) => {
  editor.add({ name: "plain-docs-write", description: "plain", execute: async () => {} })
  editor.add({ name: "tech-docs:docs-write", description: "colon", execute: async () => {} })
  editor.add({ name: "tech-docs/docs-write", description: "slash", execute: async () => {} })
})
```

结果：

- `GET /api/command?location[directory]=...` 列出 `tech-docs:docs-write` 与 `tech-docs/docs-write`，HTTP 200。
- `POST /api/session/:id/command` 传 `{"name":"tech-docs:docs-write","text":"hello world"}` 返回 HTTP 204；传 `tech-docs/docs-write` 返回 204；传 `plain-docs-write` 返回 204；未知命令返回 404 `{"_tag":"CommandNotFoundError",...}`。说明注册表与 session command 分发对冒号、斜杠均接受。
- 变体 D 同样实测 `GET /api/command` 列出 `tech-docs:docs-write`，`POST /api/session/:id/command` 返回 204。

### TUI 斜杠解析（仅源码依据）

从本机 `opencode v2.6.3` 二进制内嵌的 TUI 源码提取到以下逻辑（未真实启动交互式 TUI 键盘输入）：

- 解析函数 `Bh(e, r=/[ \t\n]/)`：`if (!e.startsWith("/")) return`；找到 `/` 后第一个空白，返回 `{ name: e.slice(1, s), arguments: e.slice(s+1), end: s }`；不限制 `name` 中字符，也不把 `/` 或 `:` 当分隔符（默认参数甚至只按空白切分）。
- TUI prompt 提交路径：`let vt = Bh(Le, /\s/)`，再用 `(C.location.command.list(j.ref) ?? []).some((Ft) => Ft.name === vt.name)` 精确匹配命令列表；匹配成功时调用 `M.api.session.command({ sessionID: ur, name: vt.name, text: vt.arguments, files, agents, skills, delivery })`。因此输入 `/tech-docs:docs-write ...` 时 `name` 为 `tech-docs:docs-write`、`arguments` 为后续文本，能精确命中已注册命令；`/tech-docs/docs-write ...` 同理。
- TUI 命令自动补全：遍历 `m.location.command.list(M.current)`，生成 `display: "/" + command.name` 的选项；选中后插入 `/${name} ` 到输入框；也未过滤或改写名字中的 `:` / `/`。
- 内置 `opencode.command` 插件本身用 `${sanitize(server)}:${sanitize(promptName)}` 命名 MCP prompt 命令（冒号是已有命名约定），说明服务器与 TUI 都将冒号命令名视为正常字符串。

结论：`tech-docs:docs-write` 在 API 层与 TUI 源码提交路径均受支持，建议保留冒号命名以对齐 CodeBuddy；`tech-docs/docs-write` 作为备选也能工作。交互式 TUI 实际键入验证仍属于未实测项。

## 未实测项与风险

- **远程 GitHub 安装未在本 ticket 重测**：本报告只实测 `git+file:///...#main::path:.opencode`；`github:45degree/skills#<sha>::path:.opencode` 的远端 clone 行为见先前 branch `research/opencode-git-plugin-path` 报告与本 ticket 未验证项。
- **Bun build 未实测**：本机无 `bun`，只验证 esbuild 0.28.2。
- **真实模型会话与权限弹窗未触发**：未连接真实 LLM 让模型调用 Read/Shell 工具读取缓存 `references/` 或执行 `scripts/`；`external_directory` 默认允许、`ask`/`deny` 拦截，以及虚拟 `skill://` Read 分支均来自源码与官方文档，非端到端模型实测。
- **交互式 TUI 键盘输入未实测**：冒号/斜杠命令的 TUI 行为来自内嵌源码；API 层已实测。不同客户端（桌面 Web、ACP 等）的斜杠解析未逐一核对。
- **`.opencode/dist/index.js` 被 `.gitignore` 忽略**：当前根 `.gitignore` 的 `dist/` 会忽略最终构建产物；ticket 05 决定把生成产物提交到 git，实施时需为 `.opencode/dist/` 添加否定规则或显式追踪，否则 `::path:.opencode` 安装会缺少入口文件。
- **依赖声明与安装成本**：外部化 `@opencode/plugin` 并声明依赖会产生较大的 npm 依赖树安装；省略依赖在 v2.6.3 实测可加载但不符合官方文档约束，未来版本可能失效。
- **示例 frontmatter/二进制限制**：最小构建示例使用正则剥离 frontmatter，不能可靠解析多行 YAML；辅助文件按 UTF-8 文本嵌入，未覆盖二进制资源；正式构建脚本需补强。
- **辅助文件超过 10 个被截断**：`Skill.prepare` 只列前 10 个排序后的文件；技能文档应显式说明其它文件入口。
- **外部目录权限受限环境**：若用户把 `external_directory` 设为 `ask` 或 `deny`，运行时落盘方案的 `references/`、`scripts/` 可能被拦；需配置缓存目录放行规则，或在产品文档中说明。插件 API 目前无法为虚拟技能提供辅助文件 map。

## 参考来源

- 本机 `opencode v2.6.3`：`/usr/bin/opencode`（内嵌源码模块 `Skill.prepare`、`SkillTool.Plugin`、`ReadTool.Plugin`、`SkillPlugin`、`FileAccess.authorizeRead`、TUI 命令解析与提交路径、`opencode.command` 内置插件）。
- 本地类型与 schema：`/tmp/opencode/pkg263/package/dist/promise/{skill,command,plugin,context,storage,app}.d.ts`、`/tmp/opencode/schema263/package/dist/{skill,command,prompt-input}.d.ts`。
- 官方文档：`https://opencode.ai/docs/build/plugins.md`（V2 包结构与字段）、`https://opencode.ai/docs/permissions.md`（`external_directory` 默认策略与配置规则）。
- 先前调研报告：`research/opencode-git-plugin-path` 分支的 `docs/research/opencode-git-plugin-path.md`（`opencode plugin add`、安装缓存布局、`@opencode/plugin` 字段兼容性与宿主机模块映射）。
- 实测工件：`/tmp/opencode/inline-exp/repo/`、`repoB/`、`repoC/`、`repoD/` 及对应隔离 `env*/`、`project` 目录（本地临时实验，不在仓库内）。
