import AppKit

#if !WITH_SCRIPT
let removeScript = ""
#endif
let home = FileManager.default.homeDirectoryForCurrentUser
let store = home.appendingPathComponent("Library/Application Support/gemcue")
let target = "/Applications/gemcue.app"
let prefs = "com.shiyulab.gemcue" as CFString

let lang: String = {
    let f = (try? Data(contentsOf: store.appendingPathComponent("config.json"))).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    let v = (ProcessInfo.processInfo.environment["GEMCUE_LANG"] ?? f?["lang"] as? String ?? Locale.preferredLanguages.first ?? "en").lowercased()
    return v.hasPrefix("zh") ? "zh" : v.hasPrefix("ja") ? "ja" : "en"
}()
func T(_ a: String, _ b: String, _ c: String) -> String { lang == "zh" ? a : lang == "ja" ? c : b }

enum Copy {
    static let title = T("移除 gemcue", "Uninstall gemcue", "gemcue をアンインストール")
    static let body = [
        T("將移除 gemcue App、終端機的 gemcue 指令，以及 AI agent 中的 gemcue 說明與設定。", "This removes the gemcue app, the gemcue Terminal command, and the gemcue instructions and settings in your AI agents.", "gemcue アプリ、ターミナルの gemcue コマンド、AI エージェント内の gemcue の説明と設定を削除します。"),
        T("送件時複製的暫存檔案會移到垃圾桶，gemcue 的設定會一併移除。要求與回覆的紀錄、修改檔案前的備份會保留。", "Temporary copies made for jobs are moved to the Trash, and gemcue settings are removed. Records of requests and replies, and backups made before editing files, are kept.", "送信時にコピーした一時ファイルはゴミ箱に入れ、gemcue の設定は削除します。依頼と応答の記録、変更前のバックアップは残ります。"),
        T("你的檔案、Gemini 裡的對話、AI agent 的對話紀錄與其他設定不受影響。過程中需要輸入管理者密碼。", "Your files, chats in Gemini, AI agent chat history, and other settings are not affected. You will be asked for an administrator password.", "お使いのファイル、Gemini 内のチャット、AI エージェントのチャット履歴、その他の設定には影響しません。途中で管理者パスワードの入力が必要です。"),
    ]
    static func busy(_ n: Int) -> String { T("目前有 \(n) 件工作進行中，移除後無法取回結果。", "Jobs in progress: \(n). Results cannot be retrieved after uninstalling.", "進行中の作業が \(n) 件あります。アンインストールすると結果を受け取れません。") }
    static let cancel = T("取消", "Cancel", "キャンセル"), remove = T("移除", "Uninstall", "アンインストール"), removing = T("移除中…", "Uninstalling…", "アンインストール中…"), close = T("完成", "Done", "完了")
    static let done = T("已移除 gemcue。", "gemcue has been uninstalled.", "gemcue をアンインストールしました。")
    static let doneNote = T("AI agent 的新對話不再使用 gemcue。", "New AI agent chats will not use gemcue.", "AI エージェントの新しいチャットでは gemcue は使われません。")
    static let trashed = T("暫存檔案已移到垃圾桶，清空前都可以還原。", "The temporary copies are in the Trash. You can restore them until you empty the Trash.", "一時ファイルはゴミ箱に入れました。ゴミ箱を空にするまでは元に戻せます。")
    static func records(_ p: String) -> String { T("要求與回覆的紀錄、修改檔案前的備份保留在 \(p)。", "Records of requests and replies, and backups made before editing files, are kept in \(p).", "依頼と応答の記録、変更前のバックアップは \(p) に残っています。") }
    static func left(_ p: String) -> String { T("以下資料夾有不屬於 gemcue 的項目，已保留：\n\(p)", "These folders were kept because they contain items that are not part of gemcue:\n\(p)", "gemcue 以外の項目が含まれるため、次のフォルダは残しました：\n\(p)") }
    static func stuck(_ p: String) -> String { T("無法移除以下項目，請手動刪除：\n\(p)", "The following items could not be removed. Delete them manually:\n\(p)", "次の項目を削除できませんでした。手動で削除してください：\n\(p)") }
    static let codex = T("Codex 的設定檔中仍有 gemcue 的設定，請手動移除：\n~/.codex/config.toml", "The Codex settings file still contains gemcue settings. Remove them manually:\n~/.codex/config.toml",
                         "Codex の設定ファイルに gemcue の設定が残っています。手動で削除してください：\n~/.codex/config.toml")
    static let failed = T("無法移除 gemcue。", "gemcue could not be uninstalled.", "gemcue をアンインストールできませんでした。")
    static let missing = T("找不到 gemcue App。", "The gemcue app was not found.", "gemcue アプリが見つかりません。")
    static let missingNote = T("請重新安裝 gemcue 再移除，才能一併移除 AI agent 中的 gemcue 說明與設定。", "Reinstall gemcue, then uninstall it to also remove its instructions and settings from your AI agents.",
                               "gemcue を再インストールしてからアンインストールすると、AI エージェント内の gemcue の説明と設定も削除できます。")
}

