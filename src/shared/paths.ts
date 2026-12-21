import { existsSync } from "node:fs"
import { homedir } from "node:os"
import { dirname, isAbsolute, join, resolve, sep } from "node:path"

export function homeDirectory(): string {
  return process.env.HOME || homedir()
}

// Global OpenCode config directory. OPENCODE_CONFIG_DIR takes precedence so
// isolated/standalone runs can point at their own config; otherwise follow XDG.
export function globalConfigDirectory(): string {
  const explicit = process.env.OPENCODE_CONFIG_DIR
  if (explicit !== undefined && explicit !== "" && isAbsolute(explicit)) return explicit
  const xdg = process.env.XDG_CONFIG_HOME
  if (xdg !== undefined && xdg !== "" && isAbsolute(xdg)) return join(xdg, "opencode")
  return join(homeDirectory(), ".config", "opencode")
}

export function expandHome(value: string): string {
  const home = homeDirectory()
  if (value === "~") return home
  if (value.startsWith("~/")) return resolve(home, value.slice(2))
  return value
}

export function resolveFromDirectory(value: string, base: string): string {
  const expanded = expandHome(value)
  return isAbsolute(expanded) ? expanded : resolve(base, expanded)
}

function findGitRoot(start: string): string | undefined {
  let current = start
  while (true) {
    if (existsSync(join(current, ".git"))) return current
    const parent = dirname(current)
    if (parent === current) return undefined
    current = parent
  }
}

// Directories whose local files apply to the current workspace, nearest first.
// Inside home this walks up to home; outside home it stops at the project root.
export function discoverWorkspaceDirectories(directory: string, projectRoot?: string): string[] {
  const start = resolve(directory)
  const home = resolve(homeDirectory())
  const insideHome = start === home || start.startsWith(home + sep)
  const boundary = insideHome ? home : resolve(projectRoot ?? findGitRoot(start) ?? start)
  const directories: string[] = []
  let current = start
  while (true) {
    directories.push(current)
    if (current === boundary) break
    const parent = dirname(current)
    if (parent === current) break
    // Do not escape the home tree when home is the boundary.
    if (insideHome && current === home) break
    if (!insideHome && !current.startsWith(boundary + sep) && current !== boundary) break
    current = parent
  }
  return directories
}

export function workspaceDirectoriesFarthestFirst(directory: string, projectRoot?: string): string[] {
  return [...discoverWorkspaceDirectories(directory, projectRoot)].reverse()
}
