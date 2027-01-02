import re
import shutil
import time
from base64 import b64decode, b64encode
from contextlib import contextmanager, suppress
from pathlib import Path

from . import core, files
from .ax import BUNDLE, keep_below, lift, mouse_busy, typing_seconds
from .errors import Busy, DeskError, NeedWindow, T, UsageError

CALM = 1
CALM_WAIT = 20
MAX = 10
HERE = 3
FIND = 12
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".gif", ".bmp"}
ATTACH = "UNIFIED_TOOL_PICKER_ATTACH"
OURS = re.compile(r"gemcue[0-9a-f]{6}-\d\d-")
FAILED = ("CHAT_INPUT_UPLOAD_FAILED_TERMINAL", "FILE_ATTACHMENT_CHIP_FAILED_TERMINAL", "CHAT_INPUT_RETRY_UPLOAD", "FILE_ATTACHMENT_CHIP_RETRY", "CHAT_INPUT_ATTACHMENT_ERROR")


def check(paths):
    if odd := [p.name for p in paths if p.suffix.lower() not in IMAGES]:
        raise UsageError(T(f"對話模式只能附圖片（PNG、JPEG、WebP、HEIC、GIF、BMP），不支援 {'、'.join(odd[:5])}，沒有送出。其他檔案請另外送一件，改用任務模式：--mode task", f"Chat mode only accepts images (PNG, JPEG, WebP, HEIC, GIF, BMP) and cannot attach {', '.join(odd[:5])}, so nothing was sent. Send other files as a separate job in Task mode: --mode task",
                           f"チャットモードで添付できるのは画像（PNG、JPEG、WebP、HEIC、GIF、BMP）のみです。{'、'.join(odd[:5])} は添付できないため、送信していません。その他のファイルは別のジョブとして、タスクモード（--mode task）で送信してください"))
    if len(paths) > MAX:
        raise UsageError(T(f"對話模式一次最多附 {MAX} 張圖片，這次有 {len(paths)} 張，沒有送出。請分批送出，或改用任務模式：--mode task", f"Chat mode takes up to {MAX} images at a time (got {len(paths)}), so nothing was sent. Send them in batches, or use Task mode: --mode task",
                           f"チャットモードで一度に添付できる画像は {MAX} 枚までです。今回は {len(paths)} 枚あるため、送信していません。複数回に分けて送るか、タスクモード（--mode task）を使ってください"))


def _dir(jid):
    return files.ROOT / files.CHAT / f"gemcue{jid}"


def _copy(jid, paths):
    d = _dir(jid)
    for x in (files.ROOT, d.parent, d):
        files.prepare(x)
    files.clear(d)
    for i, p in enumerate(paths, 1):
        keep = p.stem.encode()[:150].decode(errors="ignore") + p.suffix
        files._copy(p, d / f"gemcue{jid}-{i:02d}-{keep}")


def _bar(ui):
    e, want = core._textarea(ui), core.names(ATTACH)
    for _ in range(8):
        if e is None or ui.first(lambda x: ui.role(x) == "AXButton" and ui.label(x) in want, e):
            return e
        e = ui.attr(e, "AXParent")


def chips(ui):
    words, root = core.names("ATTACHMENT_PREVIEW_OPEN"), _bar(ui)
    if root is None:
        return None
    out = []
    for e in ui.all(lambda e: ui.role(e) == "AXButton" and ui.label(e) in words or ui.role(e) == "AXStaticText", root):
        h = ui.attr(e, "AXHelp")
        if isinstance(h, str) and h and (ui.role(e) == "AXButton" or h == ui.attr(e, "AXValue")):
            out.append((h, e))
    return out


def drop(ui):
    words, none, stuck = core.names("CHAT_INPUT_REMOVE_ATTACHMENT", "ATTACHMENT_CHIP_REMOVE"), 0, 0

    def act(e):
        return next((a for a in ui.A.AXUIElementCopyActionNames(e, None)[1] or () if a.startswith("Name:") and a[5:].split("\n")[0] in words), None)
    for _ in range(30):
        ui.fresh()
        found = chips(ui)
        mine = [e for n, e in found or () if OURS.match(n)]
        if mine:
            e, a = next(((e, a) for e in mine if (a := act(e))), (None, None))
            if a:
                ui.A.AXUIElementPerformAction(e, a)
            elif (stuck := stuck + 1) > 3:
                break
        none = none + 1 if found is not None and not mine else 0
        if none > 1:
            _mark(False)
            return
        time.sleep(0.5)
    raise DeskError(T("gemcue 附上的圖片無法自動移除，還留在 Gemini 的輸入框。請使用者在 Gemini 移除檔名開頭為 gemcue 的附件", "Images attached by gemcue could not be removed automatically and are still in Gemini's input box. Ask the user to remove the attachments whose names start with gemcue",
                      "gemcue が添付した画像を自動で削除できず、Gemini の入力欄に残っています。ファイル名が gemcue で始まる添付ファイルをユーザーに削除してもらってください"))


