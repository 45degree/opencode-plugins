import assert from "node:assert/strict"
import { test } from "node:test"
import { applyAgents, normalizePermissionRules } from "../../src/modules/opencode-local/agents.js"
import { expandCommandTemplate, registerCommands, splitCommandArguments } from "../../src/modules/opencode-local/commands.js"
import { convertMcpServer } from "../../src/modules/opencode-local/mcp.js"
import { applyModelOverrides, applyProviders, buildProviderInfo, mapPackage } from "../../src/modules/opencode-local/providers.js"
import { applyReferences } from "../../src/modules/opencode-local/references.js"
import { resolveWebsearchSelection } from "../../src/modules/opencode-local/websearch.js"

function warnings(): { warn: (message: string) => void; list: string[] } {
  const list: string[] = []
  return { warn: (message) => list.push(message), list }
}

test("maps provider packages from config form to runtime packages", () => {
  assert.equal(mapPackage("aisdk:@ai-sdk/openai-compatible", "x"), "@opencode/ai/providers/openai-compatible")
  assert.equal(mapPackage("@ai-sdk/anthropic", "x"), "@opencode/ai/providers/anthropic")
  assert.equal(mapPackage("@opencode/ai/providers/openai-compatible/responses", "x"), "@opencode/ai/providers/openai-compatible/responses")
  assert.equal(mapPackage("@acme/provider", "x"), "@acme/provider")
  assert.equal(mapPackage(undefined, "fallback"), "fallback")
})

test("registers new providers with models and updates existing providers without dropping models", () => {
  const registered = new Map<string, any>()
  const editor = {
    get: (id: string) => registered.get(id),
    add: (input: any) => registered.set(input.info.id, input),
  }
  const { warn, list } = warnings()
  applyProviders(
    editor,
    {
      magpie: {
        name: "magpie",
        package: "aisdk:@ai-sdk/openai-compatible",
        compatibility: { supportsPromptCacheKey: true },
        settings: { apiKey: "magpie", baseURL: "http://127.0.0.1:3425/v1" },
        models: { m1: { name: "Model 1", limit: { context: 1000, output: 100 } } },
      },
    },
    warn,
  )
  const magpie = registered.get("magpie")
  assert.equal(magpie.info.name, "magpie")
  assert.equal(magpie.info.activation, "enabled")
  assert.equal(magpie.info.package, "@opencode/ai/providers/openai-compatible")
  assert.deepEqual(magpie.info.compatibility, { supportsPromptCacheKey: true })
  assert.equal(magpie.models.length, 1)
  assert.equal(magpie.models[0].id, "m1")
  assert.equal(magpie.models[0].name, "Model 1")
  assert.deepEqual(magpie.models[0].limit, { context: 1000, output: 100 })

  const existingModels = new Map([["m1", { id: "m1", name: "old" }], ["m2", { id: "m2", name: "keep" }]])
  registered.set("magpie", { info: magpie.info, models: existingModels })
  applyProviders(editor, { magpie: { settings: { baseURL: "http://new/v1" }, models: { m1: { name: "new" } } } }, warn)
  const updated = registered.get("magpie")
  assert.equal(updated.info.settings.baseURL, "http://new/v1")
  assert.equal(updated.models.length, 2)
  assert.equal(updated.models.find((m: any) => m.id === "m1").name, "new")
  assert.ok(updated.models.find((m: any) => m.id === "m2"))
  assert.deepEqual(list, [])
})

test("top-level models override existing models and ignore unknown models", () => {
  const models = new Map<string, any>([["p/m", { id: "m", providerID: "p", name: "old", limit: { context: 1, output: 1 } }]])
  const editor = {
    get: (providerID: string, modelID: string) => models.get(`${providerID}/${modelID}`),
    update: (providerID: string, modelID: string, update: (model: any) => void) => {
      const model = models.get(`${providerID}/${modelID}`)
      if (model) update(model)
    },
  }
  const { warn, list } = warnings()
  applyModelOverrides(
    editor,
    {
      "p/m": { name: "new", limit: { context: 100 }, capabilities: { tools: true }, disabled: true },
      "p/missing": { name: "x" },
      bad: { name: "x" },
    },
    warn,
  )
  assert.equal(models.get("p/m").name, "new")
  assert.equal(models.get("p/m").limit.context, 100)
  assert.equal(models.get("p/m").limit.output, 1)
  assert.equal(models.get("p/m").enabled, false)
  assert.equal(list.length, 2)
})

