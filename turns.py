#!/usr/bin/env python3
"""Turns for heavy work, so that several agents do not build at the same time and choke the Mac.

    turns.py run -- ./gradlew assembleRelease      waits for its turn, runs it, and returns its exit code
    turns.py list                                  who is running and who is waiting, in each queue
    turns.py order ID ID…                          changes who goes next among those waiting (what dragging does in Botview)
    turns.py stop ID                               stops a turn, waiting or running, with everything it started (Botview asks first)
    turns.py on | off                              makes Claude Code, Codex, Gemini, Copilot and opencode send their builds here
    turns.py hook                                  what those tools call before each command (through turns-hook.sh, which is faster)

There are three queues, for builds, OTA updates and GitHub releases, so something short never waits behind a long build.
In each one, the first always goes ahead. A second one joins only when the Mac has room for it (BOTVIEW_BUILDS changes the limit).
There is no server: each turn is a locked file, so it ends by itself if its owner finishes, crashes or is closed."""
import fcntl, json, os, re, shlex, shutil, signal, subprocess, sys, time

# In /tmp because agents with a sandbox, such as Codex, can write there and hardly anywhere else
DIR = os.environ.get("BOTVIEW_TURNS") or "/tmp/botview-turns-%d" % os.getuid()
LIMIT = max(1, int(os.environ.get("BOTVIEW_BUILDS") or 2))
SETTLE = 60  # seconds before the load of a build that has just started can be trusted

def alive(path):
    """A turn is alive while its owner holds the lock. This survives crashes and reused process numbers."""
    try:
        with open(path) as f:
            try: fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB); os.unlink(path); return None
            except BlockingIOError: return json.load(f)
    except (OSError, ValueError): return None

def lane(t):
    """Which queue a turn is in. Turns asked for by an older version say nothing and wait with the builds, as they expect."""
    return t.get("lane") or "build"

def lane_for(what):
    """A command that also builds waits with the builds."""
    return "build" if not what or set(what) - {"ota", "github"} else "ota" if "ota" in what else "github"

def arrange(l):
    """Puts the waiting turns in the order chosen by hand; the ones that came later go last. Only those that know about it
    move: a build queued by an older version goes by its number, so it keeps its place and nobody waits for each other."""
    try:
        with open(os.path.join(DIR, ".order")) as f: chosen = {x: i for i, x in enumerate(json.load(f))}
    except (OSError, ValueError, TypeError): return l
    out = list(l)
    for q in {lane(t) for t in l}:  # each queue on its own, so moving an update never moves a build
        free = [i for i, t in enumerate(l) if lane(t) == q and t.get("moves") and not t.get("since")]
        for i, t in zip(free, sorted((l[i] for i in free), key=lambda t: chosen.get(t["id"], len(chosen)))): out[i] = t
    return out

def order(ids):
    """Remembers a new order for the turns that are still waiting."""
    try:
        with open(os.path.join(DIR, ".lock"), "w") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX); there = [t["id"] for t in tickets() if t.get("moves") and not t.get("since")]
            new = [i for i in dict.fromkeys(ids) if i in there]; path = os.path.join(DIR, ".order")
            with open(path + ".new", "w") as f: json.dump(new + [i for i in there if i not in new], f)
            os.replace(path + ".new", path)
    except OSError as e: print(e, file=sys.stderr); return 1
    return 0

def tickets():
    """Every living turn, in the order they were asked for or the one chosen by hand."""
    try:
        if os.lstat(DIR).st_uid != os.getuid(): return []  # /tmp is shared: somebody else's folder is not to be trusted
        names = sorted(n for n in os.listdir(DIR) if n.endswith(".json") and n[0] != ".")
    except OSError: return []
    return arrange([t | {"id": n[:-5]} for n, t in ((n, alive(os.path.join(DIR, n))) for n in names) if t])

def room():
    """Whether the Mac can take one more build next to the one it has."""
    try: calm = int(subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True, timeout=5).stdout or 1) < 2
    except (OSError, ValueError, subprocess.SubprocessError): calm = True
    return calm and os.getloadavg()[0] < (os.cpu_count() or 4) * 1.5

