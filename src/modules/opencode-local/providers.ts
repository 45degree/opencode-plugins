import { Model, Provider } from "@opencode/plugin"
import { deepMerge, isRecord, isStringRecord } from "../../shared/util.js"

const PACKAGE_MAP: Record<string, string> = {
  "@ai-sdk/openai": "@opencode/ai/providers/openai",
  "@ai-sdk/openai-compatible": "@opencode/ai/providers/openai-compatible",
  "@ai-sdk/anthropic": "@opencode/ai/providers/anthropic",
  "@ai-sdk/google": "@opencode/ai/providers/google",
  "@ai-sdk/google-vertex": "@opencode/ai/providers/google-vertex",
  "@ai-sdk/google-vertex/anthropic": "@opencode/ai/providers/google-vertex/messages",
  "@ai-sdk/amazon-bedrock": "@opencode/ai/providers/amazon-bedrock",
  "@ai-sdk/azure": "@opencode/ai/providers/azure",
  "@ai-sdk/mistral": "@opencode/ai/providers/mistral",
  "@ai-sdk/groq": "@opencode/ai/providers/groq",
  "@ai-sdk/xai": "@opencode/ai/providers/xai",
  "@ai-sdk/deepseek": "@opencode/ai/providers/deepseek",
  "@ai-sdk/deepinfra": "@opencode/ai/providers/deepinfra",
  "@ai-sdk/togetherai": "@opencode/ai/providers/togetherai",
  "@ai-sdk/cerebras": "@opencode/ai/providers/cerebras",
  "@ai-sdk/cohere": "@opencode/ai/providers/cohere",
  "@ai-sdk/gateway": "@opencode/ai/providers/vercel-ai-gateway",
  "@ai-sdk/fireworks": "@opencode/ai/providers/fireworks",
  "@ai-sdk/perplexity": "@opencode/ai/providers/perplexity",
  "@openrouter/ai-sdk-provider": "@opencode/ai/providers/openrouter",
  "ai-gateway-provider": "@opencode/ai/providers/cloudflare-ai-gateway",
  "venice-ai-sdk-provider": "@opencode/ai/providers/venice",
}

export function mapPackage(pkg: string | undefined, fallback: string): string {
  if (typeof pkg !== "string" || pkg.trim() === "") return fallback
  let value = pkg.trim()
  if (value.startsWith("@opencode-ai/ai/")) value = value.replace("@opencode-ai/", "@opencode/")
  if (
    value.startsWith("@opencode/ai/providers/") ||
    value.startsWith("@opencode/ai/protocols/") ||
    value.startsWith("file:") ||
    value.startsWith("/") ||
    value.startsWith(".")
  ) {
    return value
  }
  if (value.startsWith("aisdk:")) {
    const bare = value.slice("aisdk:".length)
    return PACKAGE_MAP[bare] ?? (bare.startsWith("@opencode/") ? bare : bare)
  }
  return PACKAGE_MAP[value] ?? value
}

function applyModelFields(info: any, raw: Record<string, unknown>): void {
  if (typeof raw.modelID === "string") info.modelID = raw.modelID
  if (typeof raw.name === "string") info.name = raw.name
  if (typeof raw.family === "string") info.family = raw.family
  if (typeof raw.type === "string") info.type = raw.type
  if (typeof raw.package === "string") info.package = mapPackage(raw.package, info.package ?? "")
  if (isRecord(raw.settings)) info.settings = deepMerge(info.settings ?? {}, raw.settings)
  if (isStringRecord(raw.headers)) info.headers = { ...(info.headers ?? {}), ...raw.headers }
  if (isRecord(raw.body)) info.body = deepMerge(info.body ?? {}, raw.body)
  if (isRecord(raw.compatibility)) info.compatibility = deepMerge(info.compatibility ?? {}, raw.compatibility)
  if (isRecord(raw.capabilities)) {
    const next = deepMerge(info.capabilities ?? {}, raw.capabilities) as Record<string, unknown>
    info.capabilities = next
  }
  if (Array.isArray(raw.variants)) info.variants = JSON.parse(JSON.stringify(raw.variants))
  if (Array.isArray(raw.cost)) info.cost = JSON.parse(JSON.stringify(raw.cost))
  else if (isRecord(raw.cost)) info.cost = [JSON.parse(JSON.stringify(raw.cost))]
  if (isRecord(raw.limit)) info.limit = { ...(info.limit ?? {}), ...raw.limit }
  if (typeof raw.releaseDate === "string") {
    const released = Date.parse(raw.releaseDate)
    if (!Number.isNaN(released)) info.time = { ...(info.time ?? {}), released }
  }
  if (raw.disabled === true) info.enabled = false
  if (raw.disabled === false) info.enabled = true
}

