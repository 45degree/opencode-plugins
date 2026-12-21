export function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
}

export function isStringRecord(value: unknown): value is Record<string, string> {
  return isRecord(value) && Object.values(value).every((item) => typeof item === "string")
}

export function cloneJson<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export function deepMerge(base: unknown, overlay: unknown): unknown {
  if (!isRecord(base) || !isRecord(overlay)) return cloneJson(overlay)
  const result: Record<string, unknown> = cloneJson(base)
  for (const [key, value] of Object.entries(overlay)) {
    if (value === undefined) continue
    if (isRecord(value) && isRecord(result[key])) {
      result[key] = deepMerge(result[key], value)
    } else {
      result[key] = cloneJson(value)
    }
  }
  return result
}
