import { readFile } from "node:fs/promises"
import { join } from "node:path"
import { globalConfigDirectory } from "./shared/paths.js"

export const CONFIG_FILE_NAME = "agent-plugins.json"

export const MODULE_NAMES = [
  "claude-mcp",
  "skill-override",
  "newapi-provider",
  "system-prompt-templates",
  "skills",
  "opencode-local",
] as const

export type ModuleName = (typeof MODULE_NAMES)[number]

export interface ClaudeMcpSection {
  enable: boolean
  readProject: boolean
  globalDirectories: string[]
}

export interface ToggleSection {
  enable: boolean
}

export interface NewapiSection {
  enable: boolean
  options: Record<string, unknown>
}

export interface SkillsSection {
  enable: boolean
  inject: Record<string, boolean>
}

export interface UnifiedConfig {
  "claude-mcp": ClaudeMcpSection
  "skill-override": ToggleSection
  "newapi-provider": NewapiSection
  "system-prompt-templates": ToggleSection
  skills: SkillsSection
  "opencode-local": ToggleSection
}

export function defaultConfig(): UnifiedConfig {
  return {
    "claude-mcp": { enable: true, readProject: true, globalDirectories: [] },
    "skill-override": { enable: true },
    "newapi-provider": { enable: true, options: {} },
    "system-prompt-templates": { enable: true },
    skills: { enable: true, inject: {} },
    "opencode-local": { enable: true },
  }
}

export function unifiedConfigPath(): string {
  return join(globalConfigDirectory(), CONFIG_FILE_NAME)
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
}

function readEnable(
  section: Record<string, unknown>,
  name: string,
  fallback: boolean,
  warnings: string[],
): boolean {
  const value = section.enable
  if (value === undefined) return true
  if (typeof value !== "boolean") {
    warnings.push(`${name}: "enable" must be a boolean; keeping previous value`)
    return fallback
  }
  return value
}

function warnUnknown(section: Record<string, unknown>, name: string, allowed: readonly string[], warnings: string[]) {
  for (const key of Object.keys(section)) {
    if (key === "$schema" || allowed.includes(key)) continue
    warnings.push(`${name}: unknown field "${key}" ignored`)
  }
}

function parseClaudeMcp(
  raw: unknown,
  fallback: ClaudeMcpSection,
  warnings: string[],
): ClaudeMcpSection {
  if (raw === undefined) return { ...fallback }
  if (!isRecord(raw)) {
    warnings.push("claude-mcp: section must be an object; keeping previous value")
    return { ...fallback }
  }
  const enable = readEnable(raw, "claude-mcp", fallback.enable, warnings)
  warnUnknown(raw, "claude-mcp", ["enable", "readProject", "globalDirectories"], warnings)
  let readProject = fallback.readProject
  if (raw.readProject !== undefined) {
    if (typeof raw.readProject === "boolean") readProject = raw.readProject
    else warnings.push('claude-mcp: "readProject" must be a boolean; keeping previous value')
  }
  let globalDirectories = [...fallback.globalDirectories]
  if (raw.globalDirectories !== undefined) {
    if (
      Array.isArray(raw.globalDirectories) &&
      raw.globalDirectories.every((item) => typeof item === "string")
    ) {
      globalDirectories = [...raw.globalDirectories]
    } else {
      warnings.push('claude-mcp: "globalDirectories" must be an array of strings; keeping previous value')
    }
  }
  return { enable, readProject, globalDirectories }
}

function parseToggle(
  raw: unknown,
  name: string,
  fallback: ToggleSection,
  warnings: string[],
): ToggleSection {
  if (raw === undefined) return { enable: fallback.enable }
  if (!isRecord(raw)) {
    warnings.push(`${name}: section must be an object; keeping previous value`)
    return { ...fallback }
  }
  const enable = readEnable(raw, name, fallback.enable, warnings)
  warnUnknown(raw, name, ["enable"], warnings)
  return { enable }
}

