## gemcue: hand work to Gemini on this Mac

Use `gemcue` to send work to the Gemini desktop app with the user's own Gemini account (no API key): code or copy review, security scans, naming, image generation, listening to audio, watching video.

- Before the first use, run `gemcue guide` and follow it.
- Examples:
  - `gemcue -p "Review this copy" --file copy.md --for quick --json`
  - `gemcue -p "Run a security scan; save it as security.md" --folder ./src --for code --json`
  - `gemcue -c --job ID -p "Now fix point 2" --json` (continue a job)
- Task or Chat mode follows the user's wishes: follow the project's `.gemcue.toml` or the machine default (`gemcue config default`); ask the user only when neither exists, then pass `--mode task` or `--mode chat`. Exit code 2 means this was not settled.
- Exit codes: 3 means not ready. If `reason` is `no_spare_chat`, `history_off` or `gemini_needs_user`, follow `error`; otherwise (Gemini not running, permission missing or `init` not run) run `gemcue doctor` and pass its steps to the user, do not change system settings yourself. 6 means nothing was sent. If `reason` is `paused`, the user paused gemcue: do not retry or resume, ask first; otherwise send later. 4 means Gemini is asking; ask the user, then `gemcue wait --job ID --answer allow` (or `deny`). 7 means done, but images or files stayed in the chat; do not send again, run `gemcue fetch ID --json`. 8 means Gemini refused and gave no answer; ask again with another `--model` or with `--mode task`, checking with the user unless they already said to. 124, an interruption, or 1 with `"sent": true`: pick it up with `gemcue wait --job ID`, do not send again. If `reason` is `chat_unknown`, do not wait again; ask the user to read the reply in Gemini.
- Jobs can take minutes; run them in the background. Do not open, click or type into Gemini yourself.
