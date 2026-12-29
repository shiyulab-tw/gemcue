import AppKit
import ServiceManagement

func saved(_ key: String) -> String? {
    let f = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/gemcue/config.json")
    return ((try? Data(contentsOf: f)).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any])?[key] as? String
}
let appVersion = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
func savedLang() -> String? { saved("lang").flatMap { ["zh", "en", "ja"].contains($0) ? $0 : nil } }
func pickLang() -> String {
    let v = (ProcessInfo.processInfo.environment["GEMCUE_LANG"] ?? savedLang() ?? Locale.preferredLanguages.first ?? "en").lowercased()
    return v.hasPrefix("zh") ? "zh" : v.hasPrefix("ja") ? "ja" : "en"
}
var lang = pickLang()
func T(_ a: String, _ b: String, _ c: String) -> String { lang == "zh" ? a : lang == "ja" ? c : b }
let pages = NSDictionary(contentsOfFile: "/System/Library/ExtensionKit/Extensions/SecurityPrivacyExtension.appex/Contents/Resources/Localizable.loctable")
var page: String { (pages?[["zh": "zh_TW", "ja": "ja"][lang] ?? "en"] as? [String: Any])?["ACCESSIBILITY"] as? String ?? T("輔助使用", "Accessibility", "アクセシビリティ") }
func face(_ f: NSFont) -> NSFont {
    guard lang == "ja" else { return f }
    let bold = f.fontDescriptor.symbolicTraits.contains(.bold)
    return NSFont(descriptor: f.fontDescriptor.addingAttributes([.cascadeList: [NSFontDescriptor(name: bold ? "HiraginoSans-W6" : "HiraginoSans-W4", size: f.pointSize)]]), size: f.pointSize) ?? f
}
func phrased(_ s: String) -> String {
    guard lang == "ja" else { return s }
    let n = s as NSString, t = CFStringTokenizerCreate(nil, s as CFString, CFRange(location: 0, length: n.length), kCFStringTokenizerUnitWordBoundary, Locale(identifier: "ja") as CFLocale)
    var words: [String] = []
    while CFStringTokenizerAdvanceToNextToken(t).rawValue != 0 {
        let r = CFStringTokenizerGetCurrentTokenRange(t), w = n.substring(with: NSRange(location: r.location, length: r.length))
        let kana = w.count <= 2 && w.unicodeScalars.allSatisfy { (0x3041...0x309f).contains($0.value) }
        let tail = w.unicodeScalars.allSatisfy { "、。」）！？：…".unicodeScalars.contains($0) }
        if let last = words.last, kana && !last.hasSuffix("。") && !last.hasSuffix("、") || tail || last.hasSuffix("「") || last.hasSuffix("（") { words[words.count - 1] += w } else { words.append(w) }
    }
    return words.map { w in
        if w.allSatisfy(\.isASCII) { return w }
        return w.reduce(into: "") { o, c in if let l = o.last, l != " ", c != " ", l != "\u{2060}" { o += "\u{2060}" }; o.append(c) }
    }.joined()
}
func tagged(_ t: NSTextField) {
    guard lang == "ja" else { return }
    let a = NSMutableAttributedString(attributedString: t.attributedStringValue)
    a.addAttribute(.init(kCTLanguageAttributeName as String), value: "ja", range: NSRange(location: 0, length: a.length))
    t.attributedStringValue = a
}
func rgb(_ h: Int) -> NSColor { NSColor(srgbRed: CGFloat(h >> 16 & 255) / 255, green: CGFloat(h >> 8 & 255) / 255, blue: CGFloat(h & 255) / 255, alpha: 1) }

let gemini = "com.google.GeminiMacOS"
let store = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/gemcue")
let cli = Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/gemcue")
let W: CGFloat = 320

struct Item: Decodable { let project: String; let since: Double? }
struct Last: Decodable { let project: String; let at: Double? }
struct Missed: Decodable { let project: String; let at: Double; let reason: String? }
struct Status: Decodable {
    var state = "idle", accessibility = true, gemini_running = true
    var running: [Item] = [], queued: [Item] = []
    var last: Last?, not_sent: Missed?, paused_since: Double?
    var ready: Bool?
    var gemini_installed: Bool?, default_set: Bool?, text_only: Bool?
    var slots: Bool?
    var no_choice: Bool?
    var noChats: Bool { ready == false || slots == false && text_only != true }
    var unset: Bool { noChats && state != "paused" }
    var todo: Int {
        if state == "paused" { return 0 }
        if !accessibility { return 1 }
        if gemini_installed == false || !gemini_running { return 2 }
        if noChats { return 3 }
        return default_set == false && running.isEmpty && queued.isEmpty ? 4 : 0
    }
    var able: Bool { accessibility && gemini_running }
    var step: Int {
        if state == "paused" { return 0 }
        if noChats { return !accessibility ? 1 : gemini_installed == false || !gemini_running ? 2 : 3 }
        return default_set == false && accessibility && gemini_running && running.isEmpty && queued.isEmpty ? 4 : 0
    }
}

func doneNote(_ now: Status, _ linked: Bool, _ other: String?) -> String {
    let first = now.text_only == true ? T("設定完成，這個帳號只能送純文字。\n", "All set. This account can send plain text only.", "設定が完了しました。このアカウントで送れるのはテキストだけです。")
        : now.no_choice == true ? T("設定完成，模型由 Gemini 自動選。\n", "All set. Gemini picks the model.", "設定が完了しました。モデルは Gemini が自動で選びます。")
        : T("設定完成。\n", "All set.", "設定が完了しました。")
    let how = linked ? T("在 AI agent 開新對話，交辦工作時請它使用 gemcue。", " Start a new chat with your AI agent and ask it to use gemcue for the task.", "\nAI エージェントで新しいチャットを開き、作業を頼むときに gemcue を使うように伝えてください。")
        : T("請你的 agent 執行「gemcue guide」，就能開始用。", " Ask your agent to run \"gemcue guide\" to get started.", "\nエージェントに「gemcue guide」を実行してもらうと使えます。")
    return first + how + (other.map { "\n\n" + $0 } ?? "")
}

struct Setup {
    var step: Int, busy = false, started = false
    var progress: String?, error: String?
}

let settingsPage = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!
let geminiPage = URL(string: "https://gemini.google/mac/")!

func firstSentence(_ s: String) -> String {
    if let r = s.range(of: "。") { return String(s[..<r.upperBound]) }
    if let r = s.range(of: ". ") { return String(s[..<r.lowerBound]) + "." }
    return s
}

let serial = DispatchQueue(label: "pause", qos: .userInitiated)
func gemcue(_ args: [String], on q: DispatchQueue = .global(qos: .userInitiated), done: @escaping (Data) -> Void) {
    q.async {
        let p = Process(), out = Pipe()
        p.executableURL = cli; p.arguments = args
        p.standardOutput = out; p.standardError = FileHandle.nullDevice; p.standardInput = FileHandle.nullDevice
        var data = Data()
        if (try? p.run()) != nil { data = out.fileHandleForReading.readDataToEndOfFile(); p.waitUntilExit() }
        DispatchQueue.main.async { done(data) }
    }
}

