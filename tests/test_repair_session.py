"""repair_session.py on made-up session files."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = (ROOT / "plugins/claude-code-session-repair/skills/"
          "claude-code-session-jsonl-whitespace-text-block/scripts/repair_session.py")
SID = "srvtoolu_" + "0" * 24


def line(uuid, parent, role, content, mid=None):
    message = {"role": role, "content": content}
    if mid:
        message["id"] = mid
    return {"type": role, "uuid": uuid, "parentUuid": parent, "message": message}


def text(value):
    return {"type": "text", "text": value}


def session():
    return [
        {"type": "queue-operation", "operation": "enqueue"},
        line("a", None, "user", "hello"),
        line("b", "a", "assistant", [text(" ")], "msg_1"),
        line("c", "b", "assistant", [{"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {}}], "msg_1"),
        line("d", "c", "user", [{"type": "tool_result", "tool_use_id": "toolu_1",
                                 "content": [text("\n\n")]}]),
        line("e", "d", "user", "   "),
        line("f", "e", "assistant", [{"type": "server_tool_use", "id": SID, "name": "advisor", "input": {}}], "msg_2"),
        line("g", "f", "assistant", [{"type": "advisor_tool_result", "tool_use_id": SID,
                                      "content": {"type": "advisor_result", "text": "advice"}}], "msg_2"),
        dict(line("h", "g", "assistant", [text("done")], "msg_2"), toolUseResult={"content": [text(" ")]}),
    ]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.file = self.dir / "s.jsonl"
        self.write(session())

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, records, tail=""):
        self.file.write_text("".join(json.dumps(r) + "\n" for r in records) + tail)

    def run_(self, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              env=dict(os.environ, **(env or {})))

    def records(self):
        return [json.loads(x) for x in self.file.read_text().splitlines()]

    def backups(self):
        return sorted(self.dir.glob("s.jsonl.bak*"))


class Blank(Base):
    def test_repairs_every_blank_text_and_nothing_else(self):
        before = self.file.read_bytes()
        r = self.run_(str(self.file))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = self.records()
        self.assertEqual(got[2]["message"]["content"], [text(".")])
        self.assertEqual(got[4]["message"]["content"][0]["content"], [text(".")])
        self.assertEqual(got[5]["message"]["content"], ".")
        self.assertEqual(got[8]["toolUseResult"], {"content": [text(" ")]})
        self.assertEqual(got[6]["message"]["content"][0]["type"], "server_tool_use")
        self.assertEqual([x.get("parentUuid") for x in got], [x.get("parentUuid") for x in session()])
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.backups()[0].read_bytes(), before)

    def test_untouched_lines_stay_byte_for_byte(self):
        before = self.file.read_bytes().split(b"\n")
        self.run_(str(self.file))
        after = self.file.read_bytes().split(b"\n")
        changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        self.assertEqual((len(before), changed), (len(after), [2, 4, 5]))

    def test_second_run_changes_nothing(self):
        self.run_(str(self.file))
        once = self.file.read_bytes()
        r = self.run_(str(self.file))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.file.read_bytes(), once)
        self.assertEqual(len(self.backups()), 1)

    def test_check_reports_and_writes_nothing(self):
        before = self.file.read_bytes()
        r = self.run_("--check", str(self.file))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("3", r.stdout)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.backups(), [])

    def test_a_link_is_followed_not_replaced(self):
        link = self.dir / "link.jsonl"
        link.symlink_to(self.file)
        r = self.run_(str(link))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.records()[2]["message"]["content"], [text(".")])

    def test_keeps_file_permissions(self):
        os.chmod(self.file, 0o600)
        self.run_(str(self.file))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_a_half_surrogate_does_not_break_the_write(self):
        self.file.write_text('{"type":"user","message":{"role":"user","content":'
                             '[{"type":"text","text":" "},{"type":"text","text":"\\ud800"}]}}\n')
        r = self.run_(str(self.file))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.records()[0]["message"]["content"][0], text("."))


class ServerTool(Base):
    def test_replaces_both_halves_in_place(self):
        r = self.run_(str(self.file), "--id", SID)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = self.records()
        self.assertEqual(len(got), len(session()))
        for i in (6, 7):
            self.assertEqual([b["type"] for b in got[i]["message"]["content"]], ["text"])
            self.assertTrue(got[i]["message"]["content"][0]["text"].strip())
        self.assertEqual([x.get("parentUuid") for x in got], [x.get("parentUuid") for x in session()])
        self.assertNotIn(SID, self.file.read_text())

    def test_unknown_id_writes_nothing(self):
        before = self.file.read_bytes()
        r = self.run_(str(self.file), "--id", "srvtoolu_nope")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.file.read_bytes(), before)


class CouldNotCheck(Base):
    def test_missing_file(self):
        self.assertEqual(self.run_(str(self.dir / "none.jsonl")).returncode, 2)

    def test_empty_file(self):
        self.file.write_text("")
        self.assertEqual(self.run_(str(self.file)).returncode, 2)

    def test_not_a_session_file(self):
        self.file.write_text("hello\n")
        r = self.run_(str(self.file))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.file.read_text(), "hello\n")

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_folder_it_cannot_write_to(self):
        before = self.file.read_bytes()
        os.chmod(self.dir, 0o555)
        try:
            r = self.run_(str(self.file))
        finally:
            os.chmod(self.dir, 0o755)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.file.read_bytes(), before)

    def test_no_argument(self):
        self.assertEqual(self.run_().returncode, 2)

    def test_cut_off_last_line_is_kept_and_reported(self):
        self.write(session(), tail='{"type":"assist')
        r = self.run_(str(self.file))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertTrue(self.file.read_text().endswith('{"type":"assist'))
        self.assertIn('"."', self.file.read_text())
        r = self.run_("--check", str(self.file))
        self.assertEqual(r.returncode, 2)

    def test_all_with_no_sessions(self):
        self.assertEqual(self.run_("--all", env={"HOME": str(self.dir),
                                                 "CLAUDE_CONFIG_DIR": str(self.dir / "cfg")}).returncode, 2)

    def test_all_skips_files_with_no_messages(self):
        project = self.dir / "cfg/projects/p"
        project.mkdir(parents=True)
        (project / "s.jsonl").write_bytes(self.file.read_bytes())
        (project / "empty.jsonl").write_text("")
        (project / "notes.jsonl").write_text('{"type":"queue-operation"}\n')
        r = self.run_("--all", env={"HOME": str(self.dir), "CLAUDE_CONFIG_DIR": str(self.dir / "cfg")})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("skipped", r.stdout)

    def test_all_reads_the_config_folder(self):
        project = self.dir / "cfg/projects/p"
        project.mkdir(parents=True)
        (project / "s.jsonl").write_bytes(self.file.read_bytes())
        r = self.run_("--all", "--check", env={"HOME": str(self.dir),
                                               "CLAUDE_CONFIG_DIR": str(self.dir / "cfg")})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
