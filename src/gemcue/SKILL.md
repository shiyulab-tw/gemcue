---
name: gemcue
description: 把工作送給這台 Mac 上的 Gemini 桌面版並拿回結果，用使用者自己的 Gemini 帳號，不用 API 金鑰。使用者說「用 gemcue」「送 Gemini 審」「給 Gemini 看」「用 Gemini 桌面版」「請 Gemini 生圖／設計 icon／取名」「用 Gemini 聽音檔／看影片」，或需要外部模型審程式碼、資安掃描、審文案時使用。
---

# gemcue

第一次使用先跑 `gemcue guide` 讀完整規則，再動手。

1. 使用者叫你送件就是同意了，直接送。執行期間使用者可以照常用其他 App，先別操作 Gemini。
2. 選一種送法：
   - 文字、md、diff：`gemcue -p "要求" --file 檔案 --for quick --json`
   - 圖片或音檔：`gemcue -p "要求" --file 檔案 --for media --json`
   - 審程式碼、整批檔案：`gemcue -p "要求，結果存成 某檔名" --folder 資料夾 --for code --json`
   - 改程式，直接寫回原檔：`gemcue -p "要求" --folder 資料夾 --for edit --json`
3. 任務（task）還是對話（chat）、哪個模型、什麼思考程度，要照使用者的意思：專案有 `.gemcue.toml`，或這台電腦設過 `gemcue config default`，就照它，不用另外給；都沒有才問使用者，再加 `--mode task` 或 `--mode chat`。純文字也能用任務模式。沒講清楚工具會回結束碼 2 並拒收，這時去問使用者，不要自己挑一個重送。每件第一行會印出實際用的模式、模型、思考程度，回報時照實寫給使用者。
4. 再加 `--for` 說明工作類型，沒指定模型與思考程度時照它挑：`quick` 短文案錯字取名、`long` 長文件翻譯規格、`code` 審程式碼資安加密、`edit` 改檔案、`media` 圖片影音設計生圖。都不像就用 `long`。使用者指定模型時才加 `--model`。
5. 要同時送好幾件就直接同時執行，會自動排隊。記下結果裡的 `job`（件號），接續用 `-c --job 件號 -p "…"`。
6. 看結束碼：0 完成；3 是 Gemini 沒開、缺權限，或還沒 `init`，照訊息處理，不要自己打開 Gemini；還沒 `init` 就在背景執行 `gemcue init --when-idle`；4 是 Gemini 在等確認，先問過使用者；有 `asking` 就用 `gemcue wait --job 件號 --answer allow`（或 `deny`），沒有就用 `-c` 回答；6 是沒送出，`reason` 是 `paused` 代表使用者按了暫停，不要重試也不要自己恢復，先問使用者，其他情況晚點再送；7 是做完了，但有生圖或檔案留在 Gemini 的對話裡，`attachments` 有數量，不要重送，生圖用 `gemcue fetch 件號 --json` 存成檔案（等使用者打字停 1 秒才動手，每張圖鍵盤會被借走約 0.4 秒），`error` 說拿不到的再告訴使用者到 Gemini 那件的對話裡存；8 是 Gemini 拒答，`reply` 不是答案，換一個 `--model` 或改用 `--mode task` 再問，使用者沒交代就先問他；124 或被中斷，用 `gemcue wait --job 件號` 接回來，不要重送；1 而且結果有 `"sent": true` 也是已經送出了，一樣用 `wait`，但 `reason` 是 `chat_unknown` 就不用再等，請使用者自己在 Gemini 看；除了 8，`job` 和 `sent` 都沒有才可以重新送件；其他照錯誤訊息處理。回覆被截斷或沒拿到，用 `gemcue read 件號 --json` 再拿一次，不碰 Gemini。
   - 螢幕鎖定時，送件會排隊等解鎖再送出，最多 12 小時，所以一律放背景跑；不能等就加 `--lock-wait 0`，鎖屏就立刻回 6。
7. 自己核對過 Gemini 的結論，再告訴使用者。產出圖片就直接顯示給使用者看。
8. Gemini 生圖的圖留在 Gemini 的對話裡，不會自己進資料夾，結束碼是 7。不要叫它重存或改用程式畫；用 `gemcue fetch 件號 --json` 存成檔案，拿不到的（`error` 會寫）再請使用者打開那件的對話，在圖上按右鍵「儲存圖片…」。
