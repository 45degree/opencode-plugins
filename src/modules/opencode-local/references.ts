import { resolveFromDirectory } from "../../shared/paths.js"
import { isRecord } from "../../shared/util.js"

export function applyReferences(
  editor: any,
  references: Record<string, unknown>,
  directory: string,
  warn: (message: string) => void,
): void {
  for (const [name, raw] of Object.entries(references)) {
    const label = `references.${name}`
    if (typeof raw === "string") {
      editor.add(name, { type: "local", path: resolveFromDirectory(raw, directory) })
      continue
    }
    if (!isRecord(raw)) {
      warn(`${label} must be a string or object; ignored`)
      continue
    }
    const description = typeof raw.description === "string" ? raw.description : undefined
    const hidden = typeof raw.hidden === "boolean" ? raw.hidden : undefined
    if (typeof raw.path === "string") {
      editor.add(name, {
        type: "local",
        path: resolveFromDirectory(raw.path, directory),
        ...(description !== undefined ? { description } : {}),
        ...(hidden !== undefined ? { hidden } : {}),
      })
      continue
    }
    if (typeof raw.repository === "string") {
      editor.add(name, {
        type: "git",
        repository: raw.repository,
        ...(typeof raw.branch === "string" ? { branch: raw.branch } : {}),
        ...(description !== undefined ? { description } : {}),
        ...(hidden !== undefined ? { hidden } : {}),
      })
      continue
    }
    warn(`${label} requires path or repository; ignored`)
  }
}