final class Controller: NSObject, NSApplicationDelegate {
    var buttons: [NSButton] = []
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 400, height: 10), styleMask: [.titled, .closable], backing: .buffered, defer: false)

    func applicationDidFinishLaunching(_ n: Notification) {
        window.title = Copy.title
        if let i = CommandLine.arguments.firstIndex(of: "--shot"), i + 1 < CommandLine.arguments.count { return shots(URL(fileURLWithPath: CommandLine.arguments[i + 1])) }
        if FileManager.default.fileExists(atPath: target) { ask(jobs()) } else { finish(Copy.missing, [Copy.missingNote]) }
        window.center(); window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func ask(_ running: Int) {
        let cancel = NSButton(title: Copy.cancel, target: NSApp, action: #selector(NSApplication.terminate(_:))); cancel.keyEquivalent = "\u{1b}"
        let go = NSButton(title: Copy.remove, target: self, action: #selector(run))
        show([label(Copy.title, 17, bold: true)] + (Copy.body + (running > 0 ? [Copy.busy(running)] : [])).map { label($0, 13) }, [cancel, go])
    }

    func show(_ views: [NSView], _ buttons: [NSButton]) {
        let top = window.frame.maxY, spacer = NSView()
        spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        self.buttons = buttons
        let bar = NSStackView(views: [spacer] + buttons)
        bar.spacing = 10
        let stack = NSStackView(views: views + [bar])
        stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 12
        stack.edgeInsets = NSEdgeInsets(top: 22, left: 24, bottom: 20, right: 24)
        if let last = views.last { stack.setCustomSpacing(20, after: last) }
        for v in views + [bar] {
            v.translatesAutoresizingMaskIntoConstraints = false
            v.widthAnchor.constraint(equalToConstant: 368).isActive = true
            (v as? NSTextField)?.preferredMaxLayoutWidth = 368
        }
        window.contentView = stack
        window.setContentSize(stack.fittingSize)
        window.setFrameTopLeftPoint(NSPoint(x: window.frame.minX, y: top))
    }

    func label(_ s: String, _ size: CGFloat, bold: Bool = false) -> NSTextField {
        let l = NSTextField(wrappingLabelWithString: s)
        l.font = bold ? .boldSystemFont(ofSize: size) : .systemFont(ofSize: size)
        return l
    }

    func finish(_ title: String, _ notes: [String]) {
        let close = NSButton(title: Copy.close, target: NSApp, action: #selector(NSApplication.terminate(_:))); close.keyEquivalent = "\r"
        show([label(title, 17, bold: true)] + notes.filter { !$0.isEmpty }.map { label($0, 13) }, [close])
    }

    func jobs() -> Int {
        let p = Process(), out = Pipe()
        p.executableURL = URL(fileURLWithPath: target + "/Contents/MacOS/gemcue"); p.arguments = ["status", "--json"]
        p.standardOutput = out; p.standardError = FileHandle.nullDevice; p.standardInput = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return 0 }
        let d = (try? JSONSerialization.jsonObject(with: out.fileHandleForReading.readDataToEndOfFile())) as? [String: Any]
        return ["running", "queued"].reduce(0) { $0 + ((d?[$1] as? [Any])?.count ?? 0) }
    }

    @objc func run() {
        for b in buttons { b.isEnabled = false }
        buttons.last?.title = Copy.removing
        window.displayIfNeeded()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.uninstall() }
    }

    func uninstall() {
        let out = FileManager.default.temporaryDirectory.appendingPathComponent("gemcue-remove-\(ProcessInfo.processInfo.processIdentifier).json")
        FileManager.default.createFile(atPath: out.path, contents: nil)
        let list = URL(fileURLWithPath: out.path + ".data")
        FileManager.default.createFile(atPath: list.path, contents: nil)
        defer { for f in [out, list] { try? FileManager.default.removeItem(at: f) } }
        let q = { (s: String) in "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        let cmd = ["/bin/sh", "-c", removeScript, "remove.sh", NSUserName(), lang, out.path].map(q).joined(separator: " ")
        let script = "do shell script \"\(cmd.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\""))\" with administrator privileges"
        var err: NSDictionary?
        NSAppleScript(source: script)?.executeAndReturnError(&err)
        if (err?[NSAppleScript.errorNumber] as? Int) == -128 { return ask(jobs()) }
        if FileManager.default.fileExists(atPath: target) { return finish(Copy.failed, [err?[NSAppleScript.errorMessage] as? String ?? ""]) }
        let read = { (f: URL) in (try? Data(contentsOf: f)).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any] ?? [:] }
        let agents = read(out), owned = read(list), there = { (f: String) in FileManager.default.fileExists(atPath: home.appendingPathComponent(f).path) }
        let skills = agents["status"] == nil ? [".agents/skills/gemcue", ".claude/skills/gemcue"].filter(there).map { home.appendingPathComponent($0).path }
            : (agents["skill_errors"] as? [String] ?? []).map { ($0 as NSString).lastPathComponent == "SKILL.md" ? ($0 as NSString).deletingLastPathComponent : $0 }
        let toml = (try? String(contentsOf: home.appendingPathComponent(".codex/config.toml"), encoding: .utf8)) ?? ""
        let codex = (agents["status"] == nil || agents["codex_error"] != nil) && toml.contains("gemcue")
        var notes = skills.isEmpty && !codex ? [Copy.doneNote] : []
        let of = { (k: String) in owned[k] as? [String] ?? [] }, own = of("trash"), left = of("left")
        var stuck = own.filter { (try? FileManager.default.trashItem(at: URL(fileURLWithPath: $0), resultingItemURL: nil)) == nil }
        if stuck.isEmpty, !own.isEmpty { notes.append(Copy.trashed) }
        for f in of("delete") { try? FileManager.default.removeItem(atPath: f) }
        if owned["trash"] == nil, there("Gemcue") { stuck.append(home.appendingPathComponent("Gemcue").path) }
        stuck += skills
        let short = { (p: [String]) in p.map { ($0 as NSString).abbreviatingWithTildeInPath }.joined(separator: "\n") }
        if let f = of("kept").first { notes.append(Copy.records(short([(f as NSString).deletingLastPathComponent]))) }
        if !left.isEmpty { notes.append(Copy.left(short(left))) }
        if !stuck.isEmpty { notes.append(Copy.stuck(short(stuck))) }
        if codex { notes.append(Copy.codex) }
        CFPreferencesSetMultiple(nil, CFPreferencesCopyKeyList(prefs, kCFPreferencesCurrentUser, kCFPreferencesAnyHost), prefs, kCFPreferencesCurrentUser, kCFPreferencesAnyHost)
        CFPreferencesSynchronize(prefs, kCFPreferencesCurrentUser, kCFPreferencesAnyHost)
        finish(Copy.done, notes)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func shots(_ dir: URL) {
        let done = [Copy.doneNote, Copy.trashed, Copy.records("~/Library/Application Support/gemcue")]
        let all: [(String, () -> Void)] = [("ask", { self.ask(0) }), ("busy", { self.ask(2) }), ("run", { self.ask(0); for b in self.buttons { b.isEnabled = false }; self.buttons.last?.title = Copy.removing }), ("done", { self.finish(Copy.done, done) }),
                                           ("notes", { self.finish(Copy.done, [Copy.left("~/Gemcue"), Copy.stuck("~/Gemcue/slot-1\n~/.claude/skills/gemcue"), Copy.codex]) }),
                                           ("missing", { self.finish(Copy.missing, [Copy.missingNote]) }), ("failed", { self.finish(Copy.failed, ["Operation not permitted"]) })]
        window.appearance = NSAppearance(named: .aqua)
        for (n, draw) in all {
            draw(); window.layoutIfNeeded(); window.displayIfNeeded()
            guard let v = window.contentView?.superview, let r = v.bitmapImageRepForCachingDisplay(in: v.bounds) else { continue }
            v.cacheDisplay(in: v.bounds, to: r)
            try? r.representation(using: .png, properties: [:])?.write(to: dir.appendingPathComponent("un-\(lang)-\(n).png"))
        }
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared, controller = Controller()
app.delegate = controller
app.setActivationPolicy(.regular)
app.run()
