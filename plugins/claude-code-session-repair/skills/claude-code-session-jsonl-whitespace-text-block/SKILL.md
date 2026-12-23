---
name: claude-code-session-jsonl-whitespace-text-block
description: |
  Repair a Claude Code session whose transcript JSONL has assistant messages
  containing a whitespace-only text block (typically `{"type":"text","text":" "}`),
  causing every API call (including new prompts, `/compact`, and `claude --resume`)
  to fail with HTTP 400 "messages: text content blocks must contain non-whitespace
  text". Use when: (1) a session refuses to accept new input with that exact 400,
  (2) `/compact` fails with the same 400 (since compact replays the full history
  first — it does NOT bypass the validator), (3) `claude --resume <id>` immediately
  exits with the same error. Covers diagnosis via JSON-walking the message.content
  array (NOT plain grep — the empty block is often nested), the distinction between
  message.content (sent to API → must fix) and toolUseResult (local metadata →
  harmless, leave alone), the underlying cause (extended-thinking turn serialization
  emits a synthetic single-space placeholder before the thinking block), and one
  script (repair_session.py) that backs up the file and replaces blank text with "."
  in place.
author: Claude Code
version: 1.1.0
date: 2026-12-23
---

# Claude Code session JSONL — whitespace-only text block repair

## Problem

A Claude Code session becomes permanently stuck: every API request — typing a
new prompt, `/compact`, or `claude --resume <id>` — returns:

```
API Error: 400 messages: text content blocks must contain non-whitespace text
```

The Anthropic API validates every `{"type":"text","text":...}` block in
incoming messages and rejects any whose text is empty or whitespace-only. The
broken block lives in the on-disk transcript, so it gets replayed every time —
the session is hostage until the file is edited.

## Context / Trigger Conditions

Any one of these:

1. Active session refuses new input with `400 ... text content blocks must contain non-whitespace text`.
2. `/compact` fails with the same 400. **Important: `/compact` does NOT bypass the validator** — it sends the full history to the model first, so the same broken block kills it before any compaction happens.
3. `claude --resume <session-id>` exits with the same 400 on first turn.
4. The session has used **extended thinking** at least once (this is the dominant trigger — see Root Cause).

## Try this first

Update Claude Code and run `claude --resume <session-id>` again. In a test with a
stand-in server, Claude Code 2.1.339 left a blank reply block out of the request by
itself. It still sent blank text in three places: a user prompt, inside a tool
result, and a blank block sharing a stored line with real text. If the error stays,
use the script below.

## Root Cause

When an assistant turn starts with an extended-thinking block, Claude Code's
serializer emits a **synthetic leading text block whose content is a single
space `" "`** before the thinking block, presumably to satisfy some internal
content-ordering constraint. Each content block is stored as its own JSONL
line, so you end up with assistant lines like:

```json
{"message":{"role":"assistant","content":[{"type":"text","text":" "}]}, ...}
```

The Anthropic API rejects these on replay. A long extended-thinking session can
silently accumulate dozens of these — one user's session had 88 in a single
file, another had 20 — and they only surface when something replays the full
history (new prompt, `/compact`, resume).

## Solution

### Step 1 — quit the stuck session

The script stops without changing anything if the file changes while it is read.

### Step 2 — find the session file

```
~/.claude/projects/<encoded-cwd>/<session-id>.jsonl
```

The encoded-cwd folder replaces `/` (and `_`) with `-` in the working directory path.
The most recently changed `.jsonl` in the project's folder is usually the broken one.

### Step 3 — confirm the diagnosis (the script walks the JSON; do NOT just grep)

The blank block is usually nested inside `message.content`, so `grep '"text":""'`
misses `" "` and `"\n"`.

```bash
python3 scripts/repair_session.py --check PATH/TO/session.jsonl
python3 scripts/repair_session.py --check --all     # every session file
```

`scripts/repair_session.py` is in this skill's folder. It is one file with no
dependencies, so it can also be downloaded and run on its own.

Only what is sent to the API matters:

| Path in JSONL | Sent to API? | Script |
|---|---|---|
| `.message.content` (string or text blocks) | yes | replaces blank text with `"."` |
| `.message.content[].content[]` (inside a tool result) | yes | replaces blank text with `"."` |
| `.toolUseResult` | no, local record | leaves it alone |

### Step 4 — repair

```bash
python3 scripts/repair_session.py PATH/TO/session.jsonl
```

It saves a copy next to the file (`<file>.bak.<time>`), replaces the blank text,
checks the new file, and only then puts it in place. It never adds or removes a
line, so the links between lines (`parentUuid`) stay as they were. Exit 0 means the
file is clean; exit 2 means it could not check (read the message).

### Step 5 — resume and check

```bash
claude --resume <session-id>
```

## Verification

`python3 scripts/repair_session.py --check PATH/TO/session.jsonl` prints
`nothing to repair` and exits 0. The session then accepts a new prompt.

## Example

On a made-up session file:

```
$ python3 scripts/repair_session.py s.jsonl
s.jsonl: repaired 3 blank text(s), 0 server tool block(s). Copy of the old file: s.jsonl.bak.1700000000
```

## Notes

- **Why replace with `"."` instead of deleting the block?** Each block is its own
  line, and later lines point at it through `parentUuid`. Removing lines can drop
  history from the next request (see `proof/RESULTS.md` in the repo). Replacing
  keeps the message and the links as they were.
- **Why does this differ from `claude-code-session-jsonl-orphan-advisor-tool-result`?**
  Same family of failure (broken JSONL → all API calls fail → `/compact`
  blocked) but the offending block type and root cause are different. That
  skill repairs orphan `server_tool_use` / `*_tool_result` pairs caused by
  mid-stream interruption. This skill repairs whitespace-only text blocks
  caused by extended-thinking serialization. The diagnosis path branches on
  the **exact 400 message**:
  - `text content blocks must contain non-whitespace text` → this skill
  - `unexpected tool_use_id found in advisor_tool_result blocks` → that skill
- **Optional auto-scrub via Stop hook:** writing a global `Stop` hook in
  `~/.claude/settings.json` that calls the script with the active session's
  JSONL path on every session end will prevent recurrence cost-free. Not
  enabled by default because it mutates session state on every stop;
  recommend only after the user understands the trade-off.
- **The `0 MB free` red herring:** an unrelated symptom that can appear on the
  same broken session is `the temp filesystem at /private/tmp/claude-<uid>/.../tasks
  is full (0MB free)`. This is **Claude Code's per-session tasks-dir quota**,
  not actual disk pressure (`df -h` will show plenty of room). Clearing
  `/private/tmp/claude-<uid>/*` or starting a new session resets the quota.
  Do not assume disk is full when you see this — verify with `df -h` first.

## See also

- `claude-code-session-jsonl-orphan-advisor-tool-result` — sibling skill for
  the orphan tool_use_id variant of the broken-JSONL failure family.
- `claude-code-session-jsonl` family more broadly — the JSONL on disk is the
  single source of truth for replay; any structural defect in it is hostage
  until repaired in place.

## References

- Anthropic Messages API content-block validation: empty / whitespace-only
  text blocks are rejected with HTTP 400 at validation time, before the
  request reaches the model.
- Observed on Claude Code (macOS) — Opus 4.7, May 2026. Reproduced across two
  user-active sessions, 108 total whitespace blocks repaired without loss of
  conversation state.
