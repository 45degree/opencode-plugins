import assert from "node:assert/strict"
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { afterEach, test } from "node:test"
import { loadOpencodeLocalConfig, localConfigSources } from "../../src/modules/opencode-local/config.js"
import { discoverWorkspaceDirectories } from "../../src/shared/paths.js"

const originalEnv = { ...process.env }
const tempDirs: string[] = []

afterEach(async () => {
  process.env = { ...originalEnv }
  await Promise.all(tempDirs.splice(0).map((dir) => rm(dir, { recursive: true, force: true })))
})

async function setup() {
  const home = await mkdtemp(join(tmpdir(), "opencode-local-config-"))
  tempDirs.push(home)
  process.env.HOME = home
  delete process.env.OPENCODE_CONFIG_DIR
  delete process.env.XDG_CONFIG_HOME
  const globalDir = join(home, ".config", "opencode")
  const project = join(home, "work", "project")
  const nested = join(project, "packages", "web")
  await mkdir(globalDir, { recursive: true })
  await mkdir(nested, { recursive: true })
  return { home, globalDir, project, nested }
}

test("discovers workspace directories from nearest to home", async () => {
  const { home, project, nested } = await setup()
  const dirs = discoverWorkspaceDirectories(nested)
  assert.equal(dirs[0], nested)
  assert.ok(dirs.includes(project))
  assert.equal(dirs[dirs.length - 1], home)
})

test("merges global, ancestor and .opencode local config with nearest winning", async () => {
  const { globalDir, project, nested } = await setup()
  await writeFile(
    join(globalDir, "opencode.local.json"),
    JSON.stringify({
      providers: { global: { name: "global" }, shared: { name: "global" } },
      websearch: { provider: "global" },
    }),
  )
  await writeFile(
    join(project, "opencode.local.json"),
    JSON.stringify({
      providers: { shared: { name: "project" }, project: { name: "project" } },
      websearch: { provider: "project" },
    }),
  )
  await mkdir(join(project, ".opencode"), { recursive: true })
  await writeFile(join(project, ".opencode", "opencode.local.json"), JSON.stringify({ providers: { shared: { name: "dot-opencode" } } }))
  const sources = localConfigSources(nested)
  assert.ok(sources.indexOf(join(globalDir, "opencode.local.json")) < sources.indexOf(join(project, "opencode.local.json")))
  const loaded = await loadOpencodeLocalConfig(nested)
  const providers = loaded.config.providers as Record<string, { name: string }>
  assert.equal(providers.global.name, "global")
  assert.equal(providers.project.name, "project")
  assert.equal(providers.shared.name, "dot-opencode")
  assert.deepEqual(loaded.config.websearch, { provider: "project" })
  assert.deepEqual(loaded.warnings, [])
})

test("invalid JSON layers warn and are skipped without dropping valid layers", async () => {
  const { globalDir, project } = await setup()
  await writeFile(join(globalDir, "opencode.local.json"), JSON.stringify({ agents: { a: { mode: "primary" } } }))
  await writeFile(join(project, "opencode.local.json"), "{bad")
  const loaded = await loadOpencodeLocalConfig(project)
  assert.ok((loaded.config.agents as Record<string, unknown>).a)
  assert.match(loaded.warnings.join("\n"), /invalid JSON/)
})
