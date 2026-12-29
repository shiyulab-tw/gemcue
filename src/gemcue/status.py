import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from . import core
from .errors import Paused, T, UsageError


def paused():
    return core._load("paused.json", {}).get("since")


def pause(on=True):
    if on:
        core._save("paused.json", {"since": paused() or time.time()})
    else:
        (core.STATE / "paused.json").unlink(missing_ok=True)


def check():
    if paused():
        raise Paused(T("使用者暫停了 gemcue，這一件沒有送出。不要重試，也不要自己恢復，先問使用者",
                       "The user paused gemcue; this job was not sent. Do not retry or resume it yourself; ask the user first",
                       "ユーザーが gemcue を一時停止しています。このジョブは送信していません。再試行も再開もせず、先にユーザーに確認してください"))


@contextmanager
def ticket(cwd):
    d = core.STATE / "queue"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{os.getpid()}-{time.monotonic_ns()}.json"
    f.write_text(json.dumps({"pid": os.getpid(), "cwd": str(cwd), "since": time.time()}))
    try:
        yield
    finally:
        f.unlink(missing_ok=True)


def note(cwd, e=None):
    if e is None:
        (core.STATE / "not_sent.json").unlink(missing_ok=True)
    elif not isinstance(e, (Paused, UsageError)):
        core._save("not_sent.json", {"cwd": str(cwd), "at": time.time(), "error": str(e), "reason": getattr(e, "reason", None)})


def _queue():
    out = []
    for f in sorted((core.STATE / "queue").glob("*.json")):
        try:
            t = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if core._alive(t["pid"]):
            out.append(t)
        else:
            f.unlink(missing_ok=True)
    return out


def status():
    from . import ax
    name = lambda cwd: Path(core._owner(cwd).split("/.claude/worktrees/")[0]).name
    jobs, since = core.jobs(), paused()
    live = [j for j in jobs if j.get("pending") and j.get("pid") and core._alive(j["pid"])]
    done = max((j for j in jobs if not j.get("pending") and j.get("sent")), key=lambda j: j.get("touched") or 0, default=None)
    waiting, bad = _queue(), core._load("not_sent.json", {})
    access, gemini = ax.trusted(), bool(ax.running())
    state = "paused" if since else "attention" if not (access and gemini) else "working" if live or waiting else "idle"
    text_only = bool(core._load("setup.json", {}).get("text_only"))
    slots = any(not s.get("retired") for s in core.slots().values())
    return {"status": "ok", "state": state, "ready": bool(done) or text_only or slots, "slots": slots, "text_only": text_only, "no_choice": core.no_choice(),
            "default_set": bool(core.config().get("default")), "gemini_installed": bool(ax.app_path()), "paused_since": since, "accessibility": access, "gemini_running": gemini,
            "running": [{"project": name(j["cwd"]), "since": j["sent"]} for j in live],
            "queued": [{"project": name(t["cwd"]), "since": t["since"]} for t in waiting],
            "last": {"project": name(done["cwd"]), "at": done.get("touched")} if done else None,
            "not_sent": {"project": name(bad["cwd"]), "at": bad["at"], "error": bad["error"], "reason": bad["reason"]} if bad else None}