def _mark(on):
    if on:
        core._save("attached.json", {"at": time.time()})
    else:
        (core.STATE / "attached.json").unlink(missing_ok=True)


def marked():
    return (core.STATE / "attached.json").exists()


def ready(ui, ours=False):
    _back()
    ui.fresh()
    found = chips(ui)
    if found is None:
        return
    if not ours and (marked() or any(OURS.match(n) for n, _ in found)):
        drop(ui)
        found = chips(ui) or ()
    if any(not OURS.match(n) for n, _ in found):
        raise Busy(T("Gemini 的輸入框裡有使用者還沒送出的附件，沒有動它", "Gemini's input box has an attachment the user has not sent yet; left it alone", "Gemini の入力欄にユーザーの未送信の添付があるため、操作していません"))


NAV = ("NSNavLastRootDirectory", "NSNavLastCurrentDirectory", "NSOSPLastRootDirectory")


@contextmanager
def _at(folder):
    from CoreFoundation import CFPreferencesAppSynchronize, CFPreferencesCopyAppValue, CFPreferencesSetAppValue
    _back()
    old = {k: v for k in NAV if (v := CFPreferencesCopyAppValue(k, BUNDLE)) is not None}
    core._save("picker.json", {k: str(v) if isinstance(v, str) else [b64encode(bytes(v)).decode()] for k, v in old.items()})
    try:
        CFPreferencesSetAppValue(NAV[0], str(folder), BUNDLE)
        CFPreferencesAppSynchronize(BUNDLE)
        yield
    finally:
        _back(always=True)


def _back(always=False):
    f = core.STATE / "picker.json"
    if not f.exists():
        return
    from CoreFoundation import CFPreferencesAppSynchronize, CFPreferencesCopyAppValue, CFPreferencesSetAppValue
    old = core._load("picker.json", {})
    CFPreferencesAppSynchronize(BUNDLE)
    now = [CFPreferencesCopyAppValue(k, BUNDLE) or b"" for k in NAV]
    if always or any(re.search(rb"gemcue[0-9a-f]{6}", v.encode() if isinstance(v, str) else bytes(v)) for v in now):
        for k in NAV:
            v = old.get(k)
            CFPreferencesSetAppValue(k, b64decode(v[0]) if isinstance(v, list) else v, BUNDLE)
        CFPreferencesAppSynchronize(BUNDLE)
    f.unlink(missing_ok=True)


def _panel(ui):
    return next((w for w in ui.windows() if ui.ident(w) == "open-panel"), None)


def _calm(ui):
    end = time.monotonic() + CALM_WAIT
    while typing_seconds() < CALM or mouse_busy():
        if time.monotonic() > end:
            raise Busy(T(f"使用者持續在打字，停下 {CALM} 秒後會附上圖片，還沒送出", f"The user is still typing; will attach the images after a {CALM}-second pause. Not sent yet", f"ユーザーが入力を続けているため、入力が {CALM} 秒止まってから画像を添付します。まだ送信していません"))
        time.sleep(0.2)


def _shut(ui):
    from .fetch import Grab
    g = Grab(ui)
    for _ in range(3):
        if not g.popups():
            return
        m, _items = g.menu()
        if m is not None:
            ui.A.AXUIElementPerformAction(m, "AXCancel")
        time.sleep(0.3)


