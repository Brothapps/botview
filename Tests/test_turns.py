"""La cua de compilacions, amb processos de debò i una carpeta de prova."""
import json, os, shlex, shutil, signal, subprocess, sys, tempfile, time, unittest
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R)
import turns as t
T = os.path.join(R, "turns.py")

class Queue(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); self.log = self.d.name + "/log"; self.env = os.environ | {"BOTVIEW_TURNS": self.d.name + "/t", "BOTVIEW_BUILDS": "1"}; self.env.pop("BOTVIEW_TURN", None)
        t.DIR = self.env["BOTVIEW_TURNS"]
    def tearDown(self): self.d.cleanup()
    def go(self, s): return subprocess.Popen([sys.executable, T, "run", "--", "/bin/bash", "-c", s], env=self.env, stderr=subprocess.DEVNULL, start_new_session=True)
    def until(self, f):
        for _ in range(300):
            if f(): return True
            time.sleep(0.1)
        return False
    def test_one_at_a_time_in_order(self):
        l = []
        for n in "abc": l.append(self.go("echo +%s >> %s; sleep 1; echo -%s >> %s" % (n, self.log, n, self.log))); self.assertTrue(self.until(lambda: len(t.tickets()) + sum(p.poll() is not None for p in l) == len(l)))
        for p in l: self.assertEqual(p.wait(60), 0)
        with open(self.log) as f: self.assertEqual(f.read().split(), ["+a", "-a", "+b", "-b", "+c", "-c"])
        self.assertEqual(t.tickets(), [])
    def test_changing_the_order(self):
        """Arrossegar la cua: la que està en marxa no es mou, i la que arriba després va al final."""
        l = [self.go("until [ -e %s/go ]; do sleep .1; done" % self.d.name)]; self.assertTrue(self.until(lambda: any(x.get("since") for x in t.tickets())))
        for n in "abc": l.append(self.go("echo %s >> %s" % (n, self.log))); self.assertTrue(self.until(lambda: len(t.tickets()) == len(l)))
        run, a, b, c = [x["id"] for x in t.tickets()]
        self.assertEqual(t.order([c, "gone", run, a, c]), 0); self.assertEqual([x["id"] for x in t.tickets()], [run, c, a, b])
        l.append(self.go("echo d >> " + self.log)); self.assertTrue(self.until(lambda: len(t.tickets()) == 5)); self.assertEqual([x["id"] for x in t.tickets()][1:4], [c, a, b])
        open(self.d.name + "/go", "w").close()
        for p in l: self.assertEqual(p.wait(60), 0)
        with open(self.log) as f: self.assertEqual(f.read().split(), list("cabd"))
    def test_older_versions_keep_their_place(self):
        """Un torn d'una versió anterior no sap res de l'ordre: si se'l pogués avançar, tots dos s'esperarien per sempre."""
        os.makedirs(t.DIR); w = lambda i, **k: {"id": i} | k
        with open(t.DIR + "/.order", "w") as f: json.dump(["d", "old", "b"], f)
        self.assertEqual([x["id"] for x in t.arrange([w("a", since=1, moves=True), w("b", moves=True), w("old"), w("c", moves=True), w("d", moves=True)])], ["a", "d", "old", "b", "c"])
        with open(t.DIR + "/.order", "w") as f: f.write("broken")
        self.assertEqual(len(t.arrange([w("a"), w("b")])), 2)
    def test_stop(self):
        """Aturar un torn en marxa s'emporta tot el que ha obert, encara que s'hi resisteixi, i l'script no continua."""
        pids = self.d.name + "/pids"
        a = subprocess.Popen([sys.executable, T, "run", "--", "/bin/bash", "-c", "python3 -c 'import os;open(\"%s\",\"a\").write(str(os.getpid())+chr(10));import signal;signal.signal(15,signal.SIG_IGN);import time;time.sleep(300)' & sleep 300; echo segueix >> %s" % (pids, self.log)], env=self.env, stderr=subprocess.PIPE, text=True, start_new_session=True)
        self.assertTrue(self.until(lambda: os.path.exists(pids) and open(pids).read().strip())); kid = int(open(pids).read())
        b = subprocess.Popen([sys.executable, T, "run", "--", "/bin/bash", "-c", "echo b >> " + self.log], env=self.env, stderr=subprocess.PIPE, text=True); c = self.go("echo c >> " + self.log); self.assertTrue(self.until(lambda: len(t.tickets()) == 3))
        ids = [x["id"] for x in t.tickets()]; halt = lambda i: subprocess.run([sys.executable, T, "stop", i], env=self.env, timeout=30).returncode
        first = {x["pid"]: x["id"] for x in t.tickets()}; self.assertEqual(halt(first[b.pid]), 0); self.assertEqual(b.wait(10), 143); self.assertIn("by hand", b.stderr.read()); self.assertIsNone(a.poll())  # la que s'espera
        self.assertEqual(halt(first[a.pid]), 0); a.wait(10); self.assertIn("by hand", a.stderr.read()); self.assertRaises(ProcessLookupError, os.kill, kid, 0)
        self.assertEqual(c.wait(60), 0); self.assertEqual(open(self.log).read().split(), ["c"]); self.assertEqual(halt(ids[0]), 0); self.assertEqual([n for n in os.listdir(t.DIR) if "stopped" in n], [])
    def test_stop_only_what_is_shown(self):
        p = subprocess.Popen(["/bin/sleep", "60"]); now = int(time.time())
        try:
            self.assertEqual(t.stop("x%d-%d" % (p.pid, now)), 0); self.assertIsNone(p.poll())  # no és de cap mena coneguda
            import collector as c; old, c.process_kind = c.process_kind, lambda s: ("prova", None)
            try: self.assertEqual(t.stop("x%d-%d" % (p.pid, now - 500)), 0); self.assertIsNone(p.poll()); self.assertEqual(t.stop("x%d-%d" % (p.pid, now)), 0); self.assertEqual(p.wait(5), -15)  # un número reutilitzat no es toca
            finally: c.process_kind = old
            for s in ("", "x1-0", "1", "../x", "x-1"): self.assertEqual(t.stop(s), 0)
        finally: p.poll() is None and p.kill()
    def test_two_queues(self):
        """Una OTA no s'espera darrere d'una build, però sí darrere d'una altra OTA."""
        bin = self.d.name + "/eas"  # un «eas» de mentida, que només apunta què li demanen
        with open(bin, "w") as f: f.write("#!/bin/bash\necho +$2 >> %s; until [ -e %s/$2 ]; do sleep .1; done; echo -$2 >> %s\n" % (self.log, self.d.name, self.log))
        os.chmod(bin, 0o755); self.env["PATH"] = self.d.name + ":" + self.env["PATH"]; log = lambda: open(self.log).read().split() if os.path.exists(self.log) else []
        hold = "until [ -e %s/%s ]; do sleep .1; done" % (self.d.name, "go"); l = [self.go(hold)]; self.assertTrue(self.until(lambda: any(x.get("since") for x in t.tickets())))
        l.append(self.go("echo b2 >> " + self.log)); self.assertTrue(self.until(lambda: len(t.tickets()) == 2))
        for n in ("o1", "o2"): l.append(self.go("eas update " + n)); self.assertTrue(self.until(lambda: len(t.tickets()) == len(l)))
        self.assertTrue(self.until(lambda: log() == ["+o1"])); self.assertEqual([t.lane(x) for x in t.tickets()], ["build", "build", "ota", "ota"])
        open(self.d.name + "/o1", "w").close(); self.assertTrue(self.until(lambda: log() == ["+o1", "-o1", "+o2"]))  # la build segueix esperant
        for n in ("o2", "go"): open(self.d.name + "/" + n, "w").close()
        for p in l: self.assertEqual(p.wait(60), 0)
        self.assertEqual(sorted(log()), sorted(["+o1", "-o1", "+o2", "-o2", "b2"]))
    def test_lanes(self):
        os.makedirs(t.DIR); w = lambda i, q=None, **k: {"id": i, "moves": True} | ({"lane": q} if q else {}) | k; L, t.LIMIT = t.LIMIT, 2; yes, no = lambda: True, lambda: False
        l = [w("b1", "build", since=1), w("b2", "build", since=2), w("b3", "build"), w("o1", "ota"), w("o2", "ota")]
        self.assertTrue(t.may_start("o1", l, 999, no)); self.assertFalse(t.may_start("o2", l, 999, yes)); self.assertFalse(t.may_start("b3", l, 999, yes))
        self.assertTrue(t.may_start("b1", [w("o1", "ota", since=998), w("b1", "build")], 999, no))  # ni una build darrere d'una OTA
        self.assertFalse(t.may_start("b1", [w("old"), w("b1", "build")], 999, yes)); t.LIMIT = L  # una versió anterior fa cua amb les builds
        with open(t.DIR + "/.order", "w") as f: json.dump(["o2", "o1"], f)
        self.assertEqual([x["id"] for x in t.arrange([w("b1", "build"), {"id": "old"}, w("o1", "ota"), w("b2", "build"), w("o2", "ota")])], ["b1", "old", "o2", "b2", "o1"])
    def test_killed_owner_frees_the_turn(self):
        a = self.go("exec sleep 5"); self.assertTrue(self.until(lambda: any(x.get("since") for x in t.tickets())))
        b = self.go("exit 7"); self.assertTrue(self.until(lambda: len(t.tickets()) == 2)); os.kill(a.pid, signal.SIGKILL); a.wait(); self.assertEqual(b.wait(60), 7)
    def test_leaving_the_queue(self):
        a = self.go("exec sleep 30"); self.assertTrue(self.until(lambda: any(x.get("since") for x in t.tickets())))
        b = self.go("true"); self.assertTrue(self.until(lambda: len(t.tickets()) == 2)); time.sleep(1); b.terminate(); b.wait(30); self.assertTrue(self.until(lambda: len(t.tickets()) == 1))
        a.terminate(); self.assertEqual(a.wait(30), 143); self.assertEqual(t.tickets(), [])
    def test_without_a_place_to_queue(self):
        """Si no es pot fer cua, es compila igualment."""
        self.env["BOTVIEW_TURNS"] = "/dev/null/no"; self.assertEqual(self.go("exit 4").wait(60), 4)
    def test_inside_a_turn(self): self.assertEqual(self.go("%s %s run -- /bin/bash -c 'exit 3'" % (sys.executable, T)).wait(60), 3)
    def test_who_starts(self):
        w = lambda i: {"id": i, "asked": 0}; r = lambda i, s: w(i) | {"since": s}; L, t.LIMIT = t.LIMIT, 2
        yes, no = lambda: True, lambda: False
        self.assertTrue(t.may_start("a", [w("a")], 999, no)); self.assertFalse(t.may_start("b", [w("a"), w("b")], 999, yes))
        self.assertTrue(t.may_start("b", [r("a", 1), w("b")], 999, yes)); self.assertFalse(t.may_start("b", [r("a", 1), w("b")], 999, no)); self.assertFalse(t.may_start("b", [r("a", 990), w("b")], 999, yes))
        self.assertFalse(t.may_start("c", [r("a", 1), r("b", 1), w("c")], 999, yes)); t.LIMIT = L

