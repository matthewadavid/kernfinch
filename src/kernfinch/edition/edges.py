"""Flatten feathered frame edges onto the paper before color separation."""

from PIL import Image, ImageChops


def feather(rgb, frame, paper="#FFFFFF"):
    """Fade a picture's edges into the paper. Distances are from the clipping boundary, even
    when the image is zoomed."""
    mode, x, y, w, h, ww, hh, depth = frame
    width, height = rgb.size
    depth = min(depth, h * 0.3, w * 0.3)

    def alpha(distance):
        z = max(0, min(1, distance / depth))
        return round(255 * z * z * (3 - 2 * z))

    row = Image.new("L", (1, height))
    row.putdata(
        [
            alpha(
                min(
                    (i + 0.5) * hh / height - y if mode == "soft" else depth,
                    y + h - (i + 0.5) * hh / height,
                )
            )
            for i in range(height)
        ]
    )
    mask = row.resize((width, height), Image.Resampling.NEAREST)
    if mode == "soft":
        col = Image.new("L", (width, 1))
        col.putdata(
            [
                alpha(min((i + 0.5) * ww / width - x, x + w - (i + 0.5) * ww / width))
                for i in range(width)
            ]
        )
        mask = ImageChops.multiply(mask, col.resize((width, height), Image.Resampling.NEAREST))
    return Image.composite(rgb, Image.new("RGB", rgb.size, paper), mask)
