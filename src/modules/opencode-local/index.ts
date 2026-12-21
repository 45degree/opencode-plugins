import { Skill } from "@opencode/plugin"
import { startPolling } from "../../shared/poller.js"
import { globalConfigDirectory } from "../../shared/paths.js"
import { isRecord } from "../../shared/util.js"
import { applyAgents } from "./agents.js"
import { registerCommands } from "./commands.js"
import { loadOpencodeLocalConfig } from "./config.js"
import { injectLocalInstructions, LocalInstructionLoader } from "./instructions.js"
import { applyMcpServers } from "./mcp.js"
import { applyModelOverrides, applyProviders } from "./providers.js"
import { applyReferences } from "./references.js"
import { collectLocalSkills, type LocalSkill } from "./skills.js"
import { resolveWebsearchSelection } from "./websearch.js"

interface Registration {
  dispose?: () => Promise<void> | void
}

interface LocalContext {
  readonly location: {
    readonly directory: string
    readonly project?: { readonly canonical?: string }
  }
  readonly provider: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly model: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly agent: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly mcp: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly command: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly skill: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly reference: { transform(callback: (editor: any) => void): Promise<Registration | void> }
  readonly websearch: {
    transform(callback: (editor: any) => void): Promise<Registration | void>
    providers(): Promise<{ data?: unknown[] }>
  }
  readonly session: {
    hook(name: string, callback: (event: any) => Promise<void> | void): Promise<Registration | void>
    create(input: any): Promise<{ id: string }>
    prompt(input: any): Promise<unknown>
    switchAgent(input: any): Promise<void>
    switchModel(input: any): Promise<void>
  }
}

const KNOWN_FIELDS = new Set([
  "$schema",
  "providers",
  "models",
  "agents",
  "mcp",
  "commands",
  "skills",
  "references",
  "websearch",
])

export async function setupOpencodeLocal(
  ctx: LocalContext,
  _config: { enable: boolean },
): Promise<() => Promise<void>> {
  const directory = ctx.location.directory
  const projectRoot = ctx.location.project?.canonical
  const globalDir = globalConfigDirectory()
  let registrations: Array<Registration | void> = []
  let lastSignature: string | undefined
  let lastWarnings = ""
  const warned = new Set<string>()

  const warn = (message: string): void => {
    if (warned.has(message)) return
    warned.add(message)
    console.warn(`[opencode-local] ${message}`)
  }

  const handleWarnings = (warnings: readonly string[]): void => {
    const key = JSON.stringify(warnings)
    if (key === lastWarnings) return
    lastWarnings = key
    for (const warning of warnings) console.warn(warning)
  }

  const disposeRegistrations = async (): Promise<void> => {
    const previous = registrations
    registrations = []
    for (const registration of previous.reverse()) {
      await registration?.dispose?.()
    }
  }

  const addRegistration = (registration: Registration | void): void => {
    registrations.push(registration)
  }

  const register = async (config: Record<string, unknown>): Promise<void> => {
    for (const key of Object.keys(config)) {
      if (!KNOWN_FIELDS.has(key)) warn(`unknown field "${key}" ignored`)
    }

    if (config.providers !== undefined) {
      if (!isRecord(config.providers)) {
        warn("providers must be an object; ignored")
      } else {
        const providers = config.providers
        addRegistration(
          await ctx.provider.transform((editor) => {
            applyProviders(editor, providers, warn)
          }),
        )
      }
    }

    if (config.models !== undefined) {
      if (!isRecord(config.models)) {
        warn("models must be an object keyed by providerID/modelID; ignored")
      } else {
        const models = config.models
        addRegistration(
          await ctx.model.transform((editor) => {
            applyModelOverrides(editor, models, warn)
          }),
        )
      }
    }

    if (config.agents !== undefined) {
      if (!isRecord(config.agents)) {
        warn("agents must be an object; ignored")
      } else {
        const agents = config.agents
        addRegistration(
          await ctx.agent.transform((editor) => {
            applyAgents(editor, agents, warn)
          }),
        )
      }
    }

    if (config.mcp !== undefined) {
      if (!isRecord(config.mcp)) {
        warn("mcp must be an object; ignored")
      } else if (config.mcp.servers !== undefined) {
        if (!isRecord(config.mcp.servers)) {
          warn("mcp.servers must be an object; ignored")
        } else {
          const servers = config.mcp.servers
          addRegistration(
            await ctx.mcp.transform((editor) => {
              applyMcpServers(editor, servers, warn)
            }),
          )
        }
      }
    }

    if (config.commands !== undefined) {
      if (!isRecord(config.commands)) {
        warn("commands must be an object; ignored")
      } else {
        const commands = config.commands
        addRegistration(
          await ctx.command.transform((editor) => {
            registerCommands(editor, commands, ctx, { directory, warn })
          }),
        )
      }
    }

    if (config.skills !== undefined) {
      let localSkills: LocalSkill[] = []
      try {
        localSkills = await collectLocalSkills(config.skills, directory, warn)
      } catch {
        warn("skills could not be loaded; ignored")
      }
      if (localSkills.length > 0) {
        addRegistration(
          await ctx.skill.transform((editor) => {
            for (const skill of localSkills) {
              editor.add({
                id: Skill.ID.make(skill.id),
                name: Skill.Name.make(skill.name),
                ...(skill.description !== undefined ? { description: skill.description } : {}),
                autoinvoke: skill.autoinvoke,
                path: Skill.Info.fields.path.make(skill.path),
                content: skill.content,
              })
            }
          }),
        )
      }
    }

    if (config.references !== undefined) {
      if (!isRecord(config.references)) {
        warn("references must be an object; ignored")
      } else {
        const references = config.references
        addRegistration(
          await ctx.reference.transform((editor) => {
            applyReferences(editor, references, directory, warn)
          }),
        )
      }
    }

    if (config.websearch !== undefined) {
      const selection = await resolveWebsearchSelection(ctx, config.websearch, warn)
      if (selection !== undefined) {
        addRegistration(
          await ctx.websearch.transform((editor) => {
            editor.default.set(selection)
          }),
        )
      }
    }
  }

  const apply = async (loaded: Awaited<ReturnType<typeof loadOpencodeLocalConfig>>): Promise<void> => {
    handleWarnings(loaded.warnings)
    await disposeRegistrations()
    try {
      await register(loaded.config)
    } catch (error) {
      console.warn(`[opencode-local] could not apply configuration: ${error instanceof Error ? error.message : String(error)}`)
    } finally {
      lastSignature = loaded.signature
    }
  }

  const initial = await loadOpencodeLocalConfig(directory, globalDir)
  await apply(initial)

  const loader = new LocalInstructionLoader(directory, projectRoot, globalDir)
  const hookRegistration = await ctx.session.hook("context", (event) => {
    injectLocalInstructions(event, loader.loadSync())
  })

  const poller = startPolling(
    500,
    async () => {
      const loaded = await loadOpencodeLocalConfig(directory, globalDir)
      if (loaded.signature === lastSignature) {
        handleWarnings(loaded.warnings)
        return
      }
      await apply(loaded)
    },
    "opencode-local",
  )

  return async () => {
    await poller.stop()
    await hookRegistration?.dispose?.()
    await disposeRegistrations()
  }
}
