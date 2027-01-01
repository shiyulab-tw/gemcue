import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from . import __version__
from .errors import T

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
WAIT_DEFAULT = 30
WAIT_MAX = {"gemcue_send": 30, "gemcue_wait": 45, "gemcue_fetch": 30}
FETCH_DEFAULT = 20
QUEUE = 10
GRACE = 120
KILL_AFTER = 30


def gemcue_cmd():
    if os.environ.get("GEMCUE_BIN"):
        return shlex.split(os.environ["GEMCUE_BIN"])
    if sys.executable.endswith(".app/Contents/MacOS/gemcue"):
        return [sys.executable]
    return [sys.executable, "-m", "gemcue"]


def _instructions():
    return T(
        "gemcue 把工作送進這台 Mac 的 Gemini 桌面版，用使用者自己的 Gemini 額度。"
        "gemcue_send 送件；結果 status 是 running 就用 gemcue_wait 接著等，不要重送。結果有 \"sent\": true 也不要重送。"
        "這次呼叫沒拿到結果（逾時、被取消）也不要重送：呼叫 gemcue_wait 不帶 job，會接這個專案最近一件還沒取回的。"
        "code 4 是 Gemini 在等確認，先問使用者，再用 gemcue_wait 帶 answer。code 7 是生圖或檔案留在對話裡：生圖用 gemcue_fetch 存，檔案與音訊請使用者在 Gemini 存。"
        "code 3 先跑 gemcue_doctor，把步驟轉告使用者，不要自己改系統設定。code 6 是沒送出，晚點再送。"
        "每個結果的 next 欄位寫了下一步。不要自己去點或打字到 Gemini。",
        "gemcue sends work to the Gemini desktop app on this Mac, using the user's own Gemini quota. "
        "Use gemcue_send; if the result's status is running, call gemcue_wait, never send again. Never resend when the result has \"sent\": true. "
        "If a call returned no result (timeout or cancelled), do not resend either: call gemcue_wait without job to pick up this project's latest uncollected job. "
        "Code 4: Gemini is asking for confirmation; ask the user, then call gemcue_wait with answer. Code 7: images or files stayed in the chat; save generated images with gemcue_fetch; files and audio must be saved by the user in Gemini. "
        "Code 3: run gemcue_doctor and pass its steps to the user; do not change system settings yourself. Code 6: nothing was sent; try later. "
        "Every result has a next field naming the next step. Never click or type into Gemini yourself.",
        "gemcue は、この Mac の Gemini デスクトップアプリに作業を送ります。使うのはユーザー自身の Gemini の利用枠です。" "gemcue_send で送信し、結果の status が running なら gemcue_wait で待ち続けてください。再送はしないでください。結果に \"sent\": true があるときも再送しないでください。" "呼び出しの結果が返らなかった場合（時間切れ、キャンセル）も再送せず、gemcue_wait を job なしで呼び出すと、このプロジェクトで結果を受け取っていない最新のジョブを引き継ぎます。" "code 4 は Gemini が確認を待っています。先にユーザーに聞いてから、gemcue_wait に answer を付けて呼び出してください。code 7 は画像やファイルがチャットに残っています。生成画像は gemcue_fetch で保存し、ファイルと音声はユーザーに Gemini で保存してもらってください。" "code 3 は gemcue_doctor を実行し、手順をユーザーに伝えてください。システム設定を自分で変更しないでください。code 6 は未送信です。後でもう一度送ってください。" "どの結果にも、次の手順を書いた next があります。Gemini を自分でクリックしたり、入力したりしないでください。")


