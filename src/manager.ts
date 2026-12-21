import {
  defaultConfig,
  MODULE_NAMES,
  readUnifiedConfigFile,
  unifiedConfigPath,
  type ModuleName,
  type UnifiedConfig,
} from "./config.js"
import { startPolling } from "./shared/poller.js"
import { setupClaudeMcp } from "./modules/claude-mcp.js"
import { setupNewapiProvider } from "./modules/newapi-provider/index.js"
import { setupOpencodeLocal } from "./modules/opencode-local/index.js"
import { setupSkillOverride } from "./modules/skill-override/entry.js"
import { setupSkills } from "./modules/skills.js"
import { setupSystemPromptTemplates } from "./modules/system-prompt-templates/entry.js"

interface ActiveModule {
  readonly signature: string
  cleanup?: () => Promise<void> | void
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

export async function startPlugin(ctx: any): Promise<() => Promise<void>> {
  const configPath = unifiedConfigPath()
  let config: UnifiedConfig = defaultConfig()
  let raw: string | null | undefined
  let lastWarnings = ""
  const active = new Map<ModuleName, ActiveModule>()

  const logWarnings = (warnings: readonly string[]): void => {
    const key = JSON.stringify(warnings)
    if (key === lastWarnings) return
    lastWarnings = key
    for (const warning of warnings) console.warn(`[agent-plugins] ${warning}`)
  }

  const cleanupModule = async (name: ModuleName): Promise<void> => {
    const module = active.get(name)
    if (module === undefined) return
    active.delete(name)
    try {
      await module.cleanup?.()
    } catch (error) {
      console.warn(`[agent-plugins] ${name}: cleanup failed: ${errorMessage(error)}`)
    }
  }

  const setupModule = async (name: ModuleName, section: UnifiedConfig[ModuleName]): Promise<void> => {
    const signature = JSON.stringify(section)
    const current = active.get(name)
    if (current?.signature === signature) return
    await cleanupModule(name)
    const entry: ActiveModule = { signature }
    active.set(name, entry)
    try {
      let cleanup: (() => Promise<void> | void) | undefined
      switch (name) {
        case "claude-mcp": {
          const options = section as UnifiedConfig["claude-mcp"]
          cleanup = await setupClaudeMcp(ctx, options)
          break
        }
        case "skill-override":
          cleanup = await setupSkillOverride(ctx)
          break
        case "newapi-provider": {
          const options = section as UnifiedConfig["newapi-provider"]
          cleanup = await setupNewapiProvider(ctx, options.options)
          break
        }
        case "system-prompt-templates":
          cleanup = await setupSystemPromptTemplates(ctx)
          break
        case "skills": {
          const options = section as UnifiedConfig["skills"]
          cleanup = await setupSkills(ctx, options)
          break
        }
        case "opencode-local": {
          const options = section as UnifiedConfig["opencode-local"]
          cleanup = await setupOpencodeLocal(ctx, options)
          break
        }
      }
      entry.cleanup = cleanup
    } catch (error) {
      console.warn(`[agent-plugins] ${name}: ${errorMessage(error)}`)
    }
  }

  const reconcile = async (next: UnifiedConfig): Promise<void> => {
    for (const name of MODULE_NAMES) {
      const section = next[name]
      if (!section.enable) {
        await cleanupModule(name)
        continue
      }
      await setupModule(name, section)
    }
  }

  const first = await readUnifiedConfigFile(configPath, config)
  raw = first.raw
  config = first.config
  logWarnings(first.warnings)
  await reconcile(config)

  const poller = startPolling(
    500,
    async () => {
      const next = await readUnifiedConfigFile(configPath, config)
      if (next.raw === raw) return
      raw = next.raw
      logWarnings(next.warnings)
      if (!next.valid) return
      config = next.config
      await reconcile(config)
    },
    "agent-plugins",
  )

  return async () => {
    await poller.stop()
    for (const name of [...MODULE_NAMES].reverse()) {
      await cleanupModule(name)
    }
  }
}
