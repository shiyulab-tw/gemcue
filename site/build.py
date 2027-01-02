import html
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "src"))
from gemcue import __version__
from gemcue.words import pieces

REPO = "https://github.com/shiyulab-tw/gemcue"
VIDEO = "https://gemcue.shiyulab.com/"
GET = f"uv tool install git+{REPO}@v{__version__}"
SITE = "https://shiyulab-tw.github.io/gemcue/"
DEFAULT = "gemcue config default --mode chat --model strongest --effort medium"
FONTS = {"zh-Hant": "Noto+Sans+TC", "en": "Noto+Sans", "ja": "Noto+Sans+JP"}
LANGS = [("zh-Hant", "", "繁體中文", "docs/manual.md"), ("en", "en/", "English", "docs/manual.en.md"), ("ja", "ja/", "日本語", "docs/manual.ja.md")]

TEXT = {
    "zh-Hant": {
        "title": "gemcue：把任務交給 Mac 上的 Gemini 桌面版",
        "docs": "文件",
        "h1": "把任務交給 Mac 上的 Gemini 桌面版，做完自動回傳結果。",
        "sub": "用你原本的 Gemini 帳號，不需要 API 金鑰。Claude Code、Codex，以及其他能執行指令的 agent 都可以使用。",
        "copy": ("複製", "已複製"),
        "get": ("下載安裝檔", "或用 uv 安裝"),
        "need": "需要 Apple 晶片的 Mac（macOS 15 以上）與已登入的 Gemini 桌面版。",
        "video": ('30 秒看完怎麼用', 'agent 一次送出四件工作，Gemini 在背景做，你繼續寫程式。',
                  [('改介面文案', '把技術用語換成使用者看得懂的說法'), ('翻譯', '同一份介面文字翻成英文和日文'), ('看截圖', '指出畫面該改的地方，存成檔案'), ('做圖', '生成照片，再用 `gemcue fetch` 存進專案')],
                  '示意畫面，等待時間有縮短。有聲音和字幕。', 'gemcue 使用示範影片，33 秒'),
        "demo_label": "示範：送出一份文案，取回三項修改建議",
        "demo": ('gemcue -p "審這份文案，指出不自然的句子" --file 文案.md',
                 "[gemcue] 這一件用：對話模式、模型 strongest、思考程度 medium（全機預設）",
                 "[gemcue] 已送出任務 5ffcf2，等 Gemini 回覆",
                 ["1. 「進行優化」改成「改善」，讀起來比較自然。",
                  "2. 第三段前後兩句意思重複，可以刪掉後一句。",
                  "3. 「針對這個問題進行處理」太繞，直接寫「處理這個問題」。"]),
        "files": ("取回的不只是文字",
                  "Gemini 寫的檔案會放回你的資料夾，生成的圖片用 `gemcue fetch` 儲存。agent 取得的是檔案路徑，可以直接接續使用。",
                  "~/專案/",
                  [("security.md", "Gemini 寫的報告"), ("gemcue-5ffcf2/image-1.jpeg", "Gemini 生成的圖片，原尺寸 2720×1530")]),
        "how": [("背景執行，不搶視窗", "送出工作時，Gemini 會留在背景，不會切到前景，你可以繼續使用其他 App，切換模型與思考程度也一樣。只有在對話模式附圖片時，Gemini 視窗會浮到最前面約 1 秒再回到原位，選檔視窗會出現幾秒，期間會短暫佔用鍵盤；圖片預設使用任務模式，不會出現視窗。你正在使用 Gemini 或螢幕鎖定時，新工作會排隊，預設最多等 15 分鐘，鎖定時最多 12 小時，超過就不送出。"),
                ("多個 agent 同時執行", "送出、查看進度和取回結果時輪流操作 Gemini，每次幾秒，其他時間都能同時進行。附加資料夾、圖片、影音或 PDF 的工作使用專用對話，每個專案各自分開，預設共 3 個，可以再增加。"),
                ("只交複本，不動原檔", "檔案會先複製到 `~/Gemcue`，gemcue 只把複本交給 Gemini。`.env`、私鑰這類檔案預設不送。原有檔案只有加上 `--for edit` 或 `--apply` 才會寫回。")],
        "cmds": ("一行指令", "可以審文案、讀取圖片、掃描整個專案、改寫檔案，以及生成圖片。所有指令都支援 `--json`，以固定結構輸出，方便 agent 直接解析。",
                 [('gemcue -p "這張海報有沒有錯字" --file 海報.png', "檢查圖片裡的錯字"),
                  ('gemcue -p "做資安掃描，結果存成 security.md" --folder ./專案', "報告寫進資料夾"),
                  ('gemcue -p "把登入頁的錯字改掉" --folder ./專案 --for edit', "直接修改你的檔案"),
                  ('gemcue -p "幫這個 App 取 5 個名字"', "純文字對話")]),
        "menu": ("從選單列查看與暫停", "用安裝檔安裝後，選單列會有 gemcue 圖示，不會出現在 Dock。點選圖示可以查看進行中的工作，Gemini 沒有開啟或權限被關掉時也會提醒。",
                 ("閒置", "工作中", "已暫停", "需要處理"), ("card-zh.png", "選單列小卡：兩件工作進行中，一件排隊，下方是暫停送件按鈕"),
                 [("隨時暫停", "「暫停送件」會停止送出所有 agent 的新工作，已經送出的工作仍會完成，結果也會取回。暫停會持續到選擇「恢復送件」為止。"),
                  ("只顯示專案名稱", "小卡顯示進行中與排隊的件數，最多列出 3 件的專案名稱，不顯示內容。"),
                  ("登入時自動開啟", "在圖示上按右鍵設定。不需要圖示時也從這裡結束，不影響送件。"),
                  ("使用 uv 安裝時", "沒有圖示，改用 `gemcue pause`、`gemcue resume`、`gemcue status`。")]),
        "agents": ("其他連接方式", "agent 不支援 skill 時，選下面一種。",
                   [("讀 AGENTS.md", "其他會讀取 AGENTS.md 的 agent。在專案中執行。", "gemcue agents-md --write"),
                    ("支援 MCP", "印出各家 agent 的設定片段，把對應的那段貼進去。", "gemcue mcp --print-config"),
                    ("其他 agent", "能執行指令即可使用。請先讓它讀完整的使用規則。", "gemcue guide")]),
        "install": ("安裝步驟", "用安裝檔安裝，裝完 gemcue 會自動開啟並帶你設定，不需要終端機。uv 版照同樣的順序執行指令。",
                    [("安裝", f"[下載安裝檔]({REPO}/releases/latest)並打開，雙擊裡面的安裝檔後依畫面安裝，裝完 gemcue 會自動開啟，選單列出現圖示。不需要另外安裝 Python 或 uv。也可以用 uv 執行下面這一行安裝，需要 git，沒有選單列圖示。", GET),
                     ("開啟權限", "安裝檔版會直接打開系統設定的「裝置控制和資料取用」那一頁（較早的 macOS 叫「輔助使用」）並浮出權限小卡，把清單裡 gemcue 的開關打開，小卡就自動關閉。uv 版執行下面這一行，打開同一頁後，開啟執行指令的 App。", "gemcue init"),
                     ("開啟 Gemini 並建立對話", "安裝檔版按「開啟 Gemini」登入，還沒安裝就按「下載 Gemini」。需要時點一下 Gemini 的視窗，gemcue 會建立 3 個專用對話，並代為按下存取 `~/Gemcue` 的「允許」。uv 版請先開啟並登入 Gemini，這些工作由 `init` 完成。", ""),
                     ("套用建議設定", "安裝檔版按「使用建議設定」，uv 版執行下面這一行：一般對話、最強模型、中等思考。免費帳號無法自選模型，由 Gemini 自動決定；安裝檔版設定時會自動存好，uv 版仍要執行一次。", DEFAULT),
                     ("接上你的 agent", "安裝檔版會自動接好。uv 版請執行以下指令。之後在 Claude Code、GitHub Copilot、Antigravity、Grok Build（原 Cursor）、opencode、Codex 開新對話即可使用 gemcue，所有專案都適用。", "gemcue connect")],
                    ["安裝檔版中途關掉，點選單列圖示，按小卡上的主按鈕，就會回到還沒完成的步驟。",
                     "uv 版不在電腦前時，可以改用 `gemcue init --when-idle`。電腦閒置滿 5 分鐘後會自動完成第 3 步，結束後切回原本的視窗。途中只要使用鍵盤或滑鼠，做完目前這一步就會停止，等下次閒置再繼續。",
                     "任何步驟失敗時，都會列出原因。執行 `gemcue doctor` 可以隨時重新檢查。"]),
        "foot": "由 ShiyuLab 獨立開發。Gemini 是 Google LLC 的商標。",
    },
    "en": {
        "title": "gemcue: hand work to the Gemini desktop app on your Mac",
        "docs": "Docs",
        "h1": "Hand a task to the Gemini desktop app on your Mac. Get the result back automatically.",
        "sub": "It uses the Gemini account you already have. No API key. Works with Claude Code, Codex, or any agent that can run a command.",
        "copy": ("Copy", "Copied"),
        "get": ("Download the installer", "or install with uv"),
        "need": "Needs an Apple silicon Mac (macOS 15 or later) and the Gemini desktop app, signed in.",
        "video": ('See it in 30 seconds', 'Your agent sends four jobs at once. Gemini works in the background while you keep coding.',
                  [('UI copy', 'Turn technical wording into plain language'), ('Translations', 'Translate the same UI text into Spanish and Japanese'), ('UI review', 'Point out what needs fixing and save the feedback as a file'), ('Image', 'Generate a photo, then save it to your project with `gemcue fetch`')],
                  'Simulated UI. Wait times shortened. Includes audio and captions.', 'gemcue demo video, 33 seconds'),
        "demo_label": "Demo: send a draft, get three edits back",
        "demo": ('gemcue -p "Point out the awkward sentences" --file copy.md',
                 "[gemcue] This job uses: Chat mode, model strongest, thinking level medium (machine default)",
                 "[gemcue] Sent job 5ffcf2; waiting for Gemini's reply",
                 ['1. "Perform an optimization of" reads better as "improve".',
                  "2. The last two sentences of paragraph 3 say the same thing. Cut one.",
                  '3. "In order to be able to" is just "to".']),
        "files": ("More than text comes back",
                  "Files Gemini writes go back into your folder. Images it generates are saved with `gemcue fetch`. Your agent gets file paths and can carry on from there.",
                  "~/project/",
                  [("security.md", "the report Gemini wrote"), ("gemcue-5ffcf2/image-1.jpeg", "the image Gemini made, full size 2720×1530")]),
        "how": [("Runs behind your windows", "Gemini stays in the background while jobs are sent, so you can keep working in other apps, even when switching the model or thinking level. Only when attaching images in Chat mode does Gemini's window come to the top for about a second before going back; the file picker appears for a few seconds and gemcue briefly borrows the keyboard. Images use Task mode by default, which shows no window. If you are using Gemini or the screen is locked, new jobs wait in line, by default up to 15 minutes, or 12 hours while locked, and are not sent after that."),
                ("Several agents at once", "Jobs take turns for a few seconds to send, check progress and collect. The rest runs in parallel. Jobs with a folder, image, audio, video or PDF use reserved chats. Each project has its own; there are 3 by default, and you can add more."),
                ("Gemini gets copies", "Files are copied to `~/Gemcue` first, and gemcue hands Gemini only the copies. Files such as `.env` and private keys are held back by default. Existing files change only with `--for edit` or `--apply`.")],
        "cmds": ("One command", "Review copy, read images, scan a whole project, rewrite files, generate images. Every command accepts `--json` and returns a fixed structure your agent can parse.",
                 [('gemcue -p "Any typos in this poster?" --file poster.png', "Read an image"),
                  ('gemcue -p "Run a security review and save it as security.md" --folder ./project', "Report lands in the folder"),
                  ('gemcue -p "Fix the typos on the login page" --folder ./project --for edit', "Edits your files"),
                  ('gemcue -p "Suggest 5 names for this app"', "Text-only chat")]),
        "menu": ("Check and pause from the menu bar", "The installer adds a gemcue icon to the menu bar, not the Dock. Click it to see running jobs. It also tells you when Gemini is closed or permission is off.",
                 ("Idle", "Working", "Paused", "Needs attention"), ("card-en.png", "Menu bar card: two jobs in progress, one queued, with a Pause button below"),
                 [("Pause any time", "Pause blocks new jobs from every agent. Jobs already sent still finish and are collected. The pause lasts until you choose Resume."),
                  ("Project names only", "The card shows how many jobs are running and queued and lists up to 3 by project name. What was sent is never shown."),
                  ("Open at Login", "Right-click the icon to set it. Quit gemcue from the same menu when you do not need the icon; sending jobs is not affected."),
                  ("Installed with uv", "There is no icon. Use `gemcue pause`, `gemcue resume` and `gemcue status` instead.")]),
        "agents": ("Without skills", "If your agent does not support skills, pick one of these.",
                   [("Reads AGENTS.md", "Any other agent that reads AGENTS.md. Run it in the project folder.", "gemcue agents-md --write"),
                    ("Supports MCP", "Prints a settings snippet for each agent. Paste in the one you need.", "gemcue mcp --print-config"),
                    ("Any other agent", "All it needs is the ability to run commands. Have it read the full rules first.", "gemcue guide")]),
        "install": ("Install", "With the installer, gemcue opens by itself and walks you through setup, with no Terminal. With uv, run the commands in the same order.",
                    [("Install", f"[Download the installer]({REPO}/releases/latest), open it, double-click the installer inside and follow the steps. gemcue then opens by itself and its icon appears in the menu bar. No Python or uv needed. Or install with uv using the line below: it needs git and has no menu bar icon.", GET),
                     ("Turn on access", "The installer version opens the Device Control and Data Access page in System Settings (Accessibility on earlier macOS versions) with a small permission card. Turn on gemcue in the list and the card closes. With uv, run the command below, then enable the app you run commands from on the same page.", "gemcue init"),
                     ("Open Gemini and set up chats", "In the installer version, click Open Gemini and sign in, or Download Gemini if it is not installed. Click the Gemini window when asked; gemcue creates 3 reserved chats and clicks Allow for `~/Gemcue`. With uv, open Gemini and sign in first; `init` then does the same.", ""),
                     ("Apply the suggested settings", "In the installer version, click Use Suggested Settings. With uv, run the command below. Both default to a regular chat, the strongest model and medium thinking. On free accounts, Gemini picks the model; the installer version saves that setting during setup, while with uv you still run the command once.", DEFAULT),
                     ("Connect your agents", "The installer version does this for you. With uv, run the command below. New chats in Claude Code, GitHub Copilot, Antigravity, Grok Build (formerly Cursor), opencode and Codex can then use gemcue in every project.", "gemcue connect")],
                    ["Stopped halfway in the installer version? Click the menu bar icon and press the main button on the card to carry on from the first unfinished step.",
                     "With uv and away from the computer? Run `gemcue init --when-idle`. After 5 minutes of inactivity it completes step 3 automatically and returns to your previous window. If you use the keyboard or mouse, it stops after the current step and resumes the next time your Mac is idle.",
                     "When a step fails, gemcue tells you what is wrong. Run `gemcue doctor` any time to check again."]),
        "foot": "Developed independently by ShiyuLab. Gemini is a trademark of Google LLC.",
    },
    "ja": {
        "title": "gemcue：Mac の Gemini デスクトップアプリに作業を任せる",
        "docs": "ドキュメント",
        "h1": "Mac の Gemini デスクトップアプリに作業を任せ、結果を自動で受け取る。",
        "sub": "いつもの Gemini アカウントをそのまま使います。API キーは不要です。Claude Code、Codex のほか、コマンドを実行できるエージェントなら、どれでも使えます。",
        "copy": ("コピー", "コピー済み"),
        "get": ("インストーラをダウンロード", "または uv でインストール"),
        "need": "Apple シリコン搭載の Mac（macOS 15 以降）と、ログイン済みの Gemini デスクトップアプリが必要です。",
        "video": ('30 秒でわかる使い方', 'エージェントが 4 件のタスクをまとめて送信。Gemini がバックグラウンドで処理している間も、開発を続けられます。',
                  [('文言修正', '専門用語をユーザーに伝わる表現に直す'), ('翻訳', '同じ UI テキストを英語と繁体字中国語に'), ('UI レビュー', '直すべき点を挙げてファイルに保存'), ('画像生成', '写真を生成してから、`gemcue fetch` でプロジェクトに保存')],
                  '画面はイメージです。待ち時間は短縮しています。音声・字幕付きです。', 'gemcue の使い方動画、33 秒'),
        "demo_label": "デモ：原稿を送り、修正案を 3 つ受け取る",
        "demo": ('gemcue -p "この文章の不自然な箇所を指摘して" --file copy.md',
                 "[gemcue] このジョブの設定：チャットモード、モデル strongest、思考レベル medium（このマシンの既定）",
                 "[gemcue] ジョブ 5ffcf2 を送信しました。Gemini の応答を待っています",
                 ["1. 「最適化を行う」は「改善する」のほうが自然です。",
                  "2. 第 3 段落の最後の 2 文は同じ内容です。片方を削れます。",
                  "3. 「確認を行うことができます」は「確認できます」で足ります。"]),
        "files": ("テキスト以外も受け取れます",
                  "Gemini が作成したファイルは、元のフォルダに戻ります。生成した画像は `gemcue fetch` で保存できます。エージェントにはファイルのパスが渡るので、そのまま次の作業に使えます。",
                  "~/project/",
                  [("security.md", "Gemini が作成したレポート"), ("gemcue-5ffcf2/image-1.jpeg", "Gemini が生成した画像。元のサイズ 2720×1530")]),
        "how": [("バックグラウンドで動く", "作業を送っても Gemini はバックグラウンドにとどまるため、ほかのアプリをそのまま使えます。モデルや思考レベルの切り替え中も同じです。チャットモードで画像を添付するときだけ、Gemini のウインドウが約 1 秒最前面に出て元の位置に戻ります。ファイル選択ウインドウが数秒表示され、その間キーボードを一瞬借ります。画像は標準でタスクモードを使い、ウインドウは出ません。Gemini を使っている間や画面のロック中は、新しい作業は順番を待ちます。標準では最長 15 分、ロック中は最長 12 時間で、超えると送りません。"),
                ("複数のエージェントを同時に", "送信、進行状況の確認、受け取りのときに、数秒ずつ順番に Gemini を操作します。それ以外は並行して進みます。フォルダ、画像、音声、動画、PDF を付けた作業は専用のチャットを使います。プロジェクトごとに分かれ、標準は 3 つで、あとから追加できます。"),
                ("渡すのはコピーだけ", "ファイルは先に `~/Gemcue` へコピーし、gemcue はコピーだけを Gemini に渡します。`.env` や秘密鍵などは標準では送りません。既存のファイルに反映するのは `--for edit` か `--apply` を付けたときだけです。")],
        "cmds": ("コマンドは 1 行", "文章の確認、画像の読み取り、プロジェクト全体の点検、ファイルの書き換え、画像の生成ができます。すべてのコマンドが `--json` に対応し、決まった形式で返すので、エージェントがそのまま読み取れます。",
                 [('gemcue -p "このポスターに誤字はある？" --file poster.png', "画像の誤字を探す"),
                  ('gemcue -p "セキュリティを確認して security.md に保存して" --folder ./project', "レポートをフォルダに保存"),
                  ('gemcue -p "ログイン画面の誤字を直して" --folder ./project --for edit', "ファイルを直接修正"),
                  ('gemcue -p "このアプリの名前を 5 つ考えて"', "テキストだけのチャット")]),
        "menu": ("メニューバーから操作する", "インストーラを使うと、メニューバーに gemcue のアイコンが追加されます。Dock には表示されません。クリックすると進行中の作業を確認できます。Gemini が開いていないときや許可がオフのときも、ここに表示されます。",
                 ("待機中", "作業中", "一時停止中", "対応が必要"), ("card-ja.png", "メニューバーのカード：2 件が進行中、1 件が順番待ち。下に「送信を一時停止」ボタン"),
                 [("いつでも一時停止", "「送信を一時停止」を選ぶと、すべてのエージェントからの新しい作業を止めます。送信済みの作業は最後まで進み、結果も受け取ります。一時停止は「送信を再開」を選ぶまで続きます。"),
                  ("表示はプロジェクト名だけ", "進行中と順番待ちの件数と、最大 3 件のプロジェクト名を表示します。送った内容は表示しません。"),
                  ("ログイン時に開く", "アイコンを右クリックして設定します。アイコンが不要なときは同じメニューから終了できます。送信には影響しません。"),
                  ("uv を使った場合", "アイコンはありません。代わりに `gemcue pause`、`gemcue resume`、`gemcue status` を使ってください。")]),
        "agents": ("スキルを使わない場合", "スキルに対応していないエージェントでは、次のどれか 1 つを選んでください。",
                   [("AGENTS.md を読む", "AGENTS.md を読むその他のエージェント。プロジェクト内で実行します。", "gemcue agents-md --write"),
                    ("MCP に対応", "エージェントごとの設定例を表示します。該当する部分を貼り付けてください。", "gemcue mcp --print-config"),
                    ("その他のエージェント", "コマンドを実行できれば使えます。最初に使い方の全文を読ませてください。", "gemcue guide")]),
        "install": ("インストール手順", "インストーラ版は gemcue が自動で開いて設定を案内するので、ターミナルは不要です。uv 版は同じ順番でコマンドを実行します。",
                    [("インストール", f"[インストーラをダウンロード]({REPO}/releases/latest)して開き、中のインストーラをダブルクリックして画面の案内に従います。終わると gemcue が自動で開き、メニューバーにアイコンが現れます。Python や uv は不要です。uv で次の 1 行を実行して入れることもできます。git が必要で、メニューバーのアイコンはありません。", GET),
                     ("アクセスを許可する", "インストーラ版は、システム設定の「デバイスの制御とデータへのアクセス」のページ（以前の macOS では「アクセシビリティ」）が直接開き、案内カードが表示されます。一覧の gemcue をオンにすると、カードは自動で閉じます。uv 版は次の 1 行を実行し、同じページでコマンドを実行するアプリを許可します。", "gemcue init"),
                     ("Gemini を開いて準備する", "インストーラ版は「Gemini を開く」を押してログインします。未インストールなら「Gemini をダウンロード」を押します。指示が出たら Gemini のウインドウをクリックすると、gemcue が専用のチャットを 3 つ作り、`~/Gemcue` へのアクセスを許可します。uv 版は先に Gemini を開いてログインすれば、`init` が同じことを行います。", ""),
                     ("おすすめの設定を使う", "インストーラ版は「おすすめの設定を使う」を押します。uv 版は次の 1 行を実行します。通常のチャット、最も高性能なモデル、思考レベル「中」です。無料アカウントではモデルを Gemini が自動で選びます。インストーラ版では設定時にその設定が自動で保存されます。uv 版では次の 1 行を一度実行してください。", DEFAULT),
                     ("エージェントをつなぐ", "インストーラ版では自動で行われます。uv 版は次の 1 行を実行してください。Claude Code、GitHub Copilot、Antigravity、Grok Build（旧 Cursor）、opencode、Codex の新しいチャットで、どのプロジェクトでも使えるようになります。", "gemcue connect")],
                    ["インストーラ版を途中で閉じた場合は、メニューバーのアイコンをクリックしてカードのボタンを押すと、終わっていない手順から続けられます。",
                     "uv 版で席を外すときは `gemcue init --when-idle` を使えます。5 分間操作がないと手順 3 を自動で済ませ、元のウインドウを前面に戻します。途中でキーボードやマウスを操作すると、実行中の手順が終わった時点で中断し、次に操作がなくなったときに再開します。",
                     "途中で失敗したときは、原因を表示します。`gemcue doctor` を実行すれば、いつでも確認し直せます。"]),
        "foot": "ShiyuLab が独自に開発しています。Gemini は Google LLC の商標です。",
    },
}


