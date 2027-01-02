import os
import plistlib
import re
import subprocess
import time
from contextlib import contextmanager, nullcontext, suppress
from functools import lru_cache
from pathlib import Path

from .errors import DeskError, Locked, NotReady, NotResponding, NotRunning, T

BUNDLE = "com.google.GeminiMacOS"
CHAT_FILES = True
TESTED = ("1.159",)


def app_path():
    from AppKit import NSWorkspace
    u = NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(BUNDLE)
    return Path(u.path()) if u else None


def version(app=None):
    app = app or app_path()
    try:
        return plistlib.loads((app / "Contents/Info.plist").read_bytes()).get("CFBundleShortVersionString") if app else None
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=None)
def _tables():
    from CoreFoundation import CFPreferencesCopyAppValue
    from Foundation import NSBundle
    app = app_path()
    if not app:
        raise NotReady(T("找不到 Gemini.app，請先安裝 Gemini 桌面版並登入", "Gemini.app not found. Install Gemini Desktop and sign in first", "Gemini.app が見つかりません。先に Gemini デスクトップアプリをインストールしてログインしてください"))
    prefs = CFPreferencesCopyAppValue("AppleLanguages", BUNDLE) or ["en"]
    locs = NSBundle.bundleWithPath_(str(app)).localizations()
    lang = list(NSBundle.preferredLocalizationsFromArray_forPreferences_(locs, prefs))[:1]
    out = []
    for code in lang + ["en"]:
        f = app / "Contents/Resources" / f"{code}.lproj/App.strings"
        if f.exists():
            out.append(plistlib.loads(f.read_bytes()))
    return out


def names(*keys):
    return {t[k] for t in _tables() for k in keys if isinstance(t.get(k), str)}


def plain(text):
    return " ".join(re.sub("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", text).split())


def second(text, first, *keys):
    text = plain(text)
    for f in names(*keys):
        head, found, tail = plain(f).partition("%2$@")
        head, tail = (x.replace("%1$@", plain(first)) for x in (head, tail))
        if found and head + tail and len(text) > len(head + tail) and text.startswith(head) and text.endswith(tail):
            return text[len(head):len(text) - len(tail)]
    return None


def _responsible_path():
    import ctypes
    try:
        lib = ctypes.CDLL(None)
        who = lib.responsibility_get_pid_responsible_for_pid
    except (OSError, AttributeError):
        return None
    who.argtypes, who.restype = [ctypes.c_int], ctypes.c_int
    pid = who(os.getpid())
    if pid <= 0:
        return None
    buf = ctypes.create_string_buffer(4096)
    n = lib.proc_pidpath(pid, buf, 4096)
    return buf.value.decode() if n > 0 else None


def _team(app):
    try:
        r = subprocess.run(["/usr/bin/codesign", "-dv", "--verbose=2", app], capture_output=True, text=True, timeout=10).stderr
    except (OSError, subprocess.SubprocessError):
        return None
    t = next((x.partition("=")[2].strip() for x in r.splitlines() if x.startswith("TeamIdentifier=")), "")
    return None if t in ("", "not set") else t


def _listed(app):
    if app.startswith(("/Applications/", "/System/")):
        return app
    from AppKit import NSBundle, NSWorkspace
    b = NSBundle.bundleWithPath_(app)
    urls = NSWorkspace.sharedWorkspace().URLsForApplicationsWithBundleIdentifier_(b.bundleIdentifier()) if b and b.bundleIdentifier() else ()
    twin = next((str(u.path()) for u in urls or () if str(u.path()).startswith("/Applications/")), None)
    return twin if twin and (team := _team(app)) and team == _team(twin) else app


def host_app():
    import sys
    p = _responsible_path()
    if p:
        return _listed(p.rpartition(".app/Contents/")[0] + ".app") if ".app/Contents/" in p else p
    pid, found = os.getpid(), None
    while pid > 1:
        r = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        if not r:
            break
        ppid, _, comm = r.partition(" ")
        if ".app/Contents/" in comm:
            found = comm.split(".app/Contents/")[0].strip() + ".app"
        pid = int(ppid)
    return found or os.path.realpath(sys.executable)


