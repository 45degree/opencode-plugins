import { createHash } from "node:crypto"
import { mkdir, readFile, readdir, stat, writeFile } from "node:fs/promises"
import { homedir } from "node:os"
import { basename, dirname, extname, join } from "node:path"
import { parseSkillMarkdown } from "../../shared/frontmatter.js"
import { resolveFromDirectory } from "../../shared/paths.js"
import { isRecord } from "../../shared/util.js"

export interface LocalSkill {
  readonly id: string
  readonly name: string
  readonly description?: string
  readonly autoinvoke: boolean
  readonly path: string
  readonly content: string
}

const MAX_DEPTH = 6
const FETCH_TIMEOUT_MS = 10_000

function skillFromFile(id: string, filePath: string, raw: string): LocalSkill {
  const parsed = parseSkillMarkdown(raw)
  return {
    id,
    name: parsed.name ?? id,
    ...(parsed.description !== undefined ? { description: parsed.description } : {}),
    autoinvoke: parsed.autoinvoke,
    path: filePath,
    content: parsed.body,
  }
}

async function walkSkills(
  root: string,
  dir: string,
  depth: number,
  out: Map<string, LocalSkill>,
): Promise<void> {
  let entries
  try {
    entries = await readdir(dir, { withFileTypes: true })
  } catch {
    return
  }
  entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
  // A directory that contains SKILL.md is one skill; do not search inside it.
  const skillFile = entries.find((entry) => entry.isFile() && entry.name === "SKILL.md")
  if (skillFile !== undefined && depth > 0) {
    const filePath = join(dir, "SKILL.md")
    try {
      const raw = await readFile(filePath, "utf8")
      const id = basename(dir)
      out.set(id, skillFromFile(id, filePath, raw))
    } catch {
      // Ignore unreadable skill files.
    }
    return
  }
  for (const entry of entries) {
    if (entry.name.startsWith(".") || entry.name === "node_modules") continue
    const full = join(dir, entry.name)
    if (entry.isDirectory()) {
      if (depth < MAX_DEPTH) await walkSkills(root, full, depth + 1, out)
      continue
    }
    if (!entry.isFile()) continue
    if (depth === 0 && extname(entry.name).toLowerCase() === ".md" && entry.name !== "SKILL.md") {
      try {
        const raw = await readFile(full, "utf8")
        const id = basename(entry.name, extname(entry.name))
        out.set(id, skillFromFile(id, full, raw))
      } catch {
        // Ignore unreadable skill files.
      }
    }
  }
}

export async function discoverLocalSkills(
  root: string,
  out: Map<string, LocalSkill>,
): Promise<void> {
  let info
  try {
    info = await stat(root)
  } catch {
    return
  }
  if (!info.isDirectory()) return
  await walkSkills(root, root, 0, out)
}

function cacheBase(): string {
  const xdg = process.env.XDG_CACHE_HOME
  const base = xdg !== undefined && xdg.trim() !== "" ? xdg : join(homedir(), ".cache")
  return join(base, "opencode", "opencode-local-skills")
}

function assertSafeRelative(filePath: string): boolean {
  if (filePath.length === 0 || filePath.startsWith("/") || filePath.includes("\\")) return false
  return !filePath.split("/").some((part) => part === "" || part === "." || part === "..")
}

async function fetchWithTimeout(url: string): Promise<Response> {
  return fetch(url, { signal: AbortSignal.timeout(FETCH_TIMEOUT_MS) })
}

async function discoverHttpCatalog(
  rawUrl: string,
  out: Map<string, LocalSkill>,
  warn: (message: string) => void,
): Promise<void> {
  let base: URL
  try {
    base = new URL(rawUrl.endsWith("/") ? rawUrl : `${rawUrl}/`)
  } catch {
    warn(`skills: invalid URL ${rawUrl}; ignored`)
    return
  }
  let index: unknown
  try {
    const response = await fetchWithTimeout(new URL("index.json", base).toString())
    if (!response.ok) {
      warn(`skills: ${base.toString()} returned HTTP ${response.status}; ignored`)
      return
    }
    index = await response.json()
  } catch {
    warn(`skills: could not load catalog ${base.toString()}; ignored`)
    return
  }
  if (!isRecord(index) || !Array.isArray(index.skills)) {
    warn(`skills: catalog ${base.toString()} is missing a skills array; ignored`)
    return
  }
  for (const entry of index.skills) {
    if (!isRecord(entry) || typeof entry.name !== "string" || entry.name === "") continue
    if (!Array.isArray(entry.files) || entry.files.some((file) => typeof file !== "string" || !assertSafeRelative(file))) {
      warn(`skills: catalog entry ${entry.name} has invalid files; ignored`)
      continue
    }
    const files = entry.files as string[]
    const entryFile = files.includes("SKILL.md") ? "SKILL.md" : files.find((file) => file === `${entry.name}.md`)
    if (entryFile === undefined) {
      warn(`skills: catalog entry ${entry.name} has no SKILL.md or ${entry.name}.md; ignored`)
      continue
    }
    const version = typeof entry.version === "string" || typeof entry.version === "number" ? String(entry.version) : ""
    const hash = createHash("sha256").update(`${base.toString()}|${entry.name}|${version}`).digest("hex").slice(0, 16)
    const skillDir = join(cacheBase(), hash, entry.name)
    let failed = false
    for (const file of files) {
      const fileUrl = new URL(`${encodeURIComponent(entry.name)}/${file}`, base)
      if (fileUrl.origin !== base.origin) {
        warn(`skills: catalog entry ${entry.name} references another origin; ignored`)
        failed = true
        break
      }
      try {
        const response = await fetchWithTimeout(fileUrl.toString())
        if (!response.ok) {
          warn(`skills: ${fileUrl.toString()} returned HTTP ${response.status}; ignored ${entry.name}`)
          failed = true
          break
        }
        const bytes = Buffer.from(await response.arrayBuffer())
        const target = join(skillDir, ...file.split("/"))
        await mkdir(dirname(target), { recursive: true })
        await writeFile(target, bytes)
      } catch {
        warn(`skills: could not download ${fileUrl.toString()}; ignored ${entry.name}`)
        failed = true
        break
      }
    }
    if (failed) continue
    try {
      const filePath = join(skillDir, ...entryFile.split("/"))
      const raw = await readFile(filePath, "utf8")
      out.set(entry.name, skillFromFile(entry.name, filePath, raw))
    } catch {
      warn(`skills: could not read downloaded skill ${entry.name}; ignored`)
    }
  }
}

export async function collectLocalSkills(
  raw: unknown,
  directory: string,
  warn: (message: string) => void,
): Promise<LocalSkill[]> {
  let paths: string[] = []
  let urls: string[] = []
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (typeof item !== "string") continue
      if (/^https?:\/\//i.test(item)) urls.push(item)
      else paths.push(item)
    }
  } else if (isRecord(raw)) {
    if (Array.isArray(raw.paths)) paths = raw.paths.filter((item): item is string => typeof item === "string")
    if (Array.isArray(raw.urls)) urls = raw.urls.filter((item): item is string => typeof item === "string")
  } else if (raw !== undefined) {
    warn("skills must be an array or { paths, urls }; ignored")
    return []
  }
  const found = new Map<string, LocalSkill>()
  for (const configuredPath of paths) {
    const root = resolveFromDirectory(configuredPath, directory)
    await discoverLocalSkills(root, found)
  }
  for (const url of urls) {
    await discoverHttpCatalog(url, found, warn)
  }
  return [...found.values()]
}
