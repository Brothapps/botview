#!/usr/bin/env python3
"""Recull què fan els agents d'aquest Mac (Claude Code, Codex, Gemini, opencode i altres). Només llegeix.

  collector.py --once     una foto en JSON
  collector.py --stream   una línia JSON cada pocs segons (app d'escriptori)
  collector.py --serve    pàgina en viu a http://127.0.0.1:4777
"""
import base64, glob, hashlib, json, os, re, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import turns

HOME = os.path.expanduser("~")
APPS = os.path.join(HOME, "apps")
CLAUDE = os.path.join(HOME, ".claude")
HERE = os.path.dirname(os.path.abspath(__file__))
SUPPORT = os.path.join(HOME, "Library", "Application Support", "Botview")
HISTORY = os.path.join(SUPPORT, "releases.json")
IGNORE = os.path.join(SUPPORT, "ignore.txt")  # carpetes de ~/apps que no són projectes, una per línia; opcional
DEVICES = os.path.join(APPS, ".device-broker", "state.json")  # torns dels telèfons de prova; opcional
TICK, DAYS, RECENT, TAIL, PORT = 3, 3, 7, 25_000_000, 4777

# ---------- idioma ----------
# Els textos en català són la clau; les traduccions van en l'ordre de LANGS (tools/strings.py ho comprova).
# El que escriuen la persona o els agents no es tradueix mai, i els estats són codis fixos.
LANGS = ("es", "en", "fr", "de", "ja", "ca")
LANG = os.environ.get("BOTVIEW_LANG", "")[:2]  # el diu l'app; si no, main() mira el del Mac
if LANG not in LANGS: LANG = "en"
TEXTS = {
    "Llegeix {0}": ["Lee {0}", "Read {0}", "Lit {0}", "Liest {0}", "{0}を読み込み"],
    "Edita {0}": ["Edita {0}", "Edit {0}", "Modifie {0}", "Bearbeitet {0}", "{0}を編集"],
    "Edita {0} i {1} més": ["Edita {0} y {1} más", "Edit {0} and {1} more", "Modifie {0} et {1} de plus", "Bearbeitet {0} und {1} weitere", "{0}ほか{1}件を編集"],
    "Escriu {0}": ["Escribe {0}", "Write {0}", "Écrit {0}", "Schreibt {0}", "{0}を書き込み"],
    "Executa una ordre": ["Ejecuta un comando", "Run a command", "Exécute une commande", "Führt einen Befehl aus", "コマンドを実行"],
    "Executa codi": ["Ejecuta código", "Run code", "Exécute du code", "Führt Code aus", "コードを実行"],
    "Ordre en segon pla": ["Comando en segundo plano", "Background command", "Commande en arrière-plan", "Hintergrundbefehl", "バックグラウンドのコマンド"],
    "Mira {0}": ["Mira {0}", "Look at {0}", "Regarde {0}", "Sieht {0} an", "{0}を表示"],
    "Mira una imatge": ["Mira una imagen", "Look at an image", "Regarde une image", "Sieht ein Bild an", "画像を表示"],
    "Cerca {0}": ["Busca {0}", "Search for {0}", "Recherche {0}", "Sucht {0}", "{0}を検索"],
    "Cerca al web": ["Busca en la web", "Search the web", "Recherche sur le web", "Sucht im Web", "Webを検索"],
    "Treballa amb un subagent": ["Trabaja con un subagente", "Work with a subagent", "Travaille avec un sous-agent", "Arbeitet mit einem Subagenten", "サブエージェントと作業"],
    "Publicació OTA": ["Publicación OTA", "OTA release", "Publication OTA", "OTA-Release", "OTAリリース"],
    "Build": ["Build", "Build", "Build", "Build", "ビルド"],
    "Build iOS": ["Build iOS", "iOS build", "Build iOS", "iOS-Build", "iOSビルド"],
    "Build Android": ["Build Android", "Android build", "Build Android", "Android-Build", "Androidビルド"],
    "Enviament": ["Envío", "Submission", "Envoi", "Einreichung", "提出"],
    "Enviament iOS": ["Envío iOS", "iOS submission", "Envoi iOS", "iOS-Einreichung", "iOSの提出"],
    "Enviament Android": ["Envío Android", "Android submission", "Envoi Android", "Android-Einreichung", "Androidの提出"],
    "Tests d'Xcode": ["Tests de Xcode", "Xcode tests", "Tests Xcode", "Xcode-Tests", "Xcodeテスト"],
    "Export d'Expo": ["Export de Expo", "Expo export", "Export Expo", "Expo-Export", "Expoエクスポート"],
    "Emulador Android": ["Emulador Android", "Android emulator", "Émulateur Android", "Android-Emulator", "Androidエミュレータ"],
    "Simulador iOS": ["Simulador iOS", "iOS simulator", "Simulateur iOS", "iOS-Simulator", "iOSシミュレータ"],
    "Servidor web": ["Servidor web", "Web server", "Serveur web", "Webserver", "Webサーバ"],
    "Sense nom": ["Sin nombre", "No name", "Sans nom", "Ohne Namen", "名前なし"],
    "{0} obert": ["{0} abierto", "{0} open", "{0} ouvert", "{0} geöffnet", "{0}を起動中"],
    "{0} (detectat pel procés)": ["{0} (detectado por el proceso)", "{0} (detected from the process)", "{0} (détecté via le processus)", "{0} (am Prozess erkannt)", "{0}(プロセスから検出)"],
    "Et demana permís per continuar": ["Te pide permiso para continuar", "Asks for your permission to continue", "Vous demande l'autorisation de continuer", "Bittet dich um Erlaubnis, um weiterzumachen", "続けるには許可が必要です"],
    "T'ha obert una pregunta al terminal": ["Te ha abierto una pregunta en el terminal", "Has a question for you in the terminal", "Vous pose une question dans le terminal", "Hat eine Frage an dich im Terminal", "ターミナルで質問しています"],
    "Torn per a {0}: {1} ({2} min)": ["Turno para {0}: {1} ({2} min)", "Turn for {0}: {1} ({2} min)", "Tour pour {0} : {1} ({2} min)", "Termin für {0}: {1} ({2} min)", "{0}の番: {1}({2}分)"],
    "El torn de {0} ha caducat": ["El turno de {0} ha caducado", "{0}'s turn has expired", "Le tour de {0} a expiré", "Der Termin von {0} ist abgelaufen", "{0}の順番が時間切れになりました"],
    "{0} surt de la cua (no respon)": ["{0} sale de la cola (no responde)", "{0} leaves the queue (not responding)", "{0} quitte la file (ne répond pas)", "{0} verlässt die Warteschlange (antwortet nicht)", "{0}が待機から外れました(応答なし)"],
    "No s'ha pogut engegar: {0}": ["No se ha podido encender: {0}", "Could not start: {0}", "Démarrage impossible : {0}", "Start fehlgeschlagen: {0}", "起動できませんでした: {0}"],
    "Massa calent ({0} °C): descansa fins a {1} °C": ["Demasiado caliente ({0} °C): descansa hasta {1} °C", "Too hot ({0} °C): resting until {1} °C", "Trop chaud ({0} °C) : pause jusqu'à {1} °C", "Zu heiß ({0} °C): Pause bis {1} °C", "高温({0} °C): {1} °Cになるまで休止"],
    "Ja s'ha refredat ({0} °C)": ["Ya se ha enfriado ({0} °C)", "Cooled down ({0} °C)", "Refroidi ({0} °C)", "Abgekühlt ({0} °C)", "温度が下がりました({0} °C)"],
    "Torn de {0} aturat per temperatura ({1} °C)": ["Turno de {0} detenido por temperatura ({1} °C)", "{0}'s turn stopped by temperature ({1} °C)", "Tour de {0} arrêté par la température ({1} °C)", "Termin von {0} wegen Temperatur gestoppt ({1} °C)", "高温のため{0}の順番を停止({1} °C)"],
    "Apagat: ningú el feia servir": ["Apagado: nadie lo usaba", "Turned off: nobody was using it", "Éteint : personne ne l'utilisait", "Ausgeschaltet: Niemand hat es genutzt", "停止しました: 使用なし"],
    "S'ha tancat a mig torn: es torna a engegar": ["Se ha cerrado a medio turno: se vuelve a encender", "Closed in the middle of a turn: starting again", "Fermé en plein tour : redémarrage", "Mitten im Termin beendet: startet neu", "使用中に終了したため再起動します"],
    "Connectat": ["Conectado", "Connected", "Connecté", "Verbunden", "接続しました"],
    "Desconnectat": ["Desconectado", "Disconnected", "Déconnecté", "Getrennt", "接続が切れました"],
    "{0} demana torn: {1}": ["{0} pide turno: {1}", "{0} asks for a turn: {1}", "{0} demande un tour : {1}", "{0} möchte einen Termin: {1}", "{0}が順番を希望: {1}"],
    "{0} allibera el dispositiu": ["{0} libera el dispositivo", "{0} releases the device", "{0} libère l'appareil", "{0} gibt das Gerät frei", "{0}がデバイスを解放しました"],
    "{0} allarga el torn fins a les {1}": ["{0} alarga el turno hasta las {1}", "{0} extends the turn until {1}", "{0} prolonge son tour jusqu'à {1}", "{0} verlängert den Termin bis {1}", "{0}が{1}まで延長しました"],
    "ha trigat massa a arrencar": ["ha tardado demasiado en arrancar", "it took too long to start", "trop long à démarrer", "hat zu lange gebraucht", "起動に時間がかかりすぎました"],
    "no s'ha pogut crear el simulador": ["no se ha podido crear el simulador", "the simulator could not be created", "le simulateur n'a pas pu être créé", "Simulator konnte nicht erstellt werden", "シミュレータを作成できませんでした"],
    "Simulador d'iPhone": ["Simulador de iPhone", "iPhone simulator", "Simulateur d'iPhone", "iPhone-Simulator", "iPhoneシミュレータ"],
    "Emulador d'Android": ["Emulador de Android", "Android emulator", "Émulateur Android", "Android-Emulator", "Androidエミュレータ"],
    "desconegut": ["desconocido", "unknown", "inconnu", "unbekannt", "不明"],
}
def tr(key, *v):
    return re.sub(r"\{(\d)\}", lambda m: str(v[int(m[1])]), key if LANG == "ca" else TEXTS[key][LANGS.index(LANG)])

