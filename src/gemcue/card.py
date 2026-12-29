import os
from pathlib import Path

from .errors import lang, T
from .words import wrap

SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
ICON = Path(__file__).with_name("icon.png")
W = 400
SETTINGS_APP = "com.apple.systempreferences"
INSTALLER = "com.apple.installer"
GAP = 12


def beside(settings, size, screen):
    (x, y, w, h), (cw, ch), (sx, sy, sw, sh) = settings, size, screen
    left = x + w + GAP
    if left + cw > sx + sw:
        left = max(sx, x - GAP - cw)
    return left, max(sy, min(y + h - ch, sy + sh - ch))


def settings_window():
    from AppKit import NSScreen
    from Quartz import (CGWindowListCopyWindowInfo, kCGNullWindowID, kCGWindowListExcludeDesktopElements,
                        kCGWindowListOptionOnScreenOnly)
    pids = {a.processIdentifier() for a in settings_apps()}
    if not pids:
        return None
    top = NSScreen.screens()[0].frame().size.height
    found = []
    for i in CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, kCGNullWindowID) or []:
        b = i.get("kCGWindowBounds")
        if i.get("kCGWindowOwnerPID") in pids and i.get("kCGWindowLayer") == 0 and b and b["Width"] > 300 and b["Height"] > 200:
            found.append((b["X"], top - b["Y"] - b["Height"], b["Width"], b["Height"]))
    return max(found, key=lambda f: f[2] * f[3], default=None)


class Watch:
    def __init__(self, now):
        self.start = self.last = now
        self.visible, self.raised, self.seen, self.gone, self.missing = 0.0, False, False, None, None

    def tick(self, now, listed, window, front, regular, shown):
        if shown:
            self.visible += now - self.last
        self.last = now
        self.seen = self.seen or bool(window)
        self.missing = None if window else self.missing or now
        self.gone = self.gone or now if self.seen and not listed and not window and front != SETTINGS_APP else None
        reopen = not self.raised and now - self.start < 10 and front == INSTALLER
        self.raised = self.raised or reopen
        show = not (window and regular and front not in (SETTINGS_APP, INSTALLER))
        closed = bool(self.seen and self.missing and now - self.missing > 2)
        quit_ = self.visible > 600 or now - self.start > 1800 or bool(self.gone and now - self.gone >= 3)
        return show, closed, reopen, quit_


def settings_apps():
    from AppKit import NSRunningApplication
    return list(NSRunningApplication.runningApplicationsWithBundleIdentifier_(SETTINGS_APP))


def open_settings():
    from AppKit import NSURL, NSWorkspace
    NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(SETTINGS))


def texts(app_path, name):
    where = str(Path(app_path).parent)
    place = {"/Applications": T("應用程式", "Applications", "アプリケーション"), "/System/Applications": T("應用程式", "Applications", "アプリケーション"),
             "/System/Applications/Utilities": T("應用程式 > 工具程式", "Applications > Utilities", "アプリケーション > ユーティリティ"),
             }.get(where) or where.replace(str(Path.home()), "~", 1)
    ascii_name, name = name.isascii(), name.replace(" ", "\u00a0")
    n = f" {name} " if ascii_name else name
    from .ax import settings_page
    page = settings_page()
    return (T("gemcue 需要你授權", "gemcue needs your permission", "gemcue に許可が必要です"),
            ("" if name == "gemcue" else T(f"gemcue 在{n}裡執行，", f"gemcue runs inside {name}. ", f"gemcue は {name} の中で動いています。"))
            + T(f"「{page}」的清單已經打開。找到{n.rstrip()}，打開右邊的開關。完成後這個視窗會自動關閉。",
                f"The {page} list is open. Find {name} and turn on the switch next to it. This window then closes automatically.",
                f"「{page}」の一覧を開きました。{name} を見つけて、右側のスイッチをオンにしてください。完了すると、この画面は自動で閉じます。"),
            (T("系統另外跳出的視窗可以按「拒絕」關掉，不影響授權。", "macOS also shows its own prompt. You can click Deny to close it and still turn on the switch. ",
               "macOS の確認画面は「拒否」で閉じてもかまいません。スイッチはオンにできます。") if os.environ.get("GEMCUE_SYSTEM_PROMPT") else "") +
            T(f"清單裡沒看到？點下方的「+」，從「{place}」加入「{name}」。",
              f"Not listed? Click + below the list, open \"{place}\" and choose \"{name}\".",
              f"一覧にない場合は、下の「+」をクリックし、「{place}」から「{name}」を追加してください。"))


def face(font, bold=False):
    from AppKit import NSFont, NSFontCascadeListAttribute, NSFontDescriptor
    if lang() != "ja":
        return font
    first = NSFontDescriptor.fontDescriptorWithName_size_("HiraginoSans-W6" if bold else "HiraginoSans-W4", font.pointSize())
    return NSFont.fontWithDescriptor_size_(font.fontDescriptor().fontDescriptorByAddingAttributes_({NSFontCascadeListAttribute: [first]}), font.pointSize()) or font


