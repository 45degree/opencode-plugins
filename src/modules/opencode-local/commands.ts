import { exec } from "node:child_process"
import { promisify } from "node:util"

const execAsync = promisify(exec)

export type ShellRunner = (command: string, cwd: string) => Promise<string>

async function defaultShellRunner(command: string, cwd: string): Promise<string> {
  const { stdout, stderr } = await execAsync(command, {
    cwd,
    shell: process.env.SHELL || "/bin/sh",
    maxBuffer: 10 * 1024 * 1024,
    env: process.env,
  })
  return `${stdout}${stderr}`.replace(/\n$/, "")
}

export function splitCommandArguments(input: string): string[] {
  const args: string[] = []
  let current = ""
  let quote: string | null = null
  let started = false
  for (const ch of input) {
    if (quote !== null) {
      if (ch === quote) quote = null
      else current += ch
      started = true
      continue
    }
    if (ch === '"' || ch === "'") {
      quote = ch
      started = true
      continue
    }
    if (/\s/.test(ch)) {
      if (current !== "" || started) {
        args.push(current)
        current = ""
        started = false
      }
      continue
    }
    current += ch
    started = true
  }
  if (current !== "" || started) args.push(current)
  return args
}

export async function expandCommandTemplate(
  template: string,
  rawArguments: string,
  cwd: string,
  runShell: ShellRunner = defaultShellRunner,
): Promise<string> {
  const placeholders = [...template.matchAll(/\$ARGUMENTS\b|\$(\d+)/g)]
  const highest = placeholders.reduce((max, match) => {
    const index = match[1] === undefined ? 0 : Number(match[1])
    return Math.max(max, index)
  }, 0)
  const tokens = splitCommandArguments(rawArguments)
  let expanded = template.replace(/\$ARGUMENTS\b|\$(\d+)/g, (match, digits: string | undefined) => {
    if (match.startsWith("$ARGUMENTS")) return rawArguments
    const index = Number(digits)
    if (index < highest) return tokens[index - 1] ?? ""
    return tokens.slice(index - 1).join(" ")
  })
  if (placeholders.length === 0 && rawArguments.trim() !== "") {
    expanded = `${expanded}\n\n${rawArguments}`
  }
  const shellPattern = /!`([^`]*)`/g
  let result = ""
  let lastIndex = 0
  let shellMatch: RegExpExecArray | null
  while ((shellMatch = shellPattern.exec(expanded)) !== null) {
    result += expanded.slice(lastIndex, shellMatch.index)
    result += await runShell(shellMatch[1]!, cwd)
    lastIndex = shellMatch.index + shellMatch[0].length
  }
  return result + expanded.slice(lastIndex)
}

function parseModelString(
  value: string,
): { providerID: string; id: string; variant?: string } | undefined {
  let rest = value.trim()
  let variant: string | undefined
  const hash = rest.lastIndexOf("#")
  if (hash > 0) {
    variant = rest.slice(hash + 1)
    rest = rest.slice(0, hash)
  }
  const slash = rest.indexOf("/")
  if (slash <= 0 || slash === rest.length - 1) return undefined
  return {
    providerID: rest.slice(0, slash),
    id: rest.slice(slash + 1),
    ...(variant !== undefined && variant !== "" ? { variant } : {}),
  }
}

interface CommandDeps {
  readonly directory: string
  readonly warn: (message: string) => void
  readonly runShell?: ShellRunner
}

export function registerCommands(
  editor: any,
  commands: Record<string, unknown>,
  ctx: any,
  deps: CommandDeps,
): void {
  for (const [name, raw] of Object.entries(commands)) {
    const label = `commands.${name}`
    if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
      deps.warn(`${label} must be an object; ignored`)
      continue
    }
    const command = raw as Record<string, unknown>
    if (typeof command.template !== "string") {
      deps.warn(`${label}.template must be a string; ignored`)
      continue
    }
    const template = command.template
    const description = typeof command.description === "string" ? command.description : undefined
    const agent = typeof command.agent === "string" ? command.agent : undefined
    const model = typeof command.model === "string" ? parseModelString(command.model) : undefined
    if (typeof command.model === "string" && model === undefined) {
      deps.warn(`${label}.model must use "provider/model[#variant]"; ignored`)
    }
    const subagent = command.subagent === true || (command.subagent === undefined && command.subtask === true)
    editor.add({
      name,
      ...(description !== undefined ? { description } : {}),
      execute: async ({ sessionID, prompt, delivery }: any) => {
        const text = await expandCommandTemplate(
          template,
          typeof prompt?.text === "string" ? prompt.text : "",
          deps.directory,
          deps.runShell,
        )
        if (subagent) {
          const child = await ctx.session.create({
            parentID: sessionID,
            ...(agent !== undefined ? { agent } : {}),
            ...(model !== undefined ? { model } : {}),
          })
          await ctx.session.prompt({
            ...prompt,
            sessionID: child.id,
            text,
            delivery,
          })
          return
        }
        if (agent !== undefined) await ctx.session.switchAgent({ sessionID, agent })
        if (model !== undefined) await ctx.session.switchModel({ sessionID, model })
        await ctx.session.prompt({
          ...prompt,
          sessionID,
          text,
          delivery,
        })
      },
    })
  }
}
