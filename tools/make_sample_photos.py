# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["pillow"]
# ///
"""Make simulated phone photos of hand-filled pallet count sheets.

We have no real sheets (they hold real food bank data), so these are
invented, for Friday Dec 11 in the Impact Lab sample data. Some counts
differ from the delivery sheet on purpose, one number is crossed out, and
one digit is ambiguous, so the reading step has something to catch.

Needs Google Chrome (headless) and an internet connection for the
handwriting web fonts.

Run:  uv run --managed-python tools/make_sample_photos.py
Writes static/samples/count-sheet-1.jpg and count-sheet-2.jpg.
"""
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "static" / "samples"
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")

FONTS = '<link href="https://fonts.googleapis.com/css2?family=Caveat:wght@500&family=Reenie+Beanie&display=block" rel="stylesheet">'

# Sheet 1: the new printed form, filled in pen. (partner digits, order, dry, cooler, freezer, note)
SHEET1 = [
    ("014", "SO900430", "1", "", "1", ""),
    ("015", "SO900623", "2", "3", "", "+1 dry produce"),
    ("025", "SO900369", "3", "4", "", ""),
    ("033", "SO900583", "", "2", "1", "call ahead"),
    ("038", "SO900397", "2", "2", "<s>2</s>&nbsp;1", "1 frz short"),
    ("050", "SO900341 / 641", "2", "4", "2", "2 orders, 1 trip"),
]

PHOTO_CSS = """
body { margin: 0; background: radial-gradient(ellipse at 40% 30%, #8a6a4f 0%, #5c4330 55%, #3a2a1e 100%);
  min-height: 1500px; display: flex; justify-content: center; align-items: flex-start; padding-top: 70px; overflow: hidden; }
.noprint { display: none; }
.sheet { background: linear-gradient(160deg, #fbfaf4 0%, #f1eee2 60%, #e6e1d0 100%); padding: 34px 40px 30px !important;
  transform: perspective(1600px) rotateX(7deg) rotateZ(-1.6deg); box-shadow: 18px 26px 40px rgba(0,0,0,.55);
  width: 7.6in !important; }
.hw { font-family: 'Caveat', cursive; font-size: 33px; color: #1b2f7a; display: inline-block; line-height: 1; }
.hw s { text-decoration-thickness: 3px; }
.light { position: fixed; inset: 0; pointer-events: none;
  background: linear-gradient(115deg, rgba(255,255,255,.18) 0%, rgba(255,255,255,0) 40%, rgba(0,0,0,.18) 100%); }
"""


def hw(text, rng, size=None):
    rot = rng.uniform(-4, 3)
    dx, dy = rng.uniform(-3, 5), rng.uniform(-4, 2)
    sz = f"font-size:{size}px;" if size else ""
    return f'<span class="hw" style="transform:translate({dx:.1f}px,{dy:.1f}px) rotate({rot:.1f}deg);{sz}">{text}</span>'


def sheet1_html():
    rng = random.Random(11)
    src = (HERE / "static" / "count-sheet.html").read_text()
    fill = ["<script>", "const R = document.querySelectorAll('#rows tr');"]
    for i, (pid, order, dry, cool, frz, note) in enumerate(SHEET1):
        cells = [pid, order, dry, cool, frz, note]
        for j, val in enumerate(cells):
            if not val:
                continue
            size = 26 if j in (1, 5) else None
            fill.append(f"R[{i}].children[{j + 1}].insertAdjacentHTML('beforeend', {hw(val, rng, size)!r});")
    for cls, val in (("f-date", "Fri 12/11"), ("f-by", "R.M."), ("f-time", "3:40 pm"), ("f-lane", "A")):
        fill.append(f"document.querySelector('.{cls}').innerHTML = {hw(val, rng, 28)!r};")
    fill.append("document.querySelector('.hd div[style]').innerHTML = 'Sheet ' + "
                f"{hw('1', rng, 28)!r} + ' of ' + {hw('2', rng, 28)!r};")
    fill.append("document.querySelector('.stamp').textContent = 'SAMPLE: invented data for the Impact Lab';")
    fill.append("</script>")
    html = src.replace("</head>", f"{FONTS}<style>{PHOTO_CSS}</style></head>")
    return html.replace("</body>", "\n".join(fill) + '<div class="light"></div></body>')


