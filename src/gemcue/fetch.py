import hashlib
import plistlib
import shutil
import sys
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from . import core
from .ax import app_name, host_app, names, require_running, short_wait
from .errors import Busy, DeskError, T, UsageError

IDLE = 1
CARD = core.CARD
EDIT = ("編輯圖片", "Edit image")
DOWNLOAD = ("下載", "Download")
DELETE = ("刪除", "移除", "垃圾桶", "delete", "remove", "trash", "削除", "ゴミ箱")
WORDS = {"Replace": {"取代", "Replace", "置き換え"}, "Cancel": {"取消", "Cancel", "キャンセル"}}
PANEL_TEXT = Path("/System/Library/Frameworks/AppKit.framework/Resources/SavePanel.loctable")
MORE = "kROBEditorOverflowMenuButtonAXID"
WHERE_POPUP = "where popup"
SETTLE = 2.5
VANISHED = 3
RETRY = (4, 8)
ASK = 120
PANEL_WAIT = 20
WHERE = ("", "Downloads", "Desktop", "Documents")
MAGIC = ((b"\xff\xd8\xff", ".jpeg"), (b"\x89PNG", ".png"), (b"RIFF", ".webp"), (b"GIF8", ".gif"))


class Stop(Exception):
    pass


class Unanswered(Exception):
    pass


def plan(idents, before, new, total=None):
    if total is not None and sum(i.count(CARD) for i in idents) != total:
        return None
    out, at = [], 0
    for k, i in enumerate(idents):
        n = i.count(CARD)
        if at < before < at + n:
            return None
        if before <= at < before + new:
            if at + n > before + new:
                return None
            out.append((k, n, at - before))
        at += n
    return out if sum(n for _, n, _ in out) == new else None


def expected_total(st):
    same = [j for j in core.jobs() if j["id"] != st["id"] and st.get("chat") and j.get("chat") == st["chat"]] + [st]
    best = 0
    for j in same:
        b, a = (j.get("media_before") or {}).get("images"), (j.get("attachments") or {}).get("images")
        if j.get("pending") or not isinstance(b, int) or not isinstance(a, int):
            return None
        best = max(best, b + a)
    return best


def image_kind(path):
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError:
        return None
    for sig, ext in MAGIC:
        if head.startswith(sig) and (ext != ".webp" or head[8:12] == b"WEBP"):
            return ext
    return None


def size_of(path):
    try:
        from Quartz import CGImageSourceCreateWithURL, CGImageSourceCopyPropertiesAtIndex
        from Foundation import NSURL
        src = CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(str(path)), None)
        p = CGImageSourceCopyPropertiesAtIndex(src, 0, None) if src else None
        return [int(p["PixelWidth"]), int(p["PixelHeight"])] if p else None
    except Exception:
        return None


def digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def shown_name(p):
    try:
        from Foundation import NSFileManager
        return str(NSFileManager.defaultManager().displayNameAtPath_(str(p)))
    except Exception:
        return Path(p).name


@lru_cache(maxsize=1)
def folder_names():
    out = {}
    for f in Path("/System/Library/CoreServices/SystemFolderLocalizations").glob("*.lproj/SystemFolderLocalizations.strings"):
        try:
            t = plistlib.loads(f.read_bytes())
        except (OSError, ValueError):
            continue
        for d in WHERE:
            if d and t.get(d):
                out.setdefault(t[d], set()).add(d)
    return {name: d for name, (d, *more) in out.items() if not more}


def folders(home=None):
    home = Path(home or Path.home())
    return {**{name: home / d for name, d in folder_names().items()}, **{shown_name(home / d): home / d for d in WHERE}}


def missing(early, where, stem):
    if early:
        return DeskError(T("還沒按「儲存」，存檔視窗就關了，圖片沒有存。再執行一次同一個指令就會存", "The save panel was closed before Save was clicked, so the image was not saved. Run the same command again",
                       "「保存」を押す前に保存ダイアログが閉じられたため、画像は保存されていません。同じコマンドをもう一度実行してください"))
    return DeskError(T(f"存檔視窗關了，卻在 {where} 找不到 {stem}", f"The save panel closed, but {stem} is not in {where}", f"保存ダイアログは閉じましたが、{where} に {stem} が見つかりません"))


@lru_cache(maxsize=2)
def panel_words(key):
    try:
        table = plistlib.loads(PANEL_TEXT.read_bytes())
        return WORDS[key] | {t[key] for t in table.values() if isinstance(t, dict) and isinstance(t.get(key), str)}
    except (OSError, ValueError):
        return WORDS[key]


