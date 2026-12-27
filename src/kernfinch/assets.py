"""Take an immutable copy of each linked raster before measuring it."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from .model import LayoutError, digest, require
from .pictures import in_srgb, sound


@dataclass
class Asset:
    image: Image.Image
    sha256: str
    source: bytes


def load_asset(root, src, cache):
    if src in cache:
        return cache[src]
    path = Path(src)
    require(
        root is not None and not path.is_absolute() and ".." not in path.parts and ":" not in src,
        "asset_path",
        "Use local PNG/JPEG links relative to the source in the CLI",
        src=src,
    )
    base = Path(root).resolve()
    target = (base / path).resolve()
    require(
        target.is_relative_to(base) and target.is_file(),
        "asset_missing",
        "Missing or out-of-root link",
        src=src,
    )
    require(
        len(cache) < 32 and target.stat().st_size <= 20_000_000,
        "asset_limit",
        "At most 32 files, 20 MB per link",
    )
    data = target.read_bytes()
    try:
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as im:
            pixels = im.width * im.height
            total = pixels + sum(a.image.width * a.image.height for a in cache.values())
            require(
                pixels <= 25_000_000
                and total <= 60_000_000
                and not getattr(im, "is_animated", False),
                "asset_limit",
                "Use stills up to 25 MP and 60 MP in total",
                src=src,
            )
            require(sound(data), "asset_decode", "This image is damaged. Export it again", src=src)
            img = ImageOps.exif_transpose(im)
            if img.mode.startswith("I"):  # 16-bit grey, which converts to white.
                img = img.point(lambda v: v * (1 / 256)).convert("L")
            img = in_srgb(img).convert("RGBA")
    except (Image.DecompressionBombError, OSError) as e:
        raise LayoutError("asset_decode", "Unreadable or oversized image", src=src) from e
    cache[src] = Asset(img, digest(data), data)
    return cache[src]


def placement(item, asset):
    w, h = asset.image.size
    scale = (max if item.fit == "cover" else min)(item.w / w, item.h / h)
    return (
        item.x + (item.w - w * scale) * item.focus_x,
        item.y + (item.h - h * scale) * item.focus_y,
        w * scale,
        h * scale,
        72 / scale,
    )
