## gemcue：把工作交給這台 Mac 上的 Gemini

用 `gemcue` 把工作送給 Gemini 桌面版，用的是使用者自己的 Gemini 帳號，不用 API 金鑰。適合審程式碼或文案、資安掃描、取名、生圖、聽音檔、看影片。

- 第一次用之前，先執行 `gemcue guide`，照裡面的規則做。
- 範例：
  - `gemcue -p "審這份文案" --file 文案.md --for quick --json`
  - `gemcue -p "做資安掃描，結果存成 security.md" --folder ./src --for code --json`
  - `gemcue -c --job 件號 -p "接著改第二點" --json`（接續同一件）
- 任務模式或對話模式照使用者的意思：專案有 `.gemcue.toml` 或這台電腦設過 `gemcue config default` 就照它；都沒有才問使用者，再加 `--mode task` 或 `--mode chat`。結束碼 2 就是還沒決定。
- 結束碼：3 是還沒準備好。`reason` 是 `no_spare_chat`、`history_off` 或 `gemini_needs_user` 就照 `error` 做；其他情況，例如 Gemini 沒開、缺權限、還沒 `init`，跑 `gemcue doctor`，把它列的步驟轉告使用者，不要自己去改系統設定。6 是沒送出。`reason` 是 `paused` 代表使用者按了暫停，不要重試也不要自己恢復，先問使用者；其他情況晚點再送。4 是 Gemini 在等確認，問過使用者後用 `gemcue wait --job 件號 --answer allow`（或 `deny`）。7 是做完了，但生圖或檔案留在對話裡，不要重送，用 `gemcue fetch 件號 --json` 存。8 是 Gemini 拒答，沒有答案，換一個 `--model` 或改用 `--mode task` 再問，使用者沒交代就先問他；124、被中斷，或 1 而且結果有 `"sent": true`，用 `gemcue wait --job 件號` 接回，不要重送。`reason` 是 `chat_unknown` 就不用再等，請使用者自己在 Gemini 看。
- 一件可能要幾分鐘，放到背景跑。不要自己打開、點擊 Gemini 或在裡面打字。
