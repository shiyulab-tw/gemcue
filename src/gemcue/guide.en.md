# gemcue rules (for agents)

One command hands work to the Gemini desktop app on this Mac, waits for it to finish and brings the results back. It uses the user's own Gemini account and plan quota; no API key is needed.

## Which way to send

| Work | Command | Where the result is |
|---|---|---|
| Review some text, an md file or a diff | `-p "request" --file FILE` | Printed to standard output |
| Code review, security scan, crypto audit, a batch of copy | `-p "request" --folder FOLDER` | New files in the folder, plus a conclusion |
| Change code or files | `-p "request" --folder FOLDER --for edit` | Written back to the original files, plus a conclusion |
| Look at an image, listen to audio, read a PDF | `-p "request" --file FILE`, repeatable | A conclusion. New files go next to the first file |
| A batch of images, audio or video | `-p "request" --folder FOLDER` | New files in the folder, plus a conclusion |
| Design ideas, app icon briefs, naming | `--folder FOLDER` (with reference material and at least one brief) | Same as above |
| Image generation | `--folder FOLDER` (same) | Exit code 7. The images stay in the Gemini chat; save them as files with `gemcue fetch ID` |

- Text only can use Chat or Task mode, decided as in the next section; Chat mode opens a new chat every time.
- With `--folder`, or `--file` pointing at images, audio, video or PDF, Task mode is used. It needs `init` to have been run once; see the next section. To attach images in Chat mode, or to choose the thinking level for images, add `--mode chat`; that does not need `init`.
- In Task mode, say in the prompt what file name to save the result as, for example "save the result as security.md".
- Chat mode only brings back the reply text; files Gemini says it saved cannot be fetched. Ask it to "write the full content in the reply, do not save a file", or use `--folder` when you need files.
- Images from Gemini's image generation stay in the chat; its file tool can only write text, so no images reach the folder. Do not ask it to save them again or draw them with code; save them as files with `gemcue fetch ID`. When one reply generates several images, Gemini merges them into one card and the tool can only get the first; to get each one, generate one image per reply and continue with `-c` for the next.
- Before sending a folder, add `--dry-run` to see which files would be sent.
- `--file -` reads from a pipe: `git diff | gemcue -p "find problems" --file -`.

## Task or Chat: follow the user

- Before sending, three things must be settled: Task or Chat mode, which model, and which thinking level (Chat mode only).
- Order: given this time (`--mode`, `--model`, `--effort`) > the project's `.gemcue.toml` > the `--for` job type > the machine default (`gemcue config default`). `--for` sets the model and thinking level only, never the mode.
- If nothing settles them, the tool exits with 2 and refuses the job. Ask the user then; do not pick one yourself and resend.
- `--folder` always means Task mode. `--file` with images, media or PDF also uses Task mode. Add `--mode chat` to attach images in Chat mode instead: PNG, JPEG, WebP, HEIC, GIF or BMP, up to 10 at a time; `--effort` applies, and a follow-up with `-c` can attach more. PDFs, audio and video cannot be attached in Chat mode. Attaching images in Chat mode brings Gemini's window to the top for about a second before it goes back, shows the file picker for a few seconds and briefly borrows the keyboard (gemcue waits for the user to stop typing first). Unless the user specifies Chat mode or a thinking level, send images in Task mode, which shows no window. With more than one image, `sent_files` in the result lists them in the order Gemini sees. Plain text with `--mode task` uses Task mode too, and Gemini's reply is still printed to standard output.
- Before sending, each job prints one line "This job uses: ..." with the actual mode, model, thinking level and where the settings came from; JSON has `mode`, `model`, `effort` and `settings_from`. Report them to the user as they are.
- When the user says "always use Task mode with the whole folder for this project", write `.gemcue.toml` at the project root; jobs sent from subfolders find it too:

```toml
mode = "task"      # task or chat
model = "neon"     # part of a model name, or fastest / strongest
effort = "high"    # Chat mode only
folder = "."       # folder attached in Task mode when --folder is not given, relative to this file
```