def app_name(app_path):
    import plistlib
    from pathlib import Path
    if app_path.startswith("/System/"):
        from Foundation import NSBundle, NSLocale
        try:
            t = plistlib.loads((Path(app_path) / "Contents/Resources/InfoPlist.loctable").read_bytes())
            t = {k: v for k, v in t.items() if isinstance(v, dict) and v.get("CFBundleDisplayName")}
            return t[NSBundle.preferredLocalizationsFromArray_forPreferences_(list(t), NSLocale.preferredLanguages())[0]]["CFBundleDisplayName"]
        except (OSError, ValueError, LookupError):
            return Path(app_path).stem
    try:
        info = plistlib.loads((Path(app_path) / "Contents/Info.plist").read_bytes())
        return info.get("CFBundleDisplayName") or info.get("CFBundleName") or Path(app_path).stem
    except (OSError, ValueError):
        return Path(app_path).stem


def trusted():
    from ApplicationServices import AXIsProcessTrusted
    return bool(AXIsProcessTrusted())


def ask_trust():
    from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}))


def prompts():
    from AppKit import NSRunningApplication
    from Quartz import CGWindowListCopyWindowInfo, kCGNullWindowID, kCGWindowListOptionAll
    apps = {a.processIdentifier(): a for a in NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.apple.accessibility.universalAccessAuthWarn")}
    return {w["kCGWindowNumber"]: apps[w["kCGWindowOwnerPID"]] for w in CGWindowListCopyWindowInfo(kCGWindowListOptionAll, kCGNullWindowID) or ()
            if w["kCGWindowOwnerPID"] in apps} if apps else {}


def close_prompt():
    for app in set(prompts().values()):
        app.forceTerminate()


def idle_seconds():
    from Quartz import CGEventSourceSecondsSinceLastEventType, kCGEventSourceStateCombinedSessionState, kCGAnyInputEventType
    return CGEventSourceSecondsSinceLastEventType(kCGEventSourceStateCombinedSessionState, kCGAnyInputEventType)


def typing_seconds():
    from Quartz import CGEventSourceSecondsSinceLastEventType, kCGEventSourceStateCombinedSessionState, kCGEventKeyDown, kCGEventFlagsChanged
    return min(CGEventSourceSecondsSinceLastEventType(kCGEventSourceStateCombinedSessionState, t) for t in (kCGEventKeyDown, kCGEventFlagsChanged))


def mouse_busy(recent=0.3):
    from Quartz import (CGEventSourceButtonState, CGEventSourceSecondsSinceLastEventType, kCGEventSourceStateCombinedSessionState as S,
                        kCGEventLeftMouseDown, kCGEventRightMouseDown, kCGEventOtherMouseDown)
    if any(CGEventSourceButtonState(S, b) for b in (0, 1, 2)):
        return True
    return min(CGEventSourceSecondsSinceLastEventType(S, t) for t in (kCGEventLeftMouseDown, kCGEventRightMouseDown, kCGEventOtherMouseDown)) < recent


def screen_locked():
    import Quartz
    d = Quartz.CGSessionCopyCurrentDictionary() or {}
    return bool(d.get("CGSSessionScreenIsLocked")) or not d.get("kCGSSessionOnConsoleKey", True)


def settings_page():
    import plistlib
    from .errors import lang
    try:
        with open("/System/Library/ExtensionKit/Extensions/SecurityPrivacyExtension.appex/Contents/Resources/Localizable.loctable", "rb") as f:
            return plistlib.load(f)[{"zh": "zh_TW", "ja": "ja"}.get(lang(), "en")]["ACCESSIBILITY"]
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException):
        return T("輔助使用", "Accessibility", "アクセシビリティ")


def watching():
    out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True).stdout
    return [l.split("(")[1].split(")")[0] for l in out.splitlines()
            if "PreventUserIdleDisplaySleep named" in l and not any(f"({x})" in l for x in ("caffeinate", "powerd", "UniversalControl"))]


def front_bundle():
    from AppKit import NSWorkspace, NSApplicationActivationPolicyRegular
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app and app.activationPolicy() == NSApplicationActivationPolicyRegular:
        return app.bundleIdentifier()
    return None