def same(me, all_):
    """The turns in the same queue as this one."""
    q = next((lane(t) for t in all_ if t["id"] == me), None); return [t for t in all_ if lane(t) == q]

def may_start(me, all_, now, fits=room):
    """First come, first served, looking only at its own queue. The first one never waits for the load, so the queue always moves."""
    all_ = same(me, all_)
    running, waiting = [t for t in all_ if t.get("since")], [t for t in all_ if not t.get("since")]
    if not waiting or waiting[0]["id"] != me: return False
    if not running: return True
    return len(running) < LIMIT and now - max(t["since"] for t in running) > SETTLE and fits()

class Turn:
    def __init__(self, **what):
        os.makedirs(DIR, mode=0o700, exist_ok=True)
        if os.lstat(DIR).st_uid != os.getuid(): raise PermissionError(DIR)
        self.what = what | {"pid": os.getpid(), "asked": time.time(), "moves": True}
        self.id = "%020d-%d" % (time.time_ns(), os.getpid()); self.path = os.path.join(DIR, self.id + ".json")
        hidden = os.path.join(DIR, "." + self.id); self.file = open(hidden, "w+"); fcntl.flock(self.file, fcntl.LOCK_EX)
        self.save(); os.rename(hidden, self.path)  # nobody sees it before it is locked
    def save(self): self.file.seek(0); self.file.truncate(); json.dump(self.what, self.file, ensure_ascii=False); self.file.flush()
    def wait(self, every=2):
        told = None
        while True:
            with open(os.path.join(DIR, ".lock"), "w") as gate:
                fcntl.flock(gate, fcntl.LOCK_EX); l = tickets()
                if may_start(self.id, l, time.time()): self.what["since"] = time.time(); self.save(); return
            ahead = next((i for i, t in enumerate(same(self.id, l)) if t["id"] == self.id), 0)
            if ahead != told: told = ahead; print("Waiting for a turn to %s: %d ahead." % ("build" if lane(self.what) == "build" else "publish", ahead), file=sys.stderr, flush=True)
            time.sleep(every)
    def end(self):
        try: os.unlink(self.path)
        except OSError: pass
        self.file.close()

def table():
    """pid: (parent, when it started). macOS reuses numbers; the pair does not repeat."""
    out = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,stat=,lstart="], capture_output=True, text=True, env={"LC_ALL": "C"}, timeout=10).stdout
    return {int(a): (int(b), when.strip()) for a, b, st, when in (l.split(None, 3) for l in out.splitlines() if len(l.split(None, 3)) == 4) if st[0] != "Z"}  # the ones that have ended do not count

def tree(pid, all_):
    """A process and everything below it, parents first, so no script goes on to its next step."""
    out = [pid] if pid in all_ else []
    for p in out: out += [k for k, (up, _) in all_.items() if up == p and k not in out]
    return [p for p in out if p > 1 and p != os.getpid()]

def halt(pid, patience=5):
    """Asks the whole tree to end, and after a while forces what is left. True when nothing is left."""
    first = table(); mine = {p: first[p][1] for p in tree(pid, first)}
    def send(p, n):
        try: os.kill(p, n)
        except OSError: pass
    def left():
        now = table(); there = [p for p, s in mine.items() if p in now and now[p][1] == s]
        for p in there:
            for k in tree(p, now): mine.setdefault(k, now[k][1])  # born in the meantime
        return [p for p, s in mine.items() if p in now and now[p][1] == s]
    for p in mine: send(p, signal.SIGTERM)
    end = time.time() + patience
    while left() and time.time() < end: time.sleep(0.2)
    for p in left(): send(p, signal.SIGKILL)
    end = time.time() + 2
    while left() and time.time() < end: time.sleep(0.1)
    return not left()

