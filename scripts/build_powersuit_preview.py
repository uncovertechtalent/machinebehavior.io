#!/usr/bin/env python3
"""Build the link preview (og:image) of the CTO powersuit pages: cto-powersuit/preview.png.

usage: python3 scripts/build_powersuit_preview.py [--chrome PATH]

The words come from the og:title of cto-powersuit/index.html ("CTO powersuit: <headline>"), so run this again when the
headline changes. The canary is cto-powersuit/canary.svg, a copy of assets/canary.svg in the powersuit repository (commit d5070fd); its
pipeline and its label are left out here, because the picture draws one pipeline across its whole width. The type is the
site's Space Grotesk. Headless Chrome takes a 1200 x 627 screenshot, the size LinkedIn and other link previews show. The
pages point to the file: the overview by hand, the plugin pages through scripts/build_powersuit.py. Needs a local
Chrome.

The headline also goes into the file as a text chunk, so that scripts/build_powersuit.py can tell an old picture. Look at the
picture after each run: a longer headline takes more lines."""
import argparse
import base64
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib

import build_powersuit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "cto-powersuit", "index.html")
CANARY = os.path.join(ROOT, "cto-powersuit", "canary.svg")
OUT = os.path.join(ROOT, "cto-powersuit", "preview.png")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
W, H = 1200, 627
MOST = 75  # characters of a headline: four lines at this size
LINE = 500  # the height of the pipeline in the picture
STAGES = [(90, "g"), (300, "g"), (510, "g"), (720, "g"), (1140, "a")]  # the canary stands between the last two


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def with_headline(png, words):
    """The picture with the headline in a tEXt chunk after the first chunk (IHDR, always 25 bytes)."""
    body = b"tEXt" + b"Headline\0" + words.encode("latin-1")
    chunk = (len(body) - 4).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")
    return png[:33] + chunk + png[33:]


def bird(svg):
    """The canary's own shapes, from its tail to its beak."""
    m = re.search(r"<!-- tail -->.*?(?=\s*<!-- label -->)", svg, re.S)
    if not m:
        sys.exit("build_powersuit_preview: canary.svg has no tail or no label comment; nothing written")
    return m.group(0)


def picture(words, shapes):
    fonts = ""
    for weight in (500, 700):
        with open(os.path.join(ROOT, "fonts", f"space-grotesk-latin-{weight}-normal.woff2"), "rb") as fh:
            data = base64.b64encode(fh.read()).decode()
        fonts += f"@font-face{{font-family:SG;font-weight:{weight};src:url(data:font/woff2;base64,{data}) format('woff2')}}\n"
    colour = {"g": ("#22C55E", "#15803D"), "a": ("#F59E0B", "#B45309")}
    stages = "".join(f'<circle cx="{x}" cy="{LINE}" r="15" fill="{colour[c][0]}" stroke="{colour[c][1]}" stroke-width="4"/>' for x, c in STAGES)
    scale = 1.62
    return f"""<!DOCTYPE html><meta charset="utf-8"><style>
{fonts}
*{{margin:0}} body{{width:{W}px;height:{H}px;background:#0F1B2D;color:#F8FAFC;font-family:SG;position:relative;overflow:hidden}}
p{{position:absolute;left:72px}}
.name{{top:58px;font-weight:500;font-size:34px;color:#FACC15}}
.line{{top:122px;width:640px;font-weight:700;font-size:69px;line-height:1.1;letter-spacing:-0.02em;text-wrap:balance}}
.site{{top:546px;font-weight:500;font-size:28px;color:#94A3B8}}
svg{{position:absolute;inset:0}}
</style>
<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}"><line x1="-20" y1="{LINE}" x2="{W + 20}" y2="{LINE}" stroke="#64748B" stroke-width="7"/>{stages}
<g transform="translate({950 - 205 * scale} {LINE - 4 - 326 * scale}) scale({scale})">{shapes}</g></svg>
<p class="name">CTO powersuit</p><p class="line">{html.escape(words)}</p><p class="site">machinebehavior.io/cto-powersuit</p>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--chrome", default=os.environ.get("CHROME", CHROME))
    a = ap.parse_args()
    if not shutil.which(a.chrome) and not os.path.exists(a.chrome):
        sys.exit(f"build_powersuit_preview: no Chrome at {a.chrome}; pass --chrome")
    words = build_powersuit.headline(read(PAGE))
    if len(words) > MOST:
        sys.exit(f"build_powersuit_preview: the headline has {len(words)} characters; above {MOST} it would run into the pipeline")
    with tempfile.TemporaryDirectory() as tmp:
        page, shot = os.path.join(tmp, "picture.html"), os.path.join(tmp, "preview.png")
        with open(page, "w", encoding="utf-8") as fh:
            fh.write(picture(words, bird(read(CANARY))))
        run = subprocess.run([a.chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                              f"--window-size={W},{H}", "--virtual-time-budget=2000", f"--screenshot={shot}", "file://" + page],
                             capture_output=True, text=True)
        if run.returncode or not os.path.exists(shot):
            sys.exit(f"build_powersuit_preview: Chrome wrote no picture\n{run.stderr}")
        with open(shot, "rb") as fh:
            png = fh.read()
        with open(OUT, "wb") as fh:
            fh.write(with_headline(png, words))
    print(f'build_powersuit_preview: {os.path.relpath(OUT, ROOT)} ({os.path.getsize(OUT):,} bytes, {W} x {H}): "{words}"')


if __name__ == "__main__":
    main()
