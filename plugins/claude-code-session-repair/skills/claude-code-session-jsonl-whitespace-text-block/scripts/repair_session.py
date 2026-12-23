#!/usr/bin/env python3
"""
Repair a Claude Code session file that makes every request fail with

    400 messages: text content blocks must contain non-whitespace text

It replaces blank text with "." where the file holds it. With --id it also
handles an orphan server tool call (the "unexpected tool_use_id ... in
advisor_tool_result blocks" error): both halves are replaced with a short note.

No line is ever added or removed, so the links between lines stay as they were.
A copy of the file is saved next to it before anything is changed.

Usage (quit the stuck session first):
    python3 repair_session.py SESSION.jsonl
    python3 repair_session.py --check SESSION.jsonl          # report, change nothing
    python3 repair_session.py SESSION.jsonl --id srvtoolu_…  # also the server tool call
    python3 repair_session.py --all [--check]                # every session file

Exit 0  the file is clean (repaired now, or nothing to repair)
     1  --check found something to repair
     2  could not check: no file, not a session file, unreadable lines, no
        permission to write, or the file changed while it was being read
"""
import argparse
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time

PLACEHOLDER = "."
REMOVED = "(server tool call removed to repair this session)"


def blank(value):
    return isinstance(value, str) and not value.strip()


def fix_text_blocks(blocks):
    """Fix blank text blocks in place, including inside tool results. Returns how many."""
    fixed = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and blank(block.get("text")):
            block["text"] = PLACEHOLDER
            fixed += 1
        elif block.get("type") == "tool_result" and isinstance(block.get("content"), list):
            fixed += fix_text_blocks(block["content"])
    return fixed


def fix_record(record, ids):
    """Fix one line's message. Returns (blank texts fixed, server tool ids found)."""
    message = record.get("message")
    if record.get("type") not in ("user", "assistant") or not isinstance(message, dict):
        return 0, []
    content = message.get("content")
    if isinstance(content, str):
        if blank(content):
            message["content"] = PLACEHOLDER
            return 1, []
        return 0, []
    if not isinstance(content, list):
        return 0, []
    found = []
    for i, block in enumerate(content):
        if not isinstance(block, dict):
            continue
        kind = str(block.get("type"))
        ident = (block.get("id") if kind == "server_tool_use"
                 else block.get("tool_use_id") if kind.endswith("_tool_result") else None)
        if ident in ids:
            content[i] = {"type": "text", "text": REMOVED}
            found.append(ident)
    return fix_text_blocks(content), found


def encode(record):
    text = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:  # half of a surrogate pair: keep it escaped
        return json.dumps(record, separators=(",", ":")).encode("ascii")


def scan(data, ids):
    """(new bytes, blank texts, server tool ids found, unreadable line numbers, message lines)"""
    out, blanks, found, unreadable, messages = [], 0, [], [], 0
    for number, raw in enumerate(data.split(b"\n"), 1):
        out.append(raw)
        if not raw.strip():
            continue
        try:
            record = json.loads(raw.decode("utf-8"))
            if not isinstance(record, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            unreadable.append(number)
            continue
        messages += record.get("type") in ("user", "assistant")
        fixed, here = fix_record(record, ids)
        if fixed or here:
            out[-1] = encode(record) + (b"\r" if raw.endswith(b"\r") else b"")
            blanks += fixed
            found += here
    return b"\n".join(out), blanks, found, unreadable, messages


def backup(path):
    stamp, n = int(time.time()), 0
    while True:
        target = path.with_name(f"{path.name}.bak.{stamp}" + (f".{n}" if n else ""))
        if not target.exists():
            shutil.copy2(path, target)
            return target
        n += 1


def repair(path, ids, check_only):
    """Returns the exit code for one file, or None if it holds no messages."""
    try:
        # Follow a link: replacing the link itself would leave the real file broken.
        return repair_file(path.resolve(), ids, check_only)
    except OSError as exc:  # no permission, disk full
        print(f"{path}: could not repair: {exc.strerror}. The session file was not changed.")
        return 2


def repair_file(path, ids, check_only):
    try:
        before = path.stat()
        data = path.read_bytes()
    except OSError as exc:
        print(f"{path}: could not check: {exc.strerror}")
        return 2
    new, blanks, found, unreadable, messages = scan(data, ids)
    if not messages and not unreadable:
        return None
    missing = [i for i in ids if i not in found]
    if missing:
        print(f"{path}: could not check: no server tool block with id {', '.join(missing)}. "
              "Nothing was changed.")
        return 2
    if unreadable:
        print(f"{path}: line(s) {', '.join(map(str, unreadable[:10]))} are not readable JSON and "
              "are left as they are")
    what = f"{blanks} blank text(s), {len(found)} server tool block(s)"
    if new == data:
        print(f"{path}: nothing to repair")
        return 2 if unreadable else 0
    if check_only:
        print(f"{path}: found {what}. Nothing was changed.")
        return 2 if unreadable else 1
    saved = backup(path)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        shutil.copymode(path, temp)
        again = scan(pathlib.Path(temp).read_bytes(), ids)
        if again[1] or again[2] or again[4] != messages:
            print(f"{path}: could not check: the repaired copy did not verify. Nothing was changed.")
            return 2
        now = path.stat()
        if (now.st_size, now.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            print(f"{path}: the file changed while it was being read. Quit that session and run "
                  "this again. Nothing was changed.")
            return 2
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print(f"{path}: repaired {what}. Copy of the old file: {saved}")
    return 2 if unreadable else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="session .jsonl files")
    ap.add_argument("--check", action="store_true", help="report only")
    ap.add_argument("--all", action="store_true", help="every file under the config folder")
    ap.add_argument("--id", action="append", default=[], help="server tool id from the error")
    args = ap.parse_args(argv)
    if args.all == bool(args.files) or (args.all and args.id):
        ap.print_usage()
        print("give session files, or --all (without --id)")
        return 2
    if args.all:
        config = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
        files = sorted(config.glob("projects/*/*.jsonl"))
        if not files:
            print(f"could not check: no session files under {config / 'projects'}")
            return 2
    else:
        files = [pathlib.Path(f).expanduser() for f in args.files]
    codes = []
    for path in files:
        code = repair(path, args.id, args.check)
        if code is None:
            word = "skipped" if args.all else "could not check"
            print(f"{path}: {word}: no user or assistant lines")
            code = None if args.all else 2
        codes.append(code)
    codes = [c for c in codes if c is not None]
    if not codes:
        print("could not check: none of the files holds a message")
        return 2
    if len(codes) > 1:
        print(f"\n{len(codes)} files: {codes.count(1)} need repair, {codes.count(2)} could not be checked")
    return 2 if 2 in codes else max(codes)


if __name__ == "__main__":
    sys.exit(main())
