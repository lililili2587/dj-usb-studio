import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var serverProcess: Process?
    private var startedServerBySelf = false

    private let hostURL = URL(string: "http://127.0.0.1:17890")!
    private let healthURL = URL(string: "http://127.0.0.1:17890/api/health")!
    private let shutdownURL = URL(string: "http://127.0.0.1:17890/api/shutdown")!

    private lazy var directSession: URLSession = {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.connectionProxyDictionary = [:] // Bypass system HTTP/SOCKS proxy for 127.0.0.1
        cfg.timeoutIntervalForRequest = 1.0
        cfg.timeoutIntervalForResource = 1.5
        return URLSession(configuration: cfg)
    }()

    private func resolveProjectDir() -> String {
        let fm = FileManager.default
        // 1. Environment override (useful for custom installs)
        if let envDir = ProcessInfo.processInfo.environment["DJ_USB_STUDIO_HOME"],
           fm.fileExists(atPath: "\(envDir)/launch.py") {
            return envDir
        }
        // 2. Bundled inside .app/Contents/Resources/app (standalone distribution)
        if let resPath = Bundle.main.resourcePath {
            let embedded = "\(resPath)/app"
            if fm.fileExists(atPath: "\(embedded)/launch.py") {
                return embedded
            }
        }
        // 3. Sibling directory next to .app bundle (repo / unzipped folder install)
        let bundleParent = (Bundle.main.bundlePath as NSString).deletingLastPathComponent
        if fm.fileExists(atPath: "\(bundleParent)/launch.py") {
            return bundleParent
        }
        // 4. Saved pointer file written by Install-macOS.command
        if let resPath = Bundle.main.resourcePath {
            let ptrFile = "\(resPath)/project_dir.txt"
            if let saved = try? String(contentsOfFile: ptrFile, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines),
               !saved.isEmpty,
               fm.fileExists(atPath: "\(saved)/launch.py") {
                return saved
            }
        }
        // 5. Common user install locations
        let home = NSHomeDirectory()
        for candidate in [
            "\(home)/DJ-USB-Studio",
            "\(home)/Applications/DJ-USB-Studio",
            "\(home)/.gemini/antigravity/scratch/dj-usb-studio",
        ] {
            if fm.fileExists(atPath: "\(candidate)/launch.py") {
                return candidate
            }
        }
        return bundleParent
    }

    private func resolvePythonBin(projectDir: String) -> String {
        let fm = FileManager.default
        let home = NSHomeDirectory()
        var candidates: [String] = [
            "\(projectDir)/.venv/bin/python3",
            "\(projectDir)/venv/bin/python3",
        ]
        // Detect any pyenv installed versions dynamically without hardcoding a username
        let pyenvVersions = "\(home)/.pyenv/versions"
        if let dirs = try? fm.contentsOfDirectory(atPath: pyenvVersions) {
            for d in dirs.sorted().reversed() {
                candidates.append("\(pyenvVersions)/\(d)/bin/python3")
            }
        }
        candidates.append(contentsOf: [
            "\(home)/.pyenv/shims/python3",
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
        ])
        for c in candidates {
            if fm.isExecutableFile(atPath: c) {
                return c
            }
        }
        return "/usr/bin/python3"
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        buildMainMenu()
        buildMainWindow()
        showLoadingSplash()

        // Activate immediately so Dock dot lights up cleanly with zero bouncing
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)

        // Start/verify local FastAPI backend in background and load UI when ready
        DispatchQueue.global(qos: .userInitiated).async {
            self.ensureBackendAndLoad()
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            window.makeKeyAndOrderFront(nil)
        }
        NSApp.activate(ignoringOtherApps: true)
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        stopBackendSynchronously()
    }

    // MARK: - Window & Menu Construction

    private func buildMainWindow() {
        let rect = NSRect(x: 0, y: 0, width: 1420, height: 900)
        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "DJ USB Studio — XDJ-RX3 排歌与写盘工作台"
        window.minSize = NSSize(width: 980, height: 640)
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = NSColor(red: 11.0 / 255.0, green: 15.0 / 255.0, blue: 25.0 / 255.0, alpha: 1.0)
        window.titlebarAppearsTransparent = false
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()

        let config = WKWebViewConfiguration()
        // Allow dual-deck auto-mix to start Deck B cleanly on exact Bar 1.1 without autoplay blocking
        config.mediaTypesRequiringUserActionForPlayback = []
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")

        webView = WKWebView(frame: window.contentView!.bounds, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.uiDelegate = self
        webView.navigationDelegate = self
        webView.setValue(false, forKey: "drawsBackground")

        window.contentView?.addSubview(webView)
    }

    private func buildMainMenu() {
        let mainMenu = NSMenu()

        // App menu
        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于 DJ USB Studio", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "隐藏 DJ USB Studio", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = appMenu.addItem(withTitle: "隐藏其他", action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 DJ USB Studio", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        // Edit menu (essential for Cmd+C / Cmd+V / Cmd+X / Cmd+A inside WKWebView inputs)
        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        // View menu (Cmd+R reload)
        let viewItem = NSMenuItem()
        mainMenu.addItem(viewItem)
        let viewMenu = NSMenu(title: "视图")
        viewMenu.addItem(withTitle: "重新加载界面", action: #selector(reloadWebView), keyEquivalent: "r")
        viewItem.submenu = viewMenu

        // Window menu
        let winItem = NSMenuItem()
        mainMenu.addItem(winItem)
        let winMenu = NSMenu(title: "窗口")
        winMenu.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winMenu.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = winMenu

        NSApp.mainMenu = mainMenu
    }

    private func loadMainURLFresh() {
        let cacheTypes: Set<String> = [WKWebsiteDataTypeDiskCache, WKWebsiteDataTypeMemoryCache]
        WKWebsiteDataStore.default().removeData(ofTypes: cacheTypes, modifiedSince: Date(timeIntervalSince1970: 0)) {
            let req = URLRequest(url: self.hostURL, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 15)
            self.webView.load(req)
        }
    }

    @objc private func reloadWebView() {
        DispatchQueue.global(qos: .userInitiated).async {
            self.ensureBackendAndLoad()
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let nsErr = error as NSError
        // Ignore user-cancelled navigations (-999); auto-recover if local backend restarted or died
        if nsErr.code == NSURLErrorCancelled { return }
        DispatchQueue.global(qos: .userInitiated).asyncAfter(deadline: .now() + 0.5) {
            self.ensureBackendAndLoad()
        }
    }

    private func showLoadingSplash() {
        let html = """
        <!doctype html><html><head><meta charset="utf-8"><style>
        html,body{margin:0;height:100%;background:#0b0f19;color:#e2e8f0;font-family:-apple-system,BlinkMacSystemFont,sans-serif;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:14px;}
        .logo{width:64px;height:64px;border-radius:18px;background:linear-gradient(135deg,#38bdf8,#6366f1);display:flex;align-items:center;justify-content:center;font-size:32px;box-shadow:0 10px 30px rgba(56,189,248,0.35);}
        .title{font-size:18px;font-weight:800;letter-spacing:0.02em;}
        .sub{font-size:12.5px;color:#94a3b8;}
        </style></head><body>
        <div class="logo">🎧</div>
        <div class="title">DJ USB Studio</div>
        <div class="sub">正在启动本地声学引擎与 XDJ-RX3 工作台…</div>
        </body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    // MARK: - Backend Process Management

    private func isServerHealthy() -> Bool {
        let sema = DispatchSemaphore(value: 0)
        var ok = false
        let task = directSession.dataTask(with: healthURL) { _, response, _ in
            if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                ok = true
            }
            sema.signal()
        }
        task.resume()
        _ = sema.wait(timeout: .now() + 1.0)
        return ok
    }

    private func ensureBackendAndLoad() {
        var ready = isServerHealthy()
        if !ready {
            startBackendServer()
            let deadline = Date().addingTimeInterval(15.0)
            while Date() < deadline {
                if isServerHealthy() {
                    ready = true
                    break
                }
                Thread.sleep(forTimeInterval: 0.15)
            }
        }

        DispatchQueue.main.async {
            if ready {
                self.loadMainURLFresh()
            } else {
                let errHtml = """
                <!doctype html><html><head><meta charset="utf-8"><style>
                html,body{margin:0;height:100%;background:#0b0f19;color:#fda4af;font-family:-apple-system,sans-serif;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:10px;text-align:center;padding:24px;}
                code{background:rgba(255,255,255,0.08);padding:3px 8px;border-radius:6px;color:#e2e8f0;}
                </style></head><body>
                <div style="font-size:28px;">⚠️</div>
                <div style="font-size:16px;font-weight:700;">本地引擎启动超时</div>
                <div style="font-size:12.5px;color:#94a3b8;">请查看日志 <code>data/server.log</code>，或按 <code>⌘R</code> 重试加载。</div>
                </body></html>
                """
                self.webView.loadHTMLString(errHtml, baseURL: nil)
            }
        }
    }

    private func startBackendServer() {
        let projDir = resolveProjectDir()
        let pyBin = resolvePythonBin(projectDir: projDir)
        let dataDir = "\(projDir)/data"
        try? FileManager.default.createDirectory(atPath: dataDir, withIntermediateDirectories: true)

        let logPath = "\(dataDir)/server.log"
        if !FileManager.default.fileExists(atPath: logPath) {
            FileManager.default.createFile(atPath: logPath, contents: nil)
        }
        let logHandle = FileHandle(forWritingAtPath: logPath)
        logHandle?.seekToEndOfFile()

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pyBin)
        proc.arguments = ["\(projDir)/launch.py", "--server"]
        proc.currentDirectoryURL = URL(fileURLWithPath: projDir)

        var env = ProcessInfo.processInfo.environment
        let home = NSHomeDirectory()
        let extraPath = "\(projDir)/.venv/bin:\(home)/.pyenv/shims:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        env["PATH"] = extraPath + (env["PATH"].map { ":\($0)" } ?? "")
        env["NO_PROXY"] = "127.0.0.1,localhost"
        env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
        proc.environment = env

        if let h = logHandle {
            proc.standardOutput = h
            proc.standardError = h
        }

        do {
            try proc.run()
            self.serverProcess = proc
            self.startedServerBySelf = true
        } catch {
            NSLog("Failed to spawn DJ USB Studio backend: \(error)")
        }
    }

    private func stopBackendSynchronously() {
        // Ask FastAPI to shut down cleanly (handles both self-started & pre-existing server)
        var req = URLRequest(url: shutdownURL)
        req.httpMethod = "POST"
        let sema = DispatchSemaphore(value: 0)
        directSession.dataTask(with: req) { _, _, _ in
            sema.signal()
        }.resume()
        _ = sema.wait(timeout: .now() + 0.6)

        if startedServerBySelf, let p = serverProcess, p.isRunning {
            p.terminate()
        }
    }

    // MARK: - WKUIDelegate (Native Alerts, Confirms, Prompts, File Pickers & External Links)

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "DJ USB Studio"
        alert.informativeText = message
        alert.addButton(withTitle: "好")
        alert.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = "DJ USB Studio"
        alert.informativeText = message
        alert.addButton(withTitle: "确认")
        alert.addButton(withTitle: "取消")
        let res = alert.runModal()
        completionHandler(res == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let alert = NSAlert()
        alert.messageText = "DJ USB Studio"
        alert.informativeText = prompt
        let input = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
        input.stringValue = defaultText ?? ""
        alert.accessoryView = input
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        alert.window.initialFirstResponder = input
        let res = alert.runModal()
        completionHandler(res == .alertFirstButtonReturn ? input.stringValue : nil)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.canChooseFiles = true
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    func webViewDidClose(_ webView: WKWebView) {
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