def mac_language():
    """El primer idioma del Mac que tenim, com fa l'app."""
    try: s = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError): return "en"
    return next((x for x in re.findall(r"\b([a-z]{2,3})(?:-\w+)*\b", s) if x in LANGS), "en")

# El gestor de torns escriu en català: aquí es reconeixen les seves frases. Una frase nova surt tal com arriba.
EVENTS = ("Torn per a {0}: {1} ({2} min)",
          "El torn de {0} ha caducat",
          "{0} surt de la cua (no respon)",
          "No s'ha pogut engegar: {0}",
          "Massa calent ({0} °C): descansa fins a {1} °C",
          "Ja s'ha refredat ({0} °C)",
          "Torn de {0} aturat per temperatura ({1} °C)",
          "Apagat: ningú el feia servir",
          "S'ha tancat a mig torn: es torna a engegar",
          "Connectat",
          "Desconnectat",
          "{0} demana torn: {1}",
          "{0} allibera el dispositiu",
          "{0} allarga el torn fins a les {1}",
          "ha trigat massa a arrencar",
          "no s'ha pogut crear el simulador",
          "Simulador d'iPhone",
          "Emulador d'Android",
          "desconegut")
_events = [(k, re.compile(re.sub(r"\\\{\d\\\}", "(.+?)", re.escape(k)))) for k in EVENTS]
def device_text(s):
    for k, r in _events:
        m = r.fullmatch(s)
        if m: return tr(k, *((device_text(x) if k.startswith("No s'ha pogut engegar") else x) for x in m.groups()))
    return s

# ---------- text ----------
SECRET = re.compile(r"(?i)(-----BEGIN[\s\S]+?-----END[^-]*-----|\b(?:sk|pk|rk|ghp|gho|xox[a-z]|AIza)[-_A-Za-z0-9]{12,}"
                    r"|\beyJ[\w.-]{20,}|(?:password|passwd|contrasenya|contraseña|token|secret|api[_-]?key)\s*[=:]\s*\S+"
                    r"|\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b)")

def clean(s, n=400):
    s = re.sub(r"</?pasted_content[^>]*>|\[Image #\d+\]", "", str(s or ""))
    s = re.sub(r"\s+", " ", SECRET.sub("•••", s)).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"

def bare(s): return re.sub(r"\*\*|`|^#+ ", "", s, flags=re.M)

# «Et necessita» de debò: acaba amb una pregunta o diu que li falta alguna cosa teva. «Prova-ho si vols» no ho és.
NEEDS = re.compile(r"(?i)\b(?:em falt(?:a|en)\b.{0,60}\bte(?:va|ves|us|u)\b|necessito que|espero (?:la teva|el teu)|digue'?m (?:si|quin|què|com)|"
                   r"necesito que|dime (?:si|qué|cuál|cómo)|i need you to|waiting (?:for|on) you|let me know (?:which|if you want me|whether)|please (?:confirm|choose|provide)|"
                   r"j['’]ai besoin (?:que|de (?:vous|toi|votre|vos|ton|ta|tes)\b)|il me (?:manque|faut)\b.{0,60}\b(?:votre|vos|ton|ta|tes)\b|j['’]attends (?:votre|vos|ton|ta|tes)\b|"
                   r"(?:dites|dis)-moi (?:si|quel|comment|ce que|où)|(?:veuillez|merci de) (?:me )?(?:confirmer|choisir|préciser|indiquer|fournir)|"
                   r"ich brauche (?:noch )?(?:von (?:dir|ihnen)|deine?[nrms]?|ihre?[nrms]?)\b|mir fehl(?:t|en)\b.{0,60}\b(?:von (?:dir|ihnen)|deine?[nr]?|ihre?[nr]?)\b|"
                   r"ich warte auf (?:dich|deine?n?|ihre?n?)\b|(?:sag(?:en sie)? mir|lass(?:en sie)? mich wissen|(?:sag|gib)(?: mir)? bescheid),? (?:ob|welche|was|wie|wo)|"
                   r"bitte (?:bestätig|wähl|entscheid|nenn)\w*)"
                   r"|か(?:どうか)?(?:を|、)?(?:教えて|お?知らせて?)(?:ください|下さい)"
                   r"|を(?:教えて|お?知らせて?|選んで|お選び|指定して|入力して|決めて|許可して|承認して)(?:ください|下さい)|(?:返事|返答|返信|回答|承認|許可|指示)(?:を|が)(?:お待ち|待って|必要)")
ASKS = re.compile(r"[?？]|(?:です|ます|ません|でしょう|ました)か[。\s]*$")  # en japonès, «よろしいですか。» és una pregunta sense signe
def question(s):
    """El tros del missatge final que demana resposta, o None si l'agent simplement ha acabat."""
    s = re.sub(r"```[\s\S]*?(?:```|\Z)", "", str(s or "")); s = re.sub(r"\]\([^)]*\)|https?://\S+", "", s)
    parts = [p.strip() for p in re.split(r"\n\s*\n", s) if p.strip()]
    if parts and ASKS.search(parts[-1]): return clean(bare(parts[-1]), 260)
    return next((clean(bare(p), 260) for p in reversed(parts[-3:]) if NEEDS.search(bare(p))), None)

def ts(s):
    try: return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError): return None

# ---------- projectes ----------
_projects = (0, set())
def ignored(path=IGNORE):
    try: return set(Path(path).read_text().split("\n"))
    except OSError: return set()

def projects():
    global _projects
    if time.time() - _projects[0] > 60:
        skip = ignored()
        try: _projects = (time.time(), {e.name for e in os.scandir(APPS) if e.is_dir() and e.name[0] != "." and e.name not in skip})
        except OSError: pass
    return _projects[1]

IN_APPS = re.compile(r"(?:%s|~|\$HOME)/apps/([\w.-]+)" % re.escape(HOME))
def project_in(text):
    return next((m for m in IN_APPS.findall(text or "") if m in projects()), None)

def project_of_dir(d):
    """El projecte d'una carpeta: la de ~/apps o, si és fora, el nom de la carpeta mateixa."""
    d = (d or "").rstrip("/")
    return project_in(d + "/") or (os.path.basename(d) if d and d not in (HOME, APPS, "/", "/tmp") and not d.startswith("/private/tmp") else None)

# ---------- icones dels projectes ----------
SKIP = {"node_modules", "Pods", "build", "dist", "out", "target", "vendor", "venv", "DerivedData", "Carthage", "coverage", "__pycache__", "tests", "Tests", "test", "examples", "docs"}
OWNER = {"package.json", "Package.swift", "app.json", "pubspec.yaml", "pyproject.toml", "Cargo.toml", "go.mod"}  # el que fa que una carpeta sigui un projecte
AT_HOME = r"^(?:|.*/)(?:assets(?:/images)?|public|static|images|resources|Resources|app|src/app|src/assets|electron|web)/|^"
ICONS = [re.compile(x, re.I) for x in (
    r"[^/]*appicon[^/]*\.appiconset/[^/]+\.png$|(?:^|/)appicon\.icns$",
    r"/mipmap-xxxhdpi/ic_launcher\.(?:png|webp)$",
    r"(?:%s)(?:apple-touch-icon|apple-icon|app[-_]?icon|icon)(?:[-_@ ]?\d[\dx@]*)?\.(?:png|svg|webp|icns)$" % AT_HOME,
    r"(?:%s)favicon(?:[-_]?\d[\dx]*)?\.(?:svg|png|ico)$" % AT_HOME,
    r"(?:%s)logo(?:[-_]?(?:\d[\dx]*|mark|square))?\.(?:svg|png|webp)$" % AT_HOME)]

def expo_icon(folder):
    """La icona que diu l'app.json (o l'app.config) d'un projecte d'Expo."""
    for n in ("app.json", "app.config.ts", "app.config.js"):
        try: s = Path(folder, n).read_text()
        except (OSError, ValueError): continue
        try: e = json.loads(s); e = e.get("expo", e); l = [e.get("icon"), (e.get("ios") or {}).get("icon")]
        except (ValueError, AttributeError): l = re.findall(r"""\bicon["']?\s*:\s*["']([^"']+)["']""", s)
        for x in l:  # els connectors també tenen «icon»: la de les notificacions, per exemple
            if isinstance(x, str) and re.search(r"\.(?:png|webp|jpe?g)$", x) and not re.search(r"notif|adaptive|foreground|monochrome|splash", x, re.I): return os.path.normpath(os.path.join(folder, x))

