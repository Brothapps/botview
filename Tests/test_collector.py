import os, sys
import contextlib, io, json, os, subprocess, tempfile, unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collector as c
c.LANG = "ca"

class Releases(unittest.TestCase):
    def check(self, cmd, want): self.assertEqual(c.releases_in(cmd), want, cmd)
    def test_real(self):
        self.check("cd ~/apps/x && nice scripts/publish-update.sh prod --yes > $S/o.log 2>&1; echo $?", [("ota", "all")])
        self.check("if bash scripts/publish-update.sh prod --yes > a; then echo ok; fi", [("ota", "all")])
        self.check("eas submit -p ios --path $S/a.ipa 2>&1 | grep x", [("store", "ios")])
        self.check("npx eas-cli@latest build --platform android --local", [("build", "android")])
        self.check("nice xcodebuild -workspace *.xcworkspace -scheme A archive", [("build", "ios")])
        self.check("cd android && ./gradlew bundleRelease", [("build", "android")])
        self.check("A=1 LC_ALL=en_US.UTF-8 fastlane supply --package_name x", [("store", "android")])
        self.check("xcrun altool --upload-app -f a.ipa", [("store", "ios")])
    def test_mentions(self):
        for s in ["cat scripts/publish-update.sh", "ps -axo command | grep -E 'eas build|altool'", "ls fastlane/metadata", "which fastlane",
                  "cat > a.py <<'E'\nxcodebuild archive\nE\nls", "eas build:list -p ios", "xcodebuild -list", "xcodebuild test-without-building", "git log # x"]:
            self.check(s, [])
    def test_outcome(self):
        self.assertEqual(c.outcome("build", "** ARCHIVE SUCCEEDED **"), "ok")
        self.assertEqual(c.outcome("build", "BUILD FAILED"), "fail")
        self.assertEqual(c.outcome("ota", "hola"), "done")
        self.assertEqual(c.outcome("build", "BUILD SUCCESSFUL", True), "fail")
        self.assertEqual(c.outcome("store", "BUILD SUCCEEDED"), "done")
        self.assertEqual(c.outcome("store", "x", True, alone=False), "done")
    def test_chain(self):
        g = [{"kind": k, "platform": p} for k, p in (("build", "ios"), ("store", "ios"), ("build", "android"))]
        self.assertEqual(c.chain(g, [("build", "ios")]), ["running", "planned", "planned"])
        self.assertEqual(c.chain(g, [("store", "ios")]), ["done", "running", "planned"])
    def test_secrets(self):
        s = c.clean("token=abc123 i eyJhbGciOiJIUzI1NiIsInR5cCI6 i a1B2c3D4e5F6a1B2c3D4e5F6a1B2c3D4e5F6")
        for x in ("abc123", "eyJ", "a1B2"): self.assertNotIn(x, s)

class Projects(unittest.TestCase):
    def test_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/i.txt", "w") as f: f.write("notes\nles meves guies\n")
            self.assertLessEqual({"notes", "les meves guies"}, c.ignored(d + "/i.txt")); self.assertEqual(c.ignored(d + "/no.txt"), set())

