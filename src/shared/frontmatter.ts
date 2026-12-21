export interface ParsedSkillMarkdown {
  name?: string
  description?: string
  autoinvoke: boolean
  body: string
}

function stripQuotes(value: string): string {
  const trimmed = value.trim()
  if (
    (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
    (trimmed.startsWith("'") && trimmed.endsWith("'"))
  ) {
    return trimmed.slice(1, -1)
  }
  return trimmed
}

// Parse the subset of YAML frontmatter OpenCode reads from SKILL.md.
// Missing name/description are allowed at runtime; callers derive defaults.
export function parseSkillMarkdown(raw: string): ParsedSkillMarkdown {
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/)
  if (!match) return { autoinvoke: true, body: raw.replace(/^\r?\n/, "") }
  const lines = match[1]!.split(/\r?\n/)
  let name: string | undefined
  let description: string | undefined
  let autoinvoke = true
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]!
    const keyMatch = line.match(/^([A-Za-z0-9_-]+):(?:\s*(.*))?$/)
    if (!keyMatch) continue
    const [, key, rawValue = ""] = keyMatch
    const value = rawValue.trim()
    if (key === "name") name = stripQuotes(value)
    if (key === "disable-model-invocation") {
      autoinvoke = stripQuotes(value).toLowerCase() !== "true"
    }
    if (key === "metadata") {
      let j = i + 1
      while (j < lines.length && (lines[j]!.trim() === "" || /^\s+/.test(lines[j]!))) {
        const nested = lines[j]!.match(/^\s+opencode\/autoinvoke:\s*(.*)$/)
        if (nested) autoinvoke = stripQuotes(nested[1]!).toLowerCase() !== "false"
        j += 1
      }
      i = j - 1
    }
    if (key === "description") {
      if (/^[|>][+-]?$/.test(value)) {
        const block: string[] = []
        let j = i + 1
        while (j < lines.length && (lines[j]!.trim() === "" || /^\s+/.test(lines[j]!))) {
          block.push(lines[j]!.replace(/^ {2}/, ""))
          j += 1
        }
        description = value.startsWith(">")
          ? block.join(" ").replace(/\s+/g, " ").trim()
          : block.join("\n").trim()
        i = j - 1
      } else {
        description = stripQuotes(value)
      }
    }
  }
  const body = raw.slice(match[0].length).replace(/^\r?\n/, "")
  return {
    ...(name !== undefined && name !== "" ? { name } : {}),
    ...(description !== undefined && description !== "" ? { description } : {}),
    autoinvoke,
    body,
  }
}