def find_icon(root):
    """El fitxer que fa d'icona d'un projecte. Si hi ha diverses apps empatades, cap: no se sap quina el representa."""
    found, owners, seen = [], {root}, 0
    for d, dirs, files in os.walk(root):
        rel = os.path.relpath(d, root); depth = 0 if rel == "." else rel.count("/") + 1; seen += 1
        dirs[:] = sorted(x for x in dirs if x[0] != "." and x not in SKIP and not x.endswith((".app", ".framework", ".xcodeproj"))) if depth < 7 and seen < 4000 else []
        if OWNER & set(files): owners.add(d)
        e = expo_icon(d) if {"app.json", "app.config.ts", "app.config.js"} & set(files) else None
        if e: found.append((0, depth, (False, 0), e, d))
        for f in files:
            if not f.lower().endswith((".png", ".svg", ".webp", ".icns", ".ico")): continue
            p = f if rel == "." else rel + "/" + f
            r = next((i for i, x in enumerate(ICONS, 1) if x.search(p)), None)
            if r: found.append((r, depth, (bool(re.search("dark|tinted|mono", f, re.I)), -os.path.getsize(d + "/" + f) if os.path.exists(d + "/" + f) else 0), d + "/" + f, d))
    home = os.path.realpath(root) + "/"
    found = sorted(x for x in found if os.path.isfile(x[3]) and os.path.realpath(x[3]).startswith(home))
    if not found: return None
    def owner(d):
        while d not in owners: d = os.path.dirname(d)
        return d
    top = [x for x in found if x[:2] == found[0][:2]]
    return top[0][3] if len({owner(x[4]) for x in top}) == 1 else None

def icon_data(path):
    """La icona petita, a punt per posar en una pàgina."""
    if path.endswith(".svg") and os.path.getsize(path) < 40_000: return "data:image/svg+xml;base64," + base64.b64encode(Path(path).read_bytes()).decode()
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["/usr/bin/sips", "-s", "format", "png", "-Z", "80", path, "--out", t + "/i.png"], capture_output=True, timeout=20)
        b = Path(t, "i.png").read_bytes() if os.path.exists(t + "/i.png") else b""
    return "data:image/png;base64," + base64.b64encode(b).decode() if 0 < len(b) < 60_000 else None

class Icons:
    """Les busca a part, perquè el mapa no s'esperi, i les torna a mirar cada deu minuts."""
    def __init__(self): self.known, self.pool = {}, ThreadPoolExecutor(1)
    def look(self, root):
        try: p = find_icon(root); return icon_data(p) if p else None
        except (OSError, ValueError, subprocess.SubprocessError): return None
    def get(self, root):
        k = self.known.get(root)
        if not k or time.time() - k[0] > 600 and k[1].done():
            old = k[1].result() if k else None
            k = self.known[root] = (time.time(), self.pool.submit(self.look, root), old)
        return k[1].result() if k[1].done() else k[2]

def icon_root(project, cwd):
    """La carpeta on buscar: la de ~/apps o la de l'agent. Les que fan que macOS demani permís no es miren."""
    if project in projects(): return os.path.join(APPS, project)
    d = (cwd or "").rstrip("/")
    if os.path.basename(d) != project or not d.startswith(HOME + "/") or d.startswith(tuple(HOME + x for x in ("/Desktop", "/Documents", "/Downloads", "/Library", "/Pictures", "/Movies", "/Music"))): return None
    return d if os.path.isdir(d) else None

# ---------- ordres de publicació ----------
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?(?:\n\s*\2(?=\n|$)|\Z)", re.S)
PREFIX = re.compile(r"^(?:(?:[A-Za-z_]\w*=\S*|nice(?: -n ?\d+)?|time|nohup|caffeinate(?: -\w+)*|env|sudo|exec|command|npx(?: --yes| -y)?"
                    r"|bunx|pnpx|pnpm dlx|bundle exec|then|do|else|if|!|bash|sh|node|ruby)\s+)+")

def platform(s):
    if re.search(r"(?:-p|--platform)[ =]ios\b", s): return "ios"
    if re.search(r"(?:-p|--platform)[ =]android\b", s): return "android"
    return "all"

def classify(seg):
    """Un segment d'ordre -> (tipus, plataforma) o None."""
    s = PREFIX.sub("", seg.strip())
    word = s.split(" ", 1)[0] if s else ""
    base = os.path.basename(word)
    if re.search(r"(?:^|\s)(--help|-h|--version|-version)\b", s): return None
    if base in ("publish-update.sh", "ota-publish.sh"): return ("ota", "all")
    if re.match(r"(?:npm|pnpm|yarn|bun)\b.*\s(?:ota(?::publish)?|publish:update)(?:\s|$)", s): return ("ota", "all")
    if base == "eoas" and re.search(r"\spublish\b", s): return ("ota", platform(s))
    m = re.match(r"\S*?eas(?:-cli)?(?:@\S+)?\s+(build|submit|update)(?=\s|$)(?!\s+(?:list|view)|:)", s)
    if m: return ({"build": "build", "submit": "store", "update": "ota"}[m.group(1)], platform(s))
    if base == "xcodebuild":
        if re.search(r"\btest|-list\b|-showBuildSettings|-showsdks|-showdestinations|\bclean$", s): return None
        return ("build", "ios")
    if base in ("gradlew", "gradle") and re.search(r"\b(?:bundle|assemble|install)\w*", s): return ("build", "android")
    m = re.match(r"\S*expo\s+run:(ios|android)", s)
    if m: return ("build", m.group(1))
    if re.search(r"\baltool\b.*--upload", s) or base == "iTMSTransporter": return ("store", "ios")
    if base == "fastlane":
        if re.search(r"\s(?:supply|upload_to_play_store)\b", s): return ("store", "android")
        if re.search(r"\s(?:deliver|pilot|upload_to_testflight|upload_to_app_store|testflight)\b", s): return ("store", "ios")
        if re.search(r"\s(?:gym|build_app)\b", s): return ("build", "ios")
    return None

def releases_in(command):
    c = HEREDOC.sub("\n", command).replace("\\\n", " ")
    c = re.sub(r"'[^']*'|\"[^\"]*\"", "Q", c)
    out = []
    for seg in re.split(r"\n|;|&&|\|\|?|&(?!\d)|[(){}`]", c):
        k = classify(seg)
        if k and k not in out: out.append(k)
    return out

OK = {
    "build": re.compile(r"(?:BUILD|ARCHIVE|EXPORT) SUCCEEDED|BUILD SUCCESSFUL|Build (?:successfully )?finished|Build successful", re.I),
    "store": re.compile(r"UPLOAD SUCCEEDED|No errors uploading|uploaded to App Store|Submitted your app|success\w* (?:uploaded|submitted|finished)|(?:uploaded|submitted) success\w*|✔ .*(?:submit|upload)", re.I),
    "ota": re.compile(r"success\w* published|published success\w*|Update published|✔ .*publish|OTA BÉ", re.I)}
BAD = {
    "build": re.compile(r"(?:BUILD|ARCHIVE|EXPORT) FAILED|Build failed", re.I),
    "store": re.compile(r"UPLOAD FAILED|Failed to (?:upload|submit)|Submission failed", re.I),
    "ota": re.compile(r"Failed to (?:export|publish)|OTA HA FALLAT", re.I)}

def outcome(kind, text, failed=False, alone=True):
    """'ok' o 'fail' només si la sortida ho diu; si no, 'done' (acabat sense confirmar).
    Si l'ordre feia més d'una cosa, un error general no diu quina ha fallat."""
    ok = [m.end() for m in OK[kind].finditer(text or "")]
    bad = [m.end() for m in BAD[kind].finditer(text or "")]
    if ok and (not bad or ok[-1] > bad[-1]) and not (failed and alone): return "ok"
    return "fail" if bad or failed and alone else "done"

def text_of(content):
    if isinstance(content, str): return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""

def tag(name, s):
    m = re.search(r"<%s>(.*?)</%s>" % (name, name), s, re.S)
    return m.group(1).strip() if m else None

def step_kind(name):
    if name in ("Read", "Grep", "Glob", "LS"): return "read"
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"): return "edit"
    if name == "Bash": return "run"
    if name in ("Agent", "SendMessage"): return "sub"
    if name.startswith("Web") or "chrome" in name: return "web"
    return "ask" if name == "AskUserQuestion" else "tool"

def task(p, keep):
    """Una petició amb els últims passos que ha fet l'agent per resoldre-la."""
    last = p["steps"][-1] if p["steps"] else None
    return {"id": p["n"], "text": p["text"], "start": round(p["t"]), "t": round(p["end"] or (last and (last["end"] or last["t"])) or p["t"]),
            "said": p["said"], "cnt": p["cnt"], "steps": [{**x, "t": round(x["t"]), "end": x["end"] and round(x["end"], 1)} for x in p["steps"][-keep:]]}

def probe(cmd):
    """Trossos llargs de l'ordre, per reconèixer-la després a la llista de processos."""
    return sorted(set(re.findall(r"[\w./-]{8,}", HEREDOC.sub("\n", cmd)[:3000])), key=len)[-3:]

# ---------- una conversa ----------
WANTED = (b'"type":"user"', b'"type":"assistant"', b'"type":"queue-operation"', b'"type":"system"', b'"queued_command"', b'"type":"ai-title"')