func gemcueLines(_ args: [String], line: @escaping (String) -> Void, done: @escaping (Int32, Data) -> Void) -> Process {
    let p = Process(), out = Pipe(), err = Pipe()
    p.executableURL = cli; p.arguments = args
    p.standardOutput = out; p.standardError = err; p.standardInput = FileHandle.nullDevice
    do { try p.run() } catch { DispatchQueue.main.async { done(-1, Data()) }; return p }
    DispatchQueue.global(qos: .userInitiated).async {
        var buffer = Data()
        while true {
            let chunk = err.fileHandleForReading.availableData
            if chunk.isEmpty { break }
            buffer.append(chunk)
            while let n = buffer.firstIndex(of: 10) {
                let text = String(decoding: buffer[buffer.startIndex..<n], as: UTF8.self)
                buffer.removeSubrange(buffer.startIndex...n)
                DispatchQueue.main.async { line(text.hasPrefix("[gemcue] ") ? String(text.dropFirst(9)) : text) }
            }
        }
        let data = out.fileHandleForReading.readDataToEndOfFile(); p.waitUntilExit()
        DispatchQueue.main.async { done(p.terminationStatus, data) }
    }
    return p
}

func glyph(_ state: String, lit: Bool = true) -> NSImage {
    let name = ["paused": "menu-paused", "attention": "menu-attention"][state] ?? (lit ? "menu-idle" : "menu-off")
    let img = Bundle.main.image(forResource: name) ?? NSApp.applicationIconImage.copy() as! NSImage
    img.size = NSSize(width: 18, height: 18); img.isTemplate = true
    return img
}

func ago(_ t: Double) -> String {
    let s = Date().timeIntervalSince1970 - t
    if s < 60 { return T("剛剛", "just now", "たった今") }
    if s < 3600 { return T("\(Int(s / 60)) 分鐘前", "\(Int(s / 60)) min ago", "\(Int(s / 60)) 分前") }
    let f = DateFormatter(); f.dateFormat = s < 72000 ? "HH:mm" : T("M/d HH:mm", "MMM d HH:mm", "M/d HH:mm")
    return f.string(from: Date(timeIntervalSince1970: t))
}

func took(_ t: Double) -> String {
    let m = Int((Date().timeIntervalSince1970 - t) / 60)
    return m < 1 ? T("不到 1 分鐘", "under 1 min", "1 分未満") : T("已 \(m) 分鐘", "\(m) min", "\(m) 分経過")
}

final class Tube: NSView {
    let stack = NSStackView(), frozen: Bool
    init(width: CGFloat, frozen: Bool = false) {
        self.frozen = frozen
        super.init(frame: .zero)
        stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 5
        stack.edgeInsets = NSEdgeInsets(top: 12, left: 14, bottom: 12, right: 14); stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        NSLayoutConstraint.activate([stack.topAnchor.constraint(equalTo: topAnchor), stack.bottomAnchor.constraint(equalTo: bottomAnchor), stack.leadingAnchor.constraint(equalTo: leadingAnchor),
                                     stack.trailingAnchor.constraint(equalTo: trailingAnchor), widthAnchor.constraint(equalToConstant: width)])
    }
    required init?(coder: NSCoder) { nil }
    override func draw(_ r: NSRect) {
        NSBezierPath(roundedRect: bounds, xRadius: 10, yRadius: 10).addClip()
        NSGradient(starting: rgb(0x16241C), ending: rgb(0x060C08))?.draw(in: bounds, relativeCenterPosition: NSPoint(x: 0, y: 0.2))
        NSColor(white: 0, alpha: 0.2).setFill()
        for y in stride(from: 0, to: bounds.height, by: 3) { NSRect(x: 0, y: y, width: bounds.width, height: 1).fill(using: .sourceOver) }
        if !frozen { return }
        for (x, w, y, c) in [(0.06, 0.13, 7, 0xD4FFE4), (0.24, 0.28, 7, 0x7FA48C), (0.55, 0.06, 7, 0xD4FFE4), (0.70, 0.23, 7, 0x7FA48C),
                             (0.0, 0.11, 3, 0x7FA48C), (0.33, 0.08, 3, 0xD4FFE4), (0.58, 0.24, 3, 0x7FA48C), (0.88, 0.12, 3, 0xD4FFE4)] as [(CGFloat, CGFloat, CGFloat, Int)] {
            rgb(c).withAlphaComponent(0.75).setFill(); NSRect(x: x * bounds.width, y: y, width: w * bounds.width, height: 1).fill(using: .sourceOver)
        }
    }
}

final class Osd: NSView {
    private var word: NSAttributedString { NSAttributedString(string: T("暫停", "PAUSE", "一時停止"), attributes: [.font: face(.monospacedSystemFont(ofSize: lang == "zh" ? 15 : 14, weight: .bold)), .foregroundColor: rgb(0xD4FFE4)]) }
    static let pad: CGFloat = 10
    override var intrinsicContentSize: NSSize { NSSize(width: ceil(word.size().width) + 17 + Osd.pad * 2, height: 20 + Osd.pad * 2) }
    override func draw(_ r: NSRect) {
        let glow = NSShadow(); glow.shadowColor = rgb(0x4BE08A).withAlphaComponent(0.85); glow.shadowBlurRadius = 8; glow.set()
        rgb(0xD4FFE4).setFill()
        for x in [0, 6.6] as [CGFloat] { NSBezierPath(roundedRect: NSRect(x: Osd.pad + x, y: Osd.pad + 4, width: 3.4, height: 12), xRadius: 0.6, yRadius: 0.6).fill() }
        word.draw(at: NSPoint(x: Osd.pad + 17, y: Osd.pad + (20 - word.size().height) / 2))
    }
}

final class Key: NSButton {
    override func mouseDown(with e: NSEvent) { layer?.opacity = 0.55; super.mouseDown(with: e); layer?.opacity = 1 }
}

final class Card: NSViewController {
    var act: ((String) -> Void)?
    private let stack = NSStackView()
    private let ink = 0x22302A, soft = 0x5E6458, paper = 0xF4F1EA, core = 0xD4FFE4, dim = 0x7FA48C, green = 0x4BE08A, amber = 0xFFC46B

    private(set) var inner = NSSize.zero
    private var rim: CGFloat = 13
    private func wrap() { preferredContentSize = NSSize(width: inner.width + rim * 2, height: inner.height + rim * 2) }
    override func viewDidLayout() {
        super.viewDidLayout()
        let now = view.safeAreaInsets.top
        if now > 0, now != rim { rim = now; wrap() }
    }
    override func loadView() {
        view = NSView(); view.wantsLayer = true; view.layer?.backgroundColor = rgb(paper).cgColor
        let safe = view.safeAreaLayoutGuide
        stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 11
        stack.edgeInsets = NSEdgeInsets(top: 16, left: 16, bottom: 16, right: 16)
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([stack.topAnchor.constraint(equalTo: safe.topAnchor), stack.bottomAnchor.constraint(equalTo: safe.bottomAnchor),
                                     stack.leadingAnchor.constraint(equalTo: safe.leadingAnchor), stack.trailingAnchor.constraint(equalTo: safe.trailingAnchor),
                                     stack.widthAnchor.constraint(equalToConstant: W)])
    }

