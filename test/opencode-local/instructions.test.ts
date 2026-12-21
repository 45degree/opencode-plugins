import assert from "node:assert/strict"
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { afterEach, test } from "node:test"
import {
  injectLocalInstructions,
  LocalInstructionLoader,
  localInstructionPaths,
} from "../../src/modules/opencode-local/instructions.js"

const originalEnv = { ...process.env }
const tempDirs: string[] = []

afterEach(async () => {
  process.env = { ...originalEnv }
  await Promise.all(tempDirs.splice(0).map((dir) => rm(dir, { recursive: true, force: true })))
})

async function setup() {
  const home = await mkdtemp(join(tmpdir(), "opencode-local-instructions-"))
  tempDirs.push(home)
  process.env.HOME = home
  delete process.env.OPENCODE_CONFIG_DIR
  delete process.env.XDG_CONFIG_HOME
  const globalDir = join(home, ".config", "opencode")
  const project = join(home, "project")
  await mkdir(globalDir, { recursive: true })
  await mkdir(project, { recursive: true })
  return { home, globalDir, project }
}

test("discovers global and workspace AGENTS.local.md in AGENTS.md order", async () => {
  const { globalDir, project } = await setup()
  const nested = join(project, "packages", "web")
  await mkdir(nested, { recursive: true })
  const paths = localInstructionPaths(nested, undefined, globalDir)
  assert.equal(paths[0], join(globalDir, "AGENTS.local.md"))
  assert.equal(paths[1], join(nested, "AGENTS.local.md"))
  assert.ok(paths.indexOf(join(nested, "AGENTS.local.md")) < paths.indexOf(join(project, "AGENTS.local.md")))
})

test("injects local instructions right after the AGENTS.md instruction block", async () => {
  const { globalDir, project } = await setup()
  await writeFile(join(globalDir, "AGENTS.local.md"), "Global local rule.")
  await writeFile(join(project, "AGENTS.local.md"), "Project local rule.")
  const loader = new LocalInstructionLoader(project, undefined, globalDir)
  const files = await loader.load()
  assert.deepEqual(
    files.map((file) => file.path),
    [join(globalDir, "AGENTS.local.md"), join(project, "AGENTS.local.md")],
  )
  const agentsBlock = `Instructions from: ${join(project, "AGENTS.md")}\n\nProject rule.`
  const event = {
    system: [
      { type: "text", text: "base prompt" },
      {
        type: "text",
        text: `# Code Mode\n\n${agentsBlock}\n\nToday's date: Mon Dec 21 2026`,
        metadata: {
          experimental: {
            instructions: [
              { key: "core/codemode", text: "# Code Mode" },
              { key: "core/instructions", text: agentsBlock },
            ],
          },
        },
      },
    ],
  }
  injectLocalInstructions(event, files)
  const text = event.system[1]!.text!
  assert.ok(text.includes(agentsBlock))
  const localIndex = text.indexOf(`Instructions from: ${join(globalDir, "AGENTS.local.md")}`)
  const projectIndex = text.indexOf(`Instructions from: ${join(project, "AGENTS.local.md")}`)
  const dateIndex = text.indexOf("Today's date")
  assert.ok(localIndex > text.indexOf(agentsBlock), "local instructions follow AGENTS.md")
  assert.ok(projectIndex > localIndex, "workspace local follows global local")
  assert.ok(localIndex < dateIndex, "local instructions stay inside the instructions block")
})

test("falls back to a new system text part when no AGENTS.md part exists", () => {
  const event = { system: [{ type: "text", text: "base" }] }
  injectLocalInstructions(event, [{ path: "/x/AGENTS.local.md", content: "Rule." }])
  assert.equal(event.system.length, 2)
  assert.equal(event.system[1]!.text, "Instructions from: /x/AGENTS.local.md\n\nRule.")
})

test("loader picks up edits on the next load", async () => {
  const { globalDir, project } = await setup()
  const file = join(project, "AGENTS.local.md")
  await writeFile(file, "first")
  const loader = new LocalInstructionLoader(project, undefined, globalDir)
  assert.equal((await loader.load())[0]!.content, "first")
  await writeFile(file, "second version")
  assert.equal((await loader.load())[0]!.content, "second version")
})