function parseNewapi(raw: unknown, fallback: NewapiSection, warnings: string[]): NewapiSection {
  if (raw === undefined) return { enable: fallback.enable, options: { ...fallback.options } }
  if (!isRecord(raw)) {
    warnings.push("newapi-provider: section must be an object; keeping previous value")
    return { enable: fallback.enable, options: { ...fallback.options } }
  }
  const enable = readEnable(raw, "newapi-provider", fallback.enable, warnings)
  const options: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(raw)) {
    if (key === "enable" || key === "$schema") continue
    options[key] = value
  }
  return { enable, options }
}

function parseSkills(raw: unknown, fallback: SkillsSection, warnings: string[]): SkillsSection {
  if (raw === undefined) return { enable: fallback.enable, inject: { ...fallback.inject } }
  if (!isRecord(raw)) {
    warnings.push("skills: section must be an object; keeping previous value")
    return { enable: fallback.enable, inject: { ...fallback.inject } }
  }
  const enable = readEnable(raw, "skills", fallback.enable, warnings)
  warnUnknown(raw, "skills", ["enable", "inject"], warnings)
  const inject: Record<string, boolean> = { ...fallback.inject }
  if (raw.inject !== undefined) {
    if (!isRecord(raw.inject)) {
      warnings.push('skills: "inject" must be an object keyed by skill id; keeping previous value')
    } else {
      for (const [id, value] of Object.entries(raw.inject)) {
        if (typeof value === "boolean") inject[id] = value
        else warnings.push(`skills: inject.${id} must be a boolean; ignored`)
      }
    }
  }
  return { enable, inject }
}

export function parseUnifiedConfig(
  raw: unknown,
  fallback: UnifiedConfig = defaultConfig(),
): { config: UnifiedConfig; warnings: string[] } {
  const warnings: string[] = []
  if (!isRecord(raw)) {
    warnings.push("agent-plugins config: root must be an object; keeping previous configuration")
    return { config: fallback, warnings }
  }
  const known = new Set<string>([...MODULE_NAMES, "$schema"])
  for (const key of Object.keys(raw)) {
    if (!known.has(key)) warnings.push(`agent-plugins config: unknown field "${key}" ignored`)
  }
  const defaults = defaultConfig()
  return {
    config: {
      "claude-mcp": parseClaudeMcp(raw["claude-mcp"], raw["claude-mcp"] === undefined ? defaults["claude-mcp"] : fallback["claude-mcp"], warnings),
      "skill-override": parseToggle(raw["skill-override"], "skill-override", raw["skill-override"] === undefined ? defaults["skill-override"] : fallback["skill-override"], warnings),
      "newapi-provider": parseNewapi(raw["newapi-provider"], raw["newapi-provider"] === undefined ? defaults["newapi-provider"] : fallback["newapi-provider"], warnings),
      "system-prompt-templates": parseToggle(raw["system-prompt-templates"], "system-prompt-templates", raw["system-prompt-templates"] === undefined ? defaults["system-prompt-templates"] : fallback["system-prompt-templates"], warnings),
      skills: parseSkills(raw.skills, raw.skills === undefined ? defaults.skills : fallback.skills, warnings),
      "opencode-local": parseToggle(raw["opencode-local"], "opencode-local", raw["opencode-local"] === undefined ? defaults["opencode-local"] : fallback["opencode-local"], warnings),
    },
    warnings,
  }
}

export interface ReadConfigResult {
  readonly raw: string | null
  readonly config: UnifiedConfig
  readonly warnings: string[]
  readonly valid: boolean
}

export async function readUnifiedConfigFile(
  path: string,
  fallback: UnifiedConfig,
): Promise<ReadConfigResult> {
  let raw: string
  try {
    raw = await readFile(path, "utf8")
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      return { raw: null, config: defaultConfig(), warnings: [], valid: true }
    }
    return {
      raw: null,
      config: fallback,
      warnings: [`agent-plugins config: ${path} read failed; keeping previous configuration`],
      valid: false,
    }
  }
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    return {
      raw,
      config: fallback,
      warnings: [`agent-plugins config: ${path} contains invalid JSON; keeping previous configuration`],
      valid: false,
    }
  }
  const { config, warnings } = parseUnifiedConfig(parsed, fallback)
  return { raw, config, warnings, valid: true }
}