def readable(where, name, say, limit):
    from threading import Thread
    got = []

    def look():
        try:
            next(Path(where).iterdir(), None)
        except PermissionError:
            got.append(False)
        except OSError:
            pass
        got.append(True)
    t = Thread(target=look, daemon=True)
    t.start()
    t.join(min(2, limit))
    if t.is_alive():
        say(T(f"macOS 正在詢問能不能取用「{name}」，圖片會先存在那裡，請使用者按「允許」", f"macOS is asking for access to \"{name}\", where the image is saved first. Ask the user to click \"Allow\"",
              f"macOS が「{name}」へのアクセス許可を求めています。画像はいったんそこに保存されます。ユーザーに「許可」をクリックしてもらってください"))
        t.join(max(0, limit - 2))
    return got[0] if got else None


def settled(stem, since, where, timeout=15):
    end, last = time.monotonic() + timeout, {}
    while time.monotonic() < end:
        try:
            hits = [p for p in Path(where).iterdir() if p.name.startswith(stem)]
        except OSError:
            hits = []
        for p in hits:
            try:
                s = p.stat()
            except OSError:
                continue
            if s.st_mtime < since - 2 or not s.st_size:
                continue
            if last.get(p) == s.st_size and image_kind(p):
                return p
            last[p] = s.st_size
        time.sleep(0.5)
    return None


def ready_dest(dest):
    try:
        dest.mkdir(parents=True, exist_ok=True)
        probe = dest / ".gemcue-write-test"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as e:
        raise UsageError(T(f"存不進 {dest}：{e}。用 --dir 換一個資料夾", f"Cannot write to {dest}: {e}. Pick another folder with --dir", f"{dest} に保存できません：{e}。--dir で別のフォルダを指定してください"))


def move(src, dest, stem):
    ext = image_kind(src) or src.suffix
    try:
        dest.mkdir(parents=True, exist_ok=True)
        out, n = dest / f"{stem}{ext}", 2
        while out.exists():
            out, n = dest / f"{stem}-{n}{ext}", n + 1
        shutil.move(str(src), str(out))
        return out
    except OSError:
        return src