def stop(what):
    """A turn by its id, or a process that Botview shows, as «x<pid>-<start>». Anything else is left alone."""
    m = re.fullmatch(r"x(\d+)-(\d+)", what)
    if m:
        import collector as c
        r = c.read_ps().get(int(m[1]))
        if not r or abs(time.time() - r["age"] - int(m[2])) > 20 or not c.process_kind(r["c"]): return 0  # already gone, or its number belongs to another one
        return 0 if halt(int(m[1])) else 1
    t = next((t for t in tickets() if t["id"] == what), None)
    if not t: return 0
    note = os.path.join(DIR, ".stopped-" + t["id"])
    try: open(note, "w").close()
    except OSError: pass
    try: return 0 if halt(t["pid"]) else 1
    finally:
        try: os.unlink(note)
        except OSError: pass

def remember(what):
    """How long each build that went well took. Botview uses it to guess how far the next one is."""
    path = os.path.join(DIR, ".done")
    try:
        with open(os.path.join(DIR, ".lock"), "w") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX); now = time.time()
            try:
                with open(path) as f: old = f.readlines()[-99:]
            except OSError: old = []
            with open(path + ".new", "w") as f: f.writelines(old + [json.dumps({k: what.get(k) for k in ("cmd", "cwd", "target")} | {"at": now, "s": round(now - what["since"], 1)}, ensure_ascii=False) + "\n"])
            os.replace(path + ".new", path)
    except OSError: pass

def calm():
    """Low priority, so the Mac stays usable. Some sandboxes do not allow it."""
    try: os.nice(10)
    except OSError: pass

def run(args, sid=None):
    if not args: sys.exit(__doc__)
    if os.environ.get("BOTVIEW_TURN"): os.execvp(args[0], args)  # already inside a turn
    text = args[2] if len(args) == 3 and args[1] == "-c" else shlex.join(args)
    child = None
    try: what = sorted(targets(text) - {"?"})
    except Exception: what = []  # only a label: it must not stop a build
    try: turn = Turn(cmd=text[:300], cwd=os.getcwd(), sid=sid, target=what, lane=lane_for(what))
    except OSError as e: print("No turn could be asked for (%s), so it builds now." % e, file=sys.stderr); calm(); os.execvp(args[0], args)
    def stop(n, _):
        if os.path.exists(os.path.join(DIR, ".stopped-" + turn.id)): print("Somebody stopped this by hand in Botview. Do not run it again unless they ask you to.", file=sys.stderr, flush=True)
        if child: child.send_signal(n)
        else: turn.end(); os._exit(128 + n)
    for n in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(n, stop)
    try:
        turn.wait()
        try: child = subprocess.Popen(args, preexec_fn=calm, env=os.environ | {"BOTVIEW_TURN": turn.id})
        except OSError as e: print(e, file=sys.stderr); return 127
        c = child.wait()
        if c == 0: remember(turn.what)
        return 128 - c if c < 0 else c
    finally: turn.end()

MAYBE = re.compile(r"gradle|xcodebuild|\beas|expo|swift|flutter|fastlane|publish|release|build|ota\b", re.I)
SCRIPT = re.compile(r"(?:^|[-_.])(?:build|release|publish|ota|archive)(?:[-_.]|$)", re.I)
RUNS = re.compile(r"^(?:(?:[A-Za-z_]\w*=\S*|nice(?: -n ?\d+)?|time|nohup|caffeinate(?: -\w+)*|(?:\S*/)?env|exec|source|\.|(?:\S*/)?(?:bash|sh|zsh)(?: -[elux]+)*|then|do|else|if|!)\s+)*(\S+\.sh)(?=\s|$)(.*)")
def scripts(command, cwd):
    """The shell scripts a command runs, as full paths, with where they run and their arguments. It follows cd and plain variables, which is how agents write them."""
    import collector as c
    names, found = {"HOME": os.path.expanduser("~")}, []
    text = re.sub(r"(?m)^\s*#.*$", "", c.HEREDOC.sub("\n", command).replace("\\\n", " "))
    fill = lambda x: os.path.expanduser(re.sub(r"\$\{?(\w+)\}?", lambda m: names.get(m[1], m[0]), x))
    for seg in re.split(r"\n|;|&&|\|\|?|&(?!\d)|[(){}`]", re.sub(r"['\"]", "", text)):
        seg = seg.strip()
        for n, v in re.findall(r"(?:^|\s)([A-Za-z_]\w*)=(\S+)", seg): names[n] = fill(v)
        m = re.match(r"cd\s+(\S+)", seg)
        if m: cwd = os.path.join(cwd, fill(m[1]))
        m = RUNS.match(seg)
        if m: found.append((os.path.normpath(os.path.join(cwd, fill(m[1]))), cwd, fill(m[2])))
    return found