test("agents map model, prompt, permissions, request and disable", () => {
  const agents = new Map<string, any>()
  const editor = {
    get: (id: string) => agents.get(id),
    update: (id: string, update: (agent: any) => void) => {
      const agent = agents.get(id) ?? { id, name: id, mode: "primary", permissions: [], request: { settings: {}, headers: {}, body: {} } }
      agents.set(id, agent)
      update(agent)
    },
    remove: (id: string) => agents.delete(id),
  }
  const { warn, list } = warnings()
  applyAgents(
    editor,
    {
      reviewer: {
        model: "anthropic/claude-sonnet#high",
        description: "Reviews changes",
        mode: "subagent",
        system: "Review only.",
        hidden: true,
        color: "#ff0000",
        steps: 4,
        request: { headers: { "x-agent": "reviewer" }, body: { temperature: 0.1 } },
        permissions: [{ action: "edit", resource: "*", effect: "deny" }],
        tools: { shell: false },
        temperature: 0.2,
        top_p: 0.9,
      },
      plan: { disabled: true },
    },
    warn,
  )
  const reviewer = agents.get("reviewer")
  assert.deepEqual(reviewer.model, { providerID: "anthropic", id: "claude-sonnet", variant: "high" })
  assert.equal(reviewer.description, "Reviews changes")
  assert.equal(reviewer.mode, "subagent")
  assert.equal(reviewer.system, "Review only.")
  assert.equal(reviewer.hidden, true)
  assert.equal(reviewer.color, "#ff0000")
  assert.equal(reviewer.steps, 4)
  assert.deepEqual(reviewer.request.headers, { "x-agent": "reviewer" })
  assert.equal(reviewer.request.body.temperature, 0.1)
  assert.equal(reviewer.request.settings.temperature, 0.2)
  assert.equal(reviewer.request.settings.topP, 0.9)
  assert.deepEqual(reviewer.permissions, [
    { action: "edit", resource: "*", effect: "deny" },
    { action: "shell", resource: "*", effect: "deny" },
  ])
  assert.equal(agents.has("plan"), false)
  assert.deepEqual(normalizePermissionRules({ edit: "allow", bash: { "git *": "ask" } }), [
    { action: "edit", resource: "*", effect: "allow" },
    { action: "bash", resource: "git *", effect: "ask" },
  ])
  assert.deepEqual(list, [])
})

test("mcp servers convert local/remote fields and oauth keys", () => {
  const { warn, list } = warnings()
  const local = convertMcpServer(
    "local",
    { type: "local", command: ["bunx", "server"], cwd: "/tmp", environment: { A: "1" }, enabled: false, timeout: 5000 },
    warn,
  )
  assert.deepEqual(local, {
    type: "local",
    command: ["bunx", "server"],
    cwd: "/tmp",
    environment: { A: "1" },
    disabled: true,
    timeout: { startup: 5000, catalog: 5000, execution: 5000 },
  })
  const remote = convertMcpServer(
    "remote",
    { type: "remote", url: "https://mcp.example", headers: { Authorization: "Bearer x" }, oauth: { clientId: "a", callbackPort: 8080 } },
    warn,
  )
  assert.deepEqual(remote, {
    type: "remote",
    url: "https://mcp.example",
    headers: { Authorization: "Bearer x" },
    oauth: { client_id: "a", callback_port: 8080 },
  })
  assert.equal(convertMcpServer("bad", { type: "stdio" }, warn), undefined)
  assert.equal(list.length, 1)
})

