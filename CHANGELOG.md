# Changelog

All notable changes to gemcue are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.1.13]

### Fixed

- Attaching images in Chat mode now works when Gemini's window is on a second display and fully covered by other windows. Previously, the file picker failed to open, and the job returned an error without sending anything.

## [0.1.12]

### Added

- Images can be attached in Chat mode. Add `--mode chat` to send up to 10 PNG, JPEG, WebP, HEIC, GIF or BMP images in a regular chat, with your choice of thinking level and without using a reserved chat. Follow-ups with `-c` can attach more images. Attaching images brings Gemini's window to the top for about a second, and then your windows return to their previous order. Without `--mode chat`, images still use Task mode, which shows no window.

### Changed

- gemcue now switches the model and thinking level using Next Model and Previous Model in Gemini's menu bar. This no longer borrows the keyboard, and it works while Gemini's window is minimized. Previously, it opened the model menu, which borrowed the keyboard. If the window was minimized, it also had to wait until you were away and then show the window.

### Fixed

- gemcue now works when Gemini's sidebar is collapsed: it expands the sidebar automatically. Previously, it reported the reserved chats as missing, and running `gemcue init` created them all again.
- Text-only jobs in Task mode now return only the answer. Previously, replies ended with a file list and job summary.
- When a prompt file is not UTF-8, gemcue now says so instead of failing with an internal error.
- If Gemini's input box has an unsent attachment, gemcue now waits until you send or remove it. Previously, it sent your attachment along with its own message.
- gemcue now clicks Allow only when Gemini's prompt names gemcue's exact working folder and no others. Previously, it also accepted similarly named folders, such as `slot-1 copy`, or prompts listing additional folders.

## [0.1.11]

### Fixed

- When Gemini is stuck on a screen that needs your attention, such as a Google notice or a subscription message, gemcue now says so. It used to report that Gemini was slow, so AI agents kept retrying the job. It could also report that the account has no Task mode, which setup remembered, or that the reserved chats were gone, and running `gemcue init` then created them all again. Sending now stops with exit code 3 and the reason `gemini_needs_user`. If setup told you that your account has no Task mode even though it does, run `gemcue init` again.
- `gemcue doctor` also notes when Gemini is not showing its input box.
- When an image cannot be saved because a file with the same name already exists, gemcue now reports that regardless of your macOS language. Outside English and Traditional Chinese it used to report that the save panel did not close. Existing files were never replaced.
- If the save panel is closed before Save is clicked, for example while macOS is asking for access to the folder, gemcue reports that the image was not saved instead of a missing file.

## [0.1.10]

### Fixed

- Setup works when Gemini is shown in English. The window title is written differently in each language, and gemcue only recognized the Chinese, Japanese and Korean form, so `gemcue init` always timed out waiting for the new chat. The format now comes from Gemini's own language file, which also covers languages such as French and German.
- On free accounts, chat jobs no longer fail after a folder job. Task mode can use a model that Chat mode cannot, and gemcue kept clicking the locked one, which opened the upgrade page in the browser. The two modes are now tracked separately, and Chat mode uses Auto. The same applies to a paid account whose Chat mode is set to Auto, until the user has picked another model there once.
- When Chat mode stays on Auto, the result now says that Gemini decided the model (`gemini_decided`) instead of implying that the strongest one was used.
- `fastest` no longer picks Auto when Gemini is shown in English.
- Generated images that Gemini shows in a different kind of card are now recognized. The job was reported as an empty reply although the image was there. `gemcue fetch` counts again for such jobs, so images missed by earlier versions can still be saved.
- Images can be saved on a Mac that is not set to English. gemcue only knew the English names of the Documents, Downloads and Desktop folders, so it did not recognize the folder shown in the save panel and saved nothing. It now knows them in every language macOS supports.
- Saving images works when the save panel ignores the first click on Save.
- The first time an image is saved, macOS asks for access to the folder. gemcue now asks before saving, waits up to two minutes for the answer and says what to click. Without access nothing is saved, so no stray file is left behind, and gemcue says which app needs access.
- Gemini's window is minimized again after gemcue had to show it.

## [0.1.9]

### Changed

- Messages and the installer say Grok Build, formerly Cursor.

### Fixed

- Reserved chats further down Gemini's sidebar are found again. Gemini only fills in the rows on screen, so after restarting Gemini older chats looked deleted and gemcue suggested creating them again. gemcue now scrolls the sidebar in the background to find them, only while you are not using Gemini.
- When Gemini is slow to show the text, gemcue waits instead of reporting that the text does not fit.
- Text that gemcue leaves in the input box no longer blocks later jobs. It is cleared by the next job, and text you typed yourself is still never touched.
- When Gemini does not respond to Send, gemcue waits 30 seconds instead of 5 before reporting that the job was not sent.
- When the screen locks or Google's Task mode notice appears late, right after Send, gemcue no longer reports a job as not sent while Gemini may still send it.
- When gemcue cannot tell which chat a sent message went to, it asks you to read the reply in Gemini. It no longer also suggests waiting again, which could not work.