BRANCH = re.compile(r"""^[ \t]*if \[+ ["']?\$\{?\w+\}?["']? ==? ["']?(--?[a-z][\w-]*)["']? \]+; *then\n(.*?\n?[ \t]*exit\b[^\n]*)\n[ \t]*fi\b""", re.M | re.S)
def branches(s, words):
    """A script may do something else and leave when it gets a flag, such as «release.sh app --publish». Only the part that will run counts."""
    m = BRANCH.search(s)
    while m:
        if m[1] in words: return s[:m.start()] + m[2]
        s = s[:m.start()] + s[m.end():]; m = BRANCH.search(s)
    return s

MOBILE = {"ios", "android"}
def targets(command, cwd=None, seen=None):
    """What a shell command builds for, by itself or inside the scripts it runs: ios, android, mac, web, ota, github (a release), or "?" when it cannot tell.
    Empty when it builds nothing here. Builds in the cloud do not count."""
    out = builds(command)
    if ".sh" not in command: return out
    seen = set() if seen is None else seen
    for path, there, args in scripts(command, cwd or os.getcwd()):
        if path in seen or len(seen) > 20: continue
        seen.add(path)
        try:
            if os.path.getsize(path) > 200_000: continue
            with open(path, encoding="utf-8", errors="replace") as f: s = f.read()
        except OSError: continue
        d = os.path.dirname(path)
        s = re.sub(r"\$\(\s*dirname\s+[\"']?\$(?:0|\{BASH_SOURCE\[0\]\}|\{BASH_SOURCE\}|BASH_SOURCE)[\"']?\s*\)", lambda m: d, s)
        words = re.split(r"[;&|<>]", args)[0].split()
        s = re.sub(r"[\"']?\$(?:\{([1-9])(?::?-[^}]*)?\}|([1-9]))[\"']?", lambda m: words[int(m[1] or m[2]) - 1].strip("\"'") if int(m[1] or m[2]) <= len(words) else m[0], s)
        s = branches(s, words)
        found, said = targets(re.sub(r"(?m)^\s*#.*$", "", s), there, seen), set(re.findall(r"\b(ios|android)\b", args.lower()))
        out |= found - (MOBILE - said) if len(said) == 1 and found & said else found  # «build.sh game android» builds only for Android
    return out - {"?"} or out

def heavy(command, cwd=None): return bool(targets(command, cwd))