export function buildModelInfo(providerID: string, modelID: string, raw: Record<string, unknown>): any {
  const info = Model.Info.default(
    Provider.ID.make(providerID),
    Model.ID.make(modelID),
  ) as any
  applyModelFields(info, raw)
  return info
}

export function buildProviderInfo(
  id: string,
  raw: Record<string, unknown>,
  existing: any | undefined,
  warn: (message: string) => void,
): any {
  const info = existing
    ? JSON.parse(JSON.stringify(existing))
    : (Provider.Info.empty(Provider.ID.make(id)) as any)
  info.id = id
  if (typeof raw.name === "string") info.name = raw.name
  else if (info.name === undefined || info.name === "") info.name = id
  if (!existing) info.activation = "enabled"
  if (typeof raw.package === "string") {
    info.package = mapPackage(raw.package, info.package ?? "@opencode/ai/providers/openai-compatible")
  }
  if (typeof raw.canonical === "string") info.canonical = raw.canonical
  if (isRecord(raw.compatibility)) info.compatibility = deepMerge(info.compatibility ?? {}, raw.compatibility)
  if (isRecord(raw.settings)) info.settings = deepMerge(info.settings ?? {}, raw.settings)
  if (isStringRecord(raw.headers)) info.headers = { ...(info.headers ?? {}), ...raw.headers }
  if (isRecord(raw.body)) info.body = deepMerge(info.body ?? {}, raw.body)
  for (const unsupported of ["env", "identity", "discovery"]) {
    if (raw[unsupported] !== undefined) {
      warn(`providers.${id}.${unsupported} is not supported by opencode-local; ignored`)
    }
  }
  return info
}

export function applyProviders(
  editor: any,
  providers: Record<string, unknown>,
  warn: (message: string) => void,
): void {
  for (const [id, raw] of Object.entries(providers)) {
    if (!isRecord(raw)) {
      warn(`providers.${id} must be an object; ignored`)
      continue
    }
    const existing = editor.get(id)
    const info = buildProviderInfo(id, raw, existing?.provider, warn)
    const localModels: any[] = []
    if (raw.models !== undefined) {
      if (!isRecord(raw.models)) {
        warn(`providers.${id}.models must be an object; ignored`)
      } else {
        for (const [modelID, modelRaw] of Object.entries(raw.models)) {
          if (!isRecord(modelRaw)) {
            warn(`providers.${id}.models.${modelID} must be an object; ignored`)
            continue
          }
          localModels.push(buildModelInfo(id, modelID, modelRaw))
        }
      }
    }
    if (existing) {
      const merged = new Map<string, any>()
      const sourceModels = existing.models instanceof Map ? existing.models : new Map<string, any>()
      for (const [modelID, model] of sourceModels) merged.set(modelID, model)
      for (const model of localModels) merged.set(model.id, model)
      editor.add({
        info,
        models: [...merged.values()],
        ...(existing.sourceConnection !== undefined ? { sourceConnection: existing.sourceConnection } : {}),
      })
    } else {
      editor.add({ info, models: localModels })
    }
  }
}

export function applyModelOverrides(
  editor: any,
  models: Record<string, unknown>,
  warn: (message: string) => void,
): void {
  for (const [key, raw] of Object.entries(models)) {
    const slash = key.indexOf("/")
    if (slash <= 0 || slash === key.length - 1) {
      warn(`models.${key} must use the "providerID/modelID" form; ignored`)
      continue
    }
    if (!isRecord(raw)) {
      warn(`models.${key} must be an object; ignored`)
      continue
    }
    const providerID = key.slice(0, slash)
    const modelID = key.slice(slash + 1)
    if (editor.get(providerID, modelID) === undefined) {
      warn(`models.${key} does not match an available model; ignored`)
      continue
    }
    editor.update(providerID, modelID, (model: any) => {
      applyModelFields(model, raw)
    })
  }
}
