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
/// El que es pot aturar des del mapa: torns de la cua i processos.
struct Running: Decodable {
    struct One: Decodable { let stop: String?; let project: String?; let target: [String]?; let cmd: String?; let label: String? }
    let turns: [One]?; let processes: [One]?
    func find(_ id: String) -> One? { ((turns ?? []) + (processes ?? [])).first { $0.stop == id } }
}

/// The same symbols identify each branch in the overview and in the native menu.
private struct AgentGroup {
    let title: String
    let symbol: String
    let color: NSColor
    let agents: [Agent]

    var icon: NSImage? {
        NSImage(systemSymbolName: symbol, accessibilityDescription: title)?
            .withSymbolConfiguration(.init(paletteColors: [color]))
    }
}

private final class MenuOverview: NSView {
    private let groups: [AgentGroup]

    init(_ groups: [AgentGroup]) {
        self.groups = groups
        super.init(frame: NSRect(x: 0, y: 0, width: 310, height: 82))
        autoresizingMask = [.width]
        setAccessibilityElement(true)
        setAccessibilityRole(.staticText)
        setAccessibilityLabel("Botview, " + groups.map { "\($0.title) \($0.agents.count)" }.joined(separator: ", "))
    }

    required init?(coder: NSCoder) { nil }

    override func draw(_ dirtyRect: NSRect) {
        let card = bounds.insetBy(dx: 5, dy: 3)
        NSColor(srgbRed: 0.086, green: 0.102, blue: 0.169, alpha: 1).setFill()
        NSBezierPath(roundedRect: card, xRadius: 12, yRadius: 12).fill()
        NSColor.white.withAlphaComponent(0.14).setFill()
        for x in stride(from: CGFloat(15), to: card.maxX - 6, by: 10) {
            for y in stride(from: CGFloat(12), to: card.maxY - 5, by: 10) {
                NSBezierPath(ovalIn: NSRect(x: x, y: y, width: 1.5, height: 1.5)).fill()
            }
        }

        func label(_ text: String, _ font: NSFont, _ x: CGFloat, _ y: CGFloat) {
            (text as NSString).draw(at: NSPoint(x: x, y: y), withAttributes: [.font: font, .foregroundColor: NSColor.white])
        }
        let step = (card.width - 14) / CGFloat(groups.count)
        let branch = NSBezierPath()
        branch.move(to: NSPoint(x: 26, y: 54))
        branch.curve(to: NSPoint(x: 12 + step / 2, y: 27),
                     controlPoint1: NSPoint(x: 26, y: 29), controlPoint2: NSPoint(x: 32, y: 27))
        branch.line(to: NSPoint(x: card.maxX - step / 2, y: 27))
        branch.lineWidth = 2
        NSColor.systemBlue.setStroke()
        branch.stroke()
        NSApp.applicationIconImage.draw(in: NSRect(x: 10, y: 42, width: 32, height: 32))
        label("Botview", .systemFont(ofSize: 16, weight: .bold), 44, 49)

        for (index, group) in groups.enumerated() {
            let x = 17 + CGFloat(index) * step
            let pill = NSRect(x: x, y: 14, width: step - 10, height: 26)
            NSColor(srgbRed: 0.18, green: 0.21, blue: 0.31, alpha: 1).setFill()
            NSBezierPath(roundedRect: pill, xRadius: 9, yRadius: 9).fill()
            group.icon?.draw(in: NSRect(x: x + 7, y: 19, width: 16, height: 16))
            let count = String(group.agents.count)
            label(count, .monospacedDigitSystemFont(ofSize: count.count > 3 ? 10 : 13, weight: .semibold), x + 28, 19)
        }
    }
}

/// Executa el recol·lector i entrega cada línia de JSON. Si cau o es queda mut, el torna a engegar.
final class Collector {
    var onLine: ((Data) -> Void)?
    var onStop: ((String) -> Void)?
    private var process: Process?
    private var buffer = Data()
    private var errors = Data()
    private var failures = 0
    private var retry: DispatchWorkItem?
    private var watch: Timer?
    /// Temps de Mac despert: mentre dorm no compta com a silenci.
    private var heard = ProcessInfo.processInfo.systemUptime
    private static let silence: TimeInterval = 90
    private static let log = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Botview/collector.log")

