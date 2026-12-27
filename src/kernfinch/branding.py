"""Self-contained product identity for local workspaces, including offline exports."""

from base64 import b64encode
from functools import lru_cache
from pathlib import Path

from . import __version__


@lru_cache
def asset(name):
    data = (Path(__file__).with_name("brand") / name).read_bytes()
    kind = "png" if name.endswith(".png") else "svg+xml"
    return "data:image/" + kind + ";base64," + b64encode(data).decode("ascii")


def branded(path):
    light = path.name in {"studio.html", "words.html"}
    word = asset("kernfinch-logo.svg" if light else "kernfinch-logo-dark.svg")
    icon = asset("kernfinch-icon.png")
    css = f'''<link rel="icon" href="{icon}"><style>
    .kf-logo{{display:inline-block!important;vertical-align:middle;width:142px;height:32px;flex-shrink:0;background:url("{word}") no-repeat center/contain;margin:0!important}}
    @media(max-width:770px){{.kf-logo{{width:108px;height:26px}}}}
    @media(max-width:490px){{.kf-logo{{width:29px;height:29px;background-image:url("{icon}");border-radius:6px}}}}
    </style>'''
    return (
        path.read_text(encoding="utf-8")
        .replace("</style>", "</style>" + css, 1)
        .replace("KERNFINCH_VERSION", __version__)
        .replace(
            "<!--KERNFINCH-->", '<span role="img" aria-label="Kernfinch" class="kf-logo"></span>'
        )
    )
