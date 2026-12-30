# gemcue

[繁體中文](https://github.com/shiyulab-tw/gemcue/blob/main/README.md) | [日本語](https://github.com/shiyulab-tw/gemcue/blob/main/README.ja.md) | [Website](https://gemcue.shiyulab.com/en/)

**Keep your AI agent on the main work. Let Gemini do what it does best.**

When you work with an AI agent, gemcue can send copy edits, translations, UI reviews, and image generation to Gemini on your Mac. Results go back into your project automatically.

![Demo animation: a draft is sent from the terminal, Gemini works in the background, and the result returns to the terminal](https://raw.githubusercontent.com/shiyulab-tw/gemcue/main/docs/demo.en.gif)

## Install

Requires an M1 or newer Mac, macOS 15 or later, and the Gemini desktop app.

[Download the installer](https://github.com/shiyulab-tw/gemcue/releases/latest), open it, and double-click the installer inside. Once installed, gemcue opens automatically and walks you through four setup steps. One step asks for system permission so gemcue can control Gemini in the background.

## Use

Start a new chat with your AI agent and ask it to use gemcue. For example:

> Use gemcue to have Gemini translate the site's buttons and descriptions into Spanish and Japanese, and save them as one file in the project.

Works with Claude Code, Codex, GitHub Copilot, Grok Build (formerly Cursor), opencode, and Antigravity.

## Good to know

- **Cost**: gemcue is free and works with free Gemini accounts. Tasks count toward your Gemini account's limits. You don't need to pay for API access.
- **Files**: gemcue sends Gemini only a copy. If you ask gemcue to edit the originals directly, it backs them up first.
- **Privacy**: Your content goes to Google's Gemini. Files that store passwords, such as `.env`, are excluded by default. Be careful with anything else that's sensitive.
- **Automatic approval**: When Gemini asks to run commands, download Python packages, or access the temporary folder `~/Gemcue`, gemcue clicks Allow for you. To confirm manually instead, run `gemcue config --confirm ask`.
- **Gemini History**: Keep it on. Without it, gemcue cannot get results back.
- **Uninstall**: Right-click the menu bar icon and choose "Uninstall gemcue…". The gemcue settings in your AI agents are removed too.

[Manual](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.en.md) | [Changelog](https://github.com/shiyulab-tw/gemcue/blob/main/CHANGELOG.md) | [GPL-3.0 license](https://github.com/shiyulab-tw/gemcue/blob/main/LICENSE)

gemcue is developed independently by ShiyuLab. Gemini is a trademark of Google LLC. Before you use gemcue, check which terms apply to your Gemini account.
