import { isRecord, isStringRecord } from "../../shared/util.js"

function normalizeTimeout(value: unknown): unknown {
  if (typeof value === "number" && Number.isFinite(value)) {
    return { startup: value, catalog: value, execution: value }
  }
  return value
}

function normalizeOAuth(value: unknown): unknown {
  if (value === false || value === undefined) return value
  if (!isRecord(value)) return value
  const oauth: Record<string, unknown> = {}
  if (typeof value.clientId === "string") oauth.client_id = value.clientId
  if (typeof value.clientSecret === "string") oauth.client_secret = value.clientSecret
  if (typeof value.scope === "string") oauth.scope = value.scope
  if (typeof value.callbackPort === "number") oauth.callback_port = value.callbackPort
  if (typeof value.redirectUri === "string") oauth.redirect_uri = value.redirectUri
  for (const key of ["client_id", "client_secret", "scope", "callback_port", "redirect_uri", "auth_server_metadata_url"]) {
    if (value[key] !== undefined) oauth[key] = value[key]
  }
  return oauth
}

export function convertMcpServer(
  name: string,
  raw: unknown,
  warn: (message: string) => void,
): Record<string, unknown> | undefined {
  const label = `mcp.servers.${name}`
  if (!isRecord(raw)) {
    warn(`${label} must be an object; ignored`)
    return undefined
  }
  const type = raw.type
  if (type === "local") {
    if (!Array.isArray(raw.command) || raw.command.some((item) => typeof item !== "string") || raw.command.length === 0) {
      warn(`${label}.command must be a non-empty string array; ignored`)
      return undefined
    }
    const server: Record<string, unknown> = {
      type: "local",
      command: [...raw.command],
    }
    if (typeof raw.cwd === "string") server.cwd = raw.cwd
    if (isStringRecord(raw.environment)) server.environment = { ...raw.environment }
    else if (raw.environment !== undefined) warn(`${label}.environment must be a string map; ignored`)
    if (raw.enabled === false) server.disabled = true
    if (raw.timeout !== undefined) server.timeout = normalizeTimeout(raw.timeout)
    return server
  }
  if (type === "remote") {
    if (typeof raw.url !== "string" || raw.url === "") {
      warn(`${label}.url must be a string; ignored`)
      return undefined
    }
    const server: Record<string, unknown> = { type: "remote", url: raw.url }
    if (isStringRecord(raw.headers)) server.headers = { ...raw.headers }
    else if (raw.headers !== undefined) warn(`${label}.headers must be a string map; ignored`)
    if (raw.oauth !== undefined) server.oauth = normalizeOAuth(raw.oauth)
    if (raw.enabled === false) server.disabled = true
    if (raw.timeout !== undefined) server.timeout = normalizeTimeout(raw.timeout)
    return server
  }
  warn(`${label}.type must be "local" or "remote"; ignored`)
  return undefined
}

export function applyMcpServers(
  editor: any,
  servers: Record<string, unknown>,
  warn: (message: string) => void,
): void {
  for (const [name, raw] of Object.entries(servers)) {
    const server = convertMcpServer(name, raw, warn)
    if (server !== undefined) editor.set(name, server)
  }
}
