// Botview: finestra amb el diagrama, icona a la barra de menús i el recol·lector com a procés fill.
import AppKit
import ServiceManagement
import WebKit

/// A text in the language of the Mac. The Catalan in the code is the key; the rest are in Resources/*.lproj, and tools/strings.py checks that none is missing.
func L(_ key: String.LocalizationValue) -> String { String(localized: key) }
/// The page and the collector carry their own texts: they are told which language the app is using.
let language = Bundle.main.preferredLocalizations.first ?? "en"

struct Agent: Decodable { let id: String; let tool: String; let name: String; let project: String?; let status: String; let term: Tab? }
struct Tab: Decodable { let tty: String; let app: String }
struct Snapshot: Decodable { let agents: [Agent] }

/// Executa el recol·lector i entrega cada línia de JSON.
final class Collector {
    var onLine: ((Data) -> Void)?
    var onStop: ((String) -> Void)?
    private var process: Process?
    private var buffer = Data()

    func start() {
        stop()
        let p = Process(), out = Pipe(), err = Pipe()
        let folder = Bundle.main.resourceURL!.appendingPathComponent("collector")
        p.executableURL = folder.appendingPathComponent("collector")
        p.arguments = ["--stream"]
        p.environment = ProcessInfo.processInfo.environment.merging(["BOTVIEW_LANG": language]) { $1 }
        p.standardOutput = out
        p.standardError = err
        p.standardInput = FileHandle.nullDevice
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { if self?.process === p { self?.receive(d) } }
        }
        p.terminationHandler = { [weak self] p in
            let text = String(decoding: err.fileHandleForReading.availableData.suffix(300), as: UTF8.self)
            DispatchQueue.main.async {
                guard self?.process === p else { return }
                self?.process = nil
                self?.onStop?(text)
            }
        }
        process = p
        do { try p.run() } catch { process = nil; onStop?(error.localizedDescription) }
    }

    func stop() {
        let p = process
        process = nil
        buffer.removeAll()
        if p?.isRunning == true { p?.terminate() }
    }

    private func receive(_ d: Data) {
        buffer.append(d)
        // només interessa l'última foto completa
        guard let end = buffer.lastIndex(of: 10) else { return }
        let lines = buffer[..<end].split(separator: 10)
        buffer = Data(buffer[buffer.index(after: end)...])
        if let last = lines.last { onLine?(Data(last)) }
    }
}

/// Porta al davant la pestanya de terminal on corre un agent.
enum Focus {
    /// Troba la pestanya pel seu tty. El tty arriba com a argument, mai dins del codi.
    private static let scripts = [
        "Terminal": """
        on run a
          tell application "Terminal"
            repeat with w in windows
              repeat with t in tabs of w
                if tty of t is item 1 of a then
                  if miniaturized of w then set miniaturized of w to false
                  set selected of t to true
                  set index of w to 1
                  activate
                  return "ok"
                end if
              end repeat
            end repeat
          end tell
        end run
        """,
        "iTerm": """
        on run a
          tell application "iTerm"
            repeat with w in windows
              repeat with t in tabs of w
                repeat with s in sessions of t
                  if tty of s is item 1 of a then
                    select w
                    select t
                    select s
                    activate
                    return "ok"
                  end if
                end repeat
              end repeat
            end repeat
          end tell
        end run
        """,
    ]

