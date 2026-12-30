# gemcue

[繁體中文](https://github.com/shiyulab-tw/gemcue/blob/main/README.md)｜[English](https://github.com/shiyulab-tw/gemcue/blob/main/README.en.md)｜[公式サイト](https://gemcue.shiyulab.com/ja/)

**AI エージェントは本題に集中。ほかの作業は得意な Gemini へ。**

AI エージェントでの作業中に、文章の修正、翻訳、画面のチェック、画像の生成を、gemcue で Mac の Gemini に任せられます。結果は自動でプロジェクトに戻ります。

![動作デモ：ターミナルから原稿を送ると、Gemini がバックグラウンドで処理し、結果がターミナルに戻る](https://raw.githubusercontent.com/shiyulab-tw/gemcue/main/docs/demo.ja.gif)

## インストール

M1 以降の Mac、macOS 15 以降、Gemini デスクトップアプリが必要です。

[インストーラをダウンロード](https://github.com/shiyulab-tw/gemcue/releases/latest)して開き、中のファイルをダブルクリックしてインストールします。終わると gemcue が自動で開くので、画面の案内に従って 4 つの設定を済ませてください。途中でシステムの権限設定を求められますが、gemcue がバックグラウンドで Gemini を操作するために必要です。

## 使い方

AI エージェントで新しいチャットを開き、作業を頼むときに gemcue を使うように伝えてください。たとえば：

> gemcue を使って、Gemini にサイトのボタンと説明文を英語と繁体字中国語へ翻訳してもらい、1 つのファイルにまとめてプロジェクトに保存して。

Claude Code、Codex、GitHub Copilot、Grok Build（旧 Cursor）、opencode、Antigravity に対応しています。

## 注意点

- **料金**：gemcue は無料で、Gemini の無料アカウントでも使えます。作業には今お使いの Gemini プランの利用枠を使います。API を別に契約する必要はありません。
- **ファイル**：Gemini に渡すのはコピーだけです。元のファイルを直接直すように頼んだときは、先にバックアップを取ります。
- **プライバシー**：内容は Google の Gemini に送られます。`.env` などパスワードを保存するファイルは標準では送りません。それ以外の機密情報にはご注意ください。
- **自動許可**：Gemini がコマンドの実行、Python パッケージのダウンロード、一時フォルダ `~/Gemcue` へのアクセスを行おうとしたときは、gemcue が自動で「許可」を押します。手動で確認したいときは `gemcue config --confirm ask` を実行してください。
- **Gemini の履歴**：オンのままにしてください。オフにすると結果を受け取れません。
- **アンインストール**：メニューバーのアイコンを右クリックして「gemcue をアンインストール…」を選びます。AI エージェントに追加された gemcue の設定も一緒に削除されます。

[詳しい説明](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.ja.md)｜[更新履歴](https://github.com/shiyulab-tw/gemcue/blob/main/CHANGELOG.md)｜[GPL-3.0 ライセンス](https://github.com/shiyulab-tw/gemcue/blob/main/LICENSE)

gemcue は ShiyuLab が独自に開発しています。Gemini は Google LLC の商標です。ご利用の前に、お使いの Gemini アカウントに適用される規約をご確認ください。