- With `--file`, only those files are sent and `folder` is not added. `gemcue config` lists the current project and machine settings.

## Once after installing: init

`gemcue doctor` shows how many reserved chats exist. With none, sending folders, images or media returns exit code 3. Then run `gemcue init --when-idle`: once the computer has been idle for 5 minutes, the tool brings Gemini to the front, creates the chats and puts the previous app back in front. If the user touches the computer, it stops after the current step and continues the next time it is idle; it also waits while the screen is locked or a video is playing, for up to 12 hours. The user does not need to be there. It may wait a long time, so run it in the background. The first time an account uses Task mode, Gemini shows a notice from Google, and the tool never answers it: if the result mentions it, ask the user to read it in Gemini and decide, then run `init` again. A user at the computer can run `gemcue init` directly:

- The user does two things: turn on the permission in System Settings (apps cannot do it for them) and click the Gemini window. The tool does the rest in about 30 seconds.
- It creates 3 reserved chats, so up to 3 folder or image jobs run at once. Each project (one git folder) uses its own and never shares it with another; when none are left, the exit code is 3 and `reason` is `no_spare_chat`.
- For more, add `--slots` with the total you want: to add 2 to the current 3, use `--slots 5`.
- Reserved chats are reused. Every job asks Gemini to ignore earlier content, but that cannot be guaranteed. After heavy use, run `gemcue init --renew --when-idle` to replace them all.

## Models and thinking levels

Add `--for` to every job to say what kind of work it is. When the model and thinking level are not set, the tool picks them from this table (Task or Chat follows the user; see the previous section):

| `--for` | Work | Model | Thinking level (chat mode only) |
|---|---|---|---|
| `quick` | Short copy, typos, naming | fastest | low |
| `long` | Long documents, translation, spec review | strongest | medium |
| `code` | Code review, security, crypto | strongest | high |
| `edit` | Change code or files, written back | strongest | high |
| `media` | Images, audio, video, design, image generation | strongest | n/a |

- "Fastest" and "strongest" are the first and last entries in the menu among models known to work on this account. Gemini lists its models from weakest to strongest.
- Order of precedence: what the user said this time (`--model`, `--effort`) > the project's `.gemcue.toml` > preferences set with `gemcue config` > the table. Without `--for`, the machine default (`gemcue config default`) comes last.
- Task mode (folders, images, media, PDF) has no thinking level; levels from the table and preferences are skipped, and on a new job an explicit `--effort` is ignored too. Do not pass `--effort` when continuing a Task mode job with `-c`.
- On free accounts Gemini picks the model and thinking level. Values that come from defaults, project settings or `--for` do not block the job: it is sent anyway, and `gemini_decided` in the result lists what Gemini decided. Only an explicit `--model` or `--effort` returns exit code 5.
- On paid accounts, if Chat mode is set to Auto and gemcue has not yet seen the user pick another model there, "fastest" and "strongest" also fall back to Gemini deciding the model, and `gemini_decided` lists `model`. Ask the user to pick the model they want once in Gemini's Chat mode; from the next job on, "fastest" and "strongest" work as described above.
- When a job fits none of the rows, use `long`, and report the model actually used (`model` in the JSON).
- If the user says "always review code with model X from now on", set it: `gemcue config code --model NAME --effort high`. `gemcue config` lists the current settings.

Details:

