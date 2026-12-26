import argparse
import json
import os
import sys
from importlib.resources import files as pkg
from pathlib import Path

from . import __version__, files
from .errors import DeskError, NotReady, UsageError, T, sep

EPILOG = T("""範例：
  gemcue -p "審這份文案，指出不自然的句子" --file 文案.md --for quick
  git diff | gemcue -p "找出這份改動的問題" --file -
  gemcue -p "這張圖的文字有沒有錯字" --file 海報.png
  gemcue -p "做資安掃描，結果存成 security.md" --folder ./專案 --for code
  gemcue -p "照需求.md 取 10 個 App 名稱，存成 names.md" --folder ./命名
  gemcue -p "把登入頁的錯字改掉" --folder ./專案 --for edit    改好直接寫回
  gemcue -c -p "第二個，底色改深藍"    接續上一件；同時跑好幾件時加 --job 件號
  gemcue --folder ./專案 --dry-run    只列出會送出哪些檔案，不送
  gemcue init          安裝後做一次。使用者不在時加 --when-idle，閒置時自己完成
  gemcue wait --job 件號    等待途中被中斷，接回來繼續等
  gemcue read 件號      再拿一次已經收回的回覆，不碰 Gemini
  gemcue fetch 件號     把回覆裡的生圖存成檔案（結束碼 7 時用）
  gemcue jobs          列出每一件的件號與狀態
  gemcue models        這個帳號可以選的模型
  gemcue config        各種工作預設用的模型與思考程度
  gemcue clean         清掉已經收回結果的複本；加 --job 件號 放棄某一件
  gemcue status        有沒有在跑、有沒有暫停
  gemcue pause         暫停送件；gemcue resume 恢復，由使用者自己決定
  gemcue release       把這個專案專用的對話讓給別的專案；--list 看各分給誰
  gemcue doctor        檢查安裝與權限，不動畫面
  gemcue agents-md --write    把使用說明寫進專案的 AGENTS.md，讓 Codex、Copilot、Cursor 等 agent 會用（Gemini CLI 加 --target gemini）
  gemcue mcp           以 MCP 伺服器執行；--print-config 印出各家的設定片段

結束碼：0 完成　1 介面出錯（結果有 "sent": true 代表已送出，用 wait 接回，不要重送）　2 用法錯誤
  3 沒準備好（Gemini 沒開、缺權限、還沒 init）　4 Gemini 在等確認，先問使用者，再用 wait --answer 回答
  5 模型不能用　6 排隊太久或螢幕鎖定，這件沒送出　7 做完了，但生圖或檔案留在對話裡，用 fetch 存
  124 逾時，用 wait 接回　128 以上 被中斷，用 wait 接回
完整規則：gemcue guide""", """examples:
  gemcue -p "Review this copy and point out awkward sentences" --file copy.md --for quick
  git diff | gemcue -p "Find problems in this change" --file -
  gemcue -p "Any typos in the text of this image?" --file poster.png
  gemcue -p "Run a security scan and save the result as security.md" --folder ./project --for code
  gemcue -p "Suggest 10 app names from brief.md; save them as names.md" --folder ./naming
  gemcue -p "Fix the typos on the login page" --folder ./project --for edit    writes the fix back
  gemcue -c -p "The second one, with a dark blue background"    continue the last job; add --job ID when several run at once
  gemcue --folder ./project --dry-run    only list which files would be sent
  gemcue init          run once after installing; add --when-idle to finish while the user is away
  gemcue wait --job ID    pick up a job whose wait was interrupted
  gemcue read ID       print a collected reply again without touching Gemini
  gemcue fetch ID      save the reply's generated images as files (after exit code 7)
  gemcue jobs          list every job with its ID and status
  gemcue models        models this account can choose
  gemcue config        default model and thinking level for each job type
  gemcue clean         remove collected copies; --job ID gives up one job
  gemcue status        whether anything is running or paused
  gemcue pause         stop new jobs; gemcue resume allows them again (the user decides)
  gemcue release       give this project's reserved chats to other projects; --list shows who has which
  gemcue doctor        check installation and permissions without touching the screen
  gemcue agents-md --write    add usage notes to the project's AGENTS.md for Codex, Copilot, Cursor and other agents (Gemini CLI: --target gemini)
  gemcue mcp           run as an MCP server; --print-config prints setup snippets for each client

exit codes: 0 done   1 interface error (with "sent": true it was sent; use wait, do not send again)   2 usage error
  3 not ready (Gemini not running, permission missing, init not run)   4 Gemini is asking; ask the user, then wait --answer
  5 model unavailable   6 queued too long or screen locked; not sent   7 done, but images or files stayed in the chat; save with fetch
  124 timed out; pick up with wait   128+ interrupted; pick up with wait
Full rules: gemcue guide""")

SCHEMA = 1


def dump(obj, **kw):
    return json.dumps({"schema": SCHEMA, **obj}, ensure_ascii=False, **kw)


def head():
    return T("""把工作送給 Gemini 桌面版，等它做完，把結果拿回來。用的是使用者自己的 Gemini 帳號，不用 API 金鑰。

最常用：
  gemcue -p "審這份文案" --file 文案.md --json
  gemcue -p "做資安掃描，結果存成 security.md" --folder ./專案 --json
  gemcue -c -p "接著改第二點" --json
完整用法：gemcue guide（給 agent 的規則、結束碼怎麼處理）""", """Send work to Gemini Desktop, wait for it to finish, and bring the results back. Uses the user's own Gemini account; no API key.

most used:
  gemcue -p "Review this copy" --file copy.md --json
  gemcue -p "Run a security scan; save it as security.md" --folder ./project --json
  gemcue -c -p "Now change the second point" --json
Full usage: gemcue guide (rules for agents and what to do with each exit code)""")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(f"{self.prog}: {message}")


def staged(p):
    from . import core
    p = Path(p).resolve()
    return files.staged(p) or any(p.is_relative_to(Path(s["stage"]).resolve()) for s in core.slots().values())