class Hook(unittest.TestCase):
    def test_builds(self):
        for s in ("cd ~/apps/x && nice ./gradlew assembleRelease", "xcodebuild -scheme A archive", "npx expo export --platform ios", "eas build -p ios --local", "bash scripts/publish-update.sh prod", "./build.sh", "swift build -c release", "npm run build:android", "npx expo run:ios"): self.assertTrue(t.heavy(s), s)
    def test_the_rest(self):
        for s in ("ls build", "git commit -m 'gradlew assemble'", "cat build.sh", "eas build -p ios", "eas build:list", "xcodebuild -version", "grep -rn expo export.ts", "npx expo start", "tail -f release.log", "npm run lint", "./gradlew --stop"): self.assertFalse(t.heavy(s), s)
    def test_inside_scripts(self):
        """Els agents solen amagar la compilació dins d'un script amb qualsevol nom."""
        with tempfile.TemporaryDirectory() as d:
            for n, s in {"ship.sh": "#!/bin/bash\nbash $(dirname \"$0\")/two.sh a", "two.sh": "eas build -p android --local", "cloud.sh": "npx eas-cli build -p android --no-wait", "calm.sh": "# xcodebuild archive\necho hola\nbash calm.sh"}.items():
                with open(d + "/" + n, "w") as f: f.write(s)
            for s in ("bash %s/ship.sh > o.log 2>&1" % d, "S=%s; cd /x && nohup bash \"$S/ship.sh\" &" % d, "cd %s && ./ship.sh" % d): self.assertTrue(t.heavy(s, "/"), s)
            for s in ("bash %s/cloud.sh" % d, "cd %s && ./calm.sh" % d, "cat %s/ship.sh" % d, "bash -n %s/ship.sh" % d, "bash /no/hi/es.sh"): self.assertFalse(t.heavy(s, "/"), s)
            self.assertEqual(self.ask({"tool_name": "Bash", "cwd": d, "tool_input": {"command": "./ship.sh"}}).returncode, 2)
    def test_pace(self):
        import collector as c
        with tempfile.TemporaryDirectory() as d:
            w = lambda *l: open(d + "/.done", "w").write("\n".join(json.dumps(dict(cmd="./b.sh", cwd="/x", target=["mac"], at=at, s=s)) for at, s in l) + "\nbroken\n")
            old, t.DIR = t.DIR, d
            try:
                w((1, 100), (2, 300), (3, 200)); p = c.Pace(d + "/pace.json"); p.learn([]); x = dict(cmd="./b.sh", cwd="/x")
                self.assertEqual(p.turn(x, None, ["mac"]), 200); p.stamp = None; p.learn([]); self.assertEqual(len(p.d["took"]["/x|./b.sh"]), 3)  # it does not learn the same build twice
                self.assertEqual(c.Pace(d + "/pace.json").turn(x, None, []), 200)  # and remembers it next time
                r = lambda s, st="done", plat="ios": dict(id="p1-1", kind="build", platform=plat, project="joc", start=1000, end=1000 + s, status=st)
                p.learn([r(500), r(700), r(600), r(9, "done"), r(5000, "fail")]); self.assertEqual(p.of("joc", ["ios"]), 600)
                self.assertEqual(p.of("altre", ["ios"]), 600); self.assertEqual(p.of("joc", ["ios", "android"]), 600 + c.Pace.USUAL["android"])
            finally: t.DIR = old
    def test_remember(self):
        with tempfile.TemporaryDirectory() as d:
            for c in ("true", "false"): subprocess.run([sys.executable, t.__file__, "run", "--", "bash", "-c", c], env=os.environ | {"BOTVIEW_TURNS": d, "BOTVIEW_TURN": ""}, stderr=subprocess.DEVNULL)
            with open(d + "/.done") as f: self.assertEqual([json.loads(l)["cmd"] for l in f], ["true"])  # only the ones that went well
    def test_targets(self):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/build.sh", "w") as f: f.write("if [ $2 = ios ]; then xcodebuild archive; else ./gradlew bundleRelease; fi")
            with open(d + "/compila.sh", "w") as f: f.write('npx eas-cli build --platform "$1" --profile production --local')
            for s, want in (("bash %s/compila.sh ios" % d, {"ios"}), ("/bin/bash %s/compila.sh android > log" % d, {"android"}), ("/usr/bin/env bash -e %s/compila.sh ios" % d, {"ios"}), ("./gradlew assembleRelease", {"android"}), ("xcodebuild -scheme A archive", {"ios"}), ("xcodebuild -scheme A -destination platform=macOS build", {"mac"}), ("swift build", {"mac"}), ("bash scripts/publish-update.sh prod", {"ota"}),
                            ("eas build -p all --local", {"ios", "android"}), ("npx expo export -p web", {"web"}), ("bash %s/build.sh" % d, {"ios", "android"}), ("bash %s/build.sh joc android" % d, {"android"}), ("./no/hi/es/build.sh", {"?"}), ("ls", set())):
                self.assertEqual(t.targets(s, "/"), want, s)
    def test_github(self):
        """Publicar a GitHub té cua pròpia, encara que l'script també sàpiga compilar."""
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/build.sh", "w") as f: f.write("swift build -c release")
            with open(d + "/release.sh", "w") as f: f.write('r=$1; mode=${2:-}\nif [ "$mode" = --publish ]; then\n  if [ -z "$r" ]; then\n    echo no\n  fi\n  gh release create v1 a.dmg \\\n    --notes "x"\n  exit\nfi\n./build.sh\nif [ "$mode" = --dry ]; then echo prova; exit; fi\nxcrun notarytool submit a.dmg\n')
            with open(d + "/tot.sh", "w") as f: f.write("./build.sh\ngh release create v1 a.dmg")
            for s, want, lane in (("gh release create v1 a.dmg", {"github"}, "github"), ("gh -R a/b release upload v1 a.dmg", {"github"}, "github"), ("cd %s && ./release.sh app --publish" % d, {"github"}, "github"), ("cd %s; for a in x y; do (git -C $a push && ./release.sh $a --publish) & done; wait" % d, {"github"}, "github"),
                                  ("cd %s && ./release.sh app" % d, {"mac"}, "build"), ("cd %s && ./release.sh app --dry" % d, {"mac"}, "build"), ("cd %s && ./tot.sh" % d, {"mac", "github"}, "build"), ("gh release view v1", set(), "build"), ("gh pr create", set(), "build"), ("git push", set(), "build")):
                self.assertEqual(t.targets(s, "/"), want, s); self.assertEqual(t.lane_for(want), lane, s)
        self.assertEqual([t.lane_for(x) for x in (["ota"], ["github", "ota"], ["ios", "ota"], [])], ["ota", "ota", "build", "build"])
    def ask(self, d): return subprocess.run([R + "/turns-hook.sh"], input=json.dumps(d), capture_output=True, text=True)
    def test_every_tool(self):
        s = "cd /x && ./gradlew assembleRelease --x 'a b'"
        for d in ({"tool_name": "Bash", "session_id": "12345678-9", "tool_input": {"command": s}}, {"tool_name": "run_shell_command", "session_id": "1", "tool_input": {"command": s}},
                  {"toolName": "bash", "sessionId": "1", "toolArgs": json.dumps({"command": s})}, {"tool_name": "shell", "tool_input": {"command": ["bash", "-lc", s]}}):
            r = self.ask(d); self.assertEqual(r.returncode, 2, d); again = r.stderr.split("queue: ", 1)[1].strip()
            self.assertEqual(shlex.split(again)[-1], s); self.assertEqual(json.loads(r.stdout)["permissionDecision"], "deny"); self.assertIsNone(t.hook({"tool_name": "Bash", "tool_input": {"command": again}}))
    def test_lets_the_rest_through(self):
        for d in ({"tool_name": "Bash", "tool_input": {"command": "ls"}}, {"tool_name": "Edit", "tool_input": {"command": "./gradlew assembleRelease"}}, {"toolName": "bash", "toolArgs": "broken expo"}): r = self.ask(d); self.assertEqual((r.returncode, r.stdout), (0, ""), d)