def _open(ui, ours):
    from .fetch import Grab
    g, want, button = Grab(ui), core.names("UNIFIED_TOOL_PICKER_FILES"), ui.button(core.names(ATTACH))
    if g.popups():
        raise Busy(T("Gemini 已經有選單開著，沒有動它", "Gemini already has a menu open; left it alone", "Gemini でメニューが開いているため、操作していません"))
    if not button:
        raise DeskError(T("找不到 Gemini 輸入框旁的「附加」", "Cannot find Attach next to Gemini's input box", "Gemini の入力欄の横に「添付」が見つかりません"))
    what = T("附加選單", "Attach menu", "添付メニュー")
    for _ in range(3):
        _calm(ui)
        if ui.active():
            raise Busy(T("使用者正在用 Gemini，沒有動它", "The user is using Gemini; left it alone", "ユーザーが Gemini を使用中のため、操作していません"))
        lift(ui)
        ours[:] = [True]
        ui.press(button, what, quick=True)
        try:
            m, items = ui.wait(lambda: (lambda r: r if r[0] is not None and r[1] else None)(g.menu() if g.popups() else (None, [])), 4, what, every=0.01)
        except DeskError as e:
            if type(e) is not DeskError:
                raise
            _shut(ui)
            ours[:] = [None]
            continue
        item = next((i for i in items if ui.label(i) in want), None)
        if item is None:
            ui.A.AXUIElementPerformAction(m, "AXCancel")
            raise DeskError(T("「附加」選單裡沒有「檔案」，這個帳號可能無法附加檔案，沒有送出", "The Attach menu has no Files item; this account may not be able to attach files. Nothing was sent", "「添付」メニューに「ファイル」がありません。このアカウントではファイルを添付できない可能性があります。送信していません"))
        ui.press(item, what, quick=True)
        return ui.wait(lambda: _panel(ui), 8, T("選檔視窗", "file picker", "ファイル選択ウインドウ"), every=0.03)
    raise DeskError(T("「附加」選單打不開", "Cannot open the Attach menu", "「添付」メニューを開けません"))


def _aside(ui, p):
    try:
        import Quartz as Q
        b = max((Q.CGDisplayBounds(d) for d in Q.CGGetActiveDisplayList(16, None, None)[1]), key=lambda b: b.origin.x + b.size.width)
        ui.set(p, "AXPosition", ui.A.AXValueCreate(ui.A.kAXValueCGPointType, Q.CGPointMake(b.origin.x + b.size.width - 60, b.origin.y + b.size.height - 60)))
    except Exception:
        pass


LIST, COLUMNS = "cmdViewAsList:", "cmdViewAsColumns:"
LISTS = ("AXOutline", "AXTable", "AXBrowser", "AXList")


def _lists(ui, p):
    out, todo = [], [p]
    while todo:
        e = todo.pop()
        if ui.role(e) in LISTS:
            out.append(e)
        else:
            todo += ui.attr(e, "AXChildren") or []
    return out


def _view(ui, p, want, done=None):
    b = ui.find(p, lambda e: ui.ident(e) == "View Options", limit=1, skip=lambda e: ui.role(e) in LISTS)
    if not b:
        raise DeskError(T("選檔視窗跟預期不一樣，沒有送出", "The file picker looks different than expected; nothing was sent", "ファイル選択ウインドウが想定と異なるため、送信していません"))
    what = T("檢視方式", "view options", "表示方法")
    ui.press(b[0], what, quick=True)
    try:
        item = ui.wait(lambda: next(iter(ui.find(b[0], lambda e: ui.ident(e) == want, limit=1)), None), 4, what, every=0.03)
        if done is not None:
            done.append(want)
        ui.press(item, what, quick=True)
    except BaseException:
        for m in ui.find(b[0], lambda e: ui.role(e) == "AXMenu", limit=1):
            ui.A.AXUIElementPerformAction(m, "AXCancel")
        raise
    time.sleep(0.5)


def _pick(ui, p, stem, count, log):
    get = lambda pred: next(iter(ui.find(p, pred, limit=1, skip=lambda e: ui.role(e) in LISTS)), None)
    box, ok = get(lambda e: ui.attr(e, "AXSubrole") == "AXSearchField"), get(lambda e: ui.ident(e) == "OKButton")
    if box is None or ok is None:
        raise DeskError(T("選檔視窗跟預期不一樣，沒有送出", "The file picker looks different than expected; nothing was sent", "ファイル選択ウインドウが想定と異なるため、送信していません"))
    columns, done = any(ui.role(e) == "AXBrowser" for e in _lists(ui, p)), []
    if columns:
        _calm(ui)
    try:
        if columns:
            _view(ui, p, LIST, done)
        where, key, items = _search(ui, p, box, stem, count)
        ui.set(where, key, items)
        ui.wait(lambda: len(ui.attr(where, key) or []) == count and ui.attr(ok, "AXEnabled"), 4, T("選取檔案", "file selection", "ファイルの選択"), every=0.1)
    finally:
        if done:
            with suppress(Busy):
                _calm(ui)
            try:
                _view(ui, p, COLUMNS)
            except DeskError:
                log(T("選檔視窗的檢視方式沒有換回直欄。請使用者在任何 App 的選檔視窗改回來", "Could not switch the file picker back to column view. Ask the user to change it back in any app's file picker",
                      "ファイル選択ウインドウをカラム表示に戻せませんでした。いずれかのアプリのファイル選択ウインドウで戻すよう、ユーザーに伝えてください"))
    ui.wait(lambda: ui.attr(ok, "AXEnabled"), 4, T("選取檔案", "file selection", "ファイルの選択"), every=0.1)
    _mark(True)
    ui.press(ok, T("打開", "Open", "開く"))


