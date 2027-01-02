import inspect
import itertools
import re
import subprocess
import os
import errno
import getpass
import io
import tempfile
import time
import contextlib
import threading
import shutil
import fcntl
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ["GEMCUE_LANG"] = "zh-Hant"
from gemcue import ax, cli, core, errors, files
from gemcue.ax import UI
from gemcue.markdown import from_html
from gemcue.errors import Busy, DeskError, NotReady, NotRunning, Stuck, Unavailable, UsageError

MAC_FILES = Path(__file__).resolve().parents[1] / "packaging/macos"
mac_files = unittest.skipUnless(MAC_FILES.is_dir(), "Mac 的安裝檔與介紹頁不在這個倉庫")
_STATE = tempfile.TemporaryDirectory()
core.STATE = Path(_STATE.name)
errors.CONFIG = Path("/nonexistent/config.json")
ax.screen_locked = lambda: False
GONE = core._gone


def time_now():
    return time.time()



LABELS = [{"CONNECTED_FOLDERS_ADD_FOLDER_MESSAGE": "允許後，Gemini 便能處理這個資料夾中的工作，包括將此資料夾的內容分享給第三方。", "CONNECTED_FOLDERS_ALLOW_BUTTON": "允許",
           "CUSTOM_MCP_LOCAL_COMMAND_LABEL": "指令", "INLINE_CONFIRMATION_PYTHON_PACKAGE_DOWNLOAD_TITLE": "要允許 Gemini **下載 Python 套件** 來完成這項任務嗎？",
           "INPUT_CHIP_REMOVE_LABEL": "移除", "InlineConfirmationAllowButton": "允許", "InlineConfirmationAllowOnceButton": "允許一次",
           "InlineConfirmationRunCommandTitle": "執行指令", "MODEL_SELECTOR_CHOOSE_MODEL": "%@，選取模型", "MODEL_SELECTOR_THINKING_LEVEL": "思考程度",
           "OMNICHAT_WINDOW_NEW_CHAT": "新對話", "SIDEBAR_NEW_CHAT_TITLE": "新對話", "CHAT_MESSAGE_IMAGE_GENERATION_BLOCK_GENERATED_IMAGE": "生成的圖像"},
          {"CONNECTED_FOLDERS_ADD_FOLDER_MESSAGE": "By allowing, Gemini will be able to work on tasks with this folder, including sharing the content of this folder with third parties.",
           "CONNECTED_FOLDERS_ALLOW_BUTTON": "Allow", "CUSTOM_MCP_LOCAL_COMMAND_LABEL": "Command",
           "INLINE_CONFIRMATION_PYTHON_PACKAGE_DOWNLOAD_TITLE": "Let Gemini **download Python packages** to complete this task?", "INPUT_CHIP_REMOVE_LABEL": "Remove",
           "InlineConfirmationAllowButton": "Allow", "InlineConfirmationAllowOnceButton": "Allow once", "InlineConfirmationRunCommandTitle": "Run Command",
           "MODEL_SELECTOR_CHOOSE_MODEL": "%@, Choose model", "MODEL_SELECTOR_THINKING_LEVEL": "Thinking level", "OMNICHAT_WINDOW_NEW_CHAT": "New chat",
           "SIDEBAR_NEW_CHAT_TITLE": "New chat", "CHAT_MESSAGE_IMAGE_GENERATION_BLOCK_GENERATED_IMAGE": "Generated image"}]
ax._tables = lambda: LABELS
ax.app_path = lambda: Path("/nonexistent/Gemini.app")


class Files(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        r = Path(self.t.name)
        self.src, self.stage = r / "src", r / "stage"
        self.src.mkdir(), self.stage.mkdir()

    def tearDown(self):
        self.t.cleanup()

    def put(self, root, rel, text="x"):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def test_copy_in_holds_secrets_and_skips_junk(self):
        for f in ("a.txt", "sub/b.txt", ".env", ".env.example", "k/id_rsa", "c.PFX", ".aws/config", ".git/config", "node_modules/x.js", "big.mov"):
            self.put(self.src, f)
        (self.src / "link").symlink_to("/etc")
        (self.src / "flink").symlink_to("/etc/hosts")
        held, _ = files.copy_in(self.src, self.stage, ["*.mov"])
        self.assertEqual(held, [".aws/", ".env", "c.PFX", "k/id_rsa"])
        self.assertEqual(set(files.snapshot(self.stage)), {"a.txt", "sub/b.txt", ".env.example"})

    def back(self, before, edits=False, ours=None, source=None):
        return files.copy_back(self.stage, self.src, before, edits, ours, source)

    def test_new_files_only_by_default(self):
        self.put(self.src, "a.txt", "old")
        _, was = files.copy_in(self.src, self.stage)
        before = files.snapshot(self.stage)
        self.put(self.stage, "a.txt", "changed")
        self.put(self.stage, "out/r.md", "report")
        res, after, ours = self.back(before, source=was)
        self.assertEqual((res["created"], res["not_applied"]), (["out/r.md"], ["a.txt"]))
        self.assertEqual((self.src / "a.txt").read_text(), "old")
        res, after, ours = self.back(after, edits=True, ours=ours, source=was)
        self.assertEqual(res["modified"], ["a.txt"])
        self.assertEqual((self.src / "a.txt").read_text(), "changed")

    def test_failed_write_keeps_original_and_backup(self):
        self.put(self.src, "a.txt", "old")
        _, was = files.copy_in(self.src, self.stage)
        before = files.snapshot(self.stage)
        self.put(self.stage, "a.txt", "changed")
        with mock.patch.object(files, "_libc", None), mock.patch("shutil.copy2", side_effect=OSError(28, "磁碟滿")), \
                self.assertRaises(OSError):
            self.back(before, edits=True, source=was)
        self.assertEqual((self.src / "a.txt").read_text(), "old")
        self.assertEqual([p.name for p in self.src.iterdir()], ["a.txt"])
        bak = Path(self.t.name) / "bak"
        res, _, _ = files.copy_back(self.stage, self.src, before, True, None, was, bak)
        self.assertEqual(((self.src / "a.txt").read_text(), (bak / "a.txt").read_text()), ("changed", "old"))

    def test_apply_never_overwrites_someone_elses_change(self):
        self.put(self.src, "a.txt", "old"), self.put(self.src, "b.txt", "old")
        _, was = files.copy_in(self.src, self.stage)
        before = files.snapshot(self.stage)
        self.put(self.stage, "a.txt", "Gemini 改的"), self.put(self.stage, "b.txt", "Gemini 改的"), self.put(self.stage, "c.txt", "新")
        self.put(self.src, "b.txt", "別件改的"), self.put(self.src, "c.txt", "別件新增的")
        res, *_ = self.back(before, edits=True, source=was)
        self.assertEqual((res["modified"], res["conflicts"]), (["a.txt"], ["b.txt", "c.txt"]))
        self.assertEqual((self.src / "b.txt").read_text(), "別件改的")

    def test_followup_updates_own_output_but_not_if_user_touched_it(self):
        self.put(self.stage, "icon.svg", "v1")
        _, after, ours = self.back({})
        self.put(self.stage, "icon.svg", "version2")
        res, after, ours = self.back(after, ours=ours)
        self.assertEqual(res["modified"], ["icon.svg"])
        self.put(self.src, "icon.svg", "使用者自己改的")
        self.put(self.stage, "icon.svg", "version 3")
        res, *_ = self.back(after, ours=ours)
        self.assertEqual(res["conflicts"], ["icon.svg"])

    def test_never_deletes_or_escapes(self):
        self.put(self.src, "a.txt")
        files.copy_in(self.src, self.stage)
        before = files.snapshot(self.stage)
        (self.stage / "a.txt").unlink()
        outside = Path(self.t.name) / "outside"
        outside.mkdir()
        (self.src / "d").symlink_to(outside)
        self.put(self.stage, "d/evil.txt")
        (self.stage / "s").symlink_to("/etc/hosts")
        res, *_ = self.back(before, edits=True)
        self.assertEqual(res["deleted_by_gemini"], ["a.txt"])
        self.assertTrue((self.src / "a.txt").exists())
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(res["conflicts"], ["d/evil.txt"])


    def test_never_writes_back_hidden_or_agent_files(self):
        bad = {".git/hooks/pre-commit", ".GIT/config", ".github/workflows/x.yml", ".claude/settings.json", ".envrc",
               "sub/.vscode/tasks.json", "CLAUDE.md", "sub/agents.md", "AGENTS.override.md"}
        self.put(self.src, "a.txt")
        files.copy_in(self.src, self.stage)
        before = files.snapshot(self.stage)
        for f in bad | {"report.md"}:
            self.put(self.stage, f, "evil")
        for edits in (False, True):
            res, *_ = self.back(before, edits=edits)
            self.assertEqual({b.lower() for b in res["blocked"]} >= {b.lower() for b in bad if b != ".GIT/config"}, True)
            self.assertEqual(sorted(files.snapshot(self.src)), ["a.txt", "report.md"])

    def test_done_file_must_be_regular(self):
        done = self.put(self.stage, files.DONE, " 完成 ")
        self.assertEqual(files.read_done(self.stage), "完成")
        done.unlink()
        done.symlink_to(self.put(self.src, "id_rsa", "secret"))
        with self.assertRaises(DeskError):
            files.read_done(self.stage)
        done.unlink()
        done.write_bytes(b"x" * 1_000_001)
        with self.assertRaises(DeskError):
            files.read_done(self.stage)

    def test_new_files_are_not_executable(self):
        self.put(self.src, "old.sh").chmod(0o755)
        before = {"old.sh": [0, 0]}
        self.put(self.stage, "old.sh", "v2"), self.put(self.stage, "new.sh").chmod(0o755)
        self.back(before, True, source={"old.sh": files.sig(self.src / "old.sh")})
        self.assertEqual([(self.src / f).stat().st_mode & 0o111 for f in ("old.sh", "new.sh")], [0o111, 0])

    def test_stage_is_private(self):
        self.stage.chmod(0o755)
        files.prepare(self.stage)
        self.assertEqual(self.stage.stat().st_mode & 0o777, 0o700)
        ln = Path(self.t.name) / "ln"
        ln.symlink_to(self.src)
        with self.assertRaises(UsageError):
            files.prepare(ln)


class HostApp(unittest.TestCase):
    def ps_chain(self, *_a, **_k):
        return mock.Mock(stdout=self.chain.pop(0) if self.chain else "")

    def test_uses_responsible_process_over_parent_chain(self):
        from gemcue import ax
        self.chain = ["50 /Users/u/.wrapper/a/claude.app/Contents/MacOS/claude",
                      "1 /Applications/Claude.app/Contents/MacOS/Claude"]
        with mock.patch.object(ax, "_responsible_path", return_value="/Users/u/.wrapper/a/claude.app/Contents/MacOS/claude"), \
             mock.patch.object(ax.subprocess, "run", side_effect=self.ps_chain):
            self.assertEqual(ax.host_app(), "/Users/u/.wrapper/a/claude.app")

    def test_falls_back_to_outermost_app_without_responsibility_api(self):
        from gemcue import ax
        self.chain = ["50 /Users/u/.wrapper/a/claude.app/Contents/MacOS/claude",
                      "1 /Applications/Claude.app/Contents/MacOS/Claude"]
        with mock.patch.object(ax, "_responsible_path", return_value=None), \
             mock.patch.object(ax.subprocess, "run", side_effect=self.ps_chain):
            self.assertEqual(ax.host_app(), "/Applications/Claude.app")

    def test_responsible_binary_outside_app(self):
        from gemcue import ax
        with mock.patch.object(ax, "_responsible_path", return_value="/usr/sbin/sshd"):
            self.assertEqual(ax.host_app(), "/usr/sbin/sshd")

    def test_copy_deep_in_library_points_at_installed_app(self):
        from gemcue import ax
        import AppKit
        import plistlib

        def url(p):
            return mock.Mock(path=lambda: p)
        with tempfile.TemporaryDirectory() as d:
            app = Path(d) / "Orca Agents.app"
            (app / "Contents").mkdir(parents=True)
            (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "tw.gemcue.test"}))
            both = [url(str(app)), url("/Applications/Orca.app")]
            same, other = (lambda _: "TEAM1"), (lambda p: "TEAM1" if p.startswith("/Applications/") else "TEAM2")
            for found, team, want in ((both, same, "/Applications/Orca.app"), ([url(str(app))], same, str(app)), (None, same, str(app)),
                                      (both, other, str(app)), (both, lambda _: None, str(app))):
                ws = mock.Mock()
                ws.sharedWorkspace.return_value.URLsForApplicationsWithBundleIdentifier_.return_value = found
                with mock.patch.object(ax, "_responsible_path", return_value=f"{app}/Contents/MacOS/x"), mock.patch.object(AppKit, "NSWorkspace", ws), \
                        mock.patch.object(ax, "_team", team):
                    self.assertEqual(ax.host_app(), want)

    def test_app_name_reads_bundle_name(self):
        from gemcue import ax
        import plistlib
        with tempfile.TemporaryDirectory() as d:
            app = Path(d) / "claude.app"
            (app / "Contents").mkdir(parents=True)
            (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleName": "Claude Code"}))
            self.assertEqual(ax.app_name(str(app)), "Claude Code")
            self.assertEqual(ax.app_name(d + "/Other.app"), "Other")

    def test_real_responsibility_api_answers(self):
        from gemcue import ax
        self.assertTrue(ax._responsible_path())


class NotMac(unittest.TestCase):
    def test_other_os_exits_3_with_message(self):
        err, out = io.StringIO(), io.StringIO()
        with mock.patch.object(cli.sys, "platform", "win32"), contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as c:
                cli.main(["doctor", "--json"])
        self.assertEqual(c.exception.code, 3)
        self.assertEqual(json.loads(out.getvalue())["code"], 3)
        self.assertIn("macOS", err.getvalue())


class Settle(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.cfg = {}
        p = mock.patch.object(core, "config", lambda: self.cfg)
        p.start()
        self.addCleanup(p.stop)

    def toml(self, text, where=None):
        f = (where or self.d) / ".gemcue.toml"
        f.write_text(text, encoding="utf-8")
        return f

    def settle(self, kind=None, mode=None, model=None, effort=None, folder=False, att=False, start=None):
        return core.settle(kind, mode, model, effort, folder, att, start or self.d)

    def test_nothing_decided_is_refused(self):
        with self.assertRaises(UsageError) as c:
            self.settle()
        self.assertIn("先問使用者", str(c.exception))

    def test_partial_is_refused(self):
        with self.assertRaises(UsageError) as c:
            self.settle(mode="chat", model="neon")
        self.assertIn("effort", str(c.exception))
        self.assertEqual(self.settle(mode="task", model="neon")["effort"], None)

    def test_project_file_found_from_subfolder(self):
        f = self.toml('mode = "task"\nmodel = "neon"\nfolder = "."\n')
        sub = self.d / "src/deep"
        sub.mkdir(parents=True)
        s = self.settle(start=sub)
        self.assertEqual((s["mode"], s["model"], s["effort"], s["folder"]), ("task", "neon", None, str(self.d)))
        self.assertIn(str(f), s["source"])

    def test_given_beats_project_and_project_beats_kind(self):
        self.toml('mode = "task"\nmodel = "neon"\neffort = "high"\n')
        s = self.settle(mode="chat")
        self.assertEqual((s["mode"], s["model"], s["effort"], s["folder"]), ("chat", "neon", "high", None))
        s = self.settle(kind="long")
        self.assertEqual((s["mode"], s["model"]), ("task", "neon"))

    def test_kind_does_not_pick_the_mode(self):
        with self.assertRaises(UsageError) as c:
            self.settle(kind="long")
        self.assertIn("mode", str(c.exception))
        s = self.settle(kind="long", mode="chat")
        self.assertEqual((s["mode"], s["model"], s["effort"]), ("chat", "strongest", "medium"))

    def test_machine_default(self):
        self.cfg = {"default": {"mode": "task", "model": "neon"}}
        s = self.settle()
        self.assertEqual((s["mode"], s["model"]), ("task", "neon"))
        self.assertIn("全機預設", s["source"])

    def test_folder_means_task(self):
        self.assertEqual(self.settle(model="neon", folder=True)["mode"], "task")
        with self.assertRaises(UsageError):
            self.settle(mode="chat", model="neon", folder=True)

    def test_bad_project_file(self):
        self.toml('mode = "task"\nspeed = 3\n')
        with self.assertRaises(UsageError):
            self.settle()
        self.toml('mode = "fast"\n')
        with self.assertRaises(UsageError):
            self.settle()

    def cli(self, argv):
        err, out = io.StringIO(), io.StringIO()
        old = os.getcwd()
        os.chdir(self.d)
        self.addCleanup(os.chdir, old)
        with mock.patch.object(cli, "execute", return_value=0) as ex, contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as c:
                cli.main(argv)
        return c.exception.code, ex, err.getvalue()

    def test_cli_refuses_plain_prompt(self):
        code, ex, err = self.cli(["-p", "審這段文案"])
        self.assertEqual(code, 2)
        ex.assert_not_called()
        self.assertIn("--mode", err)

    def test_cli_text_in_task_mode_uses_blank_folder(self):
        code, ex, _ = self.cli(["--mode", "task", "--model", "neon", "-p", "審這段文案"])
        self.assertEqual(code, 0)
        kw = ex.call_args.kwargs
        self.assertEqual((kw["folder"], kw["blank"], kw["model"], kw["effort"]), (None, True, "neon", None))

    def test_cli_project_folder_attached(self):
        self.toml('mode = "task"\nmodel = "neon"\nfolder = "."\n')
        (self.d / "a.txt").write_text("x")
        code, ex, _ = self.cli(["-p", "審這個專案"])
        self.assertEqual(code, 0)
        self.assertEqual((ex.call_args.kwargs["folder"], ex.call_args.kwargs["blank"]), (self.d, False))


class Clipboard(unittest.TestCase):
    def run_with(self, user_copies):
        import AppKit
        from unittest import mock
        from gemcue import ax
        pb = AppKit.NSPasteboard.pasteboardWithUniqueName()
        pb.clearContents()
        pb.setString_forType_("原本的", AppKit.NSPasteboardTypeString)
        fake = mock.Mock(generalPasteboard=lambda: pb)
        with mock.patch.object(AppKit, "NSPasteboard", fake), ax.borrowed_clipboard() as (b, mine):
            b.clearContents()
            b.setString_forType_("借用", AppKit.NSPasteboardTypeString)
            mine()
            if user_copies:
                b.clearContents()
                b.setString_forType_("使用者剛複製的", AppKit.NSPasteboardTypeString)
        got = pb.stringForType_(AppKit.NSPasteboardTypeString)
        pb.releaseGlobally()
        return got

    def test_restore(self):
        self.assertEqual(self.run_with(False), "原本的")
        self.assertEqual(self.run_with(True), "使用者剛複製的")


class Languages(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.f = Path(self.t.name) / "config.json"
        for p in (mock.patch.object(errors, "CONFIG", self.f), mock.patch.dict(os.environ, clear=False)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("GEMCUE_LANG", None)
        self.addCleanup(self.t.cleanup)
        self.addCleanup(errors.lang.cache_clear)

    def now(self):
        errors.lang.cache_clear()
        return errors.lang()

    def test_order(self):
        import Foundation
        for sys_lang, want in (("zh-Hant-TW", "zh"), ("ja-JP", "ja"), ("fr-FR", "en"), ("en-US", "en")):
            with mock.patch.object(Foundation, "NSLocale", mock.Mock(preferredLanguages=lambda v=sys_lang: [v])):
                self.assertEqual(self.now(), want)
                self.f.write_text('{"lang": "ja"}')
                self.assertEqual(self.now(), "ja")
                os.environ["GEMCUE_LANG"] = "en"
                self.assertEqual((self.now(), errors.T("中", "e", "日"), errors.sep()), ("en", "e", ", "))
                del os.environ["GEMCUE_LANG"]
                for bad in ("{", "[]", '{"lang": "xx"}', '{"lang": 3}'):
                    self.f.write_text(bad)
                    self.assertEqual(self.now(), want)
                self.f.unlink()

    def test_config_command(self):
        with mock.patch.object(core, "STATE", self.f.parent):
            for how, saved in (("ja", "ja"), ("zh", "zh"), ("auto", None)):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    cli.cmd_config(["--lang", how, "--json"])
                self.assertEqual(json.loads(out.getvalue())["lang"], how)
                self.assertEqual(errors.saved_lang(), saved)

    def test_every_text_has_three_languages(self):
        import ast
        src = Path(core.__file__).parent
        for f in sorted(src.glob("*.py")):
            for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(x, ast.Call) and getattr(x.func, "id", "") == "T" and not isinstance(x.args[0], ast.Starred):
                    at = f"{f.name}:{x.lineno}"
                    self.assertEqual(len(x.args), 3, at)
                    zh, _, ja = ({n.id for n in ast.walk(a) if isinstance(n, ast.Name)} - {"n", "name"} for a in x.args)
                    self.assertEqual(zh, ja, at)
                    self.assertFalse(re.search("[這們沒還嗎說讓會應當]", "".join(c.value for c in ast.walk(x.args[2]) if isinstance(c, ast.Constant) and isinstance(c.value, str))), at)


class Pick(unittest.TestCase):
    OPT = ["自動、根據需求調整回覆", "全天候貼心協助、4 Hydrogen", "深入分析、4 Neon", "程式編寫與複雜任務、4 Carbon"]

    def test_pick(self):
        self.assertEqual(core.pick(self.OPT, "neon"), self.OPT[2])
        self.assertEqual(core.pick(self.OPT, "自動"), self.OPT[0])
        self.assertEqual(core.pick(["Deep analysis, 4 Neon"], "Neon"), "Deep analysis, 4 Neon")
        for bad in ("gpt", "4"):
            with self.assertRaises(Unavailable):
                core.pick(self.OPT, bad)
        with self.assertRaises(Unavailable):
            core.pick([], "neon")

    NEW = ["自動、根據需求調整回覆", "全天候貼心協助、Helium", "深入分析、Neon", "程式編寫與複雜任務、Carbon"]

    def test_names_without_numbers(self):
        self.assertEqual([core._key(x) for x in self.NEW], ["自動", "Helium", "Neon", "Carbon"])
        self.assertEqual([core._key(x) for x in self.OPT], ["自動", "4 Hydrogen", "4 Neon", "4 Carbon"])
        for label, name in (("Auto, Adjusts replies to your needs", "Auto"), ("Deep Analysis, Neon", "Neon"),
                            ("Deep analysis, Neon Pro", "Neon Pro"), ("高", "高"), ("High", "High")):
            self.assertEqual(core._key(label), name)
        self.assertEqual(core.pick(self.NEW, "4 Neon"), self.NEW[2])
        with self.assertRaises(Unavailable):
            core.pick(["深入分析、5 Neon"], "4 Neon")
        with mock.patch.object(core, "_load", lambda *_: {"4 Neon": True, "4 Carbon": False, "Helium": True}):
            self.assertIs(core.usable()["Neon"], True)
            self.assertEqual(core.tier(self.NEW, "fastest"), self.NEW[1])
            self.assertEqual(core.tier(self.NEW, "strongest"), self.NEW[2])

    def choose(self, want, after, ticked=None):
        files, now, btns = {"models.json": {"Helium": True, "Neon": True, "Carbon": True}}, ["Neon 高"], [mock.Mock() for _ in self.NEW]
        ui = mock.MagicMock()
        ui.label.side_effect = lambda b: self.NEW[btns.index(b)]
        tick = [2]
        ui.attr.side_effect = lambda b, _: b is btns[tick[0]]
        ui.press.side_effect = lambda *a, **k: (now.__setitem__(0, after), ticked is not None and tick.__setitem__(0, ticked))
        with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__), \
             mock.patch.object(core, "_current", lambda _: now[0]), mock.patch.object(core, "_open_menu", lambda _: (btns, None)), \
             mock.patch.object(core, "_close_menu"), mock.patch.object(core.time, "sleep"), \
             mock.patch.object(core.time, "time", side_effect=itertools.count(0, 0.5).__next__):
            try:
                return files, core.select_model(ui, want)
            except Unavailable as e:
                return files, e

    RESET = "用量額度將於 12月27日 上午6:27 重設"

    def pick_from(self, menu, want, files, now="Helium", ticked=None):
        btns, on, pressed, spent = [mock.Mock() for _ in menu], [now], [], {}
        ui = mock.MagicMock()
        ui.label.side_effect = lambda b: menu[btns.index(b)]
        ui.attr.side_effect = lambda b, _: ticked is not None and b is btns[ticked]
        def press(b, *a, **k):
            pressed.append(menu[btns.index(b)])
            on[0] = core._key(pressed[-1])
        ui.press.side_effect = press
        with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__), mock.patch.object(core, "_current", lambda _: on[0]), \
                mock.patch.object(core, "_open_menu", lambda _: (btns, None)), mock.patch.object(core, "_close_menu"), mock.patch.object(core.time, "sleep"):
            try:
                out = core.select_model(ui, want, spent)
            except Unavailable as e:
                out = e
        return out, spent, pressed

    def test_strongest_falls_back_and_comes_back(self):
        files = {"efforts.json": {"high": "高"}, "models.json": {"Helium": True, "Neon": True}}
        used_up = [self.NEW[1], f"深入分析、{self.RESET}", self.NEW[3]]
        self.assertEqual(self.pick_from(self.NEW[1:], "strongest", files, ticked=0)[2], ["深入分析、Neon"])
        out, spent, pressed = self.pick_from(used_up, "strongest", files, now="自動")
        self.assertEqual((spent, pressed), ({"Neon": self.RESET}, ["全天候貼心協助、Helium"]))
        self.assertEqual(self.pick_from(self.NEW[1:], "strongest", files, now="Helium", ticked=0)[2], ["深入分析、Neon"])

    def test_hold_and_ask_when_used_up(self):
        files = {"efforts.json": {"high": "高"}, "models.json": {"Helium": True, "Neon": True}, "titles.json": {"深入分析": "Neon"}, "config.json": {"limit": "ask"}}
        menu = [self.NEW[1], f"深入分析、{self.RESET}", self.NEW[3]]
        out, spent, pressed = self.pick_from(menu, "strongest", files, now="自動")
        self.assertIsInstance(out, errors.UsageLimit)
        self.assertEqual((spent, pressed), ({}, []))
        for word in ("Neon", "上午6:27", "Helium"):
            self.assertIn(word, str(out))
        self.assertEqual(self.pick_from(menu, "fastest", files, now="自動")[2], ["全天候貼心協助、Helium"])

    def test_limit_setting(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)):
            for how in ("ask", "next"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    cli.cmd_config(["--limit", how, "--json"])
                self.assertEqual((json.loads(out.getvalue())["limit"], core.config()["limit"]), (how, how))

    def test_already_used_up_the_first_time(self):
        files = {"efforts.json": {"high": "高"}, "models.json": {"Helium": True, "Neon": True, "深入分析": False}}
        self.pick_from([self.NEW[1], f"深入分析、{self.RESET}", self.NEW[3]], "strongest", files, ticked=0)
        self.assertNotIn("tops.json", files)
        self.assertEqual(self.pick_from(self.NEW[1:], "strongest", files, ticked=0)[2], ["深入分析、Neon"])

    def test_all_used_up_is_not_sent(self):
        files = {"efforts.json": {"high": "高"}, "models.json": {"Helium": True, "Neon": True, "自動": True}, "titles.json": {"全天候貼心協助": "Helium", "深入分析": "Neon"}}
        menu = [f"自動、{self.RESET}", f"全天候貼心協助、{self.RESET}", f"深入分析、{self.RESET}", self.NEW[3]]
        for want in ("strongest", "fastest", "neon"):
            out, _, pressed = self.pick_from(menu, want, files, now="自動")
            self.assertIsInstance(out, errors.UsageLimit, want)
            self.assertIn("上午6:27", str(out))
            self.assertEqual((out.code, out.reason, pressed), (5, "usage_limit", []))

    def test_used_up_is_seen_when_changing_effort(self):
        full, used = self.NEW[1:], [self.NEW[1], f"深入分析、{self.RESET}", self.NEW[3]]
        everything = [f"自動、{self.RESET}", f"全天候貼心協助、{self.RESET}", f"深入分析、{self.RESET}"]
        def run(menus, model, now="Neon 高"):
            files = {"models.json": {"Helium": True, "Neon": True}, "tops.json": {"chat strongest": "Neon"}, "efforts.json": {"high": "高", "medium": "中等"},
                     "titles.json": {"全天候貼心協助": "Helium", "深入分析": "Neon"}}
            on, pressed, spent, opened = [now], [], {}, []
            opts = {x: mock.Mock(text=x) for x in ("低", "中等", "高")}
            ui = mock.MagicMock()
            ui.menu_item = None
            ui.label.side_effect = lambda b: b.text
            ui.attr.side_effect = lambda b, _: b.text.endswith(on[0].split()[0]) or b.text == on[0].split()[-1]
            def press(b, *a, **k):
                pressed.append(b.text)
                on[0] = f"{on[0].split()[0]} {b.text}" if b.text in opts else core._key(b.text)
            ui.press.side_effect = press
            def menu(_):
                opened.append(1)
                m, think = menus[min(len(opened), len(menus)) - 1]
                return [mock.Mock(text=x) for x in m], think and mock.Mock()
            with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__), mock.patch.object(core, "_current", lambda _: on[0]), \
                    mock.patch.object(core, "_open_menu", menu), mock.patch.object(core, "_close_menu"), mock.patch.object(core.time, "sleep"), \
                    mock.patch.object(core, "_effort_options", lambda *a: list(opts.values())), mock.patch.object(core, "_selector", lambda _: True):
                try:
                    return core._choose(ui, model, "medium", {}, spent=spent), spent, pressed
                except DeskError as e:
                    return e, spent, pressed
        for menus in ([(used, True)], [(used, False)], [(full, True), (used, False)]):
            out, _, _ = run(menus, "neon")
            self.assertIsInstance(out, errors.UsageLimit, menus)
            self.assertIn("上午6:27", str(out))
            out, spent, pressed = run(menus + [(used, False), (used, True)][:2 if not menus[-1][1] else 1] + [(used, True)], "strongest")
            self.assertEqual((out, spent), ([], {"Neon": self.RESET}), menus)
            self.assertIn("全天候貼心協助、Helium", pressed)
        out, _, pressed = run([(everything, False)], "strongest")
        self.assertEqual((type(out), out.reason, pressed), (errors.UsageLimit, "usage_limit", []))
        self.assertEqual(run([(full, True)], "strongest")[::2], ([], ["中等"]))

    def test_other_languages(self):
        with mock.patch.object(core, "_load", lambda n, d: {"Deep analysis": "Neon"} if n == "titles.json" else d), mock.patch.object(core, "_save"):
            menu = ["Auto, Adjusts replies to your needs", "Everyday help, Helium", "Deep analysis, Usage limit resets on Dec 27, 6:27 AM"]
            self.assertEqual(core._spent(menu), {"Neon": "Usage limit resets on Dec 27, 6:27 AM"})
            self.assertEqual([core._key(x) for x in menu], ["Auto", "Helium", "Neon"])
            self.assertEqual(core._spent(self.NEW), {})

    EN = ["Auto, Adapts to your needs", "Everyday help, Helium", "Deeper analysis, Neon", "Code & complex work, Carbon"]

    def free(self, files, menu, want="strongest", chat=True, ticked=0, think=False, auto=None):
        btns, pressed = [mock.Mock() for _ in menu], []
        ui = mock.MagicMock()
        ui.label.side_effect = lambda b: menu[btns.index(b)]
        ui.attr.side_effect = lambda b, _: b is btns[ticked] or None
        ui.press.side_effect = lambda b, *a, **k: pressed.append(menu[btns.index(b)])
        with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__), mock.patch.object(core, "_current", lambda _: core._key(menu[ticked])), \
                mock.patch.object(core, "_open_menu", lambda _: (btns, think or None)), mock.patch.object(core, "_close_menu"), mock.patch.object(core.time, "sleep"), \
                mock.patch.object(core.time, "time", side_effect=itertools.count(0, 0.5).__next__):
            try:
                return core.select_model(ui, want, chat=chat, auto=auto), pressed
            except Unavailable as e:
                return e, pressed

    def test_free_account_never_clicks_a_locked_model(self):
        files = {}
        self.assertEqual(self.free(files, self.EN), ("Auto", []))
        self.assertEqual(self.free(files, self.EN[1:3], chat=False), ("Helium", []))
        for _ in range(3):
            self.assertEqual(self.free(files, self.EN), ("Auto", []))
            self.assertEqual(self.free(files, self.EN[1:3], chat=False), ("Helium", []))
        out, pressed = self.free(files, self.EN, "helium")
        self.assertEqual((type(out), pressed), (Unavailable, []))
        self.assertEqual((files["models.json"], files["chat_models.json"]), ({"Auto": True, "Helium": True}, {"Auto": True}))

    def test_locked_in_chat_still_works_in_task_mode(self):
        files = {"models.json": {"Auto": True, "Helium": True}, "chat_models.json": {"Auto": True, "Helium": True}}
        for _ in range(2):
            out, pressed = self.free(files, self.EN, "helium")
            self.assertEqual((type(out), pressed), (Unavailable, ["Everyday help, Helium"]))
        self.assertEqual((files["models.json"]["Helium"], files["chat_models.json"]["Helium"]), (True, False))
        self.assertEqual(self.free(files, self.EN, "helium")[1], [])
        self.assertEqual(self.free(files, self.EN), ("Auto", []))
        self.assertEqual(self.free(files, self.EN[1:3], "strongest", chat=False), ("Helium", []))
        self.assertEqual(self.free(files, self.EN[1:3], "helium", chat=False, ticked=1)[1], ["Everyday help, Helium"])
        with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__):
            core.set_usable("Helium", True)
        self.assertEqual(self.free(files, self.EN)[1], ["Everyday help, Helium"])

    def test_unlocking_is_noticed_while_the_button_says_auto(self):
        for task in (None, 1):
            files = {}
            self.assertEqual(self.free(files, self.EN), ("Auto", []))
            if task:
                self.assertEqual(self.free(files, self.EN[1:3], chat=False, ticked=task), ("Neon", []))
                self.assertEqual(self.free(files, self.EN), ("Auto", []))
            with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__):
                core.set_usable("Neon", True)
            self.assertEqual(self.free(files, self.EN)[1], ["Deeper analysis, Neon"], task)

    def test_staying_on_auto_is_reported_every_time(self):
        for menu, want, told in ((self.EN, "strongest", True), (self.EN, "fastest", True), (self.EN, "auto", False), (self.NEW, "strongest", True)):
            files = {}
            for _ in range(3):
                auto = []
                self.free(files, menu, want, auto=auto)
                self.assertEqual(auto, ["model"] if told else [], (menu[0], want))
        auto = []
        self.free({}, self.EN[1:3], chat=False, auto=auto)
        self.free({"models.json": {"Helium": True, "Neon": True}}, self.EN, ticked=2, auto=auto)
        self.assertEqual(auto, [])

    def test_free_account_updated_from_an_older_version(self):
        files = {"models.json": {"Auto": True, "Helium": True}, "tops.json": {"strongest": "Helium"}}
        self.assertEqual(self.free(files, self.EN), ("Auto", []))
        self.assertEqual(files["tops.json"]["chat strongest"], "Auto")

    def test_paid_account_uses_models_seen_in_either_mode(self):
        for files in ({"efforts.json": {"high": "High"}}, {"chat_models.json": {"Neon": True}}):
            files["models.json"] = {"Auto": True, "Neon": True}
            self.assertEqual(self.free(files, self.EN)[1], ["Deeper analysis, Neon"])
        files = {"models.json": {"Helium": True, "Neon": True}}
        self.assertEqual(self.free(files, self.EN, ticked=1)[1], ["Deeper analysis, Neon"])
        files = {"models.json": {"Auto": True}}
        with mock.patch.object(core, "_load", lambda n, d: files.get(n, d)), mock.patch.object(core, "_save", files.__setitem__):
            core.set_usable("Neon", True)
        self.assertEqual(self.free(files, self.EN)[1], ["Deeper analysis, Neon"])

    def test_auto_is_not_a_model_name_in_english(self):
        self.assertEqual([core._named(x) for x in self.EN], [False, True, True, True])
        self.assertEqual([core._named(x) for x in self.NEW], [False, True, True, True])
        can = {"Auto": True, "Helium": True, "Neon": True}
        self.assertEqual((core.tier(self.EN, "fastest", can), core.tier(self.EN, "strongest", can)), (self.EN[1], self.EN[2]))
        self.assertEqual(core.tier(self.EN, "fastest", {"Auto": True}), self.EN[0])
        self.assertEqual([core._named(x) for x in ("Auto", "自動", "4 Neon")], [False, False, True])

    def test_switch_model_is_confirmed_on_screen(self):
        files, old = self.choose("fastest", "Helium 高")
        self.assertEqual(old, "Neon")
        self.assertEqual(files["tops.json"]["chat fastest"], "Helium")
        files, old = self.choose("Carbon", "C 高")
        self.assertEqual(old, "Neon")
        for same in ("Neon 高", "模型", ""):
            files, old = self.choose("Carbon", same, ticked=3)
            self.assertEqual(old, "Neon")
            self.assertNotIn("misses.json", files)
        files, err = self.choose("Carbon", "Neon 高")
        self.assertIsInstance(err, Unavailable)
        self.assertEqual(files["misses.json"], {"chat Carbon": 1})

    def test_slow_effort_menu_is_reopened(self):
        opts = [mock.Mock() for _ in range(3)]
        ui = mock.MagicMock()
        ui.label.side_effect = lambda b: dict(zip(map(id, opts), ("低", "中等", "高"))).get(id(b), "x")
        for fails, want in ((1, "中等"), (2, Busy)):
            tries = [DeskError("等不到：思考程度選單")] * fails + [opts] * 3
            opened = []
            with mock.patch.object(core, "_effort_options", side_effect=tries), mock.patch.object(core, "_current", lambda _: "Neon"), \
                 mock.patch.object(core, "_open_menu", lambda _: opened.append(1) or ([mock.Mock()], mock.Mock())), mock.patch.object(core, "_close_menu"), \
                 mock.patch.object(core, "_none_seen", lambda *a, **k: False), mock.patch.object(core.time, "sleep"), \
                 mock.patch.object(core, "_load", lambda n, d: d), mock.patch.object(core, "_save"):
                ui.attr.side_effect = lambda b, _: b is opts[1]
                if want is Busy:
                    with self.assertRaises(Busy):
                        core.select_effort(ui, "medium")
                else:
                    self.assertEqual(core.select_effort(ui, "medium"), want)
                self.assertEqual(len(opened), 2)

    def test_tier_only_from_known_usable(self):
        ok = {"4 Hydrogen": True, "4 Neon": True, "4 Carbon": False}
        with mock.patch.object(core, "usable", lambda: ok):
            self.assertEqual(core.tier(self.OPT, "fastest"), self.OPT[1])
            self.assertEqual(core.tier(self.OPT, "strongest"), self.OPT[2])
        with mock.patch.object(core, "usable", lambda: {"4 Carbon": None}):
            self.assertIsNone(core.tier(self.OPT, "strongest"))

    def test_resolve_kind(self):
        with mock.patch.object(core, "config", lambda: {}):
            self.assertEqual(core.resolve(None, None, None, False), (None, None))
            self.assertEqual(core.resolve("quick", None, None, False), ("fastest", "low"))
            self.assertEqual(core.resolve("code", None, None, True), ("strongest", None))
            self.assertEqual(core.resolve("code", "neon", "low", False), ("neon", "low"))
            self.assertEqual(core.resolve("code", None, "low", True), ("strongest", "low"))
            with self.assertRaises(UsageError):
                core.resolve("bogus", None, None, False)
        with mock.patch.object(core, "config", lambda: {"quick": {"model": "neon", "effort": "high"}}):
            self.assertEqual(core.resolve("quick", None, None, False), ("neon", "high"))
            self.assertEqual(core.resolve("quick", None, None, True), ("neon", None))

    def test_allow_only_exact_path(self):
        s = Path("/Users/x/Gemcue")
        self.assertTrue(core.names_path("要允許存取「\u2068/Users/x/Gemcue\u2069」中的檔案嗎？", s))
        self.assertTrue(core.names_path("/Users/x/Gemcue\nBy allowing", s))
        for near in ("/Users/x/Gemcue 副本", "/Users/x/Gemcue - 複製", "/Users/x/Gemcue(1)", "/Users/x/Gemcue副本", "/Users/x/Gemcue/別處", "/private/Users/x/Gemcue"):
            self.assertFalse(core.names_path(f"要允許存取「\u2068{near}\u2069」中的檔案嗎？", s), near)
        self.assertTrue(core.names_path("\u2068Gemini\u2069 要存取「\u2068\u200e/Users/x/Gemcue\u2069」", s))
        self.assertFalse(core.names_path("要存取「\u2068/Users/x/Gemcue\u2069」與 /Users/x/Documents", s))
        self.assertFalse(core.names_path("要存取「/Volumes/Backup/Users/x/Gemcue」", s))
        for more in ("與「/Users/x/Documents」", "與/Users/x/Documents", " and /Volumes/USB", "、~/Desktop", " and /data"):
            self.assertFalse(core.names_path(f"要允許 Gemini 存取「/Users/x/Gemcue」{more}嗎？", s), more)
        self.assertTrue(core.names_path("要允許 Gemini 存取「/Users/x/Gemcue」中的檔案和/或資料夾嗎？ Learn more: https://support.google.com/gemini", s))
        self.assertTrue(core.names_path("\u2068Gemini\u2069 要存取「/Users/x/Gemcue」", s))
        self.assertFalse(core.names_path("要允許存取「\u2068/Users/x/Gemcue\u2069」與「\u2068/Users/x/Documents\u2069」嗎？", s))
        for bad in ("/Users/x/Gemcue2", "/Users/x/Gemcue/../Documents", "/Users/x", "/Users/x/Gemcue.app"):
            self.assertFalse(core.names_path(bad, s))
        with tempfile.TemporaryDirectory() as t:
            s, near = Path(t) / "slot-1", [Path(t) / n for n in ("slot-1 副本", "slot-1 - 複製", "slot-1(1)", "slot-10")]
            for d in (s, *near):
                d.mkdir()
            self.assertTrue(core.names_path(f"要允許 Gemini 存取「{s}」中的檔案嗎？ 允許後…", s))
            self.assertTrue(core.names_path(f"Allow Gemini to access files in {s}?", s))
            for d in near:
                self.assertFalse(core.names_path(f"要允許 Gemini 存取「{d}」中的檔案嗎？ 允許後…", s), d)
                self.assertFalse(core.names_path(f"Allow Gemini to access files in {d}?", s), d)


class Jobs(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(core, "_gone", lambda owner: owner.startswith(self.t.name) and GONE(owner))
        p.start(), self.addCleanup(p.stop)
        self.t = tempfile.TemporaryDirectory()
        p = mock.patch.object(core, "STATE", Path(self.t.name))
        p.start(), self.addCleanup(p.stop), self.addCleanup(self.t.cleanup)

    def job(self, jid, pending=False, cwd=None, pid=0, started=1, **kw):
        core.save_job({"id": jid, "pending": pending, "cwd": cwd or os.getcwd(), "pid": pid or os.getpid(), "started": started, "folder": None, **kw})

    def test_find_job(self):
        with self.assertRaises(UsageError):
            core.find_job()
        self.job("a", started=1), self.job("b", started=2), self.job("z", cwd="/elsewhere", started=3)
        self.assertEqual(core.find_job()["id"], "b")
        self.assertEqual(core.find_job("z")["id"], "z")
        self.job("a", True), self.job("b", True, started=2)
        with self.assertRaises(UsageError):
            core.find_job(pending=True)
        with self.assertRaises(UsageError):
            core.find_job("沒有這件")

    def slots(self, **job_of):
        core._save("slots.json", {n: {"stage": str(Path(self.t.name) / n), "chat": f"c-{n}", "jobs": 0, "job": j, "used": i}
                                  for i, (n, j) in enumerate(job_of.items())})

    def idle_init(self, renew=False, back_at=None, front_fails=False, timeout=3600, not_ready=None, chat_fails=False,
                  lock_at=None, fronts=None, scr=None, on_give_back=None):
        for v in core.slots().values():
            Path(v["stage"]).mkdir(exist_ok=True)
        ui, built, n, now = mock.Mock(), [], {"guard": 0}, [1_000_000.0]
        checks = self.checks = []
        ui.take_front.side_effect = DeskError("到不了前面") if front_fails else None
        ui.give_back.side_effect = on_give_back
        def guard(idle, t0):
            def check():
                n["guard"] += 1
                if n["guard"] == back_at:
                    raise core.UserBack("使用者回來了")
                if n["guard"] == lock_at:
                    scr["locked"] = True
                    raise core.Locked("螢幕鎖定中")
            return check
        with mock.patch.object(core, "UI", return_value=ui), mock.patch.object(core, "_row", lambda *_: True), mock.patch.object(core, "_show_side", return_value=True), mock.patch.object(core.upload, "ready", lambda ui, ours=False: checks.append(len(built))), \
                mock.patch.object(core, "_draft", return_value=None), mock.patch.object(core, "open_composer"), \
                mock.patch.object(core, "_rows", return_value=[]), mock.patch.object(core, "_to_top"), \
                mock.patch.object(core, "attach"), mock.patch.object(core, "submit", lambda _ui, p, at_desk=False, track=None: built.append(p)), \
                mock.patch.object(core, "_chat_id", side_effect=DeskError("抓不到") if chat_fails else lambda _ui, _seen: f"new-{len(built)}"), \
                mock.patch.object(core.files, "ROOT", Path(self.t.name) / "stage"), mock.patch.object(core, "_guard", guard), \
                mock.patch.object(core, "_not_ready", side_effect=not_ready or (lambda idle: None)), \
                mock.patch("gemcue.ax.front_bundle", side_effect=fronts or (lambda: "com.apple.Terminal")), \
                mock.patch.object(core, "_screen_locked", lambda: (scr or {}).get("locked", False)), \
                mock.patch.object(core, "_until_unlocked", lambda *a: (scr or {}).update(locked=False)), \
                mock.patch.object(core.time, "time", lambda: now[0]), \
                mock.patch.object(core.time, "sleep", lambda x: now.__setitem__(0, now[0] + x)):
            try:
                core.init(3, lambda m: None, timeout, renew, 60)
            finally:
                self.ui = ui
        return built

    def test_init_rebuilds_retired_chats_only(self):
        self.slots(**{"slot-1": None, "slot-2": None, "slot-3": None})
        core._set_slot("slot-2", retired=True, owner="/proj/a")
        self.assertEqual(len(self.idle_init()), 1)
        now = core.slots()
        self.assertEqual([now[f"slot-{i}"]["chat"] for i in (1, 2, 3)], ["c-slot-1", "new-1", "c-slot-3"])
        self.assertFalse(now["slot-2"].get("retired") or now["slot-2"].get("owner"))

    def test_init_looks_for_the_users_attachments_first(self):
        self.assertEqual(len(self.idle_init()), 3)
        self.assertEqual(self.checks, [0, 1, 2])

    def test_idle_init_gives_up_after_three_screen_failures(self):
        with self.assertRaises(DeskError) as e:
            self.idle_init(front_fails=True, timeout=12 * 3600)
        self.assertNotIsInstance(e.exception, core.Timeout)
        self.assertEqual(self.ui.take_front.call_count, 3)

    def test_idle_init_stops_when_hello_sent_but_chat_lost(self):
        with self.assertRaises(DeskError) as e:
            self.idle_init(timeout=12 * 3600, chat_fails=True)
        self.assertTrue(e.exception.sent)
        self.assertEqual(self.ui.take_front.call_count, 1)

    def test_idle_init_resumes_after_user_returns(self):
        self.slots(**{"slot-1": None, "slot-2": None, "slot-3": None})
        built = self.idle_init(renew=True, back_at=4)
        self.assertEqual(len(built), 3)
        self.assertEqual([core.slots()[n]["chat"] for n in ("slot-1", "slot-2", "slot-3")], ["new-1", "new-2", "new-3"])
        self.assertEqual(self.ui.give_back.call_count, 2)

    def test_renew_interrupted_keeps_old_slots(self):
        self.slots(**{"slot-1": None, "slot-2": None, "slot-3": None})
        with self.assertRaises(core.Timeout):
            self.idle_init(renew=True, back_at=4, timeout=0, not_ready=[None, None, None, "使用者在用電腦"])
        have = core.slots()
        self.assertEqual(len(have), 3)
        self.assertEqual((have["slot-1"]["chat"], have["slot-2"]["chat"]), ("new-1", "c-slot-2"))

    def test_idle_init_locked_midway_gives_back_first_app(self):
        scr, calls = {"locked": False}, []
        def not_ready(idle):
            if scr["locked"]:
                scr["locked"] = False
                return "螢幕鎖定中"
            return None
        fronts = iter(["com.apple.Terminal", "com.google.GeminiMacOS"])
        built = self.idle_init(lock_at=2, scr=scr, not_ready=not_ready, fronts=lambda: next(fronts),
                               on_give_back=lambda was: calls.append((was, scr["locked"])))
        self.assertEqual(len(built), 3)
        self.assertEqual(calls[0], ("com.apple.Terminal", False))
        self.assertNotIn(True, [c[1] for c in calls])

    def test_idle_init_done_while_locked_gives_back_after_unlock(self):
        scr = {"locked": False}
        orig = core._make_slots
        def make(*a, **k):
            r = orig(*a, **k)
            scr["locked"] = True
            return r
        with mock.patch.object(core, "_make_slots", make):
            built = self.idle_init(scr=scr)
        self.assertEqual(len(built), 3)
        self.ui.give_back.assert_called_once_with("com.apple.Terminal")
        self.assertFalse(scr["locked"])

    def test_take_front_failure_still_gives_back(self):
        with self.assertRaises(core.Timeout):
            self.idle_init(front_fails=True, timeout=0)
        self.ui.give_back.assert_called_once_with("com.apple.Terminal")

    def test_pending_slot_never_rebuilt(self):
        self.slots(**{"slot-1": "j1"}), self.job("j1", pending=True)
        with mock.patch.object(core, "UI"), mock.patch.object(core, "_row", lambda *_: None), \
                mock.patch.object(core.files, "ROOT", Path(self.t.name) / "stage"), self.assertRaises(Busy):
            core._init_once(1, lambda m: None, 10, False, None, set())

    def test_slot_missed_once_is_not_rebuilt(self):
        self.slots(**{"slot-1": None})
        reads = iter([None, None, True])
        with mock.patch.object(core, "UI"), mock.patch.object(core, "_row", lambda *_: next(reads)), mock.patch.object(core.time, "sleep"), \
                mock.patch.object(core.files, "ROOT", Path(self.t.name) / "stage"), mock.patch.object(core, "_make_slots") as make:
            core._init_once(1, lambda m: None, 10, False, None, set())
        make.assert_not_called()

    def test_init_without_task_mode_says_what_to_do(self):
        with mock.patch.object(core, "UI"), mock.patch.object(core.files, "ROOT", Path(self.t.name) / "stage"), \
                mock.patch.object(core, "open_composer", side_effect=Unavailable("沒有任務模式")), self.assertRaises(Unavailable) as c:
            core.init(3, lambda m: None)
        for word in ("任務", "純文字", "--mode chat", "gemcue config default", "gemcue init"):
            self.assertIn(word, str(c.exception))
        self.assertEqual(core.slots(), {})

    def test_init_remembers_text_only_until_it_succeeds(self):
        with mock.patch.object(core, "UI"), mock.patch.object(core.files, "ROOT", Path(self.t.name) / "stage"), \
                mock.patch.object(core, "open_composer", side_effect=Unavailable("沒有任務模式")), self.assertRaises(Unavailable):
            core.init(3, lambda m: None)
        self.assertIs(core._load("setup.json", {}).get("text_only"), True)
        core._save("slots.json", {f"slot-{i}": {"chat": "c", "job": None} for i in (1, 2, 3)})
        with mock.patch.object(core, "UI"), mock.patch.object(core.files, "ROOT", Path(self.t.name) / "stage"), \
                mock.patch.object(core, "_row", lambda *_: True):
            core.init(3, lambda m: None)
        self.assertFalse(core._load("setup.json", {}).get("text_only"))

    def old_job_in_slot(self, jid, **kw):
        self.slots(**{"slot-1": jid})
        stage = Path(self.t.name) / "slot-1"
        (stage / "sub").mkdir(parents=True)
        (stage / "sub" / "x.txt").write_text("複本")
        self.job(jid, **kw)
        return stage

    def later(self):
        return mock.patch.object(core.time, "time", return_value=time_now() + core.KEEP + 10)

    def test_expired_job_clears_its_reserved_chat(self):
        stage = self.old_job_in_slot("old")
        outside = Path(self.t.name) / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("別處的檔案")
        (stage / "link").symlink_to(outside)
        with self.later():
            core.expire()
        self.assertIsNone(core.load_job("old"))
        self.assertEqual(list(stage.iterdir()), [])
        self.assertIsNone(core.slots()["slot-1"]["job"])
        self.assertTrue((outside / "keep.txt").is_file())

    def test_copies_go_first_and_records_stay(self):
        stage = self.old_job_in_slot("a", reply="回覆")
        self.job("b"), self.job("wait", pending=True)
        for x in (core._stash("b"), core._stash("wait"), core._backup("b")):
            x.mkdir(parents=True)
            (x / "f.txt").write_text("檔案")
        def after(days):
            with mock.patch.object(core.time, "time", return_value=time_now() + days * 86400 + 10):
                core.expire()
        core.set_keep_files(3), after(2)
        self.assertTrue(core._stash("b").is_dir())
        core._save("config.json", {"keep_files": "壞掉"})
        self.assertEqual(core.keep_files(), 1)
        after(2)
        self.assertEqual((core._stash("b").exists(), list(stage.iterdir()), core.slots()["slot-1"]["job"]), (False, [], None))
        self.assertEqual((core.load_job("a")["reply"], core._backup("b").is_dir(), core._stash("wait").is_dir()), ("回覆", True, True))
        after(31)
        self.assertEqual((core.load_job("b"), core._backup("b").exists(), bool(core.load_job("wait"))), (None, False, True))

    def test_expire_leaves_waiting_and_reused_slots(self):
        stage = self.old_job_in_slot("wait", pending=True)
        with self.later():
            core.expire()
        self.assertTrue((stage / "sub" / "x.txt").is_file())
        self.job("gone")
        with self.later():
            core.expire()
        self.assertIsNone(core.load_job("gone"))
        self.assertEqual((core.slots()["slot-1"]["job"], (stage / "sub" / "x.txt").is_file()), ("wait", True))

    def test_expire_waits_for_the_screen_before_dropping_a_slot_job(self):
        stage = self.old_job_in_slot("old")
        with self.later(), core.lock():
            core.expire()
        self.assertTrue(core.load_job("old"))
        self.assertTrue((stage / "sub" / "x.txt").is_file())

    def test_sent_error_carries_job_and_reply_is_kept(self):
        def boom(hold, *a, **kw):
            st = {"id": "abc123"}
            hold += [st, st.get("sent")]
            st["sent"] = 1
            raise DeskError("抓不到對話")
        with mock.patch.object(core, "_run", boom), self.assertRaises(DeskError) as e:
            core.run(prompt="x")
        self.assertEqual((e.exception.job, e.exception.sent), ("abc123", True))
        self.job("r1", reply="上次的回覆")
        res, rc = core.run(resume=True, job="r1")
        self.assertEqual((rc, res["reply"]), (0, "上次的回覆"))
        with mock.patch.object(core, "_here", return_value=False), mock.patch.object(core, "save_job"), \
                self.assertRaises(DeskError):
            core._go(mock.Mock(), {"id": "x", "chat": None})
        with mock.patch.object(core, "_here", return_value=True), mock.patch.object(core, "_chat_id", return_value="c9"), \
                mock.patch.object(core, "save_job"):
            st = {"id": "y", "chat": None}
            core._go(mock.Mock(), st)
            self.assertEqual(st["chat"], "c9")

    def test_unknown_chat_never_says_wait_again(self):
        from gemcue import mcp
        self.job("u1", chat=None, pending=True, sent=5.0, first="開頭", head="開頭")
        seen = [False]
        def wait(st, *a, **kw):
            core._go(mock.Mock(), st)
            self.assertTrue(core.load_job("u1")["pending"])
            return True, "晚到的回覆"
        with mock.patch.object(core, "_wait_chat", wait), mock.patch.object(core, "_here", side_effect=lambda *a: seen[0]), \
                mock.patch.object(core, "_chat_id", return_value="c1"), mock.patch.object(core, "_media_after", return_value={}):
            for go in (lambda: core.run(resume=True, job="u1"), lambda: core.run(resume=True, job="u1"), lambda: core.read("u1")):
                with self.assertRaises(core.ChatUnknown) as c:
                    go()
                e = c.exception
                self.assertEqual((e.code, e.job, e.sent, core.load_job("u1")["pending"]), (1, "u1", True, False))
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                    cli.main_error(e, True)
                res = json.loads(out.getvalue())
                self.assertEqual((res["reason"], res["sent"], res["job"]), ("chat_unknown", True, "u1"))
                self.assertNotIn("gemcue wait", res["error"] + err.getvalue())
                self.assertIn("開頭", res["error"])
                self.assertNotIn("gemcue_wait", mcp._next("gemcue_wait", 1, res))
            with self.assertRaises(core.ChatUnknown) as c:
                with mock.patch.object(core, "_when_free", side_effect=lambda go, *a: core._go(mock.Mock(), core.load_job("u1"))):
                    core.run(prompt="再問", resume=True, job="u1")
            self.assertFalse(c.exception.sent)
            with mock.patch.object(core, "_wait_chat", side_effect=core.NotRunning("沒開")), self.assertRaises(NotRunning):
                core.run(resume=True, job="u1")
            self.assertFalse(core.load_job("u1")["pending"])
            with self.assertRaises(core.NothingPending):
                core.find_job(pending=True)
            seen[0] = True
            res, rc = core.run(resume=True, job="u1")
        self.assertEqual((rc, res["reply"], core.load_job("u1").get("lost"), core.load_job("u1")["chat"]), (0, "晚到的回覆", None, "c1"))
        self.assertEqual(core.read("u1")["reply"], "晚到的回覆")
        for f in ("AGENTS", "SKILL", "guide"):
            for l in ("", ".en", ".ja"):
                self.assertIn("chat_unknown", (Path(core.__file__).parent / f"{f}{l}.md").read_text(encoding="utf-8"), f + l)
        err = DeskError("別的錯")
        err.job, err.sent = "u2", True
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main_error(err, True)
        self.assertIn("gemcue wait --job u2", json.loads(out.getvalue())["error"])
        self.assertIn("gemcue_wait", mcp._next("gemcue_send", 1, {"job": "u2", "sent": True}))

    def test_resume_for_edit_applies(self):
        self.job("e1", folder=tempfile.mkdtemp(), apply=False)
        hold = []
        with mock.patch.object(core, "resolve", side_effect=DeskError("停在這")), self.assertRaises(DeskError):
            core._run(hold, prompt="改", resume=True, job="e1", kind="edit")
        self.assertTrue(hold[0]["apply"])

    def test_resume_failing_before_submit_is_not_sent(self):
        self.job("p1", sent=100.0, reply="舊答案")
        for err in (core.Unavailable("模型不能用"), Busy("排隊")):
            with mock.patch.object(core, "resolve", side_effect=err), self.assertRaises(DeskError) as e:
                core.run(prompt="第二題", resume=True, job="p1")
            self.assertFalse(e.exception.sent)

    def test_orphaned_job_collects_from_stash(self):
        folder = Path(tempfile.mkdtemp())
        stash = core._stash("o1"); stash.mkdir(parents=True)
        (stash / "report.md").write_text("結果")
        self.slots(**{"slot-1": "other"})
        self.job("o1", pending=False, orphaned=True, folder=str(folder), stage=str(Path(self.t.name) / "gone"),
                 slot="slot-1", reply="做完了", before={}, apply=False, source={})
        self.assertIn("還沒拿", core.describe(core.load_job("o1")))
        self.assertEqual(core.find_job(pending=True)["id"], "o1")
        res, rc = core.run(resume=True, job="o1")
        self.assertEqual((rc, res["reply"], (folder / "report.md").read_text()), (0, "做完了", "結果"))
        self.assertNotIn("orphaned", core.load_job("o1"))

    def test_clean_keeps_orphaned(self):
        self.job("o2", pending=False, orphaned=True), self.job("c2", pending=False)
        self.assertEqual(core.clean(), 1)
        self.assertIsNotNone(core.load_job("o2"))

    def test_disk_full_after_send_is_code_1(self):
        def boom(hold, *a, **kw):
            st = {"id": "d5"}
            hold += [st, None]
            st["sent"] = 1
            raise OSError(28, "No space left on device")
        with mock.patch.object(core, "_run", boom), self.assertRaises(DeskError) as e:
            core.run(prompt="x")
        self.assertEqual((type(e.exception), e.exception.code, e.exception.sent, e.exception.job), (DeskError, 1, True, "d5"))

    def test_dead_sender_is_reaped(self):
        d = Path(tempfile.mkdtemp())
        self.slots(**{"slot-1": "dead"})
        core._save("slots.json", {"slot-1": {**core.slots()["slot-1"], "stage": str(d)}})
        self.job("dead", pending=True, pid=999999, folder="/src")
        core._reap(core.slots()["slot-1"])
        self.assertTrue(core.load_job("dead")["pending"])
        (d / files.DONE).write_text(f"做完了，見 {d}/a.txt")
        core._reap(core.slots()["slot-1"])
        j = core.load_job("dead")
        self.assertEqual((j["pending"], j["reply"]), (False, "做完了，見 /src/a.txt"))

    def test_clean_only_here_unless_all(self):
        self.job("mine"), self.job("theirs", cwd="/elsewhere"), self.job("waiting", pending=True)
        self.assertEqual(core.clean(), 1)
        self.assertEqual({j["id"] for j in core.jobs()}, {"theirs", "waiting"})
        self.assertEqual(core.clean(everything=True), 2)

    def test_old_jobs_expire_from_last_use(self):
        self.job("old", started=1)
        core.expire()
        self.assertTrue(core.load_job("old"))
        with mock.patch.object(core.time, "time", return_value=time_now() + core.KEEP + 10):
            core.expire()
        self.assertIsNone(core.load_job("old"))

    def test_read_returns_saved_reply(self):
        self.job("r2", reply="存著的回覆"), self.job("w", pending=True)
        self.assertEqual(core.read("r2")["reply"], "存著的回覆")
        with self.assertRaises(UsageError):
            core.read("w")
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_read(["r2", "--json"]), 0)
        self.assertIn('"reply": "存著的回覆"', out.getvalue())

    def take(self, cwd="/proj/a", replies=0, last=None):
        st, ui = {"cwd": cwd}, mock.Mock(**{"by_id.return_value": None, "all.return_value": [0] * replies, "label.return_value": last or ""})
        with mock.patch.object(core, "_row", lambda *_: True), mock.patch.object(core, "_go"):
            core._take_slot(ui, st)
        return st["slot"]

    def test_park_and_revive(self):
        self.job("a"), self.job("b")
        self.slots(**{"slot-1": "a"})
        stage = Path(self.t.name) / "slot-1"
        (stage / "sub").mkdir(parents=True)
        (stage / "sub" / "x.txt").write_text("a 的檔案")
        core._park("slot-1")
        self.assertEqual(list(stage.iterdir()), [])
        self.assertIsNone(core.slots()["slot-1"]["job"])
        self.assertEqual((core._stash("a") / "sub" / "x.txt").read_text(), "a 的檔案")
        (stage / "y.txt").write_text("b 的檔案")
        core._set_slot("slot-1", job="b")
        core._park("slot-1")
        files.unstash(core._stash("a"), stage)
        self.assertEqual((stage / "sub" / "x.txt").read_text(), "a 的檔案")
        self.assertFalse((stage / "y.txt").exists())
        self.assertFalse(core._stash("a").exists())
        self.assertEqual((core._stash("b") / "y.txt").read_text(), "b 的檔案")
        core.clean("b")
        self.assertFalse(core._stash("b").exists())

    def test_park_without_record_just_clears(self):
        self.slots(**{"slot-1": "gone"})
        stage = Path(self.t.name) / "slot-1"
        stage.mkdir()
        (stage / "z.txt").write_text("沒有紀錄的件")
        core._park("slot-1")
        self.assertEqual(list(stage.iterdir()), [])
        self.assertFalse(core._stash("gone").exists())

    def test_take_slot(self):
        with self.assertRaises(NotReady):
            self.take()
        self.job("a"), self.job("b", True)
        self.slots(s1="a", s2="b", s3=None)
        self.assertEqual(self.take(), "s3")
        self.slots(s1="a", s2="b")
        self.assertEqual(self.take(), "s1")
        self.slots(s2="b")
        with self.assertRaises(Busy) as e:
            self.take()
        self.assertNotIsInstance(e.exception, Stuck)
        with mock.patch.object(core, "_alive", lambda _: False), self.assertRaises(Stuck):
            self.take()

    def test_late_model_menu_not_pressed_twice(self):
        t0, presses = time.monotonic(), []
        menu = [mock.Mock(name="m1"), mock.Mock(name="m2")]
        ui = mock.MagicMock()
        ui.buttons.side_effect = lambda: menu if time.monotonic() - t0 > 1.8 else []
        ui.label.side_effect = lambda b: {id(menu[0]): "4 Neon", id(menu[1]): "4 Carbon"}.get(id(b), "x")
        ui.press.side_effect = lambda *a, **k: presses.append(time.monotonic())
        ui.wait.side_effect = lambda fn, timeout, what, every=0.3: core.UI.wait(mock.Mock(), fn, timeout, what, every)
        with mock.patch.object(core, "_selector", lambda _: object()):
            btns, _ = core._open_menu(ui)
        self.assertEqual(len(presses), 1)
        self.assertEqual(len(btns), 2)

    def test_model_already_chosen_skips_menu(self):
        ui = mock.MagicMock()
        with mock.patch.object(core, "_current", lambda _: "Neon 高"), \
             mock.patch.object(core, "_open_menu", side_effect=AssertionError("不該開選單")):
            self.assertEqual(core.select_model(ui, "Neon"), "Neon")
            core._save("tops.json", {"chat strongest": "4 Neon"})
            self.assertEqual(core.select_model(ui, "strongest"), "4 Neon")
        with mock.patch.object(core, "_current", lambda _: "4 Carbon"), \
             mock.patch.object(core, "_open_menu", side_effect=RuntimeError("開了選單")):
            for want in ("strongest", "4", "Neon"):
                with self.assertRaises(RuntimeError):
                    core.select_model(ui, want)

    def test_slot_belongs_to_one_line(self):
        self.job("a"), self.job("b")
        self.slots(s1="a", s2="b")
        first = self.take("/proj/a")
        self.assertEqual(core.slots()[first]["owner"], str(Path("/proj/a").resolve()))
        self.assertEqual(self.take("/proj/a"), first)
        other = self.take("/proj/b")
        self.assertNotEqual(other, first)
        self.assertEqual(self.take("/proj/a"), first)
        with self.assertRaises(NotReady):
            self.take("/proj/c")
        core._set_slot(first, job="p")
        self.job("p", True)
        with self.assertRaises(Busy):
            self.take("/proj/a")

    def test_owner_is_git_root(self):
        root = Path(self.t.name) / "repo"
        (root / ".git").mkdir(parents=True)
        (root / "src" / "x").mkdir(parents=True)
        self.assertEqual(core._owner(root / "src" / "x"), str(root.resolve()))
        self.assertEqual(core._owner(self.t.name), str(Path(self.t.name).resolve()))

    def test_user_took_slot_is_retired(self):
        self.job("a"), self.job("b")
        self.slots(s1="a", s2="b")
        first = self.take("/proj/a")
        core._set_slot(first, replies=3, head="請審查登入頁")
        got = self.take("/proj/a", replies=5, last="幫我順便看一下這段")
        self.assertNotEqual(got, first)
        self.assertTrue(core.slots()[first]["retired"])
        with self.assertRaises(NotReady):
            self.take("/proj/b")

    def test_deleted_project_gives_its_chat_back(self):
        self.job("a"), self.job("b"), self.job("p", True)
        self.slots(s1="a", s2="b")
        self.t.name = str(Path(self.t.name).resolve())
        old, live = Path(self.t.name) / "old", Path(self.t.name) / "live"
        old.mkdir(), live.mkdir()
        first, second = self.take(old), self.take(live)
        with self.assertRaises(NotReady):
            self.take("/proj/new")
        old.rmdir()
        core._set_slot(first, job="p")
        with self.assertRaises(NotReady):
            self.take("/proj/new")
        core._set_slot(first, job="a")
        self.assertEqual(self.take("/proj/new"), first)
        self.assertEqual(core.slots()[second]["owner"], str(live.resolve()))
        self.assertFalse(GONE("/Volumes/沒接上的硬碟/專案"))
        with mock.patch.object(core.os, "stat", side_effect=PermissionError("沒有權限")):
            self.assertFalse(GONE(str(old)))
        with mock.patch.object(core.os, "listdir", side_effect=PermissionError("沒有權限")):
            self.assertFalse(GONE(str(old)))

    def test_release_by_hand(self):
        self.job("a"), self.job("p", True)
        self.slots(s1="a")
        live = Path(self.t.name) / "live"
        live.mkdir()
        name = self.take(live)
        core._set_slot(name, job="p")
        with self.assertRaises(Busy):
            core.release(live)
        core._set_slot(name, job="a")
        self.assertEqual((core.release(Path(self.t.name)), core.release(live)), ([], [name]))
        self.assertIsNone(core.slots()[name]["owner"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.cmd_release(["--list", "--json"])
        self.assertEqual(json.loads(out.getvalue())["chats"][0]["project"], None)

    def test_no_spare_chat_says_how(self):
        self.job("a"), self.job("b")
        self.slots(s1="a", s2="b")
        core._set_slot(self.take("/proj/a"), retired=True)
        self.take("/proj/b")
        with self.assertRaises(NotReady) as c:
            self.take("/proj/c")
        self.assertEqual((c.exception.code, c.exception.reason), (3, "no_spare_chat"))
        self.assertIn("--slots 2", str(c.exception))
        from gemcue import mcp
        self.assertNotIn("gemcue_doctor", mcp._next("gemcue_send", 3, {"reason": "no_spare_chat"}))

    def test_more_replies_alone_is_not_user(self):
        self.job("a"), self.job("b")
        self.slots(s1="a", s2="b")
        first = self.take("/proj/a")
        core._set_slot(first, replies=3, head="請審查登入頁")
        self.assertEqual(self.take("/proj/a", replies=9, last="請 審查登入頁，結果存成 r.md"), first)
        self.assertFalse(core.slots()[first].get("retired"))
        core._set_slot(first, sending="看第二份報告")
        self.assertEqual(self.take("/proj/a", last="看第二份報告，列出問題"), first)
        self.assertEqual(self.take("/proj/a", last="看第二份報告，列…"), first)
        self.assertFalse(core._starts("看第二…", "看第二份報告，列出問題"))
        core._set_slot(first, head=None, sending=None)
        self.assertEqual(self.take("/proj/a", replies=9, last="別的"), first)

    def test_clean_keeps_pending(self):
        self.job("a"), self.job("b", True)
        self.slots(s1="a", s2="b")
        for n in ("s1", "s2"):
            (Path(self.t.name) / n).mkdir()
            (Path(self.t.name) / n / "f").write_text("x")
        self.assertEqual(core.clean(), 1)
        self.assertEqual([(Path(self.t.name) / n / "f").exists() for n in ("s1", "s2")], [False, True])
        self.assertEqual(core.clean("b"), 1)
        self.assertEqual((core.jobs(), core.slots()["s2"]["job"]), ([], None))

    def test_queue_gives_up_after_limit(self):
        calls = []

        def fn():
            calls.append(1)
            raise Busy("使用者正在用 Gemini")
        with mock.patch.object(core.time, "sleep"), mock.patch.object(core.time, "monotonic", side_effect=range(0, 100, 4)), self.assertRaises(Busy):
            core._when_free(fn, 10, lambda _: None)
        self.assertGreater(len(calls), 1)

    CARD = ["Run the requested shell command.", "Command", "ls | wc -l", "Review risks"]

    def test_known_card(self):
        self.assertEqual(core.known_card(self.CARD), ("command", "ls | wc -l"))
        stage = Path("/Users/x/Gemcue/slot-1")
        allow = next(iter(core.names("CONNECTED_FOLDERS_ADD_FOLDER_MESSAGE")))
        self.assertEqual(core.known_card([f"要允許 Gemini 存取「{stage}」中的檔案嗎？ {allow}"], stage), ("folder", str(stage)))
        self.assertIsNone(core.known_card([f"要允許 Gemini 存取「/Users/x/Documents」中的檔案嗎？ {allow}"], stage))
        self.assertIsNone(core.known_card(["Send this message to Pat?", "Hi"]))
        with mock.patch.object(core, "names", lambda *k: {"Gemini 必須從 Python 官方 Package Repository (PyPI) 下載套件。"} if "INLINE_CONFIRMATION_PYTHON_PACKAGE_DOWNLOAD_BODY" in k else set()):
            self.assertEqual(core.known_card(["Gemini 必須從 Python 官方 Package Repository (PyPI) 下載套件。", "系統只會詢問一次。"])[0], "python_packages")

    def test_answer_card(self):
        ui = mock.MagicMock()
        for confirm, texts, answer, pressed, ret in (("auto", self.CARD, None, "yes", True), ("ask", self.CARD, None, None, False),
                                                     ("auto", ["Buy this?"], None, None, False), ("auto", ["Buy this?"], "deny", "no", True),
                                                     ("ask", self.CARD, "allow", "yes", True)):
            ui.press.reset_mock()
            st = {"id": "a", "pending": True, "started": 1}
            with mock.patch.object(core, "_card", lambda _: ("yes", "no", texts)), mock.patch.object(core.time, "sleep"), \
                    mock.patch.object(core, "config", lambda: {"confirm": confirm}):
                self.assertIs(core._answer_card(ui, st, lambda _: None, answer), ret)
            self.assertEqual(ui.press.call_args and ui.press.call_args[0][0], pressed)
            self.assertEqual((bool(st.get("approved")), "asking" in st), (ret, not ret))


class AgentsMd(unittest.TestCase):
    def run_(self, *argv):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_agents_md(list(argv)), 0)
        return out.getvalue()

    def test_write_rerun_remove(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
            Path("AGENTS.md").write_text("# 專案\n\n原有內容\n")
            self.run_("--write")
            self.run_("--write")
            text = Path("AGENTS.md").read_text()
            self.assertEqual(text.count(cli.MARK[0]), 1)
            self.assertTrue(text.startswith("# 專案\n\n原有內容\n\n"))
            self.run_("--remove")
            self.assertEqual(Path("AGENTS.md").read_text(), "# 專案\n\n原有內容\n")

    def test_only_the_gemcue_part_is_saved(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
            Path("AGENTS.md").write_text(f"# 專案\n\n原有內容\n\n{cli.MARK[0]}\n舊版的說明\n{cli.MARK[1]}\n", encoding="utf-8")
            kept = Path(json.loads(self.run_("--write", "--json"))["kept"])
            self.assertEqual(kept.read_text(encoding="utf-8"), f"{cli.MARK[0]}\n舊版的說明\n{cli.MARK[1]}")
            self.assertNotIn("kept", json.loads(self.run_("--remove", "--json")))

    def test_print_only_by_default(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
            out = self.run_()
            self.assertIn(cli.MARK[0], out)
            self.assertFalse(Path("AGENTS.md").exists())

    def test_new_file_removed_when_empty(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
            self.run_("--target", "copilot", "--write")
            p = Path(".github/copilot-instructions.md")
            self.assertTrue(p.read_text().startswith(cli.MARK[0]))
            self.run_("--target", "copilot", "--remove")
            self.assertFalse(p.exists())

    def test_broken_markers_refused(self):
        for body in (f"前\n{cli.MARK[0]}\n半段\n", f"{cli.MARK[1]}\n{cli.MARK[0]}\n"):
            with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
                Path("AGENTS.md").write_text(body, encoding="utf-8")
                with self.assertRaises(UsageError):
                    cli.cmd_agents_md(["--write"])
                self.assertEqual(Path("AGENTS.md").read_text(encoding="utf-8"), body)

    def test_gemini_target_and_json(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
            r = json.loads(self.run_("--target", "gemini", "--write", "--json"))
            self.assertEqual((r["schema"], r["action"]), (cli.SCHEMA, "written"))
            self.assertTrue(Path("GEMINI.md").read_text(encoding="utf-8").startswith(cli.MARK[0]))

    def test_cursor_rule_has_frontmatter(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d):
            self.run_("--target", "cursor", "--write")
            self.assertTrue(Path(".cursor/rules/gemcue.mdc").read_text().startswith("---\ndescription:"))


class HereOnly(unittest.TestCase):
    def test_other_project_hidden(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as here, contextlib.chdir(here), \
                mock.patch.object(core, "STATE", Path(d)), mock.patch.dict(os.environ, {"GEMCUE_HERE_ONLY": "1"}):
            (Path(d) / "jobs").mkdir()
            (Path(d) / "jobs/abc123.json").write_text(json.dumps({"id": "abc123", "cwd": "/別的專案", "started": time.time(), "pending": True, "chat": "c"}))
            with self.assertRaises(UsageError) as c:
                core.find_job("abc123")
            self.assertNotIn("別的專案", str(c.exception))
            with self.assertRaises(UsageError):
                core.find_job(pending=True)


class TaskNotice(unittest.TestCase):
    def run_submit(self, after, pages=2, **more):
        ui, box, left = mock.MagicMock(), {"v": ""}, [pages]
        ui.active.return_value = True
        ui.set.side_effect = lambda e, k, v: box.update(v=v) or 0
        ui.wait.side_effect = lambda fn, *a, **k: fn()
        ui.attr.side_effect = lambda e, k: box["v"] if k == "AXValue" else True
        ui.by_id.side_effect = lambda i: mock.sentinel.send if i == "send_button" else None
        def consent(_):
            left[0] -= 1
            if left[0] < 0 and after is None:
                box["v"] = ""
            return left[0] >= 0
        said = []
        with mock.patch.object(core, "_task_notice", consent), mock.patch.object(core, "_textarea", lambda _: mock.sentinel.ta), mock.patch.object(core, "media", return_value={}), \
             mock.patch.object(core, "_mark_draft") as mark, mock.patch.object(core.time, "sleep"), mock.patch.object(ax, "screen_locked", return_value=False), \
             mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 1).__next__):
            try:
                core.submit(ui, "hi", at_desk=True, track={"log": said.append, **more})
                err = None
            except DeskError as e:
                err = e
        return err, ui, box["v"], said, mark

    def test_accepted_goes_on_without_sending_again(self):
        err, ui, _, said, mark = self.run_submit(None)
        self.assertIsNone(err)
        self.assertEqual(ui.press.call_count, 1)
        self.assertEqual(len(said), 1)
        mark.assert_called_with(None)

    def test_declined_leaves_plain_text(self):
        err, ui, value, _, _ = self.run_submit("hi")
        self.assertIsInstance(err, errors.Declined)
        self.assertEqual((err.code, ui.press.call_count, value), (5, 1, ""))

    def test_gives_up_when_nobody_answers(self):
        err, ui, value, _, mark = self.run_submit("hi", pages=5000)
        self.assertIsInstance(err, errors.NoticeOpen)
        self.assertEqual((err.code, err.sent), (3, True))
        self.assertEqual((ui.press.call_count, value), (1, "hi"))
        mark.assert_called_once_with("hi")

    def test_nobody_there_reports_at_once(self):
        err, _, _, _, _ = self.run_submit("hi", pages=3, notice_wait=0)
        self.assertIsInstance(err, NotReady)

    def test_found_by_geminis_own_text(self):
        ui = mock.MagicMock()
        ui.label.side_effect = lambda e: e
        ui.all.side_effect = lambda pred: [e for e in ("新對話", "Hand off tasks to Gemini") if pred(e)]
        with mock.patch.object(core, "names", return_value={"將任務交給 Gemini", "Hand off tasks to Gemini"}):
            self.assertTrue(core._task_notice(ui))
        with mock.patch.object(core, "names", return_value=set()):
            self.assertFalse(core._task_notice(ui))


class FolderAccess(unittest.TestCase):
    def attach(self, path):
        stage, pressed = Path("/Users/me/Gemcue/slot-1"), []
        ui = mock.MagicMock()
        ui.by_id.side_effect = lambda i: "ALLOW" if i == "action-button-1" and not pressed else None
        ui.label.side_effect = lambda e: "允許" if e == "ALLOW" else ""
        ui.texts.return_value = [f"要允許 Gemini 存取 {path} 嗎？"]
        ui.button.side_effect = lambda n: "CHIP" if pressed and stage.name in n else None
        ui.wait.side_effect = lambda fn, *a, **k: fn()
        ui.press.side_effect = lambda e, *a, **k: pressed.append(e)
        with mock.patch.object(core, "names", lambda *k: {"允許"} if "CONNECTED_FOLDERS_ALLOW_BUTTON" in k else {"移除"}), mock.patch.object(core.time, "sleep"):
            self.assertIs(core.attach(ui, stage), True)
        return pressed

    def test_allow_is_pressed_for_our_folder(self):
        self.assertEqual(self.attach("/Users/me/Gemcue/slot-1"), ["ALLOW"])

    def test_other_folder_is_not_allowed(self):
        with self.assertRaises(DeskError):
            self.attach("/Users/me/Documents")

    def test_no_name_is_defined_twice(self):
        import ast
        for f in sorted(Path(core.__file__).parent.rglob("*.py")):
            for scope in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(scope, (ast.Module, ast.ClassDef)):
                    names = [n.name for n in scope.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.decorator_list]
                    self.assertEqual(sorted(names), sorted(set(names)), f"{f.name} {getattr(scope, 'name', '')}")


class HistoryOff(unittest.TestCase):
    def test_stops_before_sending(self):
        for task in (True, False):
            for off in (True, False):
                ui = mock.MagicMock()
                ui.button.side_effect = lambda n: mock.sentinel.b if off or "new" in n else None
                table = {"SIDEBAR_NEW_CHAT_TITLE": {"new"}}
                with mock.patch.object(core, "names", lambda *k: table.get(k[0], {"history"})), mock.patch.object(core, "_hands_off"), mock.patch.object(core.time, "sleep"):
                    if off:
                        with self.assertRaises(errors.HistoryOff) as e:
                            core.open_composer(ui, task)
                        self.assertEqual((e.exception.code, e.exception.reason, ui.press.call_count), (3, "history_off", 0))
                    else:
                        core.open_composer(ui, task)
                        self.assertEqual(ui.press.call_count, 2)


class Refusals(unittest.TestCase):
    SEEN = ("我只是個語言模型，這件事幫不上忙。", "我只是個語言模型，沒有必要的相關資訊或能力，所以幫不上忙。", "我是語言模型，這件事超出我的能力範圍了。",
            "我只是文字型 AI，這件事無法幫忙。", "我只是個語言模型，對這個內容無法了解或回應，所以無法幫上忙。",
            "I'm just a language model, so I can't help you with that.", "I'm a text-based AI and that is outside of my capabilities.",
            "私は言語モデルとして設計されているため、お手伝いできません。")
    ANSWERS = ("語言模型無法連上網路，所以不知道今天的天氣。", "這段程式超出範圍會丟錯，跟語言模型無關。", "台灣最高的山是玉山主峰，海拔高度為 3,952 公尺。", "我是 Google 訓練的大型語言模型。", "大型語言模型是用大量文字訓練出來的系統。", "這個函式無法處理空字串。",
               "I'm a large language model, trained by Google.", "You can't call this function twice.", "", None,
               "語言模型無法保證每次輸出相同。" + "如果需要固定的結果，可以把溫度調到零，並固定亂數種子與版本。" * 6)

    def test_told_apart_from_answers(self):
        for t in self.SEEN:
            self.assertTrue(core.refused(t), t)
        for t in self.ANSWERS:
            self.assertFalse(core.refused(t), t)

    def test_sandbox_is_named(self):
        inside, outside = str(core.STATE / "lock"), "/Users/someone/project/a.md"
        self.assertIsNone(core.sandboxed(PermissionError(errno.EACCES, "Permission denied", inside)))
        self.assertIsNone(core.sandboxed(PermissionError(errno.EPERM, "Operation not permitted", outside)))
        self.assertIsNone(core.sandboxed(OSError("磁碟滿")))
        e = core.sandboxed(PermissionError(errno.EPERM, "Operation not permitted", inside))
        self.assertEqual((e.code, e.reason), (3, "sandboxed"))
        out = io.StringIO()
        with mock.patch.object(core, "settle", side_effect=PermissionError(errno.EPERM, "Operation not permitted", inside)), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as x:
            cli.main(["-p", "x", "--mode", "chat", "--for", "quick", "--json"])
        self.assertEqual((x.exception.code, json.loads(out.getvalue())["reason"]), (3, "sandboxed"))

    def test_empty_reply_is_not_success(self):
        none = {"images": 0, "files": 0, "audio": 0, "fetched": {}}
        for reply, att, extra, code in (("", none, {}, 8), ("  \n", none, {}, 8), ("好了", none, {}, 0), ("", none, {"created": ["a.md"]}, 0),
                                        ("", {**none, "images": 1}, {}, 7), ("", None, {}, 0)):
            res = {"status": "ok", "reply": reply, **extra}
            self.assertEqual(core._media_code({"id": "a1", "reply": reply, "attachments": att, "media_before": none}, res), code, (reply, att, extra))
            self.assertEqual(res.get("reason") == "empty_reply", code == 8)
        self.assertIn("-c --job a1", res.get("error") or core.T("-c --job a1", "-c --job a1", "-c --job a1"))

    def test_questions_about_ai_are_not_judged(self):
        self.assertTrue(core.refused(self.SEEN[0], "台灣最高的山是哪一座"))
        for asked in ("解釋什麼是語言模型", "你是 AI 嗎", "What can a language model not do?"):
            self.assertFalse(core.refused(self.SEEN[0], asked), asked)
        self.assertTrue(core.refused(self.SEEN[0], "check MAIN and email"))

    def test_exit_code(self):
        for extra, code in (({}, 8), ({"created": ["a.txt"]}, 0)):
            res = {"status": "ok", "reply": self.SEEN[0], **extra}
            self.assertEqual(core._media_code({"reply": self.SEEN[0]}, res), code)
            self.assertEqual((res["status"], "error" in res), ("refused", True) if code else ("ok", False))
            self.assertEqual(res["reply"], self.SEEN[0])
        with mock.patch.object(core, "refused", side_effect=AssertionError):
            self.assertEqual(core._media_code({"reply": "x", "attachments": {"images": 1, "files": 0, "audio": 0, "fetched": {}}, "id": "a"}, {"job": "a"}), 7)

    def test_mcp_says_ask_again(self):
        from gemcue import mcp
        self.assertIn("task", mcp._next("gemcue_send", 8, {"status": "refused", "job": "a", "sent": True}))


class ModelFromTheMenuBar(unittest.TestCase):
    CHAT = ["自動", "Helium", "Helium 中等", "Helium 高", "Neon", "Neon 中等", "Neon 高"]

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.now = [1_000_000.0]
        for p in (mock.patch.object(core, "STATE", Path(self.t.name) / "state"), mock.patch.object(core.time, "sleep", lambda s: self.now.__setitem__(0, self.now[0] + s)), mock.patch.object(core.time, "time", lambda: self.now[0]),
                  mock.patch.object(core, "names", lambda k, *a: {k}), mock.patch.object(core, "_current", lambda ui: ui.ring[ui.at]), mock.patch.object(core, "_selector", lambda ui: "鈕"),
                  mock.patch.object(core, "_open_menu", side_effect=AssertionError("開了選單"))):
            p.start()
            self.addCleanup(p.stop)
        core._save("models.json", {"Helium": True, "Neon": True})
        core._save("efforts.json", {"medium": "中等", "high": "高"})
        core._save("tops.json", {"chat strongest": "Neon", "task strongest": "Neon", "chat fastest": "Helium"})

    class UI:
        def __init__(self, ring, at, moves=True):
            self.ring, self.at, self.moves, self.did, self.busy = ring, ring.index(at), moves, [], False

        def menu_item(self, titles): return {"MENU_NEXT_MODEL": 1, "MENU_PREVIOUS_MODEL": -1}[next(iter(titles))]
        def attr(self, e, name): return True
        def active(self): return self.busy
        def fresh(self): pass

        def press(self, step, what):
            self.did.append(step)
            self.at = (self.at + step * self.moves) % len(self.ring)

    def choose(self, ui, model, effort, chat=True, **more):
        core._choose(ui, model, effort, {}, chat=chat, **more)
        return ui.ring[ui.at]

    def test_goes_round_once_then_takes_the_short_way(self):
        ui = self.UI(self.CHAT, "自動")
        self.assertEqual(self.choose(ui, "strongest", "high"), "Neon 高")
        self.assertEqual(ui.did, [1] * 7 + [-1])
        self.assertEqual(sorted(core._load("ring.json", {})["chat"]), sorted(self.CHAT))
        for model, effort, want, did in (("Helium", "low", "Helium", [1, 1]), ("neon", "medium", "Neon 中等", [-1, -1, -1]), (None, "low", "Neon", [-1]), ("fastest", "high", "Helium 高", [-1]), ("Neon", None, "Neon 高", [1, 1, 1])):
            ui.did.clear()
            self.assertEqual((self.choose(ui, model, effort), ui.did), (want, did), (model, effort))

    def test_any_starting_point_works(self):
        for at in self.CHAT:
            for model, effort, want in (("Neon", "low", "Neon"), ("Helium", "high", "Helium 高"), ("strongest", "medium", "Neon 中等")):
                core._save("ring.json", {})
                self.assertEqual(self.choose(self.UI(self.CHAT, at), model, effort), want, (at, want))

    def test_written_level_wins_over_the_position(self):
        ring = ["自動", "Neon", "Neon 高", "Neon 中等"]
        ui = self.UI(ring, "自動")
        self.assertEqual([self.choose(ui, "Neon", e) for e in ("medium", "high", "low")], ["Neon 中等", "Neon 高", "Neon"])
        self.assertEqual([core._level(True, x) for x in ring], [None, "low", "high", "medium"])
        core._save("efforts.json", {"high": "高"})
        self.assertIsNone(core._at(ring[1:], "medium"))

    def test_missing_model_is_looked_for_again_the_next_day(self):
        core._save("ring.json", {"chat": self.CHAT[:4], "chat at": self.now[0]})
        ui = self.UI(self.CHAT, "自動")
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(ui, "Neon", "high")
        self.assertEqual(ui.did, [])
        self.now[0] += 90000
        self.assertEqual(self.choose(ui, "Neon", "high"), "Neon 高")

    def test_task_mode_has_models_only(self):
        ui = self.UI(["Neon", "Helium"], "Helium")
        self.assertEqual(self.choose(ui, "strongest", None, chat=False), "Neon")
        self.assertIsNone(core._level(False, "Neon"))
        core._save("ring.json", {"chat": self.CHAT})
        self.assertEqual((core._level(True, "Neon"), core._level(True, "Neon 高"), core._level(True, "自動")), ("low", "high", None))

    def test_other_languages_write_every_level(self):
        core._save("efforts.json", {"high": "High"})
        ring = ["Auto", "Helium Low", "Helium Medium", "Helium High", "Neon Low", "Neon Medium", "Neon High"]
        self.assertEqual(self.choose(self.UI(ring, "Helium High"), "Neon", "low"), "Neon Low")

    def test_changed_order_is_learned_again(self):
        core._save("ring.json", {"chat": self.CHAT})
        new = ["自動", "Neon", "Neon 中等", "Neon 高", "Zinc", "Zinc 中等", "Zinc 高"]
        ui = self.UI(new, "自動")
        self.assertEqual(self.choose(ui, "Neon", "high"), "Neon 高")

    def test_falls_back_to_the_menu(self):
        core._save("tops.json", {})
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(self.UI(["Helium", "Neon"], "Helium"), "strongest", None, chat=False)
        ui = self.UI(["Neon"], "Neon", moves=False)
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(ui, "Helium", "high")
        self.assertEqual(ui.did, [1])
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(ui, "Helium", "high")
        self.assertEqual(ui.did, [1])
        self.now[0] += 90000
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(ui, "Helium", "high")
        self.assertEqual(ui.did, [1, 1])

    def test_level_only_never_leaves_the_model(self):
        ui = self.UI(self.CHAT, "Helium")
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(ui, None, "high")
        self.assertEqual(ui.did, [])
        core._save("ring.json", {"chat": self.CHAT})
        new = ["自動", "Helium", "Neon", "Neon 中等", "Neon 高"]
        ui = self.UI(new, "Helium")
        with self.assertRaisesRegex(AssertionError, "開了選單"):
            self.choose(ui, None, "high")
        self.assertEqual((ui.ring[ui.at], ui.did), ("Helium", [1, -1]))
        core._save("ring.json", {"chat": ["自動", "Neon", "Neon 中等", "Neon 高"]})
        ui = self.UI(["自動", "Neon", "Neon 中等", "Neon 高"], "Neon 高")
        self.assertEqual((self.choose(ui, None, "low"), ui.did), ("Neon", [-1, -1]))

    def test_goes_back_when_stopped_halfway(self):
        for jam, where in ((None, "Helium"), ("回不去", None)):
            core._save("ring.json", {})
            ui = self.UI(self.CHAT, "Helium")
            press = ui.press

            def stuck(step, what):
                if not (ui.at == 4 and (step > 0 or jam)):
                    press(step, what)
            ui.press = stuck
            if jam:
                with self.assertRaises(errors.Unavailable) as e:
                    self.choose(ui, "Neon", "high", given=("effort",))
                self.assertIn("沒有送出", str(e.exception))
                with self.assertRaisesRegex(AssertionError, "開了選單"):
                    self.choose(ui, "Neon", "high")
            else:
                with self.assertRaisesRegex(AssertionError, "開了選單"):
                    self.choose(ui, "Neon", "high")
                self.assertEqual(ui.ring[ui.at], where)

    def test_free_account_is_never_pressed(self):
        core._save("efforts.json", {})
        for models, chat in (({}, {}), ({"自動": True, "Helium": True}, {"自動": True}), ({"自動": True, "Helium": True}, {"自動": True, "Helium": False})):
            core._save("models.json", models)
            core._save("chat_models.json", chat)
            for mode in (True, False):
                ui = self.UI(self.CHAT, "自動")
                core._cycle(ui, "Neon", "high", mode)
                self.assertEqual(ui.did, [], (models, mode))
        core._save("chat_models.json", {"Helium": True, "Neon": True})
        core._cycle(ui, "Neon", "high", True)
        self.assertEqual(ui.ring[ui.at], "Neon 高")

    def test_stops_when_the_user_comes_back(self):
        ui = self.UI(self.CHAT, "自動")
        ui.busy = True
        with self.assertRaises(core.Busy):
            self.choose(ui, "Neon", "high")
        self.assertEqual(ui.did, [])


class ChatFiles(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root, self.clk = Path(self.t.name).resolve(), [100000.0]
        names = lambda *a: {"ATTACHMENT_PREVIEW_OPEN": {"預覽附件"}, "CHAT_INPUT_REMOVE_ATTACHMENT": {"移除附件"}, "UNIFIED_TOOL_PICKER_ATTACH": {"附加"}, "UNIFIED_TOOL_PICKER_FILES": {"檔案"},
                            "CHAT_INPUT_UPLOAD_FAILED_TERMINAL": {"無法上傳這個檔案"}}.get(a[0], {"OFF"} if "_OFF_" in a[0] else {"X"})
        for p in (mock.patch.object(core, "STATE", self.root / "state"), mock.patch.object(files, "ROOT", self.root / "Gemcue"), mock.patch.object(core, "names", names),
                  mock.patch.object(core.time, "sleep", lambda x: self.clk.__setitem__(0, self.clk[0] + x)), mock.patch.object(core.time, "monotonic", lambda: self.clk[0]),
                  mock.patch.object(core.time, "time", lambda: self.clk[0]), mock.patch.object(core, "_awake")):
            p.start()
            self.addCleanup(p.stop)
        self.pics = []
        for n in ("走路-01.png", "走路-02.png"):
            (self.root / n).write_bytes(b"PNG" + n.encode())
            self.pics.append(self.root / n)

    class E:
        def __init__(self, role, ident="", label="", kids=(), **attrs):
            self.r, self.i, self.l, self.kids, self.a, self.up = role, ident, label, list(kids), attrs, None
            for k in self.kids:
                k.up = self

        def walk(self):
            yield self
            for k in self.kids:
                yield from k.walk()

    class Screen:
        def __init__(self, root, clk, on=None):
            self.root, self.clk, self.on, self.did = root, clk, on or {}, []
            self.app, self.A = root, self

        def fresh(self): pass
        def role(self, e): return e.r
        def ident(self, e): return e.i
        def label(self, e): return e.l
        def windows(self): return self.root.kids
        def all(self, pred, root=None): return [e for e in (root or self.root).walk() if pred(e)]
        def active(self): return False

        def find(self, root, pred, limit=0, skip=None):
            out, todo = [], [root]
            while todo and not (limit and len(out) >= limit):
                e = todo.pop(0)
                if not (skip and skip(e)):
                    out += [e] if pred(e) else []
                    todo = e.kids + todo
            return out
        def button(self, labels, root=None): return next(iter(self.all(lambda e: e.r == "AXButton" and e.l in labels, root)), None)
        def first(self, pred, root=None): return next(iter(self.all(pred, root)), None)
        def texts(self, e): return [x.a["AXValue"] for x in e.walk() if x.r == "AXStaticText"]

        def attr(self, e, name):
            return e.up if name == "AXParent" else e.kids if name == "AXChildren" else e.a.get(name)

        def set(self, e, name, value):
            self.did.append((e.i or e.l, name, value))
            e.a[name] = value
            self.on.get(name, lambda e: None)(e)

        def press(self, e, what, quick=False):
            self.did.append(e.i or e.l)
            self.on.get(e.i or e.l, lambda e: None)(e)

        def AXUIElementCopyActionNames(self, e, _):
            return 0, ["AXPress", "Name:移除附件\nTarget:0x0\nSelector:(null)", "Name:編輯圖片\nTarget:0x0\nSelector:(null)"]

        def AXUIElementPerformAction(self, e, act):
            self.did.append((e.a.get("AXHelp") or e.i, act.split("\n")[0]))
            if act.startswith("Name:移除") and "卡住" not in self.on:
                e.up.kids.remove(e)
            return 0

        def wait(self, fn, timeout, what, every=0.3):
            end = self.clk[0] + timeout
            while not (r := fn()):
                if self.clk[0] > end:
                    raise DeskError("等不到：" + what)
                self.clk[0] += every
            return r

    def chip(self, name, *kids):
        return self.E("AXButton", "", "預覽附件", kids, AXHelp=name)

    def box(self, *kids):
        return self.Screen(self.E("AXWindow", kids=[self.chip("對話裡的.png"), self.E("AXGroup", kids=[self.E("AXScrollArea", kids=kids), self.E("AXTextArea"), self.E("AXButton", "", "附加")])]), self.clk)

    def test_chat_has_to_be_asked_for(self):
        pick = lambda mode, folder, files_: core.settle(None, mode, "neon", "high", folder, files_)["mode"]
        with mock.patch.object(core, "project_config", return_value=({}, None)), mock.patch.object(core, "config", return_value={"default": {"mode": "chat"}}):
            self.assertEqual([pick("chat", False, True), pick(None, False, True), pick("task", False, True)], ["chat", "task", "task"])
            with self.assertRaisesRegex(UsageError, "資料夾"):
                pick("chat", True, False)
            with mock.patch.object(ax, "CHAT_FILES", False), self.assertRaises(UsageError):
                pick("chat", False, True)

    def test_order_is_told_when_it_matters(self):
        self.assertEqual(core.upload.listed("看圖", ["a.png"]), "看圖")
        self.assertTrue(core.upload.listed("看圖", ["b.png", "a.png"]).endswith("1. b.png; 2. a.png"))

    def test_only_our_own_files_are_removed(self):
        ui = self.box(self.chip("使用者的.png"), self.chip("gemcueab12cd-01-走路.png"), self.chip("gemcueab12cd-02-走路.png"), self.chip("gemcue-說明.png"))
        core.upload._mark(True)
        core.upload.drop(ui)
        self.assertEqual([n for n, _ in core.upload.chips(ui)], ["使用者的.png", "gemcue-說明.png"])
        self.assertFalse((core.STATE / "attached.json").exists())
        ui = self.box(self.chip("gemcueab12cd-01-走路.png"))
        ui.on["卡住"] = None
        core.upload._mark(True)
        with self.assertRaisesRegex(DeskError, "無法自動移除"):
            core.upload.drop(ui)
        self.assertTrue((core.STATE / "attached.json").exists())

    def test_leftovers_go_first_and_the_users_are_left_alone(self):
        ui = self.box(self.chip("gemcueab12cd-01-走路.png"))
        core.upload._mark(True)
        core.upload.ready(ui)
        self.assertEqual(core.upload.chips(ui), [])
        with self.assertRaisesRegex(core.Busy, "使用者還沒送出的附件"):
            core.upload.ready(self.box(self.chip("使用者的.png")))
        with self.assertRaises(core.Busy):
            core.upload.ready(self.box(self.E("AXStaticText", AXHelp="使用者的.pdf", AXValue="使用者的.pdf")))
        core.upload.ready(self.box(self.E("AXStaticText", AXHelp="說明", AXValue="別的文字")))

    def test_only_images_and_only_ten(self):
        for paths, say in (([self.root / "說明.pdf"], "只能附圖片"), ([self.root / "掃描.tiff"], "掃描.tiff"), ([self.root / "a.png", self.root / "聲音.wav"], "聲音.wav"), ([self.root / f"{i}.png" for i in range(11)], "最多附 10 張")):
            g, err, rc, did = self.go(attachments=paths)
            self.assertEqual((rc, did, g.sent, g.where), (2, [], [], []))
            self.assertRegex(str(err), say + ".*沒有送出|沒有送出.*" + say)

    def picker(self, rows, after=None, more=()):
        E = self.E
        row = lambda n: E("AXRow", kids=[E("AXStaticText", AXValue=n)])
        before = E("AXOutline", "ListView", AXRows=[row("別的檔案")] * 4000)
        ok = E("AXButton", "OKButton", "打開", AXEnabled=False)
        panel = E("AXWindow", "open-panel", kids=[E("AXOutline", "_NS:8", AXRows=[row("桌面")]), before, E("AXTextField", "Search", AXSubrole="AXSearchField"), ok, E("AXButton", "CancelButton", "取消")])
        main = E("AXWindow", kids=[E("AXButton", "", "附加"), E("AXScrollArea"), E("AXTextArea")])
        ui = self.Screen(E("AXApplication", kids=[main]), self.clk)
        shut = lambda e: ui.root.kids.remove(panel)
        ui.on = {"AXValue": lambda e: before.a.update(AXRows=[row(n) for n in rows(e.a["AXValue"])]), "AXSelectedRows": lambda e: ok.a.update(AXEnabled=True), "CancelButton": shut,
                 "OKButton": lambda e: (shut(e), after and after(ui, main.kids[1])), **dict(more)}
        return ui, panel, main

    @contextlib.contextmanager
    def still(self):
        with mock.patch.object(core.upload, "keep_below", lambda A: contextlib.nullcontext(lambda: None)), mock.patch("gemcue.fetch.Grab", return_value=mock.Mock(popups=lambda: [])), \
                mock.patch.object(core.upload, "_at", lambda folder: contextlib.nullcontext()):
            yield

    def put(self, ui, panel, paths=None):
        def opened(u, ours):
            ours[:] = [True]
            u.root.kids.append(panel)
            return panel
        with mock.patch.object(core.upload, "_open", opened), mock.patch.object(core, "_minimized", return_value=False), mock.patch.object(core.upload, "_aside"), self.still():
            return core.upload.put(ui, "ab12cd", paths or self.pics)

    def test_whole_trip(self):
        seen = []

        def rows(stem):
            seen.append(sorted(p.name for p in (files.ROOT / "chat/gemcueab12cd").iterdir()))
            return ["別的 " + stem + " 紀錄.txt", stem + "-02-走路-02.png", stem + "-01-走路-01.png"]

        def after(ui, strip):
            self.assertTrue((core.STATE / "attached.json").exists())
            busy = self.E("AXBusyIndicator")
            strip.kids = [self.chip("gemcueab12cd-02-走路-02.png", busy), self.chip("gemcueab12cd-01-走路-01.png")]
            for k in strip.kids:
                k.up = strip
            n = [0]
            ui.fresh = lambda: (n.__setitem__(0, n[0] + 1), n[0] == 4 and strip.kids[0].kids.clear())
        ui, panel, _ = self.picker(rows, after)
        self.assertEqual(self.put(ui, panel), ["走路-02.png", "走路-01.png"])
        self.assertEqual(seen, [["gemcueab12cd-01-走路-01.png", "gemcueab12cd-02-走路-02.png"]])
        chosen = next(v for w, k, v in (d for d in ui.did if len(d) == 3) if k == "AXSelectedRows")
        self.assertEqual(sorted(ui.texts(r)[0] for r in chosen), ["gemcueab12cd-01-走路-01.png", "gemcueab12cd-02-走路-02.png"])
        self.assertFalse((files.ROOT / "chat/gemcueab12cd").exists())

    def test_nothing_is_left_behind_when_it_fails(self):
        mine = lambda stem: [stem + "-01-走路-01.png", stem + "-02-走路-02.png"]

        def one(ui, strip):
            strip.kids = [self.chip("gemcueab12cd-01-走路-01.png")]
            strip.kids[0].up = strip

        def refused(ui, strip):
            one(ui, strip)
            strip.kids.append(self.E("AXButton", "", "無法上傳這個檔案"))
        for rows, after, kind, say in ((lambda s: [], None, DeskError, "Spotlight"), (mine, None, DeskError, "沒有出現附件"), (mine, one, UsageError, "只接受 1 張"), (mine, refused, UsageError, "不接受")):
            with self.subTest(say=say):
                ui, panel, main = self.picker(rows, after)
                with self.assertRaisesRegex(DeskError, say) as e:
                    self.put(ui, panel)
                self.assertIs(type(e.exception), kind)
                self.assertIn("沒有送出", str(e.exception))
                self.assertEqual((core.upload.chips(ui), ui.root.kids), ([], [main]))
                self.assertFalse((files.ROOT / "chat/gemcueab12cd").exists())

    def test_hidden_window_is_shown_first(self):
        with mock.patch.object(core, "_minimized", return_value=True), self.assertRaises(core.NeedWindow):
            core.upload.put(self.box(), "ab12cd", self.pics)

    def test_menu_waits_for_a_pause_in_typing(self):
        E = self.E
        item, menu = E("AXMenuItem", "", "檔案"), E("AXMenu")
        ui, panel, main = self.picker(lambda s: [])
        ui.on = {"檔案": lambda e: ui.root.kids.append(panel)}
        typed = iter([0.1, 0.5, 5.0])
        grab = mock.Mock(popups=lambda: [1] if ui.did else [], menu=lambda: (menu, [E("AXMenuItem", "", "雲端硬碟"), item]))
        p = mock.patch.object(core.upload, "lift", lambda ui: None)
        p.start(), self.addCleanup(p.stop)
        with mock.patch("gemcue.fetch.Grab", return_value=grab), mock.patch.object(core.upload, "typing_seconds", lambda: next(typed)), mock.patch.object(core.upload, "mouse_busy", return_value=False):
            self.assertIs(core.upload._open(ui, [False]), panel)
        self.assertEqual(ui.did, ["附加", "檔案"])
        ui.did.clear()
        with mock.patch("gemcue.fetch.Grab", return_value=grab), mock.patch.object(core.upload, "typing_seconds", return_value=0.1), self.assertRaisesRegex(core.Busy, "打字"):
            core.upload._open(ui, [False])
        self.assertEqual(ui.did, [])
        with mock.patch("gemcue.fetch.Grab", return_value=mock.Mock(popups=lambda: [1])), self.assertRaisesRegex(core.Busy, "選單開著"):
            core.upload._open(ui, [False])
        self.assertEqual(ui.did, [])
        grab.menu = lambda: (menu, [E("AXMenuItem", "", "雲端硬碟")])
        ui.did.clear()
        with mock.patch("gemcue.fetch.Grab", return_value=grab), mock.patch.object(core.upload, "typing_seconds", return_value=9), mock.patch.object(core.upload, "mouse_busy", return_value=False), self.assertRaisesRegex(DeskError, "沒有「檔案」"):
            core.upload._open(ui, [False])
        self.assertEqual(ui.did, ["附加", ("", "AXCancel")])
        mine, pauses = [False], iter([9, 0.1])
        with mock.patch("gemcue.fetch.Grab", return_value=mock.Mock(popups=lambda: [])), mock.patch.object(core.upload, "typing_seconds", lambda: next(pauses, 0.1)), \
                mock.patch.object(core.upload, "mouse_busy", return_value=False), self.assertRaisesRegex(core.Busy, "打字"):
            core.upload._open(ui, mine)
        self.assertEqual(mine, [None])

    def go(self, put=None, **kw):
        g, did = SweepGemini(self.clk, 0), []
        g.sent = list(kw.pop("seen", ()))

        def putting(ui, jid, paths, log=None):
            did.append(("附", [p.name for p in paths], len(g.sent)))
            core.upload._mark(True)
            return (put or (lambda: [p.name for p in reversed(paths)]))()
        args = {"model": "Neon", "effort": "high", "log": lambda m: None, "attachments": self.pics, "chat": True, **kw}
        with mock.patch.object(core, "UI", return_value=g), mock.patch.object(core, "_choose", lambda ui, *a, **k: did.append("選模型")), mock.patch.object(core, "_go"), mock.patch.object(core, "_current", return_value="Neon"), \
                mock.patch.object(core, "_chat_id", return_value="sidebar.conversation.c1"), mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "copy_reply", return_value="看到了"), \
                mock.patch.object(core.upload, "put", putting), mock.patch.object(core.upload, "drop", lambda ui: (did.append("拿掉"), core.upload._mark(False))), mock.patch("gemcue.ax.screen_locked", return_value=False):
            try:
                res, rc = core.run(args.pop("prompt", "看圖"), **args)
            except DeskError as e:
                res, rc = e, e.code
        return g, res, rc, did

    def test_sent_as_a_chat(self):
        g, res, rc, did = self.go()
        self.assertEqual((rc, res["mode"], res["reply"], res["sent_files"]), (0, "chat", "看到了", ["走路-02.png", "走路-01.png"]))
        self.assertEqual(did, ["選模型", ("附", ["走路-01.png", "走路-02.png"], 0)])
        self.assertEqual(len(g.sent), 1)
        self.assertIn("1. 走路-02.png; 2. 走路-01.png", g.sent[0])
        g, res, rc, did = self.go(prompt="再看這張", resume=True, job=res["job"], attachments=self.pics[:1], seen=g.sent)
        self.assertEqual((rc, res["sent_files"], g.sent[-1]), (0, ["走路-01.png"], "再看這張"))

    def test_failed_send_takes_the_files_back(self):
        with mock.patch.object(core, "submit", side_effect=DeskError("送出鈕沒出現")):
            g, err, rc, did = self.go()
        self.assertEqual((rc, err.sent, did[-1], g.sent), (1, False, "拿掉", []))
        n = [0]

        def later():
            n[0] += 1
            if n[0] == 1:
                raise core.Busy("使用者一直在打字")
            return ["走路-01.png", "走路-02.png"]
        g, res, rc, did = self.go(put=later)
        self.assertEqual((rc, n[0], len(g.sent)), (0, 2, 1))

    def test_pictures_are_taken_back_when_send_does_nothing(self):
        def press(error):
            def submit(ui, text, track=None, **k):
                track["pressed"] = True
                raise error
            return submit
        for error, back in ((DeskError("按了送出，但 Gemini 沒有反應"), True), (KeyboardInterrupt(), False), (SystemExit(1), False)):
            with self.subTest(error=error), mock.patch.object(core, "submit", press(error)), mock.patch.object(core, "_record"):
                try:
                    self.go()
                except BaseException:
                    pass
            self.assertEqual(core.upload.marked(), not back)
            core.upload._mark(False)

    def test_pressed_then_interrupted_keeps_the_pictures(self):
        for error in (core.Busy("使用者回來了"), core.Locked("鎖屏")):
            def submit(ui, text, track=None, **k):
                track["pressed"] = True
                raise error
            with self.subTest(error=error), mock.patch.object(core, "submit", submit), mock.patch.object(core, "_record"):
                did = self.go(queue=0)[3]
            self.assertNotIn("拿掉", did)
            core.upload._mark(False)

    def test_menus_the_user_opened_are_left_alone(self):
        for start, active, ours in ((False, False, False), (True, False, True), (True, True, True), (None, False, True), (None, True, False), (None, core.Locked("鎖屏"), False)):
            closed, box = [], self.box()
            box.active = mock.Mock(side_effect=[active])

            def opening(ui, ours):
                ours[:] = [start]
                raise core.Busy("Gemini 已經有選單開著")

            @contextlib.contextmanager
            def folder(_):
                try:
                    yield
                finally:
                    closed.append("還原資料夾")
            with mock.patch.object(core.upload, "_open", opening), mock.patch.object(core, "_minimized", return_value=False), self.still(), mock.patch.object(core.upload, "_at", folder), \
                    mock.patch.object(core.upload, "_shut", lambda ui: closed.append("選單")), mock.patch.object(core.upload, "_close", lambda ui: closed.append("視窗")), self.assertRaises(core.Busy):
                core.upload.put(box, "ab12cd", self.pics)
            self.assertEqual(closed, [*(["選單", "視窗"] if ours else []), "還原資料夾"], (start, active))

    def test_close_waits_until_the_picker_is_gone(self):
        ui, panel, main = self.picker(lambda stem: [])
        ui.root.kids.append(panel)
        left = [6]

        def gone(_):
            if panel in ui.root.kids and "CancelButton" in ui.did:
                left[0] -= 1
                if not left[0]:
                    ui.root.kids.remove(panel)
            return panel if panel in ui.root.kids else None
        ui.on["CancelButton"] = lambda e: None
        with mock.patch.object(core.upload, "_panel", gone):
            core.upload._close(ui)
        self.assertEqual((ui.root.kids, ui.did.count("CancelButton")), ([main], 1))

    def test_covered_window_is_lifted_before_the_menu(self):
        for above, raised in (([(7, 1, (0, 0, 9, 9))], 1), ([], 0), (OSError("量不到"), 0)):
            ui = mock.Mock()
            with mock.patch.object(ax, "_above", side_effect=[above]), mock.patch.object(ax.time, "sleep"):
                ax.lift(ui)
            self.assertEqual([c.args[1] for c in ui.A.AXUIElementPerformAction.call_args_list], ["AXRaise"] * raised)
        order, grab = [], mock.Mock(popups=lambda: [])
        ui = self.box()
        ui.button, ui.press = lambda names: "附加鈕", lambda *a, **k: order.append("按")
        with mock.patch("gemcue.fetch.Grab", return_value=grab), mock.patch.object(core.upload, "_calm"), mock.patch.object(core.upload, "lift", lambda ui: order.append("提")), self.assertRaises(DeskError):
            core.upload._open(ui, [False])
        self.assertEqual(order, ["提", "按"] * 3)

    def test_picker_goes_to_the_rightmost_screen(self):
        rect = lambda x, y, w, h: mock.Mock(origin=mock.Mock(x=x, y=y), size=mock.Mock(width=w, height=h))
        for screens, want in (([rect(0, 0, 1710, 1112)], (1650, 1052)), ([rect(0, 0, 2560, 1440), rect(-2560, -880, 2560, 1440)], (2500, 1380)), ([rect(0, 0, 1710, 1112), rect(1710, -300, 2560, 1440)], (4210, 1080))):
            quartz = mock.Mock(CGGetActiveDisplayList=lambda n, a, b: (0, range(len(screens)), len(screens)), CGDisplayBounds=screens.__getitem__, CGPointMake=lambda x, y: (x, y))
            ui = mock.Mock()
            ui.A.AXValueCreate = lambda kind, at: at
            with mock.patch.dict(sys.modules, {"Quartz": quartz}):
                core.upload._aside(ui, "視窗")
            ui.set.assert_called_once_with("視窗", "AXPosition", want)

    def test_picture_pasted_while_we_were_busy_is_not_sent(self):
        looks = [0]

        def chips(ui):
            looks[0] += 1
            return [("使用者的.png", None)] if looks[0] == 3 else []
        with mock.patch.object(core.upload, "chips", chips):
            g, res, rc, did = self.go()
        self.assertEqual((rc, len(g.sent), [d for d in did if d == "拿掉"]), (0, 1, ["拿掉"]))
        self.assertEqual([d[2] for d in did if d[0] == "附"], [0, 0])

    def test_not_seeing_the_box_is_not_the_same_as_empty(self):
        blank = self.Screen(self.E("AXWindow", kids=[self.E("AXStaticText", AXValue="說明頁")]), self.clk)
        self.assertIsNone(core.upload.chips(blank))
        core.upload._mark(True)
        with self.assertRaises(DeskError):
            core.upload.drop(blank)
        core.upload.sent(blank)
        core.upload.ready(blank)
        self.assertTrue(core.upload.marked())
        core.upload._mark(False)
        ui = self.box(self.chip("gemcueab12cd-01-走路.png"))
        core.upload.ready(ui)
        self.assertEqual(core.upload.chips(ui), [])
        ui, real, n = self.box(self.chip("gemcueab12cd-01-走路.png")), core.upload.chips, [0]

        def flaky(x):
            n[0] += 1
            return [] if n[0] == 1 else real(x)
        core.upload._mark(True)
        with mock.patch.object(core.upload, "chips", flaky):
            core.upload.drop(ui)
        self.assertEqual((real(ui), core.upload.marked()), ([], False))

    def test_opens_right_in_our_folder(self):
        mine = ["gemcueab12cd-02-走路-02.png", "gemcueab12cd-01-走路-01.png"]

        def after(ui, strip):
            strip.kids = [self.chip(n) for n in mine]
            for k in strip.kids:
                k.up = strip
        ui, panel, _ = self.picker(lambda stem: [], after)
        next(k for k in panel.kids if k.i == "ListView").a["AXRows"] = [self.E("AXRow", kids=[self.E("AXStaticText", AXValue=n)]) for n in mine]
        self.assertEqual(self.put(ui, panel), ["走路-02.png", "走路-01.png"])
        self.assertNotIn("AXValue", [d[1] for d in ui.did if len(d) == 3])

    def test_last_folder_of_the_user_is_restored(self):
        kept = {"NSNavLastRootDirectory": "/Users/x/文件", "NSOSPLastRootDirectory": b"book"}
        now, seen = dict(kept), []
        put = lambda k, v, app: now.pop(k, None) if v is None else now.__setitem__(k, v)
        prefs = mock.Mock(CFPreferencesCopyAppValue=lambda k, app: now.get(k), CFPreferencesSetAppValue=put, CFPreferencesAppSynchronize=lambda app: seen.append((app, dict(now))))
        with mock.patch.dict(sys.modules, {"CoreFoundation": prefs}):
            with self.assertRaises(KeyboardInterrupt), core.upload._at(Path("/Users/x/Gemcue/chat/gemcueab12cd")):
                self.assertEqual(seen, [(ax.BUNDLE, {**kept, "NSNavLastRootDirectory": "/Users/x/Gemcue/chat/gemcueab12cd"})])
                now.update(NSNavLastCurrentDirectory="/tmp", NSOSPLastRootDirectory=b"other")
                raise KeyboardInterrupt
            self.assertEqual((now, seen[-1]), (kept, (ax.BUNDLE, kept)))
            for theirs in (False, True):
                with self.subTest(theirs=theirs):
                    killed = core.upload._at(core.upload._dir("ab12cd"))
                    killed.__enter__()
                    now.pop("NSNavLastRootDirectory")
                    now["NSOSPLastRootDirectory"] = b"book\x00Users\x00x\x00" + (b"Pictures" if theirs else b"Gemcue\x00chat\x00gemcueab12cd")
                    after = dict(now) if theirs else kept
                    core.upload.ready(self.box())
                    self.assertEqual((now, (core.STATE / "picker.json").exists()), (after, False))
                    now.clear()
                    now.update(kept)
                    with mock.patch.object(core.upload, "_back"):
                        killed.__exit__(None, None, None)

    def test_folder_of_the_copies_is_never_chosen(self):
        def after(ui, strip):
            strip.kids = [self.chip("gemcueab12cd-01-走路-01.png")]
            strip.kids[0].up = strip
        ui, panel, _ = self.picker(lambda stem: [stem, stem + "-01-走路-01.png"], after)
        here, mac = (self.E("AXRadioButton", i, t, AXValue=v) for i, t, v in (("目前", "「下載項目」", 1), ("整台", "這台 Mac", 0)))
        other = self.E("AXRadioButton", "別的", "別的", AXValue=0)
        for k in (group := self.E("AXRadioGroup", kids=[mac, here]), other):
            k.up = panel
        panel.kids += [other, group]
        ui.on["整台"] = lambda e: (mac.a.update(AXValue=1), here.a.update(AXValue=0))
        self.assertEqual(self.put(ui, panel, self.pics[:1]), ["走路-01.png"])
        chosen = next(d[2] for d in ui.did if len(d) == 3 and d[1] == "AXSelectedRows")
        self.assertEqual([ui.texts(r) for r in chosen], [["gemcueab12cd-01-走路-01.png"]])
        self.assertEqual((ui.did.count("整台"), "目前" in ui.did, "別的" in ui.did), (1, False, False))

    def test_picker_in_icon_and_column_view(self):
        E = self.E
        names = lambda stem: [stem + "-01-走路-01.png", stem + "-02-走路-02.png"]

        def after(ui, strip):
            strip.kids = [self.chip(n) for n in names("gemcueab12cd")]
            for k in strip.kids:
                k.up = strip

        def into(panel, e):
            e.up = panel
            panel.kids.insert(1, e)
        ui, panel, _ = self.picker(names, after)
        old = panel.kids.pop(1)
        part = E("AXList", "", "較早的")
        icons = E("AXList", "IconView", kids=[part])
        into(panel, icons)
        ok = next(k for k in panel.kids if k.i == "OKButton")
        ui.on["AXValue"] = lambda e: part.kids.extend(E("AXGroup", n, kids=[E("AXImage", n, n)]) for n in ["gemcueab12cd", "別的.png", *names(e.a["AXValue"])])
        ui.on["AXSelectedChildren"] = lambda e: ok.a.update(AXEnabled=True)
        self.assertEqual(self.put(ui, panel), ["走路-01.png", "走路-02.png"])
        self.assertEqual([(g.r, g.i) for g in icons.a["AXSelectedChildren"]], [("AXGroup", n) for n in names("gemcueab12cd")])

        for lost in (False, True):
            with self.subTest(lost=lost):
                ui, panel, main = self.picker((lambda stem: []) if lost else names, after)
                rows = panel.kids.pop(1)
                column = E("AXBrowser", "ColumnView", kids=[E("AXScrollArea")])
                into(panel, column)
                view = E("AXMenuButton", "View Options", kids=[E("AXMenu", kids=[E("AXMenuItem", "cmdViewAsList:"), E("AXMenuItem", "cmdViewAsColumns:")])])
                into(panel, view)

                def show(new):
                    gone = next(k for k in panel.kids if k.i in ("ListView", "ColumnView"))
                    panel.kids.remove(gone)
                    into(panel, new)
                ui.on |= {"cmdViewAsList:": lambda e: show(rows), "cmdViewAsColumns:": lambda e: show(column)}
                with mock.patch.object(core.upload, "_calm"):
                    if lost:
                        with self.assertRaisesRegex(DeskError, "搜尋不到"):
                            self.put(ui, panel)
                    else:
                        self.assertEqual(self.put(ui, panel), ["走路-01.png", "走路-02.png"])
                did = [d for d in ui.did if isinstance(d, str)]
                self.assertEqual(did, ["View Options", "cmdViewAsList:", "View Options", "cmdViewAsColumns:", "CancelButton" if lost else "OKButton"])
                self.assertIn(column, panel.kids)

    def test_says_columns_were_lost_only_when_they_were(self):
        for menu in (None, []):
            with self.subTest(menu=menu):
                ui, panel, _ = self.picker(lambda stem: [])
                panel.kids.pop(1)
                for e in [self.E("AXBrowser", "ColumnView"), *([] if menu is None else [self.E("AXMenuButton", "View Options")])]:
                    e.up = panel
                    panel.kids.insert(1, e)
                said = []
                with mock.patch.object(core.upload, "_calm"), self.assertRaises(DeskError):
                    core.upload._pick(ui, panel, "gemcueab12cd", 2, said.append)
                self.assertEqual(said, [])

    def test_picker_never_stays_open(self):
        mine = lambda stem: [stem + "-01-走路-01.png", stem + "-02-走路-02.png"]
        ui, panel, main = self.picker(mine, more={"OKButton": lambda e: None})
        with self.assertRaises(DeskError):
            self.put(ui, panel)
        self.assertEqual((ui.root.kids, core.upload.marked()), ([main], False))
        ui, panel, main = self.picker(mine)

        def late(u, ours):
            ours[:] = [True]
            sleep = core.time.sleep
            core.time.sleep = lambda x: (sleep(x), panel in u.root.kids or "CancelButton" in u.did or u.root.kids.append(panel))
            self.addCleanup(setattr, core.time, "sleep", sleep)
            raise DeskError("等不到選檔視窗")
        with mock.patch.object(core.upload, "_open", late), mock.patch.object(core, "_minimized", return_value=False), self.still(), self.assertRaisesRegex(DeskError, "等不到選檔視窗"):
            core.upload.put(ui, "ab12cd", self.pics)
        self.assertEqual((ui.root.kids, "CancelButton" in ui.did), ([main], True))

    def test_windows_above_gemini_go_back(self):
        G, chrome, notes, mail = 1, 10, 20, 30
        box = lambda p: (p, 0.0, 1000.0, 800.0)
        shown = [(11, chrome, box(1)), (12, chrome, box(2)), (21, notes, box(3)), (1, G, box(0)), (31, mail, box(4))]
        stack, front, did = list(shown), [chrome], []

        def above():
            return [(n, p, b) for n, p, b in stack[:next(i for i, w in enumerate(stack) if w[1] == G)]]

        class A:
            kAXValueCGPointType, kAXValueCGSizeType = "p", "z"
            AXUIElementCreateApplication = staticmethod(lambda pid: ("app", pid))

            @staticmethod
            def AXUIElementCopyAttributeValue(e, k, _):
                return 0, [w for w in stack if w[1] == e[1]] if k == "AXWindows" else (k, e[2])

            @staticmethod
            def AXValueGetValue(v, kind, _):
                x, y, w, h = v[1]
                return True, mock.Mock(x=x, y=y) if kind == "p" else mock.Mock(width=w, height=h)

            @staticmethod
            def AXUIElementPerformAction(w, act):
                did.append((w[0], act))
                stack.remove(w)
                stack.insert(0 if w[1] == front[0] else next((i for i, x in enumerate(stack) if x[1] != front[0]), 0) if stack[0][1] == front[0] else 1, w)
        space = mock.Mock()
        space.frontmostApplication.return_value.processIdentifier.side_effect = lambda: front[0]
        with mock.patch.object(ax, "_above", above), mock.patch.object(ax, "running", return_value=[mock.Mock(processIdentifier=lambda: G)]), mock.patch("AppKit.NSWorkspace", mock.Mock(sharedWorkspace=lambda: space)):
            with ax.keep_below(A):
                pass
            self.assertEqual(did, [])
            with ax.keep_below(A):
                stack.insert(0, stack.pop(3))
            self.assertEqual(stack, shown)
            did.clear()
            with ax.keep_below(A):
                stack.insert(0, stack.pop(3))
                front[0] = G
            self.assertEqual(did, [])

    def test_names_written_differently_on_screen(self):
        import unicodedata
        pics = [self.root / "caf\u00e9 12:30.png", self.root / "テスト.png"]
        for p in pics:
            p.write_bytes(b"PNG")
        shown = lambda stem: [unicodedata.normalize("NFD", f"{stem}-{i:02d}-{p.name}").replace(":", "/") for i, p in enumerate(pics, 1)]

        def after(ui, strip):
            strip.kids = [self.chip(n) for n in reversed(shown("gemcueab12cd"))]
            for k in strip.kids:
                k.up = strip
        ui, panel, _ = self.picker(shown, after)
        self.assertEqual(self.put(ui, panel, pics), ["テスト.png", "caf\u00e9 12:30.png"])
        pics = [self.root / d / "1.png" for d in ("改前", "改後")]
        for p in pics:
            p.parent.mkdir()
            p.write_bytes(b"PNG")
        ui, panel, _ = self.picker(shown, after)
        self.assertEqual(self.put(ui, panel, pics), ["改後/1.png", "改前/1.png"])

    def test_stale_copies_are_removed(self):
        for n, old in (("gemcueab12cd", 2 * 86400), ("gemcue123456", 60), ("使用者的", 9 * 86400)):
            d = files.ROOT / "chat" / n
            d.mkdir(parents=True)
            os.utime(d, (self.clk[0] - old,) * 2)
        core.expire()
        self.assertEqual(sorted(p.name for p in (files.ROOT / "chat").iterdir()), ["gemcue123456", "使用者的"])


class PicturesNotDrawn(unittest.TestCase):
    CARD = "tab_stop_rich_image_card_0"

    def count(self, tucked, drawn, show=False):
        see = [drawn]

        @contextlib.contextmanager
        def out(ui, *a):
            see[0] = True
            yield
        g = mock.Mock(ident=lambda e: e)
        g.all = lambda pred, root=None: [e for e in ([self.CARD] if see[0] else []) if pred(e)]
        with mock.patch.object(core, "UI", return_value=g), mock.patch.object(core, "_go"), mock.patch.object(core, "lock", lambda timeout=None: contextlib.nullcontext()), \
                mock.patch.object(core, "_minimized", return_value=tucked), mock.patch.object(core, "_screen_locked", return_value=False), mock.patch.object(ax, "unminimized", out):
            return core._media_after({"media_before": {"images": 0, "files": 0, "audio": 0}}, show)

    def test_zero_does_not_count_while_tucked_away(self):
        one = {"images": 1, "files": 0, "audio": 0}
        self.assertIsNone(self.count(tucked=True, drawn=False))
        self.assertEqual(self.count(tucked=True, drawn=False, show=True), one)
        self.assertEqual(self.count(tucked=False, drawn=True), one)
        with mock.patch.object(core, "media", return_value=dict(one, images=0)):
            self.assertEqual(self.count(tucked=False, drawn=True), dict(one, images=0))

    def test_window_left_open_is_reported_when_counting_again(self):
        said, ui = [], mock.Mock(ident=lambda e: e, all=lambda pred, root=None: [])
        @contextlib.contextmanager
        def out(ui, log):
            yield
            log("沒縮回去")
        with mock.patch.object(core, "UI", return_value=ui), mock.patch.object(core, "_go"), mock.patch.object(core, "lock", lambda timeout=None: contextlib.nullcontext()), mock.patch.object(core, "SHOW_WAIT", 0), \
                mock.patch.object(core, "_minimized", return_value=False), mock.patch.object(core, "_screen_locked", return_value=False), mock.patch.object(ax, "unminimized", out):
            core._media_after({"media_before": {"images": 0}}, show=True, log=said.append)
        self.assertEqual(said, ["沒縮回去"])

    def test_reply_that_is_only_a_picture_is_code_7(self):
        for reply, code in (("\ufffc", 7), ("- 蘋果\n- 香蕉", 0)):
            res = {}
            self.assertEqual(core._media_code({"id": "abc123", "reply": reply, "media_before": {"images": 0}}, res), code)
        res = {}
        core._media_code({"id": "abc123", "reply": "\ufffc", "media_before": {"images": 0}}, res)
        self.assertIn("gemcue fetch abc123", res["error"])

    def test_fetch_waits_for_the_user_only_while_tucked_away(self):
        from gemcue import fetch
        clk, said = [1000.0], []
        for tucked, idle, waited in ((False, 0, False), (True, 30, False), (True, 0, True)):
            said.clear()
            with mock.patch.object(core, "UI"), mock.patch.object(core, "_minimized", return_value=tucked), mock.patch.object(core, "lock", lambda timeout=None: contextlib.nullcontext()), \
                    mock.patch.object(ax, "idle_seconds", return_value=idle), mock.patch.object(fetch.time, "monotonic", lambda: clk[0]), \
                    mock.patch.object(fetch.time, "sleep", lambda x: clk.__setitem__(0, clk[0] + x)):
                if waited:
                    self.assertRaises(Busy, fetch.away, 30, said.append)
                else:
                    fetch.away(30, said.append)
            self.assertEqual(len(said), int(waited))


class NoWindow(unittest.TestCase):
    def main(self, answer=0, on_screen=()):
        ui = object.__new__(UI)
        ui.A, ui.app, ui.shot = mock.Mock(), "app", None
        ui.A.AXUIElementCopyAttributeValue.return_value = (answer, None)
        quartz = mock.Mock(kCGWindowListOptionAll=0, kCGWindowListExcludeDesktopElements=16, CGWindowListCopyWindowInfo=lambda *_: [{"kCGWindowOwnerPID": 7, "kCGWindowLayer": 0, "kCGWindowBounds": {"Width": w}} for w in on_screen])
        with mock.patch.object(ax, "screen_locked", return_value=False), mock.patch.object(ax, "require_running", return_value=7), mock.patch.object(ax.time, "sleep"), \
                mock.patch.dict(sys.modules, {"Quartz": quartz}):
            with self.assertRaises(DeskError) as c:
                ui.main()
        return c.exception, ui.A.AXUIElementCopyAttributeValue.call_count

    def test_each_case_says_what_to_do(self):
        e, _ = self.main()
        self.assertIsInstance(e, NotReady)
        self.assertIn("沒有開著的視窗", str(e))
        e, _ = self.main(on_screen=(1000,))
        self.assertIn("關掉了，或在另一個桌面", str(e))
        e, asked = self.main(answer=-25204)
        self.assertIsInstance(e, errors.NotResponding)
        self.assertEqual((e.code, e.reason), (6, "gemini_not_responding"))
        self.assertLess(asked, 12)

    def test_internal_errors_are_json_too(self):
        for argv in (["-p", "hi", "--mode", "chat", "--model", "neon", "--effort", "low", "--json"], ["status", "--json"]):
            out = io.StringIO()
            with mock.patch.object(core, "_run", side_effect=AttributeError("少了東西")), mock.patch.dict(cli.COMMANDS, {"status": mock.Mock(side_effect=AttributeError("少了東西"))}), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as c:
                cli.main(argv)
            res = json.loads(out.getvalue())
            self.assertEqual((c.exception.code, res["code"], res["reason"]), (1, 1, "internal_error"))
            self.assertIn("少了東西", res["error"])

    def test_every_name_used_across_files_exists(self):
        import ast
        import importlib
        root = Path(core.__file__).parent
        ui = next(n for n in ast.walk(ast.parse((root / "ax.py").read_text(encoding="utf-8"))) if isinstance(n, ast.ClassDef) and n.name == "UI")
        have = set(dir(UI)) | {n.attr for n in ast.walk(ui) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
        mods = {n: importlib.import_module("gemcue." + n) for n in ("ax", "core", "files", "system", "status", "cli", "errors", "fetch", "mcp", "markdown", "words")}
        missing = []
        for f in sorted(root.glob("*.py")):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
                    who = n.value.id if isinstance(n.value, ast.Name) else n.value.attr if isinstance(n.value, ast.Attribute) else ""
                    if who == "ui" and n.attr not in have or isinstance(n.value, ast.Name) and who in mods and not hasattr(mods[who], n.attr):
                        missing.append(f"{f.name}:{n.lineno} {who}.{n.attr}")
                elif isinstance(n, ast.ImportFrom) and n.level == 1 and n.module in mods:
                    missing += [f"{f.name}:{n.lineno} {n.module}.{a.name}" for a in n.names if not hasattr(mods[n.module], a.name)]
        self.assertEqual(missing, [])

    def test_every_method_used_exists(self):
        import ast
        for f in sorted(Path(core.__file__).parent.rglob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for c in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and all(isinstance(b, ast.Name) and b.id == "object" for b in n.bases)):
                have = {n.name for n in ast.walk(c) if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {t.id for n in c.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
                have |= {n.attr for n in ast.walk(c) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
                used = {n.attr for n in ast.walk(c) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self" and isinstance(n.ctx, ast.Load)}
                self.assertEqual(used - have, set(), f"{f.name} 的 {c.name}")


class SameTitle(unittest.TestCase):
    def ui(self, *rows, title="gemcue slot-1"):
        ui = mock.MagicMock()
        ui.title.return_value = title
        ui.ident.side_effect = lambda b: b[0]
        ui.label.side_effect = lambda b: b[1]
        ui.attr.side_effect = lambda b, name: True if b[2] else None
        def wait(fn, timeout, what, every=0.3):
            for _ in range(60):
                if (got := fn()):
                    return got
                self.now += 0.3
            raise DeskError("等不到")
        ui.wait.side_effect = wait
        self.now = 0.0
        for p in (mock.patch.object(core, "_rows", side_effect=lambda _ui: iter(self.rows)), mock.patch.object(core.time, "monotonic", side_effect=lambda: self.now),
                  mock.patch.object(core.time, "sleep"), mock.patch.object(core, "_hands_off"), mock.patch.object(core, "_here", return_value=True),
                  mock.patch.object(core, "_side", return_value=(None, None)), mock.patch.object(core, "_show_side", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.rows = list(rows)
        return ui

    def test_new_chat_is_the_selected_one(self):
        ui = self.ui(("old", "gemcue slot-1", False), ("new", "gemcue slot-1", True))
        self.assertEqual(core._chat_id(ui), "new")

    def test_chats_that_were_there_before_are_skipped(self):
        ui = self.ui(("old", "gemcue slot-1", True))
        with self.assertRaises(DeskError):
            core._chat_id(ui, {"old"})
        self.rows.insert(0, ("new", "gemcue slot-1", False))
        self.assertEqual(core._chat_id(ui, {"old"}), "new")

    def test_waits_for_the_new_row(self):
        ui = self.ui(("old", "gemcue slot-1", False))
        real = ui.wait.side_effect
        def wait(fn, *a, **kw):
            self.assertIsNone(fn())
            self.rows.insert(0, ("new", "gemcue slot-1", True))
            return real(fn, *a, **kw)
        ui.wait.side_effect = wait
        self.assertEqual(core._chat_id(ui), "new")

    def test_go_leaves_a_chat_with_the_same_title(self):
        st = {"id": "a", "chat": "new", "stage": "/x/slot-1"}
        ui = self.ui(("new", "gemcue slot-1", False), ("old", "gemcue slot-1", True))
        def press(b, *a, **kw):
            self.rows = [(i, t, i == b[0]) for i, t, _ in self.rows]
        ui.press.side_effect = press
        core._go(ui, st)
        self.assertEqual([r[0] for r in self.rows if r[2]], ["new"])
        ui.press.reset_mock()
        core._go(ui, st)
        ui.press.assert_not_called()

    def test_go_reads_the_sidebar_again(self):
        st = {"id": "a", "chat": "new", "stage": "/x/slot-1"}
        ui = self.ui(("old", "gemcue slot-1", True))
        naps = []
        def nap(s):
            naps.append(s)
            if len(naps) == 2:
                self.rows.append(("new", "gemcue slot-1", False))
        def press(b, *a, **kw):
            self.rows = [(i, t, i == b[0]) for i, t, _ in self.rows]
        ui.press.side_effect = press
        with mock.patch.object(core.time, "sleep", nap):
            core._go(ui, st)
        self.assertEqual([r[0] for r in self.rows if r[2]], ["new"])

    def test_go_gives_up_when_the_chat_never_shows(self):
        ui = self.ui(("old", "gemcue slot-1", True))
        naps = []
        with mock.patch.object(core.time, "sleep", naps.append), self.assertRaises(DeskError) as e:
            core._go(ui, {"id": "a", "chat": "new", "stage": "/x/slot-1"})
        self.assertEqual(len(naps), 3)
        self.assertNotIn("刪掉", str(e.exception))
        ui.press.assert_not_called()

    def test_first_read_does_not_wait(self):
        ui = self.ui(("new", "gemcue slot-1", True))
        with mock.patch.object(core.time, "sleep") as nap:
            self.assertEqual(core._find_row(ui, "new")[0], "new")
        nap.assert_not_called()

    def test_go_without_selected_state(self):
        ui = self.ui(("new", "gemcue slot-1", False))
        core._go(ui, {"id": "a", "chat": "new", "stage": "/x/slot-1"})
        ui.press.assert_called_once()


class LongSidebar(unittest.TestCase):
    class Side:
        def __init__(self, total, more=0, at=0.4, view=21, load_at=1):
            self.total, self.more, self.value, self.view, self.sets, self.load_at = total, more, at, view, [], load_at
        def first(self):
            return round(self.value * (self.total - self.view))
        def main(self): return "main"
        def active(self): return False
        def fresh(self): pass
        def role(self, e): return {"box": "AXOutline"}.get(e, "AXButton")
        def ident(self, b): return f"sidebar.conversation.{b}"
        def label(self, b): return f"對話 {b}"
        def title(self): return "對話 0"
        def find(self, e, fn, limit=None): return ["box"] if e == "main" else [e[1]] if self.first() <= e[1] < self.first() + self.view else []
        def attr(self, e, name):
            if name == "AXRows": return [("row", i) for i in range(self.total)]
            if name == "AXVisibleRows": return [("row", i) for i in range(self.first(), min(self.total, self.first() + self.view))]
            if name == "AXValue": return self.value
            if name == "AXChildren": return ["btn"]
            return {"AXParent": "area", "AXVerticalScrollBar": "bar"}.get(name)
        def set(self, e, name, v):
            self.value = v
            self.sets.append(v)
            if v >= self.load_at and self.more:
                self.total, self.value, self.more = self.total + self.more, (self.total - self.view) / (self.total + self.more - self.view), 0
        def wait(self, fn, *a, **k):
            for _ in range(40):
                if got := fn(): return got
            raise DeskError("等不到")

    def setUp(self):
        core._left.clear()
        for p in (mock.patch.object(core.time, "sleep"), mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 0.02).__next__)):
            p.start()
            self.addCleanup(p.stop)

    def test_every_chat_is_found_by_scrolling(self):
        for n in (1, 25, 300, 611, 764):
            ui = self.Side(765)
            self.assertEqual(core._find_row(ui, f"sidebar.conversation.{n}"), n)
            self.assertIn(n, [int(i) for i in core._rows(ui)])

    def test_older_chats_load_at_the_bottom(self):
        self.assertEqual(core._find_row(self.Side(80, more=60), "sidebar.conversation.130"), 130)

    def test_rows_loaded_on_the_way_are_not_skipped(self):
        for n in (60, 75, 90, 110, 139, 300):
            self.assertEqual(core._find_row(self.Side(80, more=300, load_at=0.7), f"sidebar.conversation.{n}"), n)

    def test_rows_that_fill_in_late_are_not_skipped(self):
        class Late(self.Side):
            shown = set()
            def set(self, *a):
                self.shown = set(range(self.first(), self.first() + self.view))
                super().set(*a)
            def find(self, e, fn, limit=None):
                if e != "main" and e[1] not in self.shown:
                    self.shown.add(e[1])
                    return []
                return super().find(e, fn, limit)
        for n in (30, 200, 611, 764):
            ui = Late(765)
            self.assertEqual(core._seek(ui, f"sidebar.conversation.{n}"), n)

    def test_lock_while_scrolling_is_not_a_missing_chat(self):
        for total, at in ((765, 5), (765, 30), (60, 4), (15, 1)):
            ui = self.Side(total)
            with mock.patch.object(ax, "screen_locked", lambda: len(ui.sets) >= at), self.assertRaises(errors.Locked):
                core._find_row(ui, "sidebar.conversation.9999")

    def test_switching_waits_for_the_right_row(self):
        ui, on, clock = self.Side(765, at=0), [3], itertools.count(0, 0.001)
        ui.active, ui.press, ui.waits = (lambda: False), (lambda *a: None), 0
        plain = ui.attr
        ui.attr = lambda e, name: (e == on[0]) if name == "AXSelected" else plain(e, name)
        def wait(fn, *a, **k):
            for i in range(20):
                if fn(): return True
                ui.waits, on[0] = i + 1, 700 if i == 4 else on[0]
        ui.wait = wait
        with mock.patch.object(core, "_here", return_value=True), mock.patch.object(core, "_hands_off"), mock.patch.object(core.time, "monotonic", side_effect=clock.__next__):
            core._go(ui, {"id": "a", "chat": "sidebar.conversation.700"})
        self.assertEqual(ui.waits, 5)

    def test_scrolling_stops_when_the_user_comes_to_gemini(self):
        ui = self.Side(765)
        ui.active = lambda: len(ui.sets) >= 5
        with self.assertRaises(errors.Busy):
            core._find_row(ui, "sidebar.conversation.700")
        self.assertEqual((len(ui.sets), ui.value), (6, 0.4))
        self.assertEqual(core._find_row(ui, "sidebar.conversation.700", at_desk=True), 700)

    def test_next_try_continues_where_it_stopped(self):
        ui, starts = self.Side(765), []
        with mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 0.1).__next__):
            for _ in range(20):
                n = len(ui.sets)
                try:
                    self.assertEqual(core._find_row(ui, "sidebar.conversation.700"), 700)
                    break
                except errors.Busy:
                    starts.append(ui.sets[n])
            else:
                self.fail("一直從頭找")
        self.assertGreaterEqual(len(starts), 2)
        self.assertEqual(starts, sorted(set(starts)))
        self.assertEqual(core._left, {})

    def test_missing_chat_is_read_once_and_the_top_again(self):
        ui = self.Side(765)
        self.assertIsNone(core._find_row(ui, "sidebar.conversation.9999"))
        self.assertLess(len(ui.sets), 50)
        self.assertEqual(ui.value, 0.4)

    def test_chat_that_moves_to_the_top_while_scrolling(self):
        ui = self.Side(765)
        ident = ui.ident
        ui.ident = lambda b: "sidebar.conversation.moved" if b == 4 and len(ui.sets) > 10 else ident(b)
        self.assertEqual(core._find_row(ui, "sidebar.conversation.moved"), 4)

    def test_running_out_of_time_is_not_a_missing_chat(self):
        ui = self.Side(765)
        with mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 3).__next__), self.assertRaises(errors.Busy) as e:
            core._find_row(ui, "sidebar.conversation.700")
        self.assertNotIsInstance(e.exception, errors.Locked)
        self.assertEqual(ui.value, 0.4)

    def test_short_window_does_not_skip_rows(self):
        for view in (4, 6, 7, 9):
            for n in range(0, 100, 3):
                self.assertEqual(core._seek(self.Side(100, view=view), f"sidebar.conversation.{n}"), n, view)

    def test_sidebar_is_not_scrolled_while_the_user_is_in_gemini(self):
        ui = self.Side(765)
        ui.active = lambda: True
        with self.assertRaises(errors.Busy):
            core._go(ui, {"id": "a", "chat": "sidebar.conversation.700"})
        self.assertEqual(ui.sets, [])

    def test_same_title_further_up_is_not_taken_for_the_new_chat(self):
        ui = self.Side(765, at=0.5)
        ui.label = lambda b: "同名"
        ui.title = lambda: "同名"
        self.assertTrue(core._to_top(ui))
        seen = {ui.ident(b) for b in core._rows(ui)}
        self.assertIn("sidebar.conversation.0", seen)
        self.assertFalse(core._to_top(ui))
        with self.assertRaises(DeskError):
            core._chat_id(ui, seen)

    def test_missing_chat_puts_the_sidebar_back(self):
        ui = self.Side(120)
        self.assertIsNone(core._find_row(ui, "sidebar.conversation.999", tries=1))
        self.assertAlmostEqual(ui.value, 0.4)

    def test_new_chat_is_read_from_the_top(self):
        ui = self.Side(765)
        with mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 0.5).__next__):
            self.assertEqual(core._chat_id(ui), "sidebar.conversation.0")


class SlowInput(unittest.TestCase):
    def run_submit(self, show, locked=lambda n: False, stop=lambda n: True, err=0, notice=lambda n: False, box=lambda n: True, broken=False):
        writes, reads, pressed = [], [0], []
        ui = mock.MagicMock()
        ui.active.return_value = False
        ui.set.side_effect = lambda e, k, v: writes.append(v) or err
        ui.wait.side_effect = lambda fn, *a, **k: fn()
        after = lambda: reads[0] - pressed[0] if pressed else 0
        def attr(e, k):
            if k != "AXValue": return True
            reads[0] += 1
            return show(reads[0], writes)
        ui.attr.side_effect = attr
        def by_id(i):
            if i == "send_button": return mock.sentinel.send
            reads[0] += bool(pressed)
            return mock.sentinel.stop if pressed and stop(after()) else None
        ui.by_id.side_effect = by_id
        def press(*a, **k):
            pressed.append(reads[0])
            if broken: raise DeskError("按不下去")
        ui.press.side_effect = press
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_textarea", lambda _: mock.sentinel.ta if not pressed or box(after()) else None), \
                mock.patch.object(core, "media", return_value={}), mock.patch.object(core.time, "sleep"), mock.patch.object(ax, "screen_locked", lambda: locked(reads[0])), \
                mock.patch.object(core, "_task_notice", lambda _: notice(after())), mock.patch.object(core, "_wait_notice", side_effect=errors.NoticeOpen("說明頁")), mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 0.3).__next__):
            try:
                core.submit(ui, "請審這張圖")
                err = None
            except DeskError as e:
                err = e
            return err, writes, len(pressed), (Path(d) / "draft.json").exists()

    def test_text_that_shows_late_is_still_sent(self):
        err, writes, pressed, mark = self.run_submit(lambda n, w: "" if n < 6 or not w else w[-1])
        self.assertEqual((err, writes, pressed, mark), (None, ["請審這張圖"], 1, False))

    def test_text_that_comes_back_is_cleared_again(self):
        err, writes, pressed, mark = self.run_submit(lambda n, w: "請審這張圖" if w[-2:] == ["請審這張圖", ""] else "")
        self.assertIsInstance(err, DeskError)
        self.assertEqual((writes, pressed, mark), (["請審這張圖", "", ""], 0, False))

    def test_mark_stays_when_it_cannot_be_cleared(self):
        err, _, pressed, mark = self.run_submit(lambda n, w: "" if "" not in w else "請審這張圖")
        self.assertEqual((type(err), pressed, mark), (DeskError, 0, True))

    def test_text_the_user_typed_is_left_alone(self):
        err, writes, pressed, _ = self.run_submit(lambda n, w: "" if "" not in w else "使用者打的")
        self.assertEqual((type(err), writes, pressed), (DeskError, ["請審這張圖", ""], 0))

    TEXT = "請審這張圖"

    def test_text_that_never_shows_keeps_the_mark(self):
        err, _, pressed, mark = self.run_submit(lambda n, w: "")
        self.assertEqual((type(err), pressed, mark), (DeskError, 0, True))

    def test_error_code_does_not_mean_the_text_is_missing(self):
        err, writes, pressed, mark = self.run_submit(lambda n, w: "" if n < 6 or not w else w[-1], err=-25204)
        self.assertEqual((err, writes, pressed, mark), (None, [self.TEXT], 1, False))

    def test_slow_start_after_send_is_sent(self):
        left = [3]
        for locked in (lambda n: False, lambda n: n > 14 and left[0] > 0 and not left.insert(0, left.pop(0) - 1)):
            err, writes, pressed, mark = self.run_submit(lambda n, w: w[-1] if w else "", stop=lambda n: n > 60, locked=locked)
            self.assertEqual((err, writes, pressed, mark), (None, [self.TEXT], 1, False))

    def test_no_response_clears_the_text(self):
        err, writes, pressed, mark = self.run_submit(lambda n, w: w[-1] if w else "", stop=lambda n: False)
        self.assertEqual((type(err), writes, pressed, mark), (DeskError, [self.TEXT, "", ""][:len(writes)], 1, False))

    def test_unreadable_box_is_not_an_empty_box(self):
        show = lambda n, w: w[-1] if w else ""
        err, _, pressed, mark = self.run_submit(show, stop=lambda n: False, box=lambda n: n < 30, notice=lambda n: n >= 30)
        self.assertEqual((type(err), pressed, mark), (errors.NoticeOpen, 1, True))
        err, _, pressed, mark = self.run_submit(show, stop=lambda n: False, box=lambda n: False)
        self.assertEqual((err, pressed, mark), (None, 1, True))
        for gone in (lambda n: n > 4, lambda n: n > 40):
            err, _, pressed, _ = self.run_submit(show, stop=lambda n: False, box=gone)
            self.assertEqual((type(err), pressed), (DeskError, 1))
        err, _, pressed, _ = self.run_submit(lambda n, w: None if 5 < n < 9 else show(n, w), stop=lambda n: False)
        self.assertEqual((type(err), pressed), (DeskError, 1))

    def test_gemini_hanging_after_send_is_not_reported_as_unsent(self):
        def dead(n):
            raise errors.NotResponding("Gemini 沒有回應")
        err, _, pressed, mark = self.run_submit(lambda n, w: w[-1] if w else "", stop=dead)
        self.assertEqual((err, pressed, mark), (None, 1, True))
        back = lambda n: dead(n) if n < 20 else n > 25
        err, _, pressed, mark = self.run_submit(lambda n, w: w[-1] if w else "", stop=back)
        self.assertEqual((err, pressed, mark), (None, 1, False))

    def test_gemini_hanging_behind_the_notice_is_not_unsent(self):
        clk, seen = itertools.count(0, 5), []
        def notice(_):
            seen.append(1)
            if len(seen) < 4: raise errors.NotResponding("Gemini 沒有回應")
            return len(seen) < 6
        for limit, sent in ((600, "sent"), (10, None)):
            seen.clear()
            with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_task_notice", notice), mock.patch.object(core, "_sent", return_value="sent"), \
                    mock.patch.object(core.time, "sleep"), mock.patch.object(core.time, "monotonic", side_effect=clk.__next__):
                core._mark_draft(self.TEXT)
                if sent:
                    self.assertIsNone(core._wait_notice(mock.MagicMock(), "ta", self.TEXT, None, limit))
                else:
                    self.assertRaises(errors.NoticeOpen, core._wait_notice, mock.MagicMock(), "ta", self.TEXT, None, limit)
                self.assertEqual((Path(d) / "draft.json").exists(), not sent)

    def test_late_notice_is_waited_for(self):
        show = lambda n, w: w[-1] if w else ""
        for broken in (False, True):
            err, writes, pressed, mark = self.run_submit(show, stop=lambda n: False, notice=lambda n: n > 50, broken=broken)
            self.assertEqual((type(err), writes, pressed, mark), (errors.NoticeOpen, [self.TEXT], 1, True))

    def test_failed_press_that_went_through_is_sent(self):
        err, writes, pressed, mark = self.run_submit(lambda n, w: w[-1] if w else "", stop=lambda n: n > 40, broken=True)
        self.assertEqual((err, writes, pressed, mark), (None, [self.TEXT], 1, False))

    def hands_off(self, mark, reads):
        ui, writes = mock.MagicMock(), []
        ui.active.return_value = False
        ui.set.side_effect = lambda e, k, v: writes.append(v) or 0
        ui.attr.side_effect = lambda e, k: reads.pop(0) if len(reads) > 1 else reads[0]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_textarea", lambda _: mock.sentinel.ta), \
                mock.patch.object(core.time, "sleep"), mock.patch.object(ax, "screen_locked", return_value=False):
            core._save("draft.json", mark)
            try:
                core._hands_off(ui)
                err = None
            except errors.Busy as e:
                err = e
            return err, writes, (Path(d) / "draft.json").exists()

    def test_leftover_is_cleared_by_the_next_job(self):
        long = "請審這份文件的每一段。" * 10
        for mark in ({"text": long}, {"sha": core._digest(long)}):
            err, writes, left = self.hands_off(mark, [long, long, long, long, ""])
            self.assertEqual((err, set(writes), left), (None, {""}, False))
        self.assertEqual(self.hands_off({"text": long}, [long[:50], long[:50], ""])[::2], (None, False))

    def test_leftover_that_stays_keeps_the_mark(self):
        err, _, left = self.hands_off({"text": self.TEXT}, [self.TEXT])
        self.assertEqual((type(err), left), (errors.Busy, True))
        self.assertNotIn("使用者還沒送出", str(err))

    def test_user_text_is_never_cleared_by_the_next_job(self):
        err, writes, _ = self.hands_off({"text": self.TEXT}, ["使用者打的"])
        self.assertEqual((type(err), writes), (errors.Busy, []))

    def test_text_typed_while_waiting_is_never_cleared(self):
        err, writes, pressed, _ = self.run_submit(lambda n, w: "" if n < 4 else "使用者打的")
        self.assertEqual((type(err), writes, pressed), (DeskError, ["請審這張圖"], 0))

    def test_cut_off_text_is_ours(self):
        long = "第一行\n" + "請審這份文件" * 20
        for now, ours in ((long.replace("\n", " "), True), (long[:60], True), ("請審", False), (long + "再加一句", False), ("使用者打的", False)):
            self.assertEqual(core._ours(now, long), ours, now[:20])

    def test_lock_while_filling_keeps_the_mark(self):
        err, _, pressed, mark = self.run_submit(lambda n, w: "", locked=lambda n: n > 3)
        self.assertEqual((type(err), pressed, mark), (errors.Locked, 0, True))


class ReadmeExamples(unittest.TestCase):
    def test_install_command_is_pinned_to_this_version(self):
        from gemcue import __version__
        root, want = Path(__file__).parent.parent, f"git+https://github.com/shiyulab-tw/{'gemcue' if MAC_FILES.is_dir() else 'gemcue-windows'}@v{__version__}"
        for f in ("docs/manual.md", "docs/manual.en.md", "docs/manual.ja.md", *(("site/index.html", "site/en/index.html", "site/ja/index.html") if MAC_FILES.is_dir() else ())):
            text = (root / f).read_text(encoding="utf-8")
            self.assertGreaterEqual(text.count(want), 1, f)
            self.assertEqual(text.count("git+https://github.com/shiyulab-tw/gemcue"), text.count(want), f)

    ROOT = Path(__file__).resolve().parents[1]

    def run_line(self, line, d, sent):
        import shlex
        argv = shlex.split(line)[1:]
        for flag, make in (("--file", lambda p: p.write_bytes(b"x")), ("--folder", lambda p: p.mkdir(exist_ok=True))):
            for name in (v for k, v in zip(argv, argv[1:]) if k == flag):
                make(Path(d) / name)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as c, \
                mock.patch.object(core, "run", side_effect=lambda **kw: (sent.append(kw), ({"status": "ok", "reply": ""}, 0))[1]):
            cli.main(argv)
        return c.exception.code, err.getvalue()

    def test_prompt_file_that_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "state"):
            f = Path(d) / "要求.txt"
            for data, code, say in (("中文".encode("big5"), 2, "UTF-8"), (None, 2, "讀不到"), ("\ufeff你好".encode(), 0, "")):
                f.unlink(missing_ok=True)
                if data is not None:
                    f.write_bytes(data)
                sent = []
                rc, err = self.run_line(f"gemcue --prompt-file {f} --mode chat --model Neon --effort low", d, sent)
                self.assertEqual((rc, say in err, "內部錯誤" in err), (code, True, False), err)
                self.assertEqual([s["prompt"] for s in sent], [] if code else ["你好"])

    def test_every_send_example_is_accepted(self):
        import re
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        for f in ("docs/manual.md", "docs/manual.en.md", "docs/manual.ja.md"):
            text = (self.ROOT / f).read_text(encoding="utf-8")
            lines = re.findall(r"^gemcue -p .*$", text, re.M)
            self.assertGreaterEqual(len(lines), 5 if MAC_FILES.is_dir() else 4, f)
            setup = re.findall(r"^gemcue config default .*$", text, re.M)
            self.assertEqual(len(setup), 1, f"{f} 要寫怎麼設預設")
            with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as state, mock.patch.object(core, "STATE", Path(state)):
                os.chdir(d)
                rc, err = self.run_line(setup[0], d, [])
                self.assertEqual(rc, 0, err)
                for line in lines:
                    sent = []
                    rc, err = self.run_line(line, d, sent)
                    self.assertEqual((rc, len(sent)), (0, 1), f"{f}: {line}\n{err}")
                os.chdir(old)


class InitWaitsForSignIn(unittest.TestCase):
    def run_it(self, buttons, active):
        ui, said = mock.Mock(), []

        def button(_):
            b = buttons.pop(0) if len(buttons) > 1 else buttons[0]
            if isinstance(b, Exception):
                raise b
            return b
        ui.button.side_effect = button
        ui.active.side_effect = lambda: active.pop(0) if len(active) > 1 else active[0]

        def wait(fn, timeout, what, every=0.3):
            for _ in range(50):
                if r := fn():
                    return r
            raise DeskError(what)
        ui.wait.side_effect = wait
        core._signed_in(ui, said.append, 300)
        return said

    def test_signed_in_already(self):
        self.assertEqual(self.run_it(["new"], [True]), [])

    def test_waits_until_signed_in(self):
        said = self.run_it([None, None, None, "new"], [True])
        self.assertEqual(len(said), 1)
        self.assertIn("登入", said[0])

    def test_sign_in_window_is_not_the_main_window(self):
        gone = NotReady("Gemini 沒有開著的視窗")
        said = self.run_it([gone, gone, gone, "new"], [True])
        self.assertEqual(len(said), 1)
        self.assertIn("登入", said[0])

    def test_quitting_or_locking_is_not_waiting_for_sign_in(self):
        for e in (NotRunning("沒開"), core.Locked("鎖")):
            with self.assertRaises(type(e)):
                self.run_it([e], [True])

    def test_asks_to_come_back_after_signing_in_elsewhere(self):
        said = self.run_it([None, None, "new"], [False, False, True])
        self.assertEqual(len(said), 2)
        self.assertIn("點一下 Gemini", said[1])

    def test_gives_up_with_a_clear_reason(self):
        with self.assertRaisesRegex(DeskError, "登入"):
            self.run_it([None], [True])


class PressReportsFailure(unittest.TestCase):
    def ui(self, code):
        ui = ax.UI.__new__(ax.UI)
        ui.A = mock.Mock()
        ui.A.AXUIElementPerformAction.return_value = code
        ui.fresh = lambda: None
        return ui

    def test_failure_code_is_left_to_the_check_after_it(self):
        for code in (0, -25200, -25204, -25205):
            self.ui(code).press("row", "switch chat")

    def test_other_codes_still_stop(self):
        for code in (-25201, -25202, -25206, -25211):
            with self.assertRaises(DeskError):
                self.ui(code).press("row", "switch chat")


class DoctorVersion(unittest.TestCase):
    def run_(self, version, box=True):
        import plistlib
        with tempfile.TemporaryDirectory() as d:
            app = Path(d) / "Gemini.app"
            (app / "Contents").mkdir(parents=True)
            (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version}))
            with mock.patch.object(ax, "app_path", return_value=app), mock.patch.object(ax, "running", return_value=True), \
                    mock.patch.object(ax, "trusted", return_value=True), mock.patch.object(ax, "responding", return_value=True), mock.patch.object(ax, "host_app", return_value="x"), \
                    mock.patch.object(ax, "screen_locked", return_value=False), mock.patch.object(core, "slots", return_value={}), mock.patch.object(core, "input_box", return_value=box):
                got = []
                for argv in (["--json"], []):
                    with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                        self.assertEqual(cli.cmd_doctor(argv), 0)
                    got.append(out.getvalue())
        return json.loads(got[0]), got[1]

    def test_tested_and_untested(self):
        r, text = self.run_(ax.TESTED[-1] + ".5.1849")
        self.assertTrue(r["gemini_tested"])
        r, text = self.run_("9.99.1")
        self.assertFalse(r["gemini_tested"])
        self.assertEqual((r["status"], r["code"]), ("ok", 0))
        self.assertIn(ax.TESTED[-1], text)

    def test_missing_input_box_is_a_note(self):
        for box, noted in ((False, True), (True, False), (None, False)):
            r, text = self.run_(ax.TESTED[-1] + ".5.1849", box)
            self.assertEqual((r["code"], r.get("input_box"), "沒有顯示輸入框" in text), (0, box, noted))


class NeedsUserPage(unittest.TestCase):
    def ui(self, box=False, error=None):
        ui = mock.MagicMock()
        ui.by_id.return_value = None
        ui.first.side_effect = lambda *a, **k: mock.sentinel.box if box else None
        ui.button.side_effect = lambda n: mock.sentinel.new if "new" in n else None

        def wait(fn, *a, **k):
            if error:
                raise error
            if got := fn():
                return got
            raise DeskError("等不到")
        ui.wait.side_effect = wait
        return ui

    def names(self):
        return mock.patch.object(core, "names", lambda *k: {"new"} if k[0] == "SIDEBAR_NEW_CHAT_TITLE" else {"history"})

    def stops(self, call, ui):
        with self.assertRaises(errors.NeedsUser) as e:
            call(ui)
        self.assertEqual((e.exception.code, e.exception.reason, e.exception.sent), (3, "gemini_needs_user", False))

    def test_new_chat_is_not_called_unsupported(self):
        for task in (True, False):
            with self.names(), mock.patch.object(core, "_hands_off"), mock.patch.object(core.time, "sleep"):
                self.stops(lambda ui: core.open_composer(ui, task), self.ui())
                ui = self.ui()
                ui.button.side_effect = lambda n: None
                self.stops(lambda ui: core.open_composer(ui, task), ui)
        with self.names(), mock.patch.object(core, "_hands_off"), mock.patch.object(core.time, "sleep"):
            with self.assertRaises(errors.Unavailable):
                core.open_composer(self.ui(box=True), True)

    def test_model_menu_is_not_called_slow(self):
        for had in (True, False):
            with mock.patch.object(core, "_had_choice", return_value=had), mock.patch.object(core, "_still_none", side_effect=AssertionError("不能記成沒得選")):
                self.stops(lambda ui: core._choose(ui, "strongest", None, {}), self.ui())
        with mock.patch.object(core, "_had_choice", return_value=True), mock.patch.object(core, "_still_none", return_value=False):
            with self.assertRaises(errors.Busy):
                core._choose(self.ui(box=True), "strongest", None, {})

    def slow(self, button, late):
        ui, waits = self.ui(), []
        ui.first.side_effect = lambda *a, **k: mock.sentinel.box if len(waits) > 1 else None
        ui.by_id.side_effect = lambda i: mock.sentinel.button if late and i == button and len(waits) > 1 else None

        def wait(fn, *a, **k):
            waits.append(a)
            if got := fn():
                return got
            raise DeskError("等不到")
        ui.wait.side_effect = wait
        return ui

    def test_slow_page_is_looked_at_again(self):
        with self.names(), mock.patch.object(core, "_hands_off"), mock.patch.object(core.time, "sleep"):
            for task, want in ((True, "chat-input-mode-assign"), (False, "chat-input-mode-ask")):
                ui = self.slow(want, True)
                core.open_composer(ui, task)
                self.assertEqual(ui.press.call_args_list[-1].args[0], mock.sentinel.button)
            with self.assertRaises(errors.Unavailable):
                core.open_composer(self.slow("chat-input-mode-assign", False), True)
        with mock.patch.object(core, "_had_choice", return_value=False), mock.patch.object(core, "_seen_again") as seen, mock.patch.object(core, "select_model", return_value="x"):
            core._choose(self.slow("tab_stop_model_selector", True), "strongest", None, {})
            seen.assert_called_once_with(core.MENU)

    def test_reserved_chats_are_not_called_deleted(self):
        slot = {"stage": "/s", "chat": "sidebar.conversation.1", "owner": "me"}
        for box, side, error in ((False, None, errors.NeedsUser), (False, "late", errors.Busy), (True, None, errors.NotReady), (False, "list", errors.NotReady)):
            ui, waits = self.ui(box=box), []
            if side == "late":
                ui.first.side_effect = lambda *a, **k: mock.sentinel.box if waits else None
                wait = ui.wait.side_effect
                ui.wait.side_effect = lambda *a, **k: (waits.append(1), wait(*a, **k))[1]
            with mock.patch.object(core, "_owner", return_value="me"), mock.patch.object(core, "_free_slots", return_value=[("slot-1", slot)]), \
                    mock.patch.object(core, "_find_row", return_value=None), mock.patch.object(core, "_side", return_value=(side if side == "list" else None, None)):
                with self.assertRaises(error) as e:
                    core._take_slot(ui, {"cwd": "/p"})
            self.assertEqual(("找不到了" in str(e.exception), "展開" in str(e.exception)), (side == "list", box and side is None), side)

    def side(self, shown, works=True, box=True):
        ui, self.looks, self.pressed = self.ui(box=box), 0, 0
        ui.by_id.side_effect = lambda i: mock.sentinel.toggle if i == "sidebar_toggle" else None

        def see(_):
            self.looks += 1
            return ("LIST" if works and self.pressed % 2 or shown is not None and self.looks >= shown else None), None

        def press(e, *a, **k):
            self.assertEqual(e, mock.sentinel.toggle)
            self.pressed += 1
        ui.press.side_effect = press
        with mock.patch.object(core, "_side", side_effect=see), mock.patch.object(core.time, "sleep"):
            return core._show_side(ui), self.pressed

    def test_collapsed_sidebar_is_opened(self):
        self.assertEqual(self.side(1), (True, 0))
        self.assertEqual(self.side(3), (True, 0))
        self.assertEqual(self.side(None), (True, 1))
        self.assertEqual(self.side(None, works=False), (False, 2))
        self.assertEqual(self.side(None, box=False), (None, 0))

    def test_account_without_any_chat_is_not_stopped(self):
        for have, stopped in (({}, False), ({"slot-1": {}}, True)):
            with mock.patch.object(core, "_show_side", return_value=False), mock.patch.object(core, "slots", return_value=have):
                if stopped:
                    with self.assertRaisesRegex(errors.NotReady, "展開側欄"):
                        core._need_side(self.ui(box=True))
                else:
                    core._need_side(self.ui(box=True))

    def test_init_does_not_rebuild_chats_it_cannot_see(self):
        made = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "UI", lambda: self.ui()), mock.patch.object(core.files, "prepare"), \
                mock.patch.object(core, "slots", return_value={"slot-1": {"stage": "/s", "chat": "c", "jobs": 0, "job": None}}), mock.patch.object(core, "_side", return_value=(None, None)), \
                mock.patch.object(core, "_find_row", return_value=None), mock.patch.object(core, "_make_slots", side_effect=lambda *a, **k: made.append(1)), mock.patch.object(core, "_signed_in"), mock.patch.object(core, "_note_choice"):
            with self.assertRaises(errors.NeedsUser) as e:
                core.init(1, lambda m: None, 10)
        self.assertEqual((made, "gemcue init" in str(e.exception), "沒有送出" in str(e.exception)), ([], True, False))

    def test_init_stops_when_the_sidebar_stays_closed(self):
        made = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "UI", lambda: self.ui(box=True)), mock.patch.object(core.files, "prepare"), \
                mock.patch.object(core, "slots", return_value={"slot-1": {"stage": "/s", "chat": "c", "jobs": 0, "job": None}}), mock.patch.object(core, "_side", return_value=(None, None)), mock.patch.object(core.time, "sleep"), \
                mock.patch.object(core, "_find_row", return_value=None), mock.patch.object(core, "_make_slots", side_effect=lambda *a, **k: made.append(1)), mock.patch.object(core, "_signed_in"), mock.patch.object(core, "_note_choice"):
            with self.assertRaisesRegex(errors.NotReady, "展開側欄"):
                core.init(1, lambda m: None, 10)
        self.assertEqual(made, [])

    def test_sent_job_is_not_closed_on_such_a_page(self):
        for side, error in ((None, errors.Busy), ("list", errors.ChatUnknown)):
            st = {"id": "a1", "chat": "", "pending": True, "head": "x"}
            with mock.patch.object(core, "_here", return_value=False), mock.patch.object(core, "_side", return_value=(side, None)), mock.patch.object(core, "save_job"):
                with self.assertRaises(error):
                    core._go(self.ui(), st)
            self.assertEqual((st["pending"], bool(st.get("lost"))), (side is None, side is not None))

    def test_closed_or_silent_app_is_not_a_missing_button(self):
        for error in (errors.NotRunning("關了"), errors.NotResponding("不回應"), errors.Locked("鎖屏")):
            with self.assertRaises(type(error)):
                core._look(self.ui(error=error), lambda: None, 1, "按鈕")

    def test_nothing_is_filled_or_pressed(self):
        ui = self.ui()
        with mock.patch.object(core, "_mark_draft") as mark:
            self.stops(lambda ui: core.submit(ui, "內容"), ui)
        self.assertEqual((ui.set.call_count, ui.press.call_count, mark.call_count), (0, 0, 0))

    def test_locked_screen_still_waits(self):
        with self.assertRaises(errors.Locked):
            core._need_box(self.ui(error=errors.Locked("鎖屏")))

    def test_agents_are_told_what_to_do(self):
        from gemcue import mcp
        self.assertNotIn("gemcue_doctor", mcp._next("gemcue_send", 3, {"reason": "gemini_needs_user"}))
        for name in ("guide", "AGENTS"):
            for lang in ("", ".en", ".ja"):
                self.assertIn("gemini_needs_user", (Path(core.__file__).parent / f"{name}{lang}.md").read_text(encoding="utf-8"), name + lang)


class Mcp(unittest.TestCase):
    def serve(self, msgs, run=None, before=None):
        from gemcue import mcp
        out = io.StringIO()
        s = mcp.Server(out, run=run or (lambda argv, cwd, limit=None: (0, {"status": "ok", "argv": argv, "cwd": cwd})))
        if before:
            before(s, out)
        s.serve(json.dumps(m) if not isinstance(m, str) else m for m in msgs)
        lines = out.getvalue().splitlines()
        return [json.loads(x) for x in lines], s

    def init(self, version="2025-06-18", caps=None):
        return {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": version, "capabilities": caps or {}, "clientInfo": {"name": "t"}}}

    def call(self, rid, name, **args):
        return {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": args}}

    def test_handshake_and_list(self):
        r, _ = self.serve([self.init("2024-11-05"), {"jsonrpc": "2.0", "method": "notifications/initialized"},
                           {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["result"]["protocolVersion"], "2024-11-05")
        self.assertIn("instructions", r[0]["result"])
        self.assertEqual([t["name"] for t in r[1]["result"]["tools"]], ["gemcue_send", "gemcue_wait", "gemcue_read", "gemcue_fetch", "gemcue_doctor"])

    def test_unknown_version_gets_latest(self):
        r, _ = self.serve([self.init("1999-01-01")])
        self.assertEqual(r[0]["result"]["protocolVersion"], "2025-06-18")

    def test_send_ok_and_running(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []

            def run(argv, cwd, limit=None):
                calls.append((argv, cwd))
                return (0, {"status": "ok", "reply": "好"}) if "嗨" in argv else (124, {"status": "error", "code": 124, "job": "abc123", "sent": True})
            r, _ = self.serve([self.init(), self.call(2, "gemcue_send", prompt="嗨", project_dir=d, mode="chat"),
                               self.call(3, "gemcue_send", prompt="長", project_dir=d, wait_seconds=999)], run=run)
        ok, run2 = sorted(r[1:], key=lambda x: x["id"])
        calls.sort(key=lambda c: "嗨" not in c[0])
        self.assertFalse(ok["result"]["isError"])
        self.assertEqual(ok["result"]["structuredContent"]["reply"], "好")
        self.assertEqual(json.loads(ok["result"]["content"][0]["text"])["reply"], "好")
        self.assertEqual(calls[0][1], d)
        self.assertIn("--no-apply", calls[0][0])
        self.assertEqual(calls[0][0][calls[0][0].index("--mode") + 1], "chat")
        self.assertEqual(calls[1][0][calls[1][0].index("--timeout") + 1], "30")
        self.assertFalse(run2["result"]["isError"])
        self.assertEqual(run2["result"]["structuredContent"]["status"], "running")
        self.assertIn("gemcue_wait", run2["result"]["structuredContent"]["next"])

    def test_failure_is_tool_error(self):
        with tempfile.TemporaryDirectory() as d:
            r, _ = self.serve([self.init(), self.call(2, "gemcue_send", prompt="x", project_dir=d)],
                              run=lambda argv, cwd, limit=None: (3, {"status": "error", "code": 3, "error": "沒有權限"}))
        res = r[1]["result"]
        self.assertTrue(res["isError"])
        self.assertIn("gemcue_doctor", res["structuredContent"]["next"])

    def test_needs_project_dir(self):
        r, _ = self.serve([self.init(), self.call(2, "gemcue_send", prompt="x")])
        self.assertTrue(r[1]["result"]["isError"])
        self.assertEqual(r[1]["result"]["structuredContent"]["code"], 2)

    def test_roots_used_as_project(self):
        with tempfile.TemporaryDirectory() as d:
            seen = []
            r, _ = self.serve([self.init(caps={"roots": {}}), {"jsonrpc": "2.0", "method": "notifications/initialized"},
                               {"jsonrpc": "2.0", "id": "gemcue-roots-1", "result": {"roots": [{"uri": Path(d).as_uri()}]}},
                               self.call(2, "gemcue_read", job="abc")], run=lambda argv, cwd, limit=None: seen.append(cwd) or (0, {"status": "ok"}))
        self.assertEqual(r[1]["method"], "roots/list")
        self.assertEqual(seen, [d])

    def test_root_paths_on_windows(self):
        import nturl2path
        from gemcue import mcp
        self.assertEqual(Path(mcp._path_of("file:///Users/a/My%20Lab")), Path("/Users/a/My Lab"))
        with mock.patch.object(mcp, "url2pathname", nturl2path.url2pathname):
            self.assertEqual(mcp._path_of("file:///C:/My%20Lab/x"), "C:\\My Lab\\x")
        self.assertIsNone(mcp._path_of("https://example.com/x"))

    def test_protocol_errors(self):
        r, _ = self.serve([self.init(), "{壞掉", {"jsonrpc": "2.0", "id": 5, "method": "nope"}, self.call(6, "nope")])
        self.assertEqual(r[1]["error"]["code"], -32700)
        self.assertEqual(r[2]["error"]["code"], -32601)
        self.assertEqual(r[3]["error"]["code"], -32602)

    def test_ping_while_tool_runs(self):
        go = threading.Event()

        def run(argv, cwd, limit=None):
            go.wait(5)
            return 0, {"status": "ok"}

        class Out(io.StringIO):
            def write(s, x):
                if '"id": 9' in x:
                    go.set()
                return super().write(x)
        from gemcue import mcp
        out = Out()
        s = mcp.Server(out, run=run)
        s.serve(json.dumps(m) for m in [self.init(), self.call(2, "gemcue_doctor"), {"jsonrpc": "2.0", "id": 9, "method": "ping"}])
        ids = [json.loads(x)["id"] for x in out.getvalue().splitlines()]
        self.assertEqual(ids, [1, 9, 2])

    def test_cancelled_gets_no_reply(self):
        go = threading.Event()
        from gemcue import mcp
        out = io.StringIO()
        s = mcp.Server(out, run=lambda argv, cwd, limit=None: go.wait(5) and (0, {"status": "ok"}))
        msgs = [self.init(), self.call(2, "gemcue_doctor"), {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 2}}]
        for m in msgs:
            s.handle(json.dumps(m))
        go.set()
        s.pool.shutdown(wait=True)
        self.assertEqual([json.loads(x)["id"] for x in out.getvalue().splitlines()], [1])

    def test_bad_params_still_answered(self):
        def boom(argv, cwd, limit=None):
            raise RuntimeError("壞了")
        with tempfile.TemporaryDirectory() as d:
            r, _ = self.serve([self.init(), {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": "x"},
                               {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "gemcue_read", "arguments": "x"}},
                               self.call(6, "gemcue_read", project_dir=d)], run=boom)
        got = {x["id"]: x for x in r[1:]}
        self.assertEqual(set(got), {4, 5, 6})
        self.assertEqual(got[4]["error"]["code"], -32602)
        self.assertTrue(got[5]["result"]["isError"])
        self.assertTrue(got[6]["result"]["isError"])

    def test_runner_rejects_non_object(self):
        from gemcue import mcp
        with tempfile.TemporaryDirectory() as d, mock.patch.object(mcp, "gemcue_cmd", return_value=[sys.executable, "-c", "print('[1]')"]):
            code, res = mcp.run_gemcue([], d)
        self.assertEqual((res["status"], res["code"]), ("error", 1))

    def test_watchdog_sigterm(self):
        from gemcue import mcp
        with tempfile.TemporaryDirectory() as d, mock.patch.object(mcp, "gemcue_cmd", return_value=[sys.executable, "-c", "import time; time.sleep(30)"]):
            t0 = time.monotonic()
            code, res = mcp.run_gemcue([], d, limit=0.5)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(code, -15)
        self.assertEqual(res["status"], "error")

    def test_watchdog_kills_stuck_cleanup(self):
        from gemcue import mcp
        code_ = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('', flush=True); time.sleep(30)"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(mcp, "gemcue_cmd", return_value=[sys.executable, "-c", code_]), \
                mock.patch.object(mcp, "KILL_AFTER", 0.5):
            t0 = time.monotonic()
            code, res = mcp.run_gemcue([], d, limit=1)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(code, -9)
        self.assertIn("gemcue_wait", mcp._next("gemcue_send", code, res))
        self.assertIn("gemcue_wait", mcp._next("gemcue_send", 143, {}))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), self.assertRaises(core.UsageError) as c:
            core.find_job(pending=True)
        self.assertIn("可以重新呼叫" if core.T("zh", "en") == "zh" else "call it again", mcp._next("gemcue_wait", 2, {"reason": c.exception.reason}))

    def test_fetch_args_have_budget(self):
        from gemcue import mcp
        v, w = mcp._argv("gemcue_fetch", {"job": "abc"})
        self.assertEqual((w, v[v.index("--budget") + 1]), (20, "20"))
        self.assertEqual(mcp._argv("gemcue_fetch", {"wait_seconds": 99})[1], 30)

    def test_print_config(self):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_mcp(["--print-config", "--json"]), 0)
        r = json.loads(out.getvalue())
        self.assertEqual(r["schema"], cli.SCHEMA)
        self.assertIn("Claude Code", r["clients"])


class Markdown(unittest.TestCase):
    def test_gemini_reply(self):
        html = ('<h2>測試</h2><p>有 <strong>粗體</strong>、<code>a&lt;b</code>、<a href="https://x.y">連結</a>。</p>'
                '<ul><li><p>一</p><ul><li><p>二</p></li></ul></li><li><p>三</p></li></ul><ol><li><p>甲</p></li><li><p>乙</p></li></ol>'
                '<table><tr><th><p>A</p></th><th><p>B</p></th></tr><tr><td><p>1|2</p></td><td><p>3</p></td></tr></table>'
                '<blockquote><p>引用</p></blockquote><pre><code class="language-python">if a:\n    b\n</code></pre><p>完</p>')
        self.assertEqual(from_html(html), """## 測試

有 **粗體**、`a<b`、[連結](https://x.y)。

- 一
  - 二
- 三

1. 甲
2. 乙

| A | B |
| --- | --- |
| 1\\|2 | 3 |

> 引用

```python
if a:
    b
```

完""")


class Background(unittest.TestCase):
    OPEN_ONLY = '["open", "-b", bundle, *paths]'

    def test_open_folder_only_in_setup_and_only_in_front(self):
        src = Path(core.__file__).read_text()
        self.assertEqual((src.count("open_folder("), src.count("attach(ui")), (1, 2))
        self.assertIn("ui.open_folder(stage)", inspect.getsource(core.attach))
        self.assertIn("attach(ui, stage)", inspect.getsource(core._make_slots))
        ui = mock.Mock(active=lambda: False)
        with mock.patch("subprocess.run") as run, self.assertRaises(DeskError):
            UI.open_folder(ui, "/tmp/x")
        run.assert_not_called()

    def test_take_front_only_in_idle_init(self):
        from gemcue import ax
        src = Path(ax.__file__).read_text()
        self.assertEqual(src.count("_open_b("), 4)
        core_src = Path(core.__file__).read_text()
        self.assertEqual(core_src.count("take_front("), 1)
        src = inspect.getsource(core._init_once)
        self.assertIn("ui.take_front()", src)
        self.assertIn("if idle:", src.split("ui.take_front()")[0].split("try:")[-1])
        ui = mock.Mock(active=lambda: False)
        with mock.patch("subprocess.run") as run:
            UI.give_back(ui, "com.apple.Terminal")
        run.assert_not_called()
        ui = mock.Mock(active=lambda: True)
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stderr="-600")):
            UI.give_back(ui, "com.apple.universalcontrol")

    def test_no_foreground_code(self):
        for f in (Path(core.__file__).parent).glob("*.py"):
            src = f.read_text()
            if f.name == "ax.py":
                self.assertEqual(src.count(self.OPEN_ONLY), 1)
                src = src.replace(self.OPEN_ONLY, "")
            if f.name == "card.py":
                self.assertEqual(src.count("openURL_(NSURL.URLWithString_(SETTINGS))"), 1)
                src = src.replace("openURL_(NSURL.URLWithString_(SETTINGS))", "")
        callers = [f.name for f in Path(core.__file__).parent.glob("*.py") if "open_settings()" in f.read_text()]
        self.assertEqual(sorted(callers), ["card.py", "cli.py"])
        self.assertEqual(Path(cli.__file__).read_text().count("card.open_settings()"), 1)
        for f in (Path(core.__file__).parent).glob("*.py"):
            src = f.read_text().replace(self.OPEN_ONLY, "").replace("openURL_(NSURL.URLWithString_(SETTINGS))", "")
            if f.name == "upload.py":
                self.assertEqual(src.count("UNIFIED_TOOL_PICKER_ATTACH"), 1)
                src = src.replace("UNIFIED_TOOL_PICKER_ATTACH", "")
            if f.name == "ax.py":
                self.assertEqual(src.count('A.AXUIElementPerformAction(w, "AXRaise")'), 1)
                src = src.replace('A.AXUIElementPerformAction(w, "AXRaise")', "")
                lifted = 'A.AXUIElementPerformAction(ui.main(), "AXRaise")'
                self.assertEqual((src.count(lifted), inspect.getsource(ax.lift).count(lifted)), (1, 1))
                self.assertEqual([g.name for g in sorted(f.parent.glob("*.py")) if re.search(r"(?<!def )\blift\(", g.read_text(encoding="utf-8"))], ["upload.py"])
                src = src.replace(lifted, "")
            for bad in ("activateWithOptions", "activateIgnoringOtherApps", "AXRaise", "AXFrontmost", "CGEventPost",
                        "CGWarpMouse", "osascript", "pyautogui", '"open"', "openURL", "CHAT_INPUT_CONNECTED_FOLDER",
                        "webbrowser", "UNIFIED_TOOL_PICKER_ATTACH", "RESPONSE_ACTIONS_MORE"):
                self.assertNotIn(bad, src, f.name)


class Prompt(unittest.TestCase):
    def args(self, *a):
        return cli.build().parse_args(a)

    def test_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.md"
            f.write_text("內容")
            self.assertEqual(cli.build_prompt(self.args("-p", "審", "--file", str(f))), ("審\n\n=== a.md ===\n內容", []))
            (Path(d) / "b.png").write_bytes(b"\x89PNG\xff\xfe")
            (Path(d) / ".env").write_text("K=1")
            text, att = cli.build_prompt(self.args("-p", "看圖", "--file", str(Path(d) / "b.png")))
            self.assertEqual((text, [p.name for p in att]), ("看圖", ["b.png"]))
            for bad in (("--file", str(Path(d) / "b.png")), ("-p", "x", "--file", str(Path(d) / ".env")), ("--file", str(Path(d) / "none")), (),
                        ("-p", "x", "--folder", d, "--file", str(f))):
                with self.assertRaises(UsageError):
                    cli.build_prompt(self.args(*bad))

    def test_same_name_attachments_refused(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(UsageError):
            files.copy_files([Path("/a/x.png"), Path("/b/X.png")], Path(d))

    def test_never_types_over_the_user(self):
        for active, draft in ((True, ""), (False, "打到一半")):
            ui = mock.Mock(**{"active.return_value": active})
            with mock.patch.object(core, "_draft", lambda _: draft), self.assertRaises(Busy):
                core._hands_off(ui)
        for active, text in ((False, "打到一半"), (True, "")):
            ui = mock.Mock(**{"attr.return_value": text, "active.return_value": active})
            with self.assertRaises(Busy):
                core.submit(ui, "新的工作")
            ui.set.assert_not_called()

    @mock.patch.object(core.time, "sleep", lambda s: None)
    @mock.patch.object(core.time, "monotonic", side_effect=itertools.count(0, 0.5).__next__)
    def test_no_resend_when_send_unconfirmed(self, _clock):
        ui = mock.Mock(**{"attr.return_value": "", "active.return_value": False, "by_id.return_value": None})
        ui.set.return_value = 0
        texts = iter(["", "新的工作"])
        ui.attr.side_effect = lambda e, k: next(texts, "新的工作") if k == "AXValue" else True
        with mock.patch.object(core.time, "sleep"), mock.patch.object(core.time, "time", side_effect=range(0, 100, 3)), \
                self.assertRaises(DeskError):
            core.submit(ui, "新的工作")
        self.assertEqual(ui.press.call_count, 1)

    def test_init_may_run_in_front(self):
        ui = mock.Mock(**{"active.return_value": True})
        with mock.patch.object(core, "_draft", lambda _: ""):
            core._hands_off(ui, at_desk=True)
            with self.assertRaises(Busy):
                core.open_composer(ui, False)
        ui.press.assert_not_called()

    def test_model_is_left_where_the_job_put_it(self):
        self.assertFalse(hasattr(core, "restore"))
        self.assertNotIn("not_restored", Path(core.__file__).read_text(encoding="utf-8"))

    def test_fastest_is_a_named_model(self):
        menu = ["自動、根據需求調整回覆", "全天候貼心協助、Helium", "深入分析、Neon"]
        for ok, want in (({"自動": True, "Helium": True, "Neon": True}, menu[1]), ({"自動": True}, menu[0])):
            with mock.patch.object(core, "usable", return_value=ok):
                self.assertEqual(core.tier(menu, "fastest"), want)

    def test_bad_done_file_still_closes_the_job(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "state"):
            stage = Path(d) / "stage"
            stage.mkdir()
            (stage / files.DONE).symlink_to("/etc/hosts")
            core.save_job({"id": "a", "folder": d, "stage": str(stage), "cwd": d, "started": 1, "pending": True, "apply": False})
            with mock.patch.object(core.time, "sleep"), self.assertRaises(DeskError):
                core.run(resume=True, job="a")
            self.assertFalse(core.load_job("a")["pending"])

    def test_sidebar_label_with_status(self):
        self.assertTrue(core.same_chat("審查，已有結果", "審查"))
        self.assertTrue(core.same_chat("審查", "審查"))
        self.assertFalse(core.same_chat("審查報告", "審查"))

    def test_refuses_home_and_stage(self):
        for bad in ("/", "~", str(files.ROOT)):
            with self.assertRaises(UsageError):
                cli.folder_of(self.args("--folder", bad))


class Staged(unittest.TestCase):
    def test_stage_guard_covers_recorded_slots(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d).resolve()
            with mock.patch.object(files, "ROOT", d / "New"), \
                    mock.patch.object(core, "slots", return_value={"slot-1": {"stage": str(d / "Old" / "slot-1")}}):
                self.assertTrue(cli.staged(d / "Old" / "slot-1" / "a.png"))
                self.assertTrue(cli.staged(d / "New" / "slot-2"))
                self.assertFalse(cli.staged(d / "Other"))


class HalfCopied(unittest.TestCase):
    def test_already_copied_file_is_not_a_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            stage, dst = Path(d) / "s", Path(d) / "d"
            stage.mkdir(), dst.mkdir()
            (dst / "a.py").write_text("old")
            source = {"a.py": files.sig(dst / "a.py")}
            before = files.snapshot(stage)
            (stage / "a.py").write_text("new!")
            (dst / "a.py").write_text("new!")
            res, _, ours = files.copy_back(stage, dst, before, True, {}, source)
            self.assertEqual((res["conflicts"], res["modified"]), ([], ["a.py"]))
            self.assertIn("a.py", ours)


class ReviewOnly(unittest.TestCase):
    def test_review_only_never_writes_back(self):
        with tempfile.TemporaryDirectory() as d:
            stage, dst = Path(d) / "s", Path(d) / "d"
            stage.mkdir(), dst.mkdir()
            (dst / "a.py").write_text("orig")
            (stage / "a.py").write_text("orig")
            source, before = {"a.py": files.sig(dst / "a.py")}, files.snapshot(stage)
            time.sleep(0.01)
            (stage / "a.py").write_text("orig")
            os.utime(stage / "a.py", (1, 1))
            res, before, ours = files.copy_back(stage, dst, before, False, {}, source)
            self.assertEqual((res["modified"], ours), ([], {}))
            (stage / "a.py").write_text("changed")
            res, _, _ = files.copy_back(stage, dst, before, False, ours, source)
            self.assertEqual((res["not_applied"], (dst / "a.py").read_text()), (["a.py"], "orig"))


class Permission(unittest.TestCase):
    def test_first_run_opens_settings_and_card(self):
        from gemcue import ax, card
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(core, "STATE", Path(d.name))
        p.start(), self.addCleanup(p.stop)
        proc = mock.Mock()
        proc.poll.return_value = None
        with mock.patch.object(ax, "host_app", return_value="/Applications/Claude.app"), \
                mock.patch.object(ax, "ask_trust"), mock.patch.object(ax, "trusted", side_effect=[False, True, True]), \
                mock.patch.object(card, "open_settings") as opened, \
                mock.patch("subprocess.Popen", return_value=proc) as popen, mock.patch("time.sleep"):
            cli.ask_permission(lambda m: None, 300)
        opened.assert_called_once()
        self.assertEqual(popen.call_args[0][0][-4:], ["-m", "gemcue", "_card", "/Applications/Claude.app"])
        proc.terminate.assert_not_called()
        with mock.patch.object(ax, "host_app", return_value="/Applications/Claude.app"), \
                mock.patch.object(ax, "ask_trust"), mock.patch.object(ax, "trusted", return_value=False), \
                mock.patch.object(card, "open_settings"), mock.patch("subprocess.Popen", return_value=proc):
            cli.ask_permission(lambda m: None, 0)
        proc.terminate.assert_called_once()

    def test_system_prompt_appears_only_the_first_time(self):
        from gemcue import ax, card
        seen = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "s"), mock.patch.object(ax, "host_app", return_value="/Applications/gemcue.app"), \
                mock.patch.object(ax, "ask_trust") as ask, mock.patch.object(ax, "trusted", return_value=False), mock.patch.object(card, "settings_apps", return_value=[1]), \
                mock.patch.object(card, "open_settings"), mock.patch("subprocess.Popen", side_effect=lambda *a, **k: seen.append("GEMCUE_SYSTEM_PROMPT" in k["env"]) or mock.Mock()):
            for _ in range(2):
                cli.ask_permission(lambda m: None, 0)
        self.assertEqual((ask.call_count, seen), (1, [True, False]))
        for on in (True, False):
            with mock.patch.dict(os.environ, {"GEMCUE_SYSTEM_PROMPT": "1"} if on else {}):
                self.assertEqual("拒絕" in card.texts("/Applications/gemcue.app", "gemcue")[2], on)

    def test_init_checks_gemini_before_asking_permission(self):
        for app, run, kind in ((None, [], NotReady), ("/Applications/Gemini.app", [], NotRunning)):
            with self.subTest(app=app), mock.patch.object(ax, "app_path", return_value=app), mock.patch.object(ax, "running", return_value=run), \
                    mock.patch.object(ax, "trusted", return_value=False), mock.patch.object(cli, "ask_permission") as asked, \
                    mock.patch.object(core, "init", side_effect=AssertionError("不該往下做")):
                with self.assertRaises(NotReady) as c:
                    cli.cmd_init([])
                self.assertIs(type(c.exception), kind)
                asked.assert_not_called()

    def test_card_done_does_not_claim_ready(self):
        from AppKit import NSTextField
        from gemcue import card
        panel, _, done, _ = card.build("/Applications/gemcue.app", "gemcue")
        done()
        text = "".join(v.stringValue() for v in panel.contentView().subviews() if isinstance(v, NSTextField) and not v.isHidden())
        self.assertNotIn("就緒", text)
        self.assertIn("下一步", text.replace("\n", ""))

    def test_card_names_the_place_finder_shows(self):
        from gemcue import card
        for path, place in (("/System/Applications/Utilities/Terminal.app", ("應用程式 > 工具程式", "Applications > Utilities")),
                            ("/Applications/iTerm.app", ("應用程式", "Applications")),
                            (str(Path.home() / "Apps/X.app"), ("~/Apps", "~/Apps"))):
            hint = card.texts(path, "X")[2]
            self.assertTrue(any(f"「{p}」" in hint or f'"{p}"' in hint for p in place), hint)
        self.assertTrue(card.ICON.is_file())
        self.assertIn(ax.app_name("/System/Applications/Utilities/Terminal.app"), ("終端機", "Terminal", "ターミナル"))
        self.assertEqual(ax.app_name("/System/Applications/Nothing Here.app"), "Nothing Here")
        for lang, name in (("zh-Hant-TW", "終端機"), ("ja-JP", "ターミナル"), ("en-US", "Terminal")):
            with mock.patch("Foundation.NSLocale", mock.Mock(preferredLanguages=lambda: [lang])):
                self.assertEqual(ax.app_name("/System/Applications/Utilities/Terminal.app"), name)
        self.assertNotIn("裡執行", card.texts("/Applications/gemcue.app", "gemcue")[1])

    def test_app_build_calls_itself_without_dash_m(self):
        from gemcue import mcp
        exe = "/Applications/gemcue.app/Contents/MacOS/gemcue"
        with mock.patch.object(sys, "executable", exe), mock.patch.dict(os.environ):
            os.environ.pop("GEMCUE_BIN", None)
            self.assertEqual(mcp.gemcue_cmd(), [exe])

    def test_init_runs_without_a_terminal(self):
        seen = []

        class Err(io.StringIO):
            def flush(self):
                seen.append(self.getvalue().count("\n"))

        def fake(count, log, *a):
            log("第一步"), log("第二步")
            return {"slot-1": {}}
        with mock.patch.object(ax, "require_app"), mock.patch.object(ax, "require_running"), mock.patch.object(ax, "trusted", return_value=True), \
                mock.patch.object(core, "init", fake), mock.patch.object(core, "config", return_value={"default": {"mode": "chat"}}), \
                mock.patch("sys.stdin", io.StringIO()), mock.patch("sys.stderr", new_callable=Err) as err, mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_init(["--json"]), 0)
        self.assertEqual((err.getvalue(), seen[-2:]), ("[gemcue] 第一步\n[gemcue] 第二步\n", [1, 2]))
        self.assertEqual(json.loads(out.getvalue())["slots"], 1)


class Locked(unittest.TestCase):
    def clock(self):
        now = [100.0]
        return now, mock.patch.object(core.time, "monotonic", lambda: now[0]), \
            mock.patch.object(core.time, "sleep", lambda x: now.__setitem__(0, now[0] + x))

    def chat_ui(self):
        ui = mock.MagicMock()
        ui.by_id.return_value = None
        ui.all.return_value = [1]
        return ui

    def chat_mocks(self, ui, reply):
        return [mock.patch.object(core, "UI", **ui), mock.patch.object(core, "lock"), mock.patch.object(core, "_go"),
                mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "copy_reply", return_value=reply),
                mock.patch.object(core, "_screen", return_value="整頁畫面")]

    def test_chat_wait_collects_reply_after_unlock(self):
        now, mono, sl = self.clock()
        with contextlib.ExitStack() as es:
            for m in [mono, sl, mock.patch("gemcue.ax.screen_locked", side_effect=lambda: now[0] < 600)] + self.chat_mocks({"return_value": self.chat_ui()}, "好了"):
                es.enter_context(m)
            self.assertEqual(core._wait_chat({"id": "x", "sent": 0, "copies": 0}, 900, lambda m: None, None), (True, "好了"))
            self.assertLess(now[0], 610)

    def test_chat_wait_while_locked_without_clipboard_keeps_waiting(self):
        now, mono, sl = self.clock()
        with contextlib.ExitStack() as es:
            for m in [mono, sl, mock.patch("gemcue.ax.screen_locked", return_value=True)] + self.chat_mocks({"return_value": self.chat_ui()}, None):
                es.enter_context(m)
            with self.assertRaises(core.Timeout) as e:
                core._wait_chat({"id": "x", "sent": 0, "copies": 0}, 900, lambda m: None, None)
        self.assertIn("wait", str(e.exception))

    def test_chat_wait_while_locked_unreadable_is_not_failure(self):
        now, mono, sl = self.clock()
        calls = []
        def unreadable():
            calls.append(now[0])
            raise core.NotReady("螢幕鎖定中")
        with contextlib.ExitStack() as es:
            for m in [mono, sl, mock.patch("gemcue.ax.screen_locked", return_value=True)] + self.chat_mocks({"side_effect": unreadable}, None):
                es.enter_context(m)
            with self.assertRaises(core.Timeout) as e:
                core._wait_chat({"id": "x", "sent": 0, "copies": 0}, 900, lambda m: None, None)
        self.assertIn("wait", str(e.exception))
        self.assertEqual(calls, [])

    def test_chat_wait_looks_once_more_before_timeout(self):
        now, mono, sl = self.clock()
        ui = mock.MagicMock()
        ui.by_id.return_value = None
        ui.all.return_value = [1]
        with mono, sl, mock.patch("gemcue.ax.screen_locked", return_value=False), mock.patch.object(core, "UI", return_value=ui), \
                mock.patch.object(core, "lock"), mock.patch.object(core, "_go"), mock.patch.object(core, "_answer_card", return_value=None), \
                mock.patch.object(core, "copy_reply", return_value="好了"):
            seq = iter([100.0, 100.0 + 5000])
            with mock.patch.object(core.time, "monotonic", lambda: next(seq, 99999.0)):
                ok, text = core._wait_chat({"id": "x", "sent": 0, "copies": 0}, 900, lambda m: None, None)
        self.assertEqual((ok, text), (True, "好了"))

    def test_task_wait_answers_card_right_after_unlock(self):
        now, mono, sl = self.clock()
        ui = mock.MagicMock()
        ui.by_id.return_value = None
        with tempfile.TemporaryDirectory() as d:
            def card(*a):
                (Path(d) / files.DONE).write_text("done")
                return True
            with mono, sl, mock.patch("gemcue.ax.screen_locked", side_effect=lambda: now[0] < 1000), mock.patch.object(core, "UI", return_value=ui), \
                    mock.patch.object(core, "lock"), mock.patch.object(core, "_go"), mock.patch.object(core, "_screen", return_value=""), \
                    mock.patch.object(core, "_answer_card", side_effect=card) as answered:
                self.assertEqual(core._wait_task({"stage": d}, 3600, lambda m: None, None), (True, None))
        answered.assert_called_once()
        self.assertLess(now[0], 1005)

    def test_task_wait_while_locked_never_judges_stopped(self):
        now, mono, sl = self.clock()
        ui = mock.MagicMock()
        ui.by_id.return_value = None
        with tempfile.TemporaryDirectory() as d:
            def make():
                raise AssertionError("鎖屏時不該讀畫面")
            def locked():
                if now[0] > 2000:
                    (Path(d) / files.DONE).write_text("done")
                return True
            with mono, sl, mock.patch("gemcue.ax.screen_locked", side_effect=locked), mock.patch.object(core, "UI", side_effect=make), \
                    mock.patch.object(core, "lock"), mock.patch.object(core, "_go"), mock.patch.object(core, "_screen", return_value="凍住"), \
                    mock.patch.object(core, "_answer_card", return_value=None):
                self.assertEqual(core._wait_task({"stage": d}, 3600, lambda m: None, None), (True, None))


    def still_running_after_gap(self, gap_error, locked_during_gap):
        now, mono, sl = self.clock()
        t0 = now[0]
        ui = mock.MagicMock()
        ui.by_id.return_value = object()
        with tempfile.TemporaryDirectory() as d:
            seen = {"after": 0}
            gap = lambda: t0 + 30 < now[0] < t0 + 2030
            def make():
                if gap():
                    raise gap_error
                if now[0] >= t0 + 2030:
                    seen["after"] += 1
                    if seen["after"] == 3:
                        (Path(d) / files.DONE).write_text("done")
                return ui
            with mono, sl, mock.patch("gemcue.ax.screen_locked", side_effect=lambda: locked_during_gap and gap()), \
                    mock.patch.object(core, "UI", side_effect=make), mock.patch.object(core, "lock"), mock.patch.object(core, "_go"), \
                    mock.patch.object(core, "_screen", return_value="同樣的畫面"), mock.patch.object(core, "_answer_card", return_value=None):
                self.assertEqual(core._wait_task({"stage": d}, 7200, lambda m: None, None), (True, None))

    def test_task_after_unlock_is_not_judged_stopped(self):
        self.still_running_after_gap(core.NotReady("螢幕鎖定中"), True)

    def test_task_after_user_was_busy_is_not_judged_stopped(self):
        self.still_running_after_gap(core.Busy("使用者在用"), False)

    def test_chat_followup_while_locked_ignores_previous_reply(self):
        now, mono, sl = self.clock()
        with contextlib.ExitStack() as es:
            for m in [mono, sl, mock.patch("gemcue.ax.screen_locked", return_value=True)] + self.chat_mocks({"return_value": self.chat_ui()}, "上一輪的回覆"):
                es.enter_context(m)
            with self.assertRaises(core.Timeout):
                core._wait_chat({"id": "x", "sent": 0, "copies": 1}, 120, lambda m: None, None)


    def test_ui_refuses_while_locked(self):
        from gemcue import ax
        ui = ax.UI.__new__(ax.UI)
        with mock.patch.object(ax, "screen_locked", return_value=True):
            with self.assertRaises(core.Locked) as e:
                ui.main()
        self.assertIsInstance(e.exception, core.Busy)
        self.assertEqual((e.exception.code, e.exception.reason), (6, "locked"))

    def test_queue_waits_for_unlock_outside_queue_limit(self):
        now, mono, sl = self.clock()
        said = []
        def fn():
            if now[0] < 2100:
                raise core.Locked("螢幕鎖定中")
            return "sent"
        with mono, sl:
            self.assertEqual(core._when_free(fn, 900, said.append), "sent")
        self.assertIn("已排隊", said[0])
        self.assertEqual(len(said), 4)

    def test_locked_time_not_counted_in_queue(self):
        now, mono, sl = self.clock()
        def fn():
            if now[0] < 2100:
                raise core.Locked("螢幕鎖定中")
            if now[0] < 2100 + 600:
                raise core.Busy("使用者在用")
            return "sent"
        with mono, sl:
            self.assertEqual(core._when_free(fn, 900, lambda m: None), "sent")

    def test_queue_gives_up_after_lock_limit(self):
        now, mono, sl = self.clock()
        def fn():
            raise core.Locked("螢幕鎖定中")
        with mono, sl, self.assertRaises(core.Locked) as e:
            core._when_free(fn, 900, lambda m: None)
        self.assertGreaterEqual(now[0] - 100, core.LOCK_WAIT)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ex:
            cli.main_error(e.exception, True)
        self.assertEqual(ex.exception.code, 6)
        self.assertEqual(json.loads(out.getvalue())["reason"], "locked")


class FakeGemini:
    def __init__(self, clk, at):
        self.clk, self.at, self.draft, self.sent, self.until = clk, at, "", [], None

    def hit(self, ev):
        if self.at == ev and self.until is None:
            self.until = self.clk[0] + 120

    @property
    def locked(self):
        return self.until is not None and self.clk[0] < self.until

    def chk(self):
        if self.locked:
            raise core.Locked("螢幕鎖定中")

    def active(self):
        return False

    def still(self):
        return contextlib.nullcontext()

    def fresh(self):
        pass

    def first(self, pred, root=None):
        self.chk()
        return "TA"

    def main(self):
        return "MAIN"

    def find(self, root, pred, limit=None):
        return ["LIST"]

    def by_id(self, ident, root=None):
        self.chk()
        return "SEND" if ident == "send_button" and self.draft else None

    def all(self, pred, root=None):
        self.chk()
        return [1] * len(self.sent)

    def role(self, e):
        return None

    ident = role

    def title(self):
        self.chk()
        return "t"

    def attr(self, e, name):
        return (None if self.locked else self.draft) if name == "AXValue" else True

    def set(self, e, name, value):
        if self.locked:
            return -25204
        self.draft = value
        return 0

    def press(self, e, what, quick=False):
        if e == "SEND":
            self.sent.append(self.draft)
            self.draft = ""
            self.hit("press")

    def wait(self, fn, timeout, what, every=0.3):
        if what == "送出鈕":
            self.hit("before_press")
        t0 = self.clk[0]
        while True:
            r = fn()
            if r:
                return r
            if self.clk[0] - t0 > timeout:
                raise DeskError("等不到：" + what)
            self.clk[0] += every

    def label(self, b):
        return "t"

    def ident(self, b):
        return "sidebar.conversation.c1" if b == "ROW" else "copy-button"


class LockedWhileSending(unittest.TestCase):
    def run_at(self, at):
        clk = [1000.0]
        g = FakeGemini(clk, at)
        real_save = core.save_job

        def save(st):
            real_save(st)
            if st.get("sent"):
                g.hit("after_submit")

        def rows(ui):
            ui.chk()
            return ["ROW"]
        with tempfile.TemporaryDirectory() as d, contextlib.ExitStack() as es:
            for p in (mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core.time, "sleep", lambda x: clk.__setitem__(0, clk[0] + x)),
                      mock.patch.object(core.time, "monotonic", lambda: clk[0]), mock.patch.object(core.time, "time", lambda: clk[0]),
                      mock.patch.object(core, "_awake"), mock.patch.object(core, "UI", return_value=g),
                      mock.patch.object(core, "open_composer", lambda ui, task, at_desk=False: core._hands_off(ui)),
                      mock.patch.object(core, "_choose"), mock.patch.object(core, "_current", return_value="Neon"), mock.patch.object(core, "_rows", rows),
                      mock.patch.object(core, "save_job", save), mock.patch.object(core, "_go", lambda ui, st: ui.chk()),
                      mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "copy_reply", return_value="答案"),
                      mock.patch("gemcue.ax.screen_locked", side_effect=lambda: g.locked)):
                es.enter_context(p)
            res, rc = core.run("你好", model="Neon", effort="low", log=lambda m: None)
        self.assertEqual((rc, res["status"], res["reply"]), (0, "ok", "答案"))
        self.assertEqual(g.sent, ["你好"])
        self.assertEqual(g.draft, "")
        return g

    def test_no_lock(self):
        self.run_at(None)

    def test_locked_before_press(self):
        self.assertIsNotNone(self.run_at("before_press").until)

    def test_locked_right_after_press(self):
        self.assertIsNotNone(self.run_at("press").until)

    def test_locked_before_chat_id(self):
        self.assertIsNotNone(self.run_at("after_submit").until)

    def test_init_composer_keeps_locked(self):
        ui = mock.MagicMock()
        ui.wait.side_effect = core.Locked("螢幕鎖定中")
        ui.active.return_value, ui.attr.return_value = False, ""
        ui.button.side_effect = [mock.sentinel.new_chat, None]
        with self.assertRaises(core.Locked):
            core.open_composer(ui, True, at_desk=True)

    def test_lock_wait_zero_does_not_wait(self):
        def fn():
            raise core.Locked("螢幕鎖定中")
        with mock.patch.object(core.time, "sleep") as sl, mock.patch.object(core, "_awake"), self.assertRaises(core.Locked):
            core._when_free(fn, 900, lambda m: None, lock_wait=0)
        sl.assert_not_called()

    def test_chat_wait_excludes_locked_time(self):
        clk = [100.0]
        ui = mock.MagicMock()
        ui.by_id.return_value = None
        ui.all.return_value = [1]

        def make():
            if clk[0] < 2100:
                raise core.Locked("螢幕鎖定中")
            return ui
        st = {"id": "x", "sent": 50.0, "copies": 0}
        with mock.patch.object(core.time, "monotonic", lambda: clk[0]), mock.patch.object(core.time, "time", lambda: clk[0]), \
                mock.patch.object(core.time, "sleep", lambda x: clk.__setitem__(0, clk[0] + x)), mock.patch.object(core, "UI", side_effect=make), \
                mock.patch.object(core, "lock"), mock.patch.object(core, "_go"), mock.patch.object(core, "_answer_card", return_value=None), \
                mock.patch.object(core, "copy_reply", return_value="答案"), mock.patch("gemcue.ax.screen_locked", side_effect=lambda: clk[0] < 2100):
            self.assertEqual(core._wait_chat(st, 900, lambda m: None, None, lock_wait=core.LOCK_WAIT), (True, "答案"))
            clk[0] = 100.0
            with self.assertRaises(core.Timeout):
                core._wait_chat(st, 900, lambda m: None, None, lock_wait=None)


class SweepGemini:
    class E:
        def __init__(self, role, ident="", label=""):
            self.r, self.i, self.l = role, ident, label

    def __init__(self, clk, n, stage=None, draft=""):
        self.clk, self.n, self.c, self.draft, self.sent, self.until, self.stage, self.where = clk, n, 0, draft, [], None, stage, []

    def still(self):
        return contextlib.nullcontext()

    def fresh(self):
        pass

    @property
    def locked(self):
        return self.until is not None and self.clk[0] < self.until

    def op(self, w):
        self.c += 1
        self.where.append(w)
        if self.c == self.n:
            self.until = self.clk[0] + 120

    def find(self, root, pred, limit=None):
        return ["LIST"]

    def main(self):
        if self.locked:
            raise core.Locked("螢幕鎖定中")

    def active(self):
        self.op("active")
        return False

    def first(self, pred, root=None):
        self.op("first"); self.main()
        return "TA"

    def button(self, labels, root=None):
        self.op("button"); self.main()
        if "OFF" in labels:
            return None
        return self.E("AXButton", "b", "x")

    def by_id(self, i, root=None):
        self.op("by_id:" + i); self.main()
        if i == "send_button":
            return "SEND" if self.draft else None
        return self.E("x", i) if i.startswith("chat-input") else None

    def all(self, pred, root=None):
        self.op("all"); self.main()
        els = [self.E("AXButton", "copy-button") for _ in self.sent] + ([self.E("AXHeading", "", self.sent[-1])] if self.sent else [])
        return [e for e in els if pred(e)]

    def title(self):
        self.op("title"); self.main()
        return "t"

    def role(self, e):
        return e.r

    def ident(self, e):
        return e.i

    def label(self, e):
        return e.l

    def attr(self, e, name):
        self.op("attr")
        return None if self.locked else (self.draft if name == "AXValue" else True)

    def set(self, e, name, value):
        self.op("set")
        if self.locked:
            return -25204
        self.draft = value
        return 0

    def press(self, e, what, quick=False):
        self.op("press")
        if self.locked:
            return
        if e == "SEND":
            self.sent.append(self.draft)
            self.draft = ""
            if self.stage:
                (self.stage / files.DONE).write_text("完成")

    def wait(self, fn, timeout, what, every=0.3):
        t0 = self.clk[0]
        while True:
            r = fn()
            if r:
                return r
            if self.clk[0] - t0 > timeout:
                raise DeskError("等不到：" + what)
            self.clk[0] += every


class GiveBack(unittest.TestCase):
    def ui(self, active=True):
        u = UI.__new__(UI)
        u.active = lambda: active
        return u

    def test_unknown_front_hides_gemini(self):
        app = mock.Mock()
        with mock.patch("gemcue.ax._step_back", app.hide), \
                mock.patch("gemcue.ax._open_b") as ob:
            self.ui().give_back(None)
        app.hide.assert_called_once()
        ob.assert_not_called()

    def test_known_front_is_reopened(self):
        app = mock.Mock()
        with mock.patch("gemcue.ax._step_back", app.hide), \
                mock.patch("gemcue.ax._open_b") as ob:
            self.ui().give_back("com.apple.Safari")
        ob.assert_called_once_with("com.apple.Safari")
        app.hide.assert_not_called()

    def test_reopen_fails_hides_gemini(self):
        app = mock.Mock()
        with mock.patch("gemcue.ax._step_back", app.hide), \
                mock.patch("gemcue.ax._open_b", side_effect=DeskError("-600")):
            self.ui().give_back("com.apple.Safari")
        app.hide.assert_called_once()

    def test_user_already_switched_away_untouched(self):
        app = mock.Mock()
        with mock.patch("gemcue.ax._step_back", app.hide), \
                mock.patch("gemcue.ax._open_b") as ob:
            self.ui(active=False).give_back(None)
        app.hide.assert_not_called()
        ob.assert_not_called()


class LockSweep(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        root = Path(self.t.name)
        self.clk = [100000.0]
        for p in (mock.patch.object(core, "STATE", root / "state"), mock.patch.object(files, "ROOT", root / "stage"),
                  mock.patch.object(core.time, "sleep", lambda x: self.clk.__setitem__(0, self.clk[0] + x)),
                  mock.patch.object(core.time, "monotonic", lambda: self.clk[0]), mock.patch.object(core.time, "time", lambda: self.clk[0]),
                  mock.patch.object(core, "_awake"), mock.patch.object(core, "names", lambda *a: {"OFF"} if "_OFF_" in a[0] else {"X"})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.t.cleanup)
        files.ROOT.mkdir(parents=True)

    def trial(self, n, task, draft="", resume=False, **kw):
        stage, extra = None, {}
        shutil.rmtree(core.STATE / "jobs", ignore_errors=True)
        if resume:
            core.save_job({"id": "p1", "cwd": "/", "folder": None, "apply": False, "pending": False, "sent": self.clk[0] - 60, "head": "上一題",
                           "first": "上一題", "chat": "sidebar.conversation.c1", "reply": "舊", "started": self.clk[0] - 60})
            extra = {"resume": True, "job": "p1"}
        if task:
            stage = files.ROOT / "slot-1"
            stage.mkdir(exist_ok=True)
            files.clear(stage)
            core._save("slots.json", {"slot-1": {"stage": str(stage), "chat": "sidebar.conversation.c1", "jobs": 0, "job": None, "used": 0}})
            src = Path(self.t.name) / "src"
            src.mkdir(exist_ok=True)
            (src / "a.txt").write_text("a")
            extra = {"folder": src}
        g = SweepGemini(self.clk, n, stage, draft)
        if resume:
            g.sent = ["上一題"]

        def rows(ui):
            ui.op("rows"); ui.main()
            return [SweepGemini.E("AXButton", "sidebar.conversation.c1", "t")]
        with mock.patch.object(core, "UI", return_value=g), mock.patch.object(core, "_choose", lambda ui, *a, **k: ui.by_id("menu")), \
                mock.patch.object(core, "_current", return_value="Neon"), mock.patch.object(core, "_rows", rows), \
                mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "copy_reply", return_value="答案"), \
                mock.patch.object(core, "_screen", return_value="整頁"), mock.patch("gemcue.ax.screen_locked", side_effect=lambda: g.locked):
            try:
                rc = core.run("你好", model="Neon", effort=None if task else "low", log=lambda m: None, **extra, **kw)[1]
            except DeskError as e:
                rc = e.code
        return g, rc

    def test_sweep(self):
        for task in (False, True):
            total = self.trial(0, task)[0].c
            self.assertGreater(total, 10)
            for n in range(1, total + 1):
                with self.subTest(task=task, n=n):
                    g, rc = self.trial(n, task)
                    self.assertLessEqual(len(g.sent), 1, g.where[n - 1])
                    self.assertEqual(g.draft, "", g.where[n - 1])
                    self.assertIn((len(g.sent), rc), [(1, 0), (0, 1)])

    def test_plain_text_job_asks_for_the_answer_only(self):
        for blank in (True, False):
            with self.subTest(blank=blank):
                g, rc = self.trial(0, True, blank=blank)
                self.assertEqual((rc, core.PLAIN in g.sent[0], core.REPORT in g.sent[0], "{" in g.sent[0]), (0, blank, not blank, False))

    def test_sweep_followup(self):
        total = self.trial(0, False, resume=True)[0].c
        self.assertGreater(total, 10)
        for n in range(1, total + 1):
            with self.subTest(n=n):
                g, rc = self.trial(n, False, resume=True)
                self.assertEqual(g.draft, "", g.where[n - 1])
                self.assertIn((len(g.sent) - 1, rc), [(1, 0), (0, 1)], g.where[n - 1])

    def test_followup_retries_after_user_was_busy(self):
        real, n = core.submit, [0]

        def submit(*a, **k):
            n[0] += 1
            if n[0] == 1:
                raise core.Busy("使用者剛剛開始用 Gemini，沒有送出")
            return real(*a, **k)
        with mock.patch.object(core, "submit", submit):
            g, rc = self.trial(0, False, resume=True)
        self.assertEqual((rc, len(g.sent) - 1, n[0]), (0, 1, 2))

    def test_lock_wait_zero_leaves_draft_that_next_job_clears(self):
        total = self.trial(0, False)[0].c
        left = 0
        for n in range(1, total + 1):
            g, rc = self.trial(n, False, lock_wait=0)
            self.assertLessEqual(len(g.sent), 1)
            if g.draft:
                left += 1
                self.assertEqual((rc, g.sent), (6, []))
                g2, rc2 = self.trial(0, False, draft=g.draft)
                self.assertEqual((rc2, g2.sent, g2.draft), (0, ["你好"], ""))
        self.assertGreater(left, 0)

    def test_user_draft_is_never_cleared(self):
        core._mark_draft("你好")
        g, rc = self.trial(0, False, draft="你好！", queue=30)
        self.assertEqual((rc, g.sent, g.draft), (6, [], "你好！"))


class WindowGemini(SweepGemini):
    def __init__(self, clk, stage, model="Neon"):
        super().__init__(clk, 0, stage)
        self.mini, self.shown, self.model = True, 0, model
        self.app, self.hid = "APP", False

    def unhide(self):
        self.shown, self.hid = self.shown + self.hid, False

    def hide(self):
        self.hid = True

    def main(self):
        super().main()
        return "WIN"

    def attr(self, e, name):
        return {"AXMinimized": self.mini, "AXHidden": self.hid}[name] if name in ("AXMinimized", "AXHidden") else super().attr(e, name)

    def set(self, e, name, value):
        if name != "AXMinimized":
            return super().set(e, name, value)
        self.shown += self.mini and not value
        self.mini = value
        return 0

    def give_back(self, was):
        pass


class WindowStaysDown(unittest.TestCase):
    setUp = LockSweep.setUp

    def send(self, model="Neon", busy_for=0, submit=None, hidden=False, front="com.example.app"):
        stage, src = files.ROOT / "slot-1", Path(self.t.name) / "src"
        stage.mkdir(exist_ok=True), src.mkdir(exist_ok=True)
        (src / "a.txt").write_text("a")
        core._save("slots.json", {"slot-1": {"stage": str(stage), "chat": "sidebar.conversation.c1", "jobs": 1, "job": "m8", "used": 0}})
        core.save_job({"id": "m8", "cwd": "/", "folder": str(src), "pending": bool(busy_for), "pid": os.getpid(), "started": self.clk[0], "sent": self.clk[0]})
        g, free_at = WindowGemini(self.clk, stage), self.clk[0] + busy_for
        g.mini, g.hid = not hidden, hidden

        def choose(ui, want, effort, old, given=(), spent=None, chat=True, auto=None):
            if want == ui.model:
                return
            if core._minimized(ui):
                raise core.NeedWindow("視窗縮著")
            old.setdefault("model", ui.model)
            ui.model = want

        def rows(ui):
            return [SweepGemini.E("AXButton", "sidebar.conversation.c1", "t")]
        with contextlib.ExitStack() as x:
            for p in (mock.patch.object(core, "UI", return_value=g), mock.patch.object(core, "_choose", choose),
                      mock.patch.object(core, "_current", lambda ui: ui.model), mock.patch.object(core, "_rows", rows),
                      mock.patch.object(core, "_busy", lambda slot: slot.get("job") == "m8" and self.clk[0] < free_at),
                      mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "submit", submit or core.submit),
                      mock.patch("gemcue.ax.screen_locked", return_value=False), mock.patch("gemcue.ax.idle_seconds", return_value=999),
                      mock.patch("gemcue.ax.front_bundle", return_value=front), mock.patch("gemcue.ax.running", return_value=[g])):
                x.enter_context(p)
            try:
                rc = core.run("你好", folder=src, model=model, log=lambda m: None)[1]
            except DeskError as e:
                rc = e.code
        return g, rc

    def test_queue_never_shows_window(self):
        g, rc = self.send(busy_for=600)
        self.assertEqual((rc, len(g.sent)), (0, 1))
        self.assertEqual(g.shown, 0)

    def test_queue_then_change_model_shows_once(self):
        g, rc = self.send(model="Carbon", busy_for=600)
        self.assertEqual((rc, len(g.sent), g.shown, g.mini), (0, 1, 1, True))

    def test_hidden_is_shown_only_to_change_the_model(self):
        for model, shown in (("Neon", 0), ("Carbon", 1)):
            with self.subTest(model=model):
                g, rc = self.send(model=model, hidden=True)
                self.assertEqual((rc, len(g.sent), g.shown, g.hid, g.mini), (0, 1, shown, True, False))
        g, rc = self.send(model="Carbon", hidden=True, front=ax.BUNDLE)
        self.assertEqual((rc, g.hid), (0, False))

    def test_window_is_put_back_even_if_the_first_try_is_ignored(self):
        for ignored, tries, warned in ((0, 1, False), (3, 4, False), (99, 8, True)):
            state, sets, said = {"AXMinimized": True}, [], []
            def put(e, k, v):
                sets.append(v)
                if len(sets) == 2 and ignored:
                    raise DeskError("剛好沒回應")
                if v is False or len(sets) - 1 > ignored:
                    state[k] = v
            ui = mock.Mock(attr=lambda e, k: state.get(k), set=put, wait=lambda fn, *a: fn())
            with mock.patch.object(ax, "hidden", return_value=False), mock.patch.object(ax, "front_bundle", return_value="com.example.app"), mock.patch.object(ax.time, "sleep"):
                with ax.unminimized(ui, said.append, idle=lambda: 999):
                    self.assertFalse(state["AXMinimized"])
            self.assertEqual((sets, state["AXMinimized"], len(said)), ([False] + [True] * tries, not warned, 1 + warned))

    def test_failing_after_restore_backs_off(self):
        def busy(*a, **k):
            raise Busy("使用者剛好在用")
        g, rc = self.send(model="Carbon", submit=busy)
        self.assertEqual((rc, len(g.sent), g.mini), (6, 0, True))
        self.assertLessEqual(g.shown, 5)

    def test_real_menu_refuses_minimized_window(self):
        g = WindowGemini(self.clk, None)
        with mock.patch.object(core, "_selector", return_value="SEL"), self.assertRaises(core.NeedWindow):
            core._open_menu(g)

    def test_same_effort_opens_no_menu(self):
        core._save("efforts.json", {"high": "高"})
        with mock.patch.object(core, "_current", return_value="Neon 高"), mock.patch.object(core, "_open_menu", side_effect=AssertionError("不該開選單")):
            self.assertEqual(core.select_effort(mock.Mock(), "high"), "高")
            self.assertEqual(core.select_effort(mock.Mock(), "高"), "高")
        with mock.patch.object(core, "_current", return_value="Neon 低"), mock.patch.object(core, "_open_menu", side_effect=core.NeedWindow("要開")), \
                self.assertRaises(core.NeedWindow):
            core.select_effort(mock.Mock(), "high")


class FreeAccount(unittest.TestCase):
    AUTO = "自動、根據需求調整回覆"

    def run_with(self, menu, model="strongest", effort="medium", given=(), times=1, seen=None, late=None, days=None, queue=600):
        clk, opened, logs, out, day = [1000.0], [], [], [], []
        g = FakeGemini(clk, None)
        g.label, attr = (lambda b: b if b in (menu or []) else "t"), g.attr
        g.attr = lambda e, name: True if name == "AXSelected" else attr(e, name)
        g.press = lambda *a, **k: self.fail(f"不該按 {a}") if a[0] in (menu or []) else FakeGemini.press(g, *a, **k)
        cur = core._key(menu[0]) if menu else None
        there = lambda: bool(menu) and (late is None or clk[0] >= 1000 + late)
        today = iter(days or [])
        strftime = time.strftime

        def open_menu(ui):
            opened.append(1)
            return list(menu or []), None
        with tempfile.TemporaryDirectory() as d, contextlib.ExitStack() as es:
            for p in (mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core.time, "sleep", lambda x: clk.__setitem__(0, clk[0] + x)),
                      mock.patch.object(core.time, "monotonic", lambda: clk[0]), mock.patch.object(core.time, "time", lambda: clk[0]),
                      mock.patch.object(core, "_awake"), mock.patch.object(core, "UI", return_value=g),
                      mock.patch.object(core, "open_composer", lambda ui, task, at_desk=False: core._hands_off(ui)),
                      mock.patch.object(core, "_selector", lambda ui: "SEL" if there() else None), mock.patch.object(core, "_current", lambda ui: cur if there() else None),
                      mock.patch.object(core.time, "strftime", lambda f, *a: day[0] if f == "%Y-%m-%d" and day else strftime(f, *a)),
                      mock.patch.object(core, "_open_menu", open_menu), mock.patch.object(core, "_close_menu"),
                      mock.patch.object(core, "_rows", lambda ui: ["ROW"]), mock.patch.object(core, "_go", lambda ui, st: ui.chk()),
                      mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "copy_reply", return_value="答案"),
                      mock.patch("gemcue.ax.screen_locked", return_value=False)):
                es.enter_context(p)
            if seen:
                core._save("models.json", seen)
            for _ in range(times):
                g.draft, day[:] = "", [next(today)] if days else []
                try:
                    out.append(core.run("你好", model=model, effort=effort, given=given, log=logs.append, queue=queue))
                except DeskError as e:
                    out.append(({"error": str(e)}, e.code))
            self.jobs, self.took = core.jobs(), clk[0] - 1000
        return out, g.sent, len(opened), logs

    def test_defaults_still_send(self):
        for menu in (None, [self.AUTO]):
            for model in ("strongest", "neon"):
                with self.subTest(menu=menu, model=model):
                    ((res, rc),), sent, _, logs = self.run_with(menu, model)
                    self.assertEqual((rc, res["status"], res["reply"], sent), (0, "ok", "答案", ["你好"]))
                    self.assertIn("effort", res["gemini_decided"])
                    self.assertIsNone(res["effort"])
                    self.assertIsNone(self.jobs[0]["effort"])
                    self.assertIn("model", res["gemini_decided"])
                    self.assertIsNone(self.jobs[0]["model"])
                    self.assertTrue(any("自動決定" in x or "Gemini decides" in x for x in logs))

    def test_staying_on_auto_is_told_on_every_job(self):
        out, sent, opened, logs = self.run_with([self.AUTO, "深入分析、Neon"], "strongest", None, given=("model",), times=3)
        self.assertEqual(([(rc, r["gemini_decided"]) for r, rc in out], len(sent), opened), ([(0, ["model"])] * 3, 3, 1))
        self.assertEqual(([j["model"] for j in self.jobs], sum("對話模式目前是" in x for x in logs)), ([None] * 3, 3))

    def test_asked_for_is_refused(self):
        for given, model in ((("effort",), "strongest"), (("model",), "neon"), (("model",), "strongest")):
            with self.subTest(given=given):
                ((res, rc),), sent, _, _ = self.run_with([self.AUTO], model, given=given)
                self.assertEqual((rc, sent), (5, []))
                self.assertIn("--" + given[0], res["error"])

    def test_menu_opens_once_only(self):
        for model in ("strongest", "neon"):
            _, sent, first, _ = self.run_with([self.AUTO], model)
            out, sent, thrice, _ = self.run_with([self.AUTO], model, times=3)
            self.assertEqual((len(sent), thrice), (3, first))
            self.assertTrue(all(r["gemini_decided"] == ["model", "effort"] for r, _ in out))
            _, _, two_days, _ = self.run_with([self.AUTO], model, times=3, days=["2027-01-01", "2027-01-01", "2027-01-02"])
            self.assertEqual(two_days, first * 2)

    def test_current_model_counts_as_usable_so_menu_opens_once(self):
        for model in ("strongest", "fastest"):
            with self.subTest(model=model):
                out, sent, opened, _ = self.run_with(["4 Neon", "4 Carbon"], model, None, times=3)
                self.assertEqual(([rc for _, rc in out], len(sent), opened), ([0, 0, 0], 3, 1))

    def test_slow_menu_is_not_a_free_account(self):
        seen = {"4 Neon": True, "4 Carbon": True}
        for model in ("strongest", "neon"):
            with self.subTest(model=model):
                ((_, rc),), sent, _, _ = self.run_with(None, model, seen=seen, queue=10)
                self.assertEqual((rc, sent), (6, []))
                ((res, rc),), sent, _, _ = self.run_with(None, model, seen=seen)
                self.assertEqual((rc, res["gemini_decided"], len(sent)), (0, ["model", "effort"], 1))
                self.assertGreaterEqual(self.took, 60)
        ((_, rc),), sent, _, _ = self.run_with([self.AUTO], "strongest", None, seen=seen, queue=10)
        self.assertEqual((rc, sent), (6, []))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core.time, "sleep"), \
                mock.patch.object(core, "_current", lambda ui: "4 Carbon"), mock.patch.object(core, "_close_menu"):
            core._save("models.json", seen)
            half = mock.MagicMock(label=lambda b: b)
            with mock.patch.object(core, "_open_menu", return_value=(["4 Neon"], None)), self.assertRaises(Busy):
                core.select_model(half, "strongest")
            self.assertFalse(core._none_seen("model", "4 Carbon"))
            with mock.patch.object(core.time, "time", return_value=time.time() + 86400):
                self.assertFalse(core._still_none(core.ITEMS))
        (res, rc), = self.run_with(["4 Neon"], "neon", None, seen=seen, late=8)[0]
        self.assertEqual((rc, "gemini_decided" in res), (0, False))


class LockedElsewhere(unittest.TestCase):
    def held(self, lock_wait):
        logs, out = [], []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_awake"), \
                mock.patch("gemcue.ax.screen_locked", return_value=True), mock.patch.object(core, "UI", side_effect=core.Locked("鎖")):
            f = open(Path(d) / "lock", "w")
            fcntl.flock(f, fcntl.LOCK_EX)
            done = threading.Event()

            def go():
                try:
                    core.run("你好", model="Neon", effort="low", lock_wait=lock_wait, log=logs.append)
                except DeskError as e:
                    out.append(e.code)
                done.set()
            threading.Thread(target=go, daemon=True).start()
            finished = done.wait(3)
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()
            done.wait(10)
        return finished, out, logs

    def test_lock_wait_zero_returns_at_once(self):
        finished, out, _ = self.held(0)
        self.assertTrue(finished)
        self.assertEqual(out, [6])

    def test_default_says_queued_at_once(self):
        with mock.patch.object(core, "LOCK_WAIT", 4):
            finished, out, logs = self.held(core.LOCK_WAIT)
        rest = [m for m in logs if not m.startswith("這一件用")]
        self.assertTrue(rest and "已排隊" in rest[0], logs)


class Watching(unittest.TestCase):
    PMSET = """Listed by owning process:
   pid 399(powerd): [0x0] 38:21:28 PreventUserIdleSystemSleep named: "Powerd - Prevent sleep while display is on"
   pid 29735(caffeinate): [0x0] 38:26:38 PreventUserIdleDisplaySleep named: "caffeinate command-line tool"
   pid 1203(UniversalControl): [0x0] 00:19:36 PreventUserIdleDisplaySleep named: "com.apple.universalcontrol.preventDisplaySleep"
"""

    def test_resident_holders_are_not_watching(self):
        from gemcue import ax
        run = lambda out: mock.patch("subprocess.run", return_value=mock.Mock(stdout=out))
        with run(self.PMSET):
            self.assertEqual(ax.watching(), [])
        with run(self.PMSET + '   pid 77(IINA): [0x0] 00:01:00 PreventUserIdleDisplaySleep named: "Video playing"\n'):
            self.assertEqual(ax.watching(), ["IINA"])


class Language(unittest.TestCase):
    def test_english_messages_and_docs(self):
        errors.lang.cache_clear()
        try:
            with mock.patch.dict(os.environ, {"GEMCUE_LANG": "en"}):
                self.assertEqual(errors.T("中", "en"), "en")
                self.assertTrue(cli.text_of("SKILL.md").startswith("---\nname: gemcue\ndescription: Send work"))
                self.assertIn("Exit code", cli.text_of("guide.md"))
            errors.lang.cache_clear()
            with mock.patch.dict(os.environ, {"GEMCUE_LANG": "zh"}):
                self.assertEqual(errors.T("中", "en"), "中")
                self.assertIn("結束碼", cli.text_of("guide.md"))
        finally:
            errors.lang.cache_clear()

    def test_skill_files_match(self):
        base = Path(cli.__file__).parent
        count = lambda t: [l.count("#") for l in t.splitlines() if re.match("#+ ", l)]
        rows = lambda t: [l.split()[1] for l in t.splitlines() if re.match(r"\| (\d+|`\w+`) ", l)]
        for name in ("SKILL", "guide", "AGENTS"):
            zh_t, en_t, ja_t = ((base / f"{name}{x}.md").read_text(encoding="utf-8") for x in ("", ".en", ".ja"))
            for other in (en_t, ja_t):
                self.assertEqual(count(zh_t), count(other), name)
                self.assertEqual(rows(zh_t), rows(other), name)
            fields = lambda t: set(re.findall(r"`(--[a-z-]+|[a-z]+_[a-z_]+)[^`]*`", t))
            self.assertEqual(fields(en_t), fields(ja_t), name)
            if name == "SKILL":
                self.assertEqual(len({t.split("\n")[1] for t in (zh_t, en_t, ja_t)}), 1)


class Skill(unittest.TestCase):
    def test_install_and_remove(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(Path, "home", return_value=Path(d)), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(cli.cmd_skill(["--install"]), 0)
            for sub in cli.AGENT_DIRS:
                self.assertTrue((Path(d) / sub / "gemcue" / "SKILL.md").read_text().startswith("---\nname: gemcue"))
            (Path(d) / ".agents/skills/gemcue/notes.txt").write_text("使用者自己放的")
            self.assertEqual(cli.cmd_skill(["--remove"]), 0)
            self.assertFalse((Path(d) / ".claude/skills/gemcue").exists())
            self.assertTrue((Path(d) / ".agents/skills/gemcue/notes.txt").exists())


class Words(unittest.TestCase):
    def test_pieces_keep_text_and_words(self):
        from gemcue.words import pieces
        for text, locale, whole in [("所有指令都支援 --json，輸出固定結構方便 agent 直接解析。", "zh_TW", ["--json，"]),
                                    ("不需要 API 金鑰，桌面版也能存圖。", "zh_TW", ["桌面版", "存圖。"]),
                                    ("画面のロック中は、エージェントを使えます。", "ja_JP", ["ロック中"])]:
            got = pieces(text, locale)
            self.assertEqual("".join(got), text)
            for w in whole:
                self.assertTrue(any(w in p for p in got), (w, got))
        self.assertEqual(pieces("Files are copied first."), ["Files are copied first."])

    def test_wrap_fills_every_line(self):
        from gemcue import card
        from gemcue import words
        size = lambda s: sum(1 if c.isascii() else 2 for c in s)
        pieces = lambda t, locale="": re.findall(r"[A-Za-z0-9\u00a0~/.\"]+ ?|..?", t)
        patch = mock.patch.object(words, "pieces", pieces)
        patch.start()
        self.addCleanup(patch.stop)
        wrap = words.wrap
        for name in ("終端機", "Orca", "Visual Studio Code"):
            self.assertIn({"終端機": "在終端機裡"}.get(name, f"在 {name} 裡"), card.texts("/Applications/X.app", name)[1].replace("\u00a0", " "))
            for text in card.texts("/Applications/X.app", name)[1:]:
                for width in (28, 40, 48):
                    lines = wrap(text, width, size).split("\n")
                    self.assertEqual("".join(lines).replace(" ", ""), text.replace(" ", ""))
                    for a, b in zip(lines, lines[1:]):
                        self.assertGreater(size(a + pieces(b)[0].split(" ")[0]), width, (a, b))

    def test_card_survives_and_grows(self):
        from AppKit import NSFont, NSTextField
        from gemcue import card
        with mock.patch.object(card, "wrap", side_effect=RuntimeError("斷詞壞了")):
            self.assertEqual(card.fit("請打開開關。", 100, NSFont.systemFontOfSize_(13)), "請打開開關。")
        deep = "/Users/x/Library/Application Support/" + "very-long-folder/" * 6 + "Orca Terminal Helper.app"
        for path, name in (("/Applications/Claude.app", "Claude"), (deep, "Orca Terminal Helper")):
            view = card.build(path, name)[0].contentView()
            for t in view.subviews():
                if isinstance(t, NSTextField):
                    f = t.frame()
                    self.assertLessEqual(t.cell().cellSizeForBounds_(((0, 0), (f.size.width, 999))).height, f.size.height + 1, t.stringValue())
                    self.assertLessEqual(f.origin.y + f.size.height, view.frame().size.height)


class PauseAndStatus(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        for p in (mock.patch.object(core, "STATE", Path(self.t.name)), mock.patch.object(core, "_awake"), mock.patch("gemcue.ax.screen_locked", return_value=False),
                  mock.patch.object(ax, "trusted", return_value=True), mock.patch.object(ax, "running", return_value=[1])):
            p.start(), self.addCleanup(p.stop)
        self.addCleanup(self.t.cleanup)
        from gemcue import status
        self.S = status

    def test_paused_job_is_not_sent(self):
        self.S.pause()
        with mock.patch.object(core, "UI", side_effect=AssertionError("暫停時不該碰 Gemini")), self.assertRaises(core.Busy) as c:
            core.run("你好")
        self.assertEqual((c.exception.code, c.exception.reason), (6, "paused"))
        self.assertIsNone(self.S.status()["not_sent"])
        from gemcue import mcp
        self.assertNotIn("gemcue_doctor", mcp._next("gemcue_send", 6, {"reason": "paused"}))

    def test_pause_while_waiting_in_line(self):
        n = []

        def fn():
            n.append(self.S.status()["queued"])
            self.S.pause()
            raise core.Busy("使用者在用")
        with mock.patch.object(core.time, "sleep"), self.S.ticket("/proj/a"), self.assertRaises(core.Busy) as c:
            core._when_free(fn, 900, lambda m: None)
        self.assertEqual((c.exception.reason, len(n), n[0][0]["project"]), ("paused", 1, "a"))
        self.S.pause(False)
        self.assertEqual((self.S.status()["state"], self.S.status()["queued"]), ("idle", []))

    def test_states(self):
        core.save_job({"id": "a", "pending": True, "pid": os.getpid(), "cwd": "/proj/秘密專案", "started": 1, "sent": 5, "first": "提示詞內容", "folder": None})
        s = self.S.status()
        self.assertEqual((s["state"], s["running"][0]["project"]), ("working", "秘密專案"))
        self.assertNotIn("提示詞內容", json.dumps(s, ensure_ascii=False))
        self.assertNotIn("/proj", json.dumps(s))
        with mock.patch.object(ax, "running", return_value=[]):
            with self.assertRaises(NotReady) as c:
                core.run("你好")
            s = self.S.status()
            self.assertEqual((c.exception.reason, s["state"], s["not_sent"]["reason"]), ("gemini_not_running", "attention", "gemini_not_running"))
        self.S.note("/proj/x")
        self.assertIsNone(self.S.status()["not_sent"])
        self.S.pause()
        self.assertEqual(self.S.status()["state"], "paused")


    def test_ready_only_with_a_usable_reserved_chat(self):
        def say():
            with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                cli.cmd_status([])
            return out.getvalue()
        self.assertIs(self.S.status()["ready"], False)
        self.assertIn("gemcue init", say())
        core._save("slots.json", {"slot-1": {"retired": True}})
        self.assertIs(self.S.status()["ready"], False)
        core._save("slots.json", {"slot-1": {"retired": True}, "slot-2": {"owner": "/proj/a"}})
        self.assertIs(self.S.status()["ready"], True)
        self.assertNotIn("gemcue init", say())

    def test_ready_when_text_jobs_already_work(self):
        core.save_job({"id": "aaa111", "cwd": "/proj/x", "pending": False, "started": 1.0, "sent": 1.0, "touched": time.time()})
        self.assertIs(self.S.status()["ready"], True)

    def test_setup_fields(self):
        with mock.patch.object(ax, "app_path", return_value=None), mock.patch.object(core, "UI", side_effect=AssertionError("不該碰畫面")):
            s = self.S.status()
        self.assertEqual((s["gemini_installed"], s["default_set"], s["text_only"], s["ready"]), (False, False, False, False))
        core._save("config.json", {"confirm": "ask", "quick": {"model": "x"}})
        with mock.patch.object(ax, "app_path", return_value=Path("/Applications/Gemini.app")):
            self.assertEqual((self.S.status()["gemini_installed"], self.S.status()["default_set"]), (True, False))
            core._save("config.json", {"default": {"mode": "chat"}})
            core._save("setup.json", {"text_only": True})
            s = self.S.status()
        self.assertEqual((s["default_set"], s["text_only"], s["ready"]), (True, True, True))


class RequestAccess(unittest.TestCase):
    def run_it(self, trusted, *argv):
        with mock.patch.object(ax, "trusted", return_value=trusted), mock.patch.object(ax, "ask_trust", return_value=False) as asked, \
                mock.patch.object(ax, "host_app", return_value="/Applications/gemcue.app"), \
                mock.patch.object(ax, "running", side_effect=AssertionError("不該看 Gemini")), mock.patch.object(core, "UI", side_effect=AssertionError("不該碰畫面")), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            rc = cli.cmd_doctor(["--request-access", *argv])
        return rc, out.getvalue(), asked

    def test_registers_and_reports(self):
        rc, out, asked = self.run_it(False, "--json")
        asked.assert_called_once()
        self.assertEqual((rc, json.loads(out)), (3, {"schema": 1, "status": "error", "code": 3, "accessibility": False, "app": "/Applications/gemcue.app"}))
        rc, out, asked = self.run_it(True, "--json")
        asked.assert_not_called()
        self.assertEqual((rc, json.loads(out)["accessibility"]), (0, True))
        rc, out, _ = self.run_it(False)
        self.assertEqual(rc, 3)
        self.assertIn(ax.settings_page(), out)

    def test_page_name_falls_back_when_the_system_file_is_gone(self):
        with mock.patch("builtins.open", side_effect=OSError):
            self.assertEqual(ax.settings_page(), "輔助使用")

    def guide(self, trusted, card_alive, host="/Applications/gemcue.app"):
        from gemcue import card
        proc = mock.Mock()
        proc.poll.side_effect = card_alive
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        with mock.patch.object(core, "STATE", Path(d.name)), mock.patch.object(ax, "trusted", side_effect=trusted), mock.patch.object(ax, "ask_trust", return_value=False) as asked, \
                mock.patch.object(ax, "host_app", return_value=host), mock.patch.object(card, "open_settings") as opened, \
                mock.patch.object(ax, "running", side_effect=AssertionError("不該看 Gemini")), mock.patch.object(core, "UI", side_effect=AssertionError("不該碰畫面")), \
                mock.patch("subprocess.Popen", return_value=proc) as popen, mock.patch("time.sleep"), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out, mock.patch("sys.stderr", new_callable=io.StringIO):
            rc = cli.cmd_doctor(["--request-access", "--guide", "--json"])
        return rc, json.loads(out.getvalue()), asked, opened, popen, proc

    def test_guide_opens_the_page_and_waits_for_access(self):
        rc, out, asked, opened, popen, proc = self.guide([False, False, False, True, True, True, True], itertools.repeat(None))
        self.assertEqual((rc, out["accessibility"]), (0, True))
        asked.assert_called_once(), opened.assert_called_once()
        self.assertEqual(popen.call_args[0][0][-2:], ["_card", "/Applications/gemcue.app"])
        proc.terminate.assert_not_called()
        proc.wait.assert_called_once()

    def test_guide_ends_when_the_card_is_closed(self):
        rc, out, *_, proc = self.guide(itertools.repeat(False), itertools.chain([None, None], itertools.repeat(0)))
        self.assertEqual((rc, out["accessibility"], out["code"]), (3, False, 3))
        proc.terminate.assert_not_called()

    def test_guide_does_not_hang_forever(self):
        clock = itertools.count(0, 600)
        with mock.patch.object(time, "time", lambda: next(clock)):
            rc, out, *_, proc = self.guide(itertools.repeat(False), itertools.repeat(None))
        self.assertEqual(rc, 3)
        proc.terminate.assert_called_once()

    def test_guide_does_nothing_when_already_on(self):
        rc, out, asked, opened, popen, _ = self.guide(itertools.repeat(True), [None])
        self.assertEqual((rc, out["accessibility"]), (0, True))
        for m in (asked, opened, popen):
            m.assert_not_called()

    def test_guide_needs_request_access(self):
        with self.assertRaises(UsageError):
            cli.cmd_doctor(["--guide"])

    def test_card_says_the_page_is_already_open(self):
        from gemcue import card, errors
        body = card.texts("/Applications/gemcue.app", "gemcue")[1]
        self.assertIn(errors.T("已經打開", "is open"), body)

    def test_card_sits_beside_the_settings_window(self):
        from gemcue import card
        screen, size = (0, 0, 1440, 870), (400, 250)
        self.assertEqual(card.beside((100, 100, 700, 600), size, screen), (812, 450))
        self.assertEqual(card.beside((700, 100, 700, 600), size, screen), (288, 450))
        x, _ = card.beside((362, 100, 715, 600), size, screen)
        self.assertEqual(x, 0)
        self.assertEqual(card.beside((-1800, 0, 700, 500), size, (-1920, 0, 1920, 1055)), (-1088, 250))
        self.assertEqual(card.beside((100, -500, 700, 600), size, screen)[1], 0)

    def test_card_watches_the_settings_window(self):
        from gemcue import card
        ME, OTHER, WIN = card.SETTINGS_APP, "com.apple.finder", (0, 0, 700, 600)
        w = card.Watch(0)
        self.assertEqual(w.tick(1, True, WIN, ME, True, True), (True, False, False, False))
        self.assertEqual(w.tick(2, True, WIN, OTHER, True, True)[0], False)
        self.assertEqual(w.tick(3, True, WIN, "com.apple.SecurityAgent", False, False)[0], True)
        self.assertEqual(w.tick(4, False, None, OTHER, True, True)[3], False)
        self.assertEqual(w.tick(5, True, WIN, ME, True, True)[3], False)
        self.assertEqual(w.tick(6, False, None, OTHER, True, True)[3], False)
        self.assertEqual(w.tick(9.5, False, None, OTHER, True, True)[3], True)
        w = card.Watch(0)
        w.tick(1, True, WIN, ME, True, True)
        self.assertEqual(w.tick(2, True, None, OTHER, True, True)[1], False)
        self.assertEqual(w.tick(5, True, None, OTHER, True, True)[1:], (True, False, False))
        w = card.Watch(0)
        self.assertEqual([w.tick(t, True, WIN, card.INSTALLER, True, True)[2] for t in (1, 2)], [True, False])
        self.assertEqual(card.Watch(0).tick(11, True, WIN, card.INSTALLER, True, True)[2], False)
        w = card.Watch(0)
        self.assertEqual([w.tick(t, True, WIN, ME, True, shown)[3] for t, shown in ((599, True), (900, False), (902, True))], [False, False, True])
        self.assertEqual(card.Watch(0).tick(1801, True, WIN, ME, True, False)[3], True)


class Wording(unittest.TestCase):
    def help_of(self, fn):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out, self.assertRaises(SystemExit):
            fn(["--help"])
        return re.sub(r"\s+", "", out.getvalue())

    def test_folder_help_does_not_promise_a_default_mode(self):
        h = re.sub(r"\s+", "", cli.build().format_help())
        self.assertNotIn("沒給就用對話模式", h)
        self.assertIn("都沒有就拒收", h)

    def test_fetch_and_confirmation_text(self):
        from gemcue import mcp
        st = {"id": "a1", "attachments": {"images": 1, "files": 0, "audio": 0, "fetched": {}}}
        res = {}
        core._media_code(st, res)
        self.assertIn("打字停 1 秒", res["error"])
        self.assertNotIn("20 秒", res["error"])
        tools = {t["name"]: t["description"] for t in mcp._tools()}
        for text in (mcp._instructions(), tools["gemcue_send"]):
            self.assertNotIn("對話裡，用 gemcue_fetch 存", text)
            self.assertNotIn("對話裡：用 gemcue_fetch 存", text)
            self.assertIn("檔案與音訊", text)
        self.assertNotIn("生圖或檔案存下來", tools["gemcue_fetch"])
        self.assertIn("檔案與音訊", tools["gemcue_fetch"])
        self.assertIn("先問使用者", cli.build().epilog)
        self.assertIn("先問過使用者", self.help_of(cli.cmd_wait))


class OtherLanguages(unittest.TestCase):
    TITLES = ("%1$@ - %2$@", "%1$@ \u2014 %2$@", "%1$@ \u2013 %2$@", "%1$@\u2013%2$@", "%1$@\xa0\u2013 %2$@", "%1$@\xa0\u2013\xa0%2$@", "%1$@\xa0\u2014 %2$@", "%1$@: %2$@",
              "%1$@ (%2$@)", "%1$@\u200f \u2013 %2$@", "\u201e%1$@\u201c \u2013 %2$@", "\u202b%1$@ \u200f\u2014 %2$@")
    ROWS = ("%1$@, %2$@", "%1$@\uff0c%2$@", "%1$@\u3001%2$@", "\u201c%1$@\u201d\uff0c%2$@", "\u300c%1$@\u300d\uff0c%2$@", "%2$@, %1$@", "%1$@\u060c %2$@", '\u202b"%1$@"\u060c %2$@',
            "%1$@,\u200f %2$@", "%1$@ \u0938\u094d\u0925\u093f\u0924\u093f: %2$@")
    NAMES = ("Folder Task Management", "\u201cQuoted\u201d start", "A - B \u2014 C, D", "\u5be9\u67e5\uff0c\u7b2c\u4e8c\u7248", "(1) x")

    def speak(self, title=None, row=None):
        keys = {"OMNICHAT_WINDOW_TITLE_WITH_SUBTITLE_FORMAT": title, "SIDEBAR_ROW_TASK_BADGE_ACCESSIBILITY_LABEL": row, "SIDEBAR_ROW_NEW_BADGE_ACCESSIBILITY_LABEL": row}
        return mock.patch.object(ax, "_tables", return_value=[{k: v for k, v in keys.items() if v}])

    def ui(self, window, rows=()):
        tree = {"win": {"AXRole": "AXWindow", "AXTitle": window, "AXChildren": ["side"]}, "side": {"AXRole": "AXOutline", "AXVisibleRows": [f"r{i}" for i in range(len(rows))]}}
        for i, (ident, label, on) in enumerate(rows):
            tree[f"r{i}"] = {"AXRole": "AXRow", "AXChildren": [f"b{i}"]}
            tree[f"b{i}"] = {"AXRole": "AXButton", "AXIdentifier": ident, "AXDescription": label, "AXSelected": True if on else None}
        ui = UI.__new__(UI)
        ui.app = "app"
        ui.attr = lambda e, k: ["win"] if k == "AXWindows" else tree.get(e, {}).get(k)
        ui.wait = lambda fn, timeout, what, every=0.3: fn() or self.fail(what)
        return ui

    def test_title_in_every_language(self):
        with mock.patch.object(ax, "screen_locked", return_value=False):
            for f in self.TITLES:
                for name in self.NAMES:
                    with self.speak(f), self.subTest(f, name=name):
                        self.assertEqual(self.ui(f.replace("%1$@", "Gemini").replace("%2$@", name)).title(), name)

    def test_title_without_the_format(self):
        with mock.patch.object(ax, "screen_locked", return_value=False), self.speak():
            for sep in (" - ", " \u2014 ", "\xa0\u2013 ", "\u2013", ": "):
                self.assertEqual(self.ui(f"Gemini{sep}\u201cQuoted\u201d start").title(), "\u201cQuoted\u201d start")
            self.assertEqual(self.ui("Gemini").title(), "Gemini")
            self.assertEqual(self.ui("\u2068Gemini\u2069 - \u061cName\u2069").title(), "Name")
            self.assertFalse(core.same_chat("", ""))

    def test_row_with_a_state_in_every_language(self):
        for f in self.ROWS:
            for name in self.NAMES:
                with self.speak(row=f), self.subTest(f, name=name):
                    label = f.replace("%1$@", name).replace("%2$@", "busy")
                    self.assertTrue(core.same_chat(label, name))
                    self.assertTrue(core.same_chat(name, name))
                    self.assertFalse(core.same_chat(label, "Another chat"))
                    self.assertFalse(core.same_chat(label, name + " 2"))

    def test_untitled_chat_uses_the_whole_prompt(self):
        with mock.patch.object(ax, "screen_locked", return_value=False), self.speak("%1$@ \u2014 %2$@", "%1$@, %2$@"):
            title = self.ui("Gemini \u2014 First line\n\nSecond line").title()
            self.assertTrue(core.same_chat("First line\n\nSecond line", title))
            self.assertTrue(core.same_chat("First line\n\nSecond line, In progress", title))

    def test_new_chat_is_found_in_english(self):
        rows = [("", "Library", False), ("sidebar.conversation.c_1", "Folder Task Management, In progress", True)]
        with mock.patch.object(ax, "screen_locked", return_value=False), self.speak("%1$@ \u2014 %2$@", "%1$@, %2$@"):
            self.assertEqual(core._chat_id(self.ui("Gemini \u2014 Folder Task Management", rows), set()), "sidebar.conversation.c_1")


class StillPicture(unittest.TestCase):
    def setUp(self):
        import ApplicationServices as A
        self.asked = asked = []
        self.tree = {"win": {"AXRole": "AXWindow", "AXTitle": "Gemini - 測試", "AXChildren": ["side", "box"]}, "side": {"AXRole": "AXOutline", "AXChildren": ["row"]},
                     "row": {"AXRole": "AXRow"}, "box": {"AXRole": "AXGroup", "AXChildren": ["stop", "text"]},
                     "stop": {"AXRole": "AXButton", "AXIdentifier": "stop_button"}, "text": {"AXRole": "AXStaticText", "AXValue": "回覆"}}

        def many(e, names, opt, out):
            asked.append(e)
            return 0, [self.tree[e].get(k, A.AXValueCreate(A.kAXValueTypeCGPoint, (0, 0))) for k in names]
        self.ui = ui = UI.__new__(UI)
        ui.app = "app"
        ui.A = mock.Mock(AXUIElementCopyMultipleAttributeValues=many, AXValueGetTypeID=A.AXValueGetTypeID,
                         AXUIElementCopyAttributeValue=lambda e, k, o: (0, ["win"]) if k == "AXWindows" else (0, self.tree[e].get(k)),
                         AXUIElementPerformAction=lambda e, a: 0)
        p = mock.patch.object(ax, "screen_locked", return_value=False)
        p.start(), self.addCleanup(p.stop)

    def test_each_element_asked_once(self):
        with self.ui.still():
            self.assertEqual((self.ui.by_id("stop_button"), core._screen(self.ui), self.ui.buttons(), self.ui.title()), ("stop", "回覆", [], "測試"))
        self.assertEqual(sorted(self.asked), ["box", "side", "stop", "text", "win"])
        self.assertIsNone(self.ui.shot)

    def test_acting_takes_a_new_picture(self):
        with self.ui.still():
            self.assertTrue(self.ui.by_id("stop_button"))
            self.tree["box"]["AXChildren"] = ["text"]
            self.assertTrue(self.ui.by_id("stop_button"))
            for act in (lambda: self.ui.press("text", "x"), self.ui.fresh, self.ui.active):
                with mock.patch.object(ax.subprocess, "run", return_value=mock.Mock(stdout="")):
                    act()
                self.assertIsNone(self.ui.by_id("stop_button"))
        self.tree["box"]["AXChildren"] = ["stop"]
        self.assertTrue(self.ui.by_id("stop_button"))

    def test_failed_read_is_asked_again(self):
        many, fail = self.ui.A.AXUIElementCopyMultipleAttributeValues, ["box"]
        self.ui.A.AXUIElementCopyMultipleAttributeValues = lambda e, *a: (-25204, None) if e in fail else many(e, *a)
        with self.ui.still():
            self.assertEqual(self.ui.by_id("stop_button"), "stop")

    def never(self, name, when=lambda: True):
        one = self.ui.A.AXUIElementCopyAttributeValue
        self.ui.A.AXUIElementCopyAttributeValue = lambda e, k, o: (-25204, None) if k == name and when() else one(e, k, o)

    def test_unread_parts_are_never_a_missing_chat(self):
        for name, when in (("AXRows", lambda: True), ("AXVisibleRows", lambda: 0.5 < self.g.at < 0.75)):
            self.slow_gemini()
            self.never(name, when)
            with self.assertRaises(errors.Busy, msg=name):
                core._find_row(self.ui, "sidebar.conversation.60")
        self.slow_gemini()
        self.assertIsNone(core._find_row(self.ui, "sidebar.conversation.999"))

    def test_empty_answers_are_never_a_missing_chat(self):
        def empty(e, k): return [] if k == "AXVisibleRows" else None
        def blank(e, k): return [] if k == "AXChildren" and e[0] == "row" and e[1] > 50 else None
        for fake in (empty, blank):
            self.slow_gemini(fake=fake)
            with self.assertRaises(errors.Busy, msg=fake.__name__):
                core._find_row(self.ui, "sidebar.conversation.60")
            self.assertLess(self.g.now, 60, fake.__name__)

    def test_empty_sidebar_means_the_chat_is_gone(self):
        self.slow_gemini(fake=lambda e, k: [] if k in ("AXRows", "AXVisibleRows") else 0 if k == "AXVerticalScrollBar" else None)
        self.assertIsNone(core._find_row(self.ui, "sidebar.conversation.60"))
        self.slow_gemini(fake=lambda e, k: 0 if k in ("AXRows", "AXVisibleRows", "AXVerticalScrollBar") else None)
        self.assertRaises(errors.Busy, core._find_row, self.ui, "sidebar.conversation.60")

    def test_a_row_that_fills_in_very_late_is_found(self):
        first = []
        def late(e, k):
            if k == "AXChildren" and e == ("row", 60) and self.g.at > 0.4:
                first.append(self.g.now)
                return [] if self.g.now - first[0] < 3 else None
        self.slow_gemini(fake=late)
        self.assertEqual(core._find_row(self.ui, "sidebar.conversation.60"), ("btn", 60))
        self.slow_gemini(fake=lambda e, k: [] if k == "AXChildren" and e == ("row", 60) else None)
        self.assertIsNone(core._find_row(self.ui, "sidebar.conversation.999"))

    def test_one_unreadable_page_does_not_hide_the_rest(self):
        page = lambda e, k: 0 if k == "AXVisibleRows" and 0.2 < self.g.at < 0.4 else None
        for n in (90, 999):
            self.slow_gemini(fake=page)
            if n == 90:
                self.assertEqual(core._find_row(self.ui, "sidebar.conversation.90"), ("btn", 90))
            else:
                self.assertRaises(errors.Busy, core._find_row, self.ui, "sidebar.conversation.999")
        self.slow_gemini(fake=page)
        for limit in (6, 40):
            self.assertRaises(errors.Busy, core._seek, self.ui, "sidebar.conversation.999", limit=limit)

    def test_a_page_that_hangs_does_not_hold_the_lock(self):
        def hang(e, k):
            self.g.now += 3 if e[0] == "row" and e[1] > 30 else 0
        self.slow_gemini(fake=hang)
        with self.assertRaises(errors.Busy):
            core._seek(self.ui, "sidebar.conversation.60")
        self.assertLess(self.g.now, 75)

    def test_short_sidebar_without_visible_rows(self):
        for value in ([], None):
            self.slow_gemini(rows=10, view=10, fill=0)
            one = self.ui.A.AXUIElementCopyAttributeValue
            self.ui.A.AXUIElementCopyAttributeValue = lambda e, k, o: (0, value) if k == "AXVisibleRows" else one(e, k, o)
            self.assertEqual(core._row(self.ui, "sidebar.conversation.7"), ("btn", 7))

    def test_timeouts_do_not_read_the_whole_sidebar(self):
        for bad in ("AXVisibleRows", "AXRows"):
            self.slow_gemini(rows=800)
            one, calls, asked = self.ui.A.AXUIElementCopyAttributeValue, [0], self.ui.A.AXUIElementCopyMultipleAttributeValues
            rows = set()
            def flaky(e, k, o):
                calls[0] += k == bad
                return (-25204, None) if k == bad and calls[0] % 5 == 1 else one(e, k, o)
            def many(e, *a):
                rows.add(e) if e[0] == "row" else None
                return asked(e, *a)
            self.ui.A.AXUIElementCopyAttributeValue, self.ui.A.AXUIElementCopyMultipleAttributeValues = flaky, many
            with self.ui.still():
                self.assertEqual(core._seek(self.ui, "sidebar.conversation.300"), ("btn", 300), bad)
            self.assertLess(len(rows), 420, bad)

    def slow_gemini(self, rows=100, view=21, fill=0.3, fake=lambda e, k: None):
        import ApplicationServices as A
        g = self.g = types.SimpleNamespace(now=0.0, at=0.0, moved=-9.0, text="", back=None)
        first = lambda: round(g.at * (rows - view))
        core._left.clear()

        def get(e, k):
            if (v := fake(e, k)) is not None:
                return v or ([] if v == [] else None)
            if g.back is not None and g.now >= g.back:
                g.text, g.back = self.LEFT, -1 if g.back == -1 else None
            if e[0] == "row":
                ready = g.now - g.moved >= fill and first() <= e[1] < first() + view
                return {"AXRole": "AXRow", "AXChildren": [("btn", e[1])] if ready else []}.get(k)
            if e[0] == "btn":
                return {"AXRole": "AXButton", "AXIdentifier": f"sidebar.conversation.{e[1]}"}.get(k)
            return {"win": {"AXRole": "AXWindow", "AXTitle": "Gemini", "AXChildren": ["side", "ta"]}, "ta": {"AXRole": "AXTextArea", "AXValue": g.text},
                    "side": {"AXRole": "AXOutline", "AXParent": "area", "AXRows": [("row", i) for i in range(rows)], "AXVisibleRows": [("row", i) for i in range(first(), first() + view)]},
                    "area": {"AXVerticalScrollBar": "bar"}, "bar": {"AXRole": "AXScrollBar", "AXValue": g.at}}.get(e, {}).get(k)

        def put(e, k, v):
            if e == "bar":
                g.at, g.moved = v, g.now
            else:
                g.text, g.back, self.cleared = v, g.now + 0.6 if not self.cleared else None, True
            return 0
        self.cleared = False
        self.ui.A = mock.Mock(AXUIElementCopyMultipleAttributeValues=lambda e, names, *a: (0, [v if (v := get(e, k)) is not None else A.AXValueCreate(A.kAXValueTypeCGPoint, (0, 0)) for k in names]),
                              AXValueGetTypeID=A.AXValueGetTypeID, AXUIElementCopyAttributeValue=lambda e, k, o: (0, ["win"]) if k == "AXWindows" else (0, get(e, k)), AXUIElementSetAttributeValue=put)
        for p in (mock.patch.object(core.time, "sleep", lambda x: setattr(g, "now", g.now + x)), mock.patch.object(core.time, "monotonic", lambda: g.now), mock.patch.object(UI, "active", return_value=False)):
            p.start(), self.addCleanup(p.stop)

    LEFT = "請審這份文件的每一段。" * 5

    def test_leftover_is_checked_with_new_pictures(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)):
            self.slow_gemini()
            core._mark_draft(self.LEFT)
            self.g.text = self.LEFT
            with self.ui.still():
                self.assertTrue(core._wipe(self.ui, "ta", self.LEFT))
            self.g.now += 5
            self.assertEqual((core._draft(self.ui), (Path(d) / "draft.json").exists()), ("", False))

    def test_rows_that_fill_in_late_are_found_while_waiting(self):
        self.slow_gemini()
        with self.ui.still():
            for n in (60, 99, 5):
                self.assertEqual(core._find_row(self.ui, f"sidebar.conversation.{n}"), ("btn", n))
        self.assertLess(self.g.now, 15)

    def test_busy_mac_does_not_hide_rows(self):
        self.slow_gemini(fill=1.2)
        for n in (60, 99):
            self.assertEqual(core._seek(self.ui, f"sidebar.conversation.{n}"), ("btn", n))

    def test_waiting_leaves_the_lock_to_others(self):
        clk, looks = [1000.0], []

        def go(ui, st):
            looks.append(clk[0])
            clk[0] += 30
        g = FakeGemini(clk, None)
        g.by_id = lambda *a: "STOP"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core.time, "sleep", lambda x: clk.__setitem__(0, clk[0] + x)), \
                mock.patch.object(core.time, "monotonic", lambda: clk[0]), mock.patch.object(core, "UI", return_value=g), mock.patch.object(core, "_go", go), \
                mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "_screen", return_value=""), \
                mock.patch("gemcue.ax.screen_locked", return_value=False), self.assertRaises(core.Timeout):
            core._wait_task({"stage": d}, 560, lambda m: None, None)
        self.assertGreater(len(looks), 3)
        self.assertTrue(all(b - a >= 120 for a, b in zip(looks, looks[1:])), looks)


class GeminiFailsPartway(unittest.TestCase):
    WHY = "發生錯誤\n工作階段意外結束，請再試一次。"
    OLD = [("AXHeading", core.USER_MSG, "上一件"), ("AXStaticText", None, "上一件的回覆"), ("AXButton", "copy-button", None)]
    FAIL = [("AXStaticText", None, "Gemini 目前無法回覆"), ("AXStaticText", core.FAILED, "warning"), ("AXStaticText", core.FAILED, "發生錯誤"),
            ("AXStaticText", core.FAILED, "工作階段意外結束，請再試一次。"), ("AXButton", core.FAILED, "再試一次")]
    NEW = [("AXHeading", core.USER_MSG, "這一件")]

    def ui(self, nodes, running=False):
        g = mock.Mock(role=lambda e: e[0], ident=lambda e: e[1], attr=lambda e, k: e[2], still=contextlib.nullcontext)
        g.all = lambda pred, root=None: [n for n in nodes if pred(n)]
        g.by_id = lambda i, root=None: "STOP" if i == "stop_button" and running else None
        return g

    def wait(self, how, nodes, running=False, **st):
        clk = [1000.0]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core.time, "sleep", lambda x: clk.__setitem__(0, clk[0] + x)), \
                mock.patch.object(core.time, "monotonic", lambda: clk[0]), mock.patch.object(core, "UI", return_value=self.ui(nodes, running)), \
                mock.patch.object(core, "_go"), mock.patch.object(core, "_answer_card", return_value=None), mock.patch.object(core, "lock", contextlib.nullcontext), \
                mock.patch.object(core, "copy_reply", return_value="上一件的回覆"), mock.patch("gemcue.ax.screen_locked", return_value=False):
            st.update(stage=d, sent=0)
            return how(st, 3600, lambda m: None, None), st, clk[0] - 1000

    def test_only_the_current_round_counts(self):
        for nodes, want in ((self.OLD + self.NEW + self.FAIL, self.WHY), (self.OLD + self.FAIL + self.NEW, None), (self.OLD + self.NEW, None)):
            self.assertEqual(core._failed(self.ui(nodes)), want)
        ui = self.ui(self.OLD + self.NEW + [("AXStaticText", None, "這一件的回覆")])
        self.assertEqual((core._screen(ui, new=True), core._screen(ui)), ("這一件的回覆", "上一件的回覆\n這一件的回覆"))

    def test_failure_ends_both_modes_with_code_8(self):
        for how, more in ((core._wait_task, {}), (core._wait_chat, {"copies": 1})):
            got, st, took = self.wait(how, self.OLD + self.NEW + self.FAIL, **more)
            self.assertEqual((got, st["failed"]), ((False, self.WHY), True))
            self.assertLess(took, 30)
            res = {}
            self.assertEqual((core._media_code(st, res), res["status"], res["reason"]), (8, "failed", "gemini_failed"))

    def test_stopping_to_ask_does_not_hand_over_old_replies(self):
        got, st, _ = self.wait(core._wait_task, self.OLD + self.NEW + [("AXStaticText", None, "要改哪一份？")])
        self.assertEqual((got, "failed" in st), ((False, "要改哪一份？"), False))

    def test_no_activity_is_a_timeout_not_a_question(self):
        with self.assertRaises(core.Timeout) as e:
            self.wait(core._wait_task, self.OLD + self.NEW, running=True)
        self.assertIn(str(core.STALL // 60), str(e.exception))


class InterruptedRightAfterSend(unittest.TestCase):
    def test_job_is_recorded(self):
        for pressed in (True, False):
            clk = [1000.0]
            g = FakeGemini(clk, None)
            stop = mock.patch.object(core, "_sent", side_effect=SystemExit(143)) if pressed else mock.patch.object(core, "media", side_effect=SystemExit(143))
            with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_awake"), \
                    mock.patch.object(core, "UI", return_value=g), mock.patch.object(core, "open_composer", lambda *a, **k: None), \
                    mock.patch("gemcue.ax.screen_locked", return_value=False), stop:
                with self.assertRaises(SystemExit):
                    core.run("你好")
                self.assertEqual((len(g.sent), [j["pending"] for j in core.jobs()]), (1, [True]) if pressed else (0, []))


    def test_unsure_send_keeps_both_heads(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)):
            core._save("slots.json", {"s": {"stage": d, "chat": "c", "jobs": 1, "head": "上一件的開頭"}})
            now = {"copies": 0, "model_used": None, "model": None, "effort": None, "head": "這一件的開頭"}
            for unsure, last, took in ((True, "上一件的開頭，後面", False), (True, "這一件的開頭，後面", False), (False, "上一件的開頭，後面", True)):
                core._set_slot("s", head="上一件的開頭", sending=None)
                core._record({"id": "x", "slot": "s"}, now, {}, Path(d), 0, unsure=unsure)
                with mock.patch.object(core, "_last_user", return_value=last):
                    self.assertEqual(core._user_took(None, core.slots()["s"]), took, (unsure, last))


@mac_files
class Site(unittest.TestCase):
    def test_pages_match_their_source(self):
        r = subprocess.run([sys.executable, str(Path(__file__).parents[1] / "site/build.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()


class Installer(unittest.TestCase):
    @mac_files
    def test_installer_argument_reaches_the_menu(self):
        mac = Path(__file__).parents[1] / "packaging/macos"
        arg = re.search(r'open -n "\$APP" --args (\S+?);', (mac / "scripts/postinstall").read_text()).group(1)
        launcher = (mac / "launcher.c").read_text()
        self.assertIn(f'argc == 2 && !strcmp(argv[1], "{arg}")', launcher)
        self.assertIn("(argc == 1 || installed) && getppid() == 1", launcher)
        self.assertIn("{menu, installed ? argv[1] : NULL, NULL}", launcher)
        self.assertIn(f'CommandLine.arguments.contains("{arg}")', (mac / "menu/main.swift").read_text())


@mac_files
class Uninstaller(unittest.TestCase):
    def remove(self, link=None, app=True, running=""):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = Path(d.name).resolve()
        self.app, self.link, self.log, out = root / "Applications/gemcue.app", root / "bin/gemcue", root / "log", root / "out.json"
        (root / "fake").mkdir(), self.link.parent.mkdir()
        for name, body in {"launchctl": 'shift 2; exec "$@"', "sudo": 'shift 3; exec "$@"', "lsof": f"echo {running}", **{n: f'echo {n} "$@" >> "{self.log}"' for n in ("tccutil", "pkgutil")}}.items():
            (root / "fake" / name).write_text(f"#!/bin/sh\n{body}\n")
            (root / "fake" / name).chmod(0o755)
        if app:
            (self.app / "Contents/MacOS").mkdir(parents=True)
            for name in ("gemcue", "gemcue-menu"):
                f = self.app / "Contents/MacOS" / name
                f.write_text(f'#!/bin/sh\necho {name} "$@" "$GEMCUE_LANG" >> "{self.log}"\necho \'{{"status": "ok"}}\'\n')
                f.chmod(0o755)
        self.link.symlink_to(link or self.app / "Contents/MacOS/gemcue")
        s = (Path(__file__).parents[1] / "packaging/macos/uninstaller/remove.sh").read_text(encoding="utf-8")
        s = s.replace("APP=/Applications/gemcue.app", f'APP="{self.app}"').replace("LINK=/usr/local/bin/gemcue", f'LINK="{self.link}"')
        self.assertNotIn("=/Applications", s)
        r = subprocess.run(["/bin/sh", "-c", s, "remove.sh", getpass.getuser(), "ja", str(out)], env={"PATH": f"{root / 'fake'}:/usr/bin:/bin"}, capture_output=True, text=True)
        self.out = out.read_text() if out.exists() else ""
        self.did = self.log.read_text().splitlines() if self.log.exists() else []
        return r.returncode

    def test_settings_go_first_then_the_app(self):
        self.assertEqual(self.remove(), 0)
        self.assertEqual(self.did[:4], ["gemcue connect --remove --json ja", "gemcue _owned ja", "gemcue-menu --forget-login ja", "tccutil reset Accessibility com.shiyulab.gemcue"])
        self.assertEqual((self.did[-1], json.loads(self.out)), ("pkgutil --forget com.shiyulab.gemcue", {"status": "ok"}))
        self.assertEqual((self.app.exists(), self.link.is_symlink()), (False, False))

    def test_running_copies_are_stopped_first(self):
        p = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(p.kill)
        threading.Thread(target=p.wait, daemon=True).start()
        self.assertEqual(self.remove(running=p.pid), 0)
        self.assertEqual((p.poll(), self.app.exists()), (-15, False))

    def test_finished_window_does_not_contradict_itself(self):
        s = (Path(__file__).parents[1] / "packaging/macos/uninstaller/main.swift").read_text(encoding="utf-8")
        self.assertIn("var notes = skills.isEmpty && !codex ? [Copy.doneNote] : []", s)
        self.assertLess(s.index("trashItem(at:"), s.index('for f in of("delete")'))

    def test_command_from_another_install_is_kept(self):
        self.assertEqual(self.remove(link="/opt/other/gemcue"), 0)
        self.assertEqual((self.app.exists(), self.link.is_symlink()), (False, True))

    def test_nothing_happens_without_the_app(self):
        self.assertEqual(self.remove(app=False), 1)
        self.assertEqual((self.did, self.link.is_symlink()), ([], True))

    def test_only_what_gemcue_made_goes_to_the_trash(self):
        with tempfile.TemporaryDirectory() as d:
            state, work = Path(d).resolve() / "state", Path(d).resolve() / "Gemcue"
            def listed():
                with mock.patch.object(core, "STATE", state), mock.patch.object(files, "ROOT", work), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                    self.assertEqual(cli.cmd_owned([]), 0)
                return json.loads(out.getvalue())
            self.assertEqual(listed()["trash"], [])
            for x in (state / "jobs", state / "stash", work / "slot-1", work / "slot-12"):
                x.mkdir(parents=True)
            for x in (state / "config.json", state / "slots.json.123", state / ".DS_Store"):
                x.write_text("{}")
            r = listed()
            self.assertEqual((r["trash"], r["delete"], r["kept"], r["left"]), ([str(work)], [str(state)], [], []))
            (state / "stash/a").mkdir()
            self.assertEqual((listed()["trash"], listed()["delete"]), ([str(state), str(work)], []))
            (state / "jobs/a.json").write_text("{}"), (state / "backup/a").mkdir(parents=True)
            self.assertEqual((listed()["kept"], listed()["left"]), ([str(state / "backup"), str(state / "jobs")], []))
            for x in (state / "my.json", work / "slot-1-mine", work / "照片.jpg"):
                x.write_text("我的")
            r = listed()
            self.assertEqual(r["left"], [str(state), str(work)])
            self.assertEqual(sorted(r["trash"]), sorted(map(str, (state / "stash", work / "slot-1", work / "slot-12"))))
            self.assertEqual(sorted(r["delete"]), sorted(map(str, (state / "config.json", state / "slots.json.123"))))
            for put, ours in ((lambda c: (c / "gemcueab12cd").mkdir(parents=True), True), (lambda c: (c / "我的").mkdir(parents=True), False), (lambda c: c.write_text("使用者的檔案"), False)):
                put(work / "chat")
                self.assertEqual(str(work / "chat") in listed()["trash"], ours)
                shutil.rmtree(work / "chat") if (work / "chat").is_dir() else (work / "chat").unlink()

    def test_list_of_own_data_is_complete(self):
        src = "".join(f.read_text(encoding="utf-8") for f in (Path(__file__).parents[1] / "src/gemcue").glob("*.py"))
        names = {*re.findall(r'_(?:save|load)\("([^"]+)"', src), *re.findall(r'STATE / f?"([\w.]+)', src)}
        self.assertGreater(len(names), 15)
        self.assertEqual(names - set(cli.STATE_ITEMS), set())

    def test_window_has_every_message_in_three_languages(self):
        s = (Path(__file__).parents[1] / "packaging/macos/uninstaller/main.swift").read_text(encoding="utf-8")
        self.assertNotRegex(s, r', ""[,)]')


class Reviewed(unittest.TestCase):
    MAC = Path(__file__).parents[1] / "packaging/macos"

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name).resolve()
        p = mock.patch.object(core, "STATE", self.d / "state")
        p.start(), self.addCleanup(p.stop)

    def test_only_copy_is_kept_as_long_as_the_record(self):
        old = time.time() - 2 * 86400
        for jid, more in (("a", {}), ("b", {"orphaned": True}), ("c", {"unapplied": True}), ("d", {"unapplied": False})):
            core._save(f"jobs/{jid}.json", {"id": jid, "started": old, "touched": old, "pending": False, "cwd": "/p", **more})
            (core.STATE / "stash" / jid).mkdir(parents=True)
        core.expire()
        self.assertEqual(sorted(x.name for x in (core.STATE / "stash").iterdir()), ["b", "c"])
        for jid in "bc":
            core._save(f"jobs/{jid}.json", {"id": jid, "started": 1, "touched": time.time() - core.KEEP - 9, "pending": False, "cwd": "/p", "orphaned": True})
        core.expire()
        self.assertEqual(list((core.STATE / "stash").iterdir()), [])

    def test_unapplied_versions_are_noted(self):
        stage, folder = self.d / "stage", self.d / "work"
        st = {"id": "x", "stage": str(stage), "folder": str(folder), "source": None, "before": {}, "apply": False}
        with mock.patch.object(files, "copy_back", return_value=({"created": [], "modified": [], "not_applied": ["a.txt"], "conflicts": [], "blocked": []}, {}, {})):
            core._collect(st, {})
            self.assertTrue(st["unapplied"])
        with mock.patch.object(files, "copy_back", return_value=({"created": ["b"], "modified": [], "not_applied": [], "conflicts": [], "blocked": []}, {}, {})):
            core._collect(st, {})
            self.assertFalse(st["unapplied"])

    def test_files_made_for_text_jobs_are_not_deleted(self):
        (core.STATE / "blank/abc").mkdir(parents=True)
        core._save("config.json", {})
        with mock.patch.object(files, "ROOT", self.d / "none"), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            cli.cmd_owned([])
        got = json.loads(out.getvalue())
        self.assertEqual((got["kept"], got["delete"]), ([str(core.STATE / "blank")], [str(core.STATE / "config.json")]))

    def test_project_file_cannot_name_a_folder_outside(self):
        p = self.d / "project"
        (p / "docs").mkdir(parents=True), (self.d / "private").mkdir()
        (p / "link").symlink_to(self.d / "private")
        for bad in (str(self.d / "private"), "../private", "link"):
            (p / ".gemcue.toml").write_text(f'mode = "task"\nmodel = "neon"\nfolder = "{bad}"\n')
            with self.assertRaises(UsageError, msg=bad):
                core.settle(None, None, None, None, False, False, p)
        (p / ".gemcue.toml").write_text('mode = "task"\nmodel = "neon"\nfolder = "docs"\n')
        got = core.settle(None, None, None, None, False, False, p)
        self.assertEqual(got["folder"], str(p / "docs"))
        self.assertIn(str(p / "docs"), got["source"])

    @mac_files
    def test_root_reads_nothing_the_user_can_change(self):
        s, sh, build = ((self.MAC / f).read_text(encoding="utf-8") for f in ("uninstaller/main.swift", "uninstaller/remove.sh", "build.sh"))
        self.assertIn('["/bin/sh", "-c", removeScript,', s)
        self.assertNotIn("cp uninstaller/remove.sh", build)
        self.assertIn("#if !WITH_SCRIPT\nlet removeScript = \"\"\n#endif", s)
        self.assertIn('-D WITH_SCRIPT -target arm64-apple-macos15.0 uninstaller/main.swift "$OUT/script.swift"', build)
        for line in sh.splitlines():
            if '"$out' in line:
                self.assertRegex(line, r"^as_user /bin/sh -c '[^']*>\"\$1\"")
        self.assertNotIn('"""', sh)

    def test_source_checkout_is_not_used_for_copies(self):
        root = self.d / "Gemcue"
        (root / ".git").mkdir(parents=True)
        mode = root.stat().st_mode
        with mock.patch.object(files, "ROOT", root), self.assertRaises(UsageError):
            files.prepare(root)
        self.assertEqual(root.stat().st_mode, mode)

    def test_more_key_files_are_left_out(self):
        for n in (".dev.vars", "office.ovpn", "kubeconfig", "app-firebase-adminsdk-x1.json", "local.settings.json"):
            self.assertTrue(files.secret(n), n)


class AfterReinstall(unittest.TestCase):
    @mac_files
    def test_old_records_do_not_count_as_set_up(self):
        from gemcue import status
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(ax, "trusted", return_value=True), \
                mock.patch.object(ax, "running", return_value=True), mock.patch.object(ax, "app_path", return_value="/g"):
            core._save("jobs/old.json", {"id": "old", "started": 1, "sent": 1, "touched": 1, "pending": False, "cwd": "/p"})
            s = status.status()
            self.assertEqual((s["ready"], s["slots"]), (True, False))
            core._save("slots.json", {"slot-1": {"stage": "/x", "chat": "c"}})
            self.assertTrue(status.status()["slots"])
        s = (Path(__file__).parents[1] / "packaging/macos/menu/main.swift").read_text(encoding="utf-8")
        self.assertIn("var noChats: Bool { ready == false || slots == false && text_only != true }", s)
        self.assertEqual((s.count("if noChats {"), s.count("ready == false")), (2, 1))

    def test_prompt_is_closed_even_when_stopped_early(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(ax, "prompts", return_value={}), mock.patch.object(ax, "ask_trust"), \
                mock.patch.object(ax, "host_app", return_value="終端機"), mock.patch.object(ax, "trusted", return_value=False), mock.patch.object(ax, "close_prompt") as closed, \
                mock.patch("gemcue.card.settings_apps", return_value=[1]), mock.patch("gemcue.card.open_settings"), mock.patch("time.sleep", side_effect=SystemExit(143)):
            with self.assertRaises(SystemExit):
                cli.ask_permission(lambda m: None, 9)
        closed.assert_called_once()

    def test_prompt_is_found_by_its_window(self):
        waiting, showing = (mock.Mock(**{"processIdentifier.return_value": n}) for n in (7, 8))
        kit, quartz = mock.Mock(), mock.Mock()
        kit.NSRunningApplication.runningApplicationsWithBundleIdentifier_.return_value = [waiting, showing]
        quartz.CGWindowListCopyWindowInfo.return_value = [{"kCGWindowNumber": 1, "kCGWindowOwnerPID": 8}, {"kCGWindowNumber": 2, "kCGWindowOwnerPID": 99}]
        with mock.patch.dict(sys.modules, {"AppKit": kit, "Quartz": quartz}):
            self.assertEqual(ax.prompts(), {1: showing})
            ax.close_prompt()
        self.assertEqual((showing.forceTerminate.called, waiting.forceTerminate.called), (True, False))

    def test_prompt_is_closed_only_when_it_is_ours_and_access_is_on(self):
        from gemcue import card
        for on, others, closes in ((True, {}, True), (False, {}, False), (True, {5: "別的 App 的"}, False)):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(ax, "host_app", return_value="Terminal"), \
                    mock.patch.object(ax, "ask_trust"), mock.patch.object(ax, "trusted", return_value=on), mock.patch.object(card, "settings_apps", return_value=[]), \
                    mock.patch.object(card, "open_settings"), mock.patch.object(ax, "prompts", return_value=others), mock.patch.object(ax, "close_prompt") as closed:
                cli.ask_permission(lambda m: None, 0)
            self.assertEqual(closed.called, closes)


class ConnectAgents(unittest.TestCase):
    OTHER = 'model = "x"\n\n[mcp_servers.other]\ncommand = "a"\n'

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name).resolve()
        for p in (mock.patch.object(Path, "home", return_value=self.home), mock.patch.dict(os.environ), mock.patch.object(cli, "_command", return_value="/usr/local/bin/gemcue")):
            p.start(), self.addCleanup(p.stop)
        os.environ.pop("CODEX_HOME", None), os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.toml = self.home / ".codex/config.toml"

    def run_it(self, *a):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_connect([*a, "--json"]), 0)
        return json.loads(out.getvalue())

    def test_only_agents_that_are_there(self):
        self.assertEqual((len(self.run_it()["installed"]), (self.home / ".claude").exists(), self.toml.parent.exists()), (1, False, False))
        (self.home / ".claude").mkdir()
        self.assertEqual(len(self.run_it()["installed"]), 2)

    def test_old_skill_is_updated(self):
        self.run_it()
        f = self.home / ".agents/skills/gemcue/SKILL.md"
        f.write_text("舊版")
        self.run_it()
        self.assertEqual(f.read_text(encoding="utf-8"), cli.text_of("SKILL.md"))

    def test_codex_round_trip_leaves_the_rest_alone(self):
        import tomllib
        self.toml.parent.mkdir()
        self.toml.write_text(self.OTHER)
        self.toml.chmod(0o600)
        self.assertEqual(self.run_it()["codex"], "added")
        got = tomllib.loads(self.toml.read_text())
        self.assertEqual((got["model"], got["mcp_servers"]["gemcue"], sorted(got["mcp_servers"])), ("x", {"command": "/usr/local/bin/gemcue", "args": ["mcp"]}, ["gemcue", "other"]))
        self.assertEqual(self.toml.stat().st_mode & 0o777, 0o600)
        self.assertIsNone(self.run_it()["codex"])
        self.assertEqual(self.run_it("--remove")["codex"], "removed")
        self.assertEqual((self.toml.read_text(), self.toml.with_name("config.toml.before-gemcue").read_text()), (self.OTHER, self.OTHER))
        self.assertFalse((self.home / ".agents/skills/gemcue").exists())

    def test_settings_written_between_the_markers_survive(self):
        import tomllib
        self.toml.parent.mkdir()
        self.toml.write_text(self.OTHER, encoding="utf-8")
        self.run_it()
        t = self.toml.read_text(encoding="utf-8").replace('model = "x"', 'model = "y"')
        t = t.replace("# gemcue:end", 'startup_timeout_sec = 60\n[mcp_servers.gemcue.env]\nA = "1"\n# 我的註解\n[projects."/me/work"]\ntrust_level = "trusted"\n# gemcue:end\n[later]\nb = 1')
        self.toml.write_text(t, encoding="utf-8")
        with mock.patch.object(cli, "_command", return_value="/new/gemcue"):
            self.assertEqual(self.run_it()["codex"], "updated")
            self.assertIsNone(self.run_it()["codex"])
        new = self.toml.read_text(encoding="utf-8")
        self.assertEqual(new, t.replace("/usr/local/bin/gemcue", "/new/gemcue"))
        self.assertEqual(tomllib.loads(new)["mcp_servers"]["gemcue"], {"command": "/new/gemcue", "args": ["mcp"], "startup_timeout_sec": 60, "env": {"A": "1"}})
        self.assertEqual(self.run_it("--remove")["codex"], "removed")
        left = self.toml.read_text(encoding="utf-8")
        self.assertEqual(tomllib.loads(left), {"model": "y", "mcp_servers": {"other": {"command": "a"}}, "projects": {"/me/work": {"trust_level": "trusted"}}, "later": {"b": 1}})
        self.assertEqual(("# 我的註解" in left, "gemcue" in left), (True, False))

    def test_codex_config_is_left_alone_when_other_settings_would_change(self):
        self.toml.parent.mkdir()
        self.run_it()
        old = self.toml.read_text(encoding="utf-8")
        with mock.patch.object(cli, "_own_part", return_value=""), mock.patch.object(cli, "_others", side_effect=[{"a": 1}, {}]):
            self.assertIn("codex_error", self.run_it("--remove"))
        self.assertEqual(self.toml.read_text(encoding="utf-8"), old)

    def test_edited_guides_are_saved_first(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "s"):
            f = self.home / ".agents/skills/gemcue/SKILL.md"
            self.assertNotIn("kept", self.run_it())
            f.write_text("我改過的", encoding="utf-8")
            (f.parent / "notes.md").write_text("筆記", encoding="utf-8")
            kept = self.run_it()["kept"]
            self.assertEqual(([Path(k).read_text(encoding="utf-8") for k in kept], f.read_text(encoding="utf-8")), (["我改過的"], cli.text_of("SKILL.md")))
            core._save("connect.json", {**core._load("connect.json", {}), "skill": __import__("hashlib").sha256("上一版".encode()).hexdigest()})
            f.write_text("上一版", encoding="utf-8")
            self.assertNotIn("kept", self.run_it())
            f.write_text("又改", encoding="utf-8")
            self.assertEqual(len(self.run_it("--remove")["kept"]), 1)
            self.assertEqual((f.exists(), (f.parent / "notes.md").is_file()), (False, True))

    def test_claude_settings_folders_managed_by_orca(self):
        (self.home / ".claude/skills").mkdir(parents=True)
        own, orca = self.home / "own/skills", self.home / "Library/Application Support/orca/claude-profiles"
        own.mkdir(parents=True)
        for name, to in (("a", self.home / ".claude/skills"), ("b", own), ("c", None)):
            (orca / name / "home").mkdir(parents=True)
            if to:
                (orca / name / "home/skills").symlink_to(to)
        self.assertEqual(len(self.run_it()["installed"]), 3)
        self.assertEqual(((own / "gemcue/SKILL.md").is_file(), (orca / "c/home/skills").exists()), (True, False))
        self.run_it("--remove")
        self.assertEqual((own.is_dir(), (own / "gemcue").exists()), (True, False))

    def test_agents_installed_later_are_connected_unless_undone(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "s"):
            self.assertEqual(self.run_it("--auto")["installed"], [])
            self.run_it()
            (self.home / ".claude").mkdir(), self.toml.parent.mkdir()
            r = self.run_it("--auto")
            self.assertEqual((len(r["installed"]), r["codex"]), (2, "added"))
            self.run_it("--remove")
            self.assertEqual((self.run_it("--auto")["installed"], "gemcue" in self.toml.read_text()), ([], False))

    def test_undone_by_the_user_stays_undone_after_an_update(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "s"):
            self.assertEqual(len(self.run_it("--setup")["installed"]), 1)
            self.run_it("--remove")
            self.assertEqual(self.run_it("--setup")["installed"], [])
            self.assertEqual(len(self.run_it()["installed"]), 1)

    def test_edited_guide_is_left_alone_unless_asked(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d) / "s"):
            f = self.home / ".agents/skills/gemcue/SKILL.md"
            f.parent.mkdir(parents=True)
            f.write_text("0.1.7 裝的", encoding="utf-8")
            self.assertEqual(len(self.run_it("--setup")["kept"]), 1)
            f.write_text("我改過的", encoding="utf-8")
            for how in ("--auto", "--setup"):
                r = self.run_it(how)
                self.assertEqual((f.read_text(encoding="utf-8"), len(r["installed"]), "kept" in r), ("我改過的", 1, False))
            self.assertEqual(len(self.run_it()["kept"]), 1)

    def test_linked_skill_folder_is_not_followed(self):
        mine = self.home / "code/gemcue-skill"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("開發中", encoding="utf-8")
        (self.home / ".claude/skills").mkdir(parents=True), (self.home / ".agents/skills").mkdir(parents=True)
        (self.home / ".claude/skills/gemcue").symlink_to(mine)
        self.run_it(), self.run_it("--remove")
        self.assertEqual(((mine / "SKILL.md").read_text(encoding="utf-8"), (self.home / ".claude/skills/gemcue").is_symlink()), ("開發中", True))
        (self.home / ".claude/skills/gemcue").unlink()
        (self.home / ".claude/skills/gemcue").symlink_to(self.home / ".agents/skills/gemcue")
        self.run_it(), self.run_it("--remove")
        self.assertFalse((self.home / ".claude/skills/gemcue").is_symlink())

    def test_one_bad_folder_does_not_stop_the_rest(self):
        (self.home / ".claude/skills").mkdir(parents=True), self.toml.parent.mkdir()
        (self.home / ".agents/skills").mkdir(parents=True)
        (self.home / ".agents/skills").chmod(0o500)
        self.addCleanup((self.home / ".agents/skills").chmod, 0o700)
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_connect(["--json"]), 1)
        r = json.loads(out.getvalue())
        self.assertEqual((r["status"], len(r["skill_errors"]), len(r["installed"]), r["codex"]), ("error", 1, 1, "added"))

    def test_broken_links_of_the_user_are_left_alone(self):
        for t in (".claude/skills", ".agents/skills"):
            (self.home / t).mkdir(parents=True)
        mine = self.home / ".claude/skills/gemcue"
        mine.symlink_to("/Volumes/not-mounted/gemcue")
        self.run_it("--remove")
        self.assertTrue(mine.is_symlink())
        mine.unlink(), mine.symlink_to(self.home / ".agents/skills/gemcue")
        self.run_it()
        mine.parent.chmod(0o500)
        self.addCleanup(mine.parent.chmod, 0o700)
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(cli.cmd_connect(["--remove", "--json"]), 1)
        self.assertEqual(json.loads(out.getvalue())["skill_errors"], [str(mine)])

    def test_codex_section_with_the_full_path_is_reported(self):
        self.toml.parent.mkdir()
        self.toml.write_text('[mcp_servers.gemcue]\ncommand = "/Applications/gemcue.app/Contents/MacOS/gemcue"\n')
        self.assertIn("codex_error", self.run_it("--remove"))

    def test_codex_section_without_markers_is_reported(self):
        self.toml.parent.mkdir()
        self.run_it()
        text = "\n".join(x for x in self.toml.read_text().splitlines() if not x.startswith("#")) + "\n"
        self.toml.write_text(text)
        r = self.run_it("--remove")
        self.assertEqual(("codex_error" in r, self.toml.read_text()), (True, text))

    def test_codex_writing_at_the_same_time_is_not_lost(self):
        import tomllib
        self.toml.parent.mkdir()
        self.toml.write_text(self.OTHER)
        real, once = cli._others, []

        def others(t):
            if not once:
                once.append(self.toml.write_text(self.OTHER.replace('"x"', '"剛選的"'), encoding="utf-8"))
            return real(t)
        with mock.patch.object(cli, "_others", others):
            self.assertEqual(self.run_it()["codex"], "added")
        got = tomllib.loads(self.toml.read_text(encoding="utf-8"))
        self.assertEqual((got["model"], "gemcue" in got["mcp_servers"]), ("剛選的", True))

    def test_older_copy_found_first_is_mentioned(self):
        self.assertNotIn("other", self.run_it())
        f = self.home / ".local/bin/gemcue"
        f.parent.mkdir(parents=True), f.write_text("")
        self.assertNotIn("other", self.run_it())
        with mock.patch.object(sys, "executable", "/Applications/gemcue.app/Contents/MacOS/gemcue"):
            self.assertIn("uv tool uninstall gemcue", self.run_it()["other"])
            f.unlink(), f.symlink_to("/Applications/gemcue.app/Contents/MacOS/gemcue")
            self.assertNotIn("other", self.run_it())

    def test_own_or_broken_codex_config_is_not_touched(self):
        self.toml.parent.mkdir()
        for text in ('[mcp_servers.gemcue]\ncommand = "mine"\n', "這不是 [toml"):
            self.toml.write_text(text)
            for a in ((), ("--remove",)):
                r = self.run_it(*a)
                self.assertEqual((r["codex"], self.toml.read_text(), "codex_error" in r), (None, text, "toml" in text))

    @mac_files
    def test_installer_says_what_it_adds(self):
        mac = Path(__file__).parents[1] / "packaging/macos"
        self.assertIn('<welcome file="welcome.html"', (mac / "build.sh").read_text())
        self.assertIn('gemcue(["connect", "--setup", "--json"]', (mac / "menu/main.swift").read_text())
        for l, uninstall in (("zh-Hant", "移除 gemcue…"), ("en", "Uninstall gemcue…"), ("ja", "gemcue をアンインストール…")):
            t = (mac / f"installer/{l}.lproj/welcome.html").read_text(encoding="utf-8")
            self.assertIn(f'"{uninstall}"', (mac / "menu/main.swift").read_text(encoding="utf-8"))
            for word in ("Claude Code", "Codex", uninstall):
                self.assertIn(word, t)


class NothingToChoose(unittest.TestCase):
    def look(self, menu, had=False):
        ui = mock.Mock(label=lambda b: b)
        ui.wait.side_effect = None if menu is not None else DeskError("沒有選單")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_had_choice", return_value=had), \
                mock.patch.object(core, "_open_menu", return_value=menu), mock.patch.object(core, "_close_menu"):
            core._note_choice(ui)
            return core.no_choice(), (Path(d) / "choice.json").exists()

    def test_only_auto_or_no_menu_means_nothing_to_choose(self):
        self.assertEqual(self.look(None), (True, True))
        self.assertEqual(self.look((["自動"], None)), (True, True))
        self.assertEqual(self.look((["Helium", "Neon"], None)), (False, True))
        self.assertEqual(self.look((["自動"], "思考")), (False, True))
        self.assertEqual(self.look(None, had=True), (False, False))

    def test_unreadable_menu_is_not_recorded(self):
        with mock.patch.object(core, "_open_menu", side_effect=ValueError):
            ui = mock.Mock()
            with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), mock.patch.object(core, "_had_choice", return_value=False):
                core._note_choice(ui)
                self.assertFalse(core.no_choice())


@mac_files
class AppIcon(unittest.TestCase):
    def test_icons_fill_the_whole_square(self):
        icon = Path(__file__).parents[1] / "packaging/macos/icon"
        for name, size in (("app-icon-1024.png", 1024), ("app-icon-128.png", 128), ("app-icon-64.png", 64)):
            head = (icon / name).read_bytes()[:26]
            self.assertEqual((int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")), (size, size), name)
            self.assertEqual(head[25], 2, f"{name} 要是沒有透明的 RGB")

    def test_build_leaves_out_the_small_1x_images(self):
        build = (Path(__file__).parents[1] / "packaging/macos/build.sh").read_text(encoding="utf-8")
        app = build[build.index("S=$OUT/gemcue.iconset"):build.index("FILEICON=")]
        for name in ("icon_16x16.png", "icon_32x32.png", ":16x16", ":32x32 "):
            self.assertNotIn(name, app)


class Media(unittest.TestCase):
    class FakeUI:
        def __init__(self, idents):
            self.idents = idents

        def ident(self, e):
            return None if isinstance(e, tuple) else e

        def role(self, e):
            return e[0] if isinstance(e, tuple) else "AXButton"

        def label(self, e):
            return e[1] if isinstance(e, tuple) else ""

        def all(self, pred, root=None):
            return [e for e in self.idents if pred(e)]

    def test_counts_image_cards_without_an_identifier(self):
        from gemcue import fetch
        for word in ("生成的圖像", "Generated image"):
            card = ("AXButton", word)
            ui = self.FakeUI([("AXHeading", word), ("AXTextArea", ""), card, ("AXButton", "Regenerate"), "copy-button", card, "tab_stop_rich_image_card_0"])
            self.assertEqual(core.media(ui), {"images": 3, "files": 0, "audio": 0})
            g = fetch.Grab.__new__(fetch.Grab)
            g.ui = ui
            self.assertEqual(g.cards(), [card, card, "tab_stop_rich_image_card_0"])
            with mock.patch.object(fetch.time, "sleep"):
                self.assertEqual(fetch.plan(g.idents(), 1, 2, 3), [(1, 1, 0), (2, 1, 1)])

    def test_zero_is_counted_again_only_when_the_chat_is_its_own(self):
        from gemcue import fetch
        st = {"id": "a", "chat": "c1", "media_before": {"images": 0}, "attachments": {"images": 0}}
        for others, change, again in (([], {}, True), ([{"id": "b", "chat": "c2"}], {}, True), ([{"id": "b", "chat": "c1"}], {}, False), ([], {"attachments": {"images": 1}}, False),
                                      ([], {"attachments": None}, True), ([], {"media_before": None}, False), ([], {"media_before": {"images": 2}}, False), ([], {"attachments": {"images": None}}, False), ([], {"recounted": True}, False)):
            with mock.patch.object(core, "jobs", return_value=[st, *others]):
                self.assertIs(fetch._count_again({**st, **change}), again, (others, change))

    def test_counts_merged_image_cards_and_files(self):
        ui = self.FakeUI(["copy-button", "tab_stop_rich_image_card_0-tab_stop_rich_image_card_1-tab_stop_rich_image_card_2",
                          "tab_stop_rich_image_card_0", "generatedFilePreview.header.saveAsButton",
                          "generatedFilePreview.sidePanel.saveAsButton", "audio_player_download_button", None])
        self.assertEqual(core.media(ui), {"images": 4, "files": 1, "audio": 1})

    def after(self, st, now, held=False):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)), \
                mock.patch.object(core, "_screen_locked", return_value=False), mock.patch.object(core, "UI"), \
                mock.patch.object(core, "_go"), mock.patch.object(core, "media", return_value=now), mock.patch.object(core, "MEDIA_LOCK", 0.5):
            Path(d).mkdir(exist_ok=True)
            f = open(Path(d) / "lock", "w")
            if held:
                fcntl.flock(f, fcntl.LOCK_EX)
            t = time.monotonic()
            try:
                return core._media_after(st), time.monotonic() - t
            finally:
                f.close()

    def check(self, st, new, reply=""):
        res = {"status": "ok", "reply": reply}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)):
            (Path(d) / "jobs").mkdir()
            return core._check_media(st, res, new)

    def test_new_images_exit_7(self):
        new, _ = self.after({"id": "abc123", "media_before": {"images": 9, "files": 0, "audio": 0}}, {"images": 10, "files": 1, "audio": 0})
        res, code = self.check({"id": "abc123"}, new)
        self.assertEqual(code, 7)
        self.assertEqual(res["attachments"], {"images": 1, "files": 1, "audio": 0, "fetched": {}})
        self.assertTrue(res["sent"])
        self.assertIn("不要重送", res["error"])
        self.assertIn("gemcue fetch abc123", res["error"])

    def test_old_images_in_reused_chat_are_not_counted(self):
        new, _ = self.after({"id": "abc123", "media_before": {"images": 9, "files": 0, "audio": 0}}, {"images": 9, "files": 0, "audio": 0})
        self.assertEqual(self.check({"id": "abc123", "reply": "好了"}, new)[1], 0)

    def test_no_baseline_is_unknown_not_new(self):
        new, _ = self.after({"id": "abc123"}, {"images": 9, "files": 0, "audio": 0})
        self.assertIsNone(new)
        new, _ = self.after({"id": "abc123", "media_before": None}, {"images": 9, "files": 0, "audio": 0})
        self.assertIsNone(new)

    def test_screen_held_by_another_job_does_not_block(self):
        new, took = self.after({"id": "abc123", "media_before": {"images": 0, "files": 0, "audio": 0}}, {"images": 1, "files": 0, "audio": 0}, held=True)
        self.assertIsNone(new)
        self.assertLess(took, 2)

    def test_cannot_count_is_not_zero_silently(self):
        res, code = self.check({"id": "abc123", "media_before": None}, None)
        self.assertEqual(code, 0)
        self.assertIsNone(res["attachments"])
        self.assertIn("沒能數", res["note"])

    def test_generated_ref_in_reply_means_images_even_if_uncounted(self):
        res, code = self.check({"id": "abc123"}, None, reply="圖在 watermarked_img_5085749352823887416.jpg")
        self.assertEqual(code, 7)
        self.assertIsNone(res["attachments"]["images"])

    def test_read_keeps_exit_7(self):
        st = {"id": "abc123", "cwd": "/", "started": 0, "pending": False, "reply": "好了", "folder": "/tmp",
              "attachments": {"images": 2, "files": 0, "audio": 0, "fetched": 0}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)):
            (Path(d) / "jobs").mkdir()
            (Path(d) / "jobs" / "abc123.json").write_text(json.dumps(st))
            res = core.read("abc123")
        self.assertEqual(res["code"], 7)
        self.assertEqual(res["attachments"]["images"], 2)
        self.assertEqual(res["status"], "incomplete")


class MediaFlow(unittest.TestCase):
    Z = {"images": 0, "files": 0, "audio": 0}

    def flow(self, extra, now=None, reply="好了", boom=None):
        d = Path(tempfile.mkdtemp()); (d / "jobs").mkdir(); (d / "stage").mkdir(); (d / "f").mkdir()
        st = {"id": "abc123", "cwd": "/", "started": 0, "sent": 1, "pending": True, "folder": str(d / "f"), "stage": str(d / "stage"),
              "slot": "slot-1", "chat": "c", "model_used": "Neon", **extra}

        def media(ui):
            if boom:
                raise boom
            return now
        with contextlib.ExitStack() as s:
            for p in (mock.patch.object(core, "STATE", d), mock.patch.object(core, "UI"), mock.patch.object(core, "_go"),
                      mock.patch.object(core, "media", side_effect=media), mock.patch.object(core, "find_job", return_value=st),
                      mock.patch.object(core, "_wait_task", return_value=(True, None)), mock.patch.object(core, "_collect"),
                      mock.patch.object(core.files, "read_done", return_value=reply), mock.patch.object(core, "_screen_locked", return_value=False),
                      mock.patch.object(core, "expire")):
                s.enter_context(p)
            res, code = core._run([], resume=True, job="abc123")
            again = core.read("abc123")
        shutil.rmtree(d, ignore_errors=True)
        return res, code, again, st

    def test_unexpected_error_while_counting_still_returns_reply(self):
        res, code, again, st = self.flow({"media_before": dict(self.Z, images=9)}, boom=TypeError("pyobjc"))
        self.assertEqual(code, 0)
        self.assertEqual(res["reply"], "好了")
        self.assertIsNone(res["attachments"])
        self.assertIn("note", res)
        self.assertFalse(st["pending"])

    def test_no_baseline_keeps_note_on_read(self):
        res, code, again, _ = self.flow({"media_before": None}, now=dict(self.Z, images=9))
        self.assertEqual(code, 0)
        self.assertIn("note", res)
        self.assertIn("note", again)

    def test_new_image_read_again_is_7(self):
        res, code, again, _ = self.flow({"media_before": dict(self.Z, images=9)}, now=dict(self.Z, images=10))
        self.assertEqual((code, again["code"], again["status"]), (7, 7, "incomplete"))

    def test_reaped_job_with_generated_ref_reads_as_7(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); (d / "jobs").mkdir(); (d / "stage").mkdir()
            (d / "stage" / core.files.DONE).write_text("圖是 watermarked_img_1.jpg")
            (d / "jobs" / "abc123.json").write_text(json.dumps({"id": "abc123", "cwd": "/", "started": 0, "pending": True, "pid": None,
                                                                 "folder": "/tmp", "slot": "slot-1", "media_before": dict(self.Z, images=9)}))
            with mock.patch.object(core, "STATE", d):
                core._reap({"job": "abc123", "stage": str(d / "stage")})
                x = core.read("abc123")
        self.assertEqual((x["code"], x["status"]), (7, "incomplete"))
        self.assertIsNone(x["attachments"]["images"])

    def test_old_job_without_key_gets_no_note(self):
        st = {"id": "abc123", "cwd": "/", "started": 0, "pending": False, "reply": "好了", "folder": "/tmp"}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "STATE", Path(d)):
            (Path(d) / "jobs").mkdir()
            (Path(d) / "jobs" / "abc123.json").write_text(json.dumps(st))
            x = core.read("abc123")
        self.assertEqual(x["code"], 0)
        self.assertNotIn("note", x)


JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


class Fetch(unittest.TestCase):
    from gemcue import fetch as F

    def test_plan_picks_only_this_jobs_cards(self):
        C = "tab_stop_rich_image_card_0"
        three = "tab_stop_rich_image_card_0-tab_stop_rich_image_card_1-tab_stop_rich_image_card_2"
        self.assertEqual(self.F.plan([C, C, C, C], 2, 1), [(2, 1, 0)])
        self.assertEqual(self.F.plan([C, three, C], 1, 3), [(1, 3, 0)])
        self.assertEqual(self.F.plan([C, C, C], 1, 2), [(1, 1, 0), (2, 1, 1)])
        self.assertIsNone(self.F.plan([three, C], 1, 1))
        self.assertIsNone(self.F.plan([C, C], 1, 2))

    class FakeUI:
        def __init__(self):
            self.app = None

        def ident(self, e):
            return e

        def active(self):
            return False

    class FakeGrab:
        def __init__(self, test, cards, home, fail=None, popup=False):
            self.t, self.c, self.home, self.fail, self.popup = test, cards, home, fail, popup
            self.saved, self.tidied, self.restored = [], 0, False

        def __call__(self, ui):
            return self

        def popups(self):
            return [{"X": 0}] if self.popup else []

        def clear(self):
            if self.popup:
                raise DeskError("選單開著")

        def idents(self):
            return self.c

        def shown(self, k):
            return k

        def save(self, k, name, ok=lambda: True):
            if self.fail:
                raise self.fail
            self.saved.append(k)
            (self.home / f"{name}.jpeg").write_bytes(JPEG + str(k).encode())
            return self.home, name

        def tidy(self):
            self.tidied += 1

        def restore(self):
            self.restored = True

    def run_fetch(self, att, cards, before=1, pending=False, idle=99, **kw):
        d = Path(tempfile.mkdtemp())
        home, out, state = d / "home", d / "out", d / "state"
        for x in (home, state / "jobs"):
            x.mkdir(parents=True)
        st = {"id": "abc123", "cwd": str(d), "started": 0, "pending": pending, "reply": "好了", "folder": None,
              "media_before": {"images": before, "files": 0, "audio": 0}, "attachments": att}
        (state / "jobs" / "abc123.json").write_text(json.dumps(st))
        g = self.FakeGrab(self, cards, home, **kw)
        with mock.patch.object(core, "STATE", state), mock.patch.object(core, "UI", return_value=self.FakeUI()), \
                mock.patch.object(core, "_go"), mock.patch.object(self.F.Path, "home", return_value=home), \
                mock.patch.object(self.F.time, "sleep"), mock.patch("gemcue.ax.screen_locked", return_value=False):
            try:
                res, code = self.F.fetch("abc123", out, queue=0, grab=g, idle=lambda: idle)
                again = core.read("abc123")
                return res, code, again, g, out
            finally:
                shutil.rmtree(d, ignore_errors=True)

    C = "tab_stop_rich_image_card_0"

    def att(self, n, **kw):
        return {"images": n, "files": 0, "audio": 0, "fetched": {}, **kw}

    def test_saves_new_images_and_clears_exit_7(self):
        res, code, again, g, out = self.run_fetch(self.att(2), [self.C] * 3)
        self.assertEqual(g.saved, [1, 2])
        self.assertEqual(g.tidied, 2)
        self.assertTrue(g.restored)
        self.assertEqual([Path(p).name for p in res["saved"]], ["image-1.jpeg", "image-2.jpeg"])
        self.assertEqual((code, again["code"]), (0, 0))
        self.assertEqual(res["attachments"]["fetched"], {"images": 2})

    def test_already_saved_are_skipped(self):
        with tempfile.NamedTemporaryFile(suffix=".jpeg") as f:
            f.write(JPEG)
            f.flush()
            res, code, _, g, _ = self.run_fetch(self.att(2, saved={"0": {"path": f.name}}, fetched={"images": 1}), [self.C] * 3)
        self.assertEqual(g.saved, [2])
        self.assertEqual(code, 0)

    def test_merged_card_gets_first_only_and_stays_7(self):
        three = "tab_stop_rich_image_card_0-tab_stop_rich_image_card_1-tab_stop_rich_image_card_2"
        res, code, again, g, _ = self.run_fetch(self.att(3), [self.C, three])
        self.assertEqual(g.saved, [1])
        self.assertEqual((code, again["code"]), (7, 7))
        self.assertIn("合成一張卡片", res["error"])
        self.assertNotIn("gemcue fetch", res["error"])

    def test_mismatch_stops_without_touching(self):
        with self.assertRaises(DeskError):
            self.run_fetch(self.att(2), [self.C])

    def test_open_menu_before_start_is_left_alone(self):
        with self.assertRaises(DeskError):
            self.run_fetch(self.att(1), [self.C] * 2, popup=True)

    def test_error_still_tidies(self):
        d = Path(tempfile.mkdtemp())
        try:
            fg = self.FakeGrab(self, [self.C] * 2, d, fail=DeskError("x"))
            st = {"id": "abc123", "cwd": str(d), "started": 0, "pending": False, "reply": "好了",
                  "media_before": {"images": 1, "files": 0, "audio": 0}, "attachments": self.att(1)}
            (d / "jobs").mkdir()
            (d / "jobs" / "abc123.json").write_text(json.dumps(st))
            with mock.patch.object(core, "STATE", d), mock.patch.object(core, "UI", return_value=self.FakeUI()), mock.patch.object(core, "_go"), \
                    mock.patch.object(self.F.time, "sleep"), mock.patch("gemcue.ax.screen_locked", return_value=False):
                with self.assertRaises(DeskError):
                    self.F.fetch("abc123", d / "out", queue=0, grab=fg, idle=lambda: 99)
            self.assertEqual(fg.tidied, 1)
            self.assertTrue(fg.restored)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_user_busy_waits_then_gives_up_with_6(self):
        with self.assertRaises(Busy):
            self.run_fetch(self.att(1), [self.C] * 2, idle=0.5)

    def test_pending_or_uncounted_refused(self):
        with self.assertRaises(UsageError):
            self.run_fetch(self.att(1), [self.C] * 2, pending=True)
        with self.assertRaises(UsageError):
            self.run_fetch(self.att(None), [self.C] * 2)

    def test_nothing_to_fetch_is_0(self):
        res, code, _, g, _ = self.run_fetch(self.att(0), [self.C])
        self.assertEqual((code, g.saved, res["saved"]), (0, [], []))

    def test_settled_ignores_non_images_and_old_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); (d / "Downloads").mkdir()
            (d / "a.jpeg").write_bytes(b"not an image")
            with mock.patch.object(self.F.time, "sleep"):
                self.assertIsNone(self.F.settled("a", time.time(), d, timeout=0.05))
            (d / "Downloads" / "b.jpeg").write_bytes(JPEG)
            os.utime(d / "Downloads" / "b.jpeg", (0, 0))
            self.assertIsNone(self.F.settled("b", time.time(), d / "Downloads", timeout=0.3))
            (d / "Downloads" / "c.jpeg.jpg").write_bytes(JPEG)
            self.assertIsNone(self.F.settled("c", time.time(), d, timeout=0.3))
            self.assertEqual(self.F.settled("c", time.time(), d / "Downloads", timeout=3), d / "Downloads" / "c.jpeg.jpg")

    def test_move_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for n in ("x", "y"):
                (d / n).write_bytes(JPEG)
            a = self.F.move(d / "x", d / "out", "image-1")
            b = self.F.move(d / "y", d / "out", "image-1")
            self.assertEqual((a.name, b.name), ("image-1.jpeg", "image-1-2.jpeg"))

    def test_menu_whitelist_constants(self):
        self.assertEqual(self.F.DOWNLOAD, ("下載", "Download"))
        src = inspect.getsource(self.F.Grab.download)
        self.assertNotIn("顯示選單", inspect.getsource(self.F))
        self.assertIn("in DOWNLOAD", src)
        self.assertNotIn("AXShowMenu", inspect.getsource(self.F))


class FetchScreen(unittest.TestCase):
    from gemcue import fetch as F
    C = "tab_stop_rich_image_card_0"
    J = b"\xff\xd8\xff\xe0"

    def setUp(self):
        from gemcue import fetch
        p = mock.patch.object(fetch, "require_running", return_value=1)
        p.start()
        self.addCleanup(p.stop)

    class UI:
        def __init__(self, front=False):
            self.app, self.front = None, front

        def active(self):
            return self.front

        def ident(self, e):
            return e.get("id")

        def label(self, e):
            return e.get("l", "")

        def role(self, e):
            return e.get("r")

        def attr(self, e, n):
            return e.get(n)

        def title(self):
            return "t"

        def find(self, root, pred, limit=0, skip=None):
            r = [x for x in root.get("kids", []) if pred(x)]
            return r[:limit] if limit else r

        def set(self, e, n, v):
            e[n] = v

        def press(self, e, w, quick=False):
            e["do"]()

        def fresh(self):
            pass

        def wait(self, fn, t, what, every=0):
            for _ in range(5):
                r = fn()
                if r:
                    return r
            raise DeskError("等不到：" + what)

    def sim(self, ids, home, stay=0, panel0=False, menuerr=False, boom=None, late=0, stuck=False, vanish=0, extra=()):
        F, J = self.F, self.J

        class Sim(F.Grab):
            def __init__(s, ui):
                s.ui, s.ids0, s.home, s.ed, s.mn, s.pn, s.stay, s.menuerr, s.log = ui, ids, home, None, False, None, stay, menuerr, []
                s.bar0, s.ids, s.mine, s.opening, s.later, s.vanish = None, None, False, False, None, vanish
                s.A = mock.Mock()
                s.A.AXUIElementCopyActionNames.side_effect = lambda e, _: (0, ["AXPress", "AXCancel"] if e.get("t") == "zoom" else ["Name:編輯圖片"])
                if panel0:
                    s.mk("使用者自己的檔案.pdf", b"USER")

            def __call__(s, ui):
                s.ui = ui
                return s

            def mk(s, name, data):
                f = {"id": "saveAsNameTextField", "AXValue": name}

                def ok():
                    (s.home / f["AXValue"]).write_bytes(data)
                    s.log.append(("按儲存", f["AXValue"], data[-6:]))
                    if boom == "ok":
                        raise SystemExit(143)
                    s.pn = None

                def no():
                    s.log.append("按取消")
                    s.pn = None
                s.pn = {"id": "save-panel", "kids": [{"id": F.WHERE_POPUP, "r": "AXPopUpButton", "AXValue": F.shown_name(s.home)}, f,
                                                     {"id": "OKButton", "do": ok}, {"r": "AXButton", "l": "取消", "do": no}]}

            def popups(s):
                return [{}] if s.mn else []

            def direct(s, card):
                return None

            def cards(s):
                return [{"id": i, "n": k} for k, i in enumerate(s.ids0)]

            def frame(s, e):
                return (0, 0, 9, 9)

            def scroll(s, v):
                pass

            def restore(s):
                pass

            def near(s, pred, depth=9):
                if s.ed is None:
                    return None
                return next((e for e in ({"id": F.MORE, "r": "AXButton", "t": "more"}, {"l": "每一版寫的字都不同", "r": "AXButton", "t": "zoom"}) if pred(e)), None)

            def menu(s):
                if s.menuerr and s.ed is not None and s.mn is False and s.log:
                    raise DeskError("menu 查詢失敗")
                return ({"t": "menu"}, [{"l": "下載", "t": "dl"}, *({"l": x} for x in extra)]) if s.mn else (None, [])

            def panel(s):
                if s.later:
                    s.later[0] -= 1
                    if s.later[0] <= 0:
                        s.mk(*s.later[1:])
                        s.later = None
                return s.pn

            def edit(s, card):
                return F.Grab.edit(s, card)

            def act(s, e, n):
                if "編輯圖片" in n:
                    if s.ed is None:
                        s.ed = e["n"]
                elif e.get("t") == "more":
                    s.mn = True
                    if boom == "more":
                        raise SystemExit(143)
                elif e.get("t") == "dl":
                    s.mn = False
                    if s.vanish:
                        s.vanish -= 1
                        s.log.append("選單被點掉")
                        return -25202
                    if s.pn is None:
                        if late:
                            s.later = [late, "image.jpeg", J + b"0" * 50 + b"IMG%03d" % s.ed]
                        else:
                            s.mk("image.jpeg", J + b"0" * 50 + b"IMG%03d" % s.ed)
                    if boom == "dl":
                        raise SystemExit(143)
                elif e.get("t") == "menu":
                    if not stuck:
                        s.mn = False
                elif e.get("t") == "zoom":
                    if s.stay:
                        s.stay -= 1
                    else:
                        s.ed = None
        return Sim(None)

    def run_(self, ids, before, new, idle=lambda: 99, front=False, att=None, realgo=False, dest=None, hook=None, later=None, queue=0, **kw):
        F, core_ = self.F, core
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        home = d / "home"
        home.mkdir()
        (d / "jobs").mkdir()
        st = {"id": "abc123", "cwd": str(d), "started": 0, "pending": False, "reply": "好了", "folder": None, "chat": "c",
              "media_before": {"images": before, "files": 0, "audio": 0}, "attachments": None if att is False else att or {"images": new, "files": 0, "audio": 0, "fetched": {}}}
        jf = d / "jobs/abc123.json"
        jf.write_text(json.dumps(st))
        if later:
            (d / "jobs/def456.json").write_text(json.dumps({"id": "def456", "cwd": str(d), "started": 5, "pending": False, "chat": "c", **later}))
        g = self.sim(ids, home, **kw)
        ui = self.UI(front)
        ps = [mock.patch.object(core_, "STATE", d), mock.patch.object(core_, "UI", return_value=ui), mock.patch.object(F.Path, "home", return_value=home),
              mock.patch.object(F.time, "sleep"), mock.patch("gemcue.ax.screen_locked", return_value=False)]
        if realgo:
            ps += [mock.patch.object(core_, "_row", return_value={"l": "t"}), mock.patch.object(core_, "_rows", return_value=[]), mock.patch.object(core_, "same_chat", return_value=True),
                   mock.patch.object(core_, "_here", return_value=True)]
        else:
            ps += [mock.patch.object(core_, "_go")]
        with contextlib.ExitStack() as x:
            for p in ps:
                x.enter_context(p)
            try:
                r, c = F.fetch("abc123", dest or d / "out", queue=queue, grab=g, idle=(lambda: hook(jf) or 99) if hook else idle)
                self.res = r
                out = (c, [Path(p).read_bytes()[-6:] if Path(p).exists() else None for p in r["saved"]])
            except BaseException as e:
                out = e
        return out, g, json.loads(jf.read_text()), home

    def test_uncounted_images_are_counted_when_fetching(self):
        with mock.patch.object(core, "_media_after", return_value={"images": 1, "files": 0, "audio": 0}):
            out, _, st, _ = self.run_([self.C], 0, 1, att=False)
        self.assertEqual((out[0], len(out[1]), st["attachments"]["fetched"]), (0, 1, {"images": 1}))
        self.assertTrue(st["recounted"])
        with mock.patch.object(core, "_media_after", return_value=None):
            out, *_ = self.run_([self.C], 0, 1, att=False)
        self.assertEqual((out[1], self.res["attachments"]), ([], None))

    def test_direct_download_opens_no_editor_and_no_menu(self):
        make = self.sim

        def sim(*a, **k):
            g = make(*a, **k)
            g.direct = lambda card: "Name:下載圖像"
            g.edit = g.download = mock.Mock(side_effect=AssertionError("不該打開編輯畫面或選單"))
            g.act = lambda e, n: (g.log.append(n), g.mk("Gemini_Generated.jpeg", self.J + b"IMG000"))
            return g
        with mock.patch.object(self, "sim", sim):
            out, g, _, _ = self.run_([self.C], 0, 1)
        self.assertEqual(out, (0, [b"IMG000"]))
        self.assertEqual([x for x in g.log if isinstance(x, str)], ["Name:下載圖像"])
        self.assertIsNone(self.res.get("note"))

    def test_direct_action_is_found_by_geminis_own_text(self):
        g = object.__new__(self.F.Grab)
        g.A = mock.Mock()
        with mock.patch.object(self.F, "names", lambda *k: {"下載圖像", "Download image"} if k == ("RICH_IMAGE_DOWNLOAD_IMAGE_TOOLTIP",) else set()):
            for acts, want in ((["AXPress", "Name:分享圖像\nTarget:0x0", "Name:下載圖像\nTarget:0x0"], "Name:下載圖像\nTarget:0x0"),
                               (["AXPress", "Name:編輯圖片\nTarget:0x0"], None), (["Name:下載圖像並分享\nTarget:0x0"], None), (None, None)):
                g.A.AXUIElementCopyActionNames.return_value = (0, acts)
                self.assertEqual(g.direct("card"), want)

    def test_recount_waits_for_the_chat_to_redraw(self):
        make = self.sim
        for blank, noted in ((2, False), (99, True)):
            def sim(*a, **k):
                g, left = make(*a, **k), [blank]
                ids = g.idents
                def idents():
                    if left[0] and any(x[0] == "按儲存" for x in g.log):
                        left[0] -= 1
                        return []
                    return ids()
                g.idents = idents
                return g
            with mock.patch.object(self, "sim", sim):
                out, *_ = self.run_([self.C], 0, 1)
            self.assertEqual((out[0], "張數不一樣" in (self.res.get("note") or "")), (0, noted))

    def test_normal_two(self):
        out, g, _, home = self.run_([self.C] * 3, 1, 2)
        self.assertEqual(out, (0, [b"IMG001", b"IMG002"]))
        self.assertEqual(list(home.iterdir()), [])

    def test_delete_in_menu_stops(self):
        for word in ("刪除圖片", "Delete image", "移到垃圾桶"):
            out, g, _, home = self.run_([self.C] * 3, 1, 2, extra=("分享", word))
            self.assertIsInstance(out, DeskError)
            self.assertIn(word, str(out))
            self.assertEqual((g.log, list(home.iterdir()), g.mn, g.ed), ([], [], False, None))
        out, _, st, _ = self.run_([self.C] * 2, 1, 1, extra=("分享", "新功能"))
        self.assertEqual((out, st["menu_seen"]["items"]), ((0, [b"IMG001"]), ["下載", "分享", "新功能"]))

    def test_missing_old_image_with_later_job_stops(self):
        out, g, _, _ = self.run_([self.C] * 3, 2, 1, later={"media_before": {"images": 3}, "attachments": {"images": 1}})
        self.assertIsInstance(out, DeskError)
        self.assertEqual(g.log, [])

    def test_later_job_unknown_count_stops(self):
        out, g, _, _ = self.run_([self.C] * 4, 2, 1, later={"pending": True, "media_before": {"images": 3}})
        self.assertIsInstance(out, DeskError)
        self.assertEqual(g.log, [])

    def test_editor_left_open_stops(self):
        out, g, _, _ = self.run_([self.C] * 3, 1, 2, stay=1)
        saved = [x for x in g.log if x[0] == "按儲存"]
        self.assertTrue(isinstance(out, DeskError) or len({x[2] for x in saved}) == len(saved))
        self.assertLessEqual(len(saved), 1)

    def test_users_own_save_panel_untouched(self):
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, panel0=True)
        self.assertIsInstance(out, DeskError)
        self.assertEqual(g.log, [])

    def test_gemini_in_front_untouched(self):
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, front=True, realgo=True)
        self.assertIsInstance(out, Busy)
        self.assertEqual(g.log, [])

    def test_user_back_after_check_no_save(self):
        n = [0]

        def back():
            n[0] += 1
            return 99 if n[0] <= 2 else 0
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, idle=back)
        self.assertFalse([x for x in g.log if x[0] == "按儲存"])
        self.assertIsNone(g.ed)

    def test_menu_clicked_away_retries_soon(self):
        clock = [0.0]
        with mock.patch.object(self.F, "PANEL_WAIT", 1000), mock.patch.object(self.F.time, "monotonic", lambda: clock.__setitem__(0, clock[0] + 0.5) or clock[0]):
            out, g, _, home = self.run_([self.C] * 2, 1, 1, vanish=1)
        self.assertEqual(out, (0, [b"IMG001"]))
        self.assertIn("選單被點掉", g.log)
        self.assertLess(clock[0], 200)
        self.assertEqual(list(home.iterdir()), [])

    def test_stopped_reports_left(self):
        seq = itertools.chain([99], itertools.repeat(0))
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, idle=lambda: next(seq), queue=0.3)
        self.assertEqual(out[1], [])
        self.assertEqual(self.res["left"], 1)
        self.assertTrue(self.res["stopped"])
        self.assertFalse([x for x in g.log if x[0] == "按儲存"])

    def test_typing_pause_is_enough(self):
        seq = iter([99, 99, 0.2, 0.4, 0.1] + [5] * 50)
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, idle=lambda: next(seq), queue=60)
        self.assertEqual(out, (0, [b"IMG001"]))

    def test_deleted_file_fetched_again(self):
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, att={"images": 1, "files": 0, "audio": 0, "fetched": {"images": 1},
                                                         "saved": {"0": {"path": "/nonexistent/image-1.jpeg"}}})
        self.assertEqual(out, (0, [b"IMG001"]))

    def test_continued_while_waiting_keeps_record(self):
        def follow(jf):
            x = json.loads(jf.read_text())
            if not x["pending"]:
                x.update(pending=True, first="追問的內容")
                x.pop("reply", None)
                x.pop("attachments", None)
                x["media_before"] = {"images": 2}
                jf.write_text(json.dumps(x))
        out, g, rec, _ = self.run_([self.C] * 2, 1, 1, hook=follow)
        self.assertIsInstance(out, DeskError)
        self.assertEqual((rec["pending"], rec.get("first")), (True, "追問的內容"))
        self.assertEqual(g.log, [])

    def test_dest_not_writable_touches_nothing(self):
        ro = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ro, True)
        (ro / "f").write_text("x")
        out, g, rec, _ = self.run_([self.C] * 2, 1, 1, dest=ro / "f" / "out")
        self.assertIsInstance(out, UsageError)
        self.assertEqual(g.log, [])
        self.assertNotIn("saved", rec["attachments"])

    def test_tidy_error_still_closes_editor(self):
        out, g, _, _ = self.run_([self.C] * 2, 1, 1, menuerr=True)
        self.assertIsNone(g.ed)

    def test_save_finds_the_button_again_and_presses_again(self):
        F, home = self.F, Path("/h")
        for works_at, fine in ((1, True), (2, True), (3, True), (9, False)):
            clk, pressed, stale = [0.0], [], []
            g = F.Grab.__new__(F.Grab)
            g.ui, g.say = self.UI(False), lambda m: None
            g.direct, g.straight = lambda card: "下載", lambda card, action: kids(lambda: stale.append(1))
            kids = lambda do: {"kids": [{"id": F.WHERE_POPUP, "AXValue": F.shown_name(home / "Downloads")}, {"id": "saveAsNameTextField", "AXValue": "a.png"}, {"id": "OKButton", "do": do}]}
            g.panel = lambda: None if len(pressed) >= works_at else kids(lambda: pressed.append(1))
            with mock.patch.object(F.time, "monotonic", lambda: clk[0]), mock.patch.object(F.time, "sleep", lambda s: clk.__setitem__(0, clk[0] + s)):
                try:
                    out = g.save({}, "gemcue-x", home=home)
                except DeskError as e:
                    out = e
            self.assertEqual((out == (home / "Downloads", "gemcue-x"), len(pressed), stale), (fine, min(works_at, 3), []))

    def test_saved_slowly_is_not_a_name_conflict(self):
        F, home = self.F, Path("/h")
        for asks_after, fine, word in ((2, True, "取代"), (1, False, "取代"), (1, False, "置き換え"), (1, False, "Ersetzen"), (1, False, "替换")):
            clk, pressed = [0.0], []
            g = F.Grab.__new__(F.Grab)
            g.ui, g.say = self.UI(False), lambda m: None
            g.direct, g.straight = lambda card: "下載", lambda card, action: g.panel()
            def panel():
                kids = [{"id": F.WHERE_POPUP, "AXValue": F.shown_name(home / "Downloads")}, {"id": "saveAsNameTextField", "AXValue": "a.png"}, {"id": "OKButton", "do": lambda: pressed.append(1)}]
                return {"kids": kids + [{"r": "AXButton", "l": word, "do": lambda: self.fail("不能按取代")}] * (len(pressed) >= asks_after)}
            g.panel, g.mine = panel, True
            with mock.patch.object(F.time, "monotonic", lambda: clk[0]), mock.patch.object(F.time, "sleep", lambda s: clk.__setitem__(0, clk[0] + s)):
                try:
                    out = g.save({}, "gemcue-x", home=home)
                except DeskError as e:
                    out = e
            self.assertEqual((out == (home / "Downloads", "gemcue-x"), len(pressed), g.mine), (fine, asks_after, True))
            self.assertTrue(fine or "同名" in str(out), word)

    def test_panel_words_cover_every_language(self):
        for key, words in (("Replace", ("取代", "Replace", "置き換え", "Remplacer")), ("Cancel", ("取消", "Cancel", "キャンセル", "Abbrechen"))):
            self.assertLessEqual(set(words), self.F.panel_words(key))
        self.assertFalse(self.F.panel_words("Replace") & self.F.panel_words("Cancel"))
        with mock.patch.object(self.F, "PANEL_TEXT", Path("/nope")):
            self.assertEqual(self.F.panel_words.__wrapped__("Replace"), self.F.WORDS["Replace"])

    def test_panel_closed_by_the_user_before_saving(self):
        F, home = self.F, Path("/h")
        g = F.Grab.__new__(F.Grab)
        g.ui, g.say, open_ = self.UI(False), lambda m: None, [1]
        g.panel = lambda: {"kids": [{"id": F.WHERE_POPUP, "AXValue": F.shown_name(home / "Downloads")}, {"id": "saveAsNameTextField", "AXValue": "a.png"}, {"id": "OKButton", "do": lambda: self.fail("視窗已經關了")}]} if open_ else None
        g.direct, g.straight = lambda card: "下載", lambda card, action: g.panel()
        with mock.patch.object(F.time, "sleep"), mock.patch.object(F, "readable", side_effect=lambda *a: not open_.clear()):
            g.save({}, "gemcue-x", home=home)
        self.assertTrue(g.early)
        self.assertIn("還沒按「儲存」", str(F.missing(g.early, home, "x")))
        self.assertIn("找不到", str(F.missing(False, home, "x")))

    def test_panel_closing_during_the_press_is_not_an_error(self):
        F, home, left = self.F, Path("/h"), [1]
        g = F.Grab.__new__(F.Grab)
        g.ui, g.say = self.UI(False), lambda m: None
        def gone():
            left.clear()
            raise DeskError("AXError -25202")
        g.panel = lambda: {"kids": [{"id": F.WHERE_POPUP, "AXValue": F.shown_name(home / "Downloads")}, {"id": "saveAsNameTextField", "AXValue": "a.png"}, {"id": "OKButton", "do": gone}]} if left else None
        g.direct, g.straight = lambda card: "下載", lambda card, action: g.panel()
        with mock.patch.object(F.time, "sleep"):
            self.assertEqual(g.save({}, "gemcue-x", home=home), (home / "Downloads", "gemcue-x"))

    def test_folder_permission_is_waited_for(self):
        F, said, answer = self.F, [], threading.Event()
        self.addCleanup(answer.set)
        class Asked:
            def __init__(s, *a): pass
            def iterdir(s):
                answer.wait(10)
                return iter([1])
        t = time.monotonic()
        with mock.patch.object(F, "Path", Asked):
            self.assertIsNone(F.readable("/x", "文件", said.append, 0.2))
            self.assertLess(time.monotonic() - t, 2)
            self.assertIn("允許", said[0])
            threading.Timer(0.05, answer.set).start()
            self.assertTrue(F.readable("/x", "文件", said.append, 5))
        self.assertEqual(len(said), 1)
        with mock.patch.object(F.Path, "iterdir", side_effect=PermissionError):
            self.assertIs(F.readable("/x", "文件", said.append, 5), False)
        self.assertTrue(F.readable("/沒有這個資料夾", "文件", said.append, 5))

    def test_nothing_is_saved_without_folder_permission(self):
        F = self.F
        with mock.patch.object(F, "readable", return_value=False), mock.patch.object(F, "host_app", return_value="/Applications/Some Agent.app"):
            out, g, _, home = self.run_([self.C], 0, 1)
        self.assertIsInstance(out, DeskError)
        for word in ("檔案與檔案夾", "Some Agent", F.shown_name(home)):
            self.assertIn(word, str(out))
        self.assertEqual((g.log, g.pn, list(home.iterdir())), (["按取消"], None, []))
        with mock.patch.object(F, "readable", return_value=None):
            out, g, _, home = self.run_([self.C], 0, 1)
        self.assertEqual((out, self.res["left"], g.log, g.pn, list(home.iterdir())), ((7, []), 1, ["按取消"], None, []))
        self.assertIn("允許", self.res["stopped"])

    def test_stop_signal_while_macos_asks(self):
        reads = []
        def asked(*a):
            reads.append(1)
            raise SystemExit(143)
        with mock.patch.object(self.F, "readable", asked):
            out, g, _, home = self.run_([self.C], 0, 1)
        self.assertIsInstance(out, SystemExit)
        self.assertEqual((len(reads), g.log, g.pn, g.ed, list(home.iterdir())), (1, ["按取消"], None, None, []))

    def test_save_folder_is_known_in_every_language(self):
        F, home = self.F, Path("/h")
        english = lambda p: Path(p).name
        with mock.patch.object(F, "shown_name", english):
            to = F.folders(home)
            for d, names in (("Documents", "文件 文稿 書類 문서 Documents Dokumente"), ("Downloads", "下載項目 下载 ダウンロード 다운로드 Downloads Téléchargements"), ("Desktop", "桌面 デスクトップ 데스크탑 Desktop Schreibtisch")):
                for name in names.split():
                    self.assertEqual(to.get(name), home / d, name)
            self.assertEqual(to["h"], home)
            self.assertNotIn("圖片", to)
        with mock.patch.object(F, "folder_names", return_value={}):
            self.assertEqual(len(F.folders(home)), 4)

    def test_panel_is_cancelled_in_any_language(self):
        gone = []
        g = self.F.Grab.__new__(self.F.Grab)
        g.ui, g.mine, g.opening = self.UI(False), True, False
        g.menu, g.editing = lambda: (None, []), lambda: None
        g.panel = lambda: None if gone else {"kids": [{"id": "OKButton", "r": "AXButton", "l": "Sichern", "do": lambda: self.fail("不能按儲存")}, {"id": "CancelButton", "r": "AXButton", "l": "Abbrechen", "do": lambda: gone.append(1)}]}
        with mock.patch.object(self.F.time, "sleep"):
            g.tidy()
        self.assertEqual((gone, g.mine), ([1], False))

    def test_save_panel_elsewhere_cancels(self):
        F = self.F
        orig = F.folders
        with mock.patch.object(F, "folders", lambda home=None: {k + "x": v for k, v in orig(home).items()}):
            out, g, _, home = self.run_([self.C] * 2, 1, 1)
        self.assertIsInstance(out, DeskError)
        self.assertIn("按取消", g.log)
        self.assertEqual(list(home.iterdir()), [])

    def test_sigterm_runs_cleanup(self):
        import subprocess
        import signal
        import sys
        with tempfile.TemporaryDirectory() as d:
            mark = Path(d) / "tidy"
            code = ("import sys,time\nfrom gemcue import cli\ncli.exit_on_signals()\ntry:\n    print('ready',flush=True)\n    time.sleep(30)\n"
                    f"finally:\n    open({str(mark)!r},'w').write('ok')\n")
            p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env={**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent / "src")})
            p.stdout.readline()
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(10), 128 + signal.SIGTERM)
            p.stdout.close()
            self.assertEqual(mark.read_text(), "ok")

    def test_signal_on_download_closes_panel(self):
        out, g, _, home = self.run_([self.C] * 2, 1, 1, boom="dl")
        self.assertIsInstance(out, SystemExit)
        self.assertIsNone(g.pn)
        self.assertIn("按取消", g.log)

    def test_late_panel_after_signal_is_closed(self):
        out, g, _, home = self.run_([self.C] * 2, 1, 1, boom="dl", late=4)
        self.assertIsInstance(out, SystemExit)
        self.assertIsNone(g.later)
        self.assertIsNone(g.pn)
        self.assertIsNone(g.ed)

    def test_near_skips_sidebar_outline(self):
        seen = []
        rows = [{"r": "AXRow", "id": f"row{i}", "kids": []} for i in range(300)]
        outline = {"r": "AXOutline", "kids": rows}
        more = {"r": "AXButton", "id": self.F.MORE, "kids": []}
        win = {"kids": [{"r": "AXGroup", "kids": [outline, {"r": "AXGroup", "kids": [more]}]}]}

        class U:
            def main(_):
                return win

            def attr(_, e, k):
                if k == "AXChildren":
                    seen.append(e)
                    return e.get("kids")

            def role(_, e):
                return e.get("r")

            def ident(_, e):
                return e.get("id")
        g = self.F.Grab.__new__(self.F.Grab)
        g.ui = U()
        self.assertIs(g.near(lambda e: g.ui.ident(e) == self.F.MORE), more)
        self.assertIsNone(g.near(lambda e: g.ui.ident(e) == "row5"))
        self.assertFalse(any(e in rows for e in seen))

    def test_slow_panel_in_retry_gap_is_ours(self):
        clock = itertools.count(0, 0.3)
        n = int(self.F.PANEL_WAIT / 0.3) + 5
        with mock.patch.object(self.F.time, "monotonic", side_effect=lambda: next(clock)):
            out, g, _, home = self.run_([self.C] * 2, 1, 1, late=n)
        self.assertEqual(out, (0, [b"IMG001"]))
        self.assertNotIn("按取消", g.log)

    def test_signal_before_slow_panel_still_closed(self):
        clock = itertools.count(0, 0.3)
        with mock.patch.object(self.F.time, "monotonic", side_effect=lambda: next(clock)):
            out, g, _, home = self.run_([self.C] * 2, 1, 1, boom="dl", late=30)
        self.assertIsInstance(out, SystemExit)
        self.assertIsNone(g.later)
        self.assertIsNone(g.pn)
        self.assertIn("按取消", g.log)
        self.assertEqual(list(home.iterdir()), [])

    def test_signal_after_save_moves_file(self):
        out, g, st, home = self.run_([self.C] * 2, 1, 1, boom="ok")
        self.assertIsInstance(out, SystemExit)
        self.assertEqual(list(home.iterdir()), [])
        saved = st["attachments"]["saved"]
        self.assertEqual(list(saved), ["0"])
        self.assertTrue(Path(saved["0"]["path"]).is_file())
        self.assertEqual(Path(saved["0"]["path"]).read_bytes()[-6:], b"IMG001")
        self.assertEqual(st["attachments"]["fetched"], {"images": 1})
        self.assertIsNone(g.saving)

    def test_stuck_menu_with_other_error_still_warns(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out, g, _, _ = self.run_([self.C] * 2, 1, 1, boom="more", stuck=True)
        self.assertIsInstance(out, SystemExit)
        self.assertIn("Esc", err.getvalue())

    def test_second_sigterm_does_not_cut_cleanup(self):
        import subprocess
        import signal
        import sys
        with tempfile.TemporaryDirectory() as d:
            mark = Path(d) / "tidy"
            code = ("import sys,time\nfrom gemcue import cli\ncli.exit_on_signals()\ntry:\n    print('ready',flush=True)\n    time.sleep(30)\n"
                    f"finally:\n    print('tidy',flush=True)\n    time.sleep(1)\n    open({str(mark)!r},'w').write('ok')\n")
            p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env={**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent / "src")})
            p.stdout.readline()
            p.send_signal(signal.SIGTERM)
            p.stdout.readline()
            p.send_signal(signal.SIGTERM)
            p.send_signal(signal.SIGINT)
            self.assertEqual(p.wait(10), 128 + signal.SIGTERM)
            p.stdout.close()
            self.assertEqual(mark.read_text(), "ok")

    def test_total_uses_newest_numbers_in_same_chat(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "jobs").mkdir()
            a = {"id": "aaa111", "cwd": "/", "started": 0, "pending": False, "chat": "c", "media_before": {"images": 2}, "attachments": {"images": 1}}
            b = {"id": "bbb222", "cwd": "/", "started": 5, "pending": False, "chat": "c", "media_before": {"images": 1}, "attachments": {"images": 1}}
            for j in (a, b):
                (d / "jobs" / f"{j['id']}.json").write_text(json.dumps(j))
            with mock.patch.object(core, "STATE", d):
                self.assertEqual(self.F.expected_total(a), 3)
                b["pending"] = True
                (d / "jobs/bbb222.json").write_text(json.dumps(b))
                self.assertIsNone(self.F.expected_total(a))