def builds(command):
    out = set()
    if not MAYBE.search(command): return out
    import collector as c
    s = re.sub(r"'[^']*'|\"[^\"]*\"", "Q", c.HEREDOC.sub("\n", command).replace("\\\n", " "))
    for seg in re.split(r"\n|;|&&|\|\|?|&(?!\d)|[(){}`]", s):
        k, x = c.classify(seg), c.PREFIX.sub("", seg.strip()); base = os.path.basename(x.split(" ", 1)[0]) if x else ""
        if re.search(r"(?:^|\s)(?:--help|-h|--version|-version)\b", x): continue
        if k and k[0] == "build" and re.match(r"\S*?eas(?:-cli)?(?:@\S+)?\s", x) and "--local" not in x: continue
        if base == "xcodebuild" and (k or re.search(r"\btest", x)): out.add("mac" if re.search(r"macos", x, re.I) else "ios")
        elif k and k[0] == "build": out |= MOBILE if k[1] == "all" else {k[1]}
        elif k and k[0] == "ota": out.add("ota")
        elif re.match(r"\S*expo\s+export", x): out.add("web" if re.search(r"(?:-p|--platform)[ =]web\b", x) else "ota")
        elif re.match(r"swift\s+(?:build|test)\b", x): out.add("mac")
        elif re.match(r"(?:\S*/)?gh\s+(?:-\S+\s+\S+\s+)*release\s+(?:create|upload)\b", x): out.add("github")
        elif re.match(r"flutter\s+build\b", x): out.add(next((p for w, p in (("apk", "android"), ("appbundle", "android"), ("ipa", "ios"), ("ios", "ios"), ("macos", "mac"), ("web", "web")) if re.search(r"\b%s\b" % w, x)), "?"))
        elif base.endswith(".sh") and SCRIPT.search(base[:-3]) and RUNS.match(seg.strip()): out.add("?")
        elif re.match(r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?\S*(?:build:|:build|ota|publish|release)", x): out |= set(re.findall(r"\b(ios|android|web)\b", x)) or {"?"}
    return out

def hook(d):
    """The answer to an agent that wants to build: the exact command that waits for its turn. None for anything else.
    Claude Code, Codex and Gemini send tool_name and tool_input; Copilot sends toolName and toolArgs, which is JSON inside JSON."""
    i = d.get("tool_input") or d.get("toolArgs") or {}
    if isinstance(i, str): i = json.loads(i)
    cmd = i.get("command") or ""
    if isinstance(cmd, list): cmd = cmd[2] if len(cmd) == 3 and cmd[1] in ("-c", "-lc") else shlex.join(cmd)
    if (d.get("tool_name") or d.get("toolName") or "").lower() not in ("bash", "shell", "run_shell_command") or "turns.py" in cmd or not heavy(cmd, d.get("cwd")): return None
    sid = re.sub(r"[^\w-]", "", str(d.get("session_id") or d.get("sessionId") or "")) or "none"
    return ("Builds on this Mac take turns so it does not choke. Run this instead, in the background or with a long timeout because it may wait in the queue: "
            + shlex.join(["/usr/bin/python3", os.path.abspath(__file__), "run", "--sid", sid, "--", "/bin/bash", "-c", cmd]))

# ---------- switching it on for every agent tool ----------
HOME = os.path.expanduser("~")
TOOLS = os.path.join(HOME, "Library/Application Support/Botview/tools")  # a copy, so it keeps working if the app moves
FILES = ("turns.py", "turns-hook.sh", "collector.py")
OPENCODE = """// Written by Botview: builds wait for their turn. Switch it off from the Botview menu.
import { spawnSync } from "node:child_process"
export const BotviewTurns = async () => ({
  "tool.execute.before": async (input, output) => {
    if (input.tool !== "bash") return
    const r = spawnSync("/bin/sh", ["-c", %s], { input: JSON.stringify({ tool_name: "bash", session_id: input.sessionID, tool_input: { command: output.args.command } }), encoding: "utf8", timeout: 20000 })
    if (r.status === 2) throw new Error(r.stderr.trim())
  },
})
"""
def places():
    """tool, its folder, the file to change, the event, and the entry to add."""
    f = shlex.quote(os.path.join(TOOLS, "turns-hook.sh")); go = "if [ -x %s ]; then %s; fi" % (f, f)
    group = lambda m, s: {"matcher": m, "hooks": [{"type": "command", "command": go, "timeout": s}]}
    return go, [("Claude Code", ".claude", "settings.json", "PreToolUse", group("Bash", 20)), ("Codex", ".codex", "hooks.json", "PreToolUse", group("^Bash$", 20)),
                ("Gemini", ".gemini", "settings.json", "BeforeTool", group("run_shell_command", 20000)), ("Copilot", ".copilot", "hooks/botview.json", "preToolUse", {"type": "command", "bash": go, "timeoutSec": 20})]

def put(path, text):
    path = os.path.realpath(path); os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    with open(path + ".botview", "w") as f: f.write(text)
    os.chmod(path + ".botview", mode); os.replace(path + ".botview", path)

def install():
    """Copies the tools whole, one by one, because an agent may be starting them right now."""
    here = os.path.dirname(os.path.abspath(__file__)); os.makedirs(TOOLS, exist_ok=True)
    for n in FILES:
        a, b = os.path.join(here, n), os.path.join(TOOLS, n)
        if os.path.realpath(a) != os.path.realpath(b): shutil.copy(a, b + ".new"); os.replace(b + ".new", b)

def switch(on):
    """Adds or removes only Botview's own entries. A file that cannot be understood is left as it is."""
    done = []
    if on: install()
    go, l = places()
    for tool, folder, name, event, entry in l:
        p = os.path.join(HOME, folder, name)
        if not os.path.isdir(os.path.join(HOME, folder)) or not on and not os.path.exists(p): continue
        try:
            old = open(p, encoding="utf-8").read() if os.path.exists(p) else "{}"; d = json.loads(old); new = json.loads(old)
            h = new.setdefault("hooks", {}); mine = lambda e: "turns-hook.sh" in json.dumps(e)
            rest = [e for e in h.get(event, []) if not mine(e)]; h[event] = rest + [entry] if on else rest
            if tool == "Copilot" and on: new.setdefault("version", 1)
            if not h[event]: del h[event]
            if not h and "hooks" not in d or not h and not on: new.pop("hooks")
            if tool == "Gemini" and on and "enabled" not in h: h["enabled"] = True  # its hooks are off unless told otherwise
            if tool == "Copilot" and not on: os.unlink(p)
            elif not new and not on: os.unlink(p)
            elif new != d: put(p, json.dumps(new, ensure_ascii=False, indent=2) + "\n")
            done.append(tool)
        except (OSError, ValueError, AttributeError, TypeError) as e: print("%s: not changed, %s could not be read (%s)" % (tool, p, type(e).__name__), file=sys.stderr)
    folder = os.path.join(HOME, ".config/opencode"); p = os.path.join(folder, "plugin", "botview-turns.js")
    if os.path.isdir(folder):
        if on: put(p, OPENCODE % json.dumps(go)); done.append("opencode")
        elif os.path.exists(p): os.unlink(p); done.append("opencode")
    if not on:
        for n in FILES:
            try: os.unlink(os.path.join(TOOLS, n))
            except OSError: pass
    return done

if __name__ == "__main__":
    a = sys.argv[1:]; mode = a[0] if a else ""
    if mode == "run":
        a = a[1:]; sid = None
        if a[:1] == ["--sid"]: sid, a = a[1], a[2:]
        sys.exit(run(a[1:] if a[:1] == ["--"] else a, sid))
    elif mode == "list":
        for t in tickets(): print("%-6s  %-8s %5d min  %s  %s" % (lane(t), "running" if t.get("since") else "waiting", (time.time() - (t.get("since") or t["asked"])) / 60, os.path.basename(t["cwd"]), t["cmd"][:90]))
    elif mode == "order": sys.exit(order(a[1:]))
    elif mode == "stop" and len(a) == 2:
        if stop(a[1]): print("It could not be stopped.", file=sys.stderr); sys.exit(1)
    elif mode == "refresh":  # Botview calls it when it opens, so a new version also updates the copy
        if os.path.exists(os.path.join(TOOLS, "turns-hook.sh")): install()
    elif mode in ("on", "off"): print(", ".join(switch(mode == "on")))
    elif mode == "hook":
        try: r = hook(json.load(sys.stdin))
        except Exception as e: print("turns:", e, file=sys.stderr); r = None  # a fault here must never stop an agent
        if r:  # exit code 2 with the reason in stderr is what they all understand; Copilot reads the reason from stdout
            print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": r})); print(r, file=sys.stderr); sys.exit(2)
    else: sys.exit(__doc__)