- Each account sees different models, and free accounts may not be able to choose at all. `gemcue models --json` lists the choices under `models`, one entry per mode; each entry's `fastest` and `strongest` fields are the two used above. `gemcue jobs --json` lists jobs under `jobs`.
- `--model` takes part of a name, for example `--model neon`, or `fastest` / `strongest`. With no `--model` or `--for` and no project or machine setting, the tool refuses the job.
- Models are clicked only when `usable` is `true`; `false` means unavailable on this account; `null` means not yet known.
- Unknown models are never clicked, because an unavailable one opens an upgrade page in the browser. Ask the user to pick it once in Gemini; if it works, run `gemcue models --unlock "NAME"`.
- Right after install only the currently selected model counts as known, so `--for` will not switch models until more are known.
- When no model is known to work, `fastest` and `strongest` keep Gemini's current choice without an error.
- Choosing an unavailable model returns exit code 5 and never falls back to another one. If the user did not name a model, drop `--model` and send again.
- After sending, Gemini stays on the model and thinking level used for the job; the previous choice is not restored.

## Reading the result

Add `--json` (same as `--output-format json`). Every subcommand supports `--json`, and errors come back as JSON too (`status` is `error`, with a `code`; jobs that were already sent also have `job`). Main fields:

- `schema`: version of this result format, currently 1. It goes up only when a field changes meaning
- `status`: `ok`, `needs_input`, `incomplete` (exit code 7), `refused`, `empty` or `failed` (exit code 8), `timeout`, `error`; `dry_run` for `--dry-run`
- `job`: the job ID, used to continue, wait or discard
- `reply`: the reply or conclusion
- `created`, `modified`: files already copied back to the folder
- `not_applied`: Gemini changed existing files but this job does not write back. To apply: `gemcue wait --job ID --apply`
- `conflicts`: the original changed after sending, so it was not overwritten. Gemini's version is in `stage`; compare and merge yourself
- `blocked`: hidden files or agent instruction files (such as `.github`, `CLAUDE.md`) that were not copied back and stay in `stage`. Review them before moving them yourself
- `approved`: confirmation prompts the tool clicked for the user, with the command text and time
- `asking`: the text of a prompt the tool does not recognize and left waiting
- `held_back`: files that look like secrets and were not sent
- `gemini_decided`: what Gemini decided on its own (`model`, `effort`), because this account cannot choose or because Chat mode is set to Auto. When present, do not claim the job used a specific model or thinking level
- `model_unavailable`: models that were wanted but are not available right now, with the reason Gemini gives (usually when the usage limit resets). The job used the one in `model` instead; tell the user
- `backup`: where the originals were saved before writing back
- `model`, `folder`, `stage`, `seconds`. Once another job is sent from the same project, the folder that `stage` points to holds that job's files instead. To get the original job's files, run `gemcue wait --job ID` and use the new `stage` path in its result