    func start() {
        stop()
        heard = ProcessInfo.processInfo.systemUptime
        watch = Timer.scheduledTimer(withTimeInterval: 10, repeats: true) { [weak self] _ in
            guard let self, self.process != nil else { return }
            // cada cop amb més paciència: amb el Mac molt carregat, la primera foto pot trigar
            let quiet = ProcessInfo.processInfo.systemUptime - self.heard
            if quiet > Self.silence * Double(min(self.failures, 4) + 1) { self.failed("no data for \(Int(quiet)) s") }
        }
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
        // s'ha d'anar buidant: si s'omplís, el recol·lector es quedaria encallat escrivint-hi
        err.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async {
                Self.note(d)
                if let self, self.process === p { self.heard = ProcessInfo.processInfo.systemUptime; self.errors = Data((self.errors + d).suffix(300)) }
            }
        }
        p.terminationHandler = { [weak self] p in
            // un moment, perquè arribi l'últim que ha dit
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) {
                guard let self, self.process === p else { return }
                self.failed("collector ended (\(p.terminationStatus))")
            }
        }
        process = p
        do { try p.run() } catch { failed(error.localizedDescription) }
    }

    func stop() {
        let p = process
        process = nil
        retry?.cancel(); retry = nil
        watch?.invalidate(); watch = nil
        buffer.removeAll()
        errors.removeAll()
        if p?.isRunning == true { p?.terminate() }
    }

    /// Ho torna a provar al cap d'1, 2, 4… segons, fins a un minut. Només avisa si no se'n surt al tercer cop.
    private func failed(_ why: String) {
        let said = String(decoding: errors, as: UTF8.self)
        Self.note(Data("\(Date().formatted(.iso8601)) \(why)\n".utf8))
        if let p = process, p.isRunning { kill(p.processIdentifier, SIGKILL) } // si s'ha quedat mut, potser tampoc no escolta
        stop()
        failures += 1
        if failures >= 3 { onStop?(said.isEmpty ? why : said) }
        let again = DispatchWorkItem { [weak self] in self?.start() }
        retry = again
        DispatchQueue.main.asyncAfter(deadline: .now() + min(60, pow(2, Double(min(failures, 7) - 1))), execute: again)
    }

    /// Registre d'errors, curt: quan passa de 200 kB només en queda el final.
    private static func note(_ d: Data) {
        try? FileManager.default.createDirectory(at: log.deletingLastPathComponent(), withIntermediateDirectories: true)
        var all = (try? Data(contentsOf: log)) ?? Data()
        all.append(d)
        try? Data(all.count > 200_000 ? all.suffix(100_000) : all).write(to: log, options: .atomic)
    }

    private func receive(_ d: Data) {
        buffer.append(d)
        // només interessa l'última foto completa
        guard let end = buffer.lastIndex(of: 10) else { return }
        let lines = buffer[..<end].split(separator: 10)
        buffer = Data(buffer[buffer.index(after: end)...])
        if let last = lines.last { failures = 0; heard = ProcessInfo.processInfo.systemUptime; onLine?(Data(last)) }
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

/// Once a day it asks GitHub for the number of the latest version. It sends nothing about the person or the Mac, installs nothing, and can be switched off.
@MainActor final class Updates: NSObject, ObservableObject, NSMenuItemValidation {
    static let shared = Updates()
    /// The new version, when there is one.
    @Published private(set) var version: String?
    private weak var window: NSWindow?
    private let store = UserDefaults.standard, repo = "botview"
    private var here: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0" }
    private var on: Bool { get { store.object(forKey: "updates.on") as? Bool ?? true } set { store.set(newValue, forKey: "updates.on") } }
    nonisolated static func newer(_ a: String, than b: String) -> Bool { a.range(of: "^[0-9]+([.][0-9]+)*$", options: .regularExpression) != nil && a.compare(b, options: .numeric) == .orderedDescending }

    /// Tests and command-line runs never connect; "--update" shows them the notice.
    func start(_ w: NSWindow) {
        window = w; let a = CommandLine.arguments.dropFirst()
        if a.contains(where: { $0.hasPrefix("--") }) { if a.contains("--update") { found("9.9.9") }; return }
        if on, let v = store.string(forKey: "updates.version") { found(v) }
        check(); Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { _ in Task { @MainActor in Updates.shared.check() } }
    }
    private func check() {
        guard on, abs(Date().timeIntervalSince1970 - store.double(forKey: "updates.asked")) > 20 * 3600 else { return }
        store.set(Date().timeIntervalSince1970, forKey: "updates.asked")
        Task {
            struct Release: Decodable { let tag_name: String }
            guard let (d, _) = try? await URLSession(configuration: .ephemeral).data(from: URL(string: "https://api.github.com/repos/Brothapps/\(repo)/releases/latest")!), let r = try? JSONDecoder().decode(Release.self, from: d) else { return }
            let v = r.tag_name.hasPrefix("v") ? String(r.tag_name.dropFirst()) : r.tag_name; store.set(v, forKey: "updates.version"); if on { found(v) }
        }
    }
    private func found(_ v: String) {
        guard Self.newer(v, than: here) else { return }
        version = v; bar?.removeFromParent(); let b = NSButton(title: L("Baixa la versió \(v)"), target: self, action: #selector(download)); b.bezelStyle = .rounded; b.controlSize = .small; b.bezelColor = .systemGreen; b.sizeToFit()
        let box = NSView(frame: NSRect(x: 0, y: 0, width: b.frame.width + 12, height: 28)); b.setFrameOrigin(NSPoint(x: 0, y: (28 - b.frame.height) / 2)); box.addSubview(b)
        let t = NSTitlebarAccessoryViewController(); t.view = box; t.layoutAttribute = .trailing; window?.addTitlebarAccessoryViewController(t); bar = t
    }
    private var bar: NSTitlebarAccessoryViewController?
    @objc func download() { NSWorkspace.shared.open(URL(string: "https://github.com/Brothapps/\(repo)/releases/latest")!) }
    @objc private func toggle() { on.toggle(); if on { store.removeObject(forKey: "updates.asked"); check() } else { version = nil; bar?.removeFromParent(); bar = nil } }
    var items: [NSMenuItem] { [(L("Tens l'última versió"), #selector(download)), (L("Avisa'm de versions noves"), #selector(toggle))].map { let i = NSMenuItem(title: $0.0, action: $0.1, keyEquivalent: ""); i.target = self; return i } }
    func validateMenuItem(_ i: NSMenuItem) -> Bool {
        if i.action == #selector(toggle) { i.state = on ? .on : .off; return true }
        i.title = version.map { L("Baixa la versió \($0)") } ?? L("Tens l'última versió"); return version != nil
    }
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
        turns(["refresh"])
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "agents")
        config.userContentController.addUserScript(WKUserScript(source: "window.LANG='\(language)'", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        let page = Bundle.main.url(forResource: "index", withExtension: "html")!
        web.loadFileURL(page, allowingReadAccessTo: page)

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        Updates.shared.start(window)
        window.title = "Botview"
        window.contentView = web
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 420, height: 480)
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("main")
        if CommandLine.arguments.contains("--background") { NSApp.setActivationPolicy(.accessory) } else { show() }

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
    /// Sense finestra, l'app marxa del Dock i es queda a la barra de menús.
    func windowWillClose(_ n: Notification) {
        DispatchQueue.main.async { [self] in if !window.isVisible, !window.isMiniaturized { NSApp.setActivationPolicy(.accessory) } }
    }
    /// Amb la finestra oberta, ⌘Q ho pregunta abans. Si només queda la icona de la barra de menús, surt directament.
    @objc func askQuit() {
        guard NSApp.modalWindow == nil else { return }
        guard window.isVisible || window.isMiniaturized else { NSApp.terminate(nil); return }
        let a = NSAlert()
        a.messageText = L("Vols sortir de Botview?")
        a.informativeText = L("Si només tanques la finestra, Botview continua a la barra de menús.")
        a.addButton(withTitle: L("Surt de Botview"))
        a.addButton(withTitle: L("Cancel·la"))
        NSApp.activate()
        if a.runModal() == .alertFirstButtonReturn { NSApp.terminate(nil) }
    }
    func applicationShouldHandleReopen(_ a: NSApplication, hasVisibleWindows: Bool) -> Bool { show(); return true }

    @objc private func show() {
        push()
        NSApp.setActivationPolicy(.regular)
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
        case let s? where s.hasPrefix("order:"): // la cua de builds, tal com ha quedat en arrossegar
            turns(["order"] + s.dropFirst(6).split(separator: ",").map(String.init))
        case let s? where s.hasPrefix("stop:"): askStop(String(s.dropFirst(5)))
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
        let states: [(String, String, String, NSColor)] = [
            ("waiting", L("T'esperen"), "hand.raised.fill", .systemYellow),
            ("working", L("Treballant"), "bolt.fill", .systemBlue),
            ("background", L("En marxa"), "waveform", .systemPurple),
            ("done", L("Acabats"), "checkmark.circle", .systemGreen)
        ]
        let groups = states.map { status, title, symbol, color in
            AgentGroup(title: title, symbol: symbol, color: color, agents: agents.filter { $0.status == status })
        }
        let overview = NSMenuItem()
        overview.view = MenuOverview(groups)
        overview.isEnabled = false
        menu.addItem(overview)
        for group in groups where !group.agents.isEmpty {
            menu.addItem(.sectionHeader(title: "\(group.title) · \(group.agents.count)"))
            for a in group.agents {
                let i = NSMenuItem(title: a.name, action: #selector(open(_:)), keyEquivalent: "")
                i.image = group.icon
                i.subtitle = a.project.map { "\(a.tool), \($0)" } ?? L("\(a.tool), sense projecte")
                i.representedObject = a.id
                i.target = self
                menu.addItem(i)
            }
        }
        if groups.allSatisfy({ $0.agents.isEmpty }) { menu.addItem(withTitle: L("Cap agent obert"), action: nil, keyEquivalent: "") }
        menu.addItem(.separator())
        func decorate(_ item: NSMenuItem, _ symbol: String) {
            item.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
        }
        let map = menu.addItem(withTitle: L("Obre el mapa"), action: #selector(show), keyEquivalent: "")
        map.target = self
        decorate(map, "map.fill")
        let login = menu.addItem(withTitle: L("Obre en iniciar sessió"), action: #selector(toggleLogin), keyEquivalent: "")
        decorate(login, "power")
        login.target = self
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        let queue = menu.addItem(withTitle: L("Compila per torns"), action: #selector(toggleTurns), keyEquivalent: "")
        decorate(queue, "square.stack.3d.up")
        queue.target = self
        queue.state = FileManager.default.fileExists(atPath: turnsOn) ? .on : .off
        menu.addItem(.separator())
        let tongue = menu.addItem(withTitle: L("Idioma"), action: nil, keyEquivalent: ""), list = NSMenu()
        LanguageMenu.shared.items.forEach(list.addItem)
        decorate(tongue, "globe")
        tongue.submenu = list
        menu.addItem(.separator())
        for link in Links.shared.items {
            decorate(link, "arrow.up.right.square")
            menu.addItem(link)
        }
        for (index, update) in Updates.shared.items.enumerated() {
            decorate(update, index == 0 ? "arrow.down.circle" : "bell")
            menu.addItem(update)
        }
        menu.addItem(.separator())
        let quit = menu.addItem(withTitle: L("Surt de Botview"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        decorate(quit, "rectangle.portrait.and.arrow.right")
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
        turns([on ? "on" : "off"]) { said in
            guard !said.isEmpty else { return }
            DispatchQueue.main.async { let e = NSAlert(); e.messageText = L("Alguna eina no s'ha pogut canviar"); e.informativeText = said; NSApp.activate(); e.runModal() }
        }
    }

    /// Només s'atura el que surt a les dades del recol·lector, i després de preguntar-ho.
    private func askStop(_ id: String) {
        guard NSApp.modalWindow == nil, let d = last?.data(using: .utf8), let x = (try? JSONDecoder().decode(Running.self, from: d))?.find(id) else { return }
        let names = ["ios": "iOS", "android": "Android", "mac": "Mac", "web": "Web", "ota": "OTA", "github": "GitHub"]
        let kind = x.label ?? (x.target ?? []).compactMap { names[$0] }.joined(separator: " + ")
        let a = NSAlert(), name = [x.project ?? "", kind].filter { !$0.isEmpty }.joined(separator: ", ")
        a.messageText = name.isEmpty ? L("Vols aturar aquest procés?") : L("Vols aturar «\(name)»?")
        a.informativeText = L("Es perd el que portava fet. Si estava publicant, la publicació pot quedar a mitges.") + (x.cmd.map { "\n\n" + $0 } ?? "")
        a.addButton(withTitle: L("Atura")).hasDestructiveAction = true
        a.addButton(withTitle: L("Cancel·la"))
        NSApp.activate()
        guard a.runModal() == .alertFirstButtonReturn else { return }
        turns(["stop", id]) { said in
            guard !said.isEmpty else { return }
            DispatchQueue.main.async { let e = NSAlert(); e.messageText = L("No s'ha pogut aturar"); e.informativeText = said; NSApp.activate(); e.runModal() }
        }
    }

    private func turns(_ arguments: [String], done: ((String) -> Void)? = nil) {
        let p = Process(), err = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [Bundle.main.resourcePath! + "/turns/turns.py"] + arguments
        p.standardError = err
        p.terminationHandler = { _ in done?(String(decoding: err.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)) }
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
        let quit = item(L("Surt de Botview"), #selector(askQuit), "q")
        quit.target = self
        add("Botview", [Links.shared.aboutItem] + Updates.shared.items + [.separator(),
                              item(L("Amaga Botview"), #selector(NSApplication.hide(_:)), "h"), quit])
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
