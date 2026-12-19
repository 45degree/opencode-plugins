#!/usr/bin/env node
// Build and check the tech-docs plugin artifacts.
// Usage: node scripts/build-tech-docs.mjs [--check] [--root <repo>]
import { createHash } from "node:crypto"
import { mkdir, mkdtemp, readFile, readdir, rm, stat, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { dirname, join, relative, resolve, sep } from "node:path"
import { fileURLToPath } from "node:url"

const SEMVER = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/
const MANIFEST_PATHS = {
  marketplace: ".codebuddy-plugin/marketplace.json",
  plugin: ".codebuddy-plugin/plugin.json",
  opencode: ".opencode/package.json",
}

function stripQuotes(value) {
  const trimmed = value.trim()
  if (
    (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
    (trimmed.startsWith("'") && trimmed.endsWith("'"))
  ) {
    return trimmed.slice(1, -1)
  }
  return trimmed
}

export function parseSkillMarkdown(raw) {
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/)
  if (!match) throw new Error("SKILL.md is missing YAML frontmatter")
  const lines = match[1].split(/\r?\n/)
  let name
  let description
  let autoinvoke = true
  for (let i = 0; i < lines.length; i += 1) {
    const keyMatch = lines[i].match(/^([A-Za-z0-9_-]+):(?:\s*(.*))?$/)
    if (!keyMatch) continue
    const [, key, rawValue = ""] = keyMatch
    const value = rawValue.trim()
    if (key === "name") name = stripQuotes(value)
    if (key === "disable-model-invocation") {
      autoinvoke = stripQuotes(value).toLowerCase() !== "true"
    }
    if (key === "metadata") {
      let j = i + 1
      while (j < lines.length && (lines[j].trim() === "" || /^\s+/.test(lines[j]))) {
        const nested = lines[j].match(/^\s+opencode\/autoinvoke:\s*(.*)$/)
        if (nested) autoinvoke = stripQuotes(nested[1]).toLowerCase() !== "false"
        j += 1
      }
      i = j - 1
    }
    if (key === "description") {
      if (/^[|>][+-]?$/.test(value)) {
        const block = []
        let j = i + 1
        while (j < lines.length && (lines[j].trim() === "" || /^\s+/.test(lines[j]))) {
          block.push(lines[j].replace(/^ {2}/, ""))
          j += 1
        }
        description = value.startsWith(">")
          ? block.join(" ").replace(/\s+/g, " ").trim()
          : block.join("\n").trim()
        i = j - 1
      } else {
        description = stripQuotes(value)
      }
    }
  }
  if (!name) throw new Error("SKILL.md is missing frontmatter name")
  if (!description) throw new Error("SKILL.md is missing frontmatter description")
  const body = raw.slice(match[0].length).replace(/^\r?\n/, "")
  return { name, description, body, autoinvoke }
}

async function walkFiles(dir, base = dir) {
  const entries = await readdir(dir, { withFileTypes: true })
  const files = []
  for (const entry of entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))) {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) {
      files.push(...(await walkFiles(full, base)))
    } else if (entry.isFile()) {
      files.push(relative(base, full).split(sep).join("/"))
    } else {
      throw new Error(`Unsupported entry in skill directory: ${full}`)
    }
  }
  return files
}

async function readVersion(root) {
  const pkg = await readJson(join(root, "package.json"))
  const version = typeof pkg.version === "string" ? pkg.version.trim() : ""
  if (!SEMVER.test(version)) throw new Error(`Invalid semver in package.json version: ${version}`)
  return version
}

export async function discoverSkillIds(root) {
  const skillsRoot = join(root, "skills")
  const entries = await readdir(skillsRoot, { withFileTypes: true })
  const ids = []
  for (const entry of entries) {
    if (!entry.isDirectory()) continue
    try {
      const info = await stat(join(skillsRoot, entry.name, "SKILL.md"))
      if (info.isFile()) ids.push(entry.name)
    } catch {
      // Directories without SKILL.md are not skills.
    }
  }
  ids.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0))
  if (ids.length === 0) throw new Error("No skills found under skills/")
  return ids
}

export async function collectSkills(root, version) {
  const skills = []
  for (const id of await discoverSkillIds(root)) {
    const skillDir = join(root, "skills", id)
    const skillFile = join(skillDir, "SKILL.md")
    let raw
    try {
      raw = await readFile(skillFile, "utf8")
    } catch (error) {
      throw new Error(`Missing skill file ${relative(root, skillFile)}: ${String(error)}`)
    }
    const parsed = parseSkillMarkdown(raw)
    const paths = await walkFiles(skillDir)
    const files = []
    for (const filePath of paths) {
      const full = join(skillDir, ...filePath.split("/"))
      const bytes = await readFile(full)
      const mode = (await stat(full)).mode
      files.push({
        path: filePath,
        content: bytes.includes(0) ? bytes.toString("base64") : bytes.toString("utf8"),
        encoding: bytes.includes(0) ? "base64" : "utf8",
        executable: (mode & 0o111) !== 0,
      })
    }
    skills.push({
      id,
      name: parsed.name,
      description: parsed.description,
      body: parsed.body,
      autoinvoke: parsed.autoinvoke,
      files,
    })
  }
  const hash = createHash("sha256")
    .update(JSON.stringify({ version, skills }))
    .digest("hex")
    .slice(0, 16)
  return { version, hash, skills }
}

