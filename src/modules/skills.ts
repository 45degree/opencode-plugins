import { Skill } from "@opencode/plugin"
import { chmod, mkdir, writeFile } from "node:fs/promises"
import { homedir } from "node:os"
import { dirname, join } from "node:path"

export interface EmbeddedFile {
  path: string
  content: string
  encoding: "utf8" | "base64"
  executable: boolean
}

export interface EmbeddedSkill {
  id: string
  name: string
  description: string
  body: string
  autoinvoke: boolean
  files: EmbeddedFile[]
}

export interface EmbeddedBundle {
  version: string
  hash: string
  skills: EmbeddedSkill[]
}

declare const __OPENCODE_SKILLS_BUNDLE__: EmbeddedBundle

const BUNDLE: EmbeddedBundle =
  typeof __OPENCODE_SKILLS_BUNDLE__ === "undefined"
    ? { version: "0.0.0", hash: "dev", skills: [] }
    : __OPENCODE_SKILLS_BUNDLE__

function cacheRoot(): string {
  return join(
    process.env.XDG_CACHE_HOME && process.env.XDG_CACHE_HOME.trim()
      ? process.env.XDG_CACHE_HOME
      : join(homedir(), ".cache"),
    "opencode",
    "tech-docs-skills",
    BUNDLE.hash,
  )
}

function assertSafeRelativePath(filePath: string) {
  if (filePath.length === 0 || filePath.startsWith("/") || filePath.includes("\\")) {
    throw new Error(`Unsafe embedded skill path: ${filePath}`)
  }
  if (filePath.split("/").some((part) => part === "" || part === "." || part === "..")) {
    throw new Error(`Unsafe embedded skill path: ${filePath}`)
  }
}

async function materializeSkill(skill: EmbeddedSkill): Promise<string> {
  const skillDir = join(cacheRoot(), skill.id)
  for (const file of skill.files) {
    assertSafeRelativePath(file.path)
    const target = join(skillDir, file.path)
    const bytes =
      file.encoding === "base64"
        ? Buffer.from(file.content, "base64")
        : Buffer.from(file.content, "utf8")
    await mkdir(dirname(target), { recursive: true })
    await writeFile(target, bytes)
    await chmod(target, file.executable ? 0o755 : 0o644)
  }
  return join(skillDir, "SKILL.md")
}

async function resolveSkillPath(skill: EmbeddedSkill): Promise<string> {
  try {
    return await materializeSkill(skill)
  } catch (error) {
    // Fall back to a virtual path so the skill body still loads when the cache is read-only.
    console.warn(
      `[tech-docs] could not materialize helpers for ${skill.id}; using virtual skill path: ${String(error)}`,
    )
    return `skill://${skill.id}/SKILL.md`
  }
}

interface Registration {
  dispose?: () => Promise<void> | void
}

interface SkillsContext {
  readonly skill: {
    transform(callback: (editor: any) => void): Promise<Registration | void>
  }
  readonly command: {
    transform(callback: (editor: any) => void): Promise<Registration | void>
  }
  readonly session: {
    prompt(input: any): Promise<unknown>
  }
}

export async function setupSkills(
  ctx: SkillsContext,
  config: { inject: Record<string, boolean> },
): Promise<() => Promise<void>> {
  const known = new Set(BUNDLE.skills.map((skill) => skill.id))
  for (const key of Object.keys(config.inject)) {
    if (!known.has(key)) console.warn(`[skills] unknown skill in inject config: ${key}`)
  }
  const selected = BUNDLE.skills.filter((skill) => config.inject[skill.id] !== false)
  const resolved = await Promise.all(
    selected.map(async (skill) => ({
      ...skill,
      path: await resolveSkillPath(skill),
    })),
  )

  const registrations: Array<Registration | void> = []
  registrations.push(
    await ctx.skill.transform((editor) => {
      for (const skill of resolved) {
        editor.add({
          id: Skill.ID.make(skill.id),
          name: Skill.Name.make(skill.name),
          description: skill.description,
          autoinvoke: skill.autoinvoke,
          path: Skill.Info.fields.path.make(skill.path),
          content: skill.body,
        })
      }
    }),
  )

  registrations.push(
    await ctx.command.transform((editor) => {
      for (const skill of resolved) {
        editor.add({
          name: `tech-docs:${skill.id}`,
          description: `加载 ${skill.id} 技能：${skill.description.split("\n")[0]}`,
          execute: async ({ sessionID, prompt, delivery }: any) => {
            await ctx.session.prompt({
              ...prompt,
              sessionID,
              text: `请加载并使用 ${skill.id} 技能处理以下请求。\n\n${prompt.text ?? ""}`,
              delivery,
            })
          },
        })
      }
    }),
  )

  return async () => {
    for (const registration of registrations.reverse()) {
      await registration?.dispose?.()
    }
  }
}