class Switch(unittest.TestCase):
    def test_on_and_off(self):
        """Amb una carpeta d'usuari inventada: només toca el que és seu i ho deixa com estava."""
        with tempfile.TemporaryDirectory() as h:
            def w(p, s): os.makedirs(os.path.dirname(h + "/" + p), exist_ok=True); open(h + "/" + p, "w").write(s)
            theirs = {"model": "x", "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": []}], "Stop": []}}
            w(".claude/settings.json", json.dumps(theirs)); w(".codex/config.toml", "a=1"); w(".gemini/settings.json", "{ // comentari\n}"); w(".copilot/config.json", "{}"); w(".config/opencode/opencode.json", "{}")
            go = lambda m: subprocess.run([sys.executable, T, m], env=os.environ | {"HOME": h}, capture_output=True, text=True)
            read = lambda p: json.load(open(h + "/" + p))
            for _ in range(2): r = go("on"); self.assertEqual(r.stdout.strip(), "Claude Code, Codex, Copilot, opencode"); self.assertIn("Gemini: not changed", r.stderr)
            c = read(".claude/settings.json"); self.assertEqual(len(c["hooks"]["PreToolUse"]), 2); self.assertEqual(c["model"], "x"); self.assertEqual(open(h + "/.gemini/settings.json").read(), "{ // comentari\n}")
            cmd = read(".codex/hooks.json")["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            self.assertEqual(subprocess.run(["/bin/sh", "-c", cmd], input='{"tool_name":"Bash","tool_input":{"command":"./gradlew assembleRelease"}}', capture_output=True, text=True).returncode, 2)
            js = h + "/.config/opencode/plugin/botview-turns.js"; node = shutil.which("node")
            if node:
                x = "import(%s).then(async m=>{const p=await m.BotviewTurns();for(const c of ['ls','./gradlew assembleRelease'])try{await p['tool.execute.before']({tool:'bash',sessionID:'s'},{args:{command:c}});console.log('ok')}catch(e){console.log(e.message.slice(0,6))}})" % json.dumps("file://" + os.path.realpath(js))
                self.assertEqual(subprocess.run([node, "-e", x], capture_output=True, text=True).stdout.split(), ["ok", "Builds"])
            go("off"); self.assertEqual(read(".claude/settings.json"), theirs); self.assertFalse(any(os.path.exists(h + p) for p in ("/.codex/hooks.json", "/.copilot/hooks/botview.json", "/.config/opencode/plugin/botview-turns.js")))
            self.assertEqual(subprocess.run(["/bin/sh", "-c", cmd], input="{}", capture_output=True, text=True).returncode, 0)

if __name__ == "__main__": unittest.main()
