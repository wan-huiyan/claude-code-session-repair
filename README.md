# claude-code-session-repair

> Recover a Claude Code session that returns **HTTP 400 on every request** — typing, `/compact`, and `claude --resume` all fail — because its transcript JSONL contains a malformed content block.

[![GitHub release](https://img.shields.io/github/v/release/wan-huiyan/claude-code-session-repair)](https://github.com/wan-huiyan/claude-code-session-repair/releases)
[![license](https://img.shields.io/github/license/wan-huiyan/claude-code-session-repair)](LICENSE)
[![last commit](https://img.shields.io/github/last-commit/wan-huiyan/claude-code-session-repair)](https://github.com/wan-huiyan/claude-code-session-repair/commits)
[![Tests](https://github.com/wan-huiyan/claude-code-session-repair/actions/workflows/test.yml/badge.svg)](https://github.com/wan-huiyan/claude-code-session-repair/actions/workflows/test.yml)
[![Claude Code](https://img.shields.io/badge/Claude_Code-skill-orange)](https://claude.com/claude-code)

When a Claude Code session's transcript gets into a state the Anthropic Messages API rejects, the session is **held hostage**: every subsequent API call — a new prompt, `/compact`, even `claude --resume <id>` — returns the same 400 and exits. Most people give up and abandon the conversation. These skills diagnose the exact corruption and surgically repair the JSONL so the session opens normally again, losing nothing but the one malformed block.

## What it catches

Two distinct corruptions, both producing an unrecoverable-looking 400, each with its own diagnosis and fix:

| Skill | The 400 you see | Root cause | Fix |
|-------|-----------------|------------|-----|
| **orphan-advisor-tool-result** | `unexpected tool_use_id found in advisor_tool_result blocks: srvtoolu_… Each … must have a corresponding server_tool_use block before it` | A server-tool call (`advisor()`, web_search, code_execution) was split across two assistant messages — usually a system command (`/usage`, `/remote-control`, auto-rename) firing while the call was in flight. | Group JSONL lines by shared `message.id`, delete **both** halves of the orphan pair. |
| **whitespace-text-block** | `messages: text content blocks must contain non-whitespace text` | An extended-thinking turn serialized a synthetic single-space placeholder (`{"type":"text","text":" "}`) before a thinking block. | JSON-walk `message.content` (the empty block is often nested — plain grep misses it), replace `" "` with `"."`. Ships an idempotent fixer script. |

Both are upstream Claude Code serialization bugs (see the [150+ report meta-tracker](https://github.com/anthropics/claude-code/issues/6836)). Until they're fixed, this is your recovery path — and even after a fix, sessions corrupted before you upgrade still need repair.

## Quick start

```
You:    Resume keeps failing — "API Error: 400 ... unexpected tool_use_id
        found in advisor_tool_result blocks: srvtoolu_01Ts..."
Claude: [invokes claude-code-session-jsonl-orphan-advisor-tool-result]
        Found the orphan pair — server_tool_use at L89 and its
        advisor_tool_result at L94 share one message.id but the client
        reconstructed them as two messages. Backing up, deleting both
        halves, verifying... orphan blocks now 0. Resume from <cwd>:
        claude --resume <id>
```

## Installation

**Claude Code (plugin — recommended):**

```bash
/plugin marketplace add wan-huiyan/claude-code-session-repair
/plugin install claude-code-session-repair@wan-huiyan-claude-code-session-repair
```

**Git clone (always works):**

```bash
git clone https://github.com/wan-huiyan/claude-code-session-repair.git \
  ~/.claude/skills/claude-code-session-repair-src
# then symlink or copy the two skill dirs under plugins/.../skills/ into ~/.claude/skills/
```

> Note: a corrupted session can't load these skills *itself* (it 400s before it can do anything). Install them, then run a **fresh** Claude Code session and point it at the broken one — or follow the SKILL.md steps by hand.

## How it works

Both skills follow the same shape:

1. **Locate the file** — `~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl`. The encoding collapses both `/` and `_` to `-` (lossy), so worktree paths need `git worktree list` to resolve — the skills cover this gotcha.
2. **Diagnose precisely** — find the offending block by the id in the 400 (orphan) or by JSON-walking `content` arrays (whitespace). Plain grep is explicitly *not* enough for the whitespace case.
3. **Back up, then surgically edit** — delete or patch only the malformed block(s). The orphan fix deletes **both** halves (deleting one just promotes the other to the new orphan).
4. **Verify** — confirm zero offending blocks remain and every line is still valid JSON, then re-resume.

## Key design decisions

- **Delete the pair, don't merge.** Claude Code tolerates the split JSONL on read but the merge-on-write format is undocumented; hand-merging risks destabilizing the whole session. Deleting the orphan pair is the safe move and costs only that one tool call's content.
- **Back up before every edit.** Both skills create a timestamped `.bak` first, and document restoring from it if the line-drift gotcha bites.
- **Line-number drift guard.** If the file grows between inspection and edit (e.g. a failed `/compact` got logged), the line numbers move. The skills re-grep immediately before deleting.

## Limitations

- **Recovery, not prevention.** These fix an already-broken session. The triggering bugs live in Claude Code; see the linked upstream issues. The orphan skill documents the behavioral mitigation (don't fire system commands during an in-flight `advisor()` call).
- **Hand-editing the transcript.** You're editing Claude Code's own session store. The skills are conservative (backup + verify), but treat the `.bak` as your safety net.
- **The malformed block's content is lost.** For the orphan case that's one advisor consultation's text; everything else — turns, todos, commits, tool results — is preserved.

## Related

- [Anthropic Messages API — server tools](https://docs.anthropic.com/en/docs/agents-and-tools/tool-use) (the `server_tool_use` / `*_tool_result` pairing contract this repair restores)
- Upstream meta-tracker: [anthropics/claude-code#6836](https://github.com/anthropics/claude-code/issues/6836)

## Version history

- **1.0.0** (2026-06-01) — Initial bundle: `claude-code-session-jsonl-orphan-advisor-tool-result` (v1.0.1) + `claude-code-session-jsonl-whitespace-text-block` (v1.0.0).

## License

MIT