test("references accept shorthand, local and git sources", () => {
  const added = new Map<string, unknown>()
  const editor = { add: (name: string, source: unknown) => added.set(name, source) }
  const { warn, list } = warnings()
  applyReferences(
    editor,
    {
      docs: "docs",
      notes: { path: "/abs/notes", description: "notes", hidden: true },
      repo: { repository: "https://github.com/a/b.git", branch: "main" },
    },
    "/work/project",
    warn,
  )
  assert.deepEqual(added.get("docs"), { type: "local", path: "/work/project/docs" })
  assert.deepEqual(added.get("notes"), { type: "local", path: "/abs/notes", description: "notes", hidden: true })
  assert.deepEqual(added.get("repo"), { type: "git", repository: "https://github.com/a/b.git", branch: "main" })
  assert.deepEqual(list, [])
})

test("websearch selection supports false, explicit provider and random", async () => {
  const { warn, list } = warnings()
  assert.equal(await resolveWebsearchSelection({}, undefined, warn), undefined)
  assert.equal(await resolveWebsearchSelection({}, false, warn), false)
  assert.equal(await resolveWebsearchSelection({}, { provider: "exa" }, warn), "exa")
  const random = await resolveWebsearchSelection(
    { websearch: { providers: async () => ({ data: [{ id: "only" }] }) } },
    { provider: "random" },
    warn,
  )
  assert.equal(random, "only")
  assert.equal(
    await resolveWebsearchSelection({ websearch: { providers: async () => ({ data: [] }) } }, { provider: "random" }, warn),
    undefined,
  )
  assert.equal(list.length, 1)
})

test("command arguments expand placeholders, fallback and shell blocks", async () => {
  assert.deepEqual(splitCommandArguments('api "stable branch" \'x y\''), ["api", "stable branch", "x y"])
  const runShell = async (command: string) => `[${command}]`
  assert.equal(await expandCommandTemplate("Review $ARGUMENTS for bugs.", "src/a.ts", "/work"), "Review src/a.ts for bugs.")
  assert.equal(
    await expandCommandTemplate("Compare $1 with $2.", "api stable branch", "/work"),
    "Compare api with stable branch.",
  )
  assert.equal(await expandCommandTemplate("Check $1 and $2.", "only", "/work"), "Check only and .")
  assert.equal(await expandCommandTemplate("Explain this code clearly.", "src/a.ts", "/work"), "Explain this code clearly.\n\nsrc/a.ts")
  assert.equal(
    await expandCommandTemplate("Diff:\n!`git diff $1`", "main", "/work", runShell),
    "Diff:\n[git diff main]",
  )
})

test("commands register execute switching agent/model and prompting", async () => {
  const registered = new Map<string, any>()
  const calls: string[] = []
  const ctx = {
    session: {
      switchAgent: async (input: any) => calls.push(`agent:${input.agent}`),
      switchModel: async (input: any) => calls.push(`model:${input.model.providerID}/${input.model.id}#${input.model.variant}`),
      prompt: async (input: any) => calls.push(`prompt:${input.text}`),
      create: async () => ({ id: "child" }),
    },
  }
  const { warn, list } = warnings()
  registerCommands(
    { add: (command: any) => registered.set(command.name, command) },
    {
      review: { template: "Review $ARGUMENTS", description: "Review", agent: "plan", model: "p/m#high" },
      background: { template: "Audit", subagent: true, agent: "general" },
    },
    ctx,
    { directory: "/work", warn },
  )
  await registered.get("review").execute({ sessionID: "s1", prompt: { text: "src/a.ts", files: [] }, delivery: "queue" })
  assert.deepEqual(calls, ["agent:plan", "model:p/m#high", "prompt:Review src/a.ts"])
  calls.length = 0
  await registered.get("background").execute({ sessionID: "s1", prompt: { text: "" }, delivery: "queue" })
  assert.deepEqual(calls, ["prompt:Audit"])
  assert.deepEqual(list, [])
})