def _tools():
    def wait(tool, default=WAIT_DEFAULT):
        m = WAIT_MAX[tool]
        return {"type": "integer", "minimum": 1, "maximum": m,
                "description": T(f"這次最多等幾秒，預設 {default}、上限 {m}。還沒好就回 status running，再呼叫 gemcue_wait" if tool != "gemcue_fetch" else f"這次最多花幾秒，預設 {default}、上限 {m}。沒存完就回 left，再呼叫 gemcue_fetch",
                                 f"Seconds to wait this call, default {default}, at most {m}. If not done, returns status running; call gemcue_wait" if tool != "gemcue_fetch" else f"Seconds to spend this call, default {default}, at most {m}. If not finished, returns left; call gemcue_fetch again",
                                 f"今回待つ最大秒数。既定 {default}、上限 {m}。終わらない場合は status running を返すので、gemcue_wait を呼び出してください" if tool != "gemcue_fetch" else f"今回使う最大秒数。既定 {default}、上限 {m}。保存が終わらない場合は left を返すので、gemcue_fetch をもう一度呼び出してください")}
    proj = {"type": "string", "description": T("專案資料夾的絕對路徑。每個專案有自己的 Gemini 對話；沒給就用用戶端宣告的第一個 root",
                                                "Absolute path of the project folder. Each project gets its own Gemini chat; defaults to the client's first root",
                                               "プロジェクトフォルダの絶対パス。プロジェクトごとに専用の Gemini チャットがあります。省略時はクライアントが宣言した最初の root")}
    job = {"type": "string", "description": T("件號（send 結果的 job）", "Job ID (job in the send result)", "ジョブ ID（send の結果の job）")}
    ro = {"readOnlyHint": True, "openWorldHint": False}
    return [
        {"name": "gemcue_send",
         "description": T(
             "把一件工作送給 Gemini 桌面版（使用者自己的 Gemini 額度）並等結果。結果 status 是 running 時呼叫 gemcue_wait，不要重送；有 \"sent\": true 也不要重送。"
             "這次呼叫沒拿到結果（逾時、被取消）也不要重送，呼叫 gemcue_wait 不帶 job，會接這個專案最近一件還沒取回的。"
             "code 4 是 Gemini 在等確認：先問使用者，再用 gemcue_wait 帶 answer。code 7 是生圖或檔案留在對話裡：生圖用 gemcue_fetch 存，檔案與音訊請使用者在 Gemini 存。"
             "code 3 跑 gemcue_doctor；code 6 是沒送出，晚點再送。Gemini 改了原有的檔案時不會寫回原資料夾，改好的在結果的 stage。",
             "Send one job to the Gemini desktop app (the user's own Gemini quota) and wait for the result. If status is running, call gemcue_wait; never send again, and never resend when \"sent\": true. "
             "If this call returned no result (timeout or cancelled), do not resend: call gemcue_wait without job to pick up this project's latest uncollected job. "
             "Code 4: Gemini is asking for confirmation; ask the user, then call gemcue_wait with answer. Code 7: images or files stayed in the chat; save generated images with gemcue_fetch; files and audio must be saved by the user in Gemini. "
             "Code 3: run gemcue_doctor. Code 6: nothing was sent; try later. Changes to existing files are not written back; the changed copies are under stage in the result.",
             "Gemini デスクトップアプリに作業を 1 件送り（ユーザー自身の Gemini の利用枠）、結果を待ちます。status が running なら、再送せずに gemcue_wait を呼び出してください。\"sent\": true のときも再送しないでください。" "呼び出しの結果が返らなかった場合（時間切れ、キャンセル）も再送せず、gemcue_wait を job なしで呼び出すと、このプロジェクトで結果を受け取っていない最新のジョブを引き継ぎます。" "code 4 は Gemini が確認を待っています。先にユーザーに聞いてから、gemcue_wait に answer を付けて呼び出してください。code 7 は画像やファイルがチャットに残っています。生成画像は gemcue_fetch で保存し、ファイルと音声はユーザーに Gemini で保存してもらってください。" "code 3 は gemcue_doctor を実行してください。code 6 は未送信です。後でもう一度送ってください。既存ファイルの変更は元のフォルダに書き戻しません。変更後の複製は結果の stage にあります。"),
         "annotations": {"openWorldHint": True, "destructiveHint": False},
         "inputSchema": {"type": "object", "required": ["prompt"], "properties": {
             "prompt": {"type": "string", "description": T("要 Gemini 做的事。Gemini 看不到你電腦上的檔案，只寫檔名它讀不到：內容寫進來，或放進 files",
                                                                "What Gemini should do. Gemini cannot see files on this computer, so a file name alone is not enough: include the text here or list the file in files",
                                                           "Gemini に頼む内容。Gemini からこのパソコンのファイルは見えず、ファイル名だけでは読めません。内容をここに書くか、files に指定してください")},
             "project_dir": proj,
             "folder": {"type": "string", "description": T("附上這個資料夾（任務模式），相對 project_dir", "Attach this folder (Task mode), relative to project_dir", "添付するフォルダ（タスクモード）。project_dir からの相対パス")},
             "files": {"type": "array", "items": {"type": "string"}, "description": T("附上的檔案，相對 project_dir", "Files to attach, relative to project_dir", "添付するファイル。project_dir からの相対パス")},
             "mode": {"type": "string", "enum": ["task", "chat"], "description": T("任務或對話模式，照使用者的意思；專案有 .gemcue.toml 時可省略", "Task or Chat mode, as the user wants; optional when the project has .gemcue.toml",
                                                                                   "タスクモードかチャットモードか。ユーザーの希望に従ってください。プロジェクトに .gemcue.toml があれば省略できます")},
             "kind": {"type": "string", "enum": ["quick", "long", "code", "edit", "media"], "description": T("哪種工作，決定模型與思考程度", "Kind of work; picks the model and thinking level", "作業の種類。モデルと思考レベルが決まります")},
             "model": {"type": "string", "description": T("模型名稱的一部分，或 fastest、strongest", "Part of a model name, or fastest / strongest", "モデル名の一部、または fastest、strongest")},
             "effort": {"type": "string", "enum": ["low", "medium", "high"]},
             "continue_job": {"type": "string", "description": T("接續這一件的對話（件號）", "Continue this job's conversation (job ID)", "このジョブの会話を続ける（ジョブ ID）")},
             "wait_seconds": wait("gemcue_send")}}},
        {"name": "gemcue_wait",
         "description": T("繼續等一件做完並取回結果，不會重送。Gemini 在等確認（code 4）時，問過使用者再帶 answer。",
                          "Keep waiting for a job and collect its result; never sends again. When Gemini is asking (code 4), ask the user first, then pass answer.",
                          "ジョブが終わるまで続けて待ち、結果を受け取ります。再送はしません。Gemini が確認を待っているとき（code 4）は、先にユーザーに聞いてから answer を付けてください。"),
         "inputSchema": {"type": "object", "properties": {
             "job": job, "project_dir": proj,
             "answer": {"type": "string", "enum": ["allow", "deny"], "description": T("使用者對確認框的回答", "The user's answer to the confirmation prompt", "確認画面に対するユーザーの回答")},
             "wait_seconds": wait("gemcue_wait")}}},
        {"name": "gemcue_read",
         "description": T("讀一件已經取回的回覆，不碰 Gemini。", "Read a collected reply again; does not touch Gemini.", "受け取り済みの応答を読みます。Gemini には触れません。"),
         "inputSchema": {"type": "object", "properties": {"job": job, "project_dir": proj}}, "annotations": ro},
        {"name": "gemcue_fetch",
         "description": T("把留在 Gemini 對話裡的生圖存下來，回檔案路徑；檔案與音訊拿不到，請使用者在 Gemini 存。使用者在用電腦時會等空檔；結果有 left 代表還沒存完，再呼叫一次 gemcue_fetch。",
                          "Save generated images left in the Gemini chat and return their paths; files and audio cannot be fetched and must be saved in Gemini. Waits for a pause while the user is busy; if the result has left, call gemcue_fetch again.",
                          "Gemini のチャットに残った生成画像を保存し、ファイルのパスを返します。ファイルと音声は取得できないため、ユーザーに Gemini で保存してもらってください。ユーザーがパソコンを使用中のときは、手が空くのを待ちます。結果に left があればまだ残っているので、gemcue_fetch をもう一度呼び出してください。"),
         "inputSchema": {"type": "object", "properties": {
             "job": job, "project_dir": proj,
             "dir": {"type": "string", "description": T("存到哪個資料夾，預設是這件的資料夾底下的 gemcue-件號", "Where to save; default gemcue-<job ID> in the job's folder", "保存先のフォルダ。既定はジョブのフォルダの中の gemcue-ジョブID")},
             "wait_seconds": wait("gemcue_fetch", FETCH_DEFAULT)}}},
        {"name": "gemcue_doctor",
         "description": T("檢查能不能用（權限、Gemini 版本、固定對話），只讀。code 3 時把列出的步驟轉告使用者。",
                          "Check whether gemcue can run (permission, Gemini version, reserved chats); read-only. On code 3, pass the listed steps to the user.",
                          "使える状態かどうか（権限、Gemini のバージョン、専用チャット）を確認します。読み取りのみです。code 3 のときは、表示された手順をユーザーに伝えてください。"),
         "inputSchema": {"type": "object", "properties": {}}, "annotations": ro},
    ]


