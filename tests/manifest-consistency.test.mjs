import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => JSON.parse(readFileSync(join(root, p), "utf8"));

const MARKETPLACE = ".claude-plugin/marketplace.json";
const PLUGIN = "plugins/claude-code-session-repair/.claude-plugin/plugin.json";
const SKILLS = [
  "plugins/claude-code-session-repair/skills/claude-code-session-jsonl-orphan-advisor-tool-result/SKILL.md",
  "plugins/claude-code-session-repair/skills/claude-code-session-jsonl-whitespace-text-block/SKILL.md",
];

test("marketplace.json exists at canonical path", () => {
  assert.ok(existsSync(join(root, MARKETPLACE)), `${MARKETPLACE} must exist (NOT repo root)`);
});

test("plugin.json exists inside plugins/<name>/.claude-plugin/", () => {
  assert.ok(existsSync(join(root, PLUGIN)), `${PLUGIN} must exist`);
});

test("marketplace source starts with ./plugins/ and resolves", () => {
  const mkt = read(MARKETPLACE);
  const src = mkt.plugins[0].source;
  assert.ok(src.startsWith("./plugins/"), `source must start with ./plugins/, got ${src}`);
  assert.notStrictEqual(src, ".");
  assert.notStrictEqual(src, "./");
  assert.ok(existsSync(join(root, src)), `source dir ${src} must exist`);
});

test("install-command invariant: marketplace.plugins[0].name === plugin.name", () => {
  // The real invariant users type after the @. Marketplace name is owner-prefixed and differs.
  assert.strictEqual(read(MARKETPLACE).plugins[0].name, read(PLUGIN).name);
});

test("versions agree across marketplace plugin entry and plugin.json", () => {
  assert.strictEqual(read(MARKETPLACE).plugins[0].version, read(PLUGIN).version);
});

test("every declared skill exists", () => {
  for (const s of SKILLS) {
    assert.ok(existsSync(join(root, s)), `skill missing: ${s}`);
  }
});

// Claude Code reserves plugin names that pass as Anthropic's own.
test("plugin name does not start with a reserved prefix", () => {
  assert.doesNotMatch(read(PLUGIN).name, /^(claude|anthropic|anthropics|cc-plugin)-|^(claude|anthropic|anthropics|claude-code|claude-mods)$/);
});

test("existing installs of the old name are moved to the new one", () => {
  assert.deepStrictEqual(read(MARKETPLACE).renames, { "claude-code-session-repair": read(PLUGIN).name });
});

test("README install line names the current plugin and marketplace", () => {
  const readme = readFileSync(join(root, "README.md"), "utf8");
  const installs = [...readme.matchAll(/^\/plugin install (\S+)$/gm)].map((m) => m[1]);
  assert.deepStrictEqual(installs, [`${read(PLUGIN).name}@${read(MARKETPLACE).name}`]);
});