class Waiting(unittest.TestCase):
    def test_needs_you(self):
        for x in ["Fet.\n\nVols que ho pugi a GitHub?", "Ja està a punt.\n\n**Em falten dues coses teves:** la clau i el permís.\n\nMentrestant continuo.",
                  "Two options.\n\nWhich one do you prefer?", "Necesito que me digas el nombre.",
                  "C'est prêt.\n\nVoulez-vous que je le publie ?", "J’ai besoin de votre clé.", "Il me manque deux choses de votre part : la clé et l'accès.\n\nJe continue.", "Dites-moi quelle version garder.", "Veuillez confirmer le nom.", "J'attends votre réponse.",
                  "Fertig.\n\nSoll ich es hochladen?", "Ich brauche noch deinen Schlüssel.", "Mir fehlen zwei Dinge von dir: Schlüssel und Freigabe.", "Sag mir, welche Farbe du willst.", "Gib mir Bescheid, ob ich weitermachen soll.", "Bitte bestätige den Namen.", "Ich warte auf deine Antwort.",
                  "完了しました。\n\nGitHubにプッシュしますか？", "進めてもよろしいですか。", "どちらにするか教えてください。", "使いたい名前を教えてください。", "色を選んでください。", "返答をお待ちしています。"]: self.assertTrue(c.question(x), x)
    def test_only_finished(self):
        for x in ["Fet i pujat.", "L'OTA és a prod. Prova-ho al dispositiu si vols.", "Què ha canviat?\n\nEl botó ja funciona.", "Mira https://x.cat/a?b=1", "", None,
                  "Fet:\n\n```\nwhat?\n```", "If you want, try it on a device.", "Si vols, puc fer també la versió fosca.", "Va lent. Espero que acabi sola.",
                  "C'est publié. Testez-le sur l'appareil si vous voulez.", "Qu'est-ce qui change ?\n\nLe bouton marche.", "Si besoin, je peux aussi faire la version sombre.", "J'ai besoin de relancer le build, je continue.",
                  "Erledigt. Probier es auf dem Gerät, wenn du magst.", "Ich brauche dafür nur noch einen Build.", "Was ist neu?\n\nDer Knopf geht wieder.", "Sag Bescheid, wenn etwas fehlt.",
                  "完了しました。よければ端末で試してみてください。", "何が変わりましたか。\n\nボタンが動くようになりました。", "何かあれば教えてください。", "必要ならダーク版も作れます。"]: self.assertIsNone(c.question(x), x)
    def test_shows_the_question(self): self.assertEqual(c.question("Llarg.\n\nVols **que** segueixi?"), "Vols que segueixi?")

class Terminal(unittest.TestCase):
    def test_terminal_of(self):
        rows = {9: {"pp": 8, "tty": "ttys004", "c": "claude"}, 8: {"pp": 7, "tty": "ttys004", "c": "-bash"},
                7: {"pp": 1, "tty": "??", "c": "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"},
                5: {"pp": 4, "tty": "ttys001", "c": "claude"}, 4: {"pp": 1, "tty": "??", "c": "/Applications/Visual Studio Code.app/Contents/MacOS/Electron ."},
                3: {"pp": 7, "tty": "??", "c": "claude"}, 2: {"pp": 2, "tty": "ttys002", "c": "claude"}}
        self.assertEqual(c.terminal_of(9, rows), {"tty": "ttys004", "app": "Terminal"})
        self.assertEqual(c.terminal_of(5, rows), {"tty": "ttys001", "app": "Visual Studio Code"})
        for pid in (3, 2, 99): self.assertIsNone(c.terminal_of(pid, rows))
    def test_read_ps(self):
        me = c.read_ps()[os.getpid()]
        self.assertIn("ython", me["c"]); self.assertIn("tty", me)

class Devices(unittest.TestCase):
    def test_devices(self):
        s = {"updated": 100, "events": [{"at": 1, "dev": "s9", "text": "hola"}], "stats": {"Pau": {"s9": {"turns": 1}}}, "devices": {"s9": {
            "name": "Galaxy S9", "online": True, "temp": 30, "hist": [], "perfHist": [[n, n] for n in range(200)],
            "lease": {"who": "Nom vell", "sid": "aaaaaaaa-1", "task": "token=abc123", "since": 1, "until": 9},
            "queue": [{"who": "Berta", "task": "t", "min": 5, "asked": 2}, {"who": "Algú", "task": "t", "min": 5, "asked": 3}]}},
            "sims": {"ios-sim": {"name": "Simulador d'iPhone", "up": False, "udid": "secret", "queue": [], "lease": {"who": "Berta", "task": "token=abc123", "since": 1, "until": 9, "ready": False}}}}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json"); self.assertIsNone(c.devices([], p))
            open(p, "w").write("{}"); self.assertIsNone(c.devices([], p))
            json.dump(s, open(p, "w")); r = c.devices([{"id": "aaaaaaaa", "name": "Anna"}, {"id": "bbbbbbbb", "name": "Berta"}], p)
        x = r["list"][0]
        self.assertEqual([x["lease"]["aid"]] + [q["aid"] for q in x["queue"]], ["aaaaaaaa", "bbbbbbbb", None])
        self.assertNotIn("abc123", x["lease"]["task"]); self.assertLessEqual(len(x["perf"]), 90); self.assertEqual(x["perf"][-1], [199, 199])
        y = r["list"][1]; self.assertEqual((y["id"], y["sim"], y["lease"]["aid"], y["lease"]["ready"]), ("ios-sim", True, "bbbbbbbb", False)); self.assertNotIn("abc123", str(y)); self.assertNotIn("secret", str(y))