To get a collected reply again without touching Gemini, run `gemcue read ID --json`.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | Done | Read `reply` and the new files |
| 1 | Screen operation failed | If the result has `"sent": true`, it was already sent: pick it up with `wait --job` and do not send again. If `reason` is `chat_unknown`, gemcue does not know which chat it went to: do not wait again, ask the user to read the reply in Gemini. With a `job` but no `sent`, follow the error message (a follow-up that failed before sending can be fixed and sent again). Only with neither `job` nor `sent`, send it again once. If that fails, tell the user the exact error |
| 2 | Bad arguments | Fix the command |
| 3 | Gemini is not installed, not running, missing a permission, or `init` has not been run | If `init` is missing or the reserved chats are gone, run `gemcue init --when-idle` in the background. If `reason` is `history_off`, ask the user to turn on Gemini History from the Gemini sidebar; do not turn it on for them. If `reason` is `gemini_needs_user`, Gemini is stuck on a notice, a message or the sign-in screen: ask the user to open Gemini and deal with it before you send again, and do not keep retrying. If `reason` is `sandboxed`, your sandbox blocked gemcue: ask the user whether the same command may run outside it. If `reason` is `no_spare_chat`, all reserved chats are assigned: follow `error`. Otherwise ask the user to follow the message |
| 4 | Gemini stopped to wait for an answer | Ask the user first. With `asking`: tell the user what the prompt says, then run `gemcue wait --job ID --answer allow` (or `deny`) as they decide. Otherwise read the end of `reply` and, after asking the user, continue with `-c --job ID -p "answer"` |
| 5 | This account lacks that model, thinking level or mode | Drop `--model` and `--effort` and send again; only report back if the user chose them |
| 6 | Waited longer than `--queue` seconds: the user kept using Gemini, or all reserved chats were busy; `reason` `locked` means the screen stayed locked longer than `--lock-wait` seconds | The job was not sent. Follow the message and send later |
| 7 | Done, but the reply has generated images, files or audio that stayed in the Gemini chat and did not reach the folder; `attachments` gives the counts | Read the text reply as usual. Do not send again. Save the images as files with `gemcue fetch ID --json`; `saved` lists the paths. It waits for a 1-second pause in the user's typing; each image takes the keyboard for about 0.4 seconds, and it leaves Gemini alone while the user is looking at it. Images already saved are skipped. If it stops early because the user is busy, the result has `left` (images remaining) and `stopped` (why); just run it again. What it cannot get (images after the first in a merged card, files, audio) is named in `error`; ask the user to save those from this job's chat in Gemini |
| 8 | Gemini did not answer. `reason` is `empty_reply` when the reply was empty, and `gemini_failed` when Gemini failed partway through, with its message in `reply`. Anything else is a refusal: `reply` is only a stock line such as "I'm just a language model and can't help with that" (gemcue detects these in Chinese, English and Japanese only) | There is no answer, so do not treat it as a result. For `empty_reply`, ask again with the `-c` command in `error`. For `gemini_failed`, send the same job again. For a refusal, try a different `--model` or `--mode task`, which often works. Asking again uses more quota, so check with the user unless they already said to |
| 124 | Waited too long | Keep waiting with `gemcue wait --job ID`; do not send again |
| 128 and above | Interrupted | Pick it up with `gemcue wait --job ID`; do not send again |

While the screen is locked, jobs queue and are sent after unlocking. This does not count toward `--queue` and lasts up to `--lock-wait` seconds (default 12 hours). For jobs already sent, locked time does not count toward the wait either unless `--timeout` is given. This can take long, so run it in the background; if you cannot wait, add `--lock-wait 0` to exit 6 at once when locked. A queued job has not been sent yet: if the process is interrupted, send it again. Tasks keep running while locked, but a confirmation from Gemini waits until the screen is unlocked.

## Consent

When the user asks you to send something, that is their consent. Send it without asking again. The tool clicks Gemini's confirmation prompts for running commands, downloading Python packages and accessing the tool's own folders, and records each one in `approved`. Other prompts (sending messages, purchases, signing in) are never clicked; they return exit code 4 to you; ask the user before answering. Gemini runs ordinary commands without prompting. If the user wants to decide at every prompt, run `gemcue config --confirm ask`.

## Must follow

1. **Send only what this job needs.** Sending hands the content to Google. Use `--exclude` for unrelated files. Secret-looking files are not sent by default; add `--include-secrets` only when the user says so.
2. **Do not send twice.** If the command was interrupted or timed out, pick it up with `gemcue wait --job ID`. The job ID is printed when sending; if you lost it, `gemcue jobs` lists jobs with the `cwd` they were sent from. If it was interrupted before you saw a job ID, run `gemcue wait` first: only `reason` `nothing_pending` means it was not sent and can be sent again.
3. **Touch only your own jobs.** Other agents use the same Gemini. Always name your own job ID when continuing, waiting or giving up.
4. **Check Gemini's conclusions before passing them on.** Open the files and lines it cites; mark anything you did not check. Read any code or script Gemini produced before running it.
5. **Do not bring Gemini to the front.** Do not open it with `open`, drop files on it, or click it with mouse or keyboard tools. If it is not running, ask the user to open it: it jumps to the front when launched, so the tool never launches it.
6. Tasks can take several minutes. If your environment limits run time, run it in the background.

## Several jobs at once