## [0.1.8]

### Added

- `gemcue connect` sets up the AI agents on this Mac to use gemcue in every new chat. It installs the skill for Claude Code, GitHub Copilot, Antigravity, Cursor and opencode, and adds gemcue to Codex, which needs MCP because of its sandbox. The Codex config is backed up first. `gemcue connect --remove` undoes it.
- The installer version runs this at the end of setup, and again after each install, so installed skills stay up to date. Claude Code and Codex are also connected when you install them later. If Orca keeps separate Claude settings, the skill is added there too. The installer's first page says what gemcue adds to your Mac. If you undo it or edit the skill yourself, later updates leave that alone.
- Uninstall gemcue from the right-click menu, or with the Uninstall gemcue app in the disk image. It removes the app, the command, and what gemcue added to your AI agents, and moves its temporary files to the Trash. Records, backups and chats in Gemini stay, and anything gemcue did not create is left alone.

### Changed

- Temporary copies of your files are kept for 1 day instead of 30. Use `gemcue config --keep-files DAYS` to keep them for up to 30 days. Records, backups, uncollected results and files not written back are still kept for 30 days.
- `folder` in `.gemcue.toml` must be inside the project, and the job's first line shows which folder is attached. Before, a project you downloaded could name any folder on your Mac.
- More kinds of key files are left out of jobs.
- Messages, the agent guide and the README were reviewed again in all three languages. The README also says how much memory gemcue uses.

### Fixed

- When permission is turned on during setup, the macOS permission prompt closes by itself.
- If an older gemcue installed with uv is still on the Mac, setup and `gemcue doctor` say so, because Terminal uses that one first.

## [0.1.7]

### Fixed

- After every install, including installing the same version again, gemcue opens by itself and checks the permission, Gemini, the reserved chats and the defaults. It stops at the first thing that is missing and continues when you fix it. Before, reinstalling the same version showed nothing, and on a Mac that was set up before, guidance ended after the permission without saying that Gemini was closed.
- Reinstalling while the permission card was still waiting now starts the new copy. Before, macOS brought the old card to the front and nothing else happened.
- Accounts without a model choice skip the suggested settings step, because Gemini picks the model for them.
- Panel buttons are small and light, so the screen above them stays the focus. The permission card no longer has an empty line.
- The wording of the panel, the permission card and the right-click menu was reviewed in all three languages.
- macOS shows its own permission prompt, with Deny as the default button, only the first time. The gemcue card explains that closing it with Deny is fine.

## [0.1.6]

### Fixed

- On Macs with a notch or a full menu bar, macOS can hide the gemcue icon. The panel then opened below the menus of the app in front. It now opens at the top right of the screen and says why the icon is missing.
- After installing or updating on a Mac where gemcue was already set up but its permission is missing, gemcue now opens the permission page and guides you. Before, nothing appeared.
- After installing, the panel opens once so you can see that gemcue is running.
- The panel no longer has an arrow, which pointed at nothing when the icon was hidden.
- The panel shows Pause and Resume only when gemcue can send jobs. While the permission is off or Gemini is closed, it shows only the button for the step you need to take first.

## [0.1.5]

### Added

- The menu bar icon's right-click menu shows the version and can check for updates. It contacts GitHub only when you choose Check for Updates.

### Changed

- The landing page has a 30-second demo video in each language.
- Gemini CLI is no longer listed as an agent, because Google replaced it with Antigravity CLI. `agents-md --target gemini` still works.
- After sending, Gemini stays on the model and thinking level the job used. Before, gemcue switched back to the previous choice, which also opened the menu a second time.
- `fastest` picks the fastest named model instead of Auto, unless Auto is the only one available.
- Supported Gemini desktop version is now 1.159. 1.153 is no longer tested.
- Japanese wording: messages now use the software term for replies from Gemini instead of the one for replies from people.

### Fixed

