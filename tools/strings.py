#!/usr/bin/env python3
"""Checks that every text of the app exists in every language.

    python3 tools/strings.py          fails if a translation is missing, left over or has other placeholders
    python3 tools/strings.py --keys   prints every text in use
    python3 tools/strings.py --loose  prints literals that look like text but are not translated

The texts in the code are in Catalan and are the keys. The translations live in three places:
Sources/Resources/<language>.lproj (main.swift), the #texts block of index.html, and TEXTS in collector.py.
"""
import ast, glob, json, os, plistlib, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGS = ["es", "en", "fr", "de", "ja", "ca"]
read = lambda f: open(os.path.join(ROOT, f), encoding="utf8").read()

# ---------- main.swift: the compiler knows how each value inside a text will look
def swift():
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run(["xcrun", "swiftc", "-c", "-Onone", "-swift-version", "5", "-target", "arm64-apple-macos15.0", "-module-name", "Texts", "-emit-localized-strings",
                            "-emit-localized-strings-path", d, ROOT + "/Sources/main.swift"], capture_output=True, text=True, cwd=d)
        if r.returncode: sys.exit("\n".join(x for x in r.stderr.splitlines() if "error" in x)[:3000])
        used = {e["key"] for f in glob.glob(d + "/*.stringsdata") for t in json.load(open(f))["tables"].values() for e in t}
    return used, {l: strings(l) for l in LANGS}

def strings(lang, name="Localizable"):
    f = f"{ROOT}/Sources/Resources/{lang}.lproj/{name}.strings"
    return plistlib.loads(subprocess.run(["plutil", "-convert", "xml1", "-o", "-", f], capture_output=True, check=True).stdout) if os.path.exists(f) else {}

# ---------- index.html: tr('…'), trn('one', 'many', n) and elements marked with data-l
LIT = r"""('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
def parts():
    page = read("index.html")
    head, rest = page.split('<script type="application/json" id="texts">'); block, js = rest.split("</script>\n<script>", 1)
    return head, block, js

def page():
    head, block, js = parts()
    used = {ast.literal_eval(x) for x in re.findall(r"\btr\(" + LIT, js)} | {ast.literal_eval(x) for p in re.findall(r"\btrn\(" + LIT + "," + LIT, js) for x in p}
    for tag, text in re.findall(r"<(\w+[^>]*\sdata-l\b[^>]*)>([^<]*)", head):
        m = re.search(r'aria-label="([^"]*)"', tag); used.add(m[1] if m else text)
    odd = [m[0] for m in re.finditer(r"\btrn?\((?!" + LIT + r")(?!k,|e\.|LANG!==)[^)]{0,60}", js)]
    if odd: sys.exit(f"index.html: the key is not a literal: {odd}")
    return used, columns(json.loads(block, object_pairs_hook=once))

# ---------- collector.py: tr("…") and EVENTS
def collector():
    used, table = set(), {}
    for n in ast.walk(ast.parse(read("collector.py"))):
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "EVENTS": used |= set(ast.literal_eval(n.value))
        elif isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TEXTS": table = once([(k.value, ast.literal_eval(v)) for k, v in zip(n.value.keys, n.value.values)])
        elif isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr":
            if isinstance(n.args[0], ast.Constant): used.add(n.args[0].value)
            elif getattr(n.args[0], "id", "") != "k": sys.exit(f"collector.py:{n.lineno}: the key is not a literal")
    return used, columns(table)

def once(pairs):
    d = dict(pairs)
    if len(d) != len(pairs): sys.exit("repeated keys: " + ", ".join({k for k, _ in pairs if [x for x, _ in pairs].count(k) > 1}))
    return d

def columns(table):
    for k, v in table.items():
        if len(v) != len(LANGS) - 1: sys.exit(f"{len(v)} translations instead of {len(LANGS) - 1}: {k}")
    return {l: {k: k if l == "ca" else v[i] for k, v in table.items()} for i, l in enumerate(LANGS)}

def holes(s): return sorted(re.findall(r"\{\d\}|%(?:\d+\$)?(?:lld|@|lf|%)", s))

def loose(used):
    known = {re.sub(r"%(lld|@|lf)", "%", k) for u in used for k in u}
    def looks(s): return re.search(r"[A-Za-zÀ-ÿ·']{2,} [a-zà-ÿ]{2}|[à-ÿ·]|^[A-ZÀ-Ý][a-zà-ÿ]{2,}$", s) and re.sub(r"\\\([^)]*\)", "%", s) not in known
    for x in re.findall(r'"((?:[^"\\\n]|\\.)*)"', re.sub(r"\s//.*", "", read("Sources/main.swift"))):
        if looks(x): print(f"main.swift: {x}")
    js = re.sub(r"/\*[\s\S]*?\*/|// .*", "", parts()[2])
    js = re.sub(r"\btrn?\(" + LIT + "(?:," + LIT + ")?", "tr(", js)
    for x in re.findall(r"""['"`>]([^'"`<>${}=;()\n]*)(?=['"`<$])""", js):
        if looks(x.strip()): print(f"index.html: {x}")
    tree = ast.parse(read("collector.py")); skip = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Module)) and isinstance(n.body[0], ast.Expr)}
    texts = {id(c) for n in ast.walk(tree) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TEXTS" for c in ast.walk(n)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip | texts and looks(n.value) and not re.search(r"\\|\(\?", n.value): print(f"collector.py:{n.lineno}: {n.value}")

def main():
    all_ = {"main.swift": swift(), "index.html": page(), "collector.py": collector()}
    if "--keys" in sys.argv: print("\n".join(f"{f}: {k}" for f, (used, _) in all_.items() for k in sorted(used))); return
    if "--loose" in sys.argv: loose([u for u, _ in all_.values()]); return
    bad = 0
    for f, (used, tables) in all_.items():
        for l in LANGS:
            t = tables[l]
            for x in sorted(used - set(t)): print(f"{f}: {l}: missing: {x}"); bad += 1
            for x in sorted(set(t) - used): print(f"{f}: {l}: not used: {x}"); bad += 1
            for x in used & set(t):
                if not t[x].strip(): print(f"{f}: {l}: empty: {x}"); bad += 1
                if holes(x) != holes(t[x]): print(f"{f}: {l}: other placeholders: {x} -> {t[x]}"); bad += 1
    info = {l: set(strings(l, "InfoPlist")) for l in LANGS}
    if not info["ca"] or len(set(map(frozenset, info.values()))) > 1: print("InfoPlist.strings is not complete"); bad += 1
    print(" + ".join(f"{len(u)} {f}" for f, (u, _) in all_.items()) + f" texts in {len(LANGS)} languages" if not bad else f"{bad} problems"); sys.exit(bool(bad))
main()
