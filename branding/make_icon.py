"""Draws the AI Tokens Saver app icon (1024px) and the in-app SVG logo."""
from PIL import Image, ImageDraw

S = 1024
SS = 4  # supersample for smooth edges
W = S * SS


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def vgradient(size, top, bottom):
    g = Image.new("RGB", (1, size[1]))
    for y in range(size[1]):
        g.putpixel((0, y), lerp(top, bottom, y / (size[1] - 1)))
    return g.resize(size)


img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
mask = Image.new("L", (W, W), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, W - 1], radius=230 * SS, fill=255)
img.paste(vgradient((W, W), (30, 41, 59), (2, 6, 23)), (0, 0), mask)

d = ImageDraw.Draw(img)
# Three token bars: full length ghosted, trimmed part in emerald.
x0, full, h, gap = 220, 584, 132, 72
y = (S - (3 * h + 2 * gap)) // 2
kept = [584, 420, 256]
green_top, green_bot = (74, 222, 128), (22, 163, 74)
for i, k in enumerate(kept):
    box = [x0 * SS, y * SS, (x0 + full) * SS, (y + h) * SS]
    d.rounded_rectangle(box, radius=(h // 2) * SS, fill=(51, 65, 85, 255))
    bar = vgradient((k * SS, h * SS), green_top, green_bot)
    bm = Image.new("L", bar.size, 0)
    ImageDraw.Draw(bm).rounded_rectangle([0, 0, bar.size[0] - 1, bar.size[1] - 1], radius=(h // 2) * SS, fill=255)
    img.paste(bar, (x0 * SS, y * SS), bm)
    y += h + gap

# Cut line marking the trim point
cx = (x0 + 420 + 26) * SS
for yy in range(250 * SS, (S - 250) * SS, 44 * SS):
    d.rounded_rectangle([cx - 7 * SS, yy, cx + 7 * SS, yy + 26 * SS], radius=7 * SS, fill=(248, 250, 252, 230))

img.resize((S, S), Image.LANCZOS).save("icon-source.png")


# NSIS installer artwork (BMP, fixed sizes)
src = Image.open("icon-source.png").convert("RGBA")
for name, size, logo in (("header", (150, 57), 44), ("sidebar", (164, 314), 112)):
    bg = vgradient(size, (30, 41, 59), (2, 6, 23)).convert("RGBA")
    mark = src.resize((logo, logo), Image.LANCZOS)
    pos = ((size[0] - logo) // 2, (size[1] - logo) // 2 if name == "header" else 60)
    bg.alpha_composite(mark, pos)
    bg.convert("RGB").save(f"../src-tauri/installer/{name}.bmp")