class Transcript:
    tool_name, wanted = "Claude", WANTED
    def __init__(self, path, tail=TAIL):
        self.path, self.sid = path, os.path.basename(path)[:-6]
        self.busy, self.born, self.touched = False, None, 0
        self.offset, self.rest = max(0, os.path.getsize(path) - tail), b""
        self.skip = self.offset > 0
        self.prompts, self.queue, self.open, self.jobs = [], [], {}, {}
        self.todos, self.releases, self.hits, self.count = {}, {}, [], 0
        self.cwd = self.activity = self.said = self.ask = self.summary = self.title = None

    def prune(self, commands, now):
        """Treu les ordres en segon pla que ja no tenen cap procés viu."""
        for uid, j in list(self.jobs.items()):
            if j["kind"] == "ordre" and now - j["t"] > 20 and not any(all(w in c for w in j["probe"]) for c in commands):
                del self.jobs[uid]

    def poll(self):
        st = os.stat(self.path)
        size, self.touched = st.st_size, st.st_mtime
        if size < self.offset: self.offset, self.rest = 0, b""
        if size == self.offset: return
        with open(self.path, "rb") as f:
            f.seek(self.offset); data = self.rest + f.read(); self.offset = f.tell()
        lines = data.split(b"\n"); self.rest = lines.pop()
        if self.skip and lines: lines.pop(0); self.skip = False
        for l in lines:
            if any(w in l for w in self.wanted):
                try: self.feed(json.loads(l))
                except (ValueError, KeyError, TypeError, AttributeError): pass

    def step(self, uid, k, label, t, end=None, bad=False, cmd="", out="", where=None):
        """Un pas d'un agent que no és Claude, amb la publicació que hi pugui haver a dins."""
        found = releases_in(cmd) if cmd else []
        label, k = clean(label, 110), "pub" if found else k
        p = project_in(cmd) or project_in(label) or project_of_dir(where or self.cwd)
        if p: self.hits = (self.hits + [p])[-30:]
        self.activity = {"text": label, "t": t}
        if self.prompts:
            q = self.prompts[-1]
            q["cnt"][k] = q["cnt"].get(k, 0) + 1
            q["steps"] = (q["steps"] + [{"id": uid[-8:], "k": k, "text": label, "t": t, "end": end, "bad": bad}])[-60:]
        for n, (kind, plat) in enumerate(found):
            rid = "%s-%d" % (uid[-12:], n)
            self.releases[rid] = {"id": rid, "uid": uid, "kind": kind, "platform": plat, "project": p, "text": label, "start": t, "end": end,
                                  "status": outcome(kind, out, bad, len(found) == 1) if end else "running", "sid": self.sid,
                                  "task": self.prompts[-1]["n"] if self.prompts else None}

    def close(self, t, said=None):
        self.busy = False
        for q in self.prompts:
            if not q["end"]: q["end"] = t
        if said: self.say(said)

    def say(self, text):
        self.said, self.ask = clean(bare(text), 260), question(text)
        if self.prompts: self.prompts[-1]["said"] = self.said

    def add_prompt(self, text, t):
        cmd = tag("command-name", text)
        if cmd: text = cmd + " " + (tag("command-args", text) or "")
        text = text.strip()
        if not text or text[0] == "<" or text.startswith(("[Request interrupted", "[Cross-session", "Caveat:")): return
        text = clean(text)
        if any(p["text"] == text and abs(p["t"] - t) < 900 for p in self.prompts[-3:]): return
        self.count += 1; self.ask = None
        self.prompts = (self.prompts + [{"n": self.count, "text": text, "t": t, "end": None, "steps": [], "cnt": {}, "said": None}])[-40:]

    def feed(self, d):
        k, t = d.get("type"), ts(d.get("timestamp")) or time.time()
        self.cwd = d.get("cwd") or self.cwd
        side = d.get("isSidechain")
        if k == "ai-title": self.title = clean(d.get("aiTitle"), 80); return
        if k == "queue-operation":
            op, c = d.get("operation"), d.get("content")
            if op == "enqueue": self.queue.append((text_of(c), t))
            elif op == "dequeue" and self.queue: self.queue.pop(0)
            elif op in ("remove", "popAll"):
                if op == "popAll": self.queue = []
                c = text_of(c)
                self.queue = [q for q in self.queue if q[0] != c]
                if d.get("reason") == "absorbed_mid_turn" and not c.startswith("<"): self.add_prompt(c, t)
            if op == "enqueue" and "<task-notification>" in text_of(c): self.notified(text_of(c), t)
        elif k == "system":
            if d.get("subtype") == "turn_duration":
                for p in self.prompts: p["end"] = p["end"] or t
                self.open = {}
            elif d.get("subtype") == "away_summary": self.summary = clean(d.get("content"), 300)
        elif k == "user":
            c = (d.get("message") or {}).get("content")
            for b in c if isinstance(c, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result": self.result(b, t)
            if side or d.get("isMeta") or d.get("isCompactSummary"): return
            s = text_of(c)
            if "<task-notification>" in s: self.notified(s, t)
            elif (d.get("origin") or {}).get("kind", "human") == "human" and s: self.add_prompt(s, t)
        elif k == "assistant":
            for b in (d.get("message") or {}).get("content") or []:
                if b.get("type") == "text" and not side and b["text"].strip():
                    self.say(b["text"])
                elif b.get("type") == "tool_use": self.tool(b, t, side)

    def tool(self, b, t, side):
        name, i, uid = b["name"], b.get("input") or {}, b["id"]
        cmd = i.get("command") or ""
        p = project_in(json.dumps(i, ensure_ascii=False)[:6000])
        if p: self.hits = (self.hits + [p])[-30:]
        label = i.get("description") or i.get("skill") or ""
        if not label:
            f = i.get("file_path") or i.get("path")
            b = os.path.basename(f or "")
            label = {"Read": tr("Llegeix {0}", b), "Edit": tr("Edita {0}", b), "Write": tr("Escriu {0}", b)}.get(name, name + " " + b) if f else tr("Executa una ordre") if name == "Bash" else name.split("__")[-1].replace("_", " ")
        self.activity = {"text": clean(label, 160), "t": t}
        self.open[uid] = {"text": clean(label, 120), "t": t, "kind": "subagent" if name == "Agent" else "ordre", "probe": probe(cmd)}
        found = releases_in(cmd) if name == "Bash" else []
        if self.prompts and not side:
            q, k = self.prompts[-1], "pub" if found else step_kind(name)
            q["cnt"][k] = q["cnt"].get(k, 0) + 1
            q["steps"] = (q["steps"] + [{"id": uid[-8:], "k": k, "text": clean(label, 110), "t": t, "end": None, "bad": False}])[-60:]
        if name == "Agent" or i.get("run_in_background"):
            self.jobs[uid] = self.open[uid]
        if name == "TodoWrite":
            self.todos = {str(n): {"text": clean(x.get("content"), 160), "s": x.get("status")} for n, x in enumerate(i.get("todos") or [])}
        elif name == "TaskCreate": self.todos[uid] = {"text": clean(i.get("subject"), 160), "s": "pending"}
        elif name == "TaskUpdate" and str(i.get("taskId")) in self.todos:
            if i.get("status"): self.todos[str(i["taskId"])]["s"] = i["status"]
        if name == "Bash":
            cd = re.findall(r"(?:^|[\s;&(])cd\s+[\"']?([^\s;&\"')]+)", cmd)
            where = next((x for x in map(project_in, reversed(cd)) if x), None) or project_in(cmd) or project_in(self.cwd)
            for n, (kind, plat) in enumerate(found):
                rid = "%s-%d" % (uid[-12:], n)
                self.releases[rid] = {"id": rid, "uid": uid, "kind": kind, "platform": plat, "project": where, "text": clean(label, 160),
                                      "start": t, "end": None, "status": "running", "sid": self.sid,
                                      "task": self.prompts[-1]["n"] if self.prompts else None}

    def finish(self, uid, t, text="", failed=False, stopped=False):
        mine = [r for r in self.releases.values() if r["uid"] == uid]
        for r in mine:
            if r["status"] == "running":
                r.update(status="stopped" if stopped else outcome(r["kind"], text, failed, len(mine) == 1), end=t)

    def result(self, b, t):
        uid, s = b.get("tool_use_id"), text_of(b.get("content"))
        was = self.open.pop(uid, None)
        for q in self.prompts[-3:]:
            for x in q["steps"]:
                if x["id"] == uid[-8:] and not x["end"]: x.update(end=t, bad=bool(b.get("is_error")))
        m = re.search(r"Task #(\w+) created", s)
        if m and uid in self.todos: self.todos[m.group(1)] = self.todos.pop(uid)
        if re.search(r"running in (?:the )?background|Async agent launched|moved to (?:the )?background", s[:600], re.I):
            self.jobs.setdefault(uid, was or {"text": tr("Ordre en segon pla"), "t": t, "kind": "ordre", "probe": []}); return
        self.jobs.pop(uid, None)
        self.finish(uid, t, s, bool(b.get("is_error")))

    def notified(self, s, t):
        for part in s.split("<task-notification>")[1:]:
            uid, st = tag("tool-use-id", part), tag("status", part)
            if not uid or not st or st == "running": continue
            self.jobs.pop(uid, None)
            out = ""
            f = tag("output-file", part)
            if f and any(r["uid"] == uid for r in self.releases.values()):
                try:
                    with open(f, "rb") as h:
                        h.seek(max(0, os.path.getsize(f) - 8000)); out = h.read().decode("utf8", "ignore")
                except OSError: pass
            self.finish(uid, t, out + part, st == "failed", st in ("killed", "stopped"))

# ---------- Codex ----------
def short(cmd):
    """Una ordre sense descripció, resumida: sense el cd del davant ni els blocs de codi."""
    c = HEREDOC.sub(" … ", cmd or "").strip()
    c = re.sub(r"^(?:cd\s+(?:'[^'\n]*'|\"[^\"\n]*\"|\S+?)\s*(?:&&|;|\n)\s*|export\s+\S+\s*;\s*|set\s+-\w+\s*;?\s*)+", "", c)
    return c or tr("Executa una ordre")

def ms(d, k): return d[k] / 1000 if isinstance(d.get(k), (int, float)) else None

class Codex(Transcript):
    tool_name = "Codex"
    wanted = (b'"item_completed"', b'"task_started"', b'"task_complete"', b'"turn_aborted"', b'"user_message"', b'"turn_context"',
              b'"custom_tool_call', b'"function_call')
    def __init__(self, path, tail=TAIL):
        super().__init__(path, tail)
        with open(path, "rb") as f: m = json.loads(f.readline()).get("payload") or {}
        self.full = m.get("id") or self.sid
        self.sid = "c" + self.full.replace("-", "")[-7:]
        self.cwd, self.born = m.get("cwd"), ts(m.get("timestamp"))
        self.child = "subagent" in json.dumps([m.get("source"), m.get("thread_source")])

    def feed(self, d):
        t, p = ts(d.get("timestamp")) or time.time(), d.get("payload") or {}
        k = p.get("type")
        if d.get("type") == "turn_context": self.cwd = p.get("cwd") or self.cwd
        elif k == "task_started": self.busy = True
        elif k in ("task_complete", "turn_aborted"): self.close(t, p.get("last_agent_message")); self.open = {}
        elif k in ("custom_tool_call", "function_call"):
            self.open[p.get("call_id")] = t
            if p.get("name") not in ("wait", "write_stdin"): self.activity = {"text": tr("Executa codi"), "t": t}
        elif k in ("custom_tool_call_output", "function_call_output"): self.open.pop(p.get("call_id"), None)
        elif k == "user_message": self.add_prompt(p.get("message") or "", t)
        elif k == "item_completed": self.item(p.get("item") or {}, ms(p, "started_at_ms") or t, ms(p, "completed_at_ms") or t)

    def item(self, i, t, end):
        k, uid = i.get("type"), str(i.get("id") or t)
        if k == "UserMessage":
            self.busy = True
            self.add_prompt("\n".join(c.get("text", "") for c in i.get("content") or [] if isinstance(c, dict)), t)
        elif k == "AgentMessage":
            s = "\n".join(c.get("text", "") for c in i.get("content") or [] if isinstance(c, dict)).strip()
            if s:
                self.say(s)
        elif k == "CommandExecution":
            c = i.get("command") or []
            cmd = c if isinstance(c, str) else c[-1] if len(c) > 1 else ""
            if cmd: self.step(uid, "run", short(cmd), t, end, i.get("exit_code") not in (0, None), cmd, i.get("aggregated_output") or "",
                              (i.get("cwd") or "").replace("file://", ""))
        elif k == "FileChange":
            f = [os.path.basename(x) for x in i.get("changes") or {}]
            self.step(uid, "edit", tr("Edita {0} i {1} més", ", ".join(f[:3]), len(f) - 3) if len(f) > 3 else tr("Edita {0}", ", ".join(f)), t, end, i.get("status") == "failed",
                      where=os.path.dirname(next(iter(i.get("changes") or {}), "")))
        elif k == "McpToolCall": self.step(uid, "tool", "%s: %s" % (i.get("server"), str(i.get("tool")).replace("_", " ")), t, end, i.get("status") == "failed")
        elif k == "ImageView": self.step(uid, "read", tr("Mira {0}", os.path.basename(i["path"])) if i.get("path") else tr("Mira una imatge"), t, end)
        elif k in ("Extension", "WebSearch"): self.step(uid, "web", tr("Cerca {0}", i["query"]) if i.get("query") else tr("Cerca al web"), t, end)
        elif k in ("SubAgentActivity", "CollabAgentToolCall"): self.step(uid, "sub", tr("Treballa amb un subagent"), t, end)

# ---------- Gemini ----------
KINDS = {"read": "read", "read_file": "read", "read_many_files": "read", "list_directory": "read", "glob": "read", "grep": "read", "list": "read",
         "search_file_content": "read", "grep_search": "read", "edit": "edit", "write": "edit", "write_file": "edit", "replace": "edit", "patch": "edit",
         "bash": "run", "run_shell_command": "run", "google_web_search": "web", "web_fetch": "web", "webfetch": "web", "websearch": "web",
         "task": "sub", "delegate_to_agent": "sub", "question": "ask", "ask_user": "ask"}

def tool_label(name, a, title=None):
    f = a.get("file_path") or a.get("filePath") or a.get("path") or a.get("dir_path")
    k = KINDS.get(name, "tool")
    if k == "run": return a.get("description") or short(a.get("command"))
    if k in ("read", "edit") and f:
        b = os.path.basename(str(f).rstrip("/"))
        return tr("Llegeix {0}", b) if k == "read" else tr("Edita {0}", b)
    return title or a.get("query") or a.get("pattern") or name.replace("_", " ")

class Whole(Transcript):
    """Converses que l'eina reescriu senceres: es tornen a llegir quan canvien."""
    def reset(self):
        self.prompts, self.releases, self.hits, self.count = [], {}, [], 0
        self.activity = self.said = self.ask = None

class Gemini(Whole):
    tool_name = "Gemini"
    def __init__(self, path, tail=0):
        super().__init__(path, 0)
        self.sid = "g" + hashlib.sha1(path.encode()).hexdigest()[:7]
        self.cwd = gemini_dir(os.path.basename(os.path.dirname(os.path.dirname(path))), path)
        self.stamp = None
    def poll(self):
        st = os.stat(self.path)
        if st.st_mtime == self.stamp or st.st_size > TAIL * 2: return
        raw = Path(self.path).read_text()
        if self.path.endswith(".jsonl"):
            d = {"messages": [x for x in map(json.loads, raw.splitlines()) if isinstance(x, dict) and x.get("type") in ("user", "gemini")]}
        else: d = json.loads(raw)
        self.stamp = self.touched = st.st_mtime
        self.reset(); self.born = ts(d.get("startTime")) or self.born
        last = None
        for m in d.get("messages") or []:
            t, c = ts(m.get("timestamp")) or st.st_mtime, m.get("content")
            c = c if isinstance(c, str) else "\n".join(x if isinstance(x, str) else x.get("text", "") for x in (c if isinstance(c, list) else [c or {}]))
            last = m
            if m.get("type") == "user":
                self.close(t); self.add_prompt(c, t)
            elif m.get("type") == "gemini":
                if c.strip():
                    self.say(c)
                for x in m.get("toolCalls") or []:
                    a, end = x.get("args") or {}, ts(x.get("timestamp")) or t
                    self.step(str(x.get("id")), KINDS.get(x.get("name"), "tool"), tool_label(x.get("name") or "", a, x.get("displayName")), t, max(t, end),
                              x.get("status") == "error", a.get("command") or "", str(x.get("resultDisplay") or ""))
        self.busy = bool(last) and (last.get("type") == "user" or bool(last.get("toolCalls")))
        if not self.busy: self.close(st.st_mtime)

_hashes = {}
def gemini_dir(name, path):
    """Gemini desa cada projecte amb el sha256 de la seva carpeta, o amb un nom i un fitxer .project_root."""
    try: return Path(os.path.dirname(os.path.dirname(path)), ".project_root").read_text().strip()
    except OSError: pass
    if not _hashes:
        for d in [HOME, APPS] + glob.glob(APPS + "/*") + glob.glob(APPS + "/*/*") + glob.glob(HOME + "/*"):
            _hashes[hashlib.sha256(d.encode()).hexdigest()] = d
    return _hashes.get(name) or (os.path.join(APPS, name) if name in projects() else None)

# ---------- opencode ----------
class Opencode(Whole):
    tool_name = "opencode"
    def __init__(self, path, tail=0):
        super().__init__(path, 0)
        self.root, self.full, self.stamp = path.split("/session/")[0], os.path.basename(path)[:-5], None
        self.sid = "o" + hashlib.sha1(self.full.encode()).hexdigest()[:7]
    def poll(self):
        msgs = os.path.join(self.root, "message", self.full)
        stamp = max([os.path.getmtime(self.path)] + ([os.path.getmtime(msgs)] if os.path.isdir(msgs) else []))
        if stamp == self.stamp and time.time() - stamp > 900: return
        self.stamp = stamp
        d = json.loads(Path(self.path).read_text()); self.reset()
        self.child, self.cwd, self.title = bool(d.get("parentID")), d.get("directory"), clean(d.get("title"), 80)
        self.born, self.touched = d["time"]["created"] / 1000, max(stamp, d["time"].get("updated", 0) / 1000)
        ms_ = sorted((json.loads(Path(f).read_text()) for f in glob.glob(msgs + "/*.json")), key=lambda m: m["time"]["created"])
        for m in ms_[-120:]:
            t = m["time"]["created"] / 1000
            parts = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(os.path.join(self.root, "part", m["id"], "*.json")))]
            text = "\n".join(x.get("text", "") for x in parts if x.get("type") == "text" and not x.get("synthetic"))
            if m.get("role") == "user": self.close(t); self.add_prompt(text or (m.get("summary") or {}).get("title") or "", t); continue
            if text.strip():
                self.say(text)
            for x in parts:
                if x.get("type") != "tool": continue
                q, a = x.get("state") or {}, (x.get("state") or {}).get("input") or {}
                tm = q.get("time") or {}
                self.step(x["id"], KINDS.get(x.get("tool"), "tool"), tool_label(x.get("tool") or "", a, q.get("title")), ms(tm, "start") or t, ms(tm, "end"),
                          q.get("status") == "error", a.get("command") or "", str(q.get("output") or ""))
        last = ms_[-1] if ms_ else None
        self.busy = bool(last) and (last.get("role") == "user" or not last["time"].get("completed"))
        if not self.busy: self.close(self.touched)

