"""Optional developer utility. Draw the app glyph at Windows icon sizes."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
image = Image.new("RGBA", (256, 256))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((0, 0, 255, 255), 54, fill="#102a38")
mint = "#70dfbe"
draw.line(
    [(44, 179), (44, 104), (128, 46), (212, 104), (212, 179)], fill=mint, width=18, joint="curve"
)
draw.line((44, 122, 212, 122), fill=mint, width=14)
draw.line((128, 48, 128, 185), fill=mint, width=17)
for x in (44, 128, 212):
    draw.ellipse((x - 18, 172, x + 18, 208), fill="#e6fff7" if x == 128 else mint)
    draw.ellipse((x - 6, 184, x + 6, 196), fill="#102a38")
image.save(ROOT / "tools" / "bridge.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
