import assert from "node:assert/strict"
import { mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { test } from "node:test"
import {
  defaultConfig,
  parseUnifiedConfig,
  readUnifiedConfigFile,
  unifiedConfigPath,
} from "../src/config.js"

test("defaults enable every module and inject every skill", () => {
  const config = defaultConfig()
  assert.equal(config["claude-mcp"].enable, true)
  assert.equal(config["claude-mcp"].readProject, true)
  assert.deepEqual(config["claude-mcp"].globalDirectories, [])
  assert.equal(config["skill-override"].enable, true)
  assert.equal(config["newapi-provider"].enable, true)
  assert.equal(config["system-prompt-templates"].enable, true)
  assert.equal(config.skills.enable, true)
  assert.deepEqual(config.skills.inject, {})
  assert.equal(config["opencode-local"].enable, true)
})

test("parses enable switches and module options", () => {
  const { config, warnings } = parseUnifiedConfig({
    "claude-mcp": { enable: false, readProject: false, globalDirectories: ["~/.config/mcp"] },
    "skill-override": { enable: true },
    "newapi-provider": { enable: true, cache: false, providers: [] },
    "system-prompt-templates": { enable: false },
    skills: { enable: true, inject: { "tech-docs": false, "code-construction": true } },
    "opencode-local": { enable: false },
  })
  assert.deepEqual(warnings, [])
  assert.equal(config["claude-mcp"].enable, false)
  assert.equal(config["claude-mcp"].readProject, false)
  assert.deepEqual(config["claude-mcp"].globalDirectories, ["~/.config/mcp"])
  assert.deepEqual(config["newapi-provider"].options, { cache: false, providers: [] })
  assert.equal(config["system-prompt-templates"].enable, false)
  assert.deepEqual(config.skills.inject, { "tech-docs": false, "code-construction": true })
  assert.equal(config["opencode-local"].enable, false)
})

test("invalid module fields keep previous valid values and warn", () => {
  const fallback = parseUnifiedConfig({
    "claude-mcp": { enable: true, readProject: false, globalDirectories: ["old"] },
    skills: { enable: true, inject: { "tech-docs": false } },
  }).config
  const { config, warnings } = parseUnifiedConfig(
    {
      "claude-mcp": { enable: "yes", readProject: "no", globalDirectories: [1], extra: true },
      skills: { inject: { "tech-docs": "no", "code-construction": false } },
      unknown: {},
    },
    fallback,
  )
  assert.equal(config["claude-mcp"].enable, true)
  assert.equal(config["claude-mcp"].readProject, false)
  assert.deepEqual(config["claude-mcp"].globalDirectories, ["old"])
  assert.deepEqual(config.skills.inject, { "tech-docs": false, "code-construction": false })
  assert.ok(warnings.some((warning) => warning.includes('"enable" must be a boolean')))
  assert.ok(warnings.some((warning) => warning.includes("unknown field \"extra\"")))
  assert.ok(warnings.some((warning) => warning.includes("unknown field \"unknown\"")))
  assert.ok(warnings.some((warning) => warning.includes("inject.tech-docs")))
})

test("non-object root keeps previous configuration", () => {
  const fallback = defaultConfig()
  fallback["skill-override"].enable = false
  const { config, warnings } = parseUnifiedConfig([], fallback)
  assert.equal(config, fallback)
  assert.match(warnings[0] ?? "", /root must be an object/)
})

test("reads config file, missing file defaults, invalid JSON keeps fallback", async () => {
  const dir = await mkdtemp(join(tmpdir(), "agent-plugins-config-"))
  const previous = process.env.OPENCODE_CONFIG_DIR
  process.env.OPENCODE_CONFIG_DIR = dir
  try {
    const path = unifiedConfigPath()
    assert.equal(path, join(dir, "agent-plugins.json"))
    const missing = await readUnifiedConfigFile(path, defaultConfig())
    assert.equal(missing.valid, true)
    assert.equal(missing.raw, null)
    assert.equal(missing.config["skills"].enable, true)

    const fallback = defaultConfig()
    fallback.skills.enable = false
    await writeFile(path, "{not json")
    const invalid = await readUnifiedConfigFile(path, fallback)
    assert.equal(invalid.valid, false)
    assert.equal(invalid.config, fallback)
    assert.match(invalid.warnings[0] ?? "", /invalid JSON/)

    await writeFile(path, JSON.stringify({ skills: { enable: false } }))
    const valid = await readUnifiedConfigFile(path, fallback)
    assert.equal(valid.valid, true)
    assert.equal(valid.config.skills.enable, false)
  } finally {
    if (previous === undefined) delete process.env.OPENCODE_CONFIG_DIR
    else process.env.OPENCODE_CONFIG_DIR = previous
    await rm(dir, { recursive: true, force: true })
  }
})