def _step_back():
    from AppKit import NSRunningApplication
    for app in NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE):
        app.hide()
        for _ in range(20):
            if app.isHidden():
                break
            time.sleep(0.1)
        app.unhide()


def _open_b(bundle, *paths):
    r = subprocess.run(["open", "-b", bundle, *paths], capture_output=True, text=True)
    if r.returncode:
        raise DeskError(T(f"打不開 {bundle} {' '.join(paths)}：{r.stderr.strip()[:200]}", f"Could not open {bundle} {' '.join(paths)}: {r.stderr.strip()[:200]}",
                          f"{bundle} {' '.join(paths)} を開けません：{r.stderr.strip()[:200]}"))


def running():
    from AppKit import NSRunningApplication
    return NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)


def require_app():
    if not app_path():
        raise NotReady(T("找不到 Gemini.app，請先安裝 Gemini 桌面版並登入", "Gemini.app not found. Install Gemini Desktop and sign in first", "Gemini.app が見つかりません。先に Gemini デスクトップアプリをインストールしてログインしてください"))


def require_running():
    run = running()
    if not run:
        raise NotRunning(T("Gemini 沒有開著。請使用者先打開它，之後可以放到其他視窗後面", "Gemini is not running. Ask the user to open it; it can then sit behind other windows",
                           "Gemini が起動していません。ユーザーに開いてもらってください。開いた後は他のウインドウの後ろにあっても構いません"))
    return run[0].processIdentifier()


BATCH = ("AXRole", "AXIdentifier", "AXTitle", "AXDescription", "AXValue", "AXChildren")


def responding():
    import ApplicationServices as A
    app = A.AXUIElementCreateApplication(require_running())
    A.AXUIElementSetMessagingTimeout(app, 3.0)
    return A.AXUIElementCopyAttributeValue(app, "AXRole", None)[0] != NO_ANSWER


NO_ANSWER = -25204