SOURCES = ((Codex, HOME + "/.codex/sessions/*/*/*/*.jsonl", "codex"), (Gemini, HOME + "/.gemini/tmp/*/chats/session-*.json*", "gemini"),
           (Opencode, HOME + "/.local/share/opencode/storage/session/*/*.json", "opencode"))
# eines que no deixen un historial que sapiguem llegir: només es veu que són obertes
ONLY_PROCESS = {"cursor-agent": "Cursor", "copilot": "Copilot", "aider": "Aider", "amp": "Amp", "droid": "Droid", "goose": "Goose", "qwen": "Qwen", "kimi": "Kimi"}

def tool_processes(rows):
    """eina -> [pid] dels programes d'agents oberts, sense comptar-ne els fills."""
    kind = {}
    for pid, r in rows.items():
        w = r["c"].split()[:2]
        for i, x in enumerate(w):
            b = re.sub(r"\.(?:js|mjs|py)$", "", os.path.basename(x))
            if b in ONLY_PROCESS or b in ("codex", "gemini", "opencode"): kind[pid] = b; break
            if b not in ("node", "bun", "python", "python3", "Python"): break
    out = {}
    for pid, b in kind.items():
        if kind.get(rows[pid]["pp"]) != b: out.setdefault(b, []).append(pid)
    return out

