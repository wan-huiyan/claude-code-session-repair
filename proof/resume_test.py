#!/usr/bin/env python3
"""
What does `claude --resume` send after a session file is damaged or repaired?

Needs the `claude` command, but no login and no network: a small local server
stands in for the API. Everything happens in a throwaway folder with its own
config, and the folder is removed at the end. Your own sessions are not read.

THE SERVER IS A STAND-IN, NOT ANTHROPIC'S API. It refuses blank text with the
same error message. It shows what Claude Code sends; it cannot show what the
real API accepts.

Usage:  python3 proof/resume_test.py
Exit 0 = it ran and printed the tables. Exit 2 = could not check.
"""
import copy
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPAIR = (pathlib.Path(__file__).resolve().parent.parent / "plugins/claude-code-session-repair/skills/"
          "claude-code-session-jsonl-whitespace-text-block/scripts/repair_session.py")
ERROR = "messages: text content blocks must contain non-whitespace text"
LOG = []


def blank_text_in(content):
    if isinstance(content, str):
        return not content.strip()
    return any(isinstance(b, dict) and (
        (b.get("type") == "text" and not str(b.get("text")).strip())
        or (b.get("type") == "tool_result" and isinstance(b.get("content"), list) and blank_text_in(b["content"])))
        for b in content)


class Server(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._json(200, {})

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if "count_tokens" in self.path:
            return self._json(200, {"input_tokens": 10})
        messages = body.get("messages", [])
        LOG.append(messages)
        if any(m["role"] != "system" and blank_text_in(m["content"]) for m in messages):
            return self._json(400, {"type": "error", "error": {"type": "invalid_request_error", "message": ERROR}})
        last = messages[-1]["content"] if messages else ""
        said = last if isinstance(last, str) else " ".join(
            b.get("text", "") for b in last if b.get("type") == "text")
        is_result = not isinstance(last, str) and any(b.get("type") == "tool_result" for b in last)
        n = len(LOG)
        blocks = [{"type": "text", "text": f"reply-{n}"}]
        stop = "end_turn"
        if "USETOOL" in said and not is_result:
            target = re.search(r"USETOOL (\S+)", said).group(1)
            blocks.append({"type": "tool_use", "id": f"toolu_{n:024d}", "name": "Read",
                           "input": {"file_path": target}})
            stop = "tool_use"
        if "ADVISOR" in said:
            ident = f"srvtoolu_{n:024d}"
            blocks += [{"type": "server_tool_use", "id": ident, "name": "advisor", "input": {}},
                       {"type": "advisor_tool_result", "tool_use_id": ident,
                        "content": {"type": "advisor_result", "text": "advice"}},
                       {"type": "text", "text": f"after-advice-{n}"}]
        message = {"id": f"msg_{n:024d}", "type": "message", "role": "assistant", "model": body.get("model"),
                   "content": [], "stop_reason": None, "stop_sequence": None,
                   "usage": {"input_tokens": 1, "output_tokens": 1}}
        if not body.get("stream"):
            return self._json(200, dict(message, content=blocks, stop_reason=stop))
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()

        def event(name, **data):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(dict(type=name, **data))}\n\n".encode())

        event("message_start", message=message)
        for i, block in enumerate(blocks):
            if block["type"] == "text":
                event("content_block_start", index=i, content_block={"type": "text", "text": ""})
                event("content_block_delta", index=i, delta={"type": "text_delta", "text": block["text"]})
            elif block["type"] == "tool_use":
                event("content_block_start", index=i, content_block=dict(block, input={}))
                event("content_block_delta", index=i,
                      delta={"type": "input_json_delta", "partial_json": json.dumps(block["input"])})
            else:
                event("content_block_start", index=i, content_block=block)
            event("content_block_stop", index=i)
        event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": 1})
        event("message_stop")
        self.wfile.flush()


class CouldNotCheck(Exception):
    pass