def common(ap):
    ap.add_argument("--timeout", type=int, help=T("送出後最多等幾秒。預設任務 3600、對話 900", "Seconds to wait after sending. Default 3600 for tasks, 900 for chat"))
    ap.add_argument("--lock-wait", type=int, default=12 * 3600, help=T("螢幕鎖定時最多等幾秒解鎖，不算進 --queue；沒指定 --timeout 時，送出後鎖屏的時間也不算進等待。0 代表不等，鎖屏就回 6。預設 43200（12 小時），要放背景跑", "Seconds to wait for the screen to unlock, not counted in --queue; without --timeout, locked time after sending is not counted either. 0 means do not wait and exit 6 when locked. Default 43200 (12 hours); run it in the background"))
    ap.add_argument("--queue", type=int, default=900, help=T("使用者正在用 Gemini，或固定對話都在忙時，最多排隊幾秒。預設 900", "Seconds to wait in line while the user is using Gemini or all reserved chats are busy. Default 900"))
    ap.add_argument("--output-format", choices=("text", "json"), default="text")
    ap.add_argument("--json", dest="output_format", action="store_const", const="json", help=T("輸出 JSON，等同 --output-format json", "Output JSON, same as --output-format json"))
    ap.add_argument("-o", "--output", type=Path, help=T("把回覆另存成檔案", "Also save the reply to this file"))
    ap.add_argument("-q", "--quiet", action="store_true", help=T("不顯示進度", "Do not show progress"))


def edits(ap):
    ap.add_argument("--apply", action=argparse.BooleanOptionalAction,
                    help=T("Gemini 改了原有的檔案時寫回原資料夾。--for edit 預設寫回，其他預設不寫回。這期間被別人改過的檔案不會蓋掉", "Write Gemini's changes to existing files back to your folder. On by default for --for edit, off otherwise. Files changed by someone else in the meantime are never overwritten"))


def build():
    ap = Parser(prog="gemcue", epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=head())
    ap.add_argument("-p", "--prompt", help=T("要 Gemini 做的事", "What Gemini should do"))
    ap.add_argument("--prompt-file", type=Path, help=T("從檔案讀提示詞", "Read the prompt from a file"))
    ap.add_argument("--folder", type=Path, help=T("附上資料夾（用任務模式）。沒給時是任務還是對話，照 --mode、專案的 .gemcue.toml、全機預設；都沒有就拒收",
                                                       "Attach a folder (uses Task mode). Without it, --mode, the project's .gemcue.toml or the machine default decides Task or Chat; if none does, the job is refused"))
    ap.add_argument("--file", type=Path, action="append", default=[], help=T("可重複。文字檔貼進訊息；圖片、影音、PDF 用任務模式送。- 代表從管線讀", "Repeatable. Text files are pasted into the message; images, audio, video and PDF go through Task mode. - reads from a pipe"))
    ap.add_argument("--model", help=T("模型名稱的一部分，例如 neon。可以選的用 models 查", "Part of a model name, such as neon. See the choices with models"))
    ap.add_argument("--mode", choices=("task", "chat"), help=T("任務模式（task）或對話模式（chat）。純文字也能用任務模式。沒給就照專案的 .gemcue.toml、--for、全機預設；都沒有就拒收",
                                                         "Task or chat mode. Plain text can use Task mode too. Without it, the project's .gemcue.toml, --for and the machine default decide; if none does, the job is refused"))
    ap.add_argument("--effort", help=T("思考程度：low、medium、high（只有對話模式有）", "Thinking level: low, medium or high (chat mode only)"))
    ap.add_argument("--for", dest="kind", choices=("quick", "long", "code", "edit", "media"),
                    help=T("工作類型，沒給 --model／--effort 時照它挑：quick 短文案錯字取名、long 長文件翻譯規格、"
                         "code 審程式碼資安加密、edit 改程式改檔案（直接寫回）、media 圖片影音設計生圖。偏好用 config 設", "Job type, used to pick a model and level when --model/--effort are not given: quick for short copy, typos and naming; long for long documents, translation and specs; code for code review, security and crypto; edit for changing code or files (written back); media for images, audio, video, design and image generation. Set preferences with config"))
    ap.add_argument("-c", "--continue", dest="resume", action="store_true", help=T("接續上一件的對話", "Continue the previous job's conversation"))
    ap.add_argument("--job", help=T("件號，搭配 -c 指定要接續哪一件。沒給就用同一個工作目錄送出的上一件", "Job ID to continue with -c. Without it, the last job sent from this directory is used"))
    edits(ap)
    ap.add_argument("--dry-run", action="store_true", help=T("只列出會送出與留下的檔案，不碰 Gemini", "Only list which files would be sent or held back; does not touch Gemini"))
    ap.add_argument("--exclude", action="append", default=[], help=T("不要送出的檔名樣式，可重複，例如 '*.mov'", "File name pattern not to send, repeatable, such as '*.mov'"))
    ap.add_argument("--include-secrets", action="store_true", help=T("連 .env、金鑰檔也送出。預設不送", "Also send .env and key files. Off by default"))
    common(ap)
    ap.add_argument("--version", action="version", version=__version__)
    return ap


def build_prompt(a):
    if a.prompt and a.prompt_file:
        raise UsageError(T("--prompt 與 --prompt-file 擇一", "Use either --prompt or --prompt-file, not both"))
    prompt = a.prompt_file.expanduser().read_text() if a.prompt_file else (a.prompt or "")
    if a.folder and a.file:
        raise UsageError(T("--file 與 --folder 擇一；已經有 --folder 就把檔案放進資料夾", "Use either --file or --folder; with --folder, put the files in the folder"))
    parts, attached = [prompt.strip()] if prompt.strip() else [], []
    for f in a.file:
        if str(f) == "-":
            parts.append(sys.stdin.read())
            continue
        p = f.expanduser().resolve()
        if staged(p):
            raise UsageError(T(f"{f.name} 在中轉資料夾裡，送件前會被清掉。請先複製到別的地方", f"{f.name} is inside a staging folder, which is cleared before sending. Copy it somewhere else first"))
        if files.secret(p.name) and not a.include_secrets:
            raise UsageError(T(f"{f.name} 看起來像金鑰，沒有送出。確定要送才加 --include-secrets", f"{f.name} looks like a secret and was not sent. Add --include-secrets only if you are sure"))
        try:
            parts.append(f"=== {f.name} ===\n{p.read_text()}")
        except UnicodeDecodeError:
            attached.append(p)
        except OSError as e:
            raise UsageError(T(f"讀不到 {f}：{e.strerror}", f"Cannot read {f}: {e.strerror}"))
    if attached and not prompt.strip():
        raise UsageError(T("附了檔案，但沒有說要做什麼，請給 -p", "Files are attached but no instructions were given; add -p"))
    if not any(p.strip() for p in parts):
        raise UsageError(T("沒有要送的內容，請給 -p", "Nothing to send; add -p"))
    return "\n\n".join(parts), attached


