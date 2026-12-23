---
name: claude-code-session-jsonl-orphan-advisor-tool-result
description: |
  Repair a Claude Code session whose transcript JSONL has an orphan
  `server_tool_use` / `*_tool_result` content block, causing every API call
  (including `/compact` and `claude --resume`) to fail with HTTP 400
  "unexpected tool_use_id found in advisor_tool_result blocks: srvtoolu_...
  Each ... block must have a corresponding server_tool_use block before it".
  Use when: (1) a Claude Code session dies mid-advisor call with "socket
  connection was closed unexpectedly", (2) resume / compact returns the 400
  above naming `srvtoolu_...`, (3) `/remote-control` (or any system event)
  activated mid-stream while the assistant was emitting an advisor response.
  Covers turning the advisor off first (`/advisor off`), diagnosis via grouping
  JSONL lines by shared `message.id`, and replacing both halves of the orphan
  pair in place with repair_session.py.
author: Claude Code
version: 1.1.0
date: 2026-12-23
---

# Claude Code session JSONL — orphan advisor tool_use_id repair

## Problem

A Claude Code session becomes permanently stuck: every API request — typing a
new prompt, `/compact`, or even `claude --resume <id>` — returns:

```
API Error: 400 messages.<N>.content.0: unexpected `tool_use_id` found in
`advisor_tool_result` blocks: srvtoolu_<id>. Each `advisor_tool_result`
block must have a corresponding `server_tool_use` block before it.
```

The session can no longer be used. The transcript file holds the conversation
hostage.

## Try this first (no file editing)

Turn the advisor off, then resume:

```bash
CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 claude --resume <session-id>
```

In a session that still accepts commands, `/advisor off` does the same for later
turns. In a test with a stand-in server, Claude Code 2.1.339 sent no stored advisor
blocks when the advisor was off. This has not been tested against the real API.