_cwds = {}
def cwd_of(pid):
    if pid not in _cwds:
        try:
            o = subprocess.run(["/usr/sbin/lsof", "-a", "-d", "cwd", "-p", str(pid), "-Fn"], capture_output=True, text=True, timeout=5).stdout
            _cwds[pid] = next((l[1:] for l in o.splitlines() if l.startswith("n")), None)
        except (OSError, subprocess.SubprocessError): return None
    return _cwds[pid]

# ---------- processos ----------
def seconds(e):
    d, _, r = e.rpartition("-")
    n = 0
    for x in r.split(":"): n = n * 60 + int(x)
    return n + int(d or 0) * 86400

def process_kind(c):
    argv0 = os.path.basename(c.split(" ", 1)[0])
    if argv0 in ("grep", "rg", "tail", "ps") or re.match(r"\S*(?:bash|zsh|sh) -\w*c\b", c): return None
    if "GradleDaemon" in c: return ("Gradle (daemon)", None)
    if "GradleWrapperMain" in c: c = "gradlew " + c.split("GradleWrapperMain", 1)[1]
    r = classify(re.sub(r"^(?:\S*/)?(?:node|ruby|bash|sh|npm exec)\s+(?:--\S+\s+)*", "", c))
    if r: return ({"ota": tr("Publicació OTA"), "build": tr("Build"), "store": tr("Enviament"), "build-ios": tr("Build iOS"), "build-android": tr("Build Android"),
                   "store-ios": tr("Enviament iOS"), "store-android": tr("Enviament Android")}[r[0] if r[0] == "ota" or r[1] == "all" else "-".join(r)], r)
    if re.search(r"\bxcodebuild\b.*\btest", c): return (tr("Tests d'Xcode"), None)
    m = re.search(r"\bexpo(?:/bin/cli)?\s+(start|export)\b", c)
    if m: return ("Metro" if m.group(1) == "start" else tr("Export d'Expo"), None)
    if argv0.startswith("qemu-system"): return (tr("Emulador Android"), None)
    if c.endswith("/MacOS/Simulator") or "/MacOS/Simulator " in c: return (tr("Simulador iOS"), None)
    if "--headless" in c and "--type=" not in c: return ("Chrome headless", None)
    if re.search(r"\b(?:vite|next dev|wrangler dev|firebase emulators)\b", c) and argv0 == "node": return (tr("Servidor web"), None)
    return None

