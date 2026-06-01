#!/usr/bin/env python3
"""
Fix Claude Code session JSONLs that fail with:
  400 messages: text content blocks must contain non-whitespace text

Cause (observed): extended-thinking turns serialize a synthetic leading
text block whose content is a single space " ". The Anthropic API rejects
whitespace-only text blocks, so any replay (resume, /compact, etc.) fails.

This script scans one or more .jsonl files, replaces whitespace-only text
in any message content block with "." (the smallest non-whitespace
placeholder that preserves message shape), and writes a .bak.<ts> backup
before mutating.

Usage:
    fix-empty-text-blocks.py FILE [FILE ...]
    fix-empty-text-blocks.py --all   # scan ~/.claude/projects/**/*.jsonl

Idempotent. Safe to re-run.
"""
import json, sys, glob, os, time, pathlib

PLACEHOLDER = "."

def fix_blocks(content):
    """Mutate content list in place; return count of fixes."""
    n = 0
    if not isinstance(content, list):
        return 0
    for blk in content:
        if isinstance(blk, dict) and blk.get("type") == "text":
            t = blk.get("text")
            if isinstance(t, str) and t.strip() == "":
                blk["text"] = PLACEHOLDER
                n += 1
    return n

def fix_file(path):
    with open(path) as f:
        lines = f.readlines()
    total = 0
    new_lines = []
    for line in lines:
        line_stripped = line.rstrip("\n")
        if not line_stripped:
            new_lines.append(line)
            continue
        try:
            rec = json.loads(line_stripped)
        except json.JSONDecodeError:
            new_lines.append(line)
            continue
        msg = rec.get("message", {})
        fixed = fix_blocks(msg.get("content"))
        if fixed:
            total += fixed
            new_lines.append(json.dumps(rec, ensure_ascii=False) + "\n")
        else:
            new_lines.append(line)
    if total == 0:
        return 0
    backup = f"{path}.bak.{int(time.time())}"
    os.rename(path, backup)
    with open(path, "w") as f:
        f.writelines(new_lines)
    print(f"  fixed {total} block(s); backup at {backup}")
    return total

def main(argv):
    if argv == ["--all"]:
        home = pathlib.Path.home()
        files = sorted(glob.glob(str(home / ".claude/projects/*/*.jsonl")))
    else:
        files = argv
    if not files:
        print(__doc__)
        sys.exit(1)
    grand = 0
    for fp in files:
        print(f"{fp}")
        grand += fix_file(fp)
    print(f"\nTotal fixes across {len(files)} file(s): {grand}")

if __name__ == "__main__":
    main(sys.argv[1:])
