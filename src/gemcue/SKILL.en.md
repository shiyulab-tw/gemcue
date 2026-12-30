---
name: gemcue
description: Send work to the Gemini desktop app on this Mac and bring the results back, using the user's own Gemini account with no API key. Use when the user says "use gemcue", "have Gemini review this", "show it to Gemini", "use Gemini Desktop", "ask Gemini to make an image / design an icon / suggest names", "have Gemini listen to this audio / watch this video", or when an outside model should review code, scan for security issues or review copy.
---

# gemcue

Before the first use, run `gemcue guide` and read the full rules.

1. When the user asks you to send something, that is their consent. Send it. The user can keep using other apps meanwhile, but should leave Gemini alone.
2. Pick one way to send:
   - Text, md or a diff: `gemcue -p "request" --file FILE --for quick --json`
   - An image or audio: `gemcue -p "request" --file FILE --for media --json`
   - Code review, a batch of files: `gemcue -p "request; save the result as NAME" --folder FOLDER --for code --json`
   - Change code and write it back: `gemcue -p "request" --folder FOLDER --for edit --json`
3. Task or Chat mode, which model and which thinking level follow the user's wishes: follow the project's `.gemcue.toml` or the machine default (`gemcue config default`) and add nothing; ask the user only when neither exists, then add `--mode task` or `--mode chat`. Plain text can use Task mode too. If this is not settled, the tool exits with 2 and refuses the job; ask the user then, do not pick one yourself and resend. The first line of each job shows the mode, model and thinking level actually used; report them to the user as they are.
4. Also add `--for` for the job type; it picks the model and thinking level when they are not set: `quick` short copy, typos, naming; `long` long documents, translation, specs; `code` code review, security, crypto; `edit` changing files; `media` images, audio, video, design, image generation. If none fits, use `long`. Add `--model` only when the user names a model.
5. To send several jobs, just run them at the same time; they queue on their own. Keep the `job` (job ID) from each result and continue with `-c --job ID -p "..."`.
6. Check the exit code: 0 done; 3 means Gemini is not running, a permission is missing or `init` has not been run. Follow the message and do not open Gemini yourself; if `init` is missing, run `gemcue init --when-idle` in the background. 4 means Gemini is waiting for an answer; ask the user first. With `asking`, run `gemcue wait --job ID --answer allow` (or `deny`); without it, answer with `-c`. 6 means nothing was sent. If `reason` is `paused`, the user paused gemcue: do not retry or resume, ask first; otherwise send later. 7 means it finished but generated images or files stayed in the Gemini chat; `attachments` has the counts. Do not send again; save the images with `gemcue fetch ID --json` (it waits for a 1-second pause in the user's typing; each image takes the keyboard for about 0.4 seconds), and tell the user to save whatever `error` says it could not get from that job's chat in Gemini. 8 means Gemini refused and `reply` is not an answer: ask again with another `--model` or with `--mode task`, checking with the user unless they already said to. 124 or an interruption: pick it up with `gemcue wait --job ID` and do not send again. 1 with `"sent": true` in the result also means it was already sent; use `wait` too. If `reason` is `chat_unknown`, do not wait again; ask the user to read the reply in Gemini. Apart from 8, send again only when the result has neither `job` nor `sent`. Otherwise follow the error message. If the reply was cut off or lost, run `gemcue read ID --json` to get it again without touching Gemini.
   - While the screen is locked, jobs queue until it is unlocked, for up to 12 hours, so always run in the background. If you cannot wait, add `--lock-wait 0` to exit 6 at once when locked.
7. Check Gemini's conclusions yourself before passing them on. Show any images it produced to the user directly.
8. Images from Gemini's image generation stay in the Gemini chat and do not reach the folder; the exit code is 7. Do not ask it to save them again or draw them with code; save them with `gemcue fetch ID --json`, and for whatever it cannot get (named in `error`) tell the user to open that job's chat, right-click the image and choose Save Image.
