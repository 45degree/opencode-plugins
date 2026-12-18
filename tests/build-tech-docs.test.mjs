import test from "node:test"
import assert from "node:assert/strict"
import { parseArgs, parseSkillMarkdown } from "../scripts/build-tech-docs.mjs"

test("parses block and inline frontmatter", () => {
  const raw = ["---", "name: docs-write", "description: |", "  Write technical docs.", "  先询问源格式。", "---", "", "# Body"].join("\n")
  const parsed = parseSkillMarkdown(raw)
  assert.equal(parsed.name, "docs-write")
  assert.equal(parsed.description, "Write technical docs.\n先询问源格式。")
  assert.equal(parsed.body.trim(), "# Body")
})

test("parses quoted inline frontmatter", () => {
  const raw = ["---", 'name: "docs-review"', "description: 'Review technical docs.'", "---", "Body"].join("\n")
  const parsed = parseSkillMarkdown(raw)
  assert.equal(parsed.name, "docs-review")
  assert.equal(parsed.description, "Review technical docs.")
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
