import os
import subprocess
from pathlib import Path

DATA = Path.home() / "Library/Application Support/gemcue"


def lock_file(f, wait=True):
    import fcntl
    try:
        fcntl.flock(f, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


_caffeinate = []


def awake(on):
    if not on:
        while _caffeinate:
            p = _caffeinate.pop()
            p.terminate()
            p.wait()
    elif not _caffeinate:
        try:
            _caffeinate.append(subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except OSError:
            pass