class UI:
    shot = None

    def __init__(self):
        import ApplicationServices as A
        self.A = A
        require_app()
        if not trusted():
            raise NotReady(T(f"尚未授權 gemcue 操作 Gemini：請在「系統設定 > 隱私權與安全性 > {settings_page()}」"
                           f"加入「{host_app()}」並打開開關，再執行一次", f"gemcue is not allowed to control Gemini yet. In System Settings > Privacy & Security > {settings_page()}, add \"{host_app()}\", turn it on, and try again",
                             f"gemcue に Gemini の操作がまだ許可されていません。「システム設定」>「プライバシーとセキュリティ」>「{settings_page()}」で「{host_app()}」を追加してオンにし、もう一度実行してください"))
        self.app = A.AXUIElementCreateApplication(require_running())

    def active(self):
        self.fresh()
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
        return BUNDLE in subprocess.run(["lsappinfo", "info", "-only", "bundleid", asn], capture_output=True, text=True).stdout

    @contextmanager
    def still(self):
        self.shot = {}
        try:
            yield
        finally:
            self.shot = None

    def fresh(self):
        if self.shot:
            self.shot = {}

    def attr(self, e, name):
        if self.shot is not None and name in BATCH:
            if e not in self.shot and (got := self._ask(e)) is not None:
                self.shot[e] = got
            if e in self.shot:
                return self.shot[e].get(name)
        err, v = self.A.AXUIElementCopyAttributeValue(e, name, None)
        return v if err == 0 else None

    def _ask(self, e):
        from CoreFoundation import CFGetTypeID
        err, vals = self.A.AXUIElementCopyMultipleAttributeValues(e, BATCH, 0, None)
        if err != 0:
            return None
        bad, out = self.A.AXValueGetTypeID(), {}
        for k, v in zip(BATCH, vals):
            if v is None:
                continue
            if CFGetTypeID(v) != bad:
                out[k] = v
            elif "-25204" in str(v):
                return None
        return out

    def role(self, e):
        return self.attr(e, "AXRole")

    def ident(self, e):
        return self.attr(e, "AXIdentifier")

    def label(self, e):
        return self.attr(e, "AXTitle") or self.attr(e, "AXDescription") or ""

    def settable(self, e, name):
        return bool(self.A.AXUIElementIsAttributeSettable(e, name, None)[1])

    def find(self, root, pred, limit=0, skip=None, _depth=0, _out=None):
        if self.shot is None:
            with self.still():
                return self.find(root, pred, limit, skip)
        out = [] if _out is None else _out
        if skip and skip(root):
            return out
        if pred(root):
            out.append(root)
            if limit and len(out) >= limit:
                return out
        if _depth < 50:
            for c in self.attr(root, "AXChildren") or []:
                self.find(c, pred, limit, skip, _depth + 1, out)
                if limit and len(out) >= limit:
                    break
        return out

    def windows(self):
        return self.attr(self.app, "AXWindows") or []

    def main(self):
        if screen_locked():
            raise Locked(T("螢幕鎖定中，解鎖後才能操作 Gemini", "The screen is locked; Gemini can be used again after unlocking", "画面がロックされています。ロックを解除すると Gemini を操作できます"))
        silent = 0
        for _ in range(20):
            for w in self.windows():
                if self.attr(w, "AXRole") == "AXWindow" and re.match(r"\W*Gemini", self.attr(w, "AXTitle") or ""):
                    return w
            silent = silent + 1 if self._silent() else 0
            if silent >= 4:
                raise NotResponding(T("Gemini 開著，但沒有回應。請使用者點一下 Gemini 的視窗；還是一樣的話，結束 Gemini 再打開", "Gemini is open but not responding. Ask the user to click its window; if that does not help, quit Gemini and open it again",
                                      "Gemini は起動していますが、応答していません。ユーザーに Gemini のウインドウをクリックしてもらい、変わらなければ Gemini を終了して開き直してもらってください"))
            time.sleep(0.25)
        if self._on_other_space():
            raise NotReady(T("讀不到 Gemini 的視窗：可能關掉了，或在另一個桌面。請使用者點 Dock 的 Gemini 圖示打開視窗，留在目前這個桌面，"
                           "可以放在其他視窗後面或縮到最小", "Cannot see Gemini's window: it may be closed, or on another desktop (Space). Ask the user to click Gemini in the Dock to open it and keep it on the current desktop; it can stay behind other windows or minimized",
                             "Gemini のウインドウが見えません。閉じられているか、別のデスクトップにある可能性があります。ユーザーに Dock の Gemini をクリックしてウインドウを開き、現在のデスクトップに置いてもらってください。他のウインドウの後ろでも、最小化したままでも構いません"))
        raise NotReady(T("Gemini 沒有開著的視窗。請使用者打開 Gemini 的視窗，之後可以放到其他視窗後面", "Gemini has no open window. Ask the user to open a Gemini window; it can then sit behind other windows",
                         "Gemini のウインドウが開いていません。ユーザーに Gemini のウインドウを開いてもらってください。開いた後は他のウインドウの後ろにあっても構いません"))

    def _silent(self):
        return self.A.AXUIElementCopyAttributeValue(self.app, "AXRole", None)[0] == NO_ANSWER

    def _on_other_space(self):
        try:
            import Quartz as Q
        except ImportError:
            return False
        pid = require_running()
        ws = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionAll | Q.kCGWindowListExcludeDesktopElements, 0) or []
        return any(w.get("kCGWindowOwnerPID") == pid and w.get("kCGWindowLayer") == 0
                   and w.get("kCGWindowBounds", {}).get("Width", 0) > 400 for w in ws)

    def title(self):
        t = self.attr(self.main(), "AXTitle") or ""
        return second(t, "Gemini", "OMNICHAT_WINDOW_TITLE_WITH_SUBTITLE_FORMAT") or re.sub(r"^\W*Gemini\s*[^\w\s]\s*", "", plain(t))

    def _skip(self, root):
        return None if root is not None else (lambda e: self.role(e) == "AXOutline")

    def all(self, pred, root=None):
        return self.find(root or self.main(), pred, skip=self._skip(root))

    def first(self, pred, root=None):
        r = self.find(root or self.main(), pred, limit=1, skip=self._skip(root))
        return r[0] if r else None

    def by_id(self, ident, root=None):
        return self.first(lambda e: self.ident(e) == ident, root)

    def button(self, labels, root=None):
        return self.first(lambda e: self.role(e) == "AXButton" and self.label(e) in labels, root)

    def buttons(self):
        return self.all(lambda e: self.role(e) == "AXButton" and bool(self.label(e)))

    def texts(self, e):
        vs = (self.attr(t, "AXValue") for t in
              self.find(e, lambda x: self.role(x) in ("AXStaticText", "AXTextField")))
        return [v for v in vs if isinstance(v, str) and v]

    def menu_item(self, titles):
        for top in self.attr(self.attr(self.app, "AXMenuBar"), "AXChildren") or []:
            for menu in self.attr(top, "AXChildren") or []:
                for i in self.attr(menu, "AXChildren") or []:
                    if (self.attr(i, "AXTitle") or "") in titles:
                        return i
        return None

    def press(self, e, what, quick=False):
        with (short_wait(self.A, e) if quick else nullcontext()):
            err = self.A.AXUIElementPerformAction(e, "AXPress")
        self.fresh()
        if err not in (0, -25200, -25204, -25205):
            raise DeskError(T(f"按不下去：{what}（AXError {err}）", f"Could not press: {what} (AXError {err})", f"操作できませんでした：{what}（AXError {err}）"))

    def set(self, e, name, value):
        self.fresh()
        return self.A.AXUIElementSetAttributeValue(e, name, value)

    def wait(self, fn, timeout, what, every=0.3):
        t0 = time.time()
        while True:
            self.fresh()
            r = fn()
            if r:
                return r
            if time.time() - t0 > timeout:
                raise DeskError(T(f"等不到：{what}", f"Timed out waiting for: {what}", f"タイムアウトしました：{what}"))
            time.sleep(every)

    def open_folder(self, path):
        if not self.active():
            raise DeskError(T("使用者已經離開 Gemini，沒有把它叫回前面。請再執行一次 init", "The user has left Gemini; did not bring it back to the front. Run init again", "ユーザーが Gemini から離れたため、前面には戻していません。もう一度 init を実行してください"))
        _open_b(BUNDLE, str(path))

    def take_front(self):
        _open_b(BUNDLE)
        self.wait(self.active, 10, T("Gemini 到前面", "Gemini in front", "Gemini の前面表示"))

    def give_back(self, was):
        if not self.active():
            return
        if was and was != BUNDLE:
            try:
                _open_b(was)
                return
            except DeskError:
                pass
        if was != BUNDLE:
            _step_back()


