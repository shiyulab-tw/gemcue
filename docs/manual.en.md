# gemcue manual

[繁體中文](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.md) | [日本語](https://github.com/shiyulab-tw/gemcue/blob/main/docs/manual.ja.md) | [Back to README](https://github.com/shiyulab-tw/gemcue/blob/main/README.en.md)

## Command examples

```bash
gemcue -p "Point out the awkward sentences" --file copy.md
gemcue -p "Any typos in this poster?" --file poster.png
gemcue -p "Compare the colors of these two posters" --file poster-a.png --file poster-b.png --mode chat
gemcue -p "Run a security review and save it as security.md" --folder ./project
gemcue -p "Fix the typos on the login page" --folder ./project --for edit
gemcue -p "Suggest 10 app names from brief.md; save them as names.md" --folder ./naming
```

## Runs in the background

Gemini stays in the background while jobs are sent and does not come to the front. As long as you do not interact with Gemini at the same time, you can keep using other apps. Switching the model or thinking level also happens in the background, even when the window is minimized; Gemini stays on that model and does not switch back. You will see Gemini's window only in these three cases:

| When | What you see |
|---|---|
| Attaching images in Chat mode (`--mode chat` with images) | Gemini's window comes to the top for about a second, then goes back to where it was. A corner of the macOS file picker appears at the bottom right of the screen, and the picker closes after a few seconds. The app you are using stays active. The file picker opens in gemcue's folder; once the images are attached, it resets to the folder you last used in Gemini. If Gemini's window is minimized or hidden, gemcue waits until you have not used the keyboard or mouse for 20 seconds, temporarily shows the window, and returns it to its previous state when done |
| Running `init` (at setup, or later to add, replace or recreate reserved chats) | Switches to Gemini's window. It can also be set to run automatically while the computer is idle |
| Running `gemcue models` to list models, using the strongest or fastest model for the first time, or when Gemini has no direct way to switch models | The model menu opens. If Gemini's window is minimized or hidden, gemcue waits until you have not used the keyboard or mouse for 20 seconds, temporarily shows the window, and returns it to its previous state when done |

No other jobs show the window, including sending folders, images, audio, video and PDFs in Task mode. Images use Task mode by default; leave out `--mode chat` if you do not want to see the window.

If you are using Gemini when a job starts, the job waits in line and leaves your window alone. A job sent from the command line waits up to 15 minutes by default, or up to 12 hours while the screen is locked, and is not sent after that.

Three things borrow the keyboard for a moment. Keystrokes during that moment may be lost, and the arrow keys, Space and Return may trigger Gemini's menu:

- Attaching images in Chat mode: waits for a 1-second pause in typing and takes about 0.4 seconds each time. This happens three times per job when the file picker is in column view.
- Saving images with `gemcue fetch`: usually does not borrow the keyboard. If a Gemini menu has to be opened, it waits for a 1-second pause in typing and takes about 0.4 seconds per image.
- Running `gemcue models`, using the strongest or fastest model for the first time, or when Gemini has no direct way to switch models: gemcue opens the model menu instead.

Several agents can send jobs at the same time. Jobs take turns for a few seconds to send, check progress and collect; the rest runs in parallel.

It works with the Gemini window behind other windows, minimized or hidden. Keep the Gemini window open and on the desktop you are using: if it is closed or on another desktop space, macOS accessibility cannot see it, so the tool stops and tells you. If Gemini's sidebar is collapsed, gemcue expands it first to read the chat list and leaves it open.

## Install

You need an Apple silicon Mac with macOS 15 or later, and the Gemini desktop app signed in to your account. gemcue normally uses about 40 MB of memory, plus about 50 MB for each running job, which is released when the job ends. Gemini History must be on; without it, chats are not saved and gemcue cannot get results back. There are two ways to install; pick one:

| Method | Details |
|---|---|
| [Installer](https://github.com/shiyulab-tw/gemcue/releases/latest) | Download and open the `.dmg`, double-click the installer inside and follow the steps. No need to install Python or uv. Includes the menu bar icon, and only gemcue itself needs permission to control your Mac |
| [uv](https://docs.astral.sh/uv/) | One command, for people who already use uv or want to change the source. No menu bar icon, and the app you run commands from needs that permission |

### Installer

When the installer finishes, gemcue opens by itself, its icon appears in the menu bar and it walks you through setup. No Terminal needed. The top right of the card shows where you are, such as "Setup 1/4", and each step leads into the next once it is done:

1. Turn on access: the Device Control and Data Access page in System Settings (Accessibility on earlier macOS versions) opens by itself, with a small permission card next to it. Turn on gemcue in the list and enter an administrator password if asked. The card closes by itself.
2. Open Gemini: click **Open Gemini** and sign in. If it is not installed, click **Download Gemini** to get it from the official page.
3. Create the reserved chats: gemcue does this and the card shows its progress. When asked, click the Gemini window; gemcue then works for about 30 seconds. The first time a Google account uses Task mode, Gemini shows a notice from Google. Read it and decide whether to continue.
4. Apply the suggested settings: click **Use Suggested Settings**. When setup is done, gemcue adds a short guide to the AI agents on this Mac and connects Codex if it is installed. Then start a new chat with your AI agent and ask it to use gemcue for the task. For example: "Use gemcue to check this document."

It is fine to stop halfway. Click the menu bar icon and press the main button on the card to carry on from the first unfinished step. Accounts without Task mode can send text only, and the card says so.

### uv

The uv method needs git; on a new Mac, run `xcode-select --install` first to get the Command Line Tools. Then run:

```bash
uv tool install git+https://github.com/shiyulab-tw/gemcue@v0.1.13
```

After installing, run:

```bash
gemcue init
gemcue config default --mode chat --model strongest --effort medium
```

`init` runs once and asks you for two things:

1. Turn on access. `init` opens the Device Control and Data Access page in System Settings (Accessibility on earlier macOS versions); enable the app you run commands from (your terminal, for example). That permission covers the whole app: any other program run inside it can also control your screen. `gemcue doctor` shows which app to enable; when run inside the Claude desktop app, it is listed as "Claude Code".
2. Click the Gemini window. The tool then creates 3 reserved chats and clicks Allow for `~/Gemcue`. The first time a Google account uses Task mode, Gemini shows a notice from Google. Read it and decide whether to continue.

If the settings page has been closed, reopen it with:

```bash
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
```

If you are away from the computer, use `gemcue init --when-idle` for step 2: once the computer has been idle for 5 minutes, the tool brings Gemini to the front, creates the chats, then puts your previous app back in front. If you use the keyboard or mouse, it stops after the current step and resumes the next time your Mac is idle, waiting up to 12 hours. It also keeps waiting while the screen is locked or a video or presentation is playing.

### Defaults

**Use Suggested Settings** in the installer version and the `config default` line above set the same values: a regular chat when no folder, media or PDF is attached, the strongest model your account can use and a medium thinking level. A job that names no mode uses this one. The model and thinking level apply only when a job does not name them, has no `--for` and the project sets none. With `--for`, the job type decides; change what a type picks with `gemcue config <type>`, for example `gemcue config code --model strongest --effort high`. To override them for a single job, add `--mode`, `--model` or `--effort`. If nothing settles them, gemcue does not pick for you: it rejects the job and tells the agent to ask you first.

### Reserved chats

The 3 chats created during setup handle jobs with folders, images, audio, video or PDFs. Images sent with `--mode chat` use a regular chat instead and do not take up a reserved one. Each project gets its own, and takes more when it sends several jobs at once; a chat assigned to one project is never used by another. When you run out, `gemcue init --slots 5` brings the total to 5. Chat mode jobs open a new chat every time and do not count.

## Connect your agent

Pick one:

| Your agent | What to do |
|---|---|
| Claude Code, GitHub Copilot, Antigravity, Grok Build, opencode or Codex | The installer version connects them during setup, and connects agents you install later. With uv, run `gemcue connect` once; it covers new chats in every project |
| Another agent that reads `AGENTS.md` | Run `gemcue agents-md --write` in the project folder |
| Codex (manual setup) | Run `gemcue mcp --print-config` and paste the Codex section into `~/.codex/config.toml`. Codex runs commands in a sandbox by default, which blocks `gemcue`, so it needs MCP |
| Supports MCP | Run `gemcue mcp --print-config` and paste the matching snippet into the agent's settings |
| Anything else that can run a command | Have it run `gemcue guide` first |

For MCP in Claude Code, one line is enough:

```bash
claude mcp add gemcue -- gemcue mcp
```

`agents-md` adds only its own section and leaves the rest of the file alone. Add `--remove` to take it out, with the same `--target` if you used one. Jobs sent over MCP never change your existing files: the edited copies are under `stage` in the result. To write changes back directly, use the CLI with `--for edit`.

Every command accepts `--json`, and errors come back as JSON too. Messages, help and the agent rules come in Traditional Chinese, English and Japanese, and follow the system language. To pick one, right-click the menu bar icon and choose Language, or run `gemcue config --lang ja` (`zh`, `en`, `ja` or `auto`).

## Menu bar icon

After using the installer, gemcue opens by itself; you can also open it later from the Applications folder. Its icon appears in the menu bar and not in the Dock.

| Icon | Status |
|---|---|
| `>g_` | Idle. The underscore blinks while a job is running |
| `>g‖` | Paused |
| `>g!` | Not set up yet, or needs attention: Gemini is not open, for example, or permission is off |

While setup is unfinished, click the icon and press the main button on the card to carry on.

Once set up, click the icon to see how many jobs are running and queued, up to 3 of them by project name. It also tells you when Gemini is closed or permission is off. What was sent is never shown.

**Pause** blocks new jobs from every agent. Jobs already sent still finish and are collected. The pause lasts until you choose **Resume**, even after a restart. Right-click the icon to open it at login, choose the language, decide whether to use the next model or ask you first when the strongest one reaches its usage limit, see the version and check for updates, or quit gemcue. It contacts GitHub only when you choose **Check for Updates**. Quitting removes only the icon; sending jobs is not affected.

There is no icon when you install with uv. Use the commands instead: `gemcue pause`, `gemcue resume` and `gemcue status`.

## Save generated images

Images Gemini generates stay in the chat instead of landing in your folder. When that happens, gemcue exits with code 7, and you can use the job ID to save them:

```bash
gemcue -p "Draw an app icon from brief.md" --folder ./icon
gemcue fetch JOB_ID
```

They are saved to `gemcue-JOB_ID` inside that folder. When one reply contains several images, only the first can be saved; for more, generate one at a time and continue with `gemcue -c -p "Now a dark version"`.

## Permission

Telling your agent to send a job counts as your approval, so you are not prompted again during the job. Gemini runs ordinary commands without asking. When it does prompt, to run certain commands, download Python packages or access `~/Gemcue`, the tool clicks Allow and records it in the result. It does not answer other prompts, such as sending a message or buying something; those go back to the agent. To have the agent ask you at every prompt instead, run `gemcue config --confirm ask`. This setting is recommended for files from unknown sources, because such files may contain hidden text that tells Gemini to run commands.

## Your files

- Before sending a job, the tool copies your files into `~/Gemcue` and hands Gemini only those copies, never your project folder. What Gemini's commands can access is up to Gemini. Folders you connected in Gemini yourself are outside this tool's control.
- Use `--dry-run` to list what would be sent. Files such as `.env`, private keys and `.ssh` are held back by default. Whatever you send goes to Google.
- New files Gemini creates are copied back to your folder. Existing files are only updated with `--for edit` or `--apply`, and never if they changed in the meantime.
- Hidden files and agent instruction files such as `CLAUDE.md` or `AGENTS.md` are never copied back, so they can't be run or followed automatically later.
- Temporary copies made for a job are kept for 1 day from their last use so you can ask for changes; run `gemcue config --keep-files DAYS` to keep them for 1 to 30 days. Uncollected results, files Gemini changed that have not been written back, records of requests and replies, and backups made before editing files are kept for 30 days. Expired items are cleared the next time you use gemcue. When a reserved chat moves on to another job, this job's copies are set aside and put back when you follow up. Follow-ups work on that original copy and do not re-read your folder; files you changed in the meantime are never overwritten and show up under conflicts. Before writing a change back, the tool backs up your original file. To remove them sooner, `gemcue clean` clears collected jobs sent from the current folder, and `gemcue clean --all` clears everything, including jobs not yet collected. Both also remove the records and the backups made before editing files.

## Limits

- Folder, image, audio, video and PDF jobs use the reserved chats `init` created, 3 by default. Each project uses its own and never shares with another. Sending several jobs at once uses several chats, and further jobs wait in line while they are busy. Once every chat belongs to other projects, a new project cannot send until you add one, or run `gemcue release` in a project you no longer use. When a project's folder is deleted, its chats are released automatically. Chat mode jobs have no such limit.
- Chat mode can attach only images: PNG, JPEG, WebP, HEIC, GIF and BMP, up to 10 at a time. Send other files in Task mode.
- Your Gemini plan decides which models you can pick. Free accounts cannot pick; Gemini decides. The defaults still have to be set once: the installer version saves them during setup, or shows **Use Suggested Settings** if it could not; with uv, run `gemcue config default`. Locked models open an upgrade page when clicked, so the tool only clicks models it knows work. Right after installation, only the currently selected model is known to work, so `--for` does not switch models yet; select the model in Gemini and run `gemcue models` once, or run `gemcue models --unlock "<name>"` with the exact name `gemcue models` shows, and gemcue will switch models by job type from then on.
- The reserved chats are reused, so earlier work can influence later results. Run `gemcue init --renew` to replace them all. The old chats stay in Gemini's sidebar; delete them if you like.
- Reply collection borrows the clipboard briefly, then restores it. Clipboard managers may keep Gemini's reply.
- The tool drives Gemini's window through macOS Accessibility, so a Gemini update may require an update here. Supports Gemini desktop 1.159. `gemcue doctor` tells you whether your version is supported.

Full rules, exit codes and JSON fields: [guide.en.md](https://github.com/shiyulab-tw/gemcue/blob/main/src/gemcue/guide.en.md).

## Uninstall

If you used `gemcue agents-md` in a project, first run `gemcue agents-md --remove` there, with the same `--target` if you used one.

**Installer version**: Right-click the menu bar icon and choose **Uninstall gemcue…**. If you cannot find the icon, open **Uninstall gemcue** in the disk image. This removes the app, the Terminal command, gemcue settings, its Accessibility permission and login item, and the gemcue instructions and settings in your AI agents. Temporary copies made for jobs are moved to the Trash. Records of requests and replies, and backups made before editing files, are kept in `~/Library/Application Support/gemcue`; the backup made before adding gemcue to Codex is kept at `~/.codex/config.toml.before-gemcue`. Your files, chats in Gemini, AI agent chat history, and other settings are not affected. If your Mac has more than one user account, settings for the other accounts are not removed; run `gemcue connect --remove` in each of those accounts first.

**uv version**:

1. Run `gemcue connect --remove` to remove the gemcue instructions and settings from your AI agents. If you set up MCP yourself, remove gemcue from your AI agent settings.
2. Run `uv tool uninstall gemcue`.
3. Delete `~/Gemcue` and `~/Library/Application Support/gemcue`. They hold file copies, logs, replies, original file backups, and settings.

If both versions are installed, the terminal uses whichever comes first in `PATH`. Keeping only one is recommended. They share the same settings. To keep using the uv version after uninstalling the installer version, run `gemcue init` and `gemcue connect` again.

## Development

The tests need macOS and Python 3.11 or later, and never touch Gemini. Run them from the root of the source tree:

```bash
pip install .
python -m unittest tests.test_offline
python site/build.py --check
```

The last line checks that the landing page matches its source.

## License

[GPL-3.0](https://github.com/shiyulab-tw/gemcue/blob/main/LICENSE). You may use, change and redistribute gemcue, and charge for it. If you redistribute a changed version, publish its source under the same license. The gemcue name and icon are not covered: give a changed version its own name and icon. You may say it is based on gemcue. See [NOTICE](https://github.com/shiyulab-tw/gemcue/blob/main/NOTICE). Licenses for Python and the other open source components inside the installer are listed in [THIRD-PARTY-LICENSES.txt](https://github.com/shiyulab-tw/gemcue/blob/main/packaging/macos/THIRD-PARTY-LICENSES.txt).

gemcue is developed independently by ShiyuLab. Gemini is a trademark of Google LLC. gemcue may stop working if Google changes the Gemini app or its policies. Before using gemcue, check the terms that apply to your Gemini account. When Gemini asks to run a command, download Python packages or access `~/Gemcue`, gemcue clicks Allow and Gemini proceeds. To decide yourself each time, run `gemcue config --confirm ask`.
