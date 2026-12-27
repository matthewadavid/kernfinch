"""The tests see the styles that come with Kernfinch and one own style, never the ones on this
computer. The own style asks for typefaces that do not come with Kernfinch."""

import json
import os
import tempfile
from pathlib import Path

ATELIER = dict(
    imprint="Atelier",
    style=dict(
        name="Clay and slate",
        description="Slate type on a clay page, for tests.",
        ink="#24303A",
        headings="#28466B",
        accent="#6B4A2E",
        paper="#EFE0CC",
        rule="#A58A4A",
        display_font="dm-serif",
        caption="rubric",
        banded=True,
        outside=True,
        title=22,
    ),
    ground="#FBECE1",
    frame="#24303A",
    preferred_body="Georgia",
    preferred_display="Bookman Old Style",
    imagery="Plain objects on a table.",
    decoration="Fine rules.",
    grid="One column.",
)

folder = Path(tempfile.mkdtemp(prefix="kernfinch-styles-"))
(folder / "atelier.json").write_text(json.dumps(ATELIER), encoding="utf-8")
os.environ["KERNFINCH_STYLES"] = str(folder)
