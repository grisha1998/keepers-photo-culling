// The window of Keepers on a Mac. The program itself is a small server on this Mac (program/cull/app/start.py), run by the Python inside the app.
// Closing the window closes the app, while a scan or a download goes on in the background; opening the app again shows it.
import AppKit
import WebKit

final class Keepers: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    private var window: NSWindow!
    private var web: WKWebView!
    private let wait = NSTextField(labelWithString: "Opening Keepers…")
    private var port = 0
    private var turn = 0
    private var page = ""
    private var awake: NSObjectProtocol?

    /// Models, libraries, scans and decisions; the app itself only holds the program.
    private var home: URL {
        if let path = ProcessInfo.processInfo.environment["KEEPERS_HOME"] { return URL(fileURLWithPath: path, isDirectory: true) }
        if let path = UserDefaults.standard.string(forKey: "home") { return URL(fileURLWithPath: path, isDirectory: true) }
        return FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Keepers", isDirectory: true)
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        awake = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep, reason: "The page asks whether the server is there")      // macOS slows down windows that are covered
        makeMenu()
        makeWindow()
        let place = Bundle.main.bundlePath
        if place.hasPrefix("/Volumes/Keepers") || place.contains("/AppTranslocation/") {      // opened from the disk image, or before it was moved: macOS runs a copy that disappears
            say("Move Keepers to Applications", "Drag Keepers into the Applications folder, and open it from there.")
            return NSApp.terminate(nil)
        }
        start()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    // ---------- the server
    private func start() {
        turn += 1
        let mine = turn, folder = home
        if let shown = web.url { page = shown.fragment ?? "" }                               // the same page is shown again after a restart
        web.isHidden = true
        wait.isHidden = false
        if let parent = UserDefaults.standard.string(forKey: "home").map({ URL(fileURLWithPath: $0).deletingLastPathComponent().path }), !FileManager.default.fileExists(atPath: parent) {
            say("The drive of Keepers is not connected", "Your models and scans are in \(folder.path). Connect the drive and open Keepers again.")
            return NSApp.terminate(nil)
        }
        let note = folder.appendingPathComponent("open.json")
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let inside = tools(folder)
        try? FileManager.default.removeItem(at: note)
        let p = Process()
        p.executableURL = inside.appendingPathComponent("python/bin/python3")
        p.arguments = ["-X", "utf8", inside.appendingPathComponent("program/cull/app/start.py").path]
        p.environment = ProcessInfo.processInfo.environment.merging(["KEEPERS_HOME": folder.path, "KEEPERS_SHELL": "1", "PYTHONNOUSERSITE": "1", "PYTHONPYCACHEPREFIX": folder.appendingPathComponent("cache/python").path]) { $1 }
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return failed(error.localizedDescription) }
        look(note, mine, 0)
    }

    /// The folder with the Python and the program. What was downloaded from the internet is marked by macOS, and it asks again about every marked file that is run. The person
    /// has already allowed Keepers itself when this runs, so its own Python loses the mark; and where the app may not change itself, a copy without the mark is used.
    private func tools(_ folder: URL) -> URL {
        let inside = Bundle.main.resourceURL!, files = FileManager.default
        func marked(_ at: URL) -> Bool { getxattr(at.appendingPathComponent("python/bin/python3.14").path, "com.apple.quarantine", nil, 0, 0, 0) >= 0 }
        func run(_ tool: String, _ words: [String]) {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: tool)
            p.arguments = words
            p.standardError = FileHandle.nullDevice
            if (try? p.run()) != nil { p.waitUntilExit() }
        }
        if !marked(inside) { return inside }
        run("/usr/bin/xattr", ["-dr", "com.apple.quarantine", inside.path])
        if !marked(inside) { return inside }
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "", copy = folder.appendingPathComponent("program \(version)", isDirectory: true)
        if !files.fileExists(atPath: copy.path) {
            let new = folder.appendingPathComponent("program new", isDirectory: true)
            try? files.removeItem(at: new)
            for part in ["python", "program"] { run("/usr/bin/ditto", ["--noqtn", inside.appendingPathComponent(part).path, new.appendingPathComponent(part).path]) }
            try? files.moveItem(at: new, to: copy)
            for old in (try? files.contentsOfDirectory(atPath: folder.path)) ?? [] where old.hasPrefix("program ") && old != copy.lastPathComponent { try? files.removeItem(at: folder.appendingPathComponent(old)) }
        }
        return files.fileExists(atPath: copy.path) ? copy : inside
    }

    /// The server writes its port to open.json. The page is shown once it answers.
    private func look(_ note: URL, _ mine: Int, _ tries: Int) {
        guard mine == turn else { return }
        if let data = try? Data(contentsOf: note), let said = try? JSONSerialization.jsonObject(with: data) as? [String: Any], let port = said["port"] as? Int {
            self.port = port
            var ask = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/api/ping")!)
            ask.timeoutInterval = 3
            return URLSession.shared.dataTask(with: ask) { _, answer, _ in
                DispatchQueue.main.async {
                    if (answer as? HTTPURLResponse)?.statusCode == 200 { self.open() } else { self.again(note, mine, tries) }
                }
            }.resume()
        }
        again(note, mine, tries)
    }

    private func open() {
        let to = URL(string: "http://127.0.0.1:\(port)/" + (page.isEmpty ? "" : "#" + page))!
        web.load(URLRequest(url: to, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    private func again(_ note: URL, _ mine: Int, _ tries: Int) {
        if tries > 480 { return failed("It did not start within two minutes.") }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.look(note, mine, tries + 1) }
    }

    private func failed(_ why: String) {
        say("Keepers could not open", "\(why)\n\nThe details are in \(home.appendingPathComponent("app.log").path).")
        NSApp.terminate(nil)
    }

    private func say(_ title: String, _ text: String) {
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        a.runModal()
    }

    // ---------- what the page asks for
    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage, replyHandler reply: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        let body = message.body as? [String: Any] ?? [:]
        if body["what"] as? String == "start" {           // the server is gone, for example after a long time without a window
            reply(nil, nil)
            return start()
        }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Choose"
        if body["what"] as? String == "home" {
            panel.message = "Choose where Keepers keeps its models, scans and decisions"
            panel.beginSheetModal(for: window) { answer in
                reply(nil, nil)
                if answer == .OK, let folder = panel.url { self.move(folder) }
            }
        } else {
            panel.message = body["title"] as? String ?? "Choose a folder"
            panel.beginSheetModal(for: window) { reply($0 == .OK ? panel.url?.path : nil, nil) }
        }
    }

    /// Before anything was downloaded, another folder can be chosen.
    private func move(_ folder: URL) {
        let full = (try? FileManager.default.contentsOfDirectory(atPath: folder.path).contains { !$0.hasPrefix(".") }) ?? false
        let to = full && folder.lastPathComponent != "Keepers" ? folder.appendingPathComponent("Keepers", isDirectory: true) : folder
        var ask = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/api/close")!)
        ask.httpMethod = "POST"
        ask.httpBody = Data("{}".utf8)
        ask.setValue("1", forHTTPHeaderField: "X-Keepers")
        ask.timeoutInterval = 5
        URLSession.shared.dataTask(with: ask) { _, _, _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) {
                UserDefaults.standard.set(to.path, forKey: "home")
                self.start()
            }
        }.resume()
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        wait.isHidden = true
        w.isHidden = false
        window.makeFirstResponder(w)
        if let to = ProcessInfo.processInfo.environment["KEEPERS_PICTURE"] {                  // for the trial on the build server: a picture of the page
            DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
                w.takeSnapshot(with: nil) { image, _ in
                    if let t = image?.tiffRepresentation, let b = NSBitmapImageRep(data: t) { try? b.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: to)) }
                }
            }
        }
    }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        if let u = a.request.url, u.host != "127.0.0.1", u.scheme?.hasPrefix("http") == true {      // nothing but the program itself is shown here
            NSWorkspace.shared.open(u)
            return decisionHandler(.cancel)
        }
        decisionHandler(.allow)
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }

    // ---------- the window and the menus
    private func makeWindow() {
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: min(1700, screen.width * 0.94), height: min(1050, screen.height * 0.94)), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Keepers"
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 900, height: 600)
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = NSColor(red: 0.1, green: 0.1, blue: 0.1, alpha: 1)
        window.titlebarAppearsTransparent = true
        window.center()
        window.setFrameAutosaveName("Keepers")
        let how = WKWebViewConfiguration()
        how.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "keepers")
        web = WKWebView(frame: window.contentView!.bounds, configuration: how)
        web.autoresizingMask = [.width, .height]
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isHidden = true
        wait.textColor = .lightGray
        wait.font = .systemFont(ofSize: 15)
        wait.translatesAutoresizingMaskIntoConstraints = false
        window.contentView!.addSubview(web)
        window.contentView!.addSubview(wait)
        NSLayoutConstraint.activate([wait.centerXAnchor.constraint(equalTo: window.contentView!.centerXAnchor), wait.centerYAnchor.constraint(equalTo: window.contentView!.centerYAnchor)])
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func makeMenu() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let top = NSMenuItem(), m = NSMenu(title: title)
            items.forEach(m.addItem)
            top.submenu = m
            bar.addItem(top)
        }
        func item(_ title: String, _ what: Selector, _ key: String = "") -> NSMenuItem { NSMenuItem(title: title, action: what, keyEquivalent: key) }
        let others = item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h")
        others.keyEquivalentModifierMask = [.command, .option]
        let full = item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f")
        full.keyEquivalentModifierMask = [.command, .control]
        menu("Keepers", [item("About Keepers", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), .separator(), item("Hide Keepers", #selector(NSApplication.hide(_:)), "h"), others, .separator(), item("Quit Keepers", #selector(NSApplication.terminate(_:)), "q")])
        // no Undo here: the page has its own, for the decisions
        menu("Edit", [item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"), item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("View", [full])
        menu("Window", [item("Close", #selector(NSWindow.performClose(_:)), "w"), item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Zoom", #selector(NSWindow.performZoom(_:)))])
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared
let keepers = Keepers()
app.setActivationPolicy(.regular)
app.delegate = keepers
app.run()
