"""Open pictures, and name the one at fault when it cannot be read."""

import warnings
from contextlib import contextmanager
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from .model import LayoutError

# Each use has its own limit on size, and says so. Pillow's own warning only repeats it.
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)

PIXELS = 36_000_000  # A picture on a book page has fewer.

# What Pillow raises for a file it cannot make sense of.
DAMAGE = (OSError, SyntaxError, EOFError, Image.DecompressionBombError)


@contextmanager
def open_picture(source, formats=None, name=None):
    """Image.open, for a path or a stream. A picture that turns out to be damaged while it is
    open stops with its name. Give one for a stream."""
    if name is None and isinstance(source, (str, Path)):
        name = Path(source).name
    try:
        try:
            opened = Image.open(source, formats=formats)
        except ValueError as exc:  # A few kinds of damage. Later, it is not about the picture.
            raise OSError(str(exc)) from exc
        with opened as im:
            yield im
    except DAMAGE as exc:
        if getattr(exc, "errno", None):
            raise  # The disk or a permission, not the picture.
        if isinstance(exc, Image.DecompressionBombError):
            message = "This picture has too many pixels to open. Save a smaller copy"
        elif isinstance(exc, UnidentifiedImageError):
            message = (
                "This file cannot be read as a PNG or JPEG. It may be damaged, or its name may "
                "end in the wrong type"
            )
        else:
            message = "This picture is damaged or cut off. Export it again"
        raise LayoutError("asset", message, **({"file": name} if name else {})) from exc


def whole(source, formats=None, name=None):
    """Read all of a picture, so a damaged one is found before it is placed on a page."""
    for read in (lambda im: im.verify(), lambda im: im.load()):
        if hasattr(source, "seek"):
            source.seek(0)
        with open_picture(source, formats, name) as im:
            read(im)


def turned(im):
    """Whether a camera saved this picture on its side, with a note on how to turn it."""
    if im.format == "PNG" and "exif" not in im.info:
        return False  # Pillow would read the whole file to look for one.
    return im.getexif().get(0x0112, 1) in range(2, 9)


def upright_size(im):
    """The width and height of a picture as it is seen."""
    w, h = im.size
    return (h, w) if turned(im) and im.getexif()[0x0112] > 4 else (w, h)


def upright(im):
    """The picture as it is seen, with the camera's turn made."""
    return ImageOps.exif_transpose(im) if turned(im) else im


@lru_cache(32)
def to_srgb(profile):
    """How to change a picture with this colour profile to sRGB: its colour space and the
    transform. None for sRGB itself, for ink colours and for a profile that cannot be read."""
    try:
        source = ImageCms.getOpenProfile(BytesIO(profile))
        space = source.profile.xcolor_space.strip()
        if "srgb" in (source.profile.profile_description or "").casefold():
            return None
        mode = {"RGB": "RGB", "GRAY": "L"}.get(space)
        if mode is None:
            return None
        return mode, ImageCms.buildTransform(source, ImageCms.createProfile("sRGB"), mode, "RGB")
    except (OSError, ImageCms.PyCMSError):
        return None


def in_srgb(im):
    """The picture in the colours that its own profile gives, as books and screens expect them."""
    profile = im.info.get("icc_profile")
    change = to_srgb(profile) if profile else None
    gray = im.mode in ("L", "LA")
    if change is None or im.mode not in ("RGB", "RGBA", "L", "LA") or (change[0] == "L") != gray:
        return im
    colour = im.getchannel(0) if gray else im.convert("RGB")
    out = ImageCms.applyTransform(colour, change[1])
    if "A" in im.getbands():
        out.putalpha(im.getchannel("A"))
    out.info = {k: v for k, v in im.info.items() if k != "icc_profile"}
    return out


def sound(data):
    try:
        whole(BytesIO(data))
    except LayoutError:
        return False
    return True