class Language(unittest.TestCase):
    def tearDown(self): c.LANG = "ca"
    def test_every_language(self):
        want = {"ca": "Edita a.ts i 2 més", "es": "Edita a.ts y 2 más", "en": "Edit a.ts and 2 more", "fr": "Modifie a.ts et 2 de plus", "de": "Bearbeitet a.ts und 2 weitere", "ja": "a.tsほか2件を編集"}
        for c.LANG, s in want.items(): self.assertEqual(c.tr("Edita {0} i {1} més", "a.ts", 2), s)
    def test_values_stay(self):
        c.LANG = "de"; self.assertEqual(c.tr("Llegeix {0}", r"{1} \1.ts"), r"Liest {1} \1.ts")
    def test_device_text(self):
        c.LANG = "de"
        self.assertEqual(c.device_text("Torn per a Botiga: Mira {0}: tot (15 min)"), "Termin für Botiga: Mira {0}: tot (15 min)")
        self.assertEqual(c.device_text("No s'ha pogut engegar: ha trigat massa a arrencar"), "Start fehlgeschlagen: hat zu lange gebraucht")
        self.assertEqual(c.device_text("Una frase nova"), "Una frase nova")
    def test_process_kind(self):
        for c.LANG, s in {"ca": "Enviament iOS", "de": "iOS-Einreichung"}.items(): self.assertEqual(c.process_kind("eas submit -p ios")[0], s)
        c.LANG = "ca"
        for cmd, s in {"eas update -p ios": "Publicació OTA", "eas submit": "Enviament", "./gradlew assembleRelease": "Build Android"}.items(): self.assertEqual(c.process_kind(cmd)[0], s)