def _search(ui, p, box, stem, count):
    name, typed = f"{stem}-", []

    def found():
        scope = typed and ui.find(p, lambda e: ui.role(e) == "AXRadioButton" and ui.role(ui.attr(e, "AXParent")) == "AXRadioGroup", limit=1, skip=lambda e: ui.role(e) in LISTS)
        if scope and ui.attr(scope[0], "AXValue") == 0:
            ui.press(scope[0], T("搜尋範圍", "search scope", "検索範囲"))
        for o in _lists(ui, p):
            if ui.ident(o) == "IconView":
                all_ = [g for part in ui.attr(o, "AXChildren") or [] for g in ui.attr(part, "AXChildren") or []]
                mine = [g for g in all_ if (ui.ident(g) or "").startswith(name)] if len(all_) <= count + 60 else []
                if len(mine) == count:
                    return o, "AXSelectedChildren", mine
                continue
            rows = ui.attr(o, "AXRows") or []
            if count <= len(rows) <= count + 60:
                mine = [r for r in rows if any(t.startswith(name) for t in ui.texts(r))]
                if len(mine) == count:
                    return o, "AXSelectedRows", mine
    try:
        return ui.wait(found, HERE, T("要附的圖片", "the images to attach", "添付する画像"), every=0.1)
    except DeskError as e:
        if type(e) is not DeskError:
            raise
    typed.append(True)
    ui.set(box, "AXValue", stem)
    ui.A.AXUIElementPerformAction(box, "AXConfirm")
    try:
        return ui.wait(found, FIND, T("搜尋結果", "search results", "検索結果"), every=0.15)
    except DeskError as e:
        if type(e) is not DeskError:
            raise
        raise DeskError(T("選檔視窗搜尋不到要附的圖片，沒有送出。多半是這台 Mac 的 Spotlight 關閉或還在建立索引。可以改用任務模式：--mode task",
                          "The file picker could not find the images to attach, so nothing was sent. Spotlight on this Mac is probably off or still indexing. You can use Task mode instead: --mode task",
                          "ファイル選択ウインドウで添付する画像が見つからなかったため、送信していません。この Mac の Spotlight がオフか、インデックス作成中である可能性があります。代わりにタスクモード（--mode task）を使えます")) from e


def _uploaded(ui, stem, count, size):
    bad, limit, end, seen = core.names(*FAILED), 60 + size / 300_000, None, 0
    t0 = time.monotonic()
    while True:
        ui.fresh()
        got, bar = [(n, e) for n, e in chips(ui) or () if n.startswith(stem)], _bar(ui)
        if bar is not None:
            around = ui.find(bar, lambda e: True, limit=400)
            if any(ui.label(e) in bad or ui.attr(e, "AXHelp") in bad for e in around):
                raise UsageError(T("Gemini 不接受其中的圖片，沒有送出。請檢查格式與大小", "Gemini did not accept one of the images, so nothing was sent. Check the formats and sizes", "Gemini が受け付けない画像があるため、送信していません。形式とサイズを確認してください"))
            if len(got) == count and not any(ui.role(e) == "AXBusyIndicator" for e in around):
                return [n for n, _ in got]
        if len(got) != seen:
            seen, end = len(got), time.monotonic() + 15
        waited = time.monotonic() - t0
        if len(got) < count and waited > 15 and time.monotonic() > (end or 0):
            if got:
                raise UsageError(T(f"Gemini 只接受 {len(got)} 張，這次有 {count} 張，沒有送出。請分批送出，或改用任務模式：--mode task", f"Gemini accepted only {len(got)} of {count} images, so nothing was sent. Send them in batches, or use Task mode: --mode task",
                                   f"Gemini が {count} 枚のうち {len(got)} 枚しか受け付けなかったため、送信していません。複数回に分けて送るか、タスクモード（--mode task）を使ってください"))
            raise DeskError(T("選好圖片後，輸入框沒有出現附件，沒有送出。請再執行一次", "The images were chosen, but no attachment appeared in the input box, so nothing was sent. Run this again", "画像を選んでも入力欄に添付が表示されないため、送信していません。もう一度実行してください"))
        if waited > limit:
            raise DeskError(T(f"圖片上傳 {round(limit)} 秒仍未完成，沒有送出。可能是網路較慢，請稍後再執行一次", f"The images were still uploading after {round(limit)} seconds, so nothing was sent. The network may be slow; run this again later",
                              f"画像のアップロードが {round(limit)} 秒たっても完了しなかったため、送信していません。ネットワークが遅い可能性があります。後でもう一度実行してください"))
        time.sleep(0.3)


