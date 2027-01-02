import argparse
import json
import os
import re
import sys
import time
from importlib.resources import files as pkg
from pathlib import Path

from . import __version__, files
from .errors import DeskError, NotReady, UsageError, T, internal, sep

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
  gemcue read 件號      再拿一次已經取回的回覆，不碰 Gemini
  gemcue fetch 件號     把回覆裡的生圖存成檔案（結束碼 7 時用）
  gemcue jobs          列出每一件的件號與狀態
  gemcue models        這個帳號可以選的模型
  gemcue config        各種工作預設用的模型與思考程度
  gemcue clean         清掉已經取回結果的複本；加 --job 件號 放棄某一件
  gemcue status        有沒有在跑、有沒有暫停
  gemcue pause         暫停送件；gemcue resume 恢復，由使用者自己決定
  gemcue release       把這個專案專用的對話讓給別的專案；--list 看各分給誰
  gemcue doctor        檢查安裝與權限，不動畫面
  gemcue agents-md --write    把使用說明寫進專案的 AGENTS.md，讓 Codex、Copilot、Grok Build 等 agent 會用
  gemcue mcp           以 MCP 伺服器執行；--print-config 印出各家的設定片段

結束碼：0 完成　1 介面出錯（結果有 "sent": true 代表已送出，用 wait 接回，不要重送）　2 用法錯誤
  3 沒準備好（Gemini 沒開、缺權限、還沒 init）　4 Gemini 在等確認，先問使用者，再用 wait --answer 回答
  5 模型不能用　6 排隊太久或螢幕鎖定，這件沒送出　7 做完了，但生圖或檔案留在對話裡，用 fetch 存
  8 Gemini 拒答，沒有答案，換模型或任務模式再問　124 逾時，用 wait 接回　128 以上 被中斷，用 wait 接回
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
  gemcue clean         remove collected copies; --job ID discards one job
  gemcue status        whether anything is running or paused
  gemcue pause         stop new jobs; gemcue resume allows them again (the user decides)
  gemcue release       give this project's reserved chats to other projects; --list shows who has which
  gemcue doctor        check installation and permissions without touching the screen
  gemcue agents-md --write    add usage notes to the project's AGENTS.md for Codex, Copilot, Grok Build and other agents
  gemcue mcp           run as an MCP server; --print-config prints setup snippets for each client

exit codes: 0 done   1 interface error (with "sent": true it was sent; use wait, do not send again)   2 usage error
  3 not ready (Gemini not running, permission missing, init not run)   4 Gemini is asking; ask the user, then wait --answer
  5 model unavailable   6 queued too long or screen locked; not sent   7 done, but images or files stayed in the chat; save with fetch
  8 Gemini refused, no answer; try another model or Task mode   124 timed out; pick up with wait   128+ interrupted; pick up with wait
Full rules: gemcue guide""",
           """例：
  gemcue -p "この文章を見直して、不自然な文を指摘して" --file 原稿.md --for quick
  git diff | gemcue -p "この変更の問題点を探して" --file -
  gemcue -p "この画像の文字に誤字はある？" --file ポスター.png
  gemcue -p "セキュリティ検査をして、結果を security.md に保存" --folder ./プロジェクト --for code
  gemcue -p "要件.md をもとにアプリ名を 10 個考えて names.md に保存" --folder ./命名
  gemcue -p "ログイン画面の誤字を直して" --folder ./プロジェクト --for edit    直した内容を書き戻します
  gemcue -c -p "2 番目で、背景を紺色に"    前のジョブの続き。複数を同時に実行しているときは --job ID を付けます
  gemcue --folder ./プロジェクト --dry-run    送るファイルを表示するだけ
  gemcue init          インストール後に一度だけ。ユーザーが離れているときは --when-idle を付けます
  gemcue wait --job ID    待っている途中で中断したジョブを引き継ぐ
  gemcue read ID       受け取り済みの応答をもう一度表示（Gemini には触れません）
  gemcue fetch ID      応答にある生成画像をファイルに保存（終了コード 7 のとき）
  gemcue jobs          各ジョブの ID と状態を一覧表示
  gemcue models        このアカウントで選べるモデル
  gemcue config        作業の種類ごとの既定のモデルと思考レベル
  gemcue clean         受け取り済みの複製を削除。--job ID でそのジョブを破棄
  gemcue status        実行中か、一時停止中か
  gemcue pause         送信を一時停止。gemcue resume で再開（ユーザーが判断します）
  gemcue release       このプロジェクトの専用チャットを他のプロジェクトに譲る。--list で割り当てを表示
  gemcue doctor        インストールと権限を確認（画面には触れません）
  gemcue agents-md --write    使い方をプロジェクトの AGENTS.md に書き、Codex、Copilot、Grok Build などのエージェントが使えるようにする
  gemcue mcp           MCP サーバーとして実行。--print-config で各クライアントの設定例を表示

終了コード：0 完了　1 画面操作のエラー（結果に "sent": true があれば送信済み。wait で受け取ってください。再送はしないでください）　2 使い方の誤り
  3 準備ができていない（Gemini が未起動、権限なし、init 未実行）　4 Gemini が確認待ち。ユーザーに聞いてから wait --answer で回答
  5 モデルが使えない　6 順番待ちが長すぎるか画面がロック中で、未送信　7 完了したが、画像やファイルがチャットに残っている。fetch で保存
  8 Gemini が回答を断った。別のモデルかタスクモードで依頼し直す　124 時間切れ。wait で引き継ぐ　128 以上 中断。wait で引き継ぐ
すべてのルール：gemcue guide""")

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
Full usage: gemcue guide (rules for agents and what to do with each exit code)""",
             """Gemini デスクトップアプリに作業を渡し、終わるまで待って、結果を受け取ります。ユーザー自身の Gemini アカウントを使い、API キーは不要です。

よく使うもの：
  gemcue -p "この文章を見直して" --file 原稿.md --json
  gemcue -p "セキュリティ検査をして、結果を security.md に保存" --folder ./プロジェクト --json
  gemcue -c -p "続けて 2 点目を直して" --json
詳しい使い方：gemcue guide（エージェント向けのルールと終了コードの扱い）""")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(f"{self.prog}: {message}")


def staged(p):
    from . import core
    p = Path(p).resolve()
    return files.staged(p) or any(p.is_relative_to(Path(s["stage"]).resolve()) for s in core.slots().values())


def common(ap):
    ap.add_argument("--timeout", type=int, help=T("送出後最多等幾秒。預設任務 3600、對話 900", "Seconds to wait after sending. Default 3600 for tasks, 900 for chat", "送信後に待つ最大秒数。既定はタスク 3600、チャット 900"))
    ap.add_argument("--lock-wait", type=int, default=12 * 3600, help=T("螢幕鎖定時最多等幾秒解鎖，不算進 --queue；沒指定 --timeout 時，送出後鎖屏的時間也不算進等待。0 代表不等，鎖屏就回 6。預設 43200（12 小時），要放背景跑", "Seconds to wait for the screen to unlock, not counted in --queue; without --timeout, locked time after sending is not counted either. 0 means do not wait and exit 6 when locked. Default 43200 (12 hours); run it in the background",
                                                                       "画面ロックの解除を待つ最大秒数。--queue には含みません。--timeout を指定しない場合、送信後にロックされていた時間も待ち時間に含みません。0 は待たず、ロック中なら 6 を返します。既定 43200（12 時間）。バックグラウンドで実行してください"))
    ap.add_argument("--queue", type=int, default=900, help=T("使用者正在用 Gemini，或固定對話都在忙時，最多排隊幾秒。預設 900", "Seconds to wait in line while the user is using Gemini or all reserved chats are busy. Default 900", "ユーザーが Gemini を使用中、または専用チャットがすべて使用中のときに順番を待つ最大秒数。既定 900"))
    ap.add_argument("--output-format", choices=("text", "json"), default="text")
    ap.add_argument("--json", dest="output_format", action="store_const", const="json", help=T("輸出 JSON，等同 --output-format json", "Output JSON, same as --output-format json", "JSON で出力。--output-format json と同じ"))
    ap.add_argument("-o", "--output", type=Path, help=T("把回覆另存成檔案", "Also save the reply to this file", "応答をファイルにも保存する"))
    ap.add_argument("-q", "--quiet", action="store_true", help=T("不顯示進度", "Do not show progress", "進行状況を表示しない"))


def edits(ap):
    ap.add_argument("--apply", action=argparse.BooleanOptionalAction,
                    help=T("Gemini 改了原有的檔案時寫回原資料夾。--for edit 預設寫回，其他預設不寫回。這期間被別人改過的檔案不會蓋掉", "Write Gemini's changes to existing files back to your folder. On by default for --for edit, off otherwise. Files changed by someone else in the meantime are never overwritten",
                           "Gemini が既存のファイルを変更したとき、元のフォルダに書き戻します。--for edit では既定でオン、それ以外はオフ。その間に他で変更されたファイルは上書きしません"))