def e(s):
    return html.escape(s, quote=False)


def words(s, lang):
    s = re.sub(r"(?<=[第約跑]) (?=\d)|(?<=Gemini) (?=回覆)|(?<=\d) (?=[個步秒分つ件枚行回])", "\u00a0", s)
    return "<wbr>".join(e(p) for p in pieces(s, "ja_JP" if lang == "ja" else "zh_TW")) if lang != "en" else e(s)


def cmd(s, lang):
    return " ".join(f"<span>{e(w)}</span>" if w.isascii() and len(w) <= 28 else words(w, lang) for w in s.split(" "))


def md(s, lang):
    if m := re.search(r"\[(.+?)\]\((.+?)\)", s):
        return md(s[:m.start()], lang) + f'<a href="{m[2]}">{words(m[1], lang)}</a>' + md(s[m.end():], lang)
    out = "".join(f"<code>{cmd(p, lang)}</code>" if i % 2 else words(p, lang) for i, p in enumerate(s.split("`")))
    return re.sub("(?<=[，。；：、])<code>", "<wbr><code>", out)


def pre(s, lang):
    return "<pre>" + "\n".join(cmd(x, lang) for x in s.split("\n")) + "</pre>"


def headline(s, lang):
    return " ".join(f"<span>{words(p, lang)}</span>" for p in re.split(r"(?<=[，、]) ?|(?<=\.) ", s) if p)


