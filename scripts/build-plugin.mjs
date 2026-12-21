#!/usr/bin/env node
// Build and check the unified OpenCode plugin artifacts.
// Usage: node scripts/build-plugin.mjs [--check] [--root <repo>]
import { createHash } from "node:crypto"
import { existsSync, readdirSync, readFileSync } from "node:fs"
import { mkdir, mkdtemp, readFile, readdir, rm, stat, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { dirname, join, relative, resolve, sep } from "node:path"
import { fileURLToPath } from "node:url"

const SEMVER = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/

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

function findPackageRoot(fromFile, root) {
  let dir = dirname(fromFile)
  while (dir.startsWith(root) && dir !== root) {
    if (existsSync(join(dir, "package.json"))) return dir
    const parent = dirname(dir)
    if (parent === dir) return undefined
    dir = parent
  }
  return undefined
}

function findLicenseFile(packageDir) {
  const found = readdirSync(packageDir).find((entry) => /^(licen[cs]e|copying|notice)(\.(md|txt|html))?$/i.test(entry))
  return found === undefined ? undefined : join(packageDir, found)
}

function inlinedLicenses(metafile, root) {
  const sections = new Map()
  for (const input of Object.keys(metafile.inputs ?? {})) {
    const absolute = resolve(root, input)
    if (!absolute.includes(`${sep}node_modules${sep}`)) continue
    const packageRoot = findPackageRoot(absolute, root)
    if (packageRoot === undefined || sections.has(packageRoot)) continue
    const manifest = JSON.parse(readFileSync(join(packageRoot, "package.json"), "utf8"))
    const licensePath = findLicenseFile(packageRoot)
    if (licensePath === undefined) {
      throw new Error(`no license file found for inlined package ${manifest.name}`)
    }
    sections.set(packageRoot, {
      name: manifest.name,
      version: manifest.version,
      license: manifest.license ?? "unknown",
      text: readFileSync(licensePath, "utf8").trim(),
    })
  }
  return [...sections.values()]
    .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
    .map((section) => `${section.name} v${section.version} (${section.license})\n\n${section.text}`)
    .join("\n\n---\n\n")
}

export async function bundleOpenCode(root, bundle) {
  const esbuild = await import("esbuild")
  const tempDir = await mkdtemp(join(tmpdir(), "opencode-plugin-build-"))
  try {
    const outfile = join(tempDir, "index.js")
    const result = await esbuild.build({
      entryPoints: [join(root, "src/index.ts")],
      outfile,
      bundle: true,
      format: "esm",
      platform: "node",
      target: "node20",
      charset: "utf8",
      absWorkingDir: root,
      metafile: true,
      external: ["@opencode/plugin", "@opencode/plugin/*", "effect", "effect/*", "node:*", "bun:*"],
      define: { __OPENCODE_SKILLS_BUNDLE__: JSON.stringify(bundle) },
      logLevel: "silent",
      legalComments: "none",
      // Nunjucks is CommonJS and requires node builtins at runtime; the banner
      // gives the ESM bundle a real require backed by createRequire.
      banner: {
        js: "// Generated by scripts/build-plugin.mjs. Do not edit.\nimport { createRequire } from 'node:module'; const require = createRequire(import.meta.url);",
      },
    })
    return {
      code: await readFile(outfile, "utf8"),
      licenses: `${inlinedLicenses(result.metafile, root)}\n`,
    }
  } finally {
    await rm(tempDir, { recursive: true, force: true })
  }
}

async function readJson(path) {
  return JSON.parse(await readFile(path, "utf8"))
}

export async function run({ root = resolve(dirname(fileURLToPath(import.meta.url)), ".."), check = false } = {}) {
  const version = await readVersion(root)
  const bundle = await collectSkills(root, version)
  const { code: dist, licenses } = await bundleOpenCode(root, bundle)
  const distPath = join(root, "dist/index.js")
  const licensesPath = join(root, "dist/THIRD-PARTY-LICENSES")
  const problems = []

  if (check) {
    const existingDist = await readFile(distPath, "utf8").catch(() => null)
    if (existingDist === null) {
      problems.push("dist/index.js is missing; run npm run build:plugin")
    } else if (existingDist !== dist) {
      problems.push("dist/index.js is out of date; run npm run build:plugin")
    }
    const existingLicenses = await readFile(licensesPath, "utf8").catch(() => null)
    if (existingLicenses === null) {
      problems.push("dist/THIRD-PARTY-LICENSES is missing; run npm run build:plugin")
    } else if (existingLicenses !== licenses) {
      problems.push("dist/THIRD-PARTY-LICENSES is out of date; run npm run build:plugin")
    }
    if (problems.length > 0) {
      for (const problem of problems) console.error(`✗ ${problem}`)
      throw new Error(`opencode plugin check failed (${problems.length} problem(s))`)
    }
    console.log(`✓ opencode plugin artifacts up to date (version ${version}, backend hash ${bundle.hash})`)
    return { version, hash: bundle.hash, skills: bundle.skills.length }
  }

  await mkdir(dirname(distPath), { recursive: true })
  await writeFile(distPath, dist)
  await writeFile(licensesPath, licenses)
  console.log(
    `✓ built opencode plugin ${version}: ${bundle.skills.length} skills, dist ${Buffer.byteLength(dist)} bytes, hash ${bundle.hash}`,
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
      console.log("Usage: node scripts/build-plugin.mjs [--check] [--root <repo>]")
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