    private func text(_ s: String, _ size: CGFloat, _ color: Int, _ font: NSFont? = nil) -> NSTextField {
        let t = NSTextField(labelWithString: s)
        t.font = face(font ?? .systemFont(ofSize: size)); t.textColor = rgb(color)
        t.lineBreakMode = .byTruncatingMiddle; t.setContentCompressionResistancePriority(.defaultLow, for: .horizontal); tagged(t)
        return t
    }
    private func para(_ s: String, _ color: Int, _ font: NSFont, width: CGFloat, lines: Int) -> NSTextField {
        let t = NSTextField(wrappingLabelWithString: phrased(s))
        t.font = face(font); t.textColor = rgb(color); t.isSelectable = false
        t.maximumNumberOfLines = lines; t.cell?.truncatesLastVisibleLine = true; t.lineBreakStrategy = []
        t.preferredMaxLayoutWidth = width; t.widthAnchor.constraint(equalToConstant: width).isActive = true; tagged(t)
        return t
    }
    private func bold(_ s: String, _ size: CGFloat = 12.5) -> NSTextField { text(s, size, ink, .boldSystemFont(ofSize: size)) }
    private func mono(_ s: String, _ color: Int) -> NSTextField { text(s, 12.5, color, .monospacedSystemFont(ofSize: 12.5, weight: .regular)) }

    private func button(_ title: String, _ id: String, symbol: String? = nil, primary: Bool = false) -> Key {
        let b = Key(title: "", target: self, action: #selector(tap(_:)))
        b.identifier = NSUserInterfaceItemIdentifier(id); b.isBordered = false; b.setAccessibilityLabel(title)
        let label = NSMutableAttributedString()
        if let symbol, let i = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)?.withSymbolConfiguration(.init(pointSize: 11, weight: .bold).applying(.init(paletteColors: [rgb(ink)]))) {
            let a = NSTextAttachment(); a.image = i; a.bounds = NSRect(x: 0, y: ((primary ? 9.2 : 8.4) - i.size.height) / 2, width: i.size.width, height: i.size.height)
            label.append(NSAttributedString(attachment: a)); label.append(NSAttributedString(string: "  "))
        }
        label.append(NSAttributedString(string: title))
        label.addAttributes([.font: face(.systemFont(ofSize: 12, weight: .semibold)), .foregroundColor: rgb(ink)], range: NSRange(location: 0, length: label.length))
        b.attributedTitle = label
        b.wantsLayer = true; b.layer?.cornerRadius = 6; b.layer?.backgroundColor = rgb(0xEAE6DC).cgColor
        if primary { b.layer?.borderWidth = 1; b.layer?.borderColor = rgb(0xC9BFA9).cgColor }
        b.heightAnchor.constraint(equalToConstant: primary ? 28 : 24).isActive = true
        b.widthAnchor.constraint(equalToConstant: ceil(label.size().width) + (primary ? 28 : 20)).isActive = true
        return b
    }

    private func row(_ l: NSView, _ r: NSView? = nil, width: CGFloat = W - 32) -> NSView {
        let gap = NSView(); gap.setContentHuggingPriority(.init(1), for: .horizontal)
        let s = NSStackView(views: r == nil ? [l] : [l, gap, r!]); s.spacing = 8; s.alignment = .centerY
        r?.setContentCompressionResistancePriority(.required, for: .horizontal)
        s.widthAnchor.constraint(equalToConstant: width).isActive = true
        return s
    }

    @objc private func tap(_ b: NSControl) { act?(b.identifier?.rawValue ?? "") }

    private func screen(_ s: Status, _ setup: Setup?) -> Tube {
        let off = s.state == "paused", t = Tube(width: W - 32, frozen: off), inner = W - 60
        let lead = off ? 0x266A43 : green, main = off ? 0x607769 : core, rest = off ? 0x465E4F : dim
        func head(_ mark: String, _ c: Int, _ m: String, _ mc: Int) {
            let h = NSStackView(views: [mono(mark, c), mono(m, mc)]); h.spacing = 7; t.stack.addArrangedSubview(h)
        }
        func detail(_ a: String, _ b: String) { t.stack.addArrangedSubview(row(mono("  " + a, rest), mono(b, rest), width: inner)) }
        if let g = setup {
            let (title, body) = words(s, g)
            let working = g.busy && g.step >= 3
            head(working ? ">" : "!", working ? green : amber, title, working ? core : amber)
            t.stack.addArrangedSubview(para(body, dim, .monospacedSystemFont(ofSize: 12, weight: .regular), width: inner, lines: 5))
            return t
        }
        if s.state == "attention" {
            head("!", amber, s.accessibility ? T("Gemini 未開啟", "Gemini is not open", "Gemini が起動していません") : T("權限未開啟", "Permission not granted", "許可されていません"), amber)
        } else {
            let busy = T("\(s.running.count) 件進行中", "\(s.running.count) in progress", "\(s.running.count) 件実行中") + (s.queued.isEmpty ? "" : T("，\(s.queued.count) 件排隊", ", \(s.queued.count) queued", "、\(s.queued.count) 件待ち"))
            head(">", lead, s.running.isEmpty && s.queued.isEmpty ? T("沒有工作", "No jobs", "作業なし") : busy, main)
        }
        for (j, waiting) in (s.running.map { ($0, false) } + s.queued.map { ($0, true) }).prefix(3) { detail(j.project, waiting ? T("排隊中", "queued", "順番待ち") : j.since.map(took) ?? "") }
        if let m = s.not_sent {
            let why = ["gemini_not_running": T("Gemini 未開啟", "Gemini closed", "Gemini 未起動"), "no_spare_chat": T("對話不夠用", "no chats left", "空きチャットなし"), "locked": T("螢幕鎖定", "locked", "画面ロック中")][m.reason ?? ""] ?? T("看 agent 對話", "check agent", "エージェントを確認")
            detail(T("\(ago(m.at))有一件沒送出", "Not sent · \(ago(m.at))", "未送信・\(ago(m.at))"), s.state == "attention" ? "" : why)
        } else if let l = s.last, s.running.isEmpty, s.queued.isEmpty { detail(T("最近完成", "Last finished", "前回の完了"), l.at.map(ago) ?? "") }
        if off {
            let o = Osd(); o.translatesAutoresizingMaskIntoConstraints = false; t.addSubview(o)
            NSLayoutConstraint.activate([o.trailingAnchor.constraint(equalTo: t.trailingAnchor, constant: Osd.pad - 14), o.topAnchor.constraint(equalTo: t.topAnchor, constant: 9 - Osd.pad)])
        }
        return t
    }

