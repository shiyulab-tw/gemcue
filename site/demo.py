import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build import FONTS, HERE, TEXT, terminal, words

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
W, H, SCALE = 1280, 720, 1.5
OUT = HERE.parent / "docs"
BUSY = {"zh-Hant": "正在回覆", "en": "Replying", "ja": "回答中"}
NAMES = {"zh-Hant": "demo.gif", "en": "demo.en.gif", "ja": "demo.ja.gif"}

FRAMES = ([(0, 400)] + [(t, 90) for t in range(420, 2460, 85)] + [(2500, 300), (2800, 450), (3300, 600)]
          + [(3300 + i * 600, 600) for i in range(1, 5)] + [(6300, 500)]
          + [(6300 + i * 500, 500) for i in range(1, 11)])

CSS = f"""
.scene {{ position: relative; width: {W}px; height: {H}px; overflow: hidden }}
.scene * {{ animation-play-state: paused !important; animation-delay: calc(var(--t) * -1ms) !important }}
.scene .monitor {{ position: absolute; left: 40px; bottom: 36px; width: 1100px; margin: 0; padding: 20px }}
.scene .tube {{ min-height: 0; padding: 28px 34px; font-size: 23px; line-height: 38px }}
.scene .tube div {{ min-height: 38px }}
.scene .log {{ font-size: 19px }}
:lang(en) .scene .log {{ font-size: 18px }}
.scene .tube::after {{ background: repeating-linear-gradient(180deg, rgba(0, 0, 0, .2) 0 2px, transparent 2px 4px) }}
.gem {{ position: absolute; right: 40px; top: 36px; width: 720px; height: 470px; border-radius: 18px; background: #FBF8F1; border: 1px solid var(--rule); box-shadow: 0 16px 40px rgba(60, 48, 28, .12) }}
.bar {{ display: flex; align-items: center; gap: 10px; height: 46px; padding: 0 18px; border-bottom: 1px solid var(--rule); font-size: 19px; color: var(--muted) }}
.bar i {{ width: 13px; height: 13px; border-radius: 50%; background: var(--rule) }}
.bar b {{ flex: 1; text-align: center; margin-right: 69px; font-weight: 400 }}
.chat {{ padding: 18px 26px; display: grid; gap: 12px; font-size: 22px; color: var(--muted) }}
.chat .me {{ justify-self: end; background: var(--paper); border-radius: 18px; padding: 8px 20px; color: var(--ink) }}
.chat .line {{ height: 11px; border-radius: 6px; background: var(--rule) }}
.busy {{ display: flex; align-items: center; justify-content: flex-end; gap: 11px; height: 30px; grid-area: 2 / 1; animation: busy 12s step-end infinite }}
.busy::before {{ content: ""; width: 12px; height: 12px; border-radius: 50%; background: var(--ink) }}
.chat .ans {{ display: grid; gap: 14px; grid-area: 2 / 1; padding-top: 10px; justify-items: end; animation: reply 12s step-end infinite }}
@keyframes busy {{ 0% {{ opacity: 0 }} 27% {{ opacity: 1 }} 52%, 100% {{ opacity: 0 }} }}
"""


def html(lang, ms):
    t = TEXT[lang]
    ask = t["demo"][0].split('"')[1]
    font = f"https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;700&family={FONTS[lang]}:wght@400;700&display=block"
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8"><link rel="stylesheet" href="{font}">
<link rel="stylesheet" href="{(HERE / "style.css").as_uri()}"><style>{CSS}</style><body><div class="scene" style="--t:{ms}">
<div class="gem"><div class="bar"><i></i><i></i><i></i><b>Gemini</b></div><div class="chat">
<div class="me">{words(ask, lang)}</div><div class="busy">{BUSY[lang]}</div>
<div class="ans"><div class="line" style="width:360px"></div><div class="line" style="width:280px"></div><div class="line" style="width:320px"></div></div>
</div></div><div class="monitor">{terminal(t, lang)}</div></div></body></html>"""


def shoot(d, i):
    page, png = d / f"{i:03d}.html", d / f"{i:03d}.png"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-prefers-no-reduced-motion",
                    f"--user-data-dir={d / f'profile{i}'}", "--virtual-time-budget=5000", f"--window-size={W},{H}", f"--force-device-scale-factor={SCALE}",
                    f"--screenshot={png}", page.as_uri()], check=True, stderr=subprocess.DEVNULL)
    return png


def main():
    for lang in TEXT:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            d = Path(d)
            for i, (ms, _) in enumerate(FRAMES):
                (d / f"{i:03d}.html").write_text(html(lang, ms), encoding="utf-8")
            with ThreadPoolExecutor(6) as pool:
                shots = list(pool.map(lambda i: shoot(d, i), range(len(FRAMES))))
            listing = "".join(f"file '{p}'\nduration {ms / 1000}\n" for p, (_, ms) in zip(shots, FRAMES))
            (d / "list.txt").write_text(listing + f"file '{shots[-1]}'\n")
            out = OUT / NAMES[lang]
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", d / "list.txt", "-filter_complex",
                            "split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                            "-fps_mode", "passthrough", out], check=True)
            print(out.relative_to(HERE.parent), out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
