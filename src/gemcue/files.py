import ctypes
import fnmatch
import hashlib
import os
import re
import shutil
import stat
from pathlib import Path

from .errors import DeskError, UsageError, T

DONE = "GEMCUE_DONE.md"
CHAT = "chat"
ROOT = Path.home() / "Gemcue"


def staged(p: Path) -> bool:
    return p.is_relative_to(ROOT.resolve())
SKIP = (".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".DS_Store", DONE)
SECRETS = (".env", ".env.*", ".envrc", "*.pem", "*.key", "*.p8", "*.p12", "*.pfx", "*.ppk", "*.keystore", "*.jks",
           "*.kdbx", "*.mobileprovision", "id_rsa*", "id_dsa*", "id_ed25519*", "id_ecdsa*", ".netrc", ".npmrc", ".pypirc",
           ".pgpass", ".htpasswd", ".git-credentials", "credentials", "credentials.json", "service-account*.json",
           "secrets.*", "*.tfstate", "*.tfstate.*", "*.tfvars", ".dev.vars", "*.ovpn", "kubeconfig", "*-adminsdk-*.json", "local.settings.json",
           ".aws", ".ssh", ".gnupg", ".kube", ".docker")
SECRETS_OK = (".env.example", ".env.sample", ".env.template")
AGENT_FILES = ("claude.md", "claude.local.md", "agents.md", "agents.override.md", "gemini.md", "skill.md")

_libc = ctypes.CDLL(None, use_errno=True) if os.name == "posix" else None


def _copy(src: Path, dst: Path, follow=True):
    tmp = dst.with_name(f".{dst.name}.gd-{os.getpid()}")
    tmp.unlink(missing_ok=True)
    try:
        if getattr(_libc, "clonefile", None) is None or _libc.clonefile(os.fsencode(src), os.fsencode(tmp), 0 if follow else 1) != 0:
            tmp.unlink(missing_ok=True)
            shutil.copy2(src, tmp, follow_symlinks=follow)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def _match(name, pats):
    return any(fnmatch.fnmatchcase(name.lower(), p.lower()) for p in pats)


def secret(name):
    return _match(name, SECRETS) and name.lower() not in SECRETS_OK


def risky(rel):
    parts = Path(rel).parts
    return any(p.startswith(".") for p in parts) or parts[-1].lower() in AGENT_FILES


def prepare(stage: Path):
    if stage.is_symlink():
        raise UsageError(T(f"{stage} 是符號連結，不能當中轉資料夾", f"{stage} is a symbolic link and cannot be used as a staging folder", f"{stage} はシンボリックリンクのため、中継フォルダとして使えません"))
    if stage == ROOT and (stage / ".git").exists():
        raise UsageError(T(f"{stage} 是 git 專案，與 gemcue 存放檔案複本的位置相同。請將專案移至其他位置再試", f"{stage} is a Git repository, in the same location where gemcue keeps its file copies. Move the repository to another location and try again",
                           f"{stage} は Git プロジェクトで、gemcue がファイルのコピーを保存する場所と同じです。プロジェクトを別の場所に移してから、もう一度実行してください"))
    stage.mkdir(mode=0o700, exist_ok=True)
    stage.chmod(0o700)


def clear(folder: Path):
    for p in folder.iterdir():
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()


def stash(stage: Path, dest: Path):
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(mode=0o700, parents=True)
    for p in stage.iterdir():
        p.rename(dest / p.name)


def unstash(src: Path, stage: Path):
    clear(stage)
    for p in src.iterdir():
        p.rename(stage / p.name)
    src.rmdir()


def scan(src: Path, extra=(), include_secrets=False):
    send, held = [], []
    for root, dirs, fs in os.walk(src):
        rel, keep = Path(root).relative_to(src), []
        for d in dirs:
            if _match(d, SKIP) or _match(d, extra) or (Path(root) / d).is_symlink():
                continue
            if not include_secrets and secret(d):
                held.append(f"{rel / d}/")
            else:
                keep.append(d)
        dirs[:] = keep
        for f in fs:
            p = Path(root) / f
            if p.is_symlink() or not p.is_file() or _match(f, SKIP) or _match(f, extra):
                continue
            (held if not include_secrets and secret(f) else send).append(str(rel / f))
    return sorted(send), sorted(held)


def copy_in(src: Path, stage: Path, extra=(), include_secrets=False):
    send, held = scan(src, extra, include_secrets)
    was = {rel: sig(src / rel) for rel in send}
    for rel in send:
        (stage / rel).parent.mkdir(parents=True, exist_ok=True)
        _copy(src / rel, stage / rel)
    return held, was


def copy_files(paths, stage: Path):
    if len({p.name.lower() for p in paths}) < len(paths):
        raise UsageError(T("附上的檔案有同名的，請改用 --folder", "Some attached files share a name; use --folder instead", "添付ファイルに同じ名前のものがあります。--folder を使ってください"))
    for p in paths:
        _copy(p, stage / p.name)


def snapshot(folder: Path):
    out = {}
    for root, _, fs in os.walk(folder):
        for f in fs:
            p = Path(root) / f
            if f in (DONE, ".DS_Store") or p.is_symlink():
                continue
            try:
                s = p.stat()
            except OSError:
                continue
            out[str(p.relative_to(folder))] = [s.st_size, s.st_mtime_ns]
    return out


def read_done(stage: Path):
    try:
        fd = os.open(stage / DONE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise DeskError(T(f"完成檔不是一般檔案，沒有讀取：{e.strerror}", f"The done file is not a regular file; not read: {e.strerror}", f"完了ファイルが通常のファイルではないため、読んでいません：{e.strerror}")) from e
    with open(fd, "rb") as f:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_size > 1_000_000:
            raise DeskError(T("完成檔不是一般檔案，或超過 1 MB，沒有讀取", "The done file is not a regular file or is over 1 MB; not read", "完了ファイルが通常のファイルではないか、1 MB を超えているため、読んでいません"))
        return f.read().decode(errors="replace").strip()


def copy_back(stage: Path, dst: Path, before: dict, apply: bool, ours=None, source=None, backup=None):
    now, ours, source = snapshot(stage), dict(ours or {}), source or {}
    base = dst.resolve()
    res = {"created": [], "modified": [], "not_applied": [], "conflicts": [], "blocked": [],
           "deleted_by_gemini": sorted(set(before) - set(now))}
    after = dict(now)
    for rel, mark in sorted(now.items()):
        if before.get(rel) == mark:
            continue
        target = dst / rel
        inside = target.parent.resolve().is_relative_to(base) and not target.is_symlink()
        why = None
        if risky(rel) or (stage / rel).is_symlink():
            why = "blocked"
        elif not inside or target.is_dir():
            why = "conflicts"
        elif target.exists() and sig(target) != ours.get(rel):
            if not target.is_symlink() and target.is_file() and _same(target, stage / rel):
                if apply or rel not in source:
                    res["modified" if rel in source else "created"].append(rel)
                    ours[rel] = sig(target)
                continue
            if sig(target) != source.get(rel):
                why = "conflicts"
            elif not apply:
                why = "not_applied"
        if why:
            res[why].append(rel)
            after[rel] = before.get(rel)
            continue
        old = target.stat().st_mode if target.exists() else None
        res["created" if old is None else "modified"].append(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        if backup and old is not None and not (Path(backup) / rel).exists():
            (Path(backup) / rel).parent.mkdir(parents=True, exist_ok=True)
            Path(backup).chmod(0o700)
            _copy(target, Path(backup) / rel, follow=False)
        _copy(stage / rel, target, follow=False)
        if target.is_symlink():
            target.unlink()
            raise DeskError(T(f"{rel} 在放回途中變成符號連結，已停止", f"{rel} turned into a symbolic link while being copied back; stopped", f"{rel} を書き戻す途中で、シンボリックリンクに変わったため中止しました"))
        target.chmod(stat.S_IMODE(old if old is not None else target.stat().st_mode & ~0o111))
        ours[rel] = sig(target)
    return res, after, ours


def _same(a: Path, b: Path):
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            u, v = x.read(1 << 20), y.read(1 << 20)
            if u != v:
                return False
            if not u:
                return True


def sig(p: Path):
    s = p.stat()
    return [s.st_size, s.st_mtime_ns]