The advisor is [deprecated](https://code.claude.com/docs/en/advisor) and turns off
from 5 January 2027, so this error should become rare. Edit the file only if the
error stays, or the id in it belongs to another server tool.

## Context / Trigger Conditions

All of the following are common triggers:

- The previous turn called `advisor()` and the message stream was interrupted
  ("API Error: The socket connection was closed unexpectedly").
- `/remote-control` (or any other system command) activated while the assistant
  was mid-stream emitting the advisor response, splitting the writes across
  more JSONL lines than usual.
- A subagent died mid-call and the parent kept writing.
- You resumed the session, got the 400, tried `/compact`, also got 400.

The Anthropic Messages API requires that a `server_tool_use` block AND its
corresponding `*_tool_result` block live in the **same** assistant message's
`content` array. Claude Code's JSONL stores each "delta" of an assistant
response on a separate line and groups them back into one message at send
time using the shared `message.id`. The bug happens when the grouping logic
emits them as **two separate** messages — the `_tool_result` lands in a
message whose `content[0]` has no preceding `server_tool_use` → 400.

## Solution

### Step 1 — Tell the user to quit any open stuck Claude Code window

The corrupted session is still loaded in their terminal. It can't write
anything (every API call 400s), so it's effectively read-only, but quit it
before editing to be safe.

### Step 2 — Locate the session file

```sh
# Project dir = main repo, NOT a worktree. Worktree sessions still live under
# the repo's project dir, indexed by the cwd Claude Code was launched in.
SF=~/.claude/projects/-Users-<user>-<repo-path>/<sessionId>.jsonl
ls -la "$SF"
```

If `claude --resume <id>` reports "No conversation found", you are running it
from a directory whose project dir doesn't contain the session. Resume from
the directory the session was originally launched from (often the main repo
root, even if the session later worked inside a worktree). Note the encoded
project-dir name collapses both `/` and `_` to `-`, so a folder like
`...-worktrees-cute-tab` may actually be the worktree `cute_tab` — `git
worktree list` reveals the real path (see Notes for the false-MISSING gotcha).

### Step 3 — Replace both halves

Take the `srvtoolu_<id>` from the 400 error message:

```sh
python3 ../claude-code-session-jsonl-whitespace-text-block/scripts/repair_session.py \
  "$SF" --id srvtoolu_<id>
```

(The script sits in the sibling skill's `scripts/` folder. It is one file and can be
downloaded and run on its own. Without Python, see
[references/manual_repair.md](references/manual_repair.md).)

It saves a copy of the file, then replaces **both** the `server_tool_use` block and
its `*_tool_result` block with a short text note. Replacing only one would leave the
other as the new orphan. Exit 2 and no change means the id is not in any such block.

**Do not delete lines.** Later lines point at earlier ones through `parentUuid`.
In a test, removing two neighbouring messages without repointing those links made
the next request lose all the earlier history.

### Step 4 — Check the neighbours (only if the error stays)

Both halves share `message.id`. To see the whole message:

```sh
grep -n "msg_<messageId>" "$SF" | awk -F: '{print $1}'
```

Other lines that mention the `srvtoolu_` id are usually the recorded error text.
Leave those alone.

### Step 5 — Re-resume

```sh
cd <directory-where-session-was-originally-launched>
claude --resume <sessionId>
```

**Derive that cwd from `git worktree list`, do NOT construct it by decoding
the encoded project-dir name** — the encoding is lossy (`/` AND `_` both →
`-`), so a name like `...-my-data-app--claude-worktrees-feature-v7`
can decode to the wrong path: the repo is really `my_data_app`
(underscore) and the `--claude-worktrees-` segment is `/.claude/worktrees/`.
Handing the user a literally-decoded `cd` path (e.g. the hyphen spelling) will
fail with `cd: no such file or directory` even though the session is fine.
This applies when *telling the user where to resume*, not just when locating
the JSONL — match the encoded `<name>` against `git worktree list` output by
normalising `_`/`-`, then quote the real on-disk path.

The 400 is gone. The advisor consultation text is lost from history, but
every other turn, todo, commit, and tool result is intact. Prompt the
assistant to continue from where it was ("continue with Task N" or similar).

## Verification

- The file has the same number of lines as before.
- The orphan id is in no `server_tool_use` or `_tool_result` block (only, possibly,
  in recorded error text).
- `claude --resume <id>` opens and accepts a new prompt without the 400.

## Example

On a made-up session file:

```
$ python3 repair_session.py s.jsonl --id srvtoolu_000000000000000000000000
s.jsonl: repaired 0 blank text(s), 2 server tool block(s). Copy of the old file: s.jsonl.bak.1700000000
```

## Notes

- The transcript JSONL lives at
  `~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl`. The `<encoded-cwd>`
  is the launch cwd with **both `/` AND `_` replaced by `-`** (the encoding is
  lossy — underscores and slashes both collapse to hyphens). Worktree sessions
  usually live under the **main repo's** encoded path (because the session was
  launched from the main repo, then `cd`'d), not under a worktree-specific
  path. If `claude --resume <id>` says "No conversation found", you are running
  it from the wrong cwd.
- **Don't decode the project-dir name literally to check if the launch cwd
  still exists.** Because `_` → `-`, an encoded segment like
  `...-worktrees-cute-tab` can map to a real directory named `cute_tab` (or
  `cute-tab`) — you can't tell which from the encoded name alone. An `ls` of
  the hyphen spelling will report MISSING even though the underscore-named
  worktree is alive. To find the true launch cwd, run `git worktree list` (or
  check sibling dirs) and match by normalising `_`/`-`, rather than trusting a
  single literal `ls`.
- Don't try to "merge" the two lines into a single assistant message line
  manually. Claude Code's JSONL parser tolerates the split format on read
  but the merge format on write is undocumented; an attempt risks
  destabilising the whole session. Replacing both halves in place costs only
  the advisor's text for that one consultation.
- The script handles any orphan `<X>_tool_use` / `<X>_tool_result` pair
  (web_search, code_execution, etc.), not just advisor — the API contract
  is identical.
- This is distinct from `worktree-index-corrupt-async-post-commit-hook` and
  `git-amend-hits-async-post-commit-hook-commit`, which corrupt the git
  index rather than the Claude Code session transcript.

## References

- Anthropic Messages API: server tools and tool result pairing requirements
  (a `server_tool_use` content block and its corresponding `*_tool_result`
  content block must appear in the same assistant message's `content`
  array — splitting them across two `assistant` messages returns HTTP 400).