def dry_run(a):
    if not a.folder:
        raise UsageError(T("--dry-run 要搭配 --folder", "--dry-run needs --folder"))
    src = folder_of(a)
    send, held = files.scan(src, a.exclude, a.include_secrets)
    size = sum((src / f).stat().st_size for f in send)
    if a.output_format == "json":
        print(dump({"status": "dry_run", "folder": str(src), "bytes": size, "send": send, "held_back": held}, indent=2))
        return 0
    print(T(f"會送出 {len(send)} 個檔案，共 {size / 1e6:.1f} MB：", f"Would send {len(send)} files, {size / 1e6:.1f} MB in total:"))
    print("\n".join(f"  {f}" for f in send))
    if held:
        print(T("看起來像金鑰，不會送出：\n", "Look like secrets, will not be sent:\n") + "\n".join(f"  {f}" for f in held))
    return 0


def folder_of(a):
    if not a.folder:
        return None
    f = a.folder.expanduser().resolve()
    if not f.is_dir():
        raise UsageError(T(f"不是資料夾：{f}", f"Not a folder: {f}"))
    home = Path.home().resolve()
    if home.is_relative_to(f) or staged(f):
        raise UsageError(T(f"不能送這個資料夾：{f}。請指定專案或素材的資料夾", f"Cannot send this folder: {f}. Point to a project or material folder"))
    return f


def show(res, fmt):
    if fmt == "json":
        print(dump(res, indent=2))
        return
    if res.get("reply"):
        print(res["reply"])
    for key, name in (("created", T("新檔", "New files")), ("modified", T("已更新", "Updated")), ("not_applied", T(f"Gemini 改了但沒有寫回（要套用：gemcue wait --job {res.get('job')} --apply）", f"Changed by Gemini but not written back (to apply: gemcue wait --job {res.get('job')} --apply)")),
                      ("conflicts", T("這期間被改過，沒有蓋掉", "Changed by someone else meanwhile, not overwritten"))):
        if res.get(key):
            print(f"\n{name}{T('：', ':')}")
            for f in res[key]:
                print(f"  {Path(res['folder']) / f}")
    if res.get("blocked"):
        print(T("\n隱藏檔或 agent 指令檔沒有放回，檔案在：", "\nHidden files and agent instruction files were not copied back. They are in:"))
        for f in res["blocked"]:
            print(f"  {Path(res['stage']) / f}")