class Grab:
    early = False
    pressed = None
    saving = None
    ask = ASK
    seen = None

    def say(self, m):
        pass

    def __init__(self, ui):
        import ApplicationServices as A
        self.ui, self.A = ui, A
        self.pid = require_running()
        self.probe = A.AXUIElementCreateApplication(self.pid)
        A.AXUIElementSetMessagingTimeout(self.probe, 2.0)
        self.bar0 = None
        self.ids = None
        self.mine = False
        self.opening = False

    def popups(self):
        from Quartz import CGWindowListCopyWindowInfo, kCGWindowListOptionOnScreenOnly, kCGNullWindowID
        return [dict(w["kCGWindowBounds"]) for w in CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID) or []
                if w.get("kCGWindowLayer") == 101 and w.get("kCGWindowOwnerPID") == self.pid]

    def frame(self, e):
        A, ui = self.A, self.ui
        p, z = ui.attr(e, "AXPosition"), ui.attr(e, "AXSize")
        if p is None or z is None:
            return (0, 0, 0, 0)
        p = A.AXValueGetValue(p, A.kAXValueCGPointType, None)[1]
        z = A.AXValueGetValue(z, A.kAXValueCGSizeType, None)[1]
        return (p.x, p.y, z.width, z.height)

    def cards(self):
        return self.ui.all(lambda e: core.image_card(self.ui, e))

    def idents(self):
        a = [core.image_card(self.ui, c) for c in self.cards()]
        for _ in range(8):
            time.sleep(1.0)
            b = [core.image_card(self.ui, c) for c in self.cards()]
            if a == b:
                self.ids = b
                return b
            a = b
        raise DeskError(T("對話裡的圖還在載入，沒有取。等一下再跑一次", "Images in the chat are still loading; nothing fetched. Run again shortly", "チャットの画像を読み込み中のため、取得していません。少し待ってからもう一度実行してください"))

    def bar(self):
        ui = self.ui
        areas = ui.all(lambda e: ui.role(e) == "AXScrollArea")
        if not areas:
            return None
        area = max(areas, key=lambda a: self.frame(a)[2])
        return next((b for b in ui.attr(area, "AXChildren") or [] if ui.role(b) == "AXScrollBar"), None)

    def scroll(self, v):
        b = self.bar()
        if b is not None:
            if self.bar0 is None:
                self.bar0 = self.ui.attr(b, "AXValue")
            self.ui.set(b, "AXValue", v)
            time.sleep(0.8)

    def shown(self, k):
        for v in (None, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.0):
            if v is not None:
                self.scroll(v)
            cs = self.cards()
            if self.ids is not None and [core.image_card(self.ui, c) for c in cs] != self.ids:
                raise DeskError(T("捲動後，對話中的圖片與先前記錄的不符，未取回", "After scrolling, the images in the chat do not match those recorded earlier; nothing was fetched", "スクロール後、チャット内の画像が先に記録したものと一致しないため、取得しませんでした"))
            if k < len(cs) and self.frame(cs[k])[3] > 0:
                return cs[k]
        raise DeskError(T("找不到這張圖的卡片，可能捲不進畫面", "Could not bring this image card into view", "この画像のカードを画面に表示できませんでした"))

    def near(self, pred, depth=9):
        ui = self.ui
        q = [(h, 0) for h in ui.attr(ui.main(), "AXChildren") or [] if ui.role(h) in ("AXGroup", "AXToolbar")]
        while q:
            e, d = q.pop(0)
            if pred(e):
                return e
            if d < depth and ui.role(e) != "AXOutline":
                q.extend((c, d + 1) for c in ui.attr(e, "AXChildren") or [])
        return None

    def menu(self):
        A, ui = self.A, self.ui
        for b in self.popups():
            err, e = A.AXUIElementCopyElementAtPosition(self.probe, b["X"] + b["Width"] / 2, b["Y"] + b["Height"] / 2, None)
            for _ in range(10):
                if e is None:
                    break
                if ui.role(e) == "AXMenu":
                    return e, list(ui.attr(e, "AXChildren") or [])
                e = ui.attr(e, "AXParent")
        return None, []

    def panel(self):
        return next((w for w in self.ui.windows() if self.ui.ident(w) == "save-panel"), None)

    def editing(self):
        return self.near(lambda e: self.ui.ident(e) == MORE)

    def direct(self, card):
        want = names("RICH_IMAGE_DOWNLOAD_IMAGE_TOOLTIP")
        acts = self.A.AXUIElementCopyActionNames(card, None)[1] or []
        return next((a for a in acts if str(a).split("\n")[0].removeprefix("Name:") in want), None)

    def straight(self, card, action):
        if self.panel() is not None:
            raise DeskError(T("按「下載」前已經有存檔視窗，沒有動它", "A save panel was already open before pressing Download; left it alone", "「ダウンロード」を押す前に保存ダイアログが開いていたため、操作していません"))
        self.mine, self.pressed = True, time.monotonic()
        self.act(card, action)
        end = time.monotonic() + PANEL_WAIT
        while time.monotonic() < end:
            p = self.panel()
            if p is not None:
                self.pressed = None
                time.sleep(1)
                return self.panel() or p
            time.sleep(0.2)
        raise DeskError(T("按了下載，存檔視窗沒有出現", "Pressed Download but no save panel appeared", "ダウンロードを押しましたが、保存ダイアログが現れませんでした"))

    def act(self, e, name):
        return self.A.AXUIElementPerformAction(e, name)


    def clear(self):
        if self.popups():
            raise DeskError(T("Gemini 已經有選單開著，沒有動它。請使用者在 Gemini 按 Esc 收掉再試", "Gemini already has a menu open; left it alone. Ask the user to press Esc in Gemini, then try again",
                              "Gemini でメニューが開いているため、操作していません。ユーザーに Gemini で Esc を押してもらってから、もう一度実行してください"))
        if self.panel() is not None:
            raise DeskError(T("Gemini 已經有存檔視窗開著，沒有動它。請使用者先處理那個視窗再試", "Gemini already has a save panel open; left it alone. Ask the user to deal with it, then try again",
                              "Gemini で保存ダイアログが開いているため、操作していません。ユーザーに先に閉じてもらってから、もう一度実行してください"))
        if self.editing() is not None:
            raise DeskError(T("Gemini 的圖片編輯畫面開著，沒有動它。請使用者先關掉再試", "Gemini's image editor is open; left it alone. Ask the user to close it, then try again",
                              "Gemini の画像編集画面が開いているため、操作していません。ユーザーに閉じてもらってから、もう一度実行してください"))

    def edit(self, card):
        if self.editing() is not None:
            raise DeskError(T("上一張的編輯畫面還開著，沒有繼續", "The previous image's editor is still open; stopped", "前の画像の編集画面がまだ開いているため、止めました"))
        names = self.A.AXUIElementCopyActionNames(card, None)[1] or []
        a = next((n for n in names if any(x in n for x in EDIT)), None)
        if a is None:
            raise DeskError(T("圖卡上沒有「編輯圖片」，Gemini 可能改了介面", "The image card has no Edit image action; Gemini may have changed", "画像カードに「画像を編集」がありません。Gemini の画面が変わった可能性があります"))
        self.act(card, a)
        self.ui.wait(self.editing, 8, T("編輯畫面", "image editor", "編集画面"))
        time.sleep(SETTLE)
        return self.ui.wait(self.editing, 3, T("編輯畫面", "image editor", "編集画面"))

    def download(self, more):
        ui = self.ui
        for gap in (0,) + RETRY:
            if gap:
                if self.popups():
                    raise DeskError(T("按了「下載」後畫面跟預期不一樣，沒有再試", "The screen changed unexpectedly after pressing Download; did not retry", "「ダウンロード」を押した後の画面が想定と異なるため、再試行していません"))
                end = time.monotonic() + gap
                while time.monotonic() < end:
                    p = self.panel()
                    if p is not None:
                        self.pressed = None
                        return p
                    time.sleep(0.3)
            if self.panel() is not None:
                raise DeskError(T("按「下載」前已經有存檔視窗，沒有動它", "A save panel was already open before pressing Download; left it alone", "「ダウンロード」を押す前から保存ダイアログが開いていたため、操作していません"))
            self.opening = True
            with short_wait(self.A, more):
                self.act(more, "AXPress")
            try:
                m, items = ui.wait(lambda: (lambda r: r if r[0] is not None else None)(self.menu() if self.popups() else (None, [])), 5, T("「更多選項」選單", "More options menu", "「その他のオプション」メニュー"), every=0.01)
            except DeskError:
                self.opening = False
                continue
            labels = [ui.label(i) for i in items]
            self.seen = {"items": labels, "selected": [ui.label(i) for i in ui.attr(m, "AXSelectedChildren") or []]}
            if any(w in x.lower() for x in labels for w in DELETE):
                raise DeskError(T(f"Gemini 的圖片選單出現刪除相關的項目，為避免誤刪，沒有儲存。請使用者在 Gemini 儲存這張圖片，並將這個情況回報給 gemcue：{sep_join(labels)}",
                                  f"Gemini's image menu includes an item related to deleting, so the image was not saved to avoid deleting it by accident. Ask the user to save the image in Gemini and report this problem to gemcue: {sep_join(labels)}",
                                  f"Gemini の画像メニューに削除に関連する項目があります。誤って削除しないよう、保存しませんでした。ユーザーに Gemini でこの画像を保存してもらい、この状況を gemcue に報告してください：{sep_join(labels)}"))
            dl = [i for i, x in zip(items, labels) if x in DOWNLOAD]
            if len(dl) != 1:
                raise DeskError(T(f"選單裡沒有唯一的「下載」：{sep_join(labels)}", f"The menu has no single Download item: {sep_join(labels)}", f"メニューの「ダウンロード」を 1 つに特定できません：{sep_join(labels)}"))
            self.mine, self.pressed = True, time.monotonic()
            err = self.act(dl[0], "AXPress")
            self.opening = False
            end = time.monotonic() + (VANISHED if err and not self.popups() else PANEL_WAIT)
            while time.monotonic() < end:
                p = self.panel()
                if p is not None:
                    self.pressed = None
                    return p
                time.sleep(0.3)
        raise DeskError(T("試了 3 次都沒有出現存檔視窗（選單可能被點掉，或 Gemini 一直沒回應）", "Tried 3 times but no save panel appeared (the menu may have been clicked away, or Gemini did not respond)",
                          "3 回試しましたが、保存ダイアログが現れませんでした（メニューが閉じられたか、Gemini が反応していない可能性があります）"))

    def save(self, card, name, ok=lambda: True, home=None):
        ui = self.ui
        action = self.direct(card)
        more = None if action else self.edit(card)
        if not ok():
            raise Stop()
        p = self.straight(card, action) if action else self.download(more)
        where = ui.find(p, lambda e: ui.ident(e) == WHERE_POPUP, limit=1)
        field = ui.find(p, lambda e: ui.ident(e) == "saveAsNameTextField", limit=1)
        okb = ui.find(p, lambda e: ui.ident(e) == "OKButton", limit=1)
        if not field or not okb or not where:
            raise DeskError(T("存檔視窗跟預期不一樣，沒有存", "The save panel looks different than expected; nothing saved", "保存ダイアログが想定と異なるため、保存していません"))
        here = ui.attr(where[0], "AXValue") or ""
        to = folders(home).get(here)
        if to is None:
            raise DeskError(T(f"存檔視窗停在「{here}」，不是家目錄、下載項目、桌面或文件，沒有存。請使用者在 Gemini 存一次圖、把位置換回下載項目，再跑一次",
                              f"The save panel is set to \"{here}\", not the home, Downloads, Desktop or Documents folder; nothing saved. Ask the user to save one image in Gemini to Downloads, then run again",
                              f"保存ダイアログの場所が「{here}」で、ホーム、ダウンロード、デスクトップ、書類のいずれでもないため、保存していません。ユーザーに Gemini で画像を 1 枚「ダウンロード」に保存してもらってから、もう一度実行してください"))
        ext = Path(ui.attr(field[0], "AXValue") or "").suffix or ".jpeg"
        ui.set(field[0], "AXValue", name + ext)
        folder = here
        can = readable(to, folder, self.say, self.ask)
        if can is None:
            raise Unanswered(T(f"macOS 正在詢問能不能取用「{folder}」，等了 {int(self.ask)} 秒還沒有人回答，圖片還沒存。請使用者按「允許」，再執行一次就會接著存",
                               f"macOS is asking for access to \"{folder}\", but nobody answered within {int(self.ask)} seconds, so the image has not been saved. Ask the user to click \"Allow\", then run the same command again",
                               f"macOS が「{folder}」へのアクセス許可を求めていますが、{int(self.ask)} 秒以内に応答がなかったため、画像はまだ保存していません。ユーザーに「許可」をクリックしてもらってから、同じコマンドをもう一度実行してください"))
        if not can:
            app = app_name(host_app())
            raise DeskError(T(f"macOS 不允許「{app}」讀取「{folder}」，圖片還沒存。請使用者到「系統設定 > 隱私權與安全性 > 檔案與檔案夾」，在「{app}」底下打開「{folder}」，再執行一次",
                              f"macOS does not allow \"{app}\" to read \"{folder}\", so the image has not been saved. Ask the user to turn on \"{folder}\" under \"{app}\" in System Settings > Privacy & Security > Files & Folders, then run the same command again",
                              f"macOS が「{app}」に「{folder}」の読み取りを許可していないため、画像はまだ保存していません。ユーザーに「システム設定」>「プライバシーとセキュリティ」>「ファイルとフォルダ」で「{app}」の「{folder}」をオンにしてもらってから、同じコマンドをもう一度実行してください"))
        self.saving, self.early = (to, name), False
        replacing = lambda p: ui.find(p, lambda e: ui.role(e) == "AXButton" and ui.label(e) in panel_words("Replace"), limit=1)
        pressed, bad = 0, None
        for _ in range(3):
            time.sleep(0.6)
            ui.fresh()
            p = self.panel()
            b = p and not replacing(p) and ui.find(p, lambda e: ui.ident(e) == "OKButton", limit=1)
            if b:
                pressed, bad = pressed + 1, None
                try:
                    ui.press(b[0], T("儲存", "Save", "保存"))
                except DeskError as e:
                    bad = e
            end = time.monotonic() + 3
            while time.monotonic() < end:
                p = self.panel()
                if p is None:
                    self.mine, self.pressed, self.early = False, None, not pressed
                    return to, name
                if replacing(p):
                    if pressed > 1:
                        return to, name
                    raise DeskError(T(f"已經有同名檔案 {name}{ext}，沒有取代", f"A file named {name}{ext} already exists; did not replace it", f"同じ名前のファイル {name}{ext} があるため、置き換えていません"))
                time.sleep(0.3)
        raise bad or DeskError(T("按了儲存，存檔視窗卻沒有關", "Pressed Save but the save panel did not close", "保存を押しましたが、保存ダイアログが閉じませんでした"))

    def tidy(self):
        ui, errs = self.ui, []

        def menu():
            m, _ = self.menu()
            end = time.monotonic() + 2
            while m is None and self.opening and time.monotonic() < end:
                time.sleep(0.2)
                m, _ = self.menu()
            self.opening = False
            if m is not None:
                self.act(m, "AXCancel")
                time.sleep(0.8)

        def panel():
            p = self.panel()
            end = max(time.monotonic() + 3, (self.pressed or 0) + PANEL_WAIT)
            wait = p is None and self.mine and not self.saving
            if wait and self.pressed:
                self.say(T("等 Gemini 的存檔視窗出來再收", "Waiting for Gemini's save panel to appear so it can be closed", "Gemini の保存ダイアログが現れるのを待って閉じます"))
            while wait and p is None and time.monotonic() < end:
                time.sleep(0.2)
                p = self.panel()
            if p is None:
                self.mine, self.pressed = False, None
            if p is not None and self.mine:
                for b in ui.find(p, lambda e: ui.ident(e) == "CancelButton" or ui.role(e) == "AXButton" and ui.label(e) in panel_words("Cancel")):
                    ui.press(b, T("取消", "Cancel", "キャンセル"))
                    time.sleep(0.6)
                    if self.panel() is None:
                        break
                self.mine = self.panel() is not None
                if not self.mine:
                    self.pressed = None

        def editor():
            if self.editing() is None:
                return
            found = []
            self.near(lambda e: found.append(e) if ui.role(e) == "AXButton" and not ui.ident(e) else None)
            for b in found:
                if "AXCancel" not in (self.A.AXUIElementCopyActionNames(b, None)[1] or ()):
                    continue
                self.act(b, "AXCancel")
                end = time.monotonic() + 1.5
                while time.monotonic() < end:
                    if self.editing() is None:
                        return
                    time.sleep(0.2)
            raise DeskError(T("編輯畫面關不掉。請使用者在 Gemini 關掉圖片編輯畫面", "Could not close the image editor. Ask the user to close it in Gemini", "画像編集画面を閉じられません。ユーザーに Gemini で画像編集画面を閉じてもらってください"))

        for fn in (menu, panel, editor):
            try:
                fn()
            except Exception as e:
                errs.append(e)
        if errs:
            raise errs[0]

    def restore(self):
        b = self.bar()
        if b is not None and self.bar0 is not None:
            self.ui.set(b, "AXValue", self.bar0)