export async function bundleOpenCode(root, bundle) {
  const esbuild = await import("esbuild")
  const tempDir = await mkdtemp(join(tmpdir(), "tech-docs-build-"))
  try {
    const outfile = join(tempDir, "index.js")
    await esbuild.build({
      entryPoints: [join(root, ".opencode/src/index.ts")],
      outfile,
      bundle: true,
      format: "esm",
      platform: "node",
      target: "node20",
      external: ["@opencode/plugin"],
      define: { __TECH_DOCS_BUNDLE__: JSON.stringify(bundle) },
      logLevel: "silent",
      legalComments: "none",
      banner: { js: "// Generated by scripts/build-tech-docs.mjs. Do not edit." },
    })
    return await readFile(outfile, "utf8")
  } finally {
    await rm(tempDir, { recursive: true, force: true })
  }
}

async function readJson(path) {
  return JSON.parse(await readFile(path, "utf8"))
}

async function writeJson(path, value) {
  await writeFile(path, `${JSON.stringify(value, null, 2)}\n`)
}

function versionSyncProblem(name, actual, expected) {
  if (actual === expected) return null
  return `${name} version is ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`
}

export async function syncVersions(root, version, { check }) {
  const problems = []
  const marketplacePath = join(root, MANIFEST_PATHS.marketplace)
  const pluginPath = join(root, MANIFEST_PATHS.plugin)
  const opencodePath = join(root, MANIFEST_PATHS.opencode)

  const marketplace = await readJson(marketplacePath)
  const plugin = await readJson(pluginPath)
  const opencode = await readJson(opencodePath)

  if (check) {
    problems.push(versionSyncProblem("marketplace.json", marketplace.version, version))
    const entry = (marketplace.plugins ?? []).find((item) => item.name === "tech-docs")
    if (!entry) problems.push("marketplace.json is missing the tech-docs plugin entry")
    else problems.push(versionSyncProblem("marketplace.json tech-docs entry", entry.version, version))
    problems.push(versionSyncProblem("plugin.json", plugin.version, version))
    problems.push(versionSyncProblem(".opencode/package.json", opencode.version, version))
  } else {
    marketplace.version = version
    for (const entry of marketplace.plugins ?? []) {
      if (entry.name === "tech-docs") entry.version = version
    }
    plugin.version = version
    opencode.version = version
    await writeJson(marketplacePath, marketplace)
    await writeJson(pluginPath, plugin)
    await writeJson(opencodePath, opencode)
  }
  return problems.filter(Boolean)
}

export async function run({ root = resolve(dirname(fileURLToPath(import.meta.url)), ".."), check = false } = {}) {
  const version = await readVersion(root)
  const bundle = await collectSkills(root, version)
  const dist = await bundleOpenCode(root, bundle)
  const distPath = join(root, ".opencode/dist/index.js")
  const problems = await syncVersions(root, version, { check })

  if (await readdir(join(root, ".opencode")).then((names) => names.includes("skills")).catch(() => false)) {
    problems.push(".opencode/skills must not exist; OpenCode skill content is embedded in dist/index.js")
  }

  if (check) {
    const existingDist = await readFile(distPath, "utf8").catch(() => null)
    if (existingDist === null) {
      problems.push(".opencode/dist/index.js is missing; run npm run build:tech-docs")
    } else if (existingDist !== dist) {
      problems.push(".opencode/dist/index.js is out of date; run npm run build:tech-docs")
    }
    if (problems.length > 0) {
      for (const problem of problems) console.error(`✗ ${problem}`)
      throw new Error(`tech-docs check failed (${problems.length} problem(s))`)
    }
    console.log(`✓ tech-docs artifacts up to date (version ${version}, backend hash ${bundle.hash})`)
    return { version, hash: bundle.hash, skills: bundle.skills.length }
  }

  await mkdir(dirname(distPath), { recursive: true })
  await writeFile(distPath, dist)
  console.log(
    `✓ built tech-docs ${version}: ${bundle.skills.length} skills, OpenCode dist ${Buffer.byteLength(dist)} bytes, hash ${bundle.hash}`,
  )
  return { version, hash: bundle.hash, skills: bundle.skills.length }
}

export function parseArgs(argv) {
  let check = false
  let root
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i]
    if (arg === "--check") check = true
    else if (arg === "--root") {
      const value = argv[i + 1]
      if (value === undefined || value === "" || value.startsWith("--")) {
        throw new Error("--root requires a value, e.g. --root /path/to/repo")
      }
      root = value
      i += 1
    } else if (arg === "--help" || arg === "-h") {
      console.log("Usage: node scripts/build-tech-docs.mjs [--check] [--root <repo>]")
      process.exit(0)
    } else {
      throw new Error(`Unknown argument: ${arg}`)
    }
  }
  return { check, root }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const options = parseArgs(process.argv.slice(2))
    await run(options)
  } catch (error) {
    console.error(String(error instanceof Error ? error.message : error))
    process.exit(1)
  }
}