def terminal(t, lang):
    ask, uses, sent, reply = t["demo"]
    lines = [f'<div><span class="p"></span><span class="t">{cmd(ask, lang)}</span></div>',
             f'<div class="log s1">{words(uses, lang)}</div>', f'<div class="log s2">{words(sent, lang)}</div>', "<div></div>",
             *(f'<div class="r">{words(r, lang)}</div>' for r in reply), "<div></div>",
             '<div class="r"><span class="p"></span><span class="cursor"></span></div>']
    return f'<div class="tube play" role="img" aria-label="{html.escape(t["demo_label"])}">' + "\n".join(lines) + "</div>"


def page(lang, base, readme):
    t = TEXT[lang]
    up = "../" if base else ""
    v_h, v_p, v_list, v_note, v_alt = t["video"]
    nav = "".join(f'<a href="{up + b if b else up or "./"}" hreflang="{l}" lang="{l}"{" aria-current=page" if l == lang else ""}>{n}</a>' for l, b, n, _ in LANGS)
    alt = "".join(f'<link rel="alternate" hreflang="{l}" href="{SITE}{b}">\n' for l, b, _, _ in LANGS)
    f_h, f_p, f_dir, f_list = t["files"]
    c_h, c_p, c_list = t["cmds"]
    a_h, a_p, a_list = t["agents"]
    i_h, i_p, i_list, notes = t["install"]
    m_h, m_p, m_states, (m_img, m_alt), m_list = t["menu"]
    icons = "".join(f'<li><span class="mi{" on" if k == "work" else ""}"><img src="{up}menu-{"off" if k == "work" else k}.png" width="56" height="56" alt=""></span>{words(n, lang)}</li>'
                    for k, n in zip(("idle", "work", "paused", "attention"), m_states))
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(t["title"])}</title>
<meta name="description" content="{html.escape(t["sub"])}">
<link rel="canonical" href="{SITE}{base}">
<meta property="og:type" content="website">
<meta property="og:title" content="{html.escape(t["title"])}">
<meta property="og:description" content="{html.escape(t["sub"])}">
<meta property="og:url" content="{SITE}{base}">
<meta property="og:image" content="{SITE}og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{up}icon.png">
{alt}<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;700&family={FONTS[lang]}:wght@400;700;900&display=swap">
<link rel="stylesheet" href="{up}style.css">
</head>
<body>
<div class="wrap">
<header>
<a class="brand" href="./"><img src="{up}icon.png" width="40" height="40" alt="">gemcue</a>
<nav><a href="{REPO}/blob/main/{readme}">{e(t["docs"])}</a><a href="{REPO}">GitHub</a>{nav}</nav>
</header>
<main>
<div class="hero">
<h1>{headline(t["h1"], lang)}</h1>
<p class="sub muted">{md(t["sub"], lang)}</p>
<p class="get"><a class="dl" href="{REPO}/releases/latest">{e(t["get"][0])}</a><span class="muted">{e(t["get"][1])}</span></p>
<div class="cmd"><code>{GET}</code><button type="button" data-done="{e(t["copy"][1])}">{e(t["copy"][0])}</button></div>
<p class="need muted">{md(t["need"], lang)}</p>
<div class="monitor">{terminal(t, lang)}</div>
</div>
<section class="intro">
<div><h2>{words(v_h, lang)}</h2><p class="lead muted">{md(v_p, lang)}</p>
<dl class="jobs">{"".join(f'<div><dt>{words(a, lang)}</dt><dd class="muted">{md(b, lang)}</dd></div>' for a, b in v_list)}</dl><p class="note muted">{md(v_note, lang)}</p></div>
<video src="{VIDEO}intro-{lang[:2]}.mp4" poster="{VIDEO}intro-{lang[:2]}.jpg" width="1080" height="1920" controls playsinline preload="none" aria-label="{html.escape(v_alt)}"></video>
</section>
<section>
<h2>{words(f_h, lang)}</h2>
<p class="lead muted">{md(f_p, lang)}</p>
<div class="files"><div>{e(f_dir)}</div><dl>{"".join(f"<dt>{e(a)}</dt><dd>{md(b, lang)}</dd>" for a, b in f_list)}</dl></div>
</section>
<section>
<div class="rows" style="margin-top:0">{"".join(f'<div><h3>{words(a, lang)}</h3><p class="muted">{md(b, lang)}</p></div>' for a, b in t["how"])}</div>
</section>
<section id="menu">
<h2>{words(m_h, lang)}</h2>
<p class="lead muted">{md(m_p, lang)}</p>
<div class="menu"><div><ul class="states">{icons}</ul>
<div class="rows one">{"".join(f'<div><h3>{words(a, lang)}</h3><p class="muted">{md(b, lang)}</p></div>' for a, b in m_list)}</div></div>
<img class="card" src="{up}{m_img}" width="320" height="207" alt="{html.escape(m_alt)}"></div>
</section>
<section>
<h2>{words(c_h, lang)}</h2>
<p class="lead muted">{md(c_p, lang)}</p>
<div class="rows cmds">{"".join(f'<div><code>{cmd(a, lang)}</code><span class="muted">{words(b, lang)}</span></div>' for a, b in c_list)}</div>
</section>
<section id="install">
<h2>{words(i_h, lang)}</h2>
<p class="lead muted">{md(i_p, lang)}</p>
<ol class="rows steps">{"".join(f'<li><h3>{words(a, lang)}</h3><div><p class="muted">{md(b, lang)}</p>{pre(c, lang) if c else ""}</div></li>' for a, b, c in i_list)}</ol>
<div class="notes muted">{"".join(f"<p>{md(n, lang)}</p>" for n in notes)}</div>
</section>
<section id="agents">
<h2>{words(a_h, lang)}</h2>
<p class="lead muted">{md(a_p, lang)}</p>
<div class="rows steps-plain">{"".join(f'<div><h3>{words(a, lang)}</h3><div><p class="muted">{md(b, lang)}</p><code>{cmd(c, lang)}</code></div></div>' for a, b, c in a_list)}</div>
</section>
</main>
<footer><span>{words(t["foot"], lang)}</span><span class="mono">GPL-3.0 · <a href="https://shiyulab.com">ShiyuLab</a></span></footer>
</div>
<script>
document.querySelector(".cmd button").onclick = async ev => {{
  const b = ev.currentTarget, was = b.textContent;
  await navigator.clipboard.writeText(b.previousElementSibling.textContent);
  b.textContent = b.dataset.done;
  setTimeout(() => b.textContent = was, 1600);
}};
</script>
</body>
</html>
"""


def check():
    old = [base or "zh" for lang, base, _, readme in LANGS
           if (HERE / base / "index.html").read_text(encoding="utf-8").replace("<wbr>", "") != page(lang, base, readme).replace("<wbr>", "")]
    if old:
        sys.exit(f"site is out of date ({', '.join(old)}). Run: python site/build.py")


def main():
    shutil.copy(HERE.parent / "src/gemcue/icon.png", HERE / "icon.png")
    for lang, base, _, readme in LANGS:
        out = HERE / base / "index.html"
        out.parent.mkdir(exist_ok=True)
        out.write_text(page(lang, base, readme), encoding="utf-8")
        print(out.relative_to(HERE.parent))


if __name__ == "__main__":
    check() if "--check" in sys.argv else main()