def sep_join(xs):
    from .errors import sep
    return sep().join(x or "?" for x in xs)


def wait_idle(queue, log, idle):
    from .ax import screen_locked
    end, said = time.monotonic() + queue, False
    while True:
        if not screen_locked() and idle() >= IDLE:
            return
        if time.monotonic() >= end:
            raise Busy(T(f"等了 {int(queue)} 秒，使用者一直在用電腦，沒有取圖。之後再跑一次 gemcue fetch", f"Waited {int(queue)} seconds but the user kept using the computer; no images fetched. Run gemcue fetch again later",
                         f"{int(queue)} 秒待ちましたが、ユーザーがパソコンを使い続けていたため、画像を取得していません。後でもう一度 gemcue fetch を実行してください"))
        if not said:
            log(T(f"等使用者打字停 {IDLE} 秒再取圖（取圖時鍵盤會被 Gemini 借走約 0.4 秒）", f"Waiting for a {IDLE}-second pause in typing (fetching takes the keyboard for about 0.4 seconds)", f"入力が {IDLE} 秒止まるのを待っています（取得時に、キーボードを約 0.4 秒借ります）"))
            said = True
        time.sleep(0.2)


def away(queue, log):
    from .ax import RESTORE_IDLE, idle_seconds
    end, said = time.monotonic() + queue, False
    while idle_seconds() < RESTORE_IDLE:
        with core.lock(max(1.0, end - time.monotonic())):
            if not core._minimized(core.UI()):
                return
        if time.monotonic() >= end:
            raise Busy(T(f"Gemini 的視窗縮到最小或已隱藏，等了 {int(queue)} 秒使用者一直在用電腦，還沒存圖。之後再跑一次 gemcue fetch", f"Gemini's window is minimized or hidden. Waited {int(queue)} seconds but the user kept using the computer; no images fetched. Run gemcue fetch again later",
                         f"Gemini のウインドウが最小化または非表示です。{int(queue)} 秒待ちましたが、ユーザーがパソコンを使い続けていたため、画像を取得していません。後でもう一度 gemcue fetch を実行してください"))
        if not said:
            log(T(f"Gemini 的視窗縮到最小或已隱藏，等使用者 {RESTORE_IDLE} 秒沒動鍵盤滑鼠再暫時叫出來存圖", f"Gemini's window is minimized or hidden; waiting until the user has been idle for {RESTORE_IDLE} seconds to show it and save the images",
                  f"Gemini のウインドウが最小化または非表示です。操作が {RESTORE_IDLE} 秒止まったら、一時的に表示して画像を保存します"))
            said = True
        time.sleep(1)


