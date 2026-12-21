import { readFile } from "node:fs/promises"
import { join } from "node:path"
import { globalConfigDirectory, workspaceDirectoriesFarthestFirst } from "../../shared/paths.js"
import { deepMerge, isRecord } from "../../shared/util.js"

export interface LoadedLocalConfig {
  readonly config: Record<string, unknown>
  readonly warnings: string[]
  readonly signature: string
}

export function localConfigSources(directory: string, globalDir = globalConfigDirectory()): string[] {
  const sources: string[] = [join(globalDir, "opencode.local.json")]
  for (const dir of workspaceDirectoriesFarthestFirst(directory)) {
    sources.push(join(dir, "opencode.local.json"))
    sources.push(join(dir, ".opencode", "opencode.local.json"))
  }
  return [...new Set(sources)]
}

export async function loadOpencodeLocalConfig(
  directory: string,
  globalDir = globalConfigDirectory(),
): Promise<LoadedLocalConfig> {
  const warnings: string[] = []
  let merged: Record<string, unknown> = {}
  const parts: Array<{ path: string; value: unknown }> = []
  for (const source of localConfigSources(directory, globalDir)) {
    let raw: string
    try {
      raw = await readFile(source, "utf8")
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === "ENOENT") continue
      warnings.push(`[opencode-local] ${source}: read failed`)
      continue
    }
    let parsed: unknown
    try {
      parsed = JSON.parse(raw)
    } catch {
      warnings.push(`[opencode-local] ${source}: invalid JSON`)
      continue
    }
    if (!isRecord(parsed)) {
      warnings.push(`[opencode-local] ${source}: root must be an object`)
      continue
    }
    merged = deepMerge(merged, parsed) as Record<string, unknown>
    parts.push({ path: source, value: parsed })
  }
  return {
    config: merged,
    warnings,
    signature: JSON.stringify(merged),
  }
}