    private func words(_ s: Status, _ g: Setup) -> (String, String) {
        if let e = g.error { return (T("這一步沒有完成", "This step did not finish", "うまくいきませんでした"), e) }
        switch g.step {
        case 1: return (T("需要你授權", "Permission needed", "許可が必要です"),
                        g.busy ? T("在打開的清單找到 gemcue，打開右邊的開關。清單裡沒有的話，按清單下方的「+」，\n從「應用程式」加入。",
                                   "Find gemcue in the list and turn on the switch next to it. Not listed? Click + below the list and add it from Applications.", "開いた一覧で gemcue を見つけ、右側のスイッチをオンにしてください。一覧にない場合は、下の「+」をクリックし、「アプリケーション」から追加してください。")
                               : T("gemcue 要靠這項權限操作 Gemini。按下按鈕會打開系統設定的清單。",
                                   "gemcue needs this permission to control Gemini. Click below to open System Settings.", "gemcue が Gemini を操作するために必要です。ボタンをクリックすると、システム設定の一覧が開きます。"))
        case 2: return s.gemini_installed == false
            ? (T("尚未安裝 Gemini", "Gemini is not installed", "Gemini がインストールされていません"), T("下載並安裝 Gemini 桌面版，開啟後登入，\n接著自動繼續。", "Download and install Gemini Desktop, then open it and sign in. Setup continues automatically.", "Gemini デスクトップアプリをインストールし、開いてログインしてください。自動で次に進みます。"))
            : (T("Gemini 未開啟", "Gemini is not open", "Gemini が起動していません"), T("開啟 Gemini 並登入，登入後會自動繼續。", "Open Gemini and sign in. Setup continues automatically.", "Gemini を開いてログインしてください。\nログインすると自動で次に進みます。"))
        case 3: return g.busy
            ? (T("正在建立對話", "Creating chats", "チャットを作成中"), g.progress.map { $0.count > 110 ? $0.prefix(110) + "…" : $0 } ?? T("準備中…", "Getting ready…", "準備中…"))
            : (T("還沒有專用對話", "No reserved chats yet", "専用チャットがありません"), T("gemcue 會在 Gemini 建立幾個專用對話。\n按下按鈕後，請點一下 Gemini 的視窗，\n約 30 秒完成。",
                                                           "gemcue creates its own chats in Gemini. After you start, click the Gemini window. It takes about 30 seconds.", "Gemini に専用のチャットを作ります。\nボタンを押し、Gemini のウインドウを\nクリックしてください（約 30 秒）。"))
        default: return (g.busy ? T("正在儲存", "Saving", "保存中") : T("還沒有預設值", "No defaults yet", "既定の設定がありません"),
                         s.no_choice == true ? T("這個帳號由 Gemini 自動選模型，不用挑。", "Gemini picks the model for this account, so there is nothing to choose.", "このアカウントでは Gemini がモデルを自動で選びます。選ぶ必要はありません。") :
                         T("建議設定：一般對話、最強模型、中等思考。agent 沒有指定時用這組。", "Suggested: Chat mode, strongest model, medium thinking. Used when an agent does not specify.", "おすすめ：チャットモード、最も高性能なモデル、思考レベルは中。エージェントが指定しないときに使われます。"))
        }
    }

    private func action(_ s: Status, _ g: Setup) -> ((String, String, String?), String) {
        if g.error != nil { return ((T("再試一次", "Try Again", "もう一度試す"), "retry", "arrow.clockwise"), T("處理好上面的問題再按。", "Fix the problem above first.", "上の問題を解決してから押してください。")) }
        let go = (g.started || g.step > 1 ? T("繼續設定", "Continue Setup", "設定を続ける") : T("開始設定", "Start Setup", "設定を始める"), "setup", "play.fill" as String?)
        let wait = (T("設定中…", "Setting up…", "設定中…"), "wait", nil as String?)
        switch g.step {
        case 1: return g.busy ? ((T("再打開系統設定", "Reopen System Settings", "システム設定をもう一度開く"), "page", nil), T("開關打開後自動接下一步。", "Setup continues once the switch is on.", "スイッチをオンにすると自動で次に進みます。"))
                              : (go, T("做完會自動接下一步。", "Each step leads to the next.", "終わると自動で次に進みます。"))
        case 2: return (s.gemini_installed == false ? (T("下載 Gemini", "Download Gemini", "Gemini をダウンロード"), "download", "arrow.down") : (T("開啟 Gemini", "Open Gemini", "Gemini を開く"), "gemini", nil),
                        T("做完會自動接下一步。", "Each step leads to the next.", "終わると自動で次に進みます。"))
        case 3: return g.busy ? (wait, T("請點一下 Gemini 的視窗，約 30 秒由工具操作。", "Click the Gemini window. The tool then works for about 30 seconds.", "Gemini のウインドウをクリックしてください。約 30 秒はツールが操作します。"))
                              : (go, T("這段時間先不要打字。", "Do not type while it works.", "その間は入力しないでください。"))
        default: return (g.busy ? wait : s.no_choice == true ? (T("完成設定", "Finish Setup", "設定を完了"), "defaults", "checkmark") : (T("使用建議設定", "Use Suggested Settings", "おすすめの設定を使う"), "defaults", "checkmark"), T("按了才會套用。", "Nothing changes until you click.", "押すまで変更されません。"))
        }
    }

    func show(_ now: Status, note: String? = nil, slow: Bool = false, setup: Setup? = nil) {
        var s = now, note = note
        if s.state == "paused", !s.able {
            s.state = "attention"
            note = note ?? T("送件目前是暫停的，處理好之後可以在這裡恢復。", "Sending is paused. You can resume it here once this is fixed.", "送信は一時停止中です。上の問題を解決すると、ここで再開できます。")
        }
        _ = view
        stack.arrangedSubviews.forEach { $0.removeFromSuperview() }
        let name = setup.map { T("設定 \($0.step)／4", "Setup \($0.step)/4", "設定 \($0.step)/4") } ?? ["paused": T("已暫停", "Paused", "一時停止中"), "attention": T("需要處理", "Needs attention", "要対応"), "working": T("工作中", "Working", "作業中")][s.state] ?? T("閒置", "Idle", "待機中")
        let icon = NSImageView(image: Bundle.main.image(forResource: "logo") ?? NSApp.applicationIconImage); icon.imageScaling = .scaleProportionallyUpOrDown
        icon.widthAnchor.constraint(equalToConstant: 30).isActive = true; icon.heightAnchor.constraint(equalToConstant: 30).isActive = true
        let title = NSStackView(views: [icon, text("gemcue", 17, ink, .monospacedSystemFont(ofSize: 17, weight: .bold))]); title.spacing = 8
        stack.addArrangedSubview(row(title, bold(name, 13)))
        stack.addArrangedSubview(screen(s, setup))
        let off = s.state == "paused"; var main: NSView?, small: NSView?
        if let g = setup {
            let m = action(s, g).0; main = button(m.0, m.1, symbol: m.2, primary: true)
        } else if s.state == "attention" {
            let m: (String, String, String?) = !s.accessibility ? (T("開啟系統設定", "Open System Settings", "システム設定を開く"), "settings", nil)
                : s.gemini_installed == false ? (T("下載 Gemini", "Download Gemini", "Gemini をダウンロード"), "download", "arrow.down") : (T("開啟 Gemini", "Open Gemini", "Gemini を開く"), "gemini", nil)
            main = button(m.0, m.1, symbol: m.2, primary: true)
        }
        if let note = note ?? (setup == nil && !off && s.text_only == true ? T("這個帳號只能送純文字，不能送資料夾與圖片。", "This account can send plain text only, not folders or images.", "このアカウントで送れるのはテキストだけです。フォルダと画像は送れません。") : nil) {
            stack.addArrangedSubview(para(note, soft, .systemFont(ofSize: 11.5), width: W - 32, lines: 9))
        }
        if slow {
            small = button(off ? T("正在暫停…", "Pausing…", "一時停止の処理中…") : T("正在恢復…", "Resuming…", "再開しています…"), "wait")
        } else if s.able, setup == nil || !s.unset && !off {
            small = off ? button(T("恢復送件", "Resume", "送信を再開"), "resume", symbol: "play.fill") : button(T("暫停送件", "Pause", "送信を一時停止"), "pause", symbol: "pause.fill")
        }
        let keys = [main, small].compactMap { $0 }
        if !keys.isEmpty { let g = NSStackView(views: keys); g.spacing = 8; g.alignment = .centerY; stack.addArrangedSubview(row(g)) }
        view.layoutSubtreeIfNeeded()
        inner = NSSize(width: W, height: stack.fittingSize.height); wrap()
    }
}