@contextmanager
def shown(log):
    from .ax import unminimized
    ui = core.UI()
    with unminimized(ui, log):
        yield ui


def _count_again(st):
    att, before = st.get("attachments"), st.get("media_before")
    if before is None or att is None:
        return before is not None
    return att.get("images") == 0 == before.get("images") and not st.get("recounted") and bool(st.get("chat")) and not any(j["id"] != st["id"] and j.get("chat") == st["chat"] for j in core.jobs())


def _same(a, b):
    return all(a.get(k) == b.get(k) for k in ("pending", "attachments", "media_before", "chat"))


WATCHING = ("使用者正在看 Gemini，先停。直接再跑一次會接著取，存好的不重存", "The user is looking at Gemini; stopping. Run the same command again to continue; saved images are kept",
            "ユーザーが Gemini を見ているため、止めました。同じコマンドをもう一度実行すると続きから取得し、保存済みの画像は飛ばします")
BUDGET = ("到了這次的時間上限（{gap} 秒），先停。直接再跑一次會接著取，存好的不重存", "Reached this call's time limit ({gap} seconds); stopping. Run it again to continue; saved images are kept",
          "今回の時間の上限（{gap} 秒）に達したため、止めました。もう一度実行すると続きから取得し、保存済みの画像は飛ばします")