def put(field, text):
    field.setStringValue_(text)
    if lang() == "ja":
        a = field.attributedStringValue().mutableCopy()
        a.addAttribute_value_range_("NSLanguage", "ja", (0, a.length()))
        field.setAttributedStringValue_(a)


def fit(text, width, font):
    from AppKit import NSFontAttributeName
    from Foundation import NSAttributedString
    try:
        return wrap(text, width - 4, lambda s: NSAttributedString.alloc().initWithString_attributes_(s, {NSFontAttributeName: font}).size().width,
                    "ja" if lang() == "ja" else "zh_TW")
    except Exception:
        return text


def build(app_path, name):
    from AppKit import (NSAppearance, NSAppearanceNameAqua, NSBackingStoreBuffered, NSBezierPath, NSButton, NSColor, NSFont,
                        NSFontAttributeName, NSForegroundColorAttributeName, NSGradient, NSImage, NSImageView, NSMakePoint, NSMakeRect, NSMakeSize, NSPanel, NSRectFillUsingOperation, NSCompositingOperationSourceOver,
                        NSTextField, NSWorkspace, NSFloatingWindowLevel, NSLineBreakByWordWrapping, NSView,
                        NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskNonactivatingPanel)
    from Foundation import NSAttributedString
    import Quartz

    def rgb(h):
        return NSColor.colorWithSRGBRed_green_blue_alpha_(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)), 1)

    title, body, hint = texts(app_path, name)
    body, hint = fit(body, W - 60, face(NSFont.systemFontOfSize_(13))), fit(hint, W - 40, face(NSFont.systemFontOfSize_(12)))
    hint_h, body_h = 4 + 15 * (hint.count("\n") + 1), 4 + 16 * max(1, body.count("\n") + 1)
    H = 146 + hint_h + body_h

    panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(0, 0, W, H),
        NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskNonactivatingPanel,
        NSBackingStoreBuffered, False)
    panel.setTitle_("gemcue")
    panel.setTitlebarAppearsTransparent_(True)
    panel.setLevel_(NSFloatingWindowLevel)
    panel.setHidesOnDeactivate_(False)
    panel.setReleasedWhenClosed_(False)
    panel.setAppearance_(NSAppearance.appearanceNamed_(NSAppearanceNameAqua))
    panel.setBackgroundColor_(rgb("F4F1EA"))
    view = panel.contentView()

    def image(img, x, y, size):
        v = NSImageView.alloc().initWithFrame_(NSMakeRect(x, y, size, size))
        v.setImage_(img)
        view.addSubview_(v)
        return v

    def label(text, x, y, w, h, size, color, bold=False):
        f = NSTextField.labelWithString_(text)
        f.setFrame_(NSMakeRect(x, y, w, h))
        f.setFont_(face(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size), bold))
        f.setTextColor_(rgb(color))
        f.cell().setLineBreakMode_(NSLineBreakByWordWrapping)
        f.cell().setWraps_(True)
        put(f, text)
        view.addSubview_(f)
        return f

    def tube(w, h):
        img = NSImage.alloc().initWithSize_(NSMakeSize(w, h))
        img.lockFocus()
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(0, 0, w, h), 10, 10)
        path.addClip()
        NSGradient.alloc().initWithStartingColor_endingColor_(rgb("16241C"), rgb("060C08")).drawInBezierPath_relativeCenterPosition_(path, NSMakePoint(0, 0.2))
        NSColor.colorWithWhite_alpha_(0, 0.2).setFill()
        for y in range(0, int(h), 3):
            NSRectFillUsingOperation(NSMakeRect(0, y, w, 1), NSCompositingOperationSourceOver)
        img.unlockFocus()
        return img

    logo = image(NSImage.alloc().initWithContentsOfFile_(str(ICON)), 18, H - 52, 40)
    badge = image(NSWorkspace.sharedWorkspace().iconForFile_(app_path), 43, H - 57, 20)
    badge.setHidden_(name == "gemcue")

    head = label(title, 70, H - 43, W - 86, 22, 16, "22302A", True)
    glass = NSImageView.alloc().initWithFrame_(NSMakeRect(16, H - 86 - body_h, W - 32, body_h + 20))
    glass.setImage_(tube(W - 32, body_h + 20))
    view.addSubview_(glass)
    text = label(body, 30, H - 76 - body_h, W - 60, body_h, 13, "D4FFE4")
    more = label(hint, 18, 54, W - 36, hint_h, 12, "5E6458")
    dot = NSView.alloc().initWithFrame_(NSMakeRect(22, 27, 7, 7))
    dot.setWantsLayer_(True)
    dot.layer().setCornerRadius_(3.5)
    dot.layer().setBackgroundColor_(rgb("B9AC92").CGColor())
    view.addSubview_(dot)
    state = label(T("等待授權中…", "Waiting for permission…", "許可を待っています…"), 36, 21, 180, 18, 12, "22302A")

    btn = NSButton.alloc().initWithFrame_(NSMakeRect(W - 176, 15, 156, 30))
    btn.setBordered_(False)
    btn.setWantsLayer_(True)
    btn.layer().setCornerRadius_(8)
    btn.layer().setBackgroundColor_(rgb("E4DAC6").CGColor())
    btn.setAttributedTitle_(NSAttributedString.alloc().initWithString_attributes_(
        T("開啟系統設定", "Open System Settings", "システム設定を開く"),
        {NSFontAttributeName: face(NSFont.systemFontOfSize_weight_(13, 0.3), True), NSForegroundColorAttributeName: rgb("22302A")}))
    btn.setHidden_(True)
    view.addSubview_(btn)

    def done():
        put(head, T("權限已開啟", "Permission granted", "許可されました"))
        put(text, T("gemcue 會繼續下一步，這個視窗 2 秒後關閉。", "gemcue continues with the next step. This window closes in 2 seconds.", "gemcue は次の手順に進みます。この画面は 2 秒後に閉じます。"))
        put(state, T("完成", "Done", "完了"))
        dot.layer().setBackgroundColor_(rgb("22302A").CGColor())
        for v in (more, btn, badge):
            v.setHidden_(True)
        gap, f = hint_h + 6, panel.frame()
        for v in (logo, head, glass, text):
            o = v.frame().origin
            v.setFrameOrigin_((o.x, o.y - gap))
        panel.setFrame_display_(NSMakeRect(f.origin.x, f.origin.y + gap, f.size.width, f.size.height - gap), True)

    return panel, btn, done, state


