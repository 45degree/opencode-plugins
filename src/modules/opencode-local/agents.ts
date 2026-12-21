import { deepMerge, isRecord, isStringRecord } from "../../shared/util.js"

export interface PermissionRule {
  action: string
  resource: string
  effect: "allow" | "ask" | "deny"
}

function parseModel(
  value: unknown,
  variant: unknown,
  warn: (message: string) => void,
  label: string,
): { providerID: string; id: string; variant?: string } | undefined {
  if (typeof value === "string") {
    let rest = value.trim()
    let parsedVariant: string | undefined
    const hash = rest.lastIndexOf("#")
    if (hash > 0) {
      parsedVariant = rest.slice(hash + 1)
      rest = rest.slice(0, hash)
    }
    const slash = rest.indexOf("/")
    if (slash <= 0 || slash === rest.length - 1) {
      warn(`${label}.model must use "provider/model[#variant]"; ignored`)
      return undefined
    }
    const result: { providerID: string; id: string; variant?: string } = {
      providerID: rest.slice(0, slash),
      id: rest.slice(slash + 1),
    }
    const selectedVariant = typeof variant === "string" ? variant : parsedVariant
    if (selectedVariant !== undefined && selectedVariant !== "") result.variant = selectedVariant
    return result
  }
  if (isRecord(value)) {
    const providerID = value.providerID
    const id = value.model ?? value.id ?? value.modelID
    if (typeof providerID !== "string" || typeof id !== "string" || providerID === "" || id === "") {
      warn(`${label}.model object requires providerID and model; ignored`)
      return undefined
    }
    const selectedVariant = typeof variant === "string" ? variant : typeof value.variant === "string" ? value.variant : undefined
    return {
      providerID,
      id,
      ...(selectedVariant !== undefined && selectedVariant !== "" ? { variant: selectedVariant } : {}),
    }
  }
  warn(`${label}.model must be a string or object; ignored`)
  return undefined
}

function normalizeEffect(value: unknown): "allow" | "ask" | "deny" | undefined {
  return value === "allow" || value === "ask" || value === "deny" ? value : undefined
}

export function normalizePermissionRules(value: unknown): PermissionRule[] {
  const rules: PermissionRule[] = []
  if (Array.isArray(value)) {
    for (const item of value) {
      if (!isRecord(item)) continue
      const effect = normalizeEffect(item.effect)
      if (typeof item.action !== "string" || typeof item.resource !== "string" || effect === undefined) continue
      rules.push({ action: item.action, resource: item.resource, effect })
    }
    return rules
  }
  if (isRecord(value)) {
    for (const [action, entry] of Object.entries(value)) {
      const effect = normalizeEffect(entry)
      if (effect !== undefined) {
        rules.push({ action, resource: "*", effect })
        continue
      }
      if (isRecord(entry)) {
        for (const [resource, nested] of Object.entries(entry)) {
          const nestedEffect = normalizeEffect(nested)
          if (nestedEffect !== undefined) rules.push({ action, resource, effect: nestedEffect })
        }
      }
    }
  }
  return rules
}

export function applyAgents(
  editor: any,
  agents: Record<string, unknown>,
  warn: (message: string) => void,
): void {
  for (const [id, raw] of Object.entries(agents)) {
    const label = `agents.${id}`
    if (!isRecord(raw)) {
      warn(`${label} must be an object; ignored`)
      continue
    }
    if (raw.disable === true || raw.disabled === true) {
      if (editor.get(id) !== undefined) editor.remove(id)
      continue
    }
    const model = raw.model === undefined ? undefined : parseModel(raw.model, raw.variant, warn, label)
    editor.update(id, (agent: any) => {
      if (model !== undefined) agent.model = model
      else if (typeof raw.variant === "string" && raw.variant !== "") {
        if (agent.model !== undefined) agent.model.variant = raw.variant
      }
      if (typeof raw.system === "string") agent.system = raw.system
      else if (typeof raw.prompt === "string") agent.system = raw.prompt
      if (typeof raw.description === "string") agent.description = raw.description
      if (typeof raw.mode === "string" && ["primary", "subagent", "all"].includes(raw.mode)) agent.mode = raw.mode
      if (typeof raw.hidden === "boolean") agent.hidden = raw.hidden
      if (typeof raw.color === "string") agent.color = raw.color
      const steps = raw.steps ?? raw.maxSteps
      if (typeof steps === "number" && Number.isFinite(steps)) agent.steps = steps

      const request = isRecord(agent.request) ? agent.request : { settings: {}, headers: {}, body: {} }
      if (!isRecord(agent.request)) agent.request = request
      if (!isRecord(request.settings)) request.settings = {}
      if (!isRecord(request.headers)) request.headers = {}
      if (!isRecord(request.body)) request.body = {}
      if (isRecord(raw.request)) {
        if (isRecord(raw.request.settings)) request.settings = deepMerge(request.settings, raw.request.settings)
        if (isStringRecord(raw.request.headers)) request.headers = { ...request.headers, ...raw.request.headers }
        if (isRecord(raw.request.body)) request.body = deepMerge(request.body, raw.request.body)
      }
      if (typeof raw.temperature === "number") request.settings.temperature = raw.temperature
      if (typeof raw.top_p === "number") request.settings.topP = raw.top_p
      if (isRecord(raw.options)) request.settings = deepMerge(request.settings, raw.options)

      const permissionRules = [
        ...normalizePermissionRules(raw.permissions),
        ...normalizePermissionRules(raw.permission),
      ]
      if (isRecord(raw.tools)) {
        for (const [tool, enabled] of Object.entries(raw.tools)) {
          if (typeof enabled !== "boolean") continue
          permissionRules.push({ action: tool, resource: "*", effect: enabled ? "allow" : "deny" })
        }
      }
      if (permissionRules.length > 0) {
        agent.permissions = [...(Array.isArray(agent.permissions) ? agent.permissions : []), ...permissionRules]
      }
    })
  }
}
