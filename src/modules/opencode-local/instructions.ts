import { readFileSync, statSync } from "node:fs"
import { readFile, stat } from "node:fs/promises"
import { join } from "node:path"
import { discoverWorkspaceDirectories, globalConfigDirectory } from "../../shared/paths.js"

export interface LocalInstructionFile {
  readonly path: string
  readonly content: string
}

export function localInstructionPaths(
  directory: string,
  projectRoot?: string,
  globalDir = globalConfigDirectory(),
): string[] {
  const paths: string[] = [join(globalDir, "AGENTS.local.md")]
  for (const dir of discoverWorkspaceDirectories(directory, projectRoot)) {
    paths.push(join(dir, "AGENTS.local.md"))
  }
  return [...new Set(paths)]
}

interface CacheEntry {
  mtimeMs: number
  size: number
  content: string
}

export class LocalInstructionLoader {
  private readonly cache = new Map<string, CacheEntry>()

  constructor(
    private readonly directory: string,
    private readonly projectRoot?: string,
    private readonly globalDir = globalConfigDirectory(),
  ) {}

  loadSync(): LocalInstructionFile[] {
    const files: LocalInstructionFile[] = []
    for (const path of localInstructionPaths(this.directory, this.projectRoot, this.globalDir)) {
      let info
      try {
        info = statSync(path)
      } catch {
        this.cache.delete(path)
        continue
      }
      if (!info.isFile()) continue
      const cached = this.cache.get(path)
      if (cached !== undefined && cached.mtimeMs === info.mtimeMs && cached.size === info.size) {
        files.push({ path, content: cached.content })
        continue
      }
      try {
        const content = readFileSync(path, "utf8")
        this.cache.set(path, { mtimeMs: info.mtimeMs, size: info.size, content })
        files.push({ path, content })
      } catch {
        if (cached !== undefined) files.push({ path, content: cached.content })
      }
    }
    return files
  }

  async load(): Promise<LocalInstructionFile[]> {
    const files: LocalInstructionFile[] = []
    for (const path of localInstructionPaths(this.directory, this.projectRoot, this.globalDir)) {
      let info
      try {
        info = await stat(path)
      } catch {
        this.cache.delete(path)
        continue
      }
      if (!info.isFile()) continue
      const cached = this.cache.get(path)
      if (cached !== undefined && cached.mtimeMs === info.mtimeMs && cached.size === info.size) {
        files.push({ path, content: cached.content })
        continue
      }
      try {
        const content = await readFile(path, "utf8")
        this.cache.set(path, { mtimeMs: info.mtimeMs, size: info.size, content })
        files.push({ path, content })
      } catch {
        // A temporary read failure keeps the previous content, if any.
        if (cached !== undefined) files.push({ path, content: cached.content })
      }
    }
    return files
  }
}

function instructionEntries(part: any): Array<{ key?: unknown; text?: unknown }> {
  const list = part?.metadata?.experimental?.instructions
  return Array.isArray(list) ? list : []
}

export function formatLocalInstructions(files: readonly LocalInstructionFile[]): string {
  return files
    .map((file) => `Instructions from: ${file.path}\n\n${file.content.trimEnd()}`)
    .join("\n\n")
}

// Append AGENTS.local.md blocks to the system part that carries OpenCode's
// AGENTS.md instructions (core/instructions). If that part is absent, add a
// standalone text part so the instructions still reach the model.
export function injectLocalInstructions(event: any, files: readonly LocalInstructionFile[]): void {
  if (files.length === 0) return
  const system = Array.isArray(event.system) ? event.system : []
  const rendered = formatLocalInstructions(files)
  const part = system.find(
    (item: any) =>
      item?.type === "text" &&
      typeof item.text === "string" &&
      instructionEntries(item).some((entry) => entry.key === "core/instructions"),
  )
  if (part !== undefined) {
    const entry = instructionEntries(part).find((item) => item.key === "core/instructions")
    if (entry !== undefined && typeof entry.text === "string" && entry.text !== "" && part.text.includes(entry.text)) {
      part.text = part.text.replace(entry.text, `${entry.text}\n\n${rendered}`)
    } else {
      part.text = `${part.text}\n\n${rendered}`
    }
    return
  }
  system.push({ type: "text", text: rendered })
}