Just run several commands at the same time; no coordination is needed. Jobs take turns on the Gemini window for a few seconds to send, check progress and collect. Each folder or image job takes one reserved chat: this project's own first, then an unassigned one; when those are busy the job queues. When every chat belongs to other projects the job does not queue: exit code 3, `reason` `no_spare_chat`. While the user is using Gemini, jobs also queue and leave the window alone.

## Continuing and interruptions

- `gemcue -c --job ID -p "The second one, with a dark blue background"`: continue in the same chat, reusing that job's folder. Without `--job`, the last job sent from the same working directory is used.
- `gemcue wait --job ID`: send nothing new; just wait for it and collect the results.
- `gemcue pause`, `gemcue resume`, `gemcue status`: while the user has paused gemcue, new jobs exit with code 6 and `reason` `paused`, and nothing is sent. Do not retry and do not run `gemcue resume` yourself; ask the user. Jobs already sent can still be collected with `gemcue wait`.
- `gemcue release`: give the current project's reserved chats to other projects; `--project PATH` names another project and `--list` shows who has which. Let the user decide which project gives one up; do not pick for them. Projects whose folder was deleted are released automatically.
- `gemcue clean --job ID`: discard that job. Without `--job`, collected jobs sent from the current directory are removed; jobs still waiting and jobs from other directories are kept. `--all` removes everything.
- When a reserved chat moves on to a new job, the previous job's files are set aside. A later `-c --job ID` puts them back before sending, with no user needed. If that reserved chat is busy, the follow-up waits for it. Temporary copies made for a job are kept for 1 day from their last use by default (the user can set 1 to 30 days with `gemcue config --keep-files DAYS`). After that, a follow-up with `-c` reports that the files were cleared; send it as a new job instead. Uncollected results and files listed in `not_applied`, `conflicts` or `blocked` (Gemini's changed versions) are kept for 30 days. Get them with `gemcue wait --job ID`, and add `--apply` to write them back. Records and backups made before editing files are also kept for 30 days; `gemcue clean --job ID` removes the set-aside files too.

## Using it over MCP

`gemcue mcp` runs an MCP server with five tools: gemcue_send, gemcue_wait, gemcue_read, gemcue_fetch and gemcue_doctor. Results match the command's `--json` output, plus a `next` field naming the next step. `gemcue mcp --print-config` prints setup snippets for each client.

- Every tool except gemcue_doctor needs `project_dir`, the absolute path of the project folder; each project has its own Gemini chat. It can be left out when the client declares roots.
- gemcue_send waits at most 30 seconds per call, gemcue_wait at most 45. If the job is not done, it returns `"status": "running"`; call gemcue_wait, never send again.
- If a call returned no result (timeout or cancelled), do not resend: call gemcue_wait without job to pick up this project's latest uncollected job.
- gemcue_fetch spends at most 20 seconds per call (up to 30); if it is not finished it returns `left`; call it again.
- It only sees jobs from the same project; other projects' jobs are never listed or picked up.
- While the user is using Gemini it queues for at most 10 seconds; if it cannot get in, it returns code 6. While the screen is locked, it returns code 6 at once. Either way nothing was sent.
- gemcue_send never writes changes back to your folder; the changed copies are under `stage`.

## Where the data goes

Files are first copied into `~/Gemcue`, one folder per reserved chat. The tool hands only that folder to Gemini; folders the user connected in Gemini themselves are outside its control. Only the user can read these folders. When a reserved chat moves on, the job's files are set aside. Temporary copies are kept for 1 day from their last use, and uncollected results, files not written back, records, and backups made before editing files are kept for 30 days. Expired items are cleared the next time gemcue is used, including the copies in that reserved chat's folder under `~/Gemcue`. To clear them sooner, `gemcue clean` removes collected jobs sent from the current directory and `gemcue clean --all` removes everything. Follow-ups work on the original copy and do not re-read the project; originals changed in the meantime are not overwritten and are listed in `conflicts`. Originals saved before writing back are at the location in `backup`. Never copied: `.git`, `node_modules`, virtual environments, symbolic links and files that look like secrets.
