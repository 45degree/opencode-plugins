import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import entry from "../dist/index.js"

test("dist bundle exposes the unified plugin contract", () => {
  assert.equal(entry.id, "45degree.opencode-plugins")
  assert.equal(typeof entry.setup, "function")
})

test("dist bundle inlines ordinary dependencies and keeps only the host SDK external", () => {
  const bundle = readFileSync(new URL("../dist/index.js", import.meta.url), "utf8")
  assert.doesNotMatch(bundle, /from\s*["']fast-fuzzy["']/, "fast-fuzzy must be inlined")
  assert.doesNotMatch(bundle, /from\s*["']nunjucks["']/, "nunjucks must be inlined")
  assert.match(bundle, /from\s*["']@opencode\/plugin["']/, "host SDK stays external")
  const bareImports = [...bundle.matchAll(/^(?:import|export)\s[^\n]*?from\s*["']([^"']+)["']/gm)]
    .map((match) => match[1]!)
    .filter((specifier) => !specifier.startsWith(".") && !specifier.startsWith("node:") && !specifier.startsWith("bun:"))
  assert.deepEqual([...new Set(bareImports)], ["@opencode/plugin"])
  assert.doesNotMatch(bundle, /packyapi/i)
})

test("dist ships licenses for inlined third-party packages", () => {
  const licenses = readFileSync(new URL("../dist/THIRD-PARTY-LICENSES", import.meta.url), "utf8")
  for (const name of ["fast-fuzzy", "nunjucks", "graphemesplit", "unicode-trie"]) {
    assert.match(licenses, new RegExp(`^${name} v[0-9]`, "m"), `${name} license must ship with dist`)
  }
})