def sheet2_html():
    """The old-school version: a page from a lined notepad, in pencil."""
    lines = [
        ("Fri 12/11 &nbsp;trucks &mdash; pallets", 0),
        ("P-071 &nbsp; 2 dry &nbsp; 1 cool", 1),
        ("P-085 &nbsp; 1 dry (bread)", 1),
        ("P-086 &nbsp; 1 dry &nbsp; 2 cool", 1),
        ('P-088 &nbsp; <span style="position:relative;display:inline-block">3<span style="position:absolute;left:1px;top:-1px;opacity:.55">8</span></span> dry &nbsp; 1 cool', 1),
        ("Mobile mkt P-092 &rarr; 6 dry 3 cool", 1),
        ("&nbsp;&nbsp;&nbsp;&nbsp;(drop by 4pm Magnolia)", 1),
        ("", 0),
        ("&mdash; M.", 0),
    ]
    rng = random.Random(7)
    body = ""
    for text, _ in lines:
        rot = rng.uniform(-1.8, 1.2)
        indent = rng.uniform(0, 14)
        body += f'<div class="ln" style="transform:rotate({rot:.1f}deg);margin-left:{indent:.0f}px">{text}</div>'
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">{FONTS}<style>
body {{ margin:0; background: radial-gradient(ellipse at 60% 40%, #6d7a83 0%, #46525b 60%, #2b343a 100%);
  min-height:1500px; display:flex; justify-content:center; padding-top:80px; overflow:hidden; }}
.pad {{ width: 760px; height: 1150px; padding: 70px 40px 0 110px; box-sizing: border-box;
  background: repeating-linear-gradient(#fdfbe8 0 47px, #9ec3e6 47px 49px), #fdfbe8;
  border-top: 46px solid #b23b3b; position: relative;
  transform: perspective(1500px) rotateX(9deg) rotateZ(2.4deg); box-shadow: -16px 28px 40px rgba(0,0,0,.6); }}
.pad::before {{ content:""; position:absolute; left:84px; top:0; bottom:0; width:2px; background:#e48b8b; }}
.ln {{ font-family: 'Reenie Beanie', cursive; font-size: 46px; color: #3d3d46; height: 49px; line-height: 58px;
  white-space: nowrap; transform-origin: left center; }}
.tag {{ position:absolute; bottom:14px; right:20px; font: 11px Arial; color:#999; }}
.light {{ position: fixed; inset: 0; pointer-events: none;
  background: linear-gradient(70deg, rgba(0,0,0,.22) 0%, rgba(255,255,255,0) 45%, rgba(255,255,255,.12) 100%); }}
</style></head><body><div class="pad">{body}<div class="tag">SAMPLE: invented data for the Impact Lab</div></div>
<div class="light"></div></body></html>"""


def render(html: str, out: Path, size="1100,1450"):
    with tempfile.TemporaryDirectory() as td:
        src, png = Path(td) / "page.html", Path(td) / "shot.png"
        src.write_text(html)
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
                        f"--window-size={size}", "--virtual-time-budget=8000", f"--screenshot={png}",
                        src.as_uri()], check=True, capture_output=True)
        img = Image.open(png).convert("RGB")
    # Make it look like a phone photo: soft focus, sensor noise, vignette, JPEG.
    img = img.filter(ImageFilter.GaussianBlur(0.7))
    noise = Image.effect_noise(img.size, 18).convert("RGB")
    img = Image.blend(img, noise, 0.06)
    vig = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(vig)
    w, h = img.size
    d.ellipse([-w * 0.25, -h * 0.2, w * 1.25, h * 1.2], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(160))
    img = Image.composite(img, Image.new("RGB", img.size, (20, 16, 12)), vig)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=82)
    print("wrote", out, img.size)


if __name__ == "__main__":
    if not CHROME:
        raise SystemExit("Google Chrome or Chromium is needed to render the sheets.")
    render(sheet1_html(), OUT / "count-sheet-1.jpg", "1100,1120")
    render(sheet2_html(), OUT / "count-sheet-2.jpg")
