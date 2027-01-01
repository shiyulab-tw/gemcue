## gemcue：この Mac の Gemini に作業を渡す

`gemcue` を使うと、ユーザー自身の Gemini アカウントで（API キー不要）、Gemini デスクトップアプリに作業を送れます。コードや文章のレビュー、セキュリティ検査、命名、画像生成、音声の聞き取り、動画の確認などです。

- 初めて使う前に `gemcue guide` を実行し、内容に従ってください。
- 例：
  - `gemcue -p "この文章を見直して" --file 原稿.md --for quick --json`
  - `gemcue -p "セキュリティ検査をして、結果を security.md に保存" --folder ./src --for code --json`
  - `gemcue -c --job ID -p "続けて 2 点目を直して" --json`（ジョブの続き）
- タスクモードかチャットモードかは、ユーザーの希望に従います。プロジェクトの `.gemcue.toml` かこのマシンの既定（`gemcue config default`）に従い、どちらもないときだけユーザーに確認して、`--mode task` か `--mode chat` を付けてください。終了コード 2 は、これが決まっていないという意味です。
- 終了コード：3 は準備ができていません。`reason` が `no_spare_chat`、`history_off`、`gemini_needs_user` のいずれかなら `error` に従います。それ以外（Gemini が未起動、許可がない、`init` が未実行）は `gemcue doctor` を実行して手順をユーザーに伝え、システム設定を自分で変更しないでください。6 は未送信です。`reason` が `paused` ならユーザーが一時停止しているので、再試行も再開もせずに確認してください。それ以外は後で送ります。4 は Gemini が確認を待っています。ユーザーに聞いてから `gemcue wait --job ID --answer allow`（または `deny`）を実行します。7 は完了しましたが、画像やファイルがチャットに残っています。再送せず、`gemcue fetch ID --json` を実行してください。8 は Gemini が回答を断ったものです。別の `--model` か `--mode task` でもう一度依頼します。ユーザーの指示がなければ先に確認してください。124、中断、または `"sent": true` の付いた 1 は、再送せずに `gemcue wait --job ID` で引き継いでください。`reason` が `chat_unknown` なら、もう待たずに、ユーザーに Gemini で応答を確認してもらってください。
- ジョブには数分かかることがあるので、バックグラウンドで実行してください。Gemini を自分で開いたり、クリックしたり、入力したりしないでください。
