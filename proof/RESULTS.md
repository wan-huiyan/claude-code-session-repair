# What `claude --resume` sends

Claude Code `2.1.339 (Claude Code)`. Output of `python3 proof/resume_test.py`.
The API is a local stand-in (see the script): these rows show what Claude Code sends, and
"refused" means the stand-in's copy of the blank-text rule, not Anthropic's server.

## Blank text placed in the file

| where the blank text is | sent to the API? | after `repair_session.py` |
|---|---|---|
| a reply block on its own line (how Claude Code stores blocks) | no: left out, resumes | resumes |
| a reply block sharing its line with real text | yes: refused | resumes |
| a whole user prompt | yes: refused | resumes |
| inside a tool result | yes: refused | resumes |

## Removing lines instead

The session has 14 user and assistant lines in 10 messages. "Lost" means text from a line that
was NOT removed was missing from the next request.

| what was done | one line | one message | two neighbouring messages | the two advisor lines |
|---|---|---|---|---|
| lines removed, links left alone | 0 of 14 lost text | 0 of 10 lost text | 1 of 9 lost text | nothing lost |
| lines removed, children pointed at the parent | 0 of 14 lost text | 0 of 10 lost text | 0 of 9 lost text | nothing lost |
| text replaced in place (what the script does) | 0 of 8 lost text | 0 of 4 lost text | not run | nothing lost |

## Stored advisor blocks

The file holds 2 advisor blocks. With the advisor turned off (`CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1`),
0 of them were sent on resume.