def read_ps():
    out = subprocess.run(["ps", "-axo", "pid=,ppid=,tty=,etime=,%cpu=,rss=,command="], capture_output=True, text=True,
                         errors="ignore", env={**os.environ, "LC_ALL": "C"}, timeout=10).stdout
    rows = {}
    for l in out.splitlines():
        try:
            pid, pp, tty, et, cpu, rss, c = l.split(None, 6)
            rows[int(pid)] = {"pp": int(pp), "tty": tty, "age": seconds(et), "cpu": float(cpu), "mb": int(rss) // 1024, "c": c}
        except ValueError: pass
    return rows

def terminal_of(pid, rows):
    """La pestanya on corre un agent: el seu tty i l'app de terminal d'on penja. None si no en té."""
    tty, app, seen = rows.get(pid, {}).get("tty") or "", None, set()
    if not re.fullmatch(r"ttys\d+", tty): return None
    while pid in rows and pid not in seen:
        m = re.match(r"(?:/[^/]+)*?/([^/]+)\.app/Contents/MacOS/", rows[pid]["c"])
        if m: app = m.group(1)
        seen.add(pid); pid = rows[pid]["pp"]
    return {"tty": tty, "app": app} if app else None

# ---------- tot junt ----------
class Collector:
    def __init__(self, history=HISTORY):
        self.trans, self.history, self.seen, self.saved = {}, history, {}, None
        self.files, self.listed, self.names, self.named = [], 0, {}, 0
        self.icons, self.pace = Icons(), Pace(os.path.join(os.path.dirname(history), "pace.json"))
        try: self.past = {r["id"]: r for r in json.loads(Path(history).read_text())}
        except (OSError, ValueError): self.past = {}

    def sessions(self, rows):
        out = {}
        for f in glob.glob(CLAUDE + "/sessions/*.json"):
            try: d = json.loads(Path(f).read_text())
            except (OSError, ValueError): continue
            if d.get("pid") in rows and "claude" in rows[d["pid"]]["c"]: out[d["sessionId"]] = d
        return out

    def snapshot(self):
        now, rows = time.time(), read_ps()
        live = self.sessions(rows)
        def read(job):
            cls, f = job
            try:
                sid = os.path.basename(f)[:-6]
                if f not in self.trans:
                    if sid not in live and now - os.path.getmtime(f) > (DAYS if cls is Transcript else RECENT) * 86400: return
                    t = cls(f, TAIL if sid in live or cls is Codex else TAIL // 4); t.poll(); self.trans[f] = t
                else: self.trans[f].poll()
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass
        if now - self.listed > 10:
            self.listed = now
            self.files = [(Transcript, f) for f in glob.glob(CLAUDE + "/projects/*/*.jsonl")] + [(c, f) for c, g, _ in SOURCES for f in glob.glob(g)]
        files = self.files
        if self.trans: [read(f) for f in files]
        else:
            with ThreadPoolExecutor(4) as ex: list(ex.map(read, files))
        by_sid = {t.sid: t for t in self.trans.values()}
        pid_sid = {d["pid"]: s for s, d in live.items()}
        under = {s: [] for s in live}
        for pid, x in rows.items():
            up, seen = x["pp"], set()
            while up in rows and up not in seen:
                if up in pid_sid: under[pid_sid[up]].append(x["c"]); break
                seen.add(up); up = rows[up]["pp"]
        for s in live:
            if s in by_sid: by_sid[s].prune(under[s], now)

        agents, tools, found = [], tool_processes(rows), []
        for sid, d in live.items():
            found.append((sid, by_sid.get(sid), {"term": terminal_of(d["pid"], rows), "tool": "Claude", "name": d.get("name"), "cwd": d.get("cwd"), "started": d["startedAt"] / 1000,
                          "status": {"idle": "done", "shell": "background", "waiting": "waiting"}.get(d.get("status"), "working"), "asks": d.get("status") == "waiting" and str(d.get("waitingFor") or "").strip(),
                          "since": (d.get("statusUpdatedAt") or d["startedAt"]) / 1000}))
        self.codex_names(now)
        hosts, closed = {c.tool_name: tools.get(b, []) for c, _, b in SOURCES}, []
        for t in self.trans.values():
            if t.sid in live or getattr(t, "child", False) or not t.prompts: continue
            up, quiet = hosts.get(t.tool_name) or [], now - t.touched
            on = bool(up) and quiet < 3 * 3600 and t.touched > now - max(rows[p]["age"] for p in up)
            name = self.names.get(getattr(t, "full", "")) or t.title or t.prompts[-1]["text"]
            m = {"tool": t.tool_name, "name": name, "cwd": t.cwd, "started": t.born or t.prompts[0]["t"], "since": t.touched,
                 "status": ("working" if t.busy and quiet < 2700 else "done") if on else "closed"}
            if m["status"] == "working": m["since"] = t.prompts[-1]["t"]
            if on and len({rows[p]["tty"] for p in up}) == 1: m["term"] = terminal_of(up[0], rows)  # amb més d'un obert no se sap quin és
            (found if on else closed).append((t.sid, t, m))
        closed.sort(key=lambda x: -x[2]["since"])
        for tool in dict.fromkeys(x[2]["tool"] for x in closed): found += [x for x in closed if x[2]["tool"] == tool][:5]
        for b, pids in tools.items():
            for pid in pids if b in ONLY_PROCESS else []:
                born = now - rows[pid]["age"]
                found.append(("x%d" % pid, None, {"tool": ONLY_PROCESS[b], "name": tr("{0} obert", ONLY_PROCESS[b]), "cwd": cwd_of(pid), "started": born,
                              "since": born, "status": "background"}))
        for sid, t, d in found:
            home = project_of_dir(d["cwd"])
            proj = home
            if t and t.hits: proj = max(set(t.hits), key=lambda p: (t.hits.count(p), p == home))
            if t and t.ask and d["status"] in ("done", "background"): d["status"] = "waiting"
            st, off = d["status"], d["status"] == "closed"
            a = {"id": sid[:8], "tool": d["tool"], "name": clean(d["name"] or tr("Sense nom"), 80), "project": proj, "status": st,
                 "since": d["since"], "started": d["started"], "term": d.get("term"),
                 "done": [], "doing": [], "todo": [], "jobs": [], "now": None, "said": None, "doneCount": 0}
            if t:
                last = t.prompts[-1] if t.prompts else None
                active = [p for p in t.prompts if st in ("working", "background") and (not p["end"] or p is last)]
                done = [p for p in t.prompts if p not in active]
                a["doneCount"] = len(done)
                a["done"] = [task(p, (12 if off else 40) if n < 4 else 0) for n, p in reversed(list(enumerate(reversed(done[-6 if off else -12:]))))]
                a["doing"] = [task(p, 60) for p in active[-4:]]
                a["todo"] = [{"text": clean(q), "t": x} for q, x in t.queue if q and not q.startswith(("<", "[Cross-session"))][:10]
                a["steps"] = [{"text": x["text"], "s": x["s"]} for x in t.todos.values() if x["s"] != "deleted"][-12:]
                a["jobs"] = [{k: j[k] for k in ("text", "t", "kind")} for j in sorted(t.jobs.values(), key=lambda j: j["t"])[-6:]]
                a["now"] = t.activity if st in ("working", "background") else None
                a["said"] = (t.ask if st == "waiting" else None) or t.said or t.summary
            if d.get("asks"): a["said"] = tr("Et demana permís per continuar") if "permission" in d["asks"] else tr("T'ha obert una pregunta al terminal")
            agents.append(a)
        agents.sort(key=lambda a: a["started"]); cwds = {sid[:8]: d["cwd"] for sid, _, d in found}
        project_of = {a["id"]: a["project"] for a in agents}

        # processos, amb l'agent que els ha obert
        procs = []
        line = turns.tickets(); queued, going, loose_ones = {t["pid"] for t in line}, {}, []
        kinds = {pid: k for pid, k in ((pid, process_kind(r["c"])) for pid, r in rows.items()) if k}
        for pid, k in kinds.items():
            r, up, owner, nested, seen = rows[pid], rows[pid]["pp"], None, False, set()
            while up in rows and up not in seen:
                seen.add(up)
                if up in kinds and kinds[up][0] == k[0]: nested = True
                if up in pid_sid: owner = pid_sid[up]; break
                up = rows[up]["pp"]
            if k[1] and k[1][0] == "build":
                for q in (seen | {pid}) & queued: going.setdefault(q, set()).add(k[1][1])
            if nested: continue
            loose = bool(k[1]) and k[1][0] == "build" and not (seen | {pid}) & queued and not (re.search(r"\beas(?:-cli\S*)?\s+build\b", r["c"]) and "--local" not in r["c"])
            proj = project_in(r["c"]) or project_of.get((owner or "")[:8]) or (project_of_dir(cwd_of(pid)) if k[1] else None)
            turn = next((t["id"] for t in line if t["pid"] in seen | {pid}), None)
            procs.append({"stop": turn or "x%d-%d" % (pid, round((now - r["age"]) / 10) * 10), "pid": pid, "label": k[0], "project": proj, "agent": owner and owner[:8], "start": round((now - r["age"]) / 10) * 10,
                          "cpu": round(r["cpu"] / 5) * 5, "mb": round(r["mb"] / 50) * 50, "rel": k[1]})
            if loose: loose_ones.append(procs[-1] | {"rel": k[1][1]})

        # publicacions: les ordres dels agents i, si un script les amaga, el procés mateix
        rel = {k: dict(v) for k, v in self.past.items()}
        for t in self.trans.values():
            for r in t.releases.values(): rel[r["id"]] = dict(r)
        alive = set()
        for p in procs:
            if not p["rel"]: continue
            kind, plat = p["rel"]
            twin = any(r["status"] == "running" and r["kind"] == kind and (r.get("sid") or "")[:8] == (p["agent"] or "") and plat in (r["platform"], "all")
                       or r["status"] == "running" and r["platform"] == "all" and r["kind"] == kind and r["project"] == p["project"]
                       for r in rel.values() if not str(r["id"]).startswith("p"))
            if twin: continue
            rid = next((k for k in self.seen if k.startswith("p%d-" % p["pid"])), "p%d-%d" % (p["pid"], p["start"]))
            alive.add(rid)
            self.seen.setdefault(rid, {"id": rid, "uid": None, "kind": kind, "platform": plat, "project": p["project"],
                                       "text": tr("{0} (detectat pel procés)", p["label"]), "start": p["start"], "end": None, "status": "running",
                                       "sid": p["agent"]})
        for rid, r in self.seen.items():
            if rid not in alive and r["status"] == "running": r.update(status="done", end=now)
            known = any(x["uid"] and x["kind"] == r["kind"] and x["project"] == r["project"] and abs(x["start"] - r["start"]) < 45 for x in rel.values())
            if known: rel.pop(rid, None)
            else: rel[rid] = dict(r)
        for r in rel.values():
            if r["status"] != "running" or r["id"] in alive: continue
            sid = next((s for s in live if s[:8] == (r.get("sid") or "")[:8]), None)
            t = by_sid.get(sid) if sid else None
            if not t or (r["uid"] not in t.open and r["uid"] not in t.jobs) or live[sid].get("status") == "idle" and r["uid"] not in t.jobs:
                r.update(status="done", end=r["end"] or r["start"])
        rel = sorted(rel.values(), key=lambda r: r["start"], reverse=True)[:200]
        self.save(rel); self.pace.learn(rel)
        rel, groups = [dict(r) for r in rel], {}
        for r in rel:
            if r["status"] == "running" and r["uid"]: groups.setdefault(r["uid"], []).append(r)
        for g in groups.values():
            if len(g) < 2: continue
            g.sort(key=lambda r: int(r["id"].rsplit("-", 1)[1]))
            for r, st in zip(g, chain(g, [p["rel"] for p in procs if p["rel"] and p["agent"] == g[0]["sid"][:8]])): r["status"] = st
        names = {a["id"]: a["name"] for a in agents}
        shown = [{k: r[k] for k in ("id", "kind", "platform", "project", "text", "start", "end", "status")}
                 | {"agent": names.get((r.get("sid") or "")[:8]), "aid": (r.get("sid") or "")[:8], "task": r.get("task")} for r in rel if now - r["start"] < DAYS * 86400][:60]
        for r in shown:  # el progrés compta des que el procés compila, no des que es va demanar
            p = r["status"] == "running" and r["kind"] in ("build", "ota") and next((p for p in procs if p["rel"] and p["rel"][0] == r["kind"] and p["rel"][1] in (r["platform"], "all") and (p["project"] == r["project"] or p["agent"] and p["agent"] == r["aid"])), None)
            if p: r["since"], r["expect"] = p["start"], self.pace.of(r["project"], ["ota"] if r["kind"] == "ota" else ["ios", "android"] if r["platform"] == "all" else [r["platform"]])
        for p in procs: p["pub"] = bool(p.pop("rel"))
        procs.sort(key=lambda p: (p["project"] or "~", p["label"], p["pid"]))

        roots = {r["project"]: icon_root(r["project"], None) for r in shown if r["project"]} | {a["project"]: icon_root(a["project"], cwds.get(a["id"])) for a in agents if a["project"]}
        icons = {p: i for p, i in ((p, self.icons.get(d)) for p, d in roots.items() if d) if i}

        last_ota = {}
        for f in glob.glob(APPS + "/*/.expo/eoas-last-publish-prod") + glob.glob(APPS + "/*/*/.expo/eoas-last-publish-prod"):
            p = project_in(f)
            if p: last_ota[p] = max(last_ota.get(p, 0), os.path.getmtime(f))
        return {"v": 1, "at": now, "days": DAYS, "agents": agents, "releases": shown, "processes": procs[:60], "icons": icons, "lastOta": last_ota, "turns": build_turns(agents, line, loose_ones, going, self.pace), "devices": devices(agents)}

    def codex_names(self, now):
        f = HOME + "/.codex/session_index.jsonl"
        try:
            if os.path.getmtime(f) == self.named: return
            self.named = os.path.getmtime(f)
            for l in Path(f).read_text().splitlines():
                d = json.loads(l); self.names[d["id"]] = clean(d.get("thread_name"), 80)
        except (OSError, ValueError, KeyError): pass

    def save(self, rel):
        s = json.dumps([r for r in rel if r["status"] != "running"], ensure_ascii=False)
        if s == self.saved: return
        try:
            os.makedirs(os.path.dirname(self.history), exist_ok=True)
            Path(self.history + ".tmp").write_text(s); os.replace(self.history + ".tmp", self.history); self.saved = s
        except OSError: pass

def chain(rows, active):
    """Una ordre que encadena passos: en marxa el que té procés, fets els d'abans, previstos els de després."""
    hit = [n for n, r in enumerate(rows) if any(k == r["kind"] and p in (r["platform"], "all") for k, p in active)]
    return ["running" if n in hit else "done" if hit and n < max(hit) else "planned" for n in range(len(rows))]

def devices(agents, path=DEVICES, points=90):
    """Torns, cua i rendiment dels telèfons compartits. None si aquest Mac no fa servir el gestor de torns."""
    try:
        s = json.loads(Path(path).read_text())
        ids, names = {a["id"] for a in agents}, {a["name"]: a["id"] for a in agents}
        def who(q):
            sid = (q.get("sid") or "")[:8]
            return {"who": clean(q["who"], 80), "aid": sid if sid in ids else names.get(clean(q["who"], 80)), "task": clean(q["task"], 200)}
        thin = lambda l: l[::-1][::max(1, -(-len(l) // points))][::-1]  # conserva sempre l'última lectura
        out = []
        for k, d in s["devices"].items():
            L = d.get("lease")
            out.append({f: d.get(f) for f in ("name", "online", "temp", "battery", "cooling", "app")} | {
                "id": k, "external": d.get("external") and device_text(d["external"]), "lease": L and who(L) | {"since": L["since"], "until": L["until"], "paused": int(L.get("noPerf") or 0)},
                "queue": [who(q) | {"min": q["min"], "asked": q["asked"]} for q in d["queue"]],
                "perf": thin(d.get("perfHist") or []), "temps": thin(d.get("hist") or [])})
        for k, d in (s.get("sims") or {}).items():  # simuladors: sense temperatura, bateria ni rendiment
            L = d.get("lease")
            out.append({"id": k, "name": device_text(d["name"]), "sim": True, "online": True, "up": bool(d.get("up")), "error": clean(device_text(d.get("error") or ""), 160), "temp": None, "battery": None,
                "cooling": False, "external": None, "app": None, "perf": [], "temps": [],
                "lease": L and who(L) | {"since": L["since"], "until": L["until"], "ready": bool(L.get("ready")), "paused": 0},
                "queue": [who(q) | {"min": q["min"], "asked": q["asked"]} for q in d["queue"]]})
        return {"at": s["updated"], "limits": s.get("limits") or {"hot": 40, "cool": 36, "critical": 43}, "list": out,
                "events": [{"at": e["at"], "dev": e["dev"], "text": clean(device_text(e["text"]), 200)} for e in s["events"][:20]],
                "stats": [{"who": clean(w, 80), "dev": k} | x for w, ds in (s.get("stats") or {}).items() for k, x in ds.items()][:40],
                "since": s.get("statsSince"), "mac": s.get("mac"), "macHist": thin(s.get("macHist") or [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError): return None

class Pace:
    """Quant sol trigar cada compilació, segons les anteriors. Només serveix per calcular un progrés aproximat."""
    USUAL = {"ios": 600, "android": 720, "mac": 180, "web": 120, "ota": 180, "github": 60}
    def __init__(self, path, done=None):
        self.path, self.done, self.stamp, self.rel = path, done or os.path.join(turns.DIR, ".done"), None, {}
        try: self.d = json.loads(Path(path).read_text()); self.d["at"] + 0; self.d["took"].items()
        except (OSError, ValueError, KeyError, TypeError, AttributeError): self.d = {"at": 0, "took": {}}
    @staticmethod
    def middle(l): l = sorted(l or []); return l[len(l) // 2] if l else None
    @staticmethod
    def keys(cmd, cwd, target): return ["%s|%s" % (cwd, cmd)] + (["%s|%s" % (project_of_dir(cwd), "+".join(target))] if target else [])
    def learn(self, rel):
        self.rel = {}
        for r in rel:
            s = r["end"] and r["end"] - r["start"]
            if r["status"] in ("ok", "done") and str(r["id"]).startswith("p") and s and s >= (20 if r["kind"] == "ota" else 60) and r["kind"] in ("build", "ota"):
                k = "ota" if r["kind"] == "ota" else r["platform"]
                for p in (r["project"], None): self.rel.setdefault((p, k), []).append(s)
        try:
            if os.lstat(turns.DIR).st_uid != os.getuid() or os.path.getmtime(self.done) == self.stamp: return
            self.stamp, fresh, top = os.path.getmtime(self.done), False, self.d["at"]
            for l in Path(self.done).read_text().splitlines():
                try: x = json.loads(l); at, s = float(x["at"]), float(x["s"]); keys = self.keys(x["cmd"], x["cwd"], x.get("target") or [])
                except (ValueError, KeyError, TypeError): continue
                if at <= self.d["at"] or s < 5: continue
                for k in keys: self.d["took"][k] = (self.d["took"].pop(k, []) + [s])[-7:]
                fresh, top = True, max(top, at)
            if fresh:
                self.d = {"at": top, "took": dict(list(self.d["took"].items())[-400:])}
                Path(self.path + ".tmp").write_text(json.dumps(self.d, ensure_ascii=False)); os.replace(self.path + ".tmp", self.path)
        except OSError: pass
    def one(self, project, k): return self.middle(self.rel.get((project, k))) or self.middle(self.rel.get((None, k))) or self.USUAL.get(k, 600)
    def of(self, project, target): return round(sum(self.one(project, k) for k in target) or 600)
    def turn(self, t, project, target):
        return round(next((m for m in (self.middle(self.d["took"].get(k)) for k in self.keys(t.get("cmd"), t.get("cwd"), target)) if m), None) or self.of(project, target))

_targets = {}
def build_turns(agents, line, procs, going, pace):
    """Qui compila, amb torn o sense, i qui s'espera. None si la cua no està activada."""
    if not line and not os.path.exists(os.path.join(turns.TOOLS, "turns-hook.sh")): return None
    project_of = {a["id"]: a["project"] for a in agents}
    def who(t): s = t.get("sid") or ""; return next((i for i in (s[:8], s[-8:]) if i in project_of), None)  # Codex es reconeix pel final
    def target(t):
        """El que compila ara mateix segons els seus processos; si encara s'espera, el que diu l'ordre."""
        now = {x for x in going.get(t["pid"], ()) if x in ("ios", "android")}
        if now: return sorted(now)
        if t["id"] not in _targets:
            try: _targets[t["id"]] = t["target"] if t.get("target") else sorted(turns.targets(t.get("cmd") or "", t.get("cwd")) - {"?"})
            except Exception: _targets[t["id"]] = []
        return _targets[t["id"]]
    home = lambda t: project_of.get(who(t)) or project_of_dir(t.get("cwd"))
    out = [{"stop": t["id"], "lane": turns.lane(t), "target": target(t), "id": t["id"], "expect": t.get("since") and pace.turn(t, home(t), target(t)), "project": home(t), "aid": who(t), "cmd": clean(t.get("cmd") or "", 160), "asked": t.get("asked"), "since": t.get("since"), "moves": bool(t.get("moves")) and not t.get("since")} for t in line]
    both = lambda p: ["ios", "android"] if p["rel"] == "all" else [p["rel"]]
    out += [{"stop": p["stop"], "lane": "build", "target": both(p), "expect": pace.of(p["project"], both(p)), "id": "p%d" % p["pid"], "project": p["project"], "aid": p["agent"], "cmd": p["label"], "asked": p["start"], "since": p["start"], "loose": True} for p in procs]
    return sorted(out, key=lambda t: (0, t["asked"] or 0) if t["since"] else (1, 0))  # els que esperen ja venen en ordre

def dump(x): return json.dumps(x, ensure_ascii=False, separators=(",", ":"))

def attempt(c):
    """Una foto en JSON, o None si aquest cop ha fallat (amb el Mac encallat, ps pot trigar massa). La següent ja anirà bé."""
    try: return dump(c.snapshot())
    except Exception as e: print("%s %s: %s" % (time.strftime("%F %T"), type(e).__name__, str(e)[:300]), file=sys.stderr, flush=True)

def stream(c, wait=time.sleep):
    while True:
        s = attempt(c)
        if s: print(s, flush=True)
        wait(TICK)

def serve():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    box, cond = {"s": None}, threading.Condition()
    def loop():
        c = Collector()
        while True:
            s = attempt(c)
            if s:
                with cond: box["s"] = s; cond.notify_all()
            time.sleep(TICK)
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            # Cap altra web pot llegir això amb un domini que apunti a 127.0.0.1
            if self.headers.get("Host") not in ("127.0.0.1:%d" % PORT, "localhost:%d" % PORT): return self.send_error(403)
            if self.path == "/":
                b = Path(HERE, "index.html").read_bytes()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path == "/events":
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store"); self.end_headers()
                try:
                    with cond: s = box["s"]
                    while True:
                        if s: self.wfile.write(("data: %s\n\n" % s).encode()); self.wfile.flush()
                        with cond: cond.wait(20); s = box["s"]
                except OSError: pass
            else: self.send_error(404)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), H); server.daemon_threads = True
    threading.Thread(target=loop, daemon=True).start()
    print("Botview: http://127.0.0.1:%d" % PORT, flush=True)
    server.serve_forever()

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "--serve"
    if "BOTVIEW_LANG" not in os.environ: LANG = mac_language()
    if mode == "--once": print(dump(Collector().snapshot()))
    elif mode == "--stream":
        try: stream(Collector())
        except (BrokenPipeError, KeyboardInterrupt): os._exit(0)
    else: serve()
