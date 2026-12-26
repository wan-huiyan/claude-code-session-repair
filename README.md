# `messages: text content blocks must contain non-whitespace text`

**claude-code-session-repair** fixes a Claude Code session that answers every prompt, `/compact` and
`claude --resume` with that HTTP 400. One script backs up the session file and replaces the blank
text in it. Nothing to install.

> **Archived on 26 December 2026.** You can still download and use the script. It gets no more updates.

[![license](https://img.shields.io/github/license/wan-huiyan/claude-code-session-repair)](LICENSE)
[![Tests](https://github.com/wan-huiyan/claude-code-session-repair/actions/workflows/test.yml/badge.svg)](https://github.com/wan-huiyan/claude-code-session-repair/actions/workflows/test.yml)

## Fix it

1. **Update Claude Code and try `claude --resume <session-id>` again.** Version 2.1.339 already
   leaves some blank blocks out by itself (see below).
2. Still failing? Quit that session, then download the script and run it on the session file:

```bash
curl -fsSLO https://raw.githubusercontent.com/wan-huiyan/claude-code-session-repair/main/plugins/claude-code-session-repair/skills/claude-code-session-jsonl-whitespace-text-block/scripts/repair_session.py
python3 repair_session.py --check --all               # which files have the problem
python3 repair_session.py ~/.claude/projects/<folder>/<session-id>.jsonl
```

3. `claude --resume <session-id>` again.

The script saves a copy of the file first. It replaces blank text in place, checks the result, and
never adds or removes a line. It exits 0 when the file is clean, 1 when `--check` finds something,
and 2 when it could not check.

## What was tested

Claude Code 2.1.339, with a local stand-in server in place of Anthropic's API, so these rows show
what Claude Code sends, not what the real API accepts
([full output](proof/RESULTS.md), [script](proof/resume_test.py), run it with
`python3 proof/resume_test.py`):

| where the blank text is | sent to the API? | after the script |
|---|---|---|
| a reply block on its own line (how Claude Code stores blocks) | no: left out | resumes |
| a reply block sharing its line with real text | yes: refused | resumes |
| a whole user prompt | yes: refused | resumes |
| inside a tool result | yes: refused | resumes |

The blank text was placed in the files on purpose. Whether the real API refuses each of these was not
tested.

**Why the script does not delete lines.** Lines point at each other. Removing two neighbouring
messages without repointing those links made the next request lose earlier history in 1 of 9 cases.
Repointing the links lost none in those 9. Replacing text in place, which changes no link, lost none
in the single-line, single-message and advisor-line cases that were run.

## The other error: `unexpected tool_use_id found in advisor_tool_result blocks`

First turn the advisor off, which needs no file editing:

```bash
CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 claude --resume <session-id>
```

In the test above, Claude Code sent no stored advisor blocks with the advisor off. The advisor is
[deprecated](https://code.claude.com/docs/en/advisor) and turns off from 5 January 2027. If the
error stays:

```bash
python3 repair_session.py <session-file> --id srvtoolu_<id from the error>
```

This error could not be reproduced with the stand-in server.

## Install as Claude Code skills (optional)

A stuck session cannot load a skill, so use these from a **new** session. Run the two commands one at
a time:

```
/plugin marketplace add wan-huiyan/claude-code-session-repair
```

```
/plugin install session-repair@wan-huiyan-claude-code-session-repair
```

The plugin is called `session-repair`; until 1.1.0 it was `claude-code-session-repair`, a name
Claude Code now reserves. If you installed it under the old name, run
`claude plugin marketplace update wan-huiyan-claude-code-session-repair` in your terminal, then
start a new session, which moves you to the new name. Until you do, `claude plugin list` may show
the old name as disabled, or no entry.

Or copy the two skills by hand:

```bash
git clone --depth 1 https://github.com/wan-huiyan/claude-code-session-repair.git /tmp/claude-code-session-repair
mkdir -p ~/.claude/skills
cp -R /tmp/claude-code-session-repair/plugins/claude-code-session-repair/skills/claude-code-session-jsonl-whitespace-text-block ~/.claude/skills/claude-code-session-jsonl-whitespace-text-block
cp -R /tmp/claude-code-session-repair/plugins/claude-code-session-repair/skills/claude-code-session-jsonl-orphan-advisor-tool-result ~/.claude/skills/claude-code-session-jsonl-orphan-advisor-tool-result
```

| skill | the 400 you see |
|---|---|
| `claude-code-session-jsonl-whitespace-text-block` | `text content blocks must contain non-whitespace text` |
| `claude-code-session-jsonl-orphan-advisor-tool-result` | `unexpected tool_use_id found in advisor_tool_result blocks: srvtoolu_…` |

## Limitations

- These repair a session that is already broken. They do not stop it happening.
- You are editing Claude Code's own session store. The copy the script saves is your way back.
- The session file format is not documented and can change between versions.

## Version history

- **1.2.0** (2026-12-24): the plugin is renamed to `session-repair`, because names starting with
  `claude-` are reserved and failed `claude plugin validate`. A `renames` entry moves existing
  installs. The repository, the marketplace name, the skill names and the script download address
  are unchanged.
- **1.1.0** (2026-12-23): one script, `repair_session.py`, for both errors. It also fixes blank user
  prompts and blank text inside tool results, and replaces the server tool pair in place where 1.0.0
  said to delete the two lines. `fix-empty-text-blocks.py` is now `repair_session.py`.
- **1.0.0** (2026-06-01): two skills, for the orphan advisor block and the blank text block.

## License

MIT
