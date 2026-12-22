import test from "node:test"
import assert from "node:assert/strict"
import { readFile } from "node:fs/promises"
import { parseArgs, parseSkillMarkdown } from "../scripts/build-plugin.mjs"

test("parses block and inline frontmatter", () => {
  const raw = ["---", "name: tech-docs", "description: |", "  Write technical docs.", "  先询问源格式。", "---", "", "# Body"].join("\n")
  const parsed = parseSkillMarkdown(raw)
  assert.equal(parsed.name, "tech-docs")
  assert.equal(parsed.description, "Write technical docs.\n先询问源格式。")
  assert.equal(parsed.body.trim(), "# Body")
})

test("parses quoted inline frontmatter", () => {
  const raw = ["---", 'name: "code-construction"', "description: 'Review technical docs.'", "---", "Body"].join("\n")
  const parsed = parseSkillMarkdown(raw)
  assert.equal(parsed.name, "code-construction")
  assert.equal(parsed.description, "Review technical docs.")
  assert.equal(parsed.autoinvoke, true)
})

test("respects disable-model-invocation and opencode autoinvoke metadata", () => {
  const manual = parseSkillMarkdown(
    ["---", "name: manual-only", "description: Setup.", "disable-model-invocation: true", "metadata:", "  opencode/autoinvoke: false", "---", "Body"].join("\n"),
  )
  assert.equal(manual.autoinvoke, false)
  const explicit = parseSkillMarkdown(
    ["---", "name: demo", "description: Demo.", "metadata:", "  opencode/autoinvoke: false", "---", "Body"].join("\n"),
  )
  assert.equal(explicit.autoinvoke, false)
  const enabled = parseSkillMarkdown(
    ["---", "name: demo", "description: Demo.", "disable-model-invocation: false", "metadata:", "  opencode/autoinvoke: true", "---", "Body"].join("\n"),
  )
  assert.equal(enabled.autoinvoke, true)
})

test("rejects missing frontmatter fields", () => {
  assert.throws(() => parseSkillMarkdown("no frontmatter"), /missing YAML frontmatter/)
  assert.throws(() => parseSkillMarkdown("---\nname: only-name\n---\nbody"), /missing frontmatter description/)
})

test("rejects --root without a value", () => {
  assert.throws(() => parseArgs(["--root"]), /--root requires a value/)
  assert.throws(() => parseArgs(["--root", "--check"]), /--root requires a value/)
  assert.throws(() => parseArgs(["--root", ""]), /--root requires a value/)
})

test("parses --root with a path", () => {
  assert.deepEqual(parseArgs(["--check", "--root", "/tmp/repo"]), {
    check: true,
    root: "/tmp/repo",
  })
})

test("build script targets root src/dist and no longer references CodeBuddy manifests", async () => {
  const source = await readFile(new URL("../scripts/build-plugin.mjs", import.meta.url), "utf8")
  assert.doesNotMatch(source, /codebuddy/i)
  assert.doesNotMatch(source, /\.opencode\/(src|dist|package\.json)/)
})
