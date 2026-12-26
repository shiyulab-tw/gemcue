import os
from functools import lru_cache


@lru_cache(maxsize=1)
def zh():
    v = os.environ.get("GEMCUE_LANG")
    if not v:
        try:
            from Foundation import NSLocale
            v = str(NSLocale.preferredLanguages()[0])
        except Exception:
            v = os.environ.get("LANG", "en")
    return v.lower().startswith("zh")


def T(zh_text, en_text):
    return zh_text if zh() else en_text


def sep():
    return "、" if zh() else ", "



class DeskError(RuntimeError):
    code = 1
    job = None
    sent = False


class UsageError(DeskError):
    code = 2


class NothingPending(UsageError):
    reason = "nothing_pending"


class NotReady(DeskError):
    code = 3


class NotRunning(NotReady):
    reason = "gemini_not_running"


class NoSpare(NotReady):
    reason = "no_spare_chat"


class NeedsInput(DeskError):
    code = 4


class Unavailable(DeskError):
    code = 5


class NoChoice(Unavailable):
    pass


class Busy(DeskError):
    code = 6


class Locked(Busy):
    code = 6
    reason = "locked"


class Stuck(Busy):
    pass


class Paused(Stuck):
    reason = "paused"


class NeedWindow(Busy):
    pass


class Incomplete(DeskError):
    code = 7


class Timeout(DeskError):
    code = 124
