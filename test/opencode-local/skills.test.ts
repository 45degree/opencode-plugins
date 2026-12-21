import assert from "node:assert/strict"
import { createServer } from "node:http"
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { afterEach, test } from "node:test"
import { collectLocalSkills } from "../../src/modules/opencode-local/skills.js"

const originalEnv = { ...process.env }
const tempDirs: string[] = []

afterEach(async () => {
  process.env = { ...originalEnv }
  await Promise.all(tempDirs.splice(0).map((dir) => rm(dir, { recursive: true, force: true })))
})

test("scans root markdown files and nested SKILL.md directories", async () => {
  const root = await mkdtemp(join(tmpdir(), "opencode-local-skills-"))
  tempDirs.push(root)
  await mkdir(join(root, "group", "git-release", "references"), { recursive: true })
  await mkdir(join(root, ".hidden", "nope"), { recursive: true })
  await writeFile(
    join(root, "review.md"),
    ["---", "name: Review", "description: Review code", "metadata:", "  opencode/autoinvoke: false", "---", "", "Review body"].join("\n"),
  )
  await writeFile(
    join(root, "group", "git-release", "SKILL.md"),
    ["---", "description: Release flow", "---", "", "Release body"].join("\n"),
  )
  await writeFile(join(root, ".hidden", "nope", "SKILL.md"), "---\nname: Hidden\n---\n")
  await writeFile(join(root, "group", "notes.md"), "ignored nested markdown")
  const warnings: string[] = []
  const skills = await collectLocalSkills([root], root, (message) => warnings.push(message))
  assert.deepEqual(skills.map((skill) => skill.id).sort(), ["git-release", "review"])
  const review = skills.find((skill) => skill.id === "review")!
  assert.equal(review.name, "Review")
  assert.equal(review.description, "Review code")
  assert.equal(review.autoinvoke, false)
  assert.equal(review.content, "Review body")
  const release = skills.find((skill) => skill.id === "git-release")!
  assert.equal(release.name, "git-release")
  assert.equal(release.description, "Release flow")
  assert.deepEqual(warnings, [])
})

test("loads an HTTP skill catalog and materializes files into the cache", async () => {
  const root = await mkdtemp(join(tmpdir(), "opencode-local-catalog-"))
  tempDirs.push(root)
  process.env.XDG_CACHE_HOME = join(root, "cache")
  const server = createServer((req, res) => {
    if (req.url === "/skills/index.json") {
      res.writeHead(200, { "content-type": "application/json" })
      res.end(JSON.stringify({ skills: [{ name: "remote-skill", version: "1", files: ["SKILL.md", "references/guide.md"] }] }))
      return
    }
    if (req.url === "/skills/remote-skill/SKILL.md") {
      res.writeHead(200, { "content-type": "text/markdown" })
      res.end("---\nname: Remote\ndescription: Remote skill\n---\n\nRemote body")
      return
    }
    if (req.url === "/skills/remote-skill/references/guide.md") {
      res.writeHead(200, { "content-type": "text/markdown" })
      res.end("guide")
      return
    }
    res.writeHead(404).end()
  })
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve))
  try {
    const address = server.address()
    assert.ok(address && typeof address === "object")
    const url = `http://127.0.0.1:${address.port}/skills/`
    const warnings: string[] = []
    const skills = await collectLocalSkills({ paths: [], urls: [url] }, root, (message) => warnings.push(message))
    assert.equal(skills.length, 1)
    assert.equal(skills[0]!.id, "remote-skill")
    assert.equal(skills[0]!.name, "Remote")
    assert.equal(skills[0]!.content, "Remote body")
    assert.ok(skills[0]!.path.includes(join("opencode", "opencode-local-skills")))
    assert.deepEqual(warnings, [])
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()))
  }
})
