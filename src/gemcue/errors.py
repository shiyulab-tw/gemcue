import json
import os
from functools import lru_cache

from . import system

LANGS = ("zh", "en", "ja")
CONFIG = system.DATA / "config.json"


def saved_lang():
    try:
        v = json.loads(CONFIG.read_text()).get("lang")
    except (OSError, ValueError, AttributeError):
        return None
    return v if v in LANGS else None


@lru_cache(maxsize=1)
def lang():
    v = os.environ.get("GEMCUE_LANG") or saved_lang()
    if not v:
        try:
            from Foundation import NSLocale
            v = str(NSLocale.preferredLanguages()[0])
        except Exception:
            v = os.environ.get("LANG", "en")
    return next((x for x in LANGS if v.lower().startswith(x)), "en")


def zh():
    return lang() == "zh"


def T(zh_text, en_text, ja_text=None):
    return {"zh": zh_text, "ja": ja_text or en_text}.get(lang(), en_text)


def sep():
    return ", " if lang() == "en" else "、"



class DeskError(RuntimeError):
    code = 1
    job = None
    sent = False


class ChatUnknown(DeskError):
    reason = "chat_unknown"


class UsageError(DeskError):
    code = 2


class NothingPending(UsageError):
    reason = "nothing_pending"


class NotReady(DeskError):
    code = 3


class Sandboxed(NotReady):
    reason = "sandboxed"


class NotRunning(NotReady):
    reason = "gemini_not_running"


class NoticeOpen(NotReady):
    reason = "notice_open"
    sent = True


class HistoryOff(NotReady):
    reason = "history_off"


class NeedsUser(NotReady):
    reason = "gemini_needs_user"


class NoSpare(NotReady):
    reason = "no_spare_chat"


class NeedsInput(DeskError):
    code = 4


class Unavailable(DeskError):
    code = 5


class UsageLimit(Unavailable):
    reason = "usage_limit"


class Declined(Unavailable):
    pass


class NoChoice(Unavailable):
    pass


class Busy(DeskError):
    code = 6


class Locked(Busy):
    code = 6
    reason = "locked"


class NotResponding(Busy):
    reason = "gemini_not_responding"


class Stuck(Busy):
    pass


class Paused(Stuck):
    reason = "paused"


class NeedWindow(Busy):
    pass


class Incomplete(DeskError):
    code = 7


class Refused(DeskError):
    code = 8


class Timeout(DeskError):
    code = 124


def internal(e):
    tb = e.__traceback__
    while tb and tb.tb_next:
        tb = tb.tb_next
    where = f"{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}" if tb else "?"
    what = f"{type(e).__name__}: {e}, {where}"
    err = DeskError(T(f"gemcue 內部錯誤，請回報給 gemcue：{what}", f"Internal error in gemcue; please report it: {what}", f"gemcue の内部エラーです。報告してください：{what}"))
    err.reason = "internal_error"
    return err