def build():
    ap = Parser(prog="gemcue", epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=head())
    ap.add_argument("-p", "--prompt", help=T("要 Gemini 做的事", "What Gemini should do", "Gemini に頼む内容"))
    ap.add_argument("--prompt-file", type=Path, help=T("從檔案讀提示詞", "Read the prompt from a file", "プロンプトをファイルから読む"))
    ap.add_argument("--folder", type=Path, help=T("附上資料夾（用任務模式）。沒給時是任務還是對話，照 --mode、專案的 .gemcue.toml、全機預設；都沒有就拒收",
                                                       "Attach a folder (uses Task mode). Without it, --mode, the project's .gemcue.toml or the machine default decides Task or Chat; if none does, the job is refused",
                                                  "フォルダを添付します（タスクモードを使用）。指定しない場合にタスクかチャットかは、--mode、プロジェクトの .gemcue.toml、このマシンの既定の順に決まり、どれもなければ受け付けません"))
    ap.add_argument("--file", type=Path, action="append", default=[], help=T("可重複。文字檔貼進訊息；圖片、影音、PDF 走任務模式，圖片可加 --mode chat 在對話模式附加。- 代表從管線讀取", "Repeatable. Text files are pasted into the message; images, audio, video and PDF go through Task mode. Add --mode chat to attach images in Chat mode. - reads from a pipe",
                                                                             "繰り返し指定できます。テキストファイルはメッセージに貼り付け、画像・音声・動画・PDF はタスクモードで送ります。画像は --mode chat を付けるとチャットモードで添付します。- はパイプから読み取ります"))
    ap.add_argument("--model", help=T("模型名稱的一部分，例如 neon。可以選的用 models 查", "Part of a model name, such as neon. See the choices with models", "モデル名の一部。例：neon。選べるものは models で確認できます"))
    ap.add_argument("--mode", choices=("task", "chat"), help=T("任務模式（task）或對話模式（chat）。純文字也能用任務模式。沒給就照專案的 .gemcue.toml、--for、全機預設；都沒有就拒收",
                                                         "Task or chat mode. Plain text can use Task mode too. Without it, the project's .gemcue.toml, --for and the machine default decide; if none does, the job is refused",
                                                               "タスクモード（task）またはチャットモード（chat）。テキストだけでもタスクモードを使えます。指定しない場合は、プロジェクトの .gemcue.toml、--for、このマシンの既定に従い、どれもなければ受け付けません"))
    ap.add_argument("--effort", help=T("思考程度：low、medium、high（只有對話模式有）", "Thinking level: low, medium or high (chat mode only)", "思考レベル：low、medium、high（チャットモードのみ）"))
    ap.add_argument("--for", dest="kind", choices=("quick", "long", "code", "edit", "media"),
                    help=T("工作類型，沒給 --model／--effort 時照它挑：quick 短文案錯字取名、long 長文件翻譯規格、"
                         "code 審程式碼資安加密、edit 改程式改檔案（直接寫回）、media 圖片影音設計生圖。偏好用 config 設", "Job type, used to pick a model and level when --model/--effort are not given: quick for short copy, typos and naming; long for long documents, translation and specs; code for code review, security and crypto; edit for changing code or files (written back); media for images, audio, video, design and image generation. Set preferences with config",
                           "作業の種類。--model／--effort を指定しないときの選択に使います。quick は短い文章・誤字・命名、long は長い文書・翻訳・仕様、code はコードレビュー・セキュリティ・暗号、edit はコードやファイルの変更（そのまま書き戻し）、media は画像・音声・動画・デザイン・画像生成。好みは config で設定します"))
    ap.add_argument("-c", "--continue", dest="resume", action="store_true", help=T("接續上一件的對話", "Continue the previous job's conversation", "前のジョブの会話を続ける"))
    ap.add_argument("--job", help=T("件號，搭配 -c 指定要接續哪一件。沒給就用同一個工作目錄送出的上一件", "Job ID to continue with -c. Without it, the last job sent from this directory is used", "-c で続けるジョブの ID。指定しない場合は、同じ作業ディレクトリから最後に送ったジョブ"))
    edits(ap)
    ap.add_argument("--dry-run", action="store_true", help=T("只列出會送出與留下的檔案，不碰 Gemini", "Only list which files would be sent or held back; does not touch Gemini", "送るファイルと送らないファイルを表示するだけで、Gemini には触れません"))
    ap.add_argument("--exclude", action="append", default=[], help=T("不要送出的檔名樣式，可重複，例如 '*.mov'", "File name pattern not to send, repeatable, such as '*.mov'", "送らないファイル名のパターン。繰り返し指定できます。例：'*.mov'"))
    ap.add_argument("--include-secrets", action="store_true", help=T("連 .env、金鑰檔也送出。預設不送", "Also send .env and key files. Off by default", ".env や秘密鍵などの機密ファイルも送ります。既定では送りません"))
    common(ap)
    ap.add_argument("--version", action="version", version=__version__)
    return ap


def build_prompt(a):
    if a.prompt and a.prompt_file:
        raise UsageError(T("--prompt 與 --prompt-file 擇一", "Use either --prompt or --prompt-file, not both", "--prompt と --prompt-file はどちらか一方を指定してください"))
    try:
        prompt = a.prompt_file.expanduser().read_text(encoding="utf-8-sig") if a.prompt_file else (a.prompt or "")
    except UnicodeDecodeError:
        raise UsageError(T(f"無法讀取 {a.prompt_file}，提示詞檔案必須是 UTF-8 編碼的純文字", f"Cannot read {a.prompt_file}: prompt file must be UTF-8 plain text", f"{a.prompt_file} を読み込めません。プロンプトファイルは UTF-8 のプレーンテキストにしてください"))
    except OSError as e:
        raise UsageError(T(f"讀不到 {a.prompt_file}：{e.strerror}", f"Cannot read {a.prompt_file}: {e.strerror}", f"{a.prompt_file} を読めません：{e.strerror}"))
    if a.folder and a.file:
        raise UsageError(T("--file 與 --folder 擇一；已經有 --folder 就把檔案放進資料夾", "Use either --file or --folder; with --folder, put the files in the folder",
                           "--file と --folder はどちらか一方を指定してください。--folder を使う場合は、ファイルをフォルダに入れてください"))
    parts, attached = [prompt.strip()] if prompt.strip() else [], []
    for f in a.file:
        if str(f) == "-":
            parts.append(sys.stdin.read())
            continue
        p = f.expanduser().resolve()
        if staged(p):
            raise UsageError(T(f"{f.name} 在中轉資料夾裡，送件前會被清掉。請先複製到別的地方", f"{f.name} is inside a staging folder, which is cleared before sending. Copy it somewhere else first", f"{f.name} は中継フォルダの中にあり、送信前に消去されます。先に別の場所へコピーしてください"))
        if files.secret(p.name) and not a.include_secrets:
            raise UsageError(T(f"{f.name} 看起來像金鑰，沒有送出。確定要送才加 --include-secrets", f"{f.name} looks like a secret and was not sent. Add --include-secrets only if you are sure",
                               f"{f.name} には機密情報が含まれるとみられるため、送っていません。送ってよい場合だけ --include-secrets を付けてください"))
        try:
            parts.append(f"=== {f.name} ===\n{p.read_text()}")
        except UnicodeDecodeError:
            attached.append(p)
        except OSError as e:
            raise UsageError(T(f"讀不到 {f}：{e.strerror}", f"Cannot read {f}: {e.strerror}", f"{f} を読めません：{e.strerror}"))
    if attached and not prompt.strip():
        raise UsageError(T("附了檔案，但沒有說要做什麼，請給 -p", "Files are attached but no instructions were given; add -p", "ファイルが添付されていますが、何をするかの指示がありません。-p を付けてください"))
    if not any(p.strip() for p in parts):
        raise UsageError(T("沒有要送的內容，請給 -p", "Nothing to send; add -p", "送る内容がありません。-p を付けてください"))
    return "\n\n".join(parts), attached


def dry_run(a):
    if not a.folder:
        raise UsageError(T("--dry-run 要搭配 --folder", "--dry-run needs --folder", "--dry-run は --folder と一緒に使ってください"))
    src = folder_of(a)
    send, held = files.scan(src, a.exclude, a.include_secrets)
    size = sum((src / f).stat().st_size for f in send)
    if a.output_format == "json":
        print(dump({"status": "dry_run", "folder": str(src), "bytes": size, "send": send, "held_back": held}, indent=2))
        return 0
    print(T(f"會送出 {len(send)} 個檔案，共 {size / 1e6:.1f} MB：", f"Would send {len(send)} files, {size / 1e6:.1f} MB in total:", f"{len(send)} 個のファイル（合計 {size / 1e6:.1f} MB）が送信対象です："))
    print("\n".join(f"  {f}" for f in send))
    if held:
        print(T("看起來像金鑰，不會送出：\n", "Look like secrets, will not be sent:\n", "機密情報を含むとみられるため、送りません：\n") + "\n".join(f"  {f}" for f in held))
    return 0


def folder_of(a):
    if not a.folder:
        return None
    f = a.folder.expanduser().resolve()
    if not f.is_dir():
        raise UsageError(T(f"不是資料夾：{f}", f"Not a folder: {f}", f"フォルダではありません：{f}"))
    home = Path.home().resolve()
    if home.is_relative_to(f) or staged(f):
        raise UsageError(T(f"不能送這個資料夾：{f}。請指定專案或素材的資料夾", f"Cannot send this folder: {f}. Point to a project or material folder", f"このフォルダは送れません：{f}。プロジェクトか素材のフォルダを指定してください"))
    return f