final class Menu: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let pop = NSPopover(), card = Card()
    var now = Status(), blink: Timer?, lit = true, watch: [DispatchSourceFileSystemObject] = [], selfWatch: DispatchSourceFileSystemObject?, agents: DispatchSourceFileSystemObject?, pending = false
    var turn = 0, switching = false, slow = false, note: String?, poll: Timer?, ticks = 0
    var guiding = false, loaded = false, last = 0, busy = 0, progress: String?, failed: (step: Int, why: String)?, finished = false, linked = false, other: String?, running: Process?, granted = 0

    func applicationDidFinishLaunching(_ n: Notification) {
        item.button?.target = self; item.button?.action = #selector(toggle); item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
        item.behavior = [.removalAllowed, .terminationOnRemoval]; item.isVisible = true
        item.button?.setAccessibilityLabel("gemcue")
        pop.contentViewController = card; pop.behavior = .transient; pop.animates = false; pop.appearance = NSAppearance(named: .aqua); pop.hasFullSizeContent = true; pop.delegate = self
        if pop.responds(to: Selector(("setShouldHideAnchor:"))) { pop.setValue(true, forKey: "shouldHideAnchor") }
        card.act = { [weak self] in self?.handle($0) }
        if CommandLine.arguments.contains("--shot") { shoot(); return }
        draw(); refresh(); follow(); watchSelf(); watchAgents()
        let c = NSWorkspace.shared.notificationCenter
        for k in [NSWorkspace.didLaunchApplicationNotification, NSWorkspace.didTerminateApplicationNotification] {
            c.addObserver(forName: k, object: nil, queue: .main) { [weak self] n in
                if (n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication)?.bundleIdentifier == gemini { self?.soon() }
            }
        }
    }

    func applicationWillTerminate(_ n: Notification) { if running?.isRunning == true { running?.terminate() } }

    func popoverDidClose(_ n: Notification) {
        seat?.orderOut(nil)
        if finished { finished = false; draw() }
        if step == 0, failed != nil { failed = nil; draw() }
    }

    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows: Bool) -> Bool { if !pop.isShown { toggle() }; return false }

    func watchSelf() {
        guard let me = Bundle.main.executablePath else { return }
        let fd = open(me, O_EVTONLY); if fd < 0 { return }
        let s = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: [.delete, .rename], queue: .main)
        s.setEventHandler {
            s.cancel()
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) {
                if FileManager.default.isExecutableFile(atPath: me) {
                    let p = Process(); p.executableURL = URL(fileURLWithPath: "/bin/sh")
                    p.arguments = ["-c", "sleep 1; exec /usr/bin/open -g \"$0\"", Bundle.main.bundlePath]; try? p.run()
                }
                NSApp.terminate(nil)
            }
        }
        s.setCancelHandler { close(fd) }; s.resume(); selfWatch = s
    }

    func watchAgents() {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let there = { Set([".claude", ".codex"].filter { FileManager.default.fileExists(atPath: home.appendingPathComponent($0).path) }) }
        gemcue(["connect", "--auto", "--json"], on: serial) { _ in }
        let fd = open(home.path, O_EVTONLY); if fd < 0 { return }
        var known = there()
        let s = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: .write, queue: .main)
        s.setEventHandler {
            let now = there(), new = !now.subtracting(known).isEmpty; known = now
            if new { DispatchQueue.main.asyncAfter(deadline: .now() + 10) { gemcue(["connect", "--auto", "--json"], on: serial) { _ in } } }
        }
        s.setCancelHandler { close(fd) }; s.resume(); agents = s
    }

    func follow() {
        watch.forEach { $0.cancel() }; watch = []
        for d in [store, store.appendingPathComponent("jobs"), store.appendingPathComponent("queue")] {
            try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
            let fd = open(d.path, O_EVTONLY); if fd < 0 { continue }
            let s = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: .write, queue: .main)
            s.setEventHandler { [weak self] in self?.soon() }; s.setCancelHandler { close(fd) }; s.resume(); watch.append(s)
        }
    }

    func soon() {
        if pending { return }
        pending = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { [weak self] in self?.pending = false; self?.refresh() }
    }

    func refresh() {
        let mine = turn
        gemcue(["status", "--json"]) { [weak self] d in
            guard let self, !self.switching, mine == self.turn, let s = try? JSONDecoder().decode(Status.self, from: d) else { return }
            self.now = s
            self.granted = self.busy == 1 && s.accessibility ? self.granted + 1 : 0
            if self.granted == 2 { self.running?.terminate() }
            self.advance(); self.draw()
        }
    }

    func advance() {
        if !loaded {
            loaded = true
            let installed = CommandLine.arguments.contains("--installed"), new = UserDefaults.standard.string(forKey: "seen") != appVersion
            let first = !UserDefaults.standard.bool(forKey: "guided")
            UserDefaults.standard.set(true, forKey: "guided"); UserDefaults.standard.set(appVersion, forKey: "seen")
            if now.state == "paused" ? installed : installed || now.unset && first || new && !now.unset && !now.able {
                guiding = now.state != "paused"; last = -1
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in
                    guard let self else { return }
                    if self.guiding { self.advance() } else { self.last = 0; self.reveal() }
                }
                return
            }
        }
        if busy != 0 { return }
        let step = self.step
        if let f = failed, step != 0, step < f.step { failed = nil }
        if !guiding || failed != nil || now.state == "paused" || step == last { return }
        let was = last; last = step
        switch step {
        case 1: grant()
        case 3: setUpChats(after: was == 2 ? 5 : 0); reveal()
        case 4 where now.no_choice == true: useDefaults()
        case 2, 4: reveal()
        default:
            if now.default_set == false { last = was; return }
            guiding = false
            gemcue(["connect", "--setup", "--json"], on: serial) { [weak self] d in
                let r = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any]
                self?.linked = r?["status"] as? String == "ok" && (r?["installed"] as? [Any])?.isEmpty == false
                self?.other = r?["other"] as? String
                self?.finished = true; self?.reveal()
            }
        }
    }

    var step: Int { guiding ? now.todo : now.step }

    var setup: Setup? {
        if busy != 0 { return Setup(step: busy, busy: true, started: true, progress: progress) }
        if let f = failed { return Setup(step: f.step, started: true, error: f.why) }
        return step == 0 ? nil : Setup(step: step, started: guiding || last > 0)
    }

    func reveal() {
        if pop.isShown { return }
        draw(); show()
    }

    private var squeezed: Bool {
        guard let w = item.button?.window, let s = w.screen ?? NSScreen.main else { return true }
        if let right = s.auxiliaryTopRightArea, w.frame.midX < right.minX { return true }
        return s.visibleFrame.maxY < s.frame.maxY && !w.occlusionState.contains(.visible)
    }
    private var seat: NSWindow?

    private func show() {
        pop.contentSize = card.preferredContentSize
        if !squeezed, let b = item.button { pop.show(relativeTo: b.bounds, of: b, preferredEdge: .minY); return }
        guard let s = NSScreen.main else { return }
        let w = seat ?? NSWindow(contentRect: NSRect(x: 0, y: 0, width: 2, height: 2), styleMask: .borderless, backing: .buffered, defer: false)
        w.isReleasedWhenClosed = false; w.isOpaque = false; w.backgroundColor = .clear; w.ignoresMouseEvents = true; w.level = .statusBar
        w.setFrameOrigin(NSPoint(x: s.visibleFrame.maxX - card.preferredContentSize.width / 2 - 12, y: s.visibleFrame.maxY - 2))
        w.orderFrontRegardless(); seat = w
        if let v = w.contentView { pop.show(relativeTo: v.bounds, of: v, preferredEdge: .minY) }
    }

    func grant() {
        if busy != 0 { return }
        busy = 1; failed = nil; progress = nil
        running = gemcueLines(["doctor", "--request-access", "--guide", "--json"], line: { _ in }) { [weak self] code, _ in
            guard let self else { return }
            if code != 0 && code != 3 && !self.now.accessibility {
                self.busy = 0; self.failed = (1, T("無法打開權限設定。", "Could not open the permission settings.", "許可の設定を開けませんでした。")); self.draw(); self.refresh()
            } else { self.settle() }
        }
        draw()
    }

    func setUpChats(after delay: Double = 0) {
        if busy != 0 { return }
        busy = 3; failed = nil; progress = nil; draw()
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            guard let self else { return }
            self.running = gemcueLines(["init", "--json"], line: { [weak self] l in self?.progress = l; self?.draw() }) { [weak self] code, d in
                self?.finish(3, code == 0 || code == 5, d)
            }
        }
    }

    func useDefaults() {
        if busy != 0 { return }
        guiding = true; busy = 4; last = 4; failed = nil; draw()
        running = gemcueLines(["config", "default", "--mode", "chat", "--model", "strongest", "--effort", "medium", "--json"], line: { _ in }) { [weak self] code, d in
            self?.finish(4, code == 0, d)
        }
    }

    private func finish(_ step: Int, _ ok: Bool, _ data: Data) {
        if ok { settle(); return }
        let why = ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["error"] as? String
        busy = 0; failed = (step, why.map(firstSentence) ?? T("指令沒有完成。", "The command did not finish.", "コマンドが完了しませんでした。"))
        draw(); reveal(); refresh()
    }

    private func settle() {
        gemcue(["status", "--json"]) { [weak self] d in
            guard let self else { return }
            self.busy = 0; self.granted = 0; self.turn += 1
            if let s = try? JSONDecoder().decode(Status.self, from: d) { self.now = s }
            self.advance(); self.draw()
        }
    }

    func keepLooking() {
        if !(now.unset || now.state == "attention" || guiding) { poll?.invalidate(); poll = nil; return }
        if poll != nil { return }
        poll = Timer.scheduledTimer(withTimeInterval: 4, repeats: true) { [weak self] _ in
            guard let self else { return }
            self.ticks += 1; if self.pop.isShown || self.guiding || self.ticks % 5 == 0 { self.refresh() }
        }
    }

    func draw() {
        blink?.invalidate(); blink = nil; lit = true
        let creating = busy == 3
        item.button?.image = glyph(creating ? "working" : now.unset ? "attention" : now.state)
        item.button?.toolTip = creating ? T("gemcue 設定中", "Setting up gemcue", "gemcue を設定中です") : now.unset ? T("gemcue 尚未設定", "gemcue is not set up yet", "gemcue は未設定です") : ["paused": T("gemcue 已暫停", "gemcue is paused", "gemcue は一時停止中です"), "attention": T("gemcue 需要你處理", "gemcue needs attention", "gemcue の確認が必要です"), "working": T("gemcue 工作中", "gemcue is working", "gemcue は作業中です")][now.state] ?? "gemcue"
        if creating || (now.state == "working" && !now.unset) {
            blink = Timer.scheduledTimer(withTimeInterval: 0.7, repeats: true) { [weak self] _ in
                guard let self else { return }
                self.lit.toggle(); self.item.button?.image = glyph("working", lit: self.lit)
            }
        }
        keepLooking()
        let done = finished && setup == nil ? doneNote(now, linked, other) : nil
        let hidden = squeezed && setup == nil ? T("選單列放不下 gemcue 的圖示。之後要看這個畫面，請打開「應用程式」裡的 gemcue。", "The menu bar has no room for the gemcue icon. To see this panel again, open gemcue from Applications.",
                                                  "メニューバーに gemcue のアイコンを表示する空きがありません。この画面をもう一度見るには、「アプリケーション」の gemcue を開いてください。") : nil
        card.show(now, note: note ?? done ?? hidden, slow: slow, setup: setup)
        if pop.isShown { pop.contentSize = card.preferredContentSize }
    }

    private func options(_ b: NSStatusBarButton) {
        pop.performClose(nil)
        optionsMenu().popUp(positioning: nil, at: NSPoint(x: 0, y: b.bounds.height + 5), in: b)
    }
    private func optionsMenu() -> NSMenu {
        let m = NSMenu()
        let login = m.addItem(withTitle: T("登入時自動開啟", "Open at Login", "ログイン時に開く"), action: #selector(flipLogin), keyEquivalent: ""); login.target = self
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        let limit = m.addItem(withTitle: T("模型額度用完時", "When a Model Reaches Its Limit", "モデルが上限に達したとき"), action: nil, keyEquivalent: ""), ways = NSMenu()
        for (id, name) in [("next", T("改用下一個模型，並告訴我", "Use the Next Model and Tell Me", "次のモデルに切り替えて通知する")), ("ask", T("先不送，由 agent 問我", "Hold the Job and Have My Agent Ask Me", "送信を保留し、エージェントから確認を受ける"))] {
            let i = ways.addItem(withTitle: name, action: #selector(flipLimit), keyEquivalent: "")
            i.target = self; i.representedObject = id; i.state = (id == "ask") == (saved("limit") == "ask") ? .on : .off
        }
        limit.submenu = ways
        let tongue = m.addItem(withTitle: T("語言", "Language", "言語"), action: nil, keyEquivalent: ""), sub = NSMenu()
        tongue.image = NSImage(systemSymbolName: "globe", accessibilityDescription: nil)
        for (id, name) in [("auto", T("依照系統設定", "System Default", "システム設定に従う")), ("zh", "繁體中文"), ("en", "English"), ("ja", "日本語")] {
            let i = sub.addItem(withTitle: name, action: #selector(flipLang), keyEquivalent: "")
            i.target = self; i.representedObject = id; i.state = id == (savedLang() ?? "auto") ? .on : .off
        }
        tongue.submenu = sub
        m.addItem(.separator())
        m.addItem(withTitle: "gemcue \(appVersion)", action: nil, keyEquivalent: "")
        m.addItem(withTitle: T("檢查更新…", "Check for Updates…", "アップデートを確認…"), action: #selector(checkUpdate), keyEquivalent: "").target = self
        m.addItem(.separator())
        m.addItem(withTitle: T("結束 gemcue", "Quit gemcue", "gemcue を終了"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        m.addItem(.separator())
        m.addItem(withTitle: T("移除 gemcue…", "Uninstall gemcue…", "gemcue をアンインストール…"), action: #selector(uninstall), keyEquivalent: "").target = self
        return m
    }
    @objc private func uninstall() {
        let name = "Uninstall gemcue.app", dir = FileManager.default.temporaryDirectory.appendingPathComponent("gemcue-uninstall-\(UUID().uuidString)")
        guard let from = Bundle.main.url(forResource: name, withExtension: nil) else { return }
        do {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            try FileManager.default.copyItem(at: from, to: dir.appendingPathComponent(name))
        } catch { NSSound.beep(); return }
        let c = NSWorkspace.OpenConfiguration(); c.activates = true
        NSWorkspace.shared.openApplication(at: dir.appendingPathComponent(name), configuration: c)
    }
    @objc private func checkUpdate() {
        let page = URL(string: "https://github.com/shiyulab-tw/gemcue/releases/latest")!
        var r = URLRequest(url: URL(string: "https://api.github.com/repos/shiyulab-tw/gemcue/releases/latest")!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 10)
        r.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        URLSession.shared.dataTask(with: r) { data, _, _ in
            let tag = (data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any])?["tag_name"] as? String
            DispatchQueue.main.async { if self.tell(tag.map { $0.hasPrefix("v") ? String($0.dropFirst()) : $0 }) { NSWorkspace.shared.open(page) } }
        }.resume()
    }
    private func tell(_ latest: String?) -> Bool {
        let a = updateAlert(latest)
        NSApp.activate(ignoringOtherApps: true)
        return a.runModal() == .alertFirstButtonReturn && a.buttons.count > 1
    }
    private func updateAlert(_ latest: String?) -> NSAlert {
        let a = NSAlert(), newer = latest.map { $0.compare(appVersion, options: .numeric) == .orderedDescending }
        if newer == false {
            a.messageText = T("已經是最新版本", "gemcue is up to date", "最新バージョンです")
            a.informativeText = T("目前是 \(appVersion)。", "You have version \(appVersion).", "現在のバージョンは \(appVersion) です。")
            a.addButton(withTitle: T("好", "OK", "OK"))
            return a
        }
        a.messageText = newer == true ? T("有新版本 \(latest!)", "Version \(latest!) is available", "新しいバージョン \(latest!) があります") : T("無法檢查更新", "Could not check for updates", "最新バージョンを確認できませんでした")
        a.informativeText = newer == true ? T("目前是 \(appVersion)。\n下載安裝檔並打開就會更新。", "You have version \(appVersion). Download the installer and open it to update.", "現在のバージョンは \(appVersion) です。\nインストーラをダウンロードして開くと更新されます。")
                                          : T("請確認網路連線，或到下載頁查看。", "Check your internet connection or visit the download page.", "インターネット接続を確認するか、ダウンロードページをご覧ください。")
        a.addButton(withTitle: T("前往下載頁", "Open Download Page", "ダウンロードページを開く"))
        a.addButton(withTitle: T("稍後", "Later", "後で"))
        return a
    }
    @objc private func flipLimit(_ i: NSMenuItem) {
        guard let id = i.representedObject as? String else { return }
        gemcue(["config", "--limit", id, "--json"], on: serial) { _ in }
    }
    @objc private func flipLang(_ i: NSMenuItem) {
        guard let id = i.representedObject as? String else { return }
        gemcue(["config", "--lang", id, "--json"], on: serial) { [weak self] _ in lang = pickLang(); self?.draw(); self?.refresh() }
    }
    @objc private func flipLogin() { handle("login"); if note != nil { reveal() } }

    @objc func toggle() {
        guard let b = item.button else { return }
        if let e = NSApp.currentEvent, e.type == .rightMouseUp || e.modifierFlags.contains(.control) { options(b); return }
        if pop.isShown { pop.performClose(nil); return }
        note = nil; draw(); refresh(); show()
        pop.contentViewController?.view.window?.makeKey()
    }

    func flip(_ id: String) {
        turn += 1; let mine = turn, was = now
        switching = true; slow = false; note = nil
        now.paused_since = id == "pause" ? Date().timeIntervalSince1970 : nil
        now.state = id == "pause" ? "paused" : !(now.accessibility && now.gemini_running) ? "attention" : now.running.isEmpty && now.queued.isEmpty ? "idle" : "working"
        draw()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
            if let self, self.switching, mine == self.turn { self.slow = true; self.draw() }
        }
        gemcue([id, "--json"], on: serial) { [weak self] d in
            guard let self, mine == self.turn else { return }
            self.switching = false; self.slow = false
            let done = ((try? JSONSerialization.jsonObject(with: d)) as? [String: Any])?["paused"] as? Bool == (id == "pause")
            if !done { self.now = was; self.note = T("沒有切換成功，請再試一次。", "Could not switch. Please try again.", "切り替えられませんでした。もう一度お試しください。") }
            self.draw()
            self.refresh()
        }
    }

    func handle(_ id: String) {
        switch id {
        case "pause", "resume": flip(id)
        case "wait": break
        case "setup", "retry":
            let step = failed?.step ?? self.step
            guiding = true; failed = nil; last = step
            if step == 1 { pop.performClose(nil); grant() } else if step == 3 { setUpChats() } else if step == 4 { useDefaults() } else { draw() }
        case "defaults": useDefaults()
        case "settings":
            pop.performClose(nil); grant()
        case "page": NSWorkspace.shared.open(settingsPage); pop.performClose(nil)
        case "download": guiding = true; last = step; NSWorkspace.shared.open(geminiPage); pop.performClose(nil)
        case "gemini":
            guiding = true; last = step
            if let u = NSWorkspace.shared.urlForApplication(withBundleIdentifier: gemini) { NSWorkspace.shared.openApplication(at: u, configuration: .init()) }
            pop.performClose(nil)
        case "login":
            let me = SMAppService.mainApp; note = nil
            do { if me.status == .enabled { try me.unregister() } else { try me.register() } } catch { note = T("沒有設定成功，請到系統設定的「登入項目」開啟。", "Could not change this setting. Turn it on under Login Items in System Settings.", "設定できませんでした。システム設定の「ログイン項目」で設定してください。") }
            if me.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
            draw()
        default: NSApp.terminate(nil)
        }
    }

    func shoot() {
        let dir = URL(fileURLWithPath: CommandLine.arguments.last!)
        let t = Date().timeIntervalSince1970
        let cases: [(String, Status)] = [
            ("idle", Status(last: Last(project: "my-app", at: t - 780))),
            ("working", Status(state: "working", running: [Item(project: "my-app", since: t - 130), Item(project: "website", since: t - 20)], queued: [Item(project: "docs", since: t - 5)])),
            ("paused", Status(state: "paused", last: Last(project: "my-app", at: t - 780), paused_since: t - 200)),
            ("attention", Status(state: "attention", gemini_running: false, not_sent: Missed(project: "my-app", at: t - 70, reason: "gemini_not_running"))),
            ("textonly", Status(ready: true, default_set: true, text_only: true))]
        let new = Status(state: "attention", accessibility: false, ready: false), noGemini = Status(state: "attention", gemini_running: false, ready: false, gemini_installed: false)
        let closed = Status(state: "attention", gemini_running: false, ready: false, gemini_installed: true), chats = Status(ready: false), last = Status(ready: true, default_set: false)
        var setups: [(String, Status, Setup?, String?)] = [
            ("step1", new, Setup(step: 1), nil), ("step1-running", new, Setup(step: 1, busy: true, started: true), nil), ("step1-again", new, Setup(step: 1, started: true), nil),
            ("step2-install", noGemini, Setup(step: 2), nil), ("step2-open", closed, Setup(step: 2), nil),
            ("step3", chats, Setup(step: 3), nil), ("step3-preparing", chats, Setup(step: 3, busy: true), nil),
            ("step3-running", chats, Setup(step: 3, busy: true, progress: T("請點一下 Gemini 的視窗，接下來約 30 秒由工具操作。最多等 300 秒", "Click the Gemini window; the tool will then work for about 30 seconds. Waiting up to 300 seconds", "Gemini のウインドウをクリックしてください。その後の約 30 秒はツールが操作します。最長 300 秒待ちます")), nil),
            ("step3-notice", chats, Setup(step: 3, busy: true, progress: T("Gemini 上有 Google 的說明，請看過後決定是否繼續", "Read Google's notice in Gemini and decide whether to continue", "Gemini で Google の説明を読み、続けるかどうかを決めてください")), nil),
            ("step3-long", chats, Setup(step: 3, busy: true, progress: String(repeating: T("很長的進度訊息，", "a very long progress message, ", "とても長い進行状況のメッセージ、"), count: 20)), nil),
            ("step3-failed", chats, Setup(step: 3, error: firstSentence(T("找不到「新對話」按鈕。側欄收起來的話請展開", "Cannot find the New chat button. Expand the sidebar if it is collapsed", "「新しいチャット」ボタンが見つかりません。サイドバーを閉じている場合は開いてください"))), nil),
            ("step4", last, Setup(step: 4), nil), ("step4-running", last, Setup(step: 4, busy: true), nil),
            ("done-linked", Status(ready: true, default_set: true), nil, doneNote(Status(), true, nil)),
            ("done-two", Status(ready: true, default_set: true), nil, doneNote(Status(), true, T("這台電腦還有 uv 版的 gemcue，終端機會優先使用 uv 版。若只想保留安裝檔版，請執行 uv tool uninstall gemcue。", "This Mac also has the uv version of gemcue, which takes precedence in Terminal. To keep only the installer version, run: uv tool uninstall gemcue",
                                                                                                "この Mac には uv 版の gemcue もあり、ターミナルでは uv 版が優先されます。インストーラ版だけを残す場合は、uv tool uninstall gemcue を実行してください。"))),
            ("done", Status(ready: true, default_set: true), nil, T("設定完成。請你的 agent 執行「gemcue guide」，就能開始用。", "All set. Ask your agent to run \"gemcue guide\" to get started.", "設定が完了しました。エージェントに\n「gemcue guide」を実行してもらうと使えます。")),
            ("done-textonly", Status(ready: true, default_set: true, text_only: true), nil, T("只能送純文字。請你的 agent 執行「gemcue guide」，就能開始用。", "Plain text only. Ask your agent to run \"gemcue guide\" to get started.", "送れるのはテキストだけです。エージェントに\n「gemcue guide」を実行してもらうと使えます。"))]
        setups += cases.map { ($0.0, $0.1, nil, nil) }
        for (n, s, g, note) in setups {
            card.show(s, note: note, setup: g)
            let v = card.view; v.frame = NSRect(origin: .zero, size: card.inner); v.appearance = NSAppearance(named: .aqua); v.layoutSubtreeIfNeeded()
            save(v, dir.appendingPathComponent("card-\(n).png"))
            for (mode, bg) in [("light", NSColor(white: 0.93, alpha: 1)), ("dark", NSColor(white: 0.13, alpha: 1))] {
                let g = glyph(s.unset ? "attention" : s.state), size = NSSize(width: 44, height: 24)
                let out = NSImage(size: size, flipped: false) { r in
                    bg.setFill(); r.fill()
                    g.draw(in: NSRect(x: (44 - g.size.width) / 2, y: 3, width: g.size.width, height: g.size.height)); return true
                }
                let iv = NSImageView(image: out); iv.frame = NSRect(origin: .zero, size: size); save(iv, dir.appendingPathComponent("icon-\(n)-\(mode).png"))
            }
        }
        NSApp.terminate(nil)
    }

    func save(_ v: NSView, _ u: URL) {
        let k: CGFloat = 3, r = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(v.bounds.width * k), pixelsHigh: Int(v.bounds.height * k), bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        r.size = v.bounds.size
        v.cacheDisplay(in: v.bounds, to: r)
        try? r.representation(using: .png, properties: [:])?.write(to: u)
    }
}

if CommandLine.arguments.contains("--forget-login") { try? SMAppService.mainApp.unregister(); exit(0) }

let app = NSApplication.shared, menu = Menu()
app.setActivationPolicy(.accessory)
app.delegate = menu
app.run()