TYPING = ("使用者一直在打字或用滑鼠，排隊 {gap} 秒都沒有空檔，先停。直接再跑一次會接著取，存好的不重存", "The user kept typing or clicking and there was no pause within the {gap}-second queue; stopping. Run the same command again to continue; saved images are kept",
          "ユーザーの入力やマウス操作が続き、{gap} 秒の順番待ちの間に手が空きませんでした。いったん止めました。もう一度実行すると続きから取得し、保存済みの画像は飛ばします")


def fetch(jid=None, dest=None, queue=600, log=lambda m: None, grab=Grab, idle=None, mouse=None, budget=None):
    stopped = note = None
    if mouse is None:
        from .ax import mouse_busy
        mouse = mouse_busy if idle is None else (lambda: False)
    if idle is None:
        from .ax import typing_seconds as idle
    st = core.find_job(jid)
    jid = st["id"]
    if st["pending"]:
        raise UsageError(T(f"{jid} 還沒取回結果，先用 gemcue wait --job {jid}", f"{jid} has not been collected yet; use gemcue wait --job {jid} first", f"{jid} の結果をまだ受け取っていません。先に gemcue wait --job {jid} を使ってください"))
    if _count_again(st):
        away(queue, log)
        now = core._media_after(st, show=True, log=log)
        if now is not None:
            st.update(attachments={**now, "fetched": {}}, recounted=True)
            core.save_job(st)
    att = st.get("attachments") or {}
    new = att.get("images")
    if new is None and att:
        raise UsageError(T(f"{jid} 沒能數到新增幾張圖，分不出哪幾張是這一件的，沒有取。請使用者到 Gemini 這件的對話裡存", f"Could not count how many images {jid} added, so its images cannot be told apart; nothing fetched. Ask the user to save them from this job's chat in Gemini",
                           f"{jid} で増えた画像の数を数えられず、どれがこのジョブの画像か判別できないため、取得していません。ユーザーに Gemini でこのジョブのチャットから保存してもらってください"))
    got = {k: v for k, v in (att.get("saved") or {}).items() if Path(v["path"]).is_file()}
    if new and new - len(got) - att.get("stuck", 0) > 0:
        dest = Path(dest or Path(st.get("folder") or st["cwd"]) / f"gemcue-{jid}").expanduser().absolute()
        ready_dest(dest)
        deadline = time.monotonic() + queue
        stop_at = None if budget is None else time.monotonic() + budget
        wait_idle(queue, log, idle)
        away(max(1.0, deadline - time.monotonic()), log)
        with core.lock(max(1.0, deadline - time.monotonic())), shown(log) as ui:
            if not _same(core.load_job(jid) or {}, st):
                raise Busy(T(f"{jid} 在等的時候被接續或改動了，沒有取。等它取回後再跑一次", f"{jid} was continued or changed while waiting; nothing fetched. Run again after it is collected", f"待っている間に {jid} が再開または変更されたため、結果を受け取りませんでした。結果を受け取った後にもう一度実行してください"))
            total = expected_total(st)
            if total is None:
                raise DeskError(T("同一個對話後面還有別件，張數不知道，分不出哪幾張是這一件的，沒有取", "A later job uses the same chat and its image count is unknown, so this job's images cannot be told apart; nothing fetched", "同じチャットに後続のジョブがあり、画像の数が分からず、どれがこのジョブの画像か判別できないため、取得していません"))
            core._go(ui, st)
            if ui.active():
                raise Busy(T("使用者正在用 Gemini，沒有動它", "The user is using Gemini; left it alone", "ユーザーが Gemini を使用中のため、操作していません"))
            time.sleep(1.0)
            g = grab(ui)
            g.clear()
            for _ in range(5):
                p = plan(g.idents(), st["media_before"]["images"], new, total)
                if p is not None:
                    break
                time.sleep(1)
            if p is None:
                raise DeskError(T("對話中的圖片數量與紀錄不符（可能已刪除、尚未載入，或之後又增加），未取回", "The number of images in the chat does not match the record (some may have been deleted, not loaded yet, or added later); nothing was fetched",
                                  "チャット内の画像の数が記録と一致しません（削除された、まだ読み込まれていない、または後から増えた可能性があります）。取得しませんでした"))
            att["stuck"] = sum(n - 1 for _, n, _ in p)
            hashes = {digest(v["path"]): k for k, v in got.items()}
            need = [IDLE]

            def calm():
                return idle() >= need[0] and not mouse()

            def user_ok():
                end = deadline
                while not ui.active():
                    if calm():
                        return None
                    if time.monotonic() >= end:
                        return T(*TYPING).format(gap=int(queue))
                    time.sleep(0.1)
                return T(*WATCHING)

            stopped = None
            g.say = log

            def keep(where, stem, at, n, t0, timeout=15):
                f = settled(stem, t0, where, timeout)
                if f is None:
                    g.saving = None
                    raise missing(g.early, where, stem)
                h = digest(f)
                if h in hashes:
                    f.unlink(missing_ok=True)
                    g.saving = None
                    raise DeskError(T("存出來的圖跟這一件已經存的一模一樣，沒有記下，停下來", "The saved image is identical to one already saved for this job; not recorded, stopped", "保存した画像が、このジョブで保存済みのものと同じでした。記録せずに止めました"))
                out = move(f, dest, f"image-{at + 1}")
                hashes[h] = str(at)
                got[str(at)] = {"path": str(out), "size": size_of(out), **({"cards_merged": n} if n > 1 else {})}
                att.update(saved=got, fetched={"images": len(got)})
                st["attachments"] = att
                core.save_job(st)
                g.saving = None
                log(T(f"存好 {out}", f"Saved {out}", f"{out} を保存しました"))
                return out

            err, cur = None, None
            try:
                for k, n, at in p:
                    if str(at) in got:
                        continue
                    if stop_at is not None and time.monotonic() >= stop_at:
                        stopped = T(*BUDGET).format(gap=int(budget))
                        log(stopped)
                        break
                    while True:
                        stopped = user_ok()
                        if stopped:
                            break
                        t0 = time.time()
                        cur = (at, n, t0)
                        if stop_at is not None:
                            g.ask = min(ASK, max(5, stop_at - time.monotonic()))
                        try:
                            where, stem = g.save(g.shown(k), f"gemcue-{jid}-{at + 1:02d}-{time.strftime('%H%M%S')}",
                                                 lambda: calm() and not ui.active())
                            need[0] = IDLE
                            break
                        except Stop:
                            need[0] = min(need[0] * 2, 8)
                            continue
                        except Unanswered as e:
                            stopped = str(e)
                            break
                        finally:
                            g.tidy()
                    if stopped:
                        log(stopped)
                        break
                    keep(where, stem, at, n, t0)
                try:
                    for _ in range(4):
                        fewer = plan(g.idents(), st["media_before"]["images"], new, total) is None
                        if not fewer:
                            break
                        time.sleep(1)
                except Exception as x:
                    fewer = False
                    log(T(f"存完後沒能重數對話裡的圖，請使用者看一下圖還在不在：{x}", f"Could not recount the images in the chat after saving; ask the user to check they are still there: {x}", f"保存後にチャットの画像を数え直せませんでした。画像が残っているか、ユーザーに確認してもらってください：{x}"))
                if fewer:
                    note = T("存完後對話裡的圖跟開始時的張數不一樣，請使用者看一下 Gemini 這件的對話，圖有沒有被刪掉", "After saving, the chat no longer has the same number of images. Ask the user to check this job's chat in Gemini for a deleted image",
                             "保存後、チャットの画像の数が開始時と変わっています。画像が削除されていないか、ユーザーに Gemini でこのジョブのチャットを確認してもらってください")
                    log(note)
            except BaseException as e:
                err = e
                raise
            finally:
                left = g.popups()
                try:
                    g.restore()
                except Exception:
                    pass
                sv = getattr(g, "saving", None)
                if sv and cur:
                    try:
                        out = keep(sv[0], sv[1], *cur, timeout=3)
                        stay = Path(out).parent != dest
                    except BaseException:
                        stay = False
                    try:
                        left_files = [q for q in Path(sv[0]).iterdir() if q.name.startswith(sv[1])]
                    except OSError:
                        left_files = []
                    for q in left_files if not stay else [Path(out)]:
                        print(f"[gemcue] " + T(f"中斷時剛存好的圖沒能搬走，留在 {q}", f"An image saved just before the interruption could not be moved; it is at {q}", f"中断の直前に保存した画像を移動できませんでした。{q} にあります"), file=sys.stderr, flush=True)
                if left:
                    msg = T("取圖後 Gemini 還有選單沒收掉，鍵盤可能被它接走。請使用者在 Gemini 按 Esc", "A Gemini menu is still open after fetching and may hold the keyboard. Ask the user to press Esc in Gemini",
                            "取得後も Gemini のメニューが開いたままで、キーボード入力がそちらに入る可能性があります。ユーザーに Gemini で Esc を押してもらってください")
                    if err is None:
                        raise DeskError(msg)
                    print(f"[gemcue] {msg}", file=sys.stderr, flush=True)
            att.update(saved=got, fetched={"images": len(got)})
            st["attachments"] = att
            if getattr(g, "seen", None):
                st["menu_seen"] = g.seen
            core.save_job(st)
    res = core.read(jid)
    res["saved"] = [v["path"] for _, v in sorted(got.items(), key=lambda x: int(x[0]))]
    if note:
        res["note"] = note
    left = (new or 0) - len(got) - att.get("stuck", 0)
    if left > 0 and stopped:
        res.update(left=left, stopped=stopped)
    return res, res.pop("code", 0)