def show(res, fmt):
    if fmt == "json":
        print(dump(res, indent=2))
        return
    if res.get("reply"):
        print(res["reply"])
    for key, name in (("created", T("新檔", "New files", "新しいファイル")), ("modified", T("已更新", "Updated", "更新済み")), ("not_applied", T(f"Gemini 改了但沒有寫回（要套用：gemcue wait --job {res.get('job')} --apply）", f"Changed by Gemini but not written back (to apply: gemcue wait --job {res.get('job')} --apply)",
                                                                                                                        f"Gemini が変更しましたが、書き戻していません（反映するには：gemcue wait --job {res.get('job')} --apply）")),
                      ("conflicts", T("這期間被改過，沒有蓋掉", "Changed by someone else meanwhile, not overwritten", "その間に変更されたため、上書きしていません"))):
        if res.get(key):
            print(f"\n{name}{T('：', ':', '：')}")
            for f in res[key]:
                print(f"  {Path(res['folder']) / f}")
    if res.get("blocked"):
        print(T("\n隱藏檔或 agent 指令檔沒有放回，檔案在：", "\nHidden files and agent instruction files were not copied back. They are in:", "\n隠しファイルとエージェント用の指示ファイルは戻していません。保存場所："))
        for f in res["blocked"]:
            print(f"  {Path(res['stage']) / f}")


