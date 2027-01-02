# gemcue 完整說明

[English](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.en.md)｜[日本語](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.ja.md)｜[回到首頁](https://github.com/shiyulab-tw/gemcue/blob/main/README.md)

## 指令範例

```bash
gemcue -p "審這份文案，指出不自然的句子" --file 文案.md
gemcue -p "這張海報有沒有錯字" --file 海報.png
gemcue -p "比較這兩張海報的配色" --file 海報A.png --file 海報B.png --mode chat
gemcue -p "做資安掃描，結果存成 security.md" --folder ./專案
gemcue -p "把登入頁的錯字改掉" --folder ./專案 --for edit
gemcue -p "照需求.md 取 10 個 App 名稱，存成 names.md" --folder ./命名
```

## 在背景執行

送出工作時，Gemini 會留在背景，不會切到前景；只要不同時操作 Gemini，就可以繼續使用其他 App。切換模型與思考程度也在背景完成，視窗縮到最小也能執行；切換後會停在這次用的模型，不會切回。只有以下三種情況會看到 Gemini 視窗：

| 情況 | 會看到什麼 |
|---|---|
| 在對話模式附圖片（`--mode chat` 加上圖片） | Gemini 視窗會浮到最前面約 1 秒再回到原位；macOS 選檔視窗會在螢幕右下角露出一角，幾秒後關閉。不會切換你正在使用的 App。選檔視窗會開在 gemcue 的資料夾，附完圖後改回你上次在 Gemini 選檔的位置。若 Gemini 視窗已縮到最小或隱藏，會等你停止操作鍵盤和滑鼠 20 秒後暫時叫出視窗，完成後恢復原狀 |
| 執行 `init`（安裝時，或之後新增、更換、重建專用對話） | 會切換到 Gemini 視窗；可設定在電腦閒置時自動完成 |
| 執行 `gemcue models` 查看模型、第一次選用最強或最快的模型，或 Gemini 未提供直接切換模型的方式時 | 會開啟模型選單；若 Gemini 視窗已縮到最小或隱藏，會等你停止操作鍵盤和滑鼠 20 秒後暫時叫出視窗，完成後恢復原狀 |

其他工作都不會出現視窗，包括用任務模式送資料夾、圖片、影音與 PDF。圖片預設使用任務模式；不想看到視窗時，不要加 `--mode chat`。

你正在使用 Gemini 時，新工作會排隊，不會操作你的視窗。用指令送件時，預設最多等 15 分鐘，螢幕鎖定時最多 12 小時，超過就不送出。

以下三種情況會短暫佔用鍵盤，這時打的字可能會漏掉，方向鍵、空白鍵和 Return 還可能按到 Gemini 的選單：

- 在對話模式附圖片：等你停止打字 1 秒後才操作，每次約 0.4 秒；選檔視窗使用直欄檢視時，每次送出工作會佔用 3 次。
- 用 `gemcue fetch` 儲存圖片：通常不會佔用；需要開啟 Gemini 選單時，等你停止打字 1 秒後才操作，每張約 0.4 秒。
- 執行 `gemcue models` 查看模型、第一次選用最強或最快的模型，或 Gemini 未提供直接切換模型的方式：gemcue 會改為開啟模型選單。

多個 agent 可以同時送件。各件工作在送出、查看進度與取回結果時輪流操作 Gemini，每次幾秒，其他時間同時進行。

Gemini 的視窗被其他視窗蓋住、縮到最小或隱藏時都能使用。Gemini 的視窗要開著，並留在你目前用的桌面：關掉視窗或放到另一個桌面時，macOS 的輔助使用功能看不到它，工具會停下並提示你。Gemini 的側欄收合時，gemcue 會先展開，才能讀取對話清單，完成後不會再收合。

## 安裝

需要 Apple 晶片的 Mac、macOS 15 以上，以及已經登入的 Gemini 桌面版。gemcue 平常約用 40 MB 記憶體，每件工作進行時再用約 50 MB，做完就釋放。Gemini 記錄必須開啟，否則對話不會保存，gemcue 拿不回結果。安裝方式有兩種，選一種即可：

| 方式 | 說明 |
|---|---|
| [安裝檔](https://github.com/shiyulab-tw/gemcue/releases/latest) | 下載 `.dmg` 並打開，雙擊裡面的安裝檔後依畫面安裝，不需要另外安裝 Python 或 uv。附選單列圖示，權限只需要開給 gemcue |
| [uv](https://docs.astral.sh/uv/) | 以一行指令安裝，適合已經在用 uv 或要修改原始碼的人。沒有選單列圖示，權限要開給執行指令的 App |

### 安裝檔版

裝完後 gemcue 會自動開啟，選單列出現圖示，並帶你完成設定，不需要終端機。小卡右上角顯示目前進度，例如「設定 1／4」，每一步完成後自動接下一步：

1. 開啟權限：畫面會直接打開「系統設定」的「裝置控制和資料取用」那一頁（較早的 macOS 叫「輔助使用」），並浮出一張權限小卡。在清單裡把 gemcue 的開關打開，系統要求時輸入管理者密碼。小卡會自己關閉。
2. 開啟 Gemini：按「開啟 Gemini」並登入。還沒安裝時，按「下載 Gemini」到官方頁面下載。
3. 建立專用對話：gemcue 自己進行，小卡顯示目前進度。出現提示時，點一下 Gemini 的視窗，之後約 30 秒由 gemcue 操作。Google 帳號第一次使用任務模式時，Gemini 會先顯示 Google 的說明，請看過再決定是否按「繼續」。
4. 套用建議設定：按「使用建議設定」。完成後，gemcue 會替這台電腦的 AI agent 加入使用說明，若已安裝 Codex 也會一併設定。接著在 AI agent 開新對話，交辦工作時請它使用 gemcue。例如：「用 gemcue 檢查這份文件」。

中途關掉也沒關係。點選單列圖示，按小卡上的主按鈕，就能從還沒完成的那一步接著做。沒有「任務」模式的帳號只能送純文字，小卡會寫明。

### uv 版

使用 uv 時需要 git，全新的 Mac 請先執行 `xcode-select --install` 安裝 Command Line Tools。接著執行：

```bash
uv tool install git+https://github.com/shiyulab-tw/gemcue@v0.1.12
```

安裝後執行：

```bash
gemcue init
gemcue config default --mode chat --model strongest --effort medium
```

`init` 只做一次，會請你做兩件事：

1. 開啟權限。`init` 會直接打開「系統設定」的「裝置控制和資料取用」那一頁（較早的 macOS 叫「輔助使用」），要開的是執行指令的 App（例如終端機）。權限會套用到整個 App：在裡面執行的其他程式，也能操作你的畫面。要開哪一個，執行 `gemcue doctor` 會顯示；在 Claude 桌面版裡執行時，清單上的名字是「Claude Code」。
2. 點一下 Gemini 的視窗。工具會建好 3 個專用的對話，並自動按下存取 `~/Gemcue` 的「允許」。Google 帳號第一次使用任務模式時，Gemini 會先顯示 Google 的說明，請看過再決定是否按「繼續」。

設定頁被關掉時，用這一行重新打開：

```bash
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
```

不在電腦前時，第 2 步可以改用 `gemcue init --when-idle`：電腦閒置 5 分鐘以上後，工具會自動把 Gemini 切到前景並建立對話，完成後切回原本的 App。途中只要操作電腦，做完目前這一步就會停止，等下次閒置再繼續，最多等待 12 小時。螢幕鎖定、播放影片或進行簡報時會繼續等待，不會操作 Gemini。

### 預設值

安裝檔版的「使用建議設定」和上面的 `config default` 設的是同一組值：沒有附加資料夾、圖片、影音或 PDF 時使用一般對話，模型是帳號可用的最強模型，思考程度為中等。指令沒有指定模式時，使用這裡的模式。模型與思考程度在指令沒有指定、沒加 `--for`、專案也沒設定時才使用這裡的值。加了 `--for` 會照工作類型挑，要改某一類的選擇，用 `gemcue config 類型`，例如 `gemcue config code --model strongest --effort high`。只想改這一次，在指令加上 `--mode`、`--model` 或 `--effort`。沒有任何設定可以決定時，gemcue 會退回並請 agent 先詢問你。

### 專用對話

設定時建好的 3 個對話用於傳送資料夾、圖片、影音與 PDF。傳送圖片時加上 `--mode chat`，會改用一般對話，不佔用專用對話。每個專案會分配到專用的對話，同時送出多件時，會從還沒分配的對話中再分配；已分配的對話不會給其他專案使用。數量不足時，執行 `gemcue init --slots 5` 增加到 5 個。對話模式的工作每次開新對話，不受這個數量限制。

## 接上你的 agent

選一種就好：

| 你的 agent | 做法 |
|---|---|
| Claude Code、GitHub Copilot、Antigravity、Grok Build、opencode、Codex | 安裝檔版設定完成時已經接好，之後才安裝的也會自動接上。uv 版執行一次 `gemcue connect`，所有專案的新對話都能用 |
| 其他會讀 `AGENTS.md` 的 agent | 在專案裡執行 `gemcue agents-md --write` |
| Codex，想自己設定 | 執行 `gemcue mcp --print-config`，把 Codex 那段貼進 `~/.codex/config.toml`。Codex 預設在沙盒裡執行指令，直接執行 `gemcue` 會被擋下，所以要改用 MCP |
| 其他支援 MCP 的 agent | 執行 `gemcue mcp --print-config`，把對應的那段設定貼進 agent |
| 其他能執行指令的 agent | 請它先執行 `gemcue guide` |

Claude Code 接 MCP 只要一行：

```bash
claude mcp add gemcue -- gemcue mcp
```

`agents-md` 只會加上自己那一段，原本的內容不動。加上 `--remove` 可以拿掉，寫入時有用 `--target` 就一併帶上。MCP 送的件不會改你原有的檔案，改好的版本放在結果的 `stage`；要直接寫回，請用指令版的 `--for edit`。

每個指令都可以加 `--json`，出錯時也是 JSON。訊息、說明與給 agent 的規則有繁體中文、英文與日文，預設跟著系統語言。要固定一種，在選單列圖示按右鍵選「語言」，或執行 `gemcue config --lang ja`（可選 `zh`、`en`、`ja`、`auto`）。

## 選單列圖示

用安裝檔裝完後，gemcue 會自動開啟，之後也可以從「應用程式」開啟。圖示顯示在選單列，不會出現在 Dock。

| 圖示 | 狀態 |
|---|---|
| `>g_` | 閒置。有工作在進行時，底線會閃爍 |
| `>g‖` | 已暫停 |
| `>g!` | 尚未設定，或需要處理，例如 Gemini 沒有開啟、還沒開啟權限 |

設定還沒做完時，點選圖示，按小卡上的主按鈕接著做。

設定好之後，點選圖示可以查看進行中與排隊的件數、最多 3 件的專案名稱。Gemini 沒有開啟或權限被關掉時，也會在這裡提醒。小卡不顯示送出的內容。

「暫停送件」會停止送出所有 agent 的新工作，已經送出的工作仍會完成，結果也會取回。暫停會持續到選擇「恢復送件」為止，重新開機後也一樣。在圖示上按右鍵，可以設定登入時自動開啟、語言，以及最強的模型額度用完時要改用下一個還是先問你；也可以查看版本、檢查更新，或結束 gemcue。只有按「檢查更新」時才會連到 GitHub 查詢；結束只會關閉選單列圖示，不影響送件。

用 uv 安裝時沒有圖示，可以改用指令：`gemcue pause` 暫停、`gemcue resume` 恢復、`gemcue status` 查看狀態。

## 儲存生成的圖片

Gemini 生成的圖片會留在對話中，不會自動存入資料夾。此時結束碼為 7，可以用件號儲存：

```bash
gemcue -p "照需求.md 畫一張 App 圖示" --folder ./圖示
gemcue fetch 件號
```

圖會存到那個資料夾底下的 `gemcue-件號`。一則回覆有多張圖片時，只能儲存第一張。需要多張時，請一次生成一張，再用 `gemcue -c -p "再畫一張深色的"` 接續生成。

## 權限

指示 agent 送件即代表同意，過程中不會再次詢問。Gemini 執行一般指令時不會先問。跳出確認視窗，要求執行某些指令、下載 Python 套件或存取 `~/Gemcue` 時，工具會按「允許」，並把按過的項目記錄在結果中。其他確認視窗，例如傳送訊息或購買，工具不會按，會交由 agent 處理。若要改為每次跳出確認視窗都停下來，由 agent 詢問你，請執行 `gemcue config --confirm ask`。處理來源不明的檔案時，建議使用這個設定，因為檔案中可能藏有要求 Gemini 執行指令的文字。

## 你的檔案

- 送件時先把檔案複製到 `~/Gemcue`，這支工具只把這份複本交給 Gemini，不會把你的專案資料夾交出去。Gemini 執行的指令能碰到哪些地方，由 Gemini 自己決定。你在 Gemini 裡自己連結過的資料夾，不受這支工具管理。
- 送出前可以用 `--dry-run` 看清單。`.env`、私鑰、`.ssh` 這類檔案預設不送。送出就是把內容交給 Google。
- Gemini 做的新檔會放回你的資料夾。原有的檔案只有用 `--for edit` 或加上 `--apply` 才會寫回；這期間被改過的檔案不會蓋掉。
- 隱藏檔和 `CLAUDE.md`、`AGENTS.md` 這類 agent 指令檔不會放回，避免它們之後被自動執行。
- 送件時複製的暫存檔案自最後使用起保留 1 天，供接續修改使用；執行 `gemcue config --keep-files 天數` 可改為 1 到 30 天。尚未取回的結果、Gemini 已修改但尚未寫回的檔案、要求與回覆的紀錄，以及修改檔案前的備份都保留 30 天。過期的項目會在下次使用 gemcue 時清除。專用的對話改用於其他工作後，這件工作的複本會另外保存，追問時再放回。追問時使用的是當初的複本，不會重新讀取你的資料夾；這段期間你修改過的檔案不會被覆蓋，會列在 `conflicts`。寫回前會先備份原檔。若要提早清除，執行 `gemcue clean` 會清除從目前資料夾送出、已取回的件；`gemcue clean --all` 會清除全部，包含尚未取回的件。兩者都會一併清除紀錄與修改檔案前的備份。

## 限制

- 資料夾、圖片、影音與 PDF 的工作要用 `init` 建的專用對話，預設 3 個。每個專案用自己的，不跟別的專案共用；同時送好幾件就會用到好幾個，都在忙時排隊。全部分給別的專案後，新的專案會送不出去，要先多建一個，或在不再用的專案裡執行 `gemcue release` 讓出來。專案的資料夾刪掉後，它的對話會自動讓出。對話模式的工作不受這個限制。
- 對話模式只能附圖片，支援 PNG、JPEG、WebP、HEIC、GIF 與 BMP，一次最多 10 張。其他檔案請用任務模式送出。
- 可以選用的模型由你的 Gemini 方案決定。免費帳號無法選擇，由 Gemini 自動決定。預設值仍要設一次：安裝檔版設定時會自動存好，沒有的話按「使用建議設定」；uv 版執行 `gemcue config default`。點選鎖定的模型會開啟升級網頁，所以工具只選擇已確認可用的模型。剛安裝時，只有目前選用的模型視為已確認，`--for` 還不會切換模型。想開放其他可用的模型，先在 Gemini 中選好該模型，再執行一次 `gemcue models`；或執行 `gemcue models --unlock "名稱"`，名稱要與 `gemcue models` 列出的完全相同。之後就會依工作類型切換。
- 專用的對話會重複使用，前面的內容有可能影響後面的結果。想全部換新，執行 `gemcue init --renew`。舊對話會留在 Gemini 的側欄，可以自己刪掉。
- 取回回覆時會借用剪貼簿，用完就還原。剪貼簿記錄工具可能會留下 Gemini 的回覆。
- 工具透過 macOS 的輔助使用功能操作 Gemini 的畫面，Gemini 改版後可能要跟著更新。支援 Gemini 桌面版 1.159，`gemcue doctor` 會提醒你目前的版本是否在支援範圍。

完整規則、結束碼與 JSON 欄位在 [guide.md](https://github.com/shiyulab-tw/gemcue/blob/main/src/gemcue/guide.md)。

## 移除

在專案中用過 `gemcue agents-md` 的，先到該專案執行 `gemcue agents-md --remove`，寫入時有用 `--target` 就一併帶上。

**安裝檔版**：在選單列圖示上按右鍵，選擇「移除 gemcue…」；找不到圖示時，開啟下載的 `.dmg`，再執行裡面的「移除 gemcue」。App、終端機指令、gemcue 的設定、「輔助使用」權限、登入時自動開啟的設定，以及 AI agent 中的 gemcue 說明與設定會一併移除，送件時複製的暫存檔案會移到垃圾桶。要求與回覆的紀錄、修改檔案前的備份會保留在 `~/Library/Application Support/gemcue`；加入 Codex 設定前的備份會保留在 `~/.codex/config.toml.before-gemcue`。你的檔案、Gemini 裡的對話、AI agent 的對話紀錄與其他設定不受影響。Mac 上有多個使用者帳號時，其他帳號的設定不會一併移除，請先在其他帳號分別執行 `gemcue connect --remove`。

**uv 版**：

1. 執行 `gemcue connect --remove`，移除 AI agent 中的 gemcue 說明與設定。自己設定過 MCP 的，從 agent 的設定移除 gemcue。
2. 執行 `uv tool uninstall gemcue`。
3. 刪除 `~/Gemcue` 與 `~/Library/Application Support/gemcue`。檔案複本、紀錄、回覆、原檔備份與設定都在這兩個資料夾。

同時安裝兩種版本時，終端機會使用 `PATH` 中排在前面的版本，建議只保留一種。兩者共用同一份設定；移除安裝檔版後若要繼續使用 uv 版，請重新執行 `gemcue init` 與 `gemcue connect`。

## 開發

測試需要 macOS 與 Python 3.11 以上，執行時不會操作 Gemini。請在原始碼根目錄執行：

```bash
pip install .
python -m unittest tests.test_offline
python site/build.py --check
```

最後一行用於檢查介紹頁與其原始檔是否一致。

## 授權

[GPL-3.0](https://github.com/shiyulab-tw/gemcue/blob/main/LICENSE)。你可以使用、修改、再發布，也可以收費。改過再發布時，要用同樣的授權公開原始碼。gemcue 的名稱與圖示不在授權範圍，修改後的版本請換上自己的名稱與圖示，可以註明「改自 gemcue」，詳見 [NOTICE](https://github.com/shiyulab-tw/gemcue/blob/main/NOTICE)。安裝檔內含的 Python 與其他開放原始碼元件，授權列在 [THIRD-PARTY-LICENSES.txt](https://github.com/shiyulab-tw/gemcue/blob/main/packaging/macos/THIRD-PARTY-LICENSES.txt)。

gemcue 由 ShiyuLab 獨立開發。Gemini 是 Google LLC 的商標。Gemini 改版或調整規則後，這個工具可能會失效；使用前請確認你的 Gemini 帳號適用的條款。遇到執行指令、下載 Python 套件與存取 `~/Gemcue` 的確認視窗時，gemcue 會自動按「允許」，Gemini 隨即執行；若要改為每次由你決定，請執行 `gemcue config --confirm ask`。