def main(app_path):
    import time
    import objc
    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory, NSMakePoint, NSScreen, NSTimer, NSWorkspace
    from Foundation import NSObject
    from .ax import trusted, app_name

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    panel, btn, done, state = build(app_path, app_name(app_path))
    born = time.monotonic()
    watch = Watch(born)
    finished = [None]

    class Target(NSObject):
        def reopen_(self, _):
            open_settings()

        def tick_(self, _):
            now = time.monotonic()
            if os.getppid() == 1:
                app.terminate_(None)
            elif finished[0] and now - finished[0] >= 2:
                if os.environ.get("GEMCUE_OPENED_SETTINGS"):
                    for a in settings_apps():
                        a.terminate()
                app.terminate_(None)
            elif finished[0] is None and trusted():
                finished[0] = now
                done()
                panel.orderFrontRegardless()
            elif finished[0] is None:
                follow(now)

        def windowWillClose_(self, _):
            app.terminate_(None)

    def follow(now):
        win = settings_window()
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        show, closed, reopen, quit_ = watch.tick(now, bool(settings_apps()), win, front.bundleIdentifier() if front else None,
                                                 bool(front) and front.activationPolicy() == 0, panel.isVisible())
        if quit_:
            app.terminate_(None)
            return
        put(state, T("系統設定已關閉", "System Settings was closed", "システム設定が閉じられました") if closed else T("等待授權中…", "Waiting for permission…", "許可を待っています…"))
        btn.setHidden_(bool(win) or not (closed or now - born > 5))
        if win:
            cx, cy = win[0] + win[2] / 2, win[1] + win[3] / 2

            def away(s):
                f = s.frame()
                return (max(f.origin.x - cx, 0, cx - f.origin.x - f.size.width)
                        + max(f.origin.y - cy, 0, cy - f.origin.y - f.size.height))
            v = min(NSScreen.screens(), key=away).visibleFrame()
            size = panel.frame().size
            x, y = beside(win, (size.width, size.height), (v.origin.x, v.origin.y, v.size.width, v.size.height))
            at = panel.frame().origin
            if (at.x, at.y) != (x, y):
                panel.setFrameOrigin_(NSMakePoint(x, y))
        if show != bool(panel.isVisible()):
            panel.orderFrontRegardless() if show else panel.orderOut_(None)
        if reopen:
            open_settings()

    target = Target.alloc().init()
    panel.setDelegate_(target)
    btn.setTarget_(target)
    btn.setAction_(objc.selector(target.reopen_, signature=b"v@:@"))
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.2, target, objc.selector(target.tick_, signature=b"v@:@"), None, True)

    f = NSScreen.screens()[0].visibleFrame()
    panel.setFrameTopLeftPoint_(NSMakePoint(f.origin.x + f.size.width - W - 40, f.origin.y + f.size.height - 20))
    panel.orderFrontRegardless()
    app.run()
