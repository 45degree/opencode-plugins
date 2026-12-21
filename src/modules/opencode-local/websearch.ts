import { isRecord } from "../../shared/util.js"

export async function resolveWebsearchSelection(
  ctx: any,
  raw: unknown,
  warn: (message: string) => void,
): Promise<string | false | undefined> {
  if (raw === undefined) return undefined
  if (raw === false) return false
  if (!isRecord(raw) || typeof raw.provider !== "string" || raw.provider === "") {
    warn('websearch must be false or { provider: "providerID" | "random" }; ignored')
    return undefined
  }
  const provider = raw.provider
  if (provider !== "random") return provider
  try {
    const result = await ctx.websearch.providers()
    const providers = Array.isArray(result?.data) ? result.data : []
    const ids = providers
      .map((item: any) => (typeof item?.id === "string" ? item.id : undefined))
      .filter((id: unknown): id is string => typeof id === "string" && id !== "")
    if (ids.length === 0) {
      warn("websearch.provider is random but no search providers are available; keeping host default")
      return undefined
    }
    return ids[Math.floor(Math.random() * ids.length)]!
  } catch {
    warn("websearch.provider is random but providers could not be listed; keeping host default")
    return undefined
  }
}