    static func go(_ tab: Tab) {
        guard tab.tty.range(of: "^ttys[0-9]+$", options: .regularExpression) != nil else { return }
        let key = tab.app.hasPrefix("iTerm") ? "iTerm" : tab.app
        guard let script = scripts[key] else {
            // els altres terminals no deixen triar pestanya: almenys, l'app al davant
            let app = NSWorkspace.shared.runningApplications.first { $0.bundleURL?.deletingPathExtension().lastPathComponent == tab.app }
            if app?.activate() != true { tell(L("No s'ha pogut obrir \(tab.app)."), "") }
            return
        }
        // en segon pla: el primer cop, macOS demana permís i osascript s'espera a la resposta
        DispatchQueue.global(qos: .userInitiated).async {
            let p = Process(), out = Pipe()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
            p.arguments = ["-e", script, "/dev/" + tab.tty]
            p.standardOutput = out
            p.standardError = out
            do { try p.run() } catch { return DispatchQueue.main.async { tell(L("No s'ha pogut anar al terminal."), error.localizedDescription) } }
            let text = String(decoding: out.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            p.waitUntilExit()
            if text.hasPrefix("ok") { return }
            DispatchQueue.main.async {
                if text.contains("-1743") { denied(tab.app) } else { tell(L("No s'ha trobat aquesta pestanya."), p.terminationStatus == 0 ? L("Potser s'acaba de tancar.") : text) }
            }
        }
    }

    private static func tell(_ title: String, _ text: String) {
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        a.runModal()
    }

    private static func denied(_ app: String) {
        let a = NSAlert()
        a.messageText = L("Botview no té permís per canviar de pestanya.")
        a.informativeText = L("Activa \(app) a Privacitat i seguretat, Automatització, Botview.")
        a.addButton(withTitle: L("Obre els permisos"))
        a.addButton(withTitle: L("Ara no"))
        if a.runModal() == .alertFirstButtonReturn { NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation")!) }
    }
}

/// The language menu. The choice is saved where macOS saves its own per-app language, so System Settings and this menu always agree.
@MainActor final class LanguageMenu: NSObject, NSMenuItemValidation {
    static let shared = LanguageMenu()
    static let all = [("ca", "Català"), ("es", "Español"), ("en", "English"), ("fr", "Français"), ("de", "Deutsch"), ("ja", "日本語")]
    private static let key = "AppleLanguages" as CFString, me = Bundle.main.bundleIdentifier ?? ""
    /// Nil: the language of the Mac.
    static func chosen(_ domain: String = me) -> String? {
        let l = (CFPreferencesCopyValue(key, domain as CFString, kCFPreferencesCurrentUser, kCFPreferencesAnyHost) as? [String])?.first; return l.flatMap { l in all.first { l.hasPrefix($0.0) }?.0 }
    }
    static func choose(_ code: String?, _ domain: String = me) {
        CFPreferencesSetValue(key, code.map { [$0] as CFArray }, domain as CFString, kCFPreferencesCurrentUser, kCFPreferencesAnyHost); CFPreferencesSynchronize(domain as CFString, kCFPreferencesCurrentUser, kCFPreferencesAnyHost)
    }
    var items: [NSMenuItem] {
        func item(_ t: String, _ code: String?) -> NSMenuItem { let i = NSMenuItem(title: t, action: #selector(pick(_:)), keyEquivalent: ""); i.target = self; i.representedObject = code; return i }
        return [item(L("El del Mac"), nil), .separator()] + Self.all.map { item($0.1, $0.0) }
    }
    func validateMenuItem(_ i: NSMenuItem) -> Bool { i.state = i.representedObject as? String == Self.chosen() ? .on : .off; return true }
    func popUp() { let m = NSMenu(); items.forEach(m.addItem); m.popUp(positioning: nil, at: NSEvent.mouseLocation, in: nil) }
    @objc private func pick(_ i: NSMenuItem) { let code = i.representedObject as? String; if code != Self.chosen() { Self.choose(code); DispatchQueue.main.async { self.offerRestart() } } }
    /// The texts are read when the app opens.
    private func offerRestart() {
        let a = NSAlert(); a.messageText = L("Cal tornar a obrir l'app per canviar l'idioma."); a.addButton(withTitle: L("Torna-la a obrir")); a.addButton(withTitle: L("Més tard")); NSApp.activate()
        guard a.runModal() == .alertFirstButtonReturn else { return }
        let p = Process(); p.executableURL = URL(fileURLWithPath: "/bin/sh"); p.arguments = ["-c", Self.reopen, "sh", "\(getpid())", Bundle.main.bundlePath]; try? p.run(); NSApp.terminate(nil)
    }
    /// Waits for this app to close, 20 seconds at most, and opens it again.
    static let reopen = "n=0; while kill -0 \"$1\" 2>/dev/null; do n=$((n+1)); [ $n -gt 200 ] && exit 1; sleep 0.1; done; open \"$2\""
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    private let collector = Collector()
    private var window: NSWindow!
    private var web: WKWebView!
    private var item: NSStatusItem!
    private var agents: [Agent] = []
    private var last: String?
    private var ready = false

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenu()
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "agents")
        config.userContentController.addUserScript(WKUserScript(source: "window.LANG='\(language)'", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        let page = Bundle.main.url(forResource: "index", withExtension: "html")!
        web.loadFileURL(page, allowingReadAccessTo: page)

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Botview"
        window.contentView = web
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 420, height: 480)
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("main")
        if !CommandLine.arguments.contains("--background") { show() }

        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.image = NSImage(systemSymbolName: "point.3.connected.trianglepath.dotted", accessibilityDescription: "Botview")
        item.button?.imagePosition = .imageLeading
        let menu = NSMenu()
        menu.delegate = self
        item.menu = menu

        collector.onLine = { [weak self] d in self?.receive(d) }
        collector.onStop = { [weak self] m in self?.call("agentsError", m) }
        collector.start()
    }

    /// Prova: --snapshot <fitxer.png> desa què es veu a la finestra quan arriben dades, i surt.
    private lazy var snapshotFile: URL? = {
        let a = CommandLine.arguments
        guard let i = a.firstIndex(of: "--snapshot"), i + 1 < a.count else { return nil }
        return URL(fileURLWithPath: a[i + 1])
    }()

    private func snapshotIfAsked() {
        guard ready, last != nil, let file = snapshotFile else { return }
        snapshotFile = nil
        window.orderBack(nil) // una finestra que no s'ha mostrat mai no es dibuixa
        push()
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [self] in
            web.takeSnapshot(with: nil) { image, error in
                if let t = image?.tiffRepresentation { try? NSBitmapImageRep(data: t)?.representation(using: .png, properties: [:])?.write(to: file) }
                print("agents: \(self.agents.count), error: \(String(describing: error))")
                NSApp.terminate(nil)
            }
        }
    }

    func applicationWillTerminate(_ n: Notification) { collector.stop() }
    func applicationShouldTerminateAfterLastWindowClosed(_ a: NSApplication) -> Bool { false }
    func applicationShouldHandleReopen(_ a: NSApplication, hasVisibleWindows: Bool) -> Bool { show(); return true }

    @objc private func show() {
        push()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    // MARK: dades

    private func receive(_ d: Data) {
        last = String(decoding: d, as: UTF8.self)
        agents = (try? JSONDecoder().decode(Snapshot.self, from: d))?.agents ?? agents
        let waiting = agents.filter { $0.status == "waiting" }.count
        item.button?.title = waiting > 0 ? " \(waiting)" : ""
        if window.isVisible { push() }
        snapshotIfAsked()
    }

    private func push() {
        guard ready, let last else { return }
        web.callAsyncJavaScript("window.agentsData(JSON.parse(s))", arguments: ["s": last], in: nil, in: .page)
    }

    private func call(_ f: String, _ text: String) {
        guard ready else { return }
        web.callAsyncJavaScript("window.\(f)(s)", arguments: ["s": text], in: nil, in: .page)
    }

    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        switch m.body as? String {
        case "ready": ready = true; push(); snapshotIfAsked()
        case "restart": collector.start()
        case let s? where s.hasPrefix("focus:"): // la pàgina només diu quin agent; la pestanya surt de les dades del recol·lector
            if let t = agents.first(where: { $0.id == s.dropFirst(6) })?.term { Focus.go(t) }
        default: break
        }
    }

    /// La finestra només mostra la pàgina de l'app; els enllaços s'obren al navegador.
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url, u.scheme != "file" else { return decisionHandler(.allow) }
        if u.scheme == "https", a.navigationType == .linkActivated { NSWorkspace.shared.open(u) }
        decisionHandler(.cancel)
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { ready = false; w.reload() }

    // MARK: menús

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        for (status, title) in [("waiting", L("T'esperen")), ("working", L("Treballant")), ("background", L("En marxa")), ("done", L("Acabats"))] {
            let list = agents.filter { $0.status == status }
            if list.isEmpty { continue }
            menu.addItem(.sectionHeader(title: title))
            for a in list {
                let i = NSMenuItem(title: a.name, action: #selector(open(_:)), keyEquivalent: "")
                i.subtitle = a.project.map { "\(a.tool), \($0)" } ?? L("\(a.tool), sense projecte")
                i.representedObject = a.id
                i.target = self
                menu.addItem(i)
            }
        }
        if menu.items.isEmpty { menu.addItem(withTitle: L("Cap agent obert"), action: nil, keyEquivalent: "") }
        menu.addItem(.separator())
        menu.addItem(withTitle: L("Obre el mapa"), action: #selector(show), keyEquivalent: "").target = self
        let login = menu.addItem(withTitle: L("Obre en iniciar sessió"), action: #selector(toggleLogin), keyEquivalent: "")
        login.target = self
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        let queue = menu.addItem(withTitle: L("Compila per torns"), action: #selector(toggleTurns), keyEquivalent: "")
        queue.target = self
        queue.state = FileManager.default.fileExists(atPath: turnsOn) ? .on : .off
        menu.addItem(.separator())
        let tongue = menu.addItem(withTitle: L("Idioma"), action: nil, keyEquivalent: ""), list = NSMenu()
        LanguageMenu.shared.items.forEach(list.addItem)
        tongue.submenu = list
        Links.shared.items.forEach(menu.addItem)
        menu.addItem(withTitle: L("Surt de Botview"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
    }

    private var turnsOn: String { NSHomeDirectory() + "/Library/Application Support/Botview/tools/turns-hook.sh" }
    /// Every agent tool has its own settings file, so it says what it will do before touching them.
    @objc private func toggleTurns() {
        let on = !FileManager.default.fileExists(atPath: turnsOn), a = NSAlert()
        if on {
            a.messageText = L("Vols que els agents compilin per torns?")
            a.informativeText = L("Botview afegirà un avís a la configuració de Claude Code, Codex, Gemini, Copilot i opencode, els que tinguis. Les compilacions noves faran cua perquè el Mac no se saturi. A Codex, l'has d'acceptar un cop amb /hooks.")
            a.addButton(withTitle: L("Activa-ho")); a.addButton(withTitle: L("Ara no")); NSApp.activate()
            guard a.runModal() == .alertFirstButtonReturn else { return }
        }
        let p = Process(), err = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [Bundle.main.resourcePath! + "/turns/turns.py", on ? "on" : "off"]
        p.standardError = err
        p.terminationHandler = { _ in
            let said = String(decoding: err.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            guard !said.isEmpty else { return }
            DispatchQueue.main.async { let e = NSAlert(); e.messageText = L("Alguna eina no s'ha pogut canviar"); e.informativeText = said; NSApp.activate(); e.runModal() }
        }
        try? p.run()
    }

    @objc private func open(_ i: NSMenuItem) {
        if let a = agents.first(where: { $0.id == i.representedObject as? String }), a.status == "waiting", let t = a.term { return Focus.go(t) }
        show()
        guard ready, let id = i.representedObject as? String else { return }
        web.callAsyncJavaScript("location.hash = '#a-' + id", arguments: ["id": id], in: nil, in: .page)
    }

    @objc private func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() } else { try SMAppService.mainApp.register() }
        } catch { NSAlert(error: error).runModal() }
    }

    private func buildMenu() {
        let main = NSMenu()
        func add(_ title: String, _ items: [NSMenuItem]) {
            let top = NSMenuItem(), m = NSMenu(title: title)
            items.forEach(m.addItem)
            top.submenu = m
            main.addItem(top)
        }
        func item(_ t: String, _ s: Selector, _ k: String) -> NSMenuItem { NSMenuItem(title: t, action: s, keyEquivalent: k) }
        add("Botview", [Links.shared.aboutItem, .separator(),
                              item(L("Amaga Botview"), #selector(NSApplication.hide(_:)), "h"), item(L("Surt de Botview"), #selector(NSApplication.terminate(_:)), "q")])
        add(L("Edició"), [item(L("Copia"), #selector(NSText.copy(_:)), "c"), item(L("Selecciona-ho tot"), #selector(NSText.selectAll(_:)), "a")])
        add(L("Idioma"), LanguageMenu.shared.items)
        add(L("Finestra"), [item(L("Tanca"), #selector(NSWindow.performClose(_:)), "w"), item(L("Minimitza"), #selector(NSWindow.performMiniaturize(_:)), "m"),
                         item(L("Pantalla completa"), #selector(NSWindow.toggleFullScreen(_:)), "f")])
        add(L("Ajuda"), Links.shared.items)
        NSApp.mainMenu = main
    }
}

/// Who makes this, where its code is and how to support it.
@MainActor final class Links: NSObject {
    static let shared = Links()
    static let code = URL(string: "https://github.com/Brothapps/botview")!, coffee = URL(string: "https://buy.stripe.com/eVq28qdPi7Mh9o56DX24000")
    /// The standard window, with the links in the credits.
    @objc func about() {
        let p = NSMutableParagraphStyle(); p.alignment = .center; p.lineSpacing = 4
        let base: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 12), .foregroundColor: NSColor.labelColor, .paragraphStyle: p]
        let s = NSMutableAttributedString(string: L("Codi obert, fet per Brothapps S.L.") + "\n", attributes: base)
        func link(_ t: String, _ u: URL) { s.append(NSAttributedString(string: t, attributes: base.merging([.link: u]) { $1 })) }
        link(L("Codi a GitHub"), Self.code); if let c = Self.coffee { s.append(NSAttributedString(string: "\n", attributes: base)); link(L("Convida'ns a un cafè"), c) }
        NSApp.activate(); NSApp.orderFrontStandardAboutPanel(options: [.credits: s])
    }
    @objc func openCode() { NSWorkspace.shared.open(Self.code) }
    @objc func openCoffee() { if let c = Self.coffee { NSWorkspace.shared.open(c) } }
    func item(_ t: String, _ a: Selector) -> NSMenuItem { let i = NSMenuItem(title: t, action: a, keyEquivalent: ""); i.target = self; return i }
    var aboutItem: NSMenuItem { item(L("Quant a Botview"), #selector(about)) }
    var items: [NSMenuItem] { [item(L("Codi a GitHub"), #selector(openCode))] + (Self.coffee == nil ? [] : [item(L("Convida'ns a un cafè"), #selector(openCoffee))]) }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
