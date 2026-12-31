"""Generate the FTP Explorer Windows application icon assets.

The icon is intentionally drawn at high resolution and downsampled so that
Windows title bars, taskbar buttons, and Explorer views stay crisp.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)
SIZE = 512

# Rounded blue gradient tile.
im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
pixels = im.load()
for y in range(SIZE):
    for x in range(SIZE):
        t = (x * 0.38 + y * 0.62) / (SIZE - 1)
        pixels[x, y] = (
            int(26 - 10 * t), int(166 - 75 * t), int(255 - 18 * t), 255
        )

mask = Image.new("L", (SIZE, SIZE), 0)
ImageDraw.Draw(mask).rounded_rectangle((10, 10, 502, 502), radius=112, fill=255)
im.putalpha(mask)
d = ImageDraw.Draw(im)

# Folder silhouette and tab.
d.rounded_rectangle((92, 145, 420, 375), radius=42, fill=(4, 75, 190, 255))
d.rounded_rectangle((102, 126, 258, 190), radius=30, fill=(8, 91, 211, 255))
d.rounded_rectangle((86, 178, 426, 386), radius=42, fill=(10, 112, 238, 255))
d.rounded_rectangle((104, 195, 408, 367), radius=30, fill=(13, 102, 221, 255))

# White orbit around the folder and globe.
d.ellipse((118, 192, 410, 420), outline=(255, 255, 255, 245), width=13)
d.ellipse((286, 252, 450, 416), fill=(18, 121, 239, 255),
          outline=(255, 255, 255, 255), width=12)

# Globe meridians and latitude lines.
d.ellipse((326, 252, 410, 416), outline="white", width=8)
d.arc((300, 252, 438, 416), 75, 285, fill="white", width=8)
d.arc((300, 252, 438, 416), 255, 105, fill="white", width=8)
d.line((294, 334, 442, 334), fill="white", width=8)
d.arc((310, 292, 426, 376), 0, 180, fill="white", width=7)
d.arc((310, 292, 426, 376), 180, 360, fill="white", width=7)

# FTP label: use a bold system font available on Windows runners.
from PIL import ImageFont
font_candidates = [
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("C:/Windows/Fonts/segoeuib.ttf"),
]
font = next((ImageFont.truetype(str(p), 64) for p in font_candidates if p.exists()), ImageFont.load_default())
label = "FTP"
box = d.textbbox((0, 0), label, font=font)
d.text((154 - (box[2] - box[0]) / 2, 246), label, font=font, fill="white")

# Export a PNG for Tk's window icon and a multi-resolution ICO for Windows.
png = ASSETS / "app_icon.png"
ico = ASSETS / "app_icon.ico"
im.save(png, optimize=True)
im.save(ico, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print(f"Generated {png} and {ico}")
