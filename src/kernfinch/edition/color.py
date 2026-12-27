"""ICC transforms for native inks and continuous-tone art. No device driver required."""

from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageCms, ImageColor, ImageOps
from reportlab.lib.colors import CMYKColor, HexColor
from reportlab.lib.utils import ImageReader

from ..model import LayoutError, digest, require
from ..pictures import in_srgb, open_picture


def with_clear_areas(im):
    """The image as RGB, or as RGBA where a palette entry or a single colour is transparent:
    PNG files can mark clear areas that way instead of with a channel."""
    if "transparency" in im.info or im.mode == "PA":
        return im.convert("RGBA")
    return im.convert("RGB") if im.mode == "P" else im


def on_white(im):
    """An RGB copy as it prints on white paper."""
    im = with_clear_areas(im)
    if "A" not in im.getbands():
        return im.convert("RGB")
    flat = Image.new("RGB", im.size, "white")
    flat.paste(im, mask=im.getchannel("A"))
    return flat


def art_reader(raw, name):
    """A cover picture for the PDF, in sRGB and on white paper."""
    with open_picture(BytesIO(raw), name=name) as im:
        require(
            im.format in ("JPEG", "PNG", "TIFF") and im.width * im.height <= 80_000_000,
            "art",
            "Choose a single illustration up to 80 megapixels",
        )
        return ImageReader(on_white(in_srgb(ImageOps.exif_transpose(im))))


def parse_icc(data):
    require(
        128 <= len(data) <= 16 * 1024**2
        and data[36:40] == b"acsp"
        and int.from_bytes(data[:4], "big") == len(data),
        "icc",
        "Expected a complete ICC profile up to 16 MiB",
    )
    try:
        return ImageCms.getOpenProfile(BytesIO(data))
    except (OSError, ImageCms.PyCMSError) as exc:
        raise LayoutError("icc", "Cannot read ICC profile") from exc


class PressColor:
    def __init__(self, path, standard="PDF/X-4"):
        require(
            standard in ("PDF/X-4", "PDF/X-1a:2001", "PDF/X-3:2002"),
            "standard",
            "Unsupported print standard",
        )
        self.standard = standard
        self.legacy = standard != "PDF/X-4"
        path = Path(path)
        require(
            path.is_file() and path.stat().st_size <= 16 * 1024**2,
            "icc",
            "Supply a local CMYK output profile",
        )
        self.data = path.read_bytes()
        self.dest = parse_icc(self.data)
        require(
            self.dest.profile.device_class == "prtr" and self.dest.profile.xcolor_space == "CMYK",
            "icc",
            "Choose a CMYK printer profile",
        )
        self.name = self.dest.profile.profile_description
        self.sha = digest(self.data)
        self.srgb = ImageCms.createProfile("sRGB")
        try:
            self.transform = ImageCms.buildTransform(
                self.srgb,
                self.dest,
                "RGB",
                "CMYK",
                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                flags=ImageCms.Flags.BLACKPOINTCOMPENSATION,
            )
        except ImageCms.PyCMSError as exc:
            raise LayoutError("icc", "Output profile lacks a usable RGB to CMYK transform") from exc
        self.inks = {}
        self.sources = Counter()
        self.normalize = lru_cache(16)(self._source_transform)
        self.ink = lru_cache(256)(self._ink)

    def _source_transform(self, profile):
        src = parse_icc(profile)
        space = src.profile.xcolor_space.strip()
        require(
            space in ("RGB", "GRAY"),
            "source_icc",
            "Supply artwork with an RGB or grayscale colour profile",
        )
        mode = "RGB" if space == "RGB" else "L"
        try:
            return (
                src.profile.profile_description,
                mode,
                ImageCms.buildTransform(src, self.srgb, mode, "RGB"),
            )
        except ImageCms.PyCMSError as exc:
            raise LayoutError("source_icc", "Could not convert the illustration to sRGB") from exc

    def working_rgb(self, image, profile, key=None, gray=False):
        """The RGB image in sRGB. A picture in greys can have a profile for greys."""
        if profile:
            try:
                name, mode, transform = self.normalize(profile)
                require(
                    mode == "RGB" or gray,
                    "source_icc",
                    "The colour profile of this picture is for greys. Export the picture again "
                    "with an RGB profile",
                )
            except LayoutError as exc:
                if key:
                    exc.detail["key"] = key
                raise
            self.sources[name] += 1
            return ImageCms.applyTransform(
                image if mode == "RGB" else image.getchannel(0), transform
            )
        self.sources["untagged (assumed sRGB)"] += 1
        return image

    def separate(self, image):
        return ImageCms.applyTransform(image, self.transform)

    def _ink(self, color, black):
        rgb = ImageColor.getrgb(color)
        if black or rgb == (0, 0, 0):
            values = (0, 0, 0, 255)
        else:
            values = self.separate(Image.new("RGB", (1, 1), rgb)).getpixel((0, 0))
        self.inks[color + (" body" if black else "")] = list(values)
        return CMYKColor(*(v / 255 for v in values))

    def mark(self, rgba, gradient=None):
        if self.legacy:
            require(gradient is not None, "gradient", "Specify the exact cover background")
            # Composite in the same process inks as the vector gradient under the logo.
            start, stop = gradient
            top, bottom = [self.ink(ink, False).cmyk() for ink in ("#081824", "#193445")]
            ramp = Image.new("CMYK", (1, rgba.height))
            for j in range(rgba.height):
                f = start + (j + 0.5) / rgba.height * (stop - start)
                ramp.putpixel(
                    (0, j), tuple(round(255 * (a * (1 - f) + b * f)) for a, b in zip(top, bottom))
                )
            flat = ramp.resize(rgba.size)
            flat.paste(self.separate(rgba.convert("RGB")), mask=rgba.getchannel("A"))
            return ImageReader(flat)
        reader = ImageReader(self.separate(rgba.convert("RGB")))
        reader.getRGBData()
        reader._dataA = ImageReader(rgba.getchannel("A"))
        return reader

    def barcode(self, path):
        with open_picture(path) as im:
            black = ImageOps.invert(im.convert("L"))
            clear = Image.new("L", im.size, 0)
            return ImageReader(Image.merge("CMYK", (clear, clear, clear, black)))

    def report(self):
        return dict(
            standard=self.standard,
            description=self.name,
            sha256=self.sha,
            source_profiles=dict(self.sources),
            intent="relative colorimetric",
            black_point_compensation=True,
            inks_8bit=self.inks,
            engine=ImageCms.core.littlecms_version,
        )


def ink(profile, color, black=False):
    return profile.ink(color, black) if profile else HexColor(color)
