"""Prepare a picture that fills a whole cover, so that the words on it can be read.

The picture is cut to the cover, and a shade in a color of the style runs in from the top and the
foot. The shade gets stronger until the words stand out from every part behind them."""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from ..model import require
from .sheetlooks import palette
from .styles import contrast

# Where the words are, as parts of the height. The shade holds there and then fades.
TITLE, FADE, CREDIT, RISE = 0.31, 0.44, 0.9, 0.8


def light(rgb):
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255


def crop(image, width, height):
    """The middle of the picture in the shape of the cover."""
    return ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS, centering=(0.5, 0.5))


def ramp(width, height, top, foot):
    """How strong the shade is at each height, from 0 to 255."""
    column = Image.new("L", (1, height))
    for y in range(height):
        v = (y + 0.5) / height
        down = 1 if v <= TITLE else max(0, (FADE - v) / (FADE - TITLE))
        up = 1 if v >= CREDIT else max(0, (v - RISE) / (CREDIT - RISE))
        # A soft start and end.
        down, up = (s * s * (3 - 2 * s) for s in (down, up))
        column.putpixel((0, y), round(255 * max(top * down, foot * up)))
    return column.resize((width, height))


def worst(image, words):
    """The lowest contrast of the words with a part of the picture, without single dots."""
    small = image.resize((48, max(1, round(48 * image.height / image.width))), Image.Resampling.BOX)
    return min(contrast("#%02X%02X%02X" % rgb, words) for _, rgb in small.getcolors(48 * 400))


def prepare(path, brand, trim_mm, bleed_mm=3, ppi=300):
    """The picture for a cover and the look that goes with it. Gives JPEG data and a look."""
    path = Path(path)
    require(path.is_file(), "input", "No such cover picture", path=str(path))
    try:
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        require(False, "input", f"The cover picture cannot be read: {exc}", path=str(path))
    wide, high = (v + 2 * bleed_mm for v in trim_mm)
    # Enough dots for print, and never more than the picture has.
    scale = min(ppi / 25.4, image.width / wide, image.height / high)
    cut = crop(image, max(1, round(wide * scale)), max(1, round(high * scale)))
    head = cut.crop((0, 0, cut.width, round(cut.height * TITLE)))
    dark = light(head.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))) < 0.55
    tones = palette(brand.ground, brand.hierarchy().layers()[-1])["night" if dark else "day"]
    # A dark foot under a light head stays dark, and its words are light.
    foot = cut.crop((0, round(cut.height * CREDIT), cut.width, cut.height))
    split = not dark and light(foot.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))) < 0.3
    look = "poster-dark" if dark else "poster-split" if split else "poster-light"
    shade = Image.new("RGB", cut.size, tones["back"])
    if split:
        night = palette(brand.ground, brand.hierarchy().layers()[-1])["night"]["back"]
        shade.paste(night, (0, cut.height // 2, cut.width, cut.height))
    title, credit = words(brand, look)

    def shaded(top, foot):
        return Image.composite(shade, cut, ramp(cut.width, cut.height, top, foot))

    top = foot = 0.0
    while True:
        out = shaded(top, foot)
        above = out.crop((0, 0, out.width, round(out.height * TITLE)))
        below = out.crop((0, round(out.height * CREDIT), out.width, out.height))
        weak = worst(above, title) < 4.5, worst(below, credit) < 4.5
        if not any(weak) or top >= 1 and foot >= 1:
            break
        top, foot = (min(1, v + 0.05 * w) for v, w in zip((top, foot), weak))
    data = BytesIO()
    out.save(data, "JPEG", quality=92, subsampling=0, dpi=(round(scale * 25.4),) * 2)
    return data.getvalue(), look, round(scale * 25.4)


def words(brand, look):
    """The colors of the title and of the credit on a filled cover."""
    style = brand.hierarchy().layers()[-1]
    night = palette(brand.ground, style)["night"]["light"]
    return (
        night if look == "poster-dark" else style.headings,
        style.ink if look == "poster-light" else night,
    )