def _above():
    import Quartz as Q
    mine = {a.processIdentifier() for a in running()}
    ws = [(w["kCGWindowNumber"], w["kCGWindowOwnerPID"], tuple(w["kCGWindowBounds"][k] for k in ("X", "Y", "Width", "Height")))
          for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, 0) or []
          if not w.get("kCGWindowLayer") and w.get("kCGWindowAlpha", 1)]
    main = max((w for w in ws if w[1] in mine), key=lambda w: w[2][2] * w[2][3], default=None)
    return [w for w in ws[:ws.index(main)] if w[1] not in mine] if main else []


def _put_back(A, before):
    if not before or not {n for n, _, _ in before} - {n for n, _, _ in _above()}:
        return
    from AppKit import NSWorkspace
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    front = app.processIdentifier() if app else 0
    if front in {a.processIdentifier() for a in running()}:
        return

    def near(w, box):
        p, z = (A.AXUIElementCopyAttributeValue(w, k, None)[1] for k in ("AXPosition", "AXSize"))
        if p is None or z is None:
            return False
        p, z = A.AXValueGetValue(p, A.kAXValueCGPointType, None)[1], A.AXValueGetValue(z, A.kAXValueCGSizeType, None)[1]
        return all(abs(m - n) < 3 for m, n in zip((p.x, p.y, z.width, z.height), box))
    done = []

    def up(wins):
        for _, pid, box in reversed(wins):
            app = A.AXUIElementCreateApplication(pid)
            if limit := getattr(A, "AXUIElementSetMessagingTimeout", None):
                limit(app, 0.5)
            for w in reversed(A.AXUIElementCopyAttributeValue(app, "AXWindows", None)[1] or ()):
                if w not in done and near(w, box):
                    A.AXUIElementPerformAction(w, "AXRaise")
                    done.append(w)
                    break
    first = [w for w in before if w[1] == front]
    up(first)
    for _ in range(10):
        if {n for n, _, _ in first} <= {n for n, _, _ in _above()}:
            break
        time.sleep(0.05)
    up([w for w in before if w[1] != front])