def cmd_models(argv):
    ap = Parser(prog="gemcue models", description=T("列出這個帳號現在看得到的模型（不會去按任何一個）", "List the models this account can see now (clicks none of them)"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--lock", metavar=T("名稱", "NAME"), help=T("標成不能用，之後不會去按", "Mark as unavailable so it is never clicked"))
    ap.add_argument("--unlock", metavar=T("名稱", "NAME"), help=T("標成可以用。使用者在 Gemini 裡自己選過、確定能用之後才標", "Mark as available. Only after the user picked it in Gemini and it worked"))
    a = ap.parse_args(argv)
    from . import core
    if a.lock or a.unlock:
        core.set_usable(a.lock or a.unlock, not a.lock)
        locked = sorted(m for m, ok in core.usable().items() if not ok)
        print(dump({"status": "ok", "unavailable": locked}) if a.json else
              T("不能用的模型：", "Unavailable models: ") + (sep().join(locked) or T("無", "none")))
        return 0
    data = core.list_models(lambda m: print(m, file=sys.stderr))
    if a.json:
        print(dump(data if isinstance(data, dict) else {"status": "ok", "models": data}, indent=2))
        return 0
    for d in data:
        print({"chat": T("對話模式", "Chat mode"), "task": T("任務模式", "Task mode")}[d["mode"]])
        if not d["available"]:
            print(f"  {d['reason']}")
            continue
        for m in d["models"]:
            print(f"  {m['name']}" + (T("（目前）", " (current)") if m["selected"] else "") + 
                  {True: "", False: T("（這個帳號不能用）", " (not available on this account)"), None: T("（還不確定能不能用）", " (not yet known)")}[m["usable"]])
        if not d["models"]:
            print(T("  沒有選單，這個帳號不能自訂模型", "  No menu; this account cannot choose a model"))
        if d["efforts"]:
            print(T("  思考程度：", "  Thinking levels: ") + sep().join(d["efforts"]))
        if d.get("strongest"):
            print(T(f"  確定能用的裡面，最快：{d['fastest']}，最強：{d['strongest']}", f"  Among models known to work, fastest: {d['fastest']}, strongest: {d['strongest']}"))
    return 0


def cmd_config(argv):
    ap = Parser(prog="gemcue config", description=T("設定各種工作預設用的模型與思考程度。沒設的照內建預設", "Set the default model and thinking level for each job type. Unset types use the built-in defaults"))
    ap.add_argument("kind", nargs="?", choices=("default", "quick", "long", "code", "edit", "media"),
                    help=T("工作類型；default 是沒給 --for 時的全機預設。沒給就列出目前的設定", "Job type; default is the machine-wide default when --for is not given. Without it, the current settings are listed"))
    ap.add_argument("--mode", choices=("task", "chat"), help=T("只能設在 default：沒指定時用任務還是對話模式", "Only for default: whether jobs use Task or Chat mode when not given"))
    ap.add_argument("--model", help=T("模型名稱的一部分，或 fastest、strongest", "Part of a model name, or fastest / strongest"))
    ap.add_argument("--effort", choices=("low", "medium", "high"), help=T("思考程度（只有對話模式有）", "Thinking level (chat mode only)"))
    ap.add_argument("--confirm", choices=("auto", "ask"), help=T("Gemini 要執行指令時的確認框：auto 由工具按（預設），ask 停下來交給 agent", "Confirmation prompts when Gemini wants to run a command: auto lets the tool click them (default), ask stops and hands them to the agent"))
    ap.add_argument("--unset", action="store_true", help=T("清掉這個類型的設定，回到內建預設", "Clear this type's setting and go back to the built-in default"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    if a.kind and not (a.model or a.effort or a.mode or a.unset):
        raise UsageError(T("要設定就給 --model、--effort 或 --mode；要清掉就給 --unset", "Give --model, --effort or --mode to set, or --unset to clear"))
    if a.confirm:
        core.set_confirm(a.confirm)
    c = core.set_config(a.kind, a.model, a.effort, a.unset, a.mode) if a.kind else core.config()
    rows = {k: {"model": c.get(k, {}).get("model") or dm, "effort": c.get(k, {}).get("effort") or de,
                "custom": k in c} for k, (dm, de) in core.KINDS.items()}
    d = c.get("default", {})
    proj, where = core.project_config()
    confirm = c.get("confirm", "auto")
    if a.json:
        rows["confirm"] = confirm
        rows["default"] = d
        rows["project"] = {**proj, "file": str(where)} if where else None
        print(dump({"status": "ok", **rows}, indent=2))
        return 0
    if where:
        print(T(f"專案    {where}：", f"project {where}: ") + (sep().join(f"{k} {v}" for k, v in proj.items()) or T("沒有設定", "empty")))
    print(T("default ", "default ") + (sep().join(f"{k} {v}" for k, v in d.items()) if d else T("沒有設定：沒給 --for、--mode、--model 的件會被拒收", "not set: jobs without --for, --mode or --model are refused")))
    for k, r in rows.items():
        print(T(f"{k:6}  模型 {r['model']}，思考程度 {r['effort'] or '不適用'}", f"{k:6}  model {r['model']}, thinking level {r['effort'] or 'n/a'}") + (T("（使用者設定）", " (user setting)") if r["custom"] else T("（內建預設）", " (built-in default)")))
    print(T("確認框  ", "prompts  ") + {"auto": T("由工具按，按過的記在結果的 approved", "clicked by the tool, recorded in approved"), "ask": T("停下來交給 agent", "stop and hand to the agent")}[confirm])
    return 0


def cmd_doctor(argv):
    from . import ax, core
    ap = Parser(prog="gemcue doctor", description=T("檢查安裝與權限，不開 Gemini、不動畫面", "Check installation and permissions without opening Gemini or touching the screen"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--request-access", action="store_true", help=T("只向系統登記要輔助使用權限（清單裡才會出現 gemcue）就結束，回報目前有沒有權限", "Only register the Accessibility permission request with macOS (so gemcue shows up in the list), report whether access is on, and exit"))
    ap.add_argument("--guide", action="store_true", help=T("搭配 --request-access：打開「輔助使用」那一頁、浮出提示小卡，等到權限開啟或小卡被關掉才結束", "With --request-access: open the Accessibility page, show the helper card and wait until access is on or the card is closed"))
    a = ap.parse_args(argv)
    if a.guide and not a.request_access:
        raise UsageError(T("--guide 要搭配 --request-access", "--guide needs --request-access"))
    if a.request_access:
        return request_access(a.json, a.guide)
    checks, app = [], ax.app_path()
    version = ax.version(app)
    checks.append(("app", bool(app), T(f"Gemini 桌面版 {version}（{app}）", f"Gemini Desktop {version} ({app})") if app else T("找不到 Gemini 桌面版，請先安裝並登入", "Gemini Desktop not found. Install it and sign in first")))
    tested = bool(version) and ".".join(version.split(".")[:2]) in ax.TESTED
    if version and not tested:
        checks.append(("tested", None, T(f"提醒：Gemini {version} 不在支援範圍（{'、'.join(ax.TESTED)}）。送件失敗時，請更新 gemcue 或回報", f"Note: Gemini {version} is outside the supported versions ({', '.join(ax.TESTED)}). If jobs fail, update gemcue or report it")))
    if app:
        on = ax.running()
        checks.append(("running", on, T("Gemini 開著", "Gemini is running") if on else T("Gemini 沒有開著，請使用者先打開它", "Gemini is not running. Ask the user to open it")))
    t = ax.trusted()
    checks.append(("accessibility", t, T(f"{ax.settings_page()}（{ax.host_app()}）", f"{ax.settings_page()} ({ax.host_app()})") if t else
                   T(f"還沒授權：系統設定 > 隱私權與安全性 > {ax.settings_page()}，把「{ax.host_app()}」加進去打勾", f"Not allowed yet: in System Settings > Privacy & Security > {ax.settings_page()}, add and enable \"{ax.host_app()}\"")))
    if ax.screen_locked():
        checks.append(("unlocked", None, T("螢幕鎖定中：現在送件會排隊，解鎖後才送出", "The screen is locked: jobs will queue and be sent after unlocking")))
    have = core.slots()
    busy = sum(map(core._busy, have.values()))
    off = sum(bool(s.get("retired")) for s in have.values())
    spare = sum(not s.get("retired") and not s.get("owner") for s in have.values())
    note = (T(f"固定對話：{len(have)} 個，{busy} 個在忙，{spare} 個還沒分出去，{off} 個已停用", f"Reserved chats: {len(have)}, {busy} busy, {spare} unassigned, {off} no longer used") if have else
            T("還沒有固定對話。純文字可以直接用；要送資料夾、圖片或影音，先執行 gemcue init --when-idle（閒置時自己完成），或請使用者在電腦前執行 gemcue init", "No reserved chats yet. Plain text works now. To send folders, images or media, first run gemcue init --when-idle (finishes on its own while the computer is idle), or ask the user to run gemcue init at the computer"))
    ok = all(bool(c[1]) for c in checks if c[1] is not None)
    if a.json:
        print(dump({"status": "ok" if ok else "error", "code": 0 if ok else 3, "gemini_version": version, "gemini_tested": tested,
                          "checks": [{"name": n, "ok": bool(v), "detail": str(d)} for n, v, d in checks if v is not None],
                          "screen_locked": ax.screen_locked(),
                          "slots": len(have), "slots_busy": busy, "slots_spare": spare, "slots_retired": off}, indent=2))
    else:
        for _, v, d in checks:
            print(d if v is None else T(f"{'通過' if v else '失敗'}　{d}", f"{'ok  ' if v else 'FAIL'}  {d}"))
        print(note)
    return 0 if ok else 3


GUIDE_WAIT = 30 * 60


def request_access(as_json, guide=False):
    from . import ax
    if guide:
        if not ax.trusted():
            ask_permission(lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True), GUIDE_WAIT, until_closed=True)
        on = ax.trusted()
    else:
        on = ax.trusted() or ax.ask_trust()
    code = 0 if on else NotReady.code
    if as_json:
        print(dump({"status": "ok" if on else "error", "code": code, "accessibility": on, "app": ax.host_app()}))
    else:
        print(T("權限已開啟", "Access is on") if on else
              T(f"權限還沒開：系統設定 > 隱私權與安全性 > {ax.settings_page()}，打開「{ax.host_app()}」", f"Access is off: enable \"{ax.host_app()}\" in System Settings > Privacy & Security > {ax.settings_page()}"))
    return code


def cmd_init(argv):
    import time
    from . import ax, core
    ap = Parser(prog="gemcue init", description=T("安裝後做一次：打開輔助使用權限，再點一下 Gemini 的視窗，其他由工具完成。"
                                 "使用者不在時加 --when-idle，電腦閒置時由工具自己完成。之後任何專案都能直接送", "Run once after installing: grant Accessibility permission, then click the Gemini window; the tool does the rest. When the user is away, add --when-idle and the tool finishes on its own while the computer is idle. After that, any project can send jobs directly"))
    ap.add_argument("--slots", type=int, default=core.SLOTS, help=T(f"固定對話的數量，也就是資料夾、圖片類的工作最多同時幾件。預設 {core.SLOTS}", f"Number of reserved chats, which is how many folder or image jobs can run at once. Default {core.SLOTS}"))
    ap.add_argument("--renew", action="store_true", help=T("全部換成新的對話", "Replace all of them with new chats"))
    ap.add_argument("--timeout", type=int, help=T("最多等幾秒：等使用者切到 Gemini 預設 300；--when-idle 等閒置預設 12 小時", "Seconds to wait: for the user to switch to Gemini, default 300; with --when-idle, for an idle moment, default 12 hours"))
    ap.add_argument("--when-idle", nargs="?", const=5, type=int, metavar=T("分鐘", "MINUTES"),
                    help=T("使用者不在也能做：等電腦閒置這麼多分鐘（預設 5），由工具把 Gemini 叫到前面建好對話，"
                         "做完把原本的 App 還回前面；使用者一碰電腦就停", "Works while the user is away: once the computer has been idle this many minutes (default 5), the tool brings Gemini to the front, creates the chats, then puts the previous app back in front. It stops as soon as the user touches the computer"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.when_idle is not None and a.when_idle < 1:
        raise UsageError(T("--when-idle 至少 1 分鐘", "--when-idle must be at least 1 minute"))
    if not 1 <= a.slots <= 10:
        raise UsageError(T("--slots 要在 1 到 10 之間", "--slots must be between 1 and 10"))
    log = lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True)
    ax.require_app()
    ax.require_running()
    if not ax.trusted():
        ask_permission(log, a.timeout or 300)
    idle = a.when_idle * 60 if a.when_idle else None
    have = core.init(a.slots, log, a.timeout or (12 * 3600 if idle else 300), a.renew, idle)
    if not core.config().get("default"):
        log(T("還沒設平常用的模式與模型，沒寫的件會被退回。可以先設：", "No usual mode and model set yet, and jobs that leave them out are rejected. You can set them now: ")
            + "gemcue config default --mode chat --model strongest --effort medium")
    print(dump({"status": "ok", "slots": len(have)}) if a.json else T(f"可以用了，固定對話 {len(have)} 個", f"Ready. {len(have)} reserved chats"))
    return 0


def ask_permission(log, timeout, until_closed=False):
    import subprocess
    import time
    from . import ax, card
    from .mcp import gemcue_cmd
    host = ax.host_app()
    ax.ask_trust()
    env = dict(os.environ)
    if not card.settings_apps():
        env["GEMCUE_OPENED_SETTINGS"] = "1"
    card.open_settings()
    log(T(f"請在「系統設定 > 隱私權與安全性 > {ax.settings_page()}」打開「{host}」，打開後會自動繼續", f"Enable \"{host}\" in System Settings > Privacy & Security > {ax.settings_page()}; setup continues automatically once it is on"))
    shown = None
    if host.endswith(".app"):
        shown = subprocess.Popen([*gemcue_cmd(), "_card", host], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t0 = time.time()
        while not ax.trusted() and time.time() - t0 < timeout and not (until_closed and shown and shown.poll() is not None):
            time.sleep(1)
        if until_closed and shown and ax.trusted():
            try:
                shown.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
    finally:
        if shown and shown.poll() is None and not ax.trusted():
            shown.terminate()


def cmd_jobs(argv):
    ap = Parser(prog="gemcue jobs", description=T("列出每一件的件號與狀態，新的在前", "List every job with its ID and status, newest first"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    core.expire()
    have = core.jobs()
    if a.json:
        print(dump({"status": "ok", "jobs": [{k: j.get(k) for k in ("id", "pending", "orphaned", "started", "folder", "cwd", "slot", "asking")} for j in have]}, indent=2))
    else:
        print("\n".join(map(core.describe, have)) or T("沒有任何一件", "No jobs"))
    return 0


def cmd_clean(argv):
    ap = Parser(prog="gemcue clean", description=T("清掉從目前資料夾送出、已經收回結果的複本與紀錄，之後不能再接續。還在等的件與別的資料夾送的件不動", "Remove the copies and records of collected jobs sent from this directory; they can no longer be continued. Jobs still waiting and jobs from other directories are kept"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--job", help=T("只清這一件；還沒收回的話就是放棄它", "Only this job; if it is not collected yet, this gives it up"))
    g.add_argument("--all", action="store_true", help=T("所有資料夾送的件都清，連還沒收回的也清掉", "Jobs from every directory, including ones not yet collected"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    n = core.clean(a.job, a.all)
    print(dump({"status": "ok", "cleaned": n}) if a.json else T(f"清掉 {n} 件", f"Removed {n} job" + ("" if n == 1 else "s")))
    return 0


def cmd_pause(argv, on=True):
    ap = Parser(prog="gemcue pause" if on else "gemcue resume", description=T("暫停送件：之後所有 agent 都送不出新的件，已經送出的照常收回", "Pause: no agent can send new jobs; jobs already sent are still collected") if on else
                T("恢復送件。只給使用者自己執行", "Allow sending again. For the user to run, not agents"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from .status import pause
    pause(on)
    print(dump({"status": "ok", "paused": on}) if a.json else T("已暫停，要恢復就執行 gemcue resume", "Paused. Run gemcue resume to allow sending again") if on else T("已恢復，可以送件了", "Resumed; jobs can be sent"))
    return 0


def cmd_status(argv):
    ap = Parser(prog="gemcue status", description=T("現在有沒有在跑、有沒有暫停。只讀，不碰 Gemini", "Whether anything is running and whether gemcue is paused; read-only, does not touch Gemini"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from .status import status
    s = status()
    if a.json:
        print(dump(s))
        return 0
    print({"paused": T("已暫停送件", "Paused"), "attention": T("需要處理", "Needs attention"), "working": T("工作中", "Working"), "idle": T("閒置", "Idle")}[s["state"]])
    if not s["ready"]:
        print(T("還沒設定：請先執行 gemcue init", "Not set up yet: run gemcue init first"))
    if not s["accessibility"]:
        print(T("權限還沒開", "Access is off"))
    if not s["gemini_running"]:
        print(T("Gemini 沒有開著", "Gemini is not running"))
    print(T(f"進行中 {len(s['running'])} 件，排隊 {len(s['queued'])} 件", f"{len(s['running'])} running, {len(s['queued'])} queued"))
    if s["not_sent"]:
        print(T(f"最近一件沒送出（{s['not_sent']['project']}）：{s['not_sent']['error']}", f"Last job not sent ({s['not_sent']['project']}): {s['not_sent']['error']}"))
    return 0


def cmd_release(argv):
    ap = Parser(prog="gemcue release", description=T("把這個專案專用的固定對話讓給別的專案。之後再從這裡送資料夾，會分到另一個。資料夾已經刪掉的專案會自動讓出，不用執行",
                                                     "Give this project's reserved chats back so other projects can use them. Sending a folder from here again gets another one. Projects whose folder was deleted are released automatically"))
    ap.add_argument("--project", type=Path, default=Path("."), help=T("哪個專案的資料夾，預設是目前這個", "Which project folder; default is the current one"))
    ap.add_argument("--list", action="store_true", help=T("只列出每個固定對話現在分給誰", "Only list which project each reserved chat belongs to"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    import time
    if a.list:
        rows = [{"chat": n, "project": s.get("owner"), "retired": bool(s.get("retired")), "busy": core._busy(s), "last_used": time.strftime("%Y-%m-%d %H:%M", time.localtime(s["used"])) if s.get("used") else None}
                for n, s in core.slots().items()]
        if a.json:
            print(dump({"status": "ok", "chats": rows}))
        for r in rows if not a.json else ():
            who = T("已停用", "no longer used") if r["retired"] else r["project"] or T("還沒分出去", "unassigned")
            print(f"{r['chat']}  {r['last_used'] or '-':16}  {who}" + (T("（在忙）", " (busy)") if r["busy"] else ""))
        return 0
    out = core.release(a.project)
    print(dump({"status": "ok", "released": out}) if a.json else
          T(f"讓出 {len(out)} 個固定對話：{'、'.join(out)}", f"Released {len(out)}: {', '.join(out)}") if out else T("這個專案沒有專用的固定對話", "This project has no reserved chat"))
    return 0


def cmd_read(argv):
    ap = Parser(prog="gemcue read", description=T("再拿一次已經收回的回覆，不碰 Gemini。輸出被截斷或寫檔失敗時用", "Print a collected reply again without touching Gemini, for when output was cut off or writing a file failed"))
    ap.add_argument("job", nargs="?", help=T("件號。沒給就用目前資料夾送出的上一件", "Job ID. Without it, the last job sent from this directory"))
    ap.add_argument("--job", dest="job_opt", help=argparse.SUPPRESS)
    ap.add_argument("--output-format", choices=("text", "json"), default="text")
    ap.add_argument("--json", dest="output_format", action="store_const", const="json")
    ap.add_argument("-o", "--output", type=Path, help=T("把回覆另存成檔案", "Also save the reply to this file"))
    a = ap.parse_args(argv)
    from . import core
    res = core.read(a.job or a.job_opt)
    code = res.pop("code", 0)
    save_output(a, res)
    show(res, a.output_format)
    if code and res.get("error") and a.output_format != "json":
        print(f"[gemcue] {res['error']}", file=sys.stderr)
    return code


def exit_on_signals():
    import signal

    every = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)

    def bye(sig, frame):
        for x in every:
            signal.signal(x, signal.SIG_IGN)
        raise SystemExit(128 + sig)
    for x in every:
        signal.signal(x, bye)


def cmd_fetch(argv):
    ap = Parser(prog="gemcue fetch", description=T("把一件回覆裡的生圖存成檔案，不會重送。等使用者打字停 1 秒才動手，每張圖鍵盤會被借走約 0.4 秒；存好的不重存", "Save a job's generated images as files; never sends again. Waits for a 1-second pause in typing; each image takes the keyboard for about 0.4 seconds. Skips images already saved"))
    ap.add_argument("job", nargs="?", help=T("件號。沒給就用目前資料夾送出的上一件", "Job ID. Without it, the last job sent from this directory"))
    ap.add_argument("--job", dest="job_opt", help=argparse.SUPPRESS)
    ap.add_argument("--dir", type=Path, help=T("存到哪個資料夾。預設是這件的資料夾（純文字件是送出時的工作目錄）底下的 gemcue-件號", "Where to save. Default: gemcue-<job ID> inside the job's folder (for text-only jobs, the directory it was sent from)"))
    ap.add_argument("--queue", type=float, default=600, help=T("最多等使用者閒置幾秒，預設 600", "How many seconds to wait for the user to be idle; default 600"))
    ap.add_argument("--budget", type=float, help=T("這次最多花幾秒；到了就不開下一張，結果寫還剩幾張（left）", "At most this many seconds this run; after that no further image is opened and left says how many remain"))
    ap.add_argument("--output-format", choices=("text", "json"), default="text")
    ap.add_argument("--json", dest="output_format", action="store_const", const="json")
    ap.add_argument("-q", "--quiet", action="store_true")
    a = ap.parse_args(argv)
    exit_on_signals()
    from . import fetch
    log = (lambda m: None) if a.quiet else (lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True))
    res, code = fetch.fetch(a.job or a.job_opt, a.dir, a.queue, log, budget=a.budget)
    if a.output_format == "json":
        print(dump(res, indent=2))
    else:
        print("\n".join(res["saved"]) or T("沒有存到任何圖", "No images saved"))
        if code and res.get("error"):
            print(f"[gemcue] {res['error']}", file=sys.stderr)
    return code


def save_output(a, res):
    if not (a.output and res.get("reply")):
        return
    try:
        a.output.expanduser().write_text(res["reply"])
    except OSError as e:
        res["output_error"] = T(f"寫不進 {a.output}：{e}", f"Cannot write {a.output}: {e}")
        print(T(f"[gemcue] {res['output_error']}，回覆照樣印在下面", f"[gemcue] {res['output_error']}. The reply is printed below anyway"), file=sys.stderr)
        a.output = None


def text_of(name):
    from .errors import zh
    base = pkg("gemcue")
    en = base / name.replace(".md", ".en.md")
    return (base / name if zh() or not en.is_file() else en).read_text(encoding="utf-8")


def cmd_guide(argv):
    ap = Parser(prog="gemcue guide", description=T("印出給 agent 的完整說明", "Print the full guide for agents"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    print(dump({"status": "ok", "guide": text_of("guide.md")}) if a.json else text_of("guide.md"))
    return 0


AGENT_DIRS = (".claude/skills", ".agents/skills")


def cmd_skill(argv):
    ap = Parser(prog="gemcue skill", description=T("印出或安裝 SKILL.md", "Print or install SKILL.md"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--install", action="store_true",
                   help=T("裝到 ~/.claude/skills（Claude Code）與 ~/.agents/skills（Codex、GitHub Copilot 等）", "Install to ~/.claude/skills (Claude Code) and ~/.agents/skills (Codex, GitHub Copilot and others)"))
    g.add_argument("--remove", action="store_true", help=T("從上面兩個位置移除", "Remove from both places above"))
    g.add_argument("--to", type=Path, help=T("裝到指定的 skills 資料夾", "Install to this skills folder"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (a.install or a.remove or a.to):
        print(dump({"status": "ok", "skill": text_of("SKILL.md")}) if a.json else text_of("SKILL.md"))
        return 0
    out = print
    done = []
    if a.json:
        out = done.append
    home = Path.home()
    targets = [a.to.expanduser()] if a.to else [home / d for d in AGENT_DIRS]
    for t in targets:
        d = t / "gemcue"
        if a.remove:
            if (d / "SKILL.md").is_file():
                (d / "SKILL.md").unlink()
                if not any(d.iterdir()):
                    d.rmdir()
                out(T(f"已移除 {d}", f"Removed {d}") if not a.json else str(d))
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(text_of("SKILL.md"), encoding="utf-8")
        out(str(d / "SKILL.md"))
    if a.json:
        print(dump({"status": "ok", "removed" if a.remove else "installed": done}))
    return 0


MARK = ("<!-- gemcue:start -->", "<!-- gemcue:end -->")
TARGETS = {"agents": Path("AGENTS.md"), "gemini": Path("GEMINI.md"), "copilot": Path(".github/copilot-instructions.md"), "cursor": Path(".cursor/rules/gemcue.mdc")}


def _block():
    return f"{MARK[0]}\n{text_of('AGENTS.md').strip()}\n{MARK[1]}\n"


def _strip(text, path):
    i, j = text.find(MARK[0]), text.find(MARK[1])
    if i < 0 and j < 0:
        return text, False
    if i < 0 or j < i or text.count(MARK[0]) != 1 or text.count(MARK[1]) != 1:
        raise UsageError(T(f"{path} 裡 gemcue 的起訖標記不成對，沒有動它。請手動整理 {MARK[0]} 與 {MARK[1]} 再試",
                           f"The gemcue markers in {path} do not pair up; left it alone. Fix {MARK[0]} and {MARK[1]} by hand, then try again"))
    return (text[:i].rstrip("\n") + "\n" + text[j + len(MARK[1]):].lstrip("\n")).strip("\n") + "\n", True


def cmd_agents_md(argv):
    ap = Parser(prog="gemcue agents-md", description=T(
        "印出一段給各家 agent 讀的使用說明（Codex、Copilot、Cursor、opencode 讀 AGENTS.md；Gemini CLI 用 --target gemini）。加 --write 才寫進目前專案，用起訖標記包住，可重跑、可用 --remove 拿掉。"
        "說明的語言跟著這台電腦；多人共用的專案要英文版就加 GEMCUE_LANG=en",
        "Print a short usage note for coding agents (Codex, Copilot, Cursor and opencode read AGENTS.md; for Gemini CLI use --target gemini). Add --write to put it in the current project, wrapped in markers; safe to rerun, and --remove takes it out. "
        "The note follows this computer's language; set GEMCUE_LANG=en for an English note in a shared project"))
    ap.add_argument("--target", choices=tuple(TARGETS), default="agents",
                    help=T("寫到哪個檔：agents（AGENTS.md，預設）、gemini（GEMINI.md，Gemini CLI）、copilot（.github/copilot-instructions.md）、cursor（.cursor/rules/gemcue.mdc）",
                           "Which file: agents (AGENTS.md, default), gemini (GEMINI.md, Gemini CLI), copilot (.github/copilot-instructions.md), cursor (.cursor/rules/gemcue.mdc)"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true", help=T("寫進目前資料夾的那個檔", "Write it into that file in the current folder"))
    g.add_argument("--remove", action="store_true", help=T("從那個檔拿掉 gemcue 這一段", "Take the gemcue section out of that file"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    path = Path.cwd() / TARGETS[a.target]
    block = _block()
    if a.target == "cursor":
        block = "---\ndescription: gemcue, hand work to Gemini on this Mac\nalwaysApply: true\n---\n" + block
    if not (a.write or a.remove):
        print(dump({"status": "ok", "text": block}) if a.json else block, end="" if not a.json else "\n")
        return 0
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    rest, had = _strip(old, path)
    if a.target == "cursor":
        rest = ""
    if a.remove:
        if had or (a.target == "cursor" and path.is_file()):
            if rest.strip():
                path.write_text(rest, encoding="utf-8")
            else:
                path.unlink()
        done = "removed" if had or a.target == "cursor" else "absent"
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((rest.rstrip("\n") + "\n\n" if rest.strip() else "") + block, encoding="utf-8")
        done = "updated" if had else "written"
    if a.json:
        print(dump({"status": "ok", "action": done, "path": str(path)}))
    else:
        print({"removed": T(f"已拿掉 {path} 裡的 gemcue 段落", f"Removed the gemcue section from {path}"),
               "absent": T(f"{path} 裡沒有 gemcue 段落", f"{path} has no gemcue section"),
               "updated": T(f"已更新 {path}", f"Updated {path}"), "written": T(f"已寫進 {path}", f"Wrote {path}")}[done])
    return 0


def execute(a, **kw):
    from . import core
    log = (lambda m: None) if a.quiet else (lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True))
    res, rc = core.run(timeout=a.timeout, queue=a.queue, lock_wait=a.lock_wait, apply=a.apply, job=a.job, log=log, **kw)
    save_output(a, res)
    show(res, a.output_format)
    if rc:
        print(f"[gemcue] {res['error']}", file=sys.stderr)
    return rc


def cmd_wait(argv):
    ap = Parser(prog="gemcue wait", description=T("繼續等一件做完並收回結果，不會重送", "Keep waiting for a job and collect its results; never sends it again"))
    ap.add_argument("--job", help=T("件號。只有一件在等時可以不給", "Job ID. Optional when only one job is waiting"))
    ap.add_argument("--answer", choices=("allow", "deny"), help=T("回答停在畫面上的確認框（結果的 asking）。先問過使用者", "Answer the confirmation prompt Gemini is waiting on (asking in the result). Ask the user first"))
    edits(ap)
    common(ap)
    a = ap.parse_args(argv)
    return execute(a, resume=True, answer=a.answer)


def cmd_card(argv):
    from . import card
    card.main(argv[0])


def cmd_mcp(argv):
    from . import mcp
    return mcp.main(argv)


COMMANDS = {"_card": cmd_card, "mcp": cmd_mcp, "read": cmd_read, "fetch": cmd_fetch, "init": cmd_init, "jobs": cmd_jobs, "clean": cmd_clean, "release": cmd_release, "pause": cmd_pause, "resume": lambda argv: cmd_pause(argv, False), "status": cmd_status, "wait": cmd_wait, "models": cmd_models, "config": cmd_config, "doctor": cmd_doctor, "guide": cmd_guide, "skill": cmd_skill, "agents-md": cmd_agents_md}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv or "json" in argv or "--output-format=json" in argv
    if sys.platform != "darwin":
        msg = T("目前只支援 macOS", "Only macOS is supported for now")
        if as_json:
            print(dump({"status": "error", "code": 3, "error": msg}))
        print(f"[gemcue] {msg}", file=sys.stderr)
        return sys.exit(3)
    try:
        if argv and argv[0] in COMMANDS:
            return sys.exit(COMMANDS[argv[0]](argv[1:]))
        ap = build()
        if not argv and sys.stdin.isatty():
            ap.print_help()
            return sys.exit(2)
        a = ap.parse_args(argv)
        if a.resume and a.folder:
            raise UsageError(T("-c 會沿用上一件的資料夾，不用再給 --folder", "-c reuses the previous job's folder; do not give --folder"))
        if a.job and not a.resume:
            raise UsageError(T("--job 要搭配 -c", "--job needs -c"))
        from . import core
        if a.resume and a.mode:
            raise UsageError(T("-c 沿用那一件的模式，不用給 --mode", "-c keeps that job's mode; do not give --mode"))
        if a.dry_run:
            proj, _ = core.project_config()
            if not a.folder and not a.file and not a.resume and (a.mode or proj.get("mode")) == "task" and proj.get("folder"):
                a.folder = Path(proj["folder"])
            return sys.exit(dry_run(a))
        prompt, attached = build_prompt(a)
        s = None
        if not a.resume:
            s = core.settle(a.kind, a.mode, a.model, a.effort, bool(a.folder), bool(attached))
            if s["folder"] and not a.file:
                a.folder = Path(s["folder"])
        folder = folder_of(a)
        extra = {} if s is None else {"model": s["model"], "effort": s["effort"], "blank": s["mode"] == "task" and not folder and not attached, "source": s["source"]}
        sys.exit(execute(a, prompt=prompt, attachments=attached, folder=folder, **{"model": a.model, "effort": a.effort, **extra},
                         exclude=a.exclude, include_secrets=a.include_secrets, resume=a.resume, kind=a.kind,
                         given=tuple(n for n in ("model", "effort") if getattr(a, n))))
    except OSError as e:
        main_error(UsageError(f"{e.filename or ''}: {e.strerror or e}"), as_json)
    except DeskError as e:
        main_error(e, as_json)


def main_error(e, as_json):
    msg = str(e) + (T(f"。這一件已經送出（件號 {e.job}），用 gemcue wait --job {e.job} 接回，不要重送", f". This job was already sent (ID {e.job}); pick it up with gemcue wait --job {e.job} and do not send it again") if e.sent and e.job else "")
    if as_json:
        print(dump({"status": "error", "code": e.code, "error": msg, **({"job": e.job} if e.job else {}), **({"sent": True} if e.sent and e.job else {}), **({"reason": e.reason} if getattr(e, "reason", None) else {})}))
    print(f"[gemcue] {msg}", file=sys.stderr)
    sys.exit(e.code)


if __name__ == "__main__":
    main()