class Lab:
    def __init__(self, root, port):
        self.config, self.work, home = root / "config", root / "work", root / "home"
        for folder in (self.config, self.work, home):
            folder.mkdir()
        (self.work / "note.txt").write_text("hello\n")
        self.claude_path = shutil.which("claude")
        if not self.claude_path:
            raise CouldNotCheck("the claude command is not installed")
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "CLAUDE_CONFIG_DIR": str(self.config),
                    "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}", "ANTHROPIC_API_KEY": "dummy",
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}

    def claude(self, *args):
        r = subprocess.run([self.claude_path, *args], cwd=self.work, env=self.env,
                           capture_output=True, text=True, timeout=90)
        return r.returncode, r.stdout, r.stdout + r.stderr

    def start(self):
        code, stdout, out = self.claude("-p", "turn-one alpha", "--output-format", "json")
        if code:
            raise CouldNotCheck(f"claude did not start a session: {out[:300]}")
        self.sid = json.loads(stdout)["session_id"]
        for prompt in (f"turn-two USETOOL {self.work}/note.txt", "turn-three ADVISOR", "turn-four delta"):
            self.claude("-p", prompt, "--resume", self.sid)
        self.file = next(self.config.glob(f"projects/*/{self.sid}.jsonl"))
        self.original = self.file.read_bytes()
        self.records = [json.loads(x) for x in self.original.decode().splitlines()]

    def write(self, records):
        self.file.write_text("".join(json.dumps(r) + "\n" for r in records))

    def resume(self):
        """(messages sent, output) for one more turn on the file as it is now."""
        before = len(LOG)
        out = self.claude("-p", "turn-five", "--resume", self.sid)[2]
        if len(LOG) == before:
            raise CouldNotCheck(f"resume sent no request: {out[:300]}")
        return LOG[before], out


def blocks(record):
    content = (record.get("message") or {}).get("content")
    return content if isinstance(content, list) else []


def texts(record):
    if record.get("type") not in ("user", "assistant"):
        return []
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return [content]
    return [b["text"] for b in blocks(record) if b.get("type") == "text"]


def sent_text(messages):
    out = []
    for m in messages:
        if m["role"] == "system":
            continue
        content = m["content"]
        out += [content] if isinstance(content, str) else [b.get("text", "") for b in content]
    return "\n".join(out)


def relink(records, drop):
    gone = {records[i]["uuid"]: records[i].get("parentUuid") for i in drop}

    def up(ident):
        while ident in gone:
            ident = gone[ident]
        return ident

    out = []
    for i, record in enumerate(records):
        if i not in drop:
            record = dict(record)
            for key in ("parentUuid", "leafUuid", "sourceToolAssistantUUID", "logicalParentUuid"):
                if record.get(key) in gone:
                    record[key] = up(record[key])
            out.append(record)
    return out