TOOLS = ("gemcue_send", "gemcue_wait", "gemcue_read", "gemcue_fetch", "gemcue_doctor")


def _next(tool, code, res):
    if res.get("reason") == "paused":
        return T("使用者暫停了 gemcue。不要重試，也不要自己恢復，先問使用者", "The user paused gemcue. Do not retry or resume it yourself; ask the user first", "ユーザーが gemcue を一時停止しています。再試行も再開もせず、先にユーザーに確認してください")
    if res.get("reason") == "gemini_not_running":
        return T("請使用者打開 Gemini，打開後再呼叫一次", "Ask the user to open Gemini, then call it again", "ユーザーに Gemini を開いてもらい、その後もう一度呼び出してください")
    if res.get("reason") == "notice_open":
        return T("請使用者在 Gemini 看過 Google 的說明再決定，之後呼叫 gemcue_wait（帶 job）。不要重送", "Ask the user to read Google's notice in Gemini and decide, then call gemcue_wait with job. Do not send again",
                 "ユーザーに Gemini で Google の説明を読んで決めてもらい、その後 gemcue_wait を job 付きで呼び出してください。再送はしないでください")
    if res.get("reason") == "usage_limit":
        return T("把 Gemini 寫的原因（多半有幾點重設）告訴使用者，問他要等，還是換別的 model 重送", "Tell the user the reason Gemini gives (usually when the limit resets) and ask whether to wait or send again with another model",
                 "Gemini が示した理由（多くはリセット時刻）をユーザーに伝え、待つか、別の model で送り直すかを確認してください")
    if res.get("reason") == "history_off":
        return T("請使用者在 Gemini 打開「Gemini 記錄」（步驟在 error），打開後再呼叫一次。不要替他打開", "Ask the user to turn on Gemini History (steps are in error), then call it again. Do not turn it on for them",
                 "ユーザーに Gemini の履歴をオンにしてもらい（手順は error）、その後もう一度呼び出してください。代わりにオンにしないでください")
    if res.get("reason") == "gemini_needs_user":
        return T("請使用者打開 Gemini，處理畫面上的說明、通知或登入，再呼叫一次。不要一直重試", "Ask the user to open Gemini and deal with the notice, message or sign-in on screen, then call this tool again. Do not keep retrying",
                 "ユーザーに Gemini を開いてもらい、表示されているお知らせ・通知・ログイン画面に対応してもらってから、もう一度呼び出してください。繰り返し再試行しないでください")
    if res.get("reason") == "chat_unknown":
        return T("請使用者自己在 Gemini 看這一件的回覆（開頭在 error）。不要重送，也不用再等", "Ask the user to read this reply in Gemini themselves (its first words are in error). Do not send again, and there is no need to keep waiting",
                 "この件の応答は、ユーザーに Gemini で直接確認してもらってください（冒頭は error にあります）。再送も、待ち続ける必要もありません")
    if res.get("reason") == "nothing_pending":
        return T("沒有件可收。剛才的 gemcue_send 如果被中斷，就是沒有送出，可以重新呼叫", "Nothing to collect. If gemcue_send was just interrupted, it was not sent; you can call it again",
                 "受け取るジョブはありません。直前の gemcue_send が中断された場合は送信されていないため、もう一度呼び出して構いません")
    if tool == "gemcue_send" and (code >= 128 or code < 0) and not res.get("job"):
        return T("先呼叫 gemcue_wait（不帶 job）看有沒有送出，不要直接重送", "First call gemcue_wait without job to see whether it was sent; do not send again right away", "先に gemcue_wait を job なしで呼び出して送信済みかどうかを確認してください。すぐに再送はしないでください")
    if res.get("status") == "running" or code == 124 or code >= 128 or code < 0 or (code == 1 and res.get("sent")):
        return T("呼叫 gemcue_wait（帶 job），不要重送", "Call gemcue_wait with job; do not send again", "再送せず、gemcue_wait を job 付きで呼び出してください")
    if code == 4:
        return T("先問使用者，再呼叫 gemcue_wait 帶 answer", "Ask the user, then call gemcue_wait with answer", "先にユーザーに確認し、gemcue_wait に answer を付けて呼び出してください")
    if code == 7:
        return T("生圖呼叫 gemcue_fetch（帶 job）存；檔案與音訊請使用者在 Gemini 存", "Save generated images by calling gemcue_fetch with job; files and audio must be saved by the user in Gemini",
                 "生成画像は gemcue_fetch を job 付きで呼び出して保存してください。ファイルと音声は、ユーザーに Gemini で保存してもらってください")
    if res.get("reason") == "gemini_failed":
        return T("Gemini 那邊出錯中斷，照原本的內容再呼叫一次 gemcue_send。連續兩次都這樣就停下來告訴使用者", "Gemini failed on its side. Call gemcue_send again with the same content; if it happens twice in a row, stop and tell the user",
                 "Gemini 側でエラーになりました。同じ内容で gemcue_send をもう一度呼び出してください。2 回続いたら中止し、ユーザーに伝えてください")
    if code == 8:
        return T("這不是答案。換一個 model 或改用 mode task 再送一次；會多用一次額度，使用者沒交代就先問他", "This is not an answer. Send it again with another model or with mode task; it uses more quota, so check with the user unless they already said to",
                 "これは回答ではありません。別の model か mode task でもう一度送ってください。利用枠をもう一度使うため、ユーザーの指示がなければ先に確認してください")
    if res.get("reason") == "no_spare_chat":
        return T("純文字就改用 mode chat 再送，文字檔的內容寫進 prompt 或放進 files；要附資料夾、圖片、影音或 PDF，先問使用者要不要多建一個固定對話（指令在 error）", "For text only, send again with mode chat and put the text in prompt or the text file in files; to attach a folder, images, audio, video or PDFs, ask the user whether to add a reserved chat (command in error)",
                 "テキストだけなら mode chat でもう一度送り、内容は prompt に書くか、テキストファイルを files に指定してください。フォルダ・画像・音声・動画・PDF を添付する場合は、専用チャットを追加してよいか先にユーザーに確認してください（コマンドは error にあります）")
    if code == 3:
        return T("呼叫 gemcue_doctor，把步驟轉告使用者" if tool != "gemcue_doctor" else "把列出的步驟轉告使用者，做完再試", "Call gemcue_doctor and pass its steps to the user" if tool != "gemcue_doctor" else "Pass the listed steps to the user, then try again",
                 "gemcue_doctor を呼び出し、手順をユーザーに伝えてください" if tool != "gemcue_doctor" else "表示された手順をユーザーに伝え、終わってからもう一度試してください")
    if code == 6:
        return T("沒送出，晚點再呼叫一次", "Nothing was sent; call it again later", "未送信です。後でもう一度呼び出してください") if tool == "gemcue_send" else T("晚點再呼叫一次", "Call it again later", "後でもう一度呼び出してください")
    if tool == "gemcue_fetch" and res.get("left"):
        return T("呼叫 gemcue_fetch 接著存", "Call gemcue_fetch again to continue", "gemcue_fetch をもう一度呼び出して続けてください")
    if code == 0:
        return T("完成", "Done", "完了")
    return T("看 error，修正參數或告訴使用者", "Read error; fix the arguments or tell the user", "error を読み、引数を直すかユーザーに伝えてください")