class Conversation(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.jsonl")
            T = "2026-12-26T10:00:0%dZ"
            def w(*xs):
                with open(p, "a") as f:
                    for x in xs: f.write(json.dumps(x, separators=(",", ":")) + "\n")
            w({"type": "user", "timestamp": T % 0, "origin": {"kind": "human"}, "message": {"content": "primera"}},
              {"type": "assistant", "timestamp": T % 1, "message": {"content": [{"type": "tool_use", "id": "u1", "name": "Bash",
               "input": {"command": "eas build -p ios", "description": "Fa el build", "run_in_background": True}}]}},
              {"type": "user", "timestamp": T % 2, "message": {"content": [{"type": "tool_result", "tool_use_id": "u1", "content": "Command running in background with ID: b1"}]}},
              {"type": "queue-operation", "operation": "enqueue", "timestamp": T % 3, "content": "segona"})
            t = c.Transcript(p); t.poll()
            self.assertEqual([x["text"] for x in t.prompts], ["primera"])
            self.assertEqual(t.queue[0][0], "segona")
            step = t.prompts[0]["steps"][0]
            self.assertEqual((step["k"], step["text"], bool(step["end"])), ("pub", "Fa el build", True))
            self.assertEqual(next(iter(t.releases.values()))["task"], t.prompts[0]["n"])
            self.assertEqual([r["status"] for r in t.releases.values()], ["running"]); self.assertIn("u1", t.jobs)
            w({"type": "system", "subtype": "turn_duration", "timestamp": T % 4},
              {"type": "queue-operation", "operation": "enqueue", "timestamp": T % 5, "content":
               "<task-notification><tool-use-id>u1</tool-use-id><status>completed</status><summary>Build successfully finished</summary></task-notification>"},
              {"type": "queue-operation", "operation": "dequeue", "timestamp": T % 6})
            t.poll()
            self.assertTrue(t.prompts[0]["end"]); self.assertFalse(t.jobs)
            self.assertEqual([r["status"] for r in t.releases.values()], ["ok"])
            self.assertEqual(len(t.queue), 1)
            t.jobs["x"] = {"kind": "ordre", "t": 0, "probe": ["scripts/build.sh"]}
            t.prune(["bash scripts/build.sh"], 100); self.assertIn("x", t.jobs)
            t.prune(["altra cosa"], 100); self.assertNotIn("x", t.jobs)

class ProjectIcons(unittest.TestCase):
    def root(self, d, **files):
        for p, s in files.items(): os.makedirs(os.path.dirname(os.path.join(d, p)), exist_ok=True); Path(d, p).write_text(s)
        i = c.find_icon(d); return i and os.path.relpath(i, d)
    def test_found(self):
        for want, files in [("assets/logo-app.png", {"app.json": '{"expo":{"icon":"./assets/logo-app.png","plugins":[["n",{"icon":"./assets/notif.png"}]]}}', "assets/logo-app.png": "x", "assets/notif.png": "x", "assets/icon.png": "x"}),
                            ("assets/icon.png", {"app.config.ts": "plugins: [['n', { icon: './assets/android-notification.png' }]]", "assets/android-notification.png": "x", "assets/icon.png": "x"}),
                            ("ios/App/Images.xcassets/AppIcon.appiconset/big.png", {"ios/App/Images.xcassets/AppIcon.appiconset/big.png": "xxxx", "ios/App/Images.xcassets/AppIcon.appiconset/a.png": "x", "ios/App/Images.xcassets/AppIcon.appiconset/big-dark.png": "xxxxxxxx", "public/favicon.png": "x"}),
                            ("public/favicon.svg", {"package.json": "{}", "public/favicon.svg": "<svg/>", "src/icons/close/icon.png": "x"}),
                            (None, {"package.json": "{}", "src/components/icon.png": "x", "node_modules/a/assets/icon.png": "x"})]:
            with tempfile.TemporaryDirectory() as d: self.assertEqual(self.root(d, **files), want)
    def test_unsure(self):
        """Dues apps iguals d'importants: millor cap icona que la que no és."""
        with tempfile.TemporaryDirectory() as d: self.assertIsNone(self.root(d, **{"a/package.json": "{}", "b/package.json": "{}", "a/assets/icon.png": "x", "b/assets/icon.png": "x"}))
    def test_outside(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            Path(o, "x.png").write_text("x"); self.assertIsNone(self.root(d, **{"app.json": json.dumps({"expo": {"icon": o + "/x.png"}})}))
    def test_private_folders(self):
        """No es mira on macOS demanaria permís."""
        for x in ("/Documents/joc", "/Desktop/joc", "/Library/joc"): self.assertIsNone(c.icon_root("joc", c.HOME + x))

class Stream(unittest.TestCase):
    """Un Mac encallat fa que ps trigui massa: aquella foto es perd, però el recol·lector continua."""
    def test_slow_ps(self):
        class Stop(Exception): pass
        calls, waits = [], []
        def ps(*a, **k):
            calls.append(1)
            if len(calls) == 1: raise subprocess.TimeoutExpired("ps", 10)
            return real(*a, **k)
        def wait(s):
            waits.append(s)
            if len(waits) == 2: raise Stop
        class Small:
            def snapshot(self): return {"at": len(c.read_ps())}
        real, out, err = subprocess.run, io.StringIO(), io.StringIO()
        with mock.patch.object(c.subprocess, "run", ps), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(Stop): c.stream(Small(), wait)
        self.assertEqual(len(out.getvalue().splitlines()), 1); self.assertGreater(json.loads(out.getvalue())["at"], 0)
        self.assertIn("TimeoutExpired", err.getvalue()); self.assertEqual(waits, [c.TICK] * 2)
    def test_closed_app(self):
        """Si l'app ja no hi és, no s'hi ha de quedar."""
        class Small:
            def snapshot(self): return {}
        class Gone(io.StringIO):
            def write(self, s): raise BrokenPipeError
        with contextlib.redirect_stdout(Gone()), self.assertRaises(BrokenPipeError): c.stream(Small(), lambda s: None)

if __name__ == "__main__": unittest.main()
