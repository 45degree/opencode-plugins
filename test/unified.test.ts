import assert from "node:assert/strict"
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { afterEach, test } from "node:test"
import plugin from "../dist/index.js"

const originalEnv = { ...process.env }
const tempDirs: string[] = []

afterEach(async () => {
  process.env = { ...process.env, ...originalEnv }
  await Promise.all(tempDirs.splice(0).map((dir) => rm(dir, { recursive: true, force: true })))
})

async function makeEnv() {
  const root = await mkdtemp(join(tmpdir(), "opencode-plugin-dist-"))
  tempDirs.push(root)
  process.env.HOME = root
  process.env.XDG_CONFIG_HOME = join(root, ".config")
  process.env.XDG_CACHE_HOME = join(root, ".cache")
  const configDir = join(root, ".config", "opencode")
  const project = join(root, "project")
  await mkdir(configDir, { recursive: true })
  await mkdir(project, { recursive: true })
  process.env.OPENCODE_CONFIG_DIR = configDir
  return { root, configDir, project }
}

function makeContext(project: string) {
  const skills = new Map<string, any>()
  const commands = new Map<string, any>()
  const providers = new Map<string, any>()
  const models = new Map<string, any>([
    ["magpie/m1", { id: "m1", providerID: "magpie", name: "old", enabled: true, limit: { context: 1, output: 1 } }],
  ])
  const agents = new Map<string, any>()
  const mcp = new Map<string, any>()
  const references = new Map<string, any>()
  const hooks: Record<string, Array<(event: any) => any>> = {}
  const disposed: string[] = []
  let websearchDefault: string | false | undefined
  const prompts: any[] = []
  const registration = (name: string) => ({
    dispose: async () => {
      disposed.push(name)
    },
  })
  const ctx = {
    location: { directory: project },
    skill: {
      transform: async (callback: (editor: any) => void) => {
        callback({
          add: (skill: any) => skills.set(skill.id, skill),
          list: () => [...skills.values()],
          update: (id: string, update: (skill: any) => void) => {
            const skill = skills.get(id)
            if (skill) update(skill)
          },
        })
        return registration("skill")
      },
    },
    command: {
      transform: async (callback: (editor: any) => void) => {
        callback({ add: (command: any) => commands.set(command.name, command) })
        return registration("command")
      },
    },
    provider: {
      transform: async (callback: (editor: any) => void) => {
        callback({
          get: (id: string) => providers.get(id),
          add: (input: any) => providers.set(input.info.id, input),
        })
        return registration("provider")
      },
    },
    model: {
      transform: async (callback: (editor: any) => void) => {
        callback({
          get: (providerID: string, modelID: string) => models.get(`${providerID}/${modelID}`),
          update: (providerID: string, modelID: string, update: (model: any) => void) => {
            const model = models.get(`${providerID}/${modelID}`)
            if (model) update(model)
          },
        })
        return registration("model")
      },
    },
    agent: {
      transform: async (callback: (editor: any) => void) => {
        callback({
          get: (id: string) => agents.get(id),
          update: (id: string, update: (agent: any) => void) => {
            const agent = agents.get(id) ?? { id, name: id, mode: "primary", permissions: [], request: { settings: {}, headers: {}, body: {} } }
            agents.set(id, agent)
            update(agent)
          },
          remove: (id: string) => agents.delete(id),
        })
        return registration("agent")
      },
    },
    mcp: {
      transform: async (callback: (editor: any) => void) => {
        callback({ set: (name: string, config: any) => mcp.set(name, config) })
        return registration("mcp")
      },
    },
    reference: {
      transform: async (callback: (editor: any) => void) => {
        callback({ add: (name: string, source: any) => references.set(name, source) })
        return registration("reference")
      },
    },
    websearch: {
      transform: async (callback: (editor: any) => void) => {
        callback({ default: { set: (selection: string | false) => { websearchDefault = selection } } })
        return registration("websearch")
      },
      providers: async () => ({ data: [{ id: "exa" }] }),
    },
    session: {
      hook: async (name: string, callback: (event: any) => any) => {
        ;(hooks[name] ??= []).push(callback)
        return registration(`hook:${name}`)
      },
      prompt: async (input: any) => prompts.push(input),
      create: async () => ({ id: "child" }),
      switchAgent: async () => {},
      switchModel: async () => {},
    },
  }
  return { ctx, skills, commands, providers, models, agents, mcp, references, hooks, disposed, prompts, getWebsearchDefault: () => websearchDefault }
}

async function disableAllExcept(configDir: string, enabled: Record<string, unknown>) {
  const modules = ["claude-mcp", "skill-override", "newapi-provider", "system-prompt-templates", "skills", "opencode-local"]
  const config: Record<string, unknown> = {}
  for (const name of modules) config[name] = { enable: false }
  for (const [name, value] of Object.entries(enabled)) config[name] = value
  await writeFile(join(configDir, "agent-plugins.json"), JSON.stringify(config))
}