def _argv(tool, a):
    if not isinstance(a, dict):
        raise ValueError(T("arguments 要是物件", "arguments must be an object", "arguments はオブジェクトにしてください"))
    if tool not in TOOLS:
        raise KeyError(tool)
    w = max(1, min(int(a.get("wait_seconds") or (FETCH_DEFAULT if tool == "gemcue_fetch" else WAIT_DEFAULT)), WAIT_MAX.get(tool, 30)))
    if tool == "gemcue_send":
        if not a.get("prompt"):
            raise ValueError(T("缺少 prompt", "prompt is required", "prompt は必須です"))
        v = ["-p", a["prompt"], "--json", "-q", "--no-apply", "--timeout", str(w), "--queue", str(QUEUE), "--lock-wait", "0"]
        if a.get("continue_job"):
            v += ["-c", "--job", a["continue_job"]]
        for k, flag in (("folder", "--folder"), ("mode", "--mode"), ("kind", "--for"), ("model", "--model"), ("effort", "--effort")):
            if a.get(k):
                v += [flag, str(a[k])]
        for f in a.get("files") or []:
            v += ["--file", str(f)]
        return v, w
    if tool == "gemcue_wait":
        v = ["wait", "--json", "-q", "--no-apply", "--timeout", str(w), "--queue", str(QUEUE), "--lock-wait", "0"]
        if a.get("job"):
            v += ["--job", a["job"]]
        if a.get("answer"):
            v += ["--answer", a["answer"]]
        return v, w
    if tool == "gemcue_read":
        return ["read", "--json"] + (["--job", a["job"]] if a.get("job") else []), 30
    if tool == "gemcue_fetch":
        v = ["fetch", "--json", "-q", "--queue", str(w), "--budget", str(w)] + (["--job", a["job"]] if a.get("job") else [])
        return v + (["--dir", a["dir"]] if a.get("dir") else []), w
    return ["doctor", "--json"], 30