def run(lab):
    records = lab.records
    chain = [i for i, r in enumerate(records) if r.get("type") in ("user", "assistant")]
    lab.write(records)
    intact, _ = lab.resume()
    want = [t for i in chain for t in texts(records[i])]
    if not all(t in sent_text(intact) for t in want):
        raise CouldNotCheck("an undamaged session did not resend all its text, so nothing can be compared")
    version = lab.claude("--version")[1].strip()

    def line_with(predicate):
        return next(i for i in chain if predicate(records[i]))

    reply = line_with(lambda r: r["type"] == "assistant" and "reply-3" in texts(r))
    prompt = line_with(lambda r: "turn-three ADVISOR" in texts(r))
    result = line_with(lambda r: any(b.get("type") == "tool_result" for b in blocks(r)))

    def as_blank_block(rs):
        rs[reply]["message"]["content"] = [{"type": "text", "text": " "}]

    def beside_text(rs):
        rs[reply]["message"]["content"] = [{"type": "text", "text": " "}, {"type": "text", "text": "x"}]

    def blank_prompt(rs):
        rs[prompt]["message"]["content"] = " "

    def in_result(rs):
        rs[result]["message"]["content"][0]["content"] = [{"type": "text", "text": " "}]

    print(f"# What `claude --resume` sends\n\nClaude Code `{version}`. Output of `python3 proof/resume_test.py`.\n"
          "The API is a local stand-in (see the script): these rows show what Claude Code sends, and\n"
          "\"refused\" means the stand-in's copy of the blank-text rule, not Anthropic's server.\n")
    print("## Blank text placed in the file\n")
    print("| where the blank text is | sent to the API? | after `repair_session.py` |\n|---|---|---|")
    for label, damage in (("a reply block on its own line (how Claude Code stores blocks)", as_blank_block),
                          ("a reply block sharing its line with real text", beside_text),
                          ("a whole user prompt", blank_prompt),
                          ("inside a tool result", in_result)):
        damaged = copy.deepcopy(records)
        damage(damaged)
        lab.write(damaged)
        _, out = lab.resume()
        refused = ERROR in out
        lab.write(damaged)
        fix = subprocess.run([sys.executable, str(REPAIR), str(lab.file)], capture_output=True, text=True)
        _, out2 = lab.resume()
        after = "still refused" if ERROR in out2 else "resumes"
        if fix.returncode:
            after = f"repair exit {fix.returncode}"
        print(f"| {label} | {'yes: refused' if refused else 'no: left out, resumes'} | {after} |")

    def lost(rs, drop):
        lab.write(rs)
        messages, _ = lab.resume()
        have = sent_text(messages)
        return any(t not in have for i in chain if i not in drop for t in texts(records[i]))

    # A message is one user line, or all the reply lines that share one message id.
    groups, previous = [], None
    for i in chain:
        key = records[i]["message"].get("id") if records[i]["type"] == "assistant" else None
        if key and key == previous:
            groups[-1].add(i)
        else:
            groups.append({i})
        previous = key
    sizes = ([{i} for i in chain], groups, [a | b for a, b in zip(groups, groups[1:])])
    advisor = {i for i in chain if any(b.get("type") in ("server_tool_use", "advisor_tool_result")
                                       for b in blocks(records[i]))}
    print("\n## Removing lines instead\n")
    print(f"The session has {len(chain)} user and assistant lines in {len(groups)} messages. \"Lost\" means text "
          "from a line that\nwas NOT removed was missing from the next request.\n")
    print("| what was done | one line | one message | two neighbouring messages | the two advisor lines |")
    print("|---|---|---|---|---|")
    for label, change in (("lines removed, links left alone",
                           lambda d: [r for i, r in enumerate(records) if i not in d]),
                          ("lines removed, children pointed at the parent", lambda d: relink(records, d))):
        cells = [f"{sum(lost(change(d), d) for d in cases)} of {len(cases)} lost text" for cases in sizes]
        cells.append("lost text" if lost(change(advisor), advisor) else "nothing lost")
        print(f"| {label} | {' | '.join(cells)} |")
    replies = [i for i in chain if records[i]["type"] == "assistant"
               and all(b.get("type") != "tool_use" for b in blocks(records[i]))]

    def replaced(drop):
        rs = copy.deepcopy(records)
        for i in drop:
            rs[i]["message"]["content"] = [{"type": "text", "text": "(removed)"}]
        return rs

    text_groups = [g for g in groups if g <= set(replies)]
    bad = sum(lost(replaced(g), g) for g in text_groups)
    print(f"| text replaced in place (what the script does) | {sum(lost(replaced({i}), {i}) for i in replies)} of "
          f"{len(replies)} lost text | {bad} of {len(text_groups)} lost text | not run | "
          f"{'lost text' if lost(replaced(advisor), advisor) else 'nothing lost'} |")

    lab.write(records)
    lab.env["CLAUDE_CODE_DISABLE_ADVISOR_TOOL"] = "1"
    off, _ = lab.resume()
    stored = sum(b.get("type") in ("server_tool_use", "advisor_tool_result") for i in chain for b in blocks(records[i]))
    kinds = [b.get("type") for m in off if not isinstance(m["content"], str) for b in m["content"]]
    went = sum(k in ("server_tool_use", "advisor_tool_result") for k in kinds)
    print(f"\n## Stored advisor blocks\n\nThe file holds {stored} advisor blocks. With the advisor turned off "
          f"(`CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1`),\n{went} of them were sent on resume.")


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix="resume-test-") as tmp:
        try:
            lab = Lab(pathlib.Path(tmp).resolve(), server.server_port)
            lab.start()
            run(lab)
        except (CouldNotCheck, OSError, StopIteration, subprocess.TimeoutExpired) as exc:
            print(f"could not check: {exc}", file=sys.stderr)
            return 2
        finally:
            server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