- When several projects use reserved chats at the same time, jobs no longer fail with a message that the chat may have been deleted, and `gemcue init` no longer replaces a chat it failed to read once.
- When a usage limit is reached while the wanted model is already selected, the job now reports the limit and its reset time instead of a thinking level error, and `strongest` or `fastest` moves on to the next available model.
- When an agent's sandbox blocks gemcue's own folder, the job ends with exit code 3 and `reason` `sandboxed`, with what to do next. The README now recommends MCP for Codex.
- gemcue now recognizes Gemini's prompt to download Python packages and clicks Allow, as the README describes. Before, the job stopped with exit code 4. With `--confirm ask` it still stops.
- When Gemini is hidden with Command + H, a job that changes the model now waits until you pause for 20 seconds, shows the window for the change, then hides it again. Before, the job failed with "Cannot open the model menu".
- When Gemini's window is closed, the message now says so instead of only mentioning another desktop.
- When Gemini's window is minimized or hidden, a job that makes an image no longer ends as if there were no image. It ends with exit code 7, and `gemcue fetch` shows the window briefly to save the image.
- When Gemini fails partway through a reply, the job now ends with exit code 8 and `reason` `gemini_failed`, with the message Gemini shows. Before, it ended with exit code 4 as if Gemini had asked a question, and `reply` held the replies to earlier jobs.
- When Gemini shows no activity for 10 minutes, the job now ends with exit code 124 and can be picked up with `gemcue wait`.
- When Gemini returns nothing at all, the job now ends with exit code 8 and `reason` `empty_reply` instead of success.

## [0.1.4]

### Changed

- The arrow of the menu bar panel has the same color as the panel.

### Fixed

- `gemcue fetch` works again. In all earlier versions it failed every time, so images could not be saved.
- On Gemini 1.159, saving an image keeps Gemini in the background and no longer opens the image editor or a menu.
- `gemcue fetch` counts the images again if they could not be counted when the job finished, for example when two jobs finished at the same time.
- gemcue no longer crashes when Gemini has no open window, its window is on another desktop, or Gemini does not respond. It says what to do instead. All earlier versions had this problem.
- When Gemini is open but not responding, jobs wait and are sent once it responds again, and `gemcue doctor` reports it.
- Unexpected errors are returned as JSON with an exit code, like other errors.

## [0.1.3]

### Added

- Setting for when the strongest model reaches its usage limit: use the next one and say so, or hold the job and have the agent ask you. Right-click the menu bar icon, or run `gemcue config --limit next|ask`.

### Changed

- Up to 50 reserved chats instead of 10.
- The uv install command points to the released version.
- First setup says when it clicks Allow for the gemcue folder.

### Fixed

- When the strongest model reaches its usage limit, gemcue says which model it used instead and when the limit resets, and goes back to the strongest one afterwards. Before, it switched without saying so and stayed on the other model. If every usable model is at its limit, nothing is sent.
- `gemcue init` replaces reserved chats that are no longer used, instead of leaving them to take up places.
- If Google's Task mode notice stays open for 10 minutes, the job is kept so it can be picked up with `gemcue wait` instead of being sent twice.
- After you accept the notice, gemcue waits longer for Gemini to start before deciding it was declined.
- Short answers about language models are no longer mistaken for refusals.
- When several chats in Gemini have the same title, such as replaced reserved chats, gemcue picks the right one.

## [0.1.2]

### Fixed

- First setup in 0.1.1 did not recognize Gemini's request to allow the `~/Gemcue` folder and stopped there. It is recognized again.

## [0.1.1]

### Added

- Japanese for the menu bar app, the permission card, command messages, help and agent rules.
- Exit code 8 when Gemini replies with a stock refusal instead of an answer, with advice on what to try next.
- Language setting: right-click the menu bar icon and choose Language, or run `gemcue config --lang zh|en|ja|auto`.

### Fixed

- First setup on an account that has never used Task mode: gemcue now waits while you read Google's notice instead of stopping with an unrelated error.
- When Gemini History is off, gemcue says so before sending anything.
- A slow thinking level menu no longer fails the job; the menu is opened again, and the job queues if it still does not appear.

## [0.1.0]

### Added

- `gemcue` command that sends a job to the Gemini desktop app on macOS and returns the result, using your own Gemini account with no API key.
- Chat mode for text, and Task mode for folders, images, audio, video and PDF files.
- Jobs run while Gemini stays behind other windows, and several agents can send jobs at the same time.
- `gemcue init` creates reserved chats, one set per project, and can run while you are away with `--when-idle`.
- Choice of mode, model and thinking level per job, per project (`.gemcue.toml`), by job type (`--for`) or as a machine default (`gemcue config`).
- Agent setup through a skill, an `AGENTS.md` section, an MCP server, or `gemcue guide`.
- `gemcue fetch` to save images generated by Gemini.
- Follow-up, wait, re-read and clean-up commands: `-c`, `wait`, `read`, `jobs`, `release` and `clean`.
- `gemcue pause`, `resume`, `status`, `models` and `doctor`.
- Menu bar icon, included with the installer, showing job status with Pause and Resume.
- Safeguards for your files: Gemini works on copies, secret-looking files are held back, and existing files change only with `--for edit` or `--apply`.
- JSON output and documented exit codes for every command.
- Messages, help and agent rules in Traditional Chinese or English.
- Installer for Apple silicon Macs with macOS 15 or later, or installation with uv.
- Guided setup after the installer: it opens the permission page in System Settings, opens Gemini, creates the reserved chats and applies the suggested settings, without Terminal.