test("dist exposes the unified plugin and honors skills.inject", async () => {
  const { configDir, project } = await makeEnv()
  await disableAllExcept(configDir, {
    skills: { enable: true, inject: { "docs-review": false } },
  })
  const harness = makeContext(project)
  assert.equal(plugin.id, "45degree.opencode-plugins")
  assert.equal(typeof plugin.setup, "function")
  const cleanup = await plugin.setup(harness.ctx as any)
  try {
    assert.deepEqual([...harness.skills.keys()].sort(), ["code-construction", "docs-research", "docs-write"])
    assert.deepEqual([...harness.commands.keys()].sort(), [
      "tech-docs:code-construction",
      "tech-docs:docs-research",
      "tech-docs:docs-write",
    ])
  } finally {
    await cleanup?.()
  }
})

test("opencode-local applies every supported field and injects AGENTS.local.md", async () => {
  const { configDir, project } = await makeEnv()
  const extraSkills = join(project, "extra-skills")
  await mkdir(join(extraSkills, "local-skill"), { recursive: true })
  await writeFile(
    join(extraSkills, "local-skill", "SKILL.md"),
    "---\nname: Local Skill\ndescription: From local config\n---\n\nBody",
  )
  await writeFile(join(project, "AGENTS.local.md"), "Local project rule.")
  await writeFile(
    join(configDir, "opencode.local.json"),
    JSON.stringify({
      providers: {
        localp: {
          name: "Local P",
          package: "aisdk:@ai-sdk/openai-compatible",
          settings: { baseURL: "http://127.0.0.1:9999/v1", apiKey: "x" },
          models: { m1: { name: "M1", limit: { context: 1000, output: 100 } } },
        },
      },
      models: { "magpie/m1": { name: "renamed" } },
      agents: { reviewer: { model: "localp/m1", mode: "subagent", description: "Reviews" } },
      mcp: { servers: { remote: { type: "remote", url: "https://mcp.example" } } },
      commands: { hello: { template: "Hello $ARGUMENTS", description: "Greet" } },
      skills: [extraSkills],
      references: { docs: "docs" },
      websearch: { provider: "exa" },
    }),
  )
  await disableAllExcept(configDir, { "opencode-local": { enable: true } })
  const harness = makeContext(project)
  const cleanup = await plugin.setup(harness.ctx as any)
  try {
    assert.equal(harness.providers.get("localp").info.package, "@opencode/ai/providers/openai-compatible")
    assert.equal(harness.providers.get("localp").models[0].id, "m1")
    assert.equal(harness.models.get("magpie/m1").name, "renamed")
    assert.equal(harness.agents.get("reviewer").model.providerID, "localp")
    assert.equal(harness.mcp.get("remote").type, "remote")
    assert.equal(harness.commands.get("hello").description, "Greet")
    assert.ok(harness.skills.has("local-skill"))
    assert.deepEqual(harness.references.get("docs"), { type: "local", path: join(project, "docs") })
    assert.equal(harness.getWebsearchDefault(), "exa")
    assert.equal(harness.hooks.context?.length, 1)

    const agentsBlock = "Instructions from: AGENTS.md\n\nProject rules."
    const event = {
      system: [
        {
          type: "text",
          text: agentsBlock,
          metadata: { experimental: { instructions: [{ key: "core/instructions", text: agentsBlock }] } },
        },
      ],
    }
    await harness.hooks.context![0]!(event)
    assert.ok(event.system[0]!.text.includes(`Instructions from: ${join(project, "AGENTS.local.md")}`))
    assert.ok(event.system[0]!.text.includes("Local project rule."))
  } finally {
    await cleanup?.()
  }
})

test("hot-reloads agent-plugins.json when enable switches change", async () => {
  const { configDir, project } = await makeEnv()
  await disableAllExcept(configDir, { skills: { enable: false } })
  const harness = makeContext(project)
  const cleanup = await plugin.setup(harness.ctx as any)
  try {
    assert.equal(harness.skills.size, 0)
    await writeFile(
      join(configDir, "agent-plugins.json"),
      JSON.stringify({
        "claude-mcp": { enable: false },
        "skill-override": { enable: false },
        "newapi-provider": { enable: false },
        "system-prompt-templates": { enable: false },
        skills: { enable: true, inject: { "docs-write": false } },
        "opencode-local": { enable: false },
      }),
    )
    const deadline = Date.now() + 3000
    while (harness.skills.size === 0 && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 100))
    }
    assert.ok(harness.skills.has("docs-research"))
    assert.equal(harness.skills.has("docs-write"), false)
  } finally {
    await cleanup?.()
  }
})