@contextmanager
def keep_below(A):
    try:
        before = _above()
    except Exception:
        before = []

    def back():
        with suppress(Exception):
            _put_back(A, before)
    try:
        yield back
    finally:
        back()


def lift(ui):
    with suppress(Exception):
        if _above():
            ui.A.AXUIElementPerformAction(ui.main(), "AXRaise")
            time.sleep(0.15)


@contextmanager
def short_wait(A, e):
    short = getattr(A, "AXUIElementSetMessagingTimeout", None)
    if short:
        short(e, 0.05)
    try:
        yield
    finally:
        if short:
            short(e, 0)


QUICK_RETRY = 4
RESTORE_IDLE = 20


def hidden(ui):
    return hasattr(ui, "app") and ui.attr(ui.app, "AXHidden") is True


@contextmanager
def unminimized(ui, log=lambda m: None, idle=None):
    from .errors import Busy
    w = ui.main() if hasattr(ui, "main") else None
    mini, hid = w is not None and ui.attr(w, "AXMinimized") is True, w is not None and hidden(ui)
    if not mini and not hid:
        yield
        return
    if (idle or idle_seconds)() < RESTORE_IDLE:
        raise Busy(T(f"Gemini 視窗縮到最小或已隱藏，等使用者 {RESTORE_IDLE} 秒沒動鍵盤滑鼠再暫時叫出來", f"Gemini's window is minimized or hidden; waiting until the user has been idle for {RESTORE_IDLE} seconds to show it briefly",
                     f"Gemini のウインドウは最小化または非表示になっています。キーボードとマウスの操作が {RESTORE_IDLE} 秒止まったら、一時的に表示します"))
    was = front_bundle()
    if hid:
        for app in running():
            app.unhide()
        ui.wait(lambda: not hidden(ui), 3, T("顯示 Gemini", "show Gemini", "Gemini を表示"))
    if mini:
        ui.set(w, "AXMinimized", False)
        ui.wait(lambda: not ui.attr(w, "AXMinimized"), 3, T("還原 Gemini 視窗", "restore Gemini's window", "Gemini のウインドウを元に戻す"))
    if was != BUNDLE:
        ui.give_back(was)
    log(T("Gemini 視窗縮到最小或已隱藏：暫時叫出來，做完放回原樣", "Gemini's window was minimized or hidden: shown briefly, will be put back afterwards", "最小化または非表示だった Gemini のウインドウを一時的に表示しました。終わったら元の状態に戻します"))
    try:
        yield
    finally:
        try:
            for _ in range(8 if mini else 0):
                try:
                    ui.set(w, "AXMinimized", True)
                    time.sleep(0.4)
                    ui.fresh()
                    if ui.attr(w, "AXMinimized") is True:
                        break
                except Exception:
                    time.sleep(0.4)
            else:
                if mini:
                    log(T("Gemini 視窗沒能恢復成最小化，請使用者自行最小化", "Could not minimize the Gemini window again; ask the user to minimize it", "Gemini のウインドウを再び最小化できませんでした。ユーザーに最小化してもらってください"))
            if hid and front_bundle() != BUNDLE:
                for app in running():
                    app.hide()
        except Exception:
            pass


@contextmanager
def borrowed_clipboard():
    from AppKit import NSPasteboard, NSPasteboardItem
    pb, saved = NSPasteboard.generalPasteboard(), []
    for it in pb.pasteboardItems() or []:
        new = NSPasteboardItem.alloc().init()
        for t in it.types():
            d = it.dataForType_(t)
            if d is not None:
                new.setData_forType_(d, t)
        saved.append(new)
    count = [pb.changeCount()]
    first = count[0]
    try:
        yield pb, lambda: count.__setitem__(0, pb.changeCount())
    finally:
        if first != pb.changeCount() == count[0]:
            pb.clearContents()
            if saved:
                pb.writeObjects_(saved)