def _close(ui):
    for _ in range(4):
        p = _panel(ui)
        if b := p is not None and ui.find(p, lambda e: ui.ident(e) == "CancelButton", limit=1):
            ui.press(b[0], T("取消", "Cancel", "キャンセル"))
            with suppress(DeskError):
                ui.wait(lambda: _panel(ui) is None, 3, T("選檔視窗關閉", "file picker to close", "ファイル選択ウインドウを閉じる"), every=0.1)
            time.sleep(0.5)
            return
        time.sleep(0.5)


def put(ui, jid, paths, log=lambda m: None):
    if core._minimized(ui):
        raise NeedWindow(T("Gemini 視窗縮到最小或已隱藏，要叫出來才能附圖片", "Gemini's window is minimized or hidden; it must be shown to attach images", "Gemini のウインドウが最小化または非表示になっています。画像を添付するには表示する必要があります"))
    if _panel(ui) is not None:
        raise Busy(T("Gemini 的選檔視窗開著，沒有動它", "Gemini's file picker is open; left it alone", "Gemini のファイル選択ウインドウが開いているため、操作していません"))
    log(T(f"正在以對話模式附上 {len(paths)} 張圖片。Gemini 視窗會浮到最前面約 1 秒，選檔視窗會出現幾秒，期間會短暫佔用鍵盤", f"Attaching images in Chat mode ({len(paths)}). Gemini's window comes to the top for about a second, the file picker appears for a few seconds, and gemcue briefly borrows the keyboard",
          f"チャットモードで画像を {len(paths)} 枚添付しています。Gemini のウインドウが約 1 秒だけ最前面に出て、ファイル選択ウインドウが数秒表示されます。その間、キーボードを一瞬借ります"))
    stem, size = f"gemcue{jid}", sum(p.stat().st_size for p in paths)
    names = [p.name for p in paths]
    names = [f"{p.parent.name}/{p.name}" if names.count(p.name) > 1 else p.name for p in paths]
    _copy(jid, paths)
    ours = [False]
    try:
        with _at(_dir(jid)), keep_below(ui.A) as back:
            try:
                p = _open(ui, ours)
                _aside(ui, p)
                back()
                _pick(ui, p, stem, len(paths), log)
                ui.wait(lambda: _panel(ui) is None, 5, T("選檔視窗關閉", "file picker to close", "ファイル選択ウインドウを閉じる"))
            except BaseException:
                mine = ours[0]
                if mine is None:
                    with suppress(DeskError):
                        mine = not ui.active()
                if mine:
                    with suppress(DeskError):
                        _shut(ui)
                    with suppress(DeskError):
                        _close(ui)
                raise
        got = _uploaded(ui, stem, len(paths), size)
        return [names[int(n[len(stem) + 1:len(stem) + 3]) - 1] for n in got]
    except BaseException:
        if marked():
            with suppress(DeskError):
                drop(ui)
        raise
    finally:
        shutil.rmtree(_dir(jid), ignore_errors=True)


def sent(ui):
    with suppress(DeskError):
        ui.fresh()
        found = chips(ui)
        if found is not None and not any(OURS.match(n) for n, _ in found):
            _mark(False)


def listed(prompt, order):
    if len(order) < 2:
        return prompt
    return f"{prompt}\n\n---\nAttached files, in order: " + "; ".join(f"{i}. {n}" for i, n in enumerate(order, 1))
