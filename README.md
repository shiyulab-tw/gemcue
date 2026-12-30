# gemcue

[English](https://github.com/shiyulab-tw/gemcue/blob/main/README.en.md)｜[日本語](https://github.com/shiyulab-tw/gemcue/blob/main/README.ja.md)｜[官網](https://gemcue.shiyulab.com/)

**AI agent 專心推進主線，其他任務讓 Gemini 發揮所長。**

使用 AI agent 時，改文字、翻譯、看畫面、做圖，都可以透過 gemcue 交給 Mac 上的 Gemini，結果會自動放回專案。

![示意動畫：在終端機送出一份文案，Gemini 在背景處理，結果回到終端機](https://raw.githubusercontent.com/shiyulab-tw/gemcue/main/docs/demo.gif)

## 安裝

需要 M1 或更新的 Mac、macOS 15 以上，以及 Gemini 桌面版。

[下載安裝檔](https://github.com/shiyulab-tw/gemcue/releases/latest)，打開後點兩下裡面的安裝程式。裝好後 gemcue 會自動開啟，照畫面完成四個設定。其中一步會請你打開系統權限，gemcue 才能在背景操作 Gemini。

## 使用

在 AI agent 開新對話，交辦工作時請它使用 gemcue。例如：

> 用 gemcue 請 Gemini 把網站的按鈕和說明翻成英文和日文，存成一份檔案放回專案。

支援 Claude Code、Codex、GitHub Copilot、Grok Build（原 Cursor）、opencode、Antigravity。

## 注意事項

- **費用**：gemcue 免費，免費的 Gemini 帳號也能用。任務會使用你的 Gemini 帳號額度，不需要另外付費申請 API。
- **檔案**：gemcue 只把複本交給 Gemini。需要直接改原檔時，會先備份。
- **隱私**：內容會送到 Google 的 Gemini。像 `.env` 這類放密碼的檔案預設不送，其他敏感內容請自行留意。
- **自動允許**：Gemini 要執行指令、下載 Python 套件或存取暫存資料夾 `~/Gemcue` 時，gemcue 會自動按「允許」。想改成手動確認，請執行 `gemcue config --confirm ask`。
- **Gemini 記錄**：要保持開啟，gemcue 才拿得到結果。
- **移除**：在選單列圖示上按右鍵，選擇「移除 gemcue…」。AI agent 中的 gemcue 設定會一併移除。

[完整說明](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.md)｜[更新紀錄](https://github.com/shiyulab-tw/gemcue/blob/main/CHANGELOG.md)｜[GPL-3.0 授權](https://github.com/shiyulab-tw/gemcue/blob/main/LICENSE)

gemcue 由 ShiyuLab 獨立開發。Gemini 是 Google LLC 的商標。使用前，請先確認你的 Gemini 帳號適用哪些條款。