def cmd_models(argv):
    ap = Parser(prog="gemcue models", description=T("列出這個帳號現在看得到的模型（不會去按任何一個）", "List the models this account can see now (clicks none of them)", "このアカウントで現在表示されるモデルを一覧にする（どれも選択しません）"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--lock", metavar=T("名稱", "NAME", "名前"), help=T("標成不能用，之後不會去按", "Mark as unavailable so it is never clicked", "使えないモデルとして記録し、以後は選択しない"))
    ap.add_argument("--unlock", metavar=T("名稱", "NAME", "名前"), help=T("標成可以用。使用者在 Gemini 裡自己選過、確定能用之後才標", "Mark as available. Only after the user picked it in Gemini and it worked", "使えるモデルとして記録します。ユーザーが Gemini で自分で選び、使えると確認してから指定してください"))
    a = ap.parse_args(argv)
    from . import core
    if a.lock or a.unlock:
        core.set_usable(a.lock or a.unlock, not a.lock)
        locked = sorted({m for f in ("models.json", "chat_models.json") for m, ok in core.usable(f).items() if not ok})
        print(dump({"status": "ok", "unavailable": locked}) if a.json else
              T("不能用的模型：", "Unavailable models: ", "使えないモデル：") + (sep().join(locked) or T("無", "none", "なし")))
        return 0
    data = core.list_models(lambda m: print(m, file=sys.stderr))
    if a.json:
        print(dump(data if isinstance(data, dict) else {"status": "ok", "models": data}, indent=2))
        return 0
    for d in data:
        print({"chat": T("對話模式", "Chat mode", "チャットモード"), "task": T("任務模式", "Task mode", "タスクモード")}[d["mode"]])
        if not d["available"]:
            print(f"  {d['reason']}")
            continue
        for m in d["models"]:
            print(f"  {m['name']}" + (T("（目前）", " (current)", "（現在）") if m["selected"] else "") + 
                  (T(f"（現在不能用：{m['unavailable']}）", f" (not available right now: {m['unavailable']})", f"（現在利用できません：{m['unavailable']}）") if m.get("unavailable") else
                   {True: "", False: T("（這個帳號不能用）", " (not available on this account)", "（このアカウントでは使えません）"), None: T("（還不確定能不能用）", " (not yet known)", "（使えるかどうか未確認）")}[m["usable"]]))
        if not d["models"]:
            print(T("  沒有選單，這個帳號不能自訂模型", "  No menu; this account cannot choose a model", "  メニューがなく、このアカウントではモデルを選べません"))
        if d["efforts"]:
            print(T("  思考程度：", "  Thinking levels: ", "  思考レベル：") + sep().join(d["efforts"]))
        if d.get("strongest"):
            print(T(f"  確定能用的裡面，最快：{d['fastest']}，最強：{d['strongest']}", f"  Among models known to work, fastest: {d['fastest']}, strongest: {d['strongest']}", f"  使えると確認済みのうち、最速：{d['fastest']}、最も高性能：{d['strongest']}"))
    return 0


def cmd_config(argv):
    ap = Parser(prog="gemcue config", description=T("設定各種工作預設用的模型與思考程度。沒設的照內建預設", "Set the default model and thinking level for each job type. Unset types use the built-in defaults", "作業の種類ごとに、既定のモデルと思考レベルを設定します。設定していないものは内蔵の既定に従います"))
    ap.add_argument("kind", nargs="?", choices=("default", "quick", "long", "code", "edit", "media"),
                    help=T("工作類型；default 是沒給 --for 時的全機預設。沒給就列出目前的設定", "Job type; default is the machine-wide default when --for is not given. Without it, the current settings are listed",
                           "作業の種類。default は --for を指定しないときの、このマシン全体の既定。省略すると現在の設定を表示します"))
    ap.add_argument("--mode", choices=("task", "chat"), help=T("只能設在 default：沒指定時用任務還是對話模式", "Only for default: whether jobs use Task or Chat mode when not given", "default だけに設定できます。指定がないときにタスクとチャットのどちらを使うか"))
    ap.add_argument("--model", help=T("模型名稱的一部分，或 fastest、strongest", "Part of a model name, or fastest / strongest", "モデル名の一部、または fastest、strongest"))
    ap.add_argument("--effort", choices=("low", "medium", "high"), help=T("思考程度（只有對話模式有）", "Thinking level (chat mode only)", "思考レベル（チャットモードのみ）"))
    ap.add_argument("--confirm", choices=("auto", "ask"), help=T("Gemini 要執行指令時的確認框：auto 由工具按（預設），ask 停下來交給 agent", "Confirmation prompts when Gemini wants to run a command: auto lets the tool click them (default), ask stops and hands them to the agent",
                                                                 "Gemini がコマンドを実行する前の確認画面：auto はツールが許可し（既定）、ask は止めてエージェントに任せます"))
    ap.add_argument("--lang", choices=("auto", "zh", "en", "ja"), help=T("訊息與選單列用的語言：auto 跟著系統（預設）、zh 繁體中文、en 英文、ja 日文", "Language of messages and the menu bar app: auto follows the system (default), zh Traditional Chinese, en English, ja Japanese",
                                                                         "メッセージとメニューバーの言語：auto はシステム設定に従う（既定）、zh は繁体字中国語、en は英語、ja は日本語"))
    ap.add_argument("--limit", choices=("next", "ask"), help=T("要用最快或最強的模型、但它額度用完時：next 改用下一個並講清楚（預設），ask 先不送、讓 agent 問使用者",
                                                               "When the fastest or strongest model reaches its usage limit: next switches to the next model and says so (default); ask does not send the job and has the agent ask the user",
                                                               "最速または最も高性能なモデルが利用上限に達しているとき：next は次のモデルに切り替えてそのことを知らせる（既定）、ask は送信せずエージェントがユーザーに確認する"))
    ap.add_argument("--keep-files", type=int, choices=range(1, 31), metavar=T("天數", "DAYS", "日数"),
                    help=T("送件時複製的暫存檔案保留幾天（1 到 30，預設 1）。紀錄與修改檔案前的備份固定保留 30 天", "Days to keep the temporary copies made for a job (1 to 30, default 1). Records, and backups made before editing files, are always kept for 30 days", "送信時にコピーした一時ファイルを残す日数（1〜30、既定は 1）。記録と変更前のバックアップは常に 30 日間残します"))
    ap.add_argument("--unset", action="store_true", help=T("清掉這個類型的設定，回到內建預設", "Clear this type's setting and go back to the built-in default", "この種類の設定を消し、内蔵の既定に戻す"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    if a.kind and not (a.model or a.effort or a.mode or a.unset):
        raise UsageError(T("要設定就給 --model、--effort 或 --mode；要清掉就給 --unset", "Give --model, --effort or --mode to set, or --unset to clear",
                           "設定するには --model、--effort、--mode のいずれかを、消すには --unset を指定してください"))
    if a.confirm:
        core.set_confirm(a.confirm)
    if a.lang:
        core.set_lang(a.lang)
    if a.limit:
        core.set_limit(a.limit)
    if a.keep_files:
        core.set_keep_files(a.keep_files)
    c = core.set_config(a.kind, a.model, a.effort, a.unset, a.mode) if a.kind else core.config()
    rows = {k: {"model": c.get(k, {}).get("model") or dm, "effort": c.get(k, {}).get("effort") or de,
                "custom": k in c} for k, (dm, de) in core.KINDS.items()}
    d = c.get("default", {})
    proj, where = core.project_config()
    confirm = c.get("confirm", "auto")
    if a.json:
        rows["confirm"] = confirm
        rows["lang"] = c.get("lang", "auto")
        rows["limit"] = c.get("limit", "next")
        rows["keep_files"] = core.keep_files()
        rows["default"] = d
        rows["project"] = {**proj, "file": str(where)} if where else None
        print(dump({"status": "ok", **rows}, indent=2))
        return 0
    if where:
        print(T(f"專案    {where}：", f"project {where}: ", f"プロジェクト {where}：") + (sep().join(f"{k} {v}" for k, v in proj.items()) or T("沒有設定", "empty", "設定なし")))
    print(T("default ", "default ", "default ") + (sep().join(f"{k} {v}" for k, v in d.items()) if d else T("沒有設定：沒給 --for、--mode、--model 的件會被拒收", "not set: jobs without --for, --mode or --model are refused", "未設定：--for、--mode、--model のないジョブは受け付けません")))
    for k, r in rows.items():
        print(T(f"{k:6}  模型 {r['model']}，思考程度 {r['effort'] or '不適用'}", f"{k:6}  model {r['model']}, thinking level {r['effort'] or 'n/a'}", f"{k:6}  モデル {r['model']}、思考レベル {r['effort'] or '対象外'}") + (T("（使用者設定）", " (user setting)", "（ユーザー設定）") if r["custom"] else T("（內建預設）", " (built-in default)", "（内蔵の既定）")))
    print(T("確認框  ", "prompts  ", "確認画面  ") + {"auto": T("由工具按，按過的記在結果的 approved", "clicked by the tool, recorded in approved", "ツールが許可し、結果の approved に記録"), "ask": T("停下來交給 agent", "stop and hand to the agent", "止めてエージェントに任せる")}[confirm])
    print(T("額度用完", "limits   ", "上限到達  ") + "  " + {"next": T("改用下一個模型並講清楚", "use the next model and say so", "次のモデルを使って知らせる"), "ask": T("先不送，讓 agent 問使用者", "hold the job and have the agent ask the user", "送信せず、エージェントがユーザーに確認する")}[c.get("limit", "next")])
    n = core.keep_files()
    print(T(f"暫存檔案  保留 {n} 天", f"copies     kept for {n} day{'s' * (n > 1)}", f"一時ファイル  {n} 日間残す"))
    return 0


def cmd_doctor(argv):
    from . import ax, core
    ap = Parser(prog="gemcue doctor", description=T("檢查安裝與權限，不開 Gemini、不動畫面", "Check installation and permissions without opening Gemini or touching the screen", "インストールと権限を確認します。Gemini を開かず、画面にも触れません"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--request-access", action="store_true", help=T("只向系統登記要輔助使用權限（清單裡才會出現 gemcue）就結束，回報目前有沒有權限", "Only register the Accessibility permission request with macOS (so gemcue shows up in the list), report whether access is on, and exit",
                                                                    "アクセシビリティの許可が必要なことを macOS に登録し（一覧に gemcue が表示されるようになります）、現在の状態を表示して終了します"))
    ap.add_argument("--guide", action="store_true", help=T("搭配 --request-access：打開「輔助使用」那一頁、浮出提示小卡，等到權限開啟或小卡被關掉才結束", "With --request-access: open the Accessibility page, show the helper card and wait until access is on or the card is closed",
                                                           "--request-access と併用：アクセシビリティのページを開いて案内カードを表示し、許可されるかカードが閉じられるまで待つ"))
    a = ap.parse_args(argv)
    if a.guide and not a.request_access:
        raise UsageError(T("--guide 要搭配 --request-access", "--guide needs --request-access", "--guide は --request-access と一緒に使ってください"))
    if a.request_access:
        return request_access(a.json, a.guide)
    checks, app = [], ax.app_path()
    version = ax.version(app)
    checks.append(("app", bool(app), T(f"Gemini 桌面版 {version}（{app}）", f"Gemini Desktop {version} ({app})", f"Gemini デスクトップアプリ {version}（{app}）") if app else T("找不到 Gemini 桌面版，請先安裝並登入", "Gemini Desktop not found. Install it and sign in first", "Gemini デスクトップアプリが見つかりません。インストールしてログインしてください")))
    tested = bool(version) and ".".join(version.split(".")[:2]) in ax.TESTED
    if version and not tested:
        checks.append(("tested", None, T(f"提醒：Gemini {version} 不在支援範圍（{'、'.join(ax.TESTED)}）。送件失敗時，請更新 gemcue 或回報", f"Note: Gemini {version} is outside the supported versions ({', '.join(ax.TESTED)}). If jobs fail, update gemcue or report it",
                                         f"注意：Gemini {version} は対応範囲（{'、'.join(ax.TESTED)}）の外です。ジョブが失敗する場合は、gemcue を更新するか報告してください")))
    if app:
        on = ax.running()
        checks.append(("running", on, T("Gemini 開著", "Gemini is running", "Gemini は起動しています") if on else T("Gemini 沒有開著，請使用者先打開它", "Gemini is not running. Ask the user to open it", "Gemini が起動していません。ユーザーに開いてもらってください")))
        if on and ax.trusted() and not ax.responding():
            checks.append(("responding", False, T("Gemini 沒有回應。請使用者點一下 Gemini 的視窗；還是一樣的話，結束 Gemini 再打開", "Gemini is not responding. Ask the user to click its window; if that does not help, quit Gemini and open it again",
                                                  "Gemini が応答していません。ユーザーに Gemini のウインドウをクリックしてもらい、変わらなければ Gemini を終了して開き直してもらってください")))
    t = ax.trusted()
    checks.append(("accessibility", t, T(f"{ax.settings_page()}（{ax.host_app()}）", f"{ax.settings_page()} ({ax.host_app()})", f"{ax.settings_page()}（{ax.host_app()}）") if t else
                   T(f"尚未授權：請在「系統設定 > 隱私權與安全性 > {ax.settings_page()}」加入「{ax.host_app()}」並打開開關", f"Not allowed yet: in System Settings > Privacy & Security > {ax.settings_page()}, add \"{ax.host_app()}\" and turn it on",
                     f"未許可：「システム設定」>「プライバシーとセキュリティ」>「{ax.settings_page()}」で「{ax.host_app()}」を追加してオンにしてください")))
    box = core.input_box() if t and app and on and not ax.screen_locked() else None
    if box is False:
        checks.append(("input_box", None, T("提醒：Gemini 沒有顯示輸入框，可能停在 Google 的說明、訂閱通知或登入畫面。請使用者打開 Gemini 看一下", "Note: Gemini is not showing its input box. It may be on a Google notice, a subscription message or the sign-in screen. Ask the user to open Gemini and check",
                                            "注意：Gemini に入力欄が表示されていません。Google からのお知らせ、サブスクリプションの通知、ログイン画面のいずれかが表示されている可能性があります。ユーザーに Gemini を開いて確認してもらってください")))
    if ax.screen_locked():
        checks.append(("unlocked", None, T("螢幕鎖定中：現在送件會排隊，解鎖後才送出", "The screen is locked: jobs will queue and be sent after unlocking", "画面がロックされています。ジョブは順番待ちになり、解除後に送信されます")))
    if other := _another():
        checks.append(("other", None, other))
    have = core.slots()
    busy = sum(map(core._busy, have.values()))
    off = sum(bool(s.get("retired")) for s in have.values())
    spare = sum(not s.get("retired") and not s.get("owner") for s in have.values())
    note = (T(f"固定對話：{len(have)} 個，{busy} 個在忙，{spare} 個還沒分出去，{off} 個已停用", f"Reserved chats: {len(have)}, {busy} busy, {spare} unassigned, {off} no longer used", f"専用チャット：{len(have)} 個（使用中 {busy}、未割り当て {spare}、使用終了 {off}）") if have else
            T("還沒有固定對話。純文字可以直接用；要送資料夾、圖片或影音，先執行 gemcue init --when-idle（閒置時自己完成），或請使用者在電腦前執行 gemcue init", "No reserved chats yet. Plain text works now. To send folders, images or media, first run gemcue init --when-idle (finishes on its own while the computer is idle), or ask the user to run gemcue init at the computer",
              "専用チャットがまだありません。テキストだけならすぐに使えます。フォルダ・画像・音声・動画を送るには、先に gemcue init --when-idle（操作がない間に自動で完了）を実行するか、ユーザーにパソコンの前で gemcue init を実行してもらってください"))
    ok = all(bool(c[1]) for c in checks if c[1] is not None)
    if a.json:
        print(dump({"status": "ok" if ok else "error", "code": 0 if ok else 3, "gemini_version": version, "gemini_tested": tested,
                          "checks": [{"name": n, "ok": bool(v), "detail": str(d)} for n, v, d in checks if v is not None],
                          "screen_locked": ax.screen_locked(), **({"input_box": box} if box is not None else {}), **({"other": other} if other else {}),
                          "slots": len(have), "slots_busy": busy, "slots_spare": spare, "slots_retired": off}, indent=2))
    else:
        for _, v, d in checks:
            print(d if v is None else T(f"{'通過' if v else '失敗'}　{d}", f"{'ok  ' if v else 'FAIL'}  {d}", f"{'OK  ' if v else '失敗'}  {d}"))
        print(note)
    return 0 if ok else 3


GUIDE_WAIT = 30 * 60


def request_access(as_json, guide=False):
    from . import ax
    if guide:
        exit_on_signals()
        if not ax.trusted():
            ask_permission(lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True), GUIDE_WAIT, until_closed=True)
        on = ax.trusted()
    else:
        on = ax.trusted() or ax.ask_trust()
    code = 0 if on else NotReady.code
    if as_json:
        print(dump({"status": "ok" if on else "error", "code": code, "accessibility": on, "app": ax.host_app()}))
    else:
        print(T("權限已開啟", "Access is on", "許可されています") if on else
              T(f"權限還沒開：系統設定 > 隱私權與安全性 > {ax.settings_page()}，打開「{ax.host_app()}」", f"Access is off: enable \"{ax.host_app()}\" in System Settings > Privacy & Security > {ax.settings_page()}",
                f"まだ許可されていません：「システム設定」>「プライバシーとセキュリティ」>「{ax.settings_page()}」で「{ax.host_app()}」をオンにしてください"))
    return code


def cmd_init(argv):
    import time
    from . import ax, core
    ap = Parser(prog="gemcue init", description=T("安裝後做一次：打開輔助使用權限，再點一下 Gemini 的視窗，其他由工具完成。"
                                 "使用者不在時加 --when-idle，電腦閒置時由工具自己完成。之後任何專案都能直接送", "Run once after installing: grant Accessibility permission, then click the Gemini window; the tool does the rest. When the user is away, add --when-idle and the tool finishes on its own while the computer is idle. After that, any project can send jobs directly",
                                                  "インストール後に一度だけ実行：アクセシビリティを許可し、Gemini のウインドウを 1 回クリックすれば、残りはツールが行います。ユーザーが離れているときは --when-idle を付けると、操作がない間に自動で完了します。その後はどのプロジェクトからでも送れます"))
    ap.add_argument("--slots", type=int, default=core.SLOTS, help=T(f"固定對話的數量，也就是資料夾、圖片類的工作最多同時幾件。預設 {core.SLOTS}", f"Number of reserved chats, which is how many folder or image jobs can run at once. Default {core.SLOTS}", f"専用チャットの数。フォルダや画像のジョブを同時に実行できる数になります。既定 {core.SLOTS}"))
    ap.add_argument("--renew", action="store_true", help=T("全部換成新的對話", "Replace all of them with new chats", "すべて新しいチャットに入れ替える"))
    ap.add_argument("--timeout", type=int, help=T("最多等幾秒：等使用者切到 Gemini 預設 300；--when-idle 等閒置預設 12 小時", "Seconds to wait: for the user to switch to Gemini, default 300; with --when-idle, for an idle moment, default 12 hours",
                                                  "待つ最大秒数：ユーザーが Gemini に切り替えるまでは既定 300、--when-idle で操作が止まるのを待つ場合は既定 12 時間"))
    ap.add_argument("--when-idle", nargs="?", const=5, type=int, metavar=T("分鐘", "MINUTES", "分"),
                    help=T("使用者不在也能做：等電腦閒置這麼多分鐘（預設 5），由工具把 Gemini 叫到前面建好對話，"
                         "做完把原本的 App 還回前面；使用者一碰電腦就停", "Works while the user is away: once the computer has been idle this many minutes (default 5), the tool brings Gemini to the front, creates the chats, then puts the previous app back in front. It stops as soon as the user touches the computer",
                           "ユーザーが離れていても実行できます。操作がない状態がこの分数（既定 5）続くと、ツールが Gemini を前面に出してチャットを作り、終わると元のアプリを前面に戻します。ユーザーがパソコンに触れるとすぐに止まります"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.when_idle is not None and a.when_idle < 1:
        raise UsageError(T("--when-idle 至少 1 分鐘", "--when-idle must be at least 1 minute", "--when-idle は 1 分以上にしてください"))
    if not 1 <= a.slots <= core.SLOTS_MAX:
        raise UsageError(T(f"--slots 要在 1 到 {core.SLOTS_MAX} 之間", f"--slots must be between 1 and {core.SLOTS_MAX}", f"--slots は 1 から {core.SLOTS_MAX} の間で指定してください"))
    log = lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True)
    ax.require_app()
    ax.require_running()
    if not ax.trusted():
        ask_permission(log, a.timeout or 300)
    idle = a.when_idle * 60 if a.when_idle else None
    have = core.init(a.slots, log, a.timeout or (12 * 3600 if idle else 300), a.renew, idle)
    if not core.config().get("default"):
        log(T("還沒設平常用的模式與模型，沒寫的件會被退回。可以先設：", "No usual mode and model set yet, and jobs that leave them out are rejected. You can set them now: ", "普段使うモードとモデルがまだ設定されておらず、指定のないジョブは受け付けられません。次のように設定できます：")
            + "gemcue config default --mode chat --model strongest --effort medium")
    print(dump({"status": "ok", "slots": len(have)}) if a.json else T(f"可以用了，固定對話 {len(have)} 個", f"Ready. {len(have)} reserved chats", f"使えるようになりました。専用チャット {len(have)} 個"))
    return 0


def ask_permission(log, timeout, until_closed=False):
    import subprocess
    import time
    from . import ax, card, core
    from .mcp import gemcue_cmd
    host = ax.host_app()
    env, asked, prompted = dict(os.environ), core._load("asked_access.json", []), False
    if host not in asked:
        prompted = not ax.prompts()
        ax.ask_trust()
        env["GEMCUE_SYSTEM_PROMPT"] = "1"
        try:
            core._save("asked_access.json", [*asked, host])
        except OSError:
            pass
    if not card.settings_apps():
        env["GEMCUE_OPENED_SETTINGS"] = "1"
    card.open_settings()
    log(T(f"請在「系統設定 > 隱私權與安全性 > {ax.settings_page()}」打開「{host}」，打開後會自動繼續", f"Enable \"{host}\" in System Settings > Privacy & Security > {ax.settings_page()}; setup continues automatically once it is on",
          f"「システム設定」>「プライバシーとセキュリティ」>「{ax.settings_page()}」で「{host}」をオンにしてください。オンにすると自動で続きます"))
    shown = None
    if host.endswith(".app"):
        shown = subprocess.Popen([*gemcue_cmd(), "_card", host], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t0 = time.time()
        while not (on := ax.trusted()) and time.time() - t0 < timeout and not (until_closed and shown and shown.poll() is not None):
            time.sleep(1)
        if prompted and on:
            ax.close_prompt()
        if until_closed and shown and ax.trusted():
            try:
                shown.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
    except SystemExit:
        if prompted:
            ax.close_prompt()
        raise
    finally:
        if shown and shown.poll() is None and not ax.trusted():
            shown.terminate()


def cmd_jobs(argv):
    ap = Parser(prog="gemcue jobs", description=T("列出每一件的件號與狀態，新的在前", "List every job with its ID and status, newest first", "各ジョブの ID と状態を新しい順に一覧表示する"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    core.expire()
    have = core.jobs()
    if a.json:
        print(dump({"status": "ok", "jobs": [{k: j.get(k) for k in ("id", "pending", "orphaned", "started", "folder", "cwd", "slot", "asking")} for j in have]}, indent=2))
    else:
        print("\n".join(map(core.describe, have)) or T("沒有任何一件", "No jobs", "ジョブはありません"))
    return 0


def cmd_clean(argv):
    ap = Parser(prog="gemcue clean", description=T("清掉從目前資料夾送出、已經取回結果的複本與紀錄，之後不能再接續。還在等的件與別的資料夾送的件不動", "Remove the copies and records of collected jobs sent from this directory; they can no longer be continued. Jobs still waiting and jobs from other directories are kept",
                                                   "現在のフォルダから送り、結果を受け取り済みのジョブの複製と記録を削除します。以後は続きを送れません。待機中のジョブと、他のフォルダから送ったジョブはそのままです"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--job", help=T("只清這一件；還沒取回的話就是放棄它", "Only this job; if it has not been collected yet, this discards it", "このジョブだけを削除します。まだ結果を受け取っていない場合、その結果は破棄されます"))
    g.add_argument("--all", action="store_true", help=T("所有資料夾送的件都清，連還沒取回的也清掉", "Jobs from every directory, including ones not yet collected", "すべてのフォルダのジョブを削除します。まだ結果を受け取っていないものも含みます"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    n = core.clean(a.job, a.all)
    print(dump({"status": "ok", "cleaned": n}) if a.json else T(f"清掉 {n} 件", f"Removed {n} job" + ("" if n == 1 else "s"), f"{n} 件を削除しました"))
    return 0


def cmd_pause(argv, on=True):
    ap = Parser(prog="gemcue pause" if on else "gemcue resume", description=T("暫停送件：之後所有 agent 都送不出新的件，已經送出的照常取回", "Pause: no agent can send new jobs; jobs already sent are still collected", "送信を一時停止します。以後、どのエージェントも新しいジョブを送れません。送信済みのジョブの結果は通常どおり受け取ります") if on else
                T("恢復送件。只給使用者自己執行", "Allow sending again. For the user to run, not agents", "送信を再開します。ユーザー専用です。エージェントは実行しないでください"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from .status import pause
    pause(on)
    print(dump({"status": "ok", "paused": on}) if a.json else T("已暫停，要恢復就執行 gemcue resume", "Paused. Run gemcue resume to allow sending again", "一時停止しました。再開するには gemcue resume を実行してください") if on else T("已恢復，可以送件了", "Resumed; jobs can be sent", "再開しました。ジョブを送れます"))
    return 0


def cmd_status(argv):
    ap = Parser(prog="gemcue status", description=T("現在有沒有在跑、有沒有暫停。只讀，不碰 Gemini", "Whether anything is running and whether gemcue is paused; read-only, does not touch Gemini", "実行中か、一時停止中かを表示します。読み取りのみで、Gemini には触れません"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from .status import status
    s = status()
    if a.json:
        print(dump(s))
        return 0
    print({"paused": T("已暫停送件", "Paused", "一時停止中"), "attention": T("需要處理", "Needs attention", "対応が必要"), "working": T("工作中", "Working", "作業中"), "idle": T("閒置", "Idle", "待機中")}[s["state"]])
    if not s["ready"]:
        print(T("還沒設定：請先執行 gemcue init", "Not set up yet: run gemcue init first", "未設定：先に gemcue init を実行してください"))
    if not s["accessibility"]:
        print(T("權限還沒開", "Access is off", "まだ許可されていません"))
    if not s["gemini_running"]:
        print(T("Gemini 沒有開著", "Gemini is not running", "Gemini が起動していません"))
    print(T(f"進行中 {len(s['running'])} 件，排隊 {len(s['queued'])} 件", f"{len(s['running'])} running, {len(s['queued'])} queued", f"実行中 {len(s['running'])} 件、順番待ち {len(s['queued'])} 件"))
    if s["not_sent"]:
        print(T(f"最近一件沒送出（{s['not_sent']['project']}）：{s['not_sent']['error']}", f"Last job not sent ({s['not_sent']['project']}): {s['not_sent']['error']}",
                f"直近の未送信ジョブ（{s['not_sent']['project']}）：{s['not_sent']['error']}"))
    return 0


def cmd_release(argv):
    ap = Parser(prog="gemcue release", description=T("把這個專案專用的固定對話讓給別的專案。之後再從這裡送資料夾，會分到另一個。資料夾已經刪掉的專案會自動讓出，不用執行",
                                                     "Give this project's reserved chats back so other projects can use them. Sending a folder from here again gets another one. Projects whose folder was deleted are released automatically",
                                                     "このプロジェクトの専用チャットを他のプロジェクトに譲ります。後でここからフォルダを送ると、別のチャットが割り当てられます。フォルダが削除されたプロジェクトの分は自動で解放されます"))
    ap.add_argument("--project", type=Path, default=Path("."), help=T("哪個專案的資料夾，預設是目前這個", "Which project folder; default is the current one", "対象のプロジェクトフォルダ。既定は現在のフォルダ"))
    ap.add_argument("--list", action="store_true", help=T("只列出每個固定對話現在分給誰", "Only list which project each reserved chat belongs to", "各専用チャットの割り当て先を表示するだけ"))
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
            who = T("已停用", "no longer used", "使用終了") if r["retired"] else r["project"] or T("還沒分出去", "unassigned", "未割り当て")
            print(f"{r['chat']}  {r['last_used'] or '-':16}  {who}" + (T("（在忙）", " (busy)", "（使用中）") if r["busy"] else ""))
        return 0
    out = core.release(a.project)
    print(dump({"status": "ok", "released": out}) if a.json else
          T(f"讓出 {len(out)} 個固定對話：{'、'.join(out)}", f"Released {len(out)}: {', '.join(out)}", f"専用チャットを {len(out)} 個解放しました：{'、'.join(out)}") if out else T("這個專案沒有專用的固定對話", "This project has no reserved chat", "このプロジェクトに専用チャットはありません"))
    return 0


def cmd_read(argv):
    ap = Parser(prog="gemcue read", description=T("再拿一次已經取回的回覆，不碰 Gemini。輸出被截斷或寫檔失敗時用", "Print a collected reply again without touching Gemini, for when output was cut off or writing a file failed",
                                                  "受け取り済みの応答をもう一度表示します。Gemini には触れません。出力が途中で切れたときや、ファイルへの書き込みに失敗したときに使います"))
    ap.add_argument("job", nargs="?", help=T("件號。沒給就用目前資料夾送出的上一件", "Job ID. Without it, the last job sent from this directory", "ジョブ ID。指定しない場合は、現在のフォルダから最後に送ったジョブ"))
    ap.add_argument("--job", dest="job_opt", help=argparse.SUPPRESS)
    ap.add_argument("--output-format", choices=("text", "json"), default="text")
    ap.add_argument("--json", dest="output_format", action="store_const", const="json")
    ap.add_argument("-o", "--output", type=Path, help=T("把回覆另存成檔案", "Also save the reply to this file", "応答をファイルにも保存する"))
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
    ap = Parser(prog="gemcue fetch", description=T("把一件回覆裡的生圖存成檔案，不會重送。等使用者打字停 1 秒才動手，每張圖鍵盤會被借走約 0.4 秒；存好的不重存", "Save a job's generated images as files; never sends again. Waits for a 1-second pause in typing; each image takes the keyboard for about 0.4 seconds. Skips images already saved",
                                                   "ジョブの応答にある生成画像をファイルに保存します。再送はしません。ユーザーの入力が 1 秒止まってから始め、画像 1 枚につきキーボードを約 0.4 秒借ります。保存済みの画像は飛ばします"))
    ap.add_argument("job", nargs="?", help=T("件號。沒給就用目前資料夾送出的上一件", "Job ID. Without it, the last job sent from this directory", "ジョブ ID。指定しない場合は、現在のフォルダから最後に送ったジョブ"))
    ap.add_argument("--job", dest="job_opt", help=argparse.SUPPRESS)
    ap.add_argument("--dir", type=Path, help=T("存到哪個資料夾。預設是這件的資料夾（純文字件是送出時的工作目錄）底下的 gemcue-件號", "Where to save. Default: gemcue-<job ID> inside the job's folder (for text-only jobs, the directory it was sent from)",
                                               "保存先のフォルダ。既定はジョブのフォルダ（テキストだけのジョブは送信時の作業ディレクトリ）の中の gemcue-ジョブID"))
    ap.add_argument("--queue", type=float, default=600, help=T("最多等使用者閒置幾秒，預設 600", "How many seconds to wait for the user to be idle; default 600", "ユーザーの操作が止まるのを待つ最大秒数。既定 600"))
    ap.add_argument("--budget", type=float, help=T("這次最多花幾秒；到了就不開下一張，結果寫還剩幾張（left）", "At most this many seconds this run; after that no further image is opened and left says how many remain", "今回使う最大秒数。過ぎると次の画像には進まず、残りの枚数を結果の left に書きます"))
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
        print("\n".join(res["saved"]) or T("沒有存到任何圖", "No images saved", "保存した画像はありません"))
        if code and res.get("error"):
            print(f"[gemcue] {res['error']}", file=sys.stderr)
    return code


def save_output(a, res):
    if not (a.output and res.get("reply")):
        return
    try:
        a.output.expanduser().write_text(res["reply"])
    except OSError as e:
        res["output_error"] = T(f"寫不進 {a.output}：{e}", f"Cannot write {a.output}: {e}", f"{a.output} に書き込めません：{e}")
        print(T(f"[gemcue] {res['output_error']}，回覆照樣印在下面", f"[gemcue] {res['output_error']}. The reply is printed below anyway", f"[gemcue] {res['output_error']}。応答は下に表示します"), file=sys.stderr)
        a.output = None


def text_of(name):
    from .errors import lang, zh
    base = pkg("gemcue")
    other = base / name.replace(".md", f".{lang()}.md")
    en = base / name.replace(".md", ".en.md")
    return next(f for f in (base / name if zh() else other, en, base / name) if f.is_file()).read_text(encoding="utf-8")


def cmd_guide(argv):
    ap = Parser(prog="gemcue guide", description=T("印出給 agent 的完整說明", "Print the full guide for agents", "エージェント向けの詳しい説明を表示する"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    print(dump({"status": "ok", "guide": text_of("guide.md")}) if a.json else text_of("guide.md"))
    return 0


AGENT_DIRS = (".claude/skills", ".agents/skills")


def cmd_skill(argv):
    ap = Parser(prog="gemcue skill", description=T("印出或安裝 SKILL.md", "Print or install SKILL.md", "SKILL.md を表示またはインストールする"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--install", action="store_true",
                   help=T("裝到 ~/.claude/skills（Claude Code）與 ~/.agents/skills（Codex、GitHub Copilot 等）", "Install to ~/.claude/skills (Claude Code) and ~/.agents/skills (Codex, GitHub Copilot and others)",
                          "~/.claude/skills（Claude Code）と ~/.agents/skills（Codex、GitHub Copilot など）にインストールする"))
    g.add_argument("--remove", action="store_true", help=T("從上面兩個位置移除", "Remove from both places above", "上の 2 か所から削除する"))
    g.add_argument("--to", type=Path, help=T("裝到指定的 skills 資料夾", "Install to this skills folder", "指定した skills フォルダにインストールする"))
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
                out(T(f"已移除 {d}", f"Removed {d}", f"{d} を削除しました") if not a.json else str(d))
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(text_of("SKILL.md"), encoding="utf-8")
        out(str(d / "SKILL.md"))
    if a.json:
        print(dump({"status": "ok", "removed" if a.remove else "installed": done}))
    return 0


CODEX_MARK = ("# gemcue:start", "# gemcue:end")


def _command():
    import shutil
    link = Path("/usr/local/bin/gemcue")
    if sys.executable.endswith(".app/Contents/MacOS/gemcue"):
        return str(link) if link.exists() else sys.executable
    return shutil.which("gemcue") or str(link)


def _another():
    f = Path.home() / ".local/bin/gemcue"
    if not sys.executable.endswith(".app/Contents/MacOS/gemcue") or not f.exists() or os.path.realpath(f) == os.path.realpath(sys.executable):
        return None
    return T("這台電腦還有 uv 版的 gemcue，終端機會優先使用 uv 版。若只想保留安裝檔版，請執行 uv tool uninstall gemcue。", "This Mac also has the uv version of gemcue, which takes precedence in Terminal. To keep only the installer version, run: uv tool uninstall gemcue",
             "この Mac には uv 版の gemcue もあり、ターミナルでは uv 版が優先されます。インストーラ版だけを残す場合は、uv tool uninstall gemcue を実行してください。")


OWN_TABLE = re.compile(r"""\s*\[\s*mcp_servers\s*\.\s*["']?gemcue["']?\s*[.\]]""")


def _own_part(part, remove, command):
    out, own, top = [], False, False
    for line in part.splitlines(keepends=True):
        if line.lstrip().startswith("["):
            own = bool(OWN_TABLE.match(line))
            top = own and "]" in line and line[OWN_TABLE.match(line).end() - 1] == "]"
        if not remove and top and (m := re.match(r"(command|args)\s*=", line)):
            line = f"{m[1]} = {json.dumps(command if m[1] == 'command' else ['mcp'], ensure_ascii=False)}\n"
        if not remove or line.strip() not in CODEX_MARK and (not own or line.lstrip().startswith("#")):
            out.append(line)
    return "".join(out)


def _others(text):
    import tomllib
    d = tomllib.loads(text)
    servers = d.get("mcp_servers")
    if servers is not None:
        servers.pop("gemcue", None)
        if not servers:
            del d["mcp_servers"]
    return d


def _codex(remove=False, tries=3):
    import shutil
    import tomllib
    f = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    if not f.parent.is_dir():
        return None
    f = f.resolve()
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    i, j = text.find(CODEX_MARK[0]), text.find(CODEX_MARK[1])
    ours = 0 <= i < j and text.count(CODEX_MARK[0]) == text.count(CODEX_MARK[1]) == 1
    unread = T(f"無法解析 {f} 的格式，沒有動它", f"Could not read {f}; left it alone", f"{f} を読み取れないため、変更していません")
    try:
        mine = "gemcue" in (tomllib.loads(text).get("mcp_servers") or {})
    except (tomllib.TOMLDecodeError, AttributeError):
        raise DeskError(unread)
    if not ours and (mine or remove):
        if remove and mine and (_command() in text or "/Applications/gemcue.app/" in text):
            raise DeskError(T(f"{f} 中仍有 gemcue 的設定，請手動移除", f"{f} still contains gemcue settings. Remove them manually", f"{f} に gemcue の設定が残っています。手動で削除してください"))
        return None
    if ours:
        j += len(CODEX_MARK[1])
        part = _own_part(text[i:j], remove, _command())
        new = text[:i] + part + text[j:] if not remove else "\n\n".join(x for x in (text[:i].rstrip("\n"), part.strip("\n"), text[j:].strip("\n")) if x) + "\n"
    else:
        new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + f"{CODEX_MARK[0]}\n[mcp_servers.gemcue]\ncommand = {json.dumps(_command(), ensure_ascii=False)}\nargs = [\"mcp\"]\n{CODEX_MARK[1]}\n"
    if new == text:
        return None
    if _others(new) != _others(text):
        raise DeskError(unread)
    if (f.read_text(encoding="utf-8") if f.is_file() else "") != text:
        if tries > 1:
            return _codex(remove, tries - 1)
        raise DeskError(unread)
    if f.is_file() and not ours:
        shutil.copy2(f, f.with_name("config.toml.before-gemcue"))
    tmp = f.with_name(f".config.toml.gemcue-{os.getpid()}")
    tmp.write_text(new, encoding="utf-8")
    if f.is_file():
        shutil.copymode(f, tmp)
    os.replace(tmp, f)
    return "removed" if remove else "updated" if ours else "added"


def _keep(path, data):
    import hashlib

    from . import core
    d = core.STATE / "changed"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{hashlib.sha256(str(path).encode()).hexdigest()[:4]}-{path.name}"
    f.write_bytes(data)
    return str(f)


def _kept(paths):
    return T(f"原本的內容已另存至 {'、'.join(paths)}", f"The original content was saved to {', '.join(paths)}", f"元の内容は {'、'.join(paths)} に保存しました")


def _skill_dirs(remove):
    home = Path.home()
    dirs = [home / t for t in AGENT_DIRS if remove or t.startswith(".agents") or (home / t).parent.is_dir()]
    seen = {os.path.realpath(d) for d in dirs}
    more = [Path(c) / "skills" for c in [os.environ.get("CLAUDE_CONFIG_DIR")] if c]
    for d in more + sorted((home / "Library/Application Support/orca/claude-profiles").glob("*/home/skills")):
        if d.is_dir() and (r := os.path.realpath(d)) not in seen:
            seen.add(r)
            dirs.append(Path(r))
    return dirs


STATE_ITEMS = ("backup", "blank", "changed", "jobs", "lock", "queue", "stash",
               *(f"{n}.json" for n in ("asked_access", "chat_models", "choice", "config", "connect", "draft", "efforts", "misses", "models", "nochoice", "not_sent", "attached", "picker", "ring",
                                       "paused", "setup", "slots", "tiers", "titles", "tops")))


RECORDS = ("jobs", "backup", "changed", "blank")


def cmd_owned(argv):
    from . import core, files
    trash, delete, kept, left = [], [], [], []
    for d, own in ((core.STATE, rf"({'|'.join(map(re.escape, STATE_ITEMS))})(\.\d+)?"), (files.ROOT, rf"slot-\d+|{files.CHAT}")):
        if not d.is_dir():
            continue
        inside = [x for x in sorted(d.iterdir()) if x.name != ".DS_Store"]
        records = [x for x in inside if d == core.STATE and x.name in RECORDS and any(x.iterdir())]
        mine = [x for x in inside if re.fullmatch(own, x.name) and x not in records
                and not (d == files.ROOT and x.name == files.CHAT and (x.is_symlink() or not x.is_dir() or any(not re.fullmatch(r"gemcue[0-9a-f]{6}|\.DS_Store", y.name) for y in x.iterdir())))]
        if len(mine) == len(inside) and not d.is_symlink():
            copies = d != core.STATE or (d / "stash").is_dir() and any((d / "stash").iterdir())
            (trash if copies else delete).append(str(d))
            continue
        for x in mine:
            (delete if d == core.STATE and x.name != "stash" else trash).append(str(x))
        kept += map(str, records)
        if len(mine) + len(records) < len(inside):
            left.append(str(d))
    print(dump({"trash": trash, "delete": delete, "kept": kept, "left": left}))
    return 0


def cmd_connect(argv):
    ap = Parser(prog="gemcue connect", description=T(
        "讓這台電腦的 AI agent 每個新對話都能使用 gemcue：把 skill 裝到 ~/.agents/skills 與 ~/.claude/skills，有 Codex 就在它的設定加上 gemcue。可以重跑，--remove 還原",
        "Set up the AI agents on this Mac to use gemcue in every new chat: installs the skill in ~/.agents/skills and ~/.claude/skills, and adds gemcue to Codex if it is installed. Safe to rerun; --remove undoes it",
        "この Mac の AI エージェントが、どの新しいチャットでも gemcue を使えるようにします。スキルを ~/.agents/skills と ~/.claude/skills にインストールし、Codex があれば設定に gemcue を追加します。何度実行しても安全で、--remove で元に戻せます"))
    ap.add_argument("--remove", action="store_true", help=T("還原：移除 skill，以及 Codex 設定裡的 gemcue", "Undo: remove the skill, and remove gemcue from the Codex config", "元に戻す：スキルと、Codex の設定内の gemcue を削除する"))
    ap.add_argument("--auto", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--setup", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from . import core
    done, failed, broken = [], None, []
    before = core._load("connect.json", {})
    if a.auto and not before.get("on") or a.setup and before.get("on") is False:
        print(dump({"status": "ok", "installed": [], "codex": None}))
        return 0
    import hashlib
    import shutil
    skill, kept, dirs = text_of("SKILL.md").encode(), [], _skill_dirs(a.remove)
    mark = lambda b: hashlib.sha256(b).hexdigest()
    also = {"other": other} if (other := _another()) else {}
    own = {os.path.realpath(d / "gemcue") for d in dirs if not (d / "gemcue").is_symlink()}
    links = [x for d in dirs if a.remove and (x := d / "gemcue").is_symlink() and os.path.realpath(x) in own]
    for d in dirs:
        f = d / "gemcue" / "SKILL.md"
        if f.parent.is_symlink() or f.is_symlink():
            continue
        try:
            old = f.read_bytes() if f.is_file() else None
            edited = old is not None and mark(old) not in (mark(skill), before.get("skill"))
            if edited and before.get("skill") and (a.auto or a.setup):
                done.append(str(f))
                continue
            if edited:
                kept.append(_keep(f, old))
            if a.remove:
                if old is not None:
                    f.unlink()
                    if not any(x.name != ".DS_Store" for x in f.parent.iterdir()):
                        shutil.rmtree(f.parent)
                    done.append(str(f.parent))
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                if old != skill:
                    f.write_bytes(skill)
                done.append(str(f))
        except OSError:
            broken.append(str(f))
    for link in links:
        try:
            if not link.exists():
                link.unlink()
        except OSError:
            broken.append(str(link))
    core._save("connect.json", {"on": not a.remove, "skill": before.get("skill") if broken and before.get("skill") else mark(skill)})
    try:
        codex = _codex(a.remove)
    except (DeskError, OSError, ValueError) as e:
        codex, failed = None, str(e)
    if a.json:
        print(dump({"status": "error" if broken else "ok", **({"code": 1, "skill_errors": broken} if broken else {}), "removed" if a.remove else "installed": done, "codex": codex,
                    **({"codex_error": failed} if failed else {}), **({"kept": kept} if kept else {}), **also}))
        return int(bool(broken))
    print("\n".join(done + ([_kept(kept)] if kept else [])))
    if codex and a.remove:
        print(T("Codex 的設定已移除 gemcue", "Removed gemcue from the Codex config", "Codex の設定から gemcue を削除しました"))
    elif codex:
        print(T("Codex 的設定已加上 gemcue，原檔備份在同一個資料夾的 config.toml.before-gemcue", "Added gemcue to the Codex config; a backup of the original was saved as config.toml.before-gemcue in the same folder",
                "Codex の設定に gemcue を追加しました。元のファイルは同じフォルダの config.toml.before-gemcue にバックアップしてあります"))
    if failed:
        print(failed, file=sys.stderr)
    if broken:
        print(T(f"無法修改 {'、'.join(broken)}，請檢查檔案權限", f"Could not modify {', '.join(broken)}. Check the file permissions", f"{'、'.join(broken)} を変更できませんでした。ファイルのアクセス権を確認してください"), file=sys.stderr)
        return 1
    if not a.remove:
        print(T("開新對話即可使用。", "Start a new chat to use it.", "新しいチャットを開くと使えます。"))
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
                           f"The gemcue markers in {path} do not pair up; left it alone. Fix {MARK[0]} and {MARK[1]} by hand, then try again",
                           f"{path} にある gemcue の開始と終了の目印が対になっていないため、変更していません。{MARK[0]} と {MARK[1]} を手作業で直してから、もう一度実行してください"))
    return (text[:i].rstrip("\n") + "\n" + text[j + len(MARK[1]):].lstrip("\n")).strip("\n") + "\n", True


def cmd_agents_md(argv):
    ap = Parser(prog="gemcue agents-md", description=T(
        "印出一段給各家 agent 讀的使用說明（Codex、Copilot、Grok Build、opencode 讀 AGENTS.md）。加 --write 才寫進目前專案，用起訖標記包住，可重跑、可用 --remove 拿掉。"
        "說明的語言跟著這台電腦；多人共用的專案要英文版就加 GEMCUE_LANG=en",
        "Print a short usage note for coding agents (Codex, Copilot, Grok Build and opencode read AGENTS.md). Add --write to put it in the current project, wrapped in markers; safe to rerun, and --remove takes it out. "
        "The note follows this computer's language; set GEMCUE_LANG=en for an English note in a shared project",
        "各エージェント向けの短い使い方を表示します（Codex、Copilot、Grok Build、opencode は AGENTS.md を読みます）。--write を付けると現在のプロジェクトに書き込みます。目印で囲むので何度実行しても安全で、--remove で取り除けます。説明の言語はこのパソコンに従います。共有プロジェクトで英語版にするには GEMCUE_LANG=en を付けてください"))
    ap.add_argument("--target", choices=tuple(TARGETS), default="agents",
                    help=T("寫到哪個檔：agents（AGENTS.md，預設）、gemini（GEMINI.md）、copilot（.github/copilot-instructions.md）、cursor（.cursor/rules/gemcue.mdc）",
                           "Which file: agents (AGENTS.md, default), gemini (GEMINI.md), copilot (.github/copilot-instructions.md), cursor (.cursor/rules/gemcue.mdc)",
                           "書き込むファイル：agents（AGENTS.md、既定）、gemini（GEMINI.md）、copilot（.github/copilot-instructions.md）、cursor（.cursor/rules/gemcue.mdc）"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true", help=T("寫進目前資料夾的那個檔", "Write it into that file in the current folder", "現在のフォルダのそのファイルに書き込む"))
    g.add_argument("--remove", action="store_true", help=T("從那個檔拿掉 gemcue 這一段", "Take the gemcue section out of that file", "そのファイルから gemcue の部分を取り除く"))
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
    kept = _keep(path, old[old.find(MARK[0]):old.find(MARK[1]) + len(MARK[1])].encode()) if had and _block().strip() not in old else None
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
        print(dump({"status": "ok", "action": done, "path": str(path), **({"kept": kept} if kept else {})}))
    else:
        if kept:
            print(_kept([kept]))
        print({"removed": T(f"已拿掉 {path} 裡的 gemcue 段落", f"Removed the gemcue section from {path}", f"{path} から gemcue の部分を取り除きました"),
               "absent": T(f"{path} 裡沒有 gemcue 段落", f"{path} has no gemcue section", f"{path} に gemcue の部分はありません"),
               "updated": T(f"已更新 {path}", f"Updated {path}", f"{path} を更新しました"), "written": T(f"已寫進 {path}", f"Wrote {path}", f"{path} に書き込みました")}[done])
    return 0


def execute(a, **kw):
    from . import core
    log = (lambda m: None) if a.quiet else (lambda m: print(f"[gemcue] {m}", file=sys.stderr, flush=True))
    if kw.get("attachments"):
        exit_on_signals()
    res, rc = core.run(timeout=a.timeout, queue=a.queue, lock_wait=a.lock_wait, apply=a.apply, job=a.job, log=log, **kw)
    save_output(a, res)
    show(res, a.output_format)
    if rc:
        print(f"[gemcue] {res['error']}", file=sys.stderr)
    return rc


def cmd_wait(argv):
    ap = Parser(prog="gemcue wait", description=T("繼續等一件做完並取回結果，不會重送", "Keep waiting for a job and collect its results without sending it again", "ジョブが終わるまで続けて待ち、結果を受け取ります。再送はしません"))
    ap.add_argument("--job", help=T("件號。只有一件在等時可以不給", "Job ID. Optional when only one job is waiting", "ジョブ ID。待機中のジョブが 1 件だけなら省略できます"))
    ap.add_argument("--answer", choices=("allow", "deny"), help=T("回答停在畫面上的確認框（結果的 asking）。先問過使用者", "Answer the confirmation prompt Gemini is waiting on (asking in the result). Ask the user first", "画面で止まっている確認（結果の asking）に回答します。先にユーザーに確認してください"))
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


COMMANDS = {"_card": cmd_card, "_owned": cmd_owned, "mcp": cmd_mcp, "connect": cmd_connect, "read": cmd_read, "fetch": cmd_fetch, "init": cmd_init, "jobs": cmd_jobs, "clean": cmd_clean, "release": cmd_release, "pause": cmd_pause, "resume": lambda argv: cmd_pause(argv, False), "status": cmd_status, "wait": cmd_wait, "models": cmd_models, "config": cmd_config, "doctor": cmd_doctor, "guide": cmd_guide, "skill": cmd_skill, "agents-md": cmd_agents_md}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv or "json" in argv or "--output-format=json" in argv
    if sys.platform != "darwin":
        msg = T("目前只支援 macOS", "Only macOS is supported for now", "現在は macOS だけに対応しています")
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
            raise UsageError(T("-c 會沿用上一件的資料夾，不用再給 --folder", "-c reuses the previous job's folder; do not give --folder", "-c は前のジョブのフォルダをそのまま使います。--folder は不要です"))
        if a.job and not a.resume:
            raise UsageError(T("--job 要搭配 -c", "--job needs -c", "--job は -c と一緒に使ってください"))
        from . import core
        if a.resume and a.mode:
            raise UsageError(T("-c 沿用那一件的模式，不用給 --mode", "-c keeps that job's mode; do not give --mode", "-c はそのジョブのモードをそのまま使います。--mode は不要です"))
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
        extra = {} if s is None else {"model": s["model"], "effort": s["effort"], "blank": s["mode"] == "task" and not folder and not attached, "source": s["source"], "chat": s["mode"] == "chat"}
        sys.exit(execute(a, prompt=prompt, attachments=attached, folder=folder, **{"model": a.model, "effort": a.effort, **extra},
                         exclude=a.exclude, include_secrets=a.include_secrets, resume=a.resume, kind=a.kind,
                         given=tuple(n for n in ("model", "effort") if getattr(a, n))))
    except OSError as e:
        from . import core
        main_error(core.sandboxed(e) or UsageError(f"{e.filename or ''}: {e.strerror or e}"), as_json)
    except DeskError as e:
        main_error(e, as_json)
    except Exception as e:
        main_error(internal(e), as_json)


def main_error(e, as_json):
    msg = str(e) + (T(f"。這一件已經送出（件號 {e.job}），用 gemcue wait --job {e.job} 接回，不要重送", f". This job was already sent (ID {e.job}); pick it up with gemcue wait --job {e.job} and do not send it again",
                      f"。このジョブは送信済みです（ID {e.job}）。gemcue wait --job {e.job} で受け取ってください。再送はしないでください") if e.sent and e.job and getattr(e, "reason", None) != "chat_unknown" else "")
    if as_json:
        print(dump({"status": "error", "code": e.code, "error": msg, **({"job": e.job} if e.job else {}), **({"sent": True} if e.sent and e.job else {}), **({"reason": e.reason} if getattr(e, "reason", None) else {})}))
    print(f"[gemcue] {msg}", file=sys.stderr)
    sys.exit(e.code)


if __name__ == "__main__":
    main()
