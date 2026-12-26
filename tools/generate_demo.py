"""Create the optional synthetic slide for first-run offline use."""

import os
import shutil
import sys
from math import cos, sin
from pathlib import Path
from random import Random

folder_root = Path(__file__).resolve().parents[1] / "slides"
if "--if-empty" in sys.argv and (
    "TESSERA_LIBRARY" in os.environ
    or os.getenv("TESSERA_ORIGIN")
    or folder_root.is_symlink()
    or any(folder_root.glob("*.dzi"))
):
    sys.exit(0)

from PIL import Image, ImageDraw

r = Random(27)
im = Image.new("RGB", (8192, 6144), "#fff9f9")
d = ImageDraw.Draw(im)
for i in range(130000):
    x, y = r.randrange(8192), r.randrange(6144)
    if ((x - 4096) / 3900) ** 2 + ((y - 3072) / 2750) ** 2 < 1 + 0.09 * sin(
        x / 290
    ) * cos(y / 360):
        d.ellipse(
            (x - 42, y - 17, x + 42, y + 17),
            r.choice(["#f8cad8", "#fbdde7", "#efb3cb", "#f6cada"]),
        )
        if i % 4 == 0:
            d.ellipse((x, y, x + 12, y + 6), "#ab6498")
for j in range(7):
    for k in range(9):
        x = 4096 + (k - 4) * 760 + r.randint(-120, 120)
        y = 3072 + (j - 3) * 670 + r.randint(-90, 90)
        if ((x - 4096) / 3500) ** 2 + ((y - 3072) / 2340) ** 2 > 1:
            continue
        if j == 3 and k == 4:
            x, y = 4096, 3072
        a, b = r.randint(210, 330), r.randint(170, 275)
        phase = r.random() * 6

        def pt(t, s):
            h = s * (1 + 0.13 * sin(4 * t + phase) + 0.08 * cos(3 * t))
            return x + a * h * cos(t), y + b * h * sin(t)

        for s, c in [(1, "#da8bb0"), (0.92, "#edabc8"), (0.52, "#fffafa")]:
            d.polygon([pt(t / 100, s) for t in range(630)], c)
        for m in range(280):
            X, Y = pt(m * 2.4, r.uniform(0.58, 0.98))
            d.ellipse(
                (X - 10, Y - 13, X + 10, Y + 13),
                r.choice(["#63326f", "#894580", "#aa5e9f"]),
            )
            d.ellipse((X - 4, Y - 5, X, Y), "#50225f")
for level in reversed(range(14)):
    folder = folder_root / "demo_files" / str(level)
    folder.mkdir(parents=True, exist_ok=True)
    w, h = im.size
    for x in range(0, w, 256):
        for y in range(0, h, 256):
            im.crop((x, y, min(w, x + 256), min(h, y + 256))).save(
                folder / f"{x // 256}_{y // 256}.jpg", quality=86
            )
    im = im.resize(((w + 1) // 2, (h + 1) // 2), Image.Resampling.LANCZOS)

shutil.copyfile(Path(__file__).with_name("demo.json"), folder_root / "demo.json")
(folder_root / "demo.dzi").write_text(
    '<Image xmlns="http://schemas.microsoft.com/deepzoom/2008" Format="jpg" Overlap="0" TileSize="256"><Size Width="8192" Height="6144"/></Image>'
)