def run_gemcue(argv, cwd, limit=None):
    env = {**os.environ, "GEMCUE_HERE_ONLY": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.Popen(gemcue_cmd() + argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace", env=env)
    try:
        out, err = p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        p.send_signal(signal.SIGTERM)
        try:
            out, err = p.communicate(timeout=KILL_AFTER)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
    try:
        res = json.loads(out)
    except ValueError:
        res = None
    if not isinstance(res, dict) or "status" not in res:
        res = {"status": "error", "code": p.returncode or 1, "error": (err or out).strip()[-2000:] or T("gemcue 沒有輸出", "gemcue printed nothing", "gemcue から出力がありませんでした")}
    return p.returncode, res


def _path_of(uri):
    u = urlparse(uri)
    return url2pathname(u.path) if u.scheme == "file" else None


class Server:
    def __init__(self, out, run=run_gemcue, workers=8):
        self.out, self.run = out, run
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.version = VERSIONS[0]
        self.roots, self.roots_ready = None, threading.Event()
        self.client_roots = False
        self.cancelled, self.seq = set(), 0

    def write(self, msg):
        line = json.dumps(msg, ensure_ascii=False)
        with self.lock:
            self.out.write(line + "\n")
            self.out.flush()

    def reply(self, rid, result=None, error=None):
        if rid in self.cancelled:
            self.cancelled.discard(rid)
            return
        self.write({"jsonrpc": "2.0", "id": rid, **({"error": error} if error else {"result": result})})

    def ask_roots(self):
        self.seq += 1
        self.write({"jsonrpc": "2.0", "id": f"gemcue-roots-{self.seq}", "method": "roots/list"})

    def handle(self, line):
        line = line.strip()
        if not line:
            return
        try:
            m = json.loads(line)
        except ValueError:
            return self.write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        if not isinstance(m, dict):
            return self.write({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
        method, rid = m.get("method"), m.get("id")
        if method is None:
            if str(rid).startswith("gemcue-roots-"):
                roots = ((m.get("result") or {}).get("roots")) or []
                self.roots = [p for p in (_path_of(r.get("uri", "")) for r in roots) if p]
                self.roots_ready.set()
            return
        if "id" not in m:
            if method == "notifications/initialized" and self.client_roots:
                self.ask_roots()
            elif method == "notifications/roots/list_changed":
                self.roots_ready.clear()
                self.ask_roots()
            elif method == "notifications/cancelled":
                self.cancelled.add((m.get("params") or {}).get("requestId"))
            return
        p = m.get("params")
        p = p if isinstance(p, dict) else {}
        if method == "initialize":
            want = p.get("protocolVersion")
            self.version = want if want in VERSIONS else VERSIONS[0]
            self.client_roots = "roots" in (p.get("capabilities") or {})
            return self.reply(rid, {"protocolVersion": self.version, "capabilities": {"tools": {"listChanged": False}},
                                    "serverInfo": {"name": "gemcue", "version": __version__}, "instructions": _instructions()})
        if method == "ping":
            return self.reply(rid, {})
        if method == "tools/list":
            return self.reply(rid, {"tools": _tools()})
        if method == "tools/call":
            self.pool.submit(self.call, rid, p)
            return
        self.reply(rid, error={"code": -32601, "message": f"Method not found: {method}"})

    def project(self, a):
        d = a.get("project_dir")
        if not d and self.client_roots:
            self.roots_ready.wait(3)
            d = (self.roots or [None])[0]
        if not d:
            raise ValueError(T("請給 project_dir（專案資料夾的絕對路徑）。每個專案有自己的 Gemini 對話，不能默默用家目錄",
                               "Pass project_dir (absolute path of the project folder). Each project has its own Gemini chat; the home folder is never assumed",
                               "project_dir（プロジェクトフォルダの絶対パス）を指定してください。プロジェクトごとに専用の Gemini チャットがあり、ホームフォルダを自動で使うことはありません"))
        d = Path(d).expanduser()
        if not d.is_absolute() or not d.is_dir():
            raise ValueError(T(f"project_dir 不是存在的絕對路徑：{d}", f"project_dir is not an existing absolute path: {d}", f"project_dir は存在する絶対パスではありません：{d}"))
        return str(d)

    def progress(self, token, stop, total):
        t0 = time.monotonic()
        while not stop.wait(10):
            self.write({"jsonrpc": "2.0", "method": "notifications/progress",
                        "params": {"progressToken": token, "progress": int(time.monotonic() - t0), "total": total}})

    def call(self, rid, p):
        try:
            self._call(rid, p)
        except Exception as e:
            self.reply(rid, self.result({"status": "error", "code": 1, "error": f"{type(e).__name__}: {e}"}, True, None))

    def _call(self, rid, p):
        name, a = p.get("name"), p.get("arguments") or {}
        try:
            argv, w = _argv(name, a)
            cwd = self.project(a) if name != "gemcue_doctor" else os.getcwd()
        except KeyError:
            return self.reply(rid, error={"code": -32602, "message": f"Unknown tool: {name}"})
        except (ValueError, TypeError) as e:
            return self.reply(rid, self.result({"status": "error", "code": 2, "error": str(e)}, True, name))
        stop = threading.Event()
        token = (p.get("_meta") or {}).get("progressToken")
        if token is not None:
            threading.Thread(target=self.progress, args=(token, stop, w), daemon=True).start()
        try:
            code, res = self.run(argv, cwd, w + QUEUE + GRACE)
        except OSError as e:
            code, res = 1, {"status": "error", "code": 1, "error": str(e)}
        finally:
            stop.set()
        if code == 124 and res.get("job"):
            res["status"] = "running"
        res.setdefault("code", code)
        res["next"] = _next(name, code, res)
        self.reply(rid, self.result(res, res["status"] != "running" and code not in (0, 4, 7), name))

    def result(self, res, is_error, name):
        r = {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}], "isError": bool(is_error)}
        if self.version >= "2025-06-18":
            r["structuredContent"] = res
        return r

    def serve(self, lines):
        for line in lines:
            self.handle(line)
        self.pool.shutdown(wait=True)


def config_snippets(cmd):
    js = lambda o: json.dumps(o, ensure_ascii=False, indent=2)
    std = {"mcpServers": {"gemcue": {"command": cmd, "args": ["mcp"]}}}
    toml = f'[mcp_servers.gemcue]\ncommand = "{cmd}"\nargs = ["mcp"]'
    return [
        ("Claude Code", f"claude mcp add gemcue -- {cmd} mcp"),
        ("Claude Desktop  ~/Library/Application Support/Claude/claude_desktop_config.json", js(std)),
        ("Grok Build  .cursor/mcp.json", js(std)),
        ("Gemini CLI  ~/.gemini/settings.json", js(std)),
        ("Antigravity  ~/.gemini/config/mcp_config.json", js(std)),
        ("Codex  ~/.codex/config.toml", toml),
        ("Grok Build  ~/.grok/config.toml", toml),
        ("GitHub Copilot CLI  ~/.copilot/mcp-config.json", js({"mcpServers": {"gemcue": {"type": "local", "command": cmd, "args": ["mcp"], "tools": ["*"]}}})),
        ("VS Code  .vscode/mcp.json", js({"servers": {"gemcue": {"type": "stdio", "command": cmd, "args": ["mcp"]}}})),
        ("opencode  opencode.json", js({"mcp": {"gemcue": {"type": "local", "command": [cmd, "mcp"], "enabled": True}}})),
    ]


def main(argv):
    import argparse
    from .cli import Parser
    ap = Parser(prog="gemcue mcp", description=T(
        "以 MCP 伺服器執行（stdio），讓任何支援 MCP 的 agent 叫得動 gemcue。工具：gemcue_send、gemcue_wait、gemcue_read、gemcue_fetch、gemcue_doctor。加 --print-config 印出各家的設定片段",
        "Run as an MCP server (stdio) so any MCP-capable agent can use gemcue. Tools: gemcue_send, gemcue_wait, gemcue_read, gemcue_fetch, gemcue_doctor. Add --print-config to print setup snippets for each client",
        "MCP サーバー（stdio）として実行し、MCP に対応したエージェントから gemcue を使えるようにします。ツール：gemcue_send、gemcue_wait、gemcue_read、gemcue_fetch、gemcue_doctor。--print-config を付けると各クライアントの設定例を表示します"))
    ap.add_argument("--print-config", action="store_true", help=T("印出各家用戶端的設定片段，不寫檔", "Print setup snippets for each client; writes nothing", "各クライアントの設定例を表示します。書き込みはしません"))
    ap.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    for f in (sys.stdin, sys.stdout):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8")
    if a.print_config:
        cmd = shutil.which("gemcue")
        if not cmd:
            print(T("[gemcue] PATH 裡找不到 gemcue，下面先寫 gemcue；圖形介面的用戶端（Claude Desktop、Grok Build）一定要換成絕對路徑",
                    "[gemcue] gemcue is not on PATH, so the snippets say gemcue; GUI clients (Claude Desktop, Grok Build) need the absolute path",
                    "[gemcue] gemcue が PATH にないため、設定例には gemcue と書いています。GUI クライアント（Claude Desktop、Grok Build）では絶対パスが必要です"), file=sys.stderr)
            cmd = "gemcue"
        snips = config_snippets(cmd)
        if a.json:
            from .cli import dump
            print(dump({"status": "ok", "command": cmd, "clients": {k: v for k, v in snips}}, indent=2))
        else:
            print("\n\n".join(f"# {k}\n{v}" for k, v in snips))
        return 0
    Server(sys.stdout).serve(sys.stdin)
    return 0
