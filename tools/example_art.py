"""Draw the art for examples/illustrated: plain shapes and gradients, no outside sources.

Run again to rebuild the files; the output is the same every time.
"""

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ART = Path(__file__).resolve().parents[1] / "examples/illustrated/art"


def gradient(size, top, bottom):
    w, h = size
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(h):
        t = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return image


def harbour(size, seed, horizon=0.55, boats=2, sky=((222, 214, 196), (176, 196, 196))):
    """Sky, water, a harbour wall and moored boats."""
    rng = random.Random(seed)
    w, h = size
    image = gradient(size, *sky)
    draw = ImageDraw.Draw(image)
    sea = round(h * horizon)
    water = gradient((w, h - sea), (120, 150, 150), (58, 84, 88))
    image.paste(water, (0, sea))
    for _ in range(w // 6):
        x, y = rng.randrange(w), rng.randrange(sea + 4, h)
        draw.line([(x, y), (x + rng.randrange(20, 90), y)], fill=(150, 176, 174), width=2)
    wall = [
        (0, sea - h * 0.06),
        (w * 0.62, sea - h * 0.04),
        (w * 0.66, sea + h * 0.05),
        (0, sea + h * 0.07),
    ]
    draw.polygon(wall, fill=(96, 88, 78))
    for i in range(0, round(w * 0.62), max(12, w // 40)):
        draw.line([(i, sea - h * 0.055), (i, sea + h * 0.065)], fill=(84, 76, 68), width=2)
    for b in range(boats):
        bx = w * (0.7 + 0.12 * b) + rng.randrange(-20, 20)
        by = sea + h * (0.12 + 0.08 * b)
        s = w * 0.05
        draw.polygon(
            [
                (bx - s, by),
                (bx + s, by),
                (bx + s * 0.7, by + s * 0.4),
                (bx - s * 0.7, by + s * 0.4),
            ],
            fill=(158, 73, 47),
        )
        draw.line([(bx, by), (bx, by - s * 1.6)], fill=(60, 52, 48), width=max(2, w // 300))
    return image.filter(ImageFilter.GaussianBlur(max(1, w // 600)))


def notebook(size):
    """A ruled notebook page with a tide curve."""
    w, h = size
    image = Image.new("RGB", size, (240, 234, 220))
    draw = ImageDraw.Draw(image)
    for y in range(h // 10, h, h // 16):
        draw.line([(0, y), (w, y)], fill=(190, 204, 214), width=2)
    draw.line([(w // 8, 0), (w // 8, h)], fill=(200, 120, 110), width=2)
    points = []
    for i in range(41):
        x = w // 8 + (w - w // 4) * i / 40
        y = h / 2 - h * 0.3 * __import__("math").cos(i / 40 * 2 * __import__("math").pi)
        points.append((x, y))
    draw.line(points, fill=(55, 92, 94), width=max(3, w // 200), joint="curve")
    return image


def placeholder(size, label):
    """A white box marked as a sample, standing in for a real barcode."""
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([4, 4, size[0] - 5, size[1] - 5], outline="black", width=4)
    font = ImageFont.load_default(size=size[1] // 6)
    while draw.textlength(label, font=font) > size[0] * 0.85:
        font = ImageFont.load_default(size=font.size - 2)
    draw.text((size[0] // 2, size[1] // 2), label, fill="black", anchor="mm", font=font)
    return image


def main():
    ART.mkdir(parents=True, exist_ok=True)
    files = {
        "harbour.png": harbour((1600, 2300), 1, horizon=0.6, sky=((28, 44, 58), (112, 104, 112))),
        "quay.png": harbour((2400, 1500), 2, horizon=0.5, boats=3),
        "mudflats.jpg": harbour((4400, 3100), 3, horizon=0.35, boats=1),
        "notebook.png": notebook((1500, 1100)),
        "paperback.png": placeholder((900, 540), "SAMPLE - NOT A BARCODE"),
        "hardcover.png": placeholder((900, 540), "SAMPLE - NOT A BARCODE"),
    }
    for name, image in files.items():
        image.save(ART / name, optimize=True, **({"quality": 88} if name.endswith(".jpg") else {}))
    return sorted(files)


if __name__ == "__main__":
    print(main())
