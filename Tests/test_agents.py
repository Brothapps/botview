"""Lectura dels agents que no són Claude, amb fitxers d'exemple en el format real de cada eina."""
import os, sys
import hashlib, json, os, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collector as c
c.LANG = "ca"

def write(path, *rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in rows))

class Codex(unittest.TestCase):
    def test_session(self):
        def ev(sec, **p): return {"timestamp": "2026-12-26T10:00:%02dZ" % sec, "type": "event_msg", "payload": p}
        def item(sec, **i): return ev(sec, type="item_completed", item=i, started_at_ms=1798279200000 + sec * 1000 - 900, completed_at_ms=1798279200000 + sec * 1000)
        with tempfile.TemporaryDirectory() as d:
            f = d + "/rollout.jsonl"
            rows = [{"timestamp": "2026-12-26T10:00:00Z", "type": "session_meta", "payload": {"id": "01a29ba4-2826-7bd3-b3a0-3dc5f2605be8", "cwd": "/x/joc", "source": "vscode", "thread_source": "user"}},
                    ev(1, type="task_started"), item(2, type="UserMessage", id="u", content=[{"type": "text", "text": "publica OTA"}]),
                    item(5, type="CommandExecution", id="exec-1", command=["/bin/bash", "-lc", "cd /x/joc && bash scripts/publish-update.sh prod"], exit_code=0, aggregated_output="Update published"),
                    item(6, type="FileChange", id="exec-2", changes={"/x/joc/a.ts": {}}, status="completed")]
            write(f, *rows)
            t = c.Codex(f); t.poll()
            self.assertEqual(t.sid, "c2605be8"); self.assertFalse(t.child); self.assertTrue(t.busy)
            self.assertEqual([s["k"] for s in t.prompts[0]["steps"]], ["pub", "edit"])
            self.assertEqual(t.prompts[0]["steps"][0]["text"], "bash scripts/publish-update.sh prod")
            self.assertEqual([(r["kind"], r["status"], r["project"]) for r in t.releases.values()], [("ota", "ok", "joc")])
            with open(f, "a") as h: h.write(json.dumps(ev(9, type="task_complete", last_agent_message="**Fet**")) + "\n")
            t.poll()
            self.assertFalse(t.busy); self.assertEqual(t.prompts[0]["said"], "Fet"); self.assertTrue(t.prompts[0]["end"])

class Gemini(unittest.TestCase):
    def test_session(self):
        with tempfile.TemporaryDirectory() as d:
            f = d + "/tmp/" + hashlib.sha256(c.HOME.encode()).hexdigest() + "/chats/session-2026-12-26T10-00-abcd1234.json"
            msgs = [{"id": "1", "timestamp": "2026-12-26T10:00:00.000Z", "type": "user", "content": "arregla el menú"},
                    {"id": "2", "timestamp": "2026-12-26T10:00:04.000Z", "type": "gemini", "content": "", "toolCalls": [
                        {"id": "read-1", "name": "read_file", "args": {"file_path": "/x/menu.ts"}, "status": "success", "timestamp": "2026-12-26T10:00:05.000Z"},
                        {"id": "run-2", "name": "run_shell_command", "args": {"command": "npm test"}, "status": "error", "timestamp": "2026-12-26T10:00:09.000Z"}]}]
            write(f, {"sessionId": "s", "startTime": "2026-12-26T10:00:00.000Z", "messages": msgs})
            t = c.Gemini(f); t.poll()
            self.assertEqual(t.cwd, c.HOME); self.assertTrue(t.busy)
            self.assertEqual([(s["k"], s["text"], s["bad"]) for s in t.prompts[0]["steps"]], [("read", "Llegeix menu.ts", False), ("run", "npm test", True)])
            write(f, {"sessionId": "s", "messages": msgs + [{"id": "3", "timestamp": "2026-12-26T10:00:12.000Z", "type": "gemini", "content": "Ja està."}]})
            os.utime(f, (1, 1)); t.poll()
            self.assertFalse(t.busy); self.assertEqual(len(t.prompts), 1); self.assertEqual(t.prompts[0]["said"], "Ja està.")

class Opencode(unittest.TestCase):
    def test_session(self):
        with tempfile.TemporaryDirectory() as d:
            f = d + "/session/global/ses_1.json"
            write(f, {"id": "ses_1", "directory": "/x/bot", "title": "Bot", "time": {"created": 1000, "updated": 9000}})
            write(d + "/message/ses_1/a.json", {"id": "m1", "role": "user", "time": {"created": 1000}})
            write(d + "/part/m1/p.json", {"id": "p1", "type": "text", "text": "executa el bot"})
            write(d + "/message/ses_1/b.json", {"id": "m2", "role": "assistant", "time": {"created": 2000, "completed": 9000}})
            write(d + "/part/m2/p.json", {"id": "p2", "type": "tool", "tool": "bash", "state": {"status": "completed", "input": {"command": "python bot.py", "description": "Engega el bot"}, "time": {"start": 2000, "end": 5000}}})
            t = c.Opencode(f); t.poll(); t.poll()
            self.assertEqual((t.title, len(t.prompts), t.prompts[0]["text"], t.busy), ("Bot", 1, "executa el bot", False))
            self.assertEqual([(s["k"], s["text"], s["end"] - s["t"]) for s in t.prompts[0]["steps"]], [("run", "Engega el bot", 3.0)])

class Processes(unittest.TestCase):
    def test_tools(self):
        def row(cmd, pp=1): return {"pp": pp, "age": 5, "cpu": 0, "mb": 1, "c": cmd}
        rows = {10: row("node /usr/local/bin/gemini"), 11: row("node /usr/local/bin/gemini", 10), 12: row("/a/bin/cursor-agent --x"), 13: row("grep codex"), 14: row("vim gemini")}
        self.assertEqual(c.tool_processes(rows), {"gemini": [10], "cursor-agent": [12]})

if __name__ == "__main__": unittest.main()
