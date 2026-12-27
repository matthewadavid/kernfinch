"""Geometry for illustrations, facing spreads, indexed maps, cards and stationery."""

import re

from ..model import LayoutError, require
from ..pictures import open_picture
from ..wording import wording
from .boxes import rich
from .flow import ITEMS, Flow
from .type import Box, Origin, Runs, title_of, trace

# What a handout with free text can hold.
SHEET_TEXT = {
    *("body", *ITEMS, "quote", "h2", "h3", "verse", "epigraph"),
    *("read-aloud", "document", "dm", "aside", "guide", "bargain", "sidebar"),
}

# Pictures that fill a page and can have only a title, for the illustration list.
LEAVES = ("opener", "frontispiece")


def handwritten(item):
    """The lines of a block on a handout, which sets them all alike: a title is the first."""
    if not rich(item):
        return item.body or [item.text]
    require(
        not any(line.startswith(("|", "Table:")) for line in item.body),
        "sheet",
        "A handout has no place for a table. Move it to another section",
        source=item.src,
    )
    title = item.attr.get("title")
    return [f"**{title}**"] * bool(title) + [
        "**" + line.lstrip("# ") + "**" if line.startswith("#") else re.sub("^[-*] ", "• ", line)
        for line in item.body
    ]


class Plates(Flow):
    def fill(self, key, focus=(0.5, 0.5), mode="cover"):
        b = self.b
        self.pg.box.art(key, -b, -b, self.W + 2 * b, self.H + 2 * b, mode, focus)

    def seal(self):
        # Later text lands on a fresh continuation page, so restore that page's measure
        # rather than keep the full-art page's width.
        self.pg.y = self.limit
        self.prev = None
        self.w = self.W - sum(self.margins())

    def caption_text(self, b):
        """The words a picture prints. A title that the reader finds elsewhere is left out: the
        title alone on an opener or frontispiece, which names it in the illustration list, and
        the title of a wrapped picture that repeats the name set beside it."""
        kind = self.layouts.get(b.src, b.attr["layout"])
        title = re.fullmatch(r"\*\*(.+?)\*\*\s*(.*)", b.text, re.S)
        if not title:
            return b.text
        if kind in LEAVES and not title[2]:
            listed = any(
                block.kind == "illustrations"
                for _, _, blocks in self.s.chapters
                for block in blocks
            )
            return "" if listed and b.attr.get("index") != "omit" else b.text
        if kind == "cameo" and title[1].strip(" .:") == b.attr.get("name", "").strip(" .:"):
            return title[2]
        return b.text

    def plate(self, b):
        a = b.attr
        key = a["slot"]
        kind = self.layouts.get(b.src, a["layout"])
        adaptive = (
            self.d.art_direction == "adaptive" or key in self.d.pictures or b.src in self.choices
        )
        focus = tuple(float(x.strip("%")) / 100 for x in a.get("focus", "50% 50%").split())
        require(
            len(focus) == 2 and all(0 <= x <= 1 for x in focus),
            "focus",
            "Invalid art focus",
            key=key,
        )
        if a.get("kit") == "map":
            # The section heading travels with the first map. Use the full
            # remaining measure, keeping any grid and its labels inside trim.

            if self.left < 90:
                self.turn(90)
            caption = self.t.caption(self.sub(b.text), self.w, 9, 11) if b.text else None
            room = self.left - 10 - (caption.h + 4 if caption else 0)
            with open_picture(self.s.asset(key), formats=("PNG", "JPEG")) as image:
                height = min(room, self.w * image.height / image.width)
            box = Box(height)
            box.art(key, 0, 0, self.w, height, "contain")
            if caption:
                box.add(caption, 0, height + 4)
            self.place(box, b, 4, 6)
        elif kind == "turned":
            self.turned(b)
        elif kind == "inset":
            with open_picture(self.s.asset(key), formats=("PNG", "JPEG")) as source:
                height = min(
                    (self.limit - self.d.top) * 0.58, self.w * source.height / source.width
                )
            box = Box(height + 4)
            box.art(key, 0, 0, self.w, height, "contain")
            if b.text:
                box.add(self.t.caption(self.sub(b.text), self.w, 9, 11))
            self.place(box, b, 6, 9, keep=35)
        elif kind in ("half", "cameo"):
            if kind == "half":
                box = Box(186)
                box.art(key, 0, 0, self.w, 182, "cover", focus)
                if b.text:
                    box.add(self.t.caption(self.sub(b.text), self.w, 9, 11))
                self.place(box, b, 6, 8, keep=30)
            else:
                # cameo_reading lays one out with the paragraph beside it.
                require(False, "wrap", "A cameo needs a following paragraph", source=b.src)
        elif kind in ("spread", "mapspread"):
            self.side("left", a.get("lead"))
            for side in ("left", "right"):
                self.new("spread")
                self.fill(key, focus, side)
                self.note(b)
                if side == "left":
                    self.mark(a.get("anchor", "art-" + key))
                if kind == "mapspread":
                    self.map_labels(b, side)
                elif side == "right" and b.text and not adaptive:
                    width = min(self.w, 240)
                    caption = self.t.text(self.sub(b.text), width, 9.2, 12, "i", "right")
                    x = self.W - self.d.outer - width
                    y = self.H - 36 - caption.h
                    self.pg.box.rect(x - 9, y - 5, width + 18, caption.h + 10, self.d.pale)
                    self.pg.box.add(caption, x, y)
                self.seal()
        elif kind == "portrait":
            self.side("left")
            self.new("portrait")
            self.pg.box.art(
                key, -self.b, -self.b, self.W + 2 * self.b, 222 + self.b, "cover", focus
            )
            self.pg.y = 244
            if b.text:
                # The text of the page starts below the caption.
                caption = self.t.caption(self.sub(b.text), self.w, 9, 11)
                self.pg.box.add(caption, self.pg.x, 230)
                self.pg.y = 230 + caption.h + 14
            self.note(b)
            self.text_column()  # The text below takes the measure of the pages after it.
        else:
            self.side(
                a.get("side", "left" if kind in ("frontispiece", "opener") else None), a.get("lead")
            )
            self.new(kind)
            if kind in ("frontispiece", "opener"):
                self.fill(key, focus)
                # The final pass finds the clearest corner of an adaptive picture.
                if (text := self.sub(self.caption_text(b))) and not adaptive:
                    width = min(self.w, 240)
                    odd = self.pg.number % 2
                    caption = self.t.text(text, width, 9.2, 12, "i", "right" if odd else "left")
                    x = self.W - self.d.outer - width if odd else self.d.outer
                    y = self.H - 36 - caption.h
                    self.pg.box.rect(x - 9, y - 5, width + 18, caption.h + 10, self.d.pale)
                    self.pg.box.add(caption, x, y)
            elif kind == "vignette":
                self.pg.box.art(key, self.W / 2 - 64, self.H / 2 - 61, 128, 122)
                if b.text:
                    width = min(self.w, 240)
                    caption = self.t.caption(self.sub(b.text), width, 9, 11)
                    y = self.H / 2 + 73
                    require(
                        y + caption.h <= self.limit,
                        "caption",
                        "The caption is too long for its page",
                        key=key,
                    )
                    self.pg.box.add(caption, (self.W - width) / 2, y)
            else:
                w, h = self.w, self.H - 173
                if a.get("resolution") == "print":
                    with open_picture(self.s.asset(key)) as im:
                        cap = min(w / im.width, h / im.height, 72 / 300)
                        iw, ih = im.width * cap, im.height * cap
                    if min(iw, ih) >= 108 and cap == 72 / 300:
                        w, h = iw, ih
                        self.events.append(
                            dict(
                                kind="resolution_fit",
                                source=b.src,
                                page=self.pg.number,
                                width=w,
                                height=h,
                            )
                        )
                self.pg.box.art(
                    key,
                    self.pg.x + (self.w - w) / 2,
                    67 + (self.H - 173 - h) / 2,
                    w,
                    h,
                    "contain",
                    focus,
                )
                # Adaptive captions need the fitted image bounds from the final pass.
                if not adaptive:
                    caption = self.t.text(self.sub(b.text), self.w, 9.3, 12, "r", "center")
                    self.pg.box.add(caption, self.pg.x, self.H - 94)
            self.note(b)
            self.seal()
        if kind not in ("mapspread", "spread"):
            self.mark("art-" + key)
        if kind != "turned":
            self.mark_picture(b)

    def mark_picture(self, b):
        """Let references find a full-page picture by its own ID, on its first page."""
        if b.key and b.key not in self.anchors:
            p = self.pages[self.sources[b.src][0] - 1]
            self.anchors[b.key] = p.number
            p.anchors.append(b.key)

    def turned(self, b, head=None):
        """A wide picture alone on its page, turned a quarter so that its top is at the left.
        With head, the page also stands for that heading, which is not set."""
        a = b.attr
        require(
            a["layout"] == "turned" and a.get("heading", "hide") == "hide",
            "art",
            'heading="hide" belongs on a picture with layout="turned"',
            source=b.src,
        )
        require(
            head is not None or "heading" not in a,
            "art",
            'heading="hide" needs a level 1 heading directly above the picture',
            source=b.src,
        )
        require(
            not b.text,
            "caption",
            "A turned picture fills its page: put the caption in the text beside it",
            source=b.src,
        )
        # Hiding the title must not discard its page parity or facing illustration.
        inherited = head.attr if head is not None else {}
        for key in ("side", "lead"):
            require(
                key not in a or key not in inherited or a[key] == inherited[key],
                "art",
                "The hidden heading and picture disagree",
                field=key,
                source=b.src,
            )
        self.side(a.get("side", inherited.get("side")), a.get("lead", inherited.get("lead")))
        p = self.new("turned")
        # Clear of the printer's limits, with more room where the page meets the spine.
        edge = max(28, self.d.edge_mm * 72 / 25.4)
        spine = max(45, self.d.binding_mm * 72 / 25.4)
        x = spine if p.number % 2 else edge
        p.box.art(a["slot"], x, edge, self.W - edge - spine, self.H - 2 * edge, "turned")
        if head is not None:
            self.mark(head.key)
            self.outline[head.key] = head.text
            self.note(head)
        self.note(b)
        self.mark_picture(b)
        self.seal()
        if head is not None:
            self.mark("art-" + a["slot"])

    def map_labels(self, b, side):
        box = self.pg.box
        color = self.d.gilt
        safe = self.d.binding_mm * 72 / 25.4 + 1
        for line in b.body[1:]:
            parts = [p.strip() for p in line.removeprefix("- ").split("|")]
            label, pos, target = parts[:3]
            x, y = [float(q) / 100 for q in pos.split()]
            if (x < 0.5) != (side == "left"):
                continue
            x = (x * 2 - int(side == "right")) * self.W
            page = self.folio(target)
            text = label.upper() if len(parts) > 4 else label.upper() + "  " + page
            w = self.t.width_of(text, 7.4, "b", 0.54) + 14
            x = max(
                19 if side == "left" else safe,
                min(x - w / 2, self.W - w - (safe if side == "left" else 19)),
            )
            y = y * self.H - 8
            if len(parts) > 4:
                caption = parts[4] + " · " + page
                width = max(w, self.t.width_of(caption, 8, "i") + 10)
                x = min(x, self.W - width - (safe if side == "left" else 19))
                box.add(self.t.text(text, width, 7.4, 13, "b", "center", track=0.54), x, y)
                box.add(self.t.text(caption, width, 8, 11, "i", "center"), x, y + 13)
            else:
                box.rect(x - 0.65, y - 0.65, w + 1.3, 16.3, color)
                box.rect(x, y, w, 15, self.d.pale)
                box.add(self.t.text(text, w - 6, 7.4, 15, "b", "center", track=0.54), x + 3, y)
        if side == "right":
            a = b.attr
            _, _, description = b.body[0].partition("** ")
            title = title_of(b.body[0])
            try:
                u, v, w = map(float, a["cartouche"].split())
            except (KeyError, ValueError):
                raise LayoutError(
                    "mapspread",
                    'A map spread needs cartouche="x y width" (three numbers)',
                    src=b.src,
                ) from None
            require("kicker" in a, "mapspread", "A map spread needs a kicker", src=b.src)
            w = w * 0.02 * self.W
            cart = Box(9)
            cart.add(self.t.small(a["kicker"], w - 20, 7, "center"), 10)
            cart.add(self.t.text(title, w - 20, 17, 24, "r", "center", color), 10)
            if description:
                cart.add(self.t.text(self.sub(description), w - 24, 10.8, 13, "i", "center"), 12)
                cart.h += 5
            if a.get("note"):
                cart.add(self.t.text(self.sub(a["note"]), w - 26, 8.7, 11, "i", "center"), 13)
            cart.h += 10
            x = min(self.W - w - 21, max(safe, (u * 0.02 - 1) * self.W - w / 2))
            y = min(self.H - 34 - cart.h, v * 0.01 * self.H - cart.h / 2)
            box.rect(x - 1, y - 1, w + 2, cart.h + 2, color)
            box.rect(x, y, w, cart.h, self.d.pale)
            box.add(cart, x, y)
            if "compass" in a:
                x, y = map(float, a["compass"].split())
                x = (x * 0.02 - 1) * self.W
                y = y * 0.01 * self.H
                box.dot(x, y, 19, self.d.gilt)
                box.dot(x, y, 17.9, self.d.pale)
                box.dot(x, y, 13, self.d.gilt)
                box.dot(x, y, 12, self.d.pale)
                box.rect(x - 22, y - 0.6, 44, 1.2, self.d.ink)
                box.rect(x - 0.6, y - 21, 1.2, 42, self.d.ink)
                box.dot(x, y, 4, self.d.gilt)
                box.add(self.t.small("N", 22, 9, "center", self.d.ink), x - 11, y - 35)

    def atlas(self, head, b):
        self.side("left")
        p = self.new("map")
        self.mark(head.key)
        self.note(head)
        self.note(b)
        self.outline[head.key] = head.text
        a = head.attr
        key = b.key
        maps = self.s.meta.get("maps", {})
        require(key in maps, "map", "List this map's artwork under maps in book.json", map=key)
        slot = maps[key]["slot"]
        m = self.W + 2 * self.b
        if self.d.mirror_binding and self.b:
            # Align pins to the visible artwork. Only the inner bleed reflects.
            m = self.W + self.b
            p.box.art(slot, -self.b, -self.b, m + self.b, m, "leaf_left")
        else:
            p.box.art(slot, -self.b, -self.b, m, m, "cover")
        from .printpdf import position

        (ax, ay, aw, ah), _ = position(self, p.box.ops[-1])
        pins = self.s.pins.get(key)
        require(
            pins and len(set(x[0] for x in pins)) == len(pins),
            "map",
            "Provide distinct numbered pins",
            map=key,
        )
        for num, x, y, _ in pins:
            xx = ax + x * aw / 1000
            yy = ay + y * ah / 1000
            p.box.dot(xx, yy, 9, self.d.accent)
            p.box.dot(xx, yy, 8, self.d.pale)
            p.box.add(
                self.t.text(str(num), 15, 9.6, 16, "b", "center", self.d.accent), xx - 7.5, yy - 8
            )
        p.y = self.W + self.b + 13
        p.box.add(
            self.t.small(a.get("map_kicker", a.get("kicker", "")), self.w, 7.6, "center"), p.x, p.y
        )
        p.box.add(
            self.t.text(a.get("map_title", head.text), self.w, 18, 24, "r", "center"), p.x, p.y + 13
        )
        n = (len(pins) + 1) // 2
        for i, (num, _, __, label) in enumerate(pins):
            p.box.add(
                self.t.text(f"**{num}** · {label}", self.w / 2 - 10, 9.3, 13),
                p.x + 10 + (i // n) * self.w / 2,
                p.y + 45 + 14 * (i % n),
            )
        self.mark("map-" + head.key)
        self.seal()

    def annotated(self, box, document, notes, w):
        # Convert each quoted phrase into an inline numbered marker. A short
        # measurement token reserves the actual circle width before breaking.
        content = document.text
        for i, note in enumerate(notes, 1):
            phrase = re.search(r"\*([^*]+)\*", note.text)
            require(
                phrase and phrase[1] in content,
                "note",
                "A note must quote its document",
                source=note.src,
            )
            content = content.replace(phrase[1], phrase[1] + f" §{i}", 1)
        for row in self.t.lines(content, w, 14.2, 23, "i", "justify"):
            _, x, y, size, tracking, color, runs, length = row.ops[0]
            for dx, face, word in runs:
                if word.startswith("§"):
                    match = re.fullmatch(r"§(\d+)([.,]?)", word)
                    require(match, "note", "Malformed marker", marker=word)
                    xx = dx + x + 6
                    row.dot(xx, y - 5, 6, self.d.accent)
                    row.add(
                        self.t.text(match[1], 10, 8, 12, "b", "center", "#FFFFFF"), xx - 5, y - 11
                    )
                    if match[2]:
                        row.add(self.t.text(match[2], 7, 14.2, 23, "i"), dx + x + 13, 0)
            # Keep the holes in the text line visible to collision checking.
            row.ops.pop(0)
            for dx, face, word in runs:
                if word.startswith("§"):
                    continue
                row.ops.append(
                    (
                        "line",
                        x + dx,
                        y,
                        size,
                        tracking,
                        color,
                        Runs([(0, face, word)], 1.0, origin="annotation"),
                        self.t.metrics(face, word)[0] * size,
                    )
                )
            box.add(row)

    def handout(self, h, body, notes=None):
        a = h.attr
        self.side(a.get("side", "left" if a.get("layout") == "deed" else None), a.get("lead"))
        p = self.new("handout")
        self.mark(h.key)
        self.note(h)
        if "nobookmark" not in a:
            self.outline[h.key] = h.text
        for item in body:
            self.note(item)
        setting = self.d.writing.get(h.key)
        if setting:
            require(
                not notes and not a.get("rules") and "sheet" not in a,
                "writing",
                "Use a free-text handout",
                key=h.key,
            )
        if "sheet" in a:
            self.cards(h, body[0])
            self.seal()
            return
        for name, use in (("bg", "a picture from art/"), ("inset", "four margins in inches")):
            require(a.get(name), "handout", f"Give the handout {name}: {use}", source=h.src)
        inset = a["inset"].split()
        require(
            len(inset) == 4 and all(re.fullmatch(r"\d*\.?\d+", v) for v in inset),
            "handout",
            'Write the margins of a handout as inset="top right bottom left", in inches',
            source=h.src,
        )
        for item in [] if "rules" in a or notes else body:
            require(
                item.kind in SHEET_TEXT,
                "handout",
                "A handout holds text only. Move this block to another section",
                source=item.src,
                kind=item.kind,
            )
        self.fill(
            a["bg"],
            mode=("leaf_left" if p.number % 2 == 0 else "leaf_right")
            if self.d.handout_binding and self.b
            else "cover",
        )
        top, right, bottom, left = [float(x) * 72 for x in inset]
        w = self.W - left - right
        if "rules" in a:
            p.box.add(self.t.small(a["kicker"] + " · " + h.text, w, 8, "center"), left, top)
            start, pitch = [(self.H + 2 * self.b) * float(v) for v in a["rules"].split()]
            start -= self.b
            table = body[0]
            self.tables[table.src] = dict(
                rows=len(table.body) - 1,
                headers=[],
                placements=[p.number] * (len(table.body) - 1),
                treatment="ruled",
            )
            for r, row in enumerate(table.body[1:]):
                y = start + 2 * pitch * r - 10
                for j, (x, ww) in enumerate([(0, 0.14), (0.15, 0.23), (0.40, 0.60)]):
                    text = self.sub(row[j])
                    for size in (9.7, 9.2, 8.7, 8.2):
                        lines = self.t.lines(
                            text, w * ww, size, 12, "i" if j == 2 else "r", hyphen=False
                        )
                        if len(lines) <= 2:
                            break
                    require(len(lines) <= 2, "ledger", "Writing exceeds two rules", row=r)
                    if len(lines) == 2:  # An export needs the distance they are drawn at.
                        lines[0].ops[0][6].origin.lead = pitch
                    for i, line in enumerate(lines):
                        p.box.add(line, left + x * w, y + pitch * i)
        else:
            if setting:
                left += setting.offset
                require(
                    min(left, self.W - left - w) >= self.d.edge_mm * 72 / 25.4,
                    "writing",
                    "Writing outside safe area",
                    key=h.key,
                )
            for size in [setting.size] if setting else [12, 11.5, 11, 10.5, 10, 9.5, 9]:
                content = Box()
                content.add(self.t.small(a.get("doc_kicker", a.get("kicker", "")), w, 8, "center"))
                content.add(
                    self.t.text(
                        a.get("doc_title", h.text),
                        w,
                        setting.title if setting else 20,
                        max(setting.title_leading, setting.title * 1.2) if setting else 29,
                        "r",
                        "center",
                    )
                )
                content.h += setting.before if setting else 12
                if notes:
                    self.annotated(content, body[0], notes, w)
                first = True
                for item in [] if notes else body:
                    label = item.attr.get("label", "•") + " " if item.kind in ITEMS else ""
                    for line in handwritten(item):
                        content.add(
                            self.t.text(
                                label + self.sub(line),
                                w,
                                size,
                                setting.leading if setting else size * 1.43,
                                setting.face
                                if setting
                                else "i"
                                if item.kind in ("read-aloud", "document")
                                else "r",
                                setting.align if setting else "justify",
                                indent=setting.indent if setting and not first else 0,
                            )
                        )
                        first = False
                        content.h += setting.after if setting else 7
                if content.h <= self.H - bottom - top + 7:
                    break
            require(
                content.h <= self.H - bottom - top + 7,
                "handout",
                "Writing exceeds handout",
                key=h.key,
            )
            self.writing[h.key] = dict(
                page=p.number,
                size=size,
                leading=setting.leading if setting else size * 1.43,
                settings=setting.model_dump() if setting else None,
            )
            p.box.add(content, left, top)
        self.seal()

    def cards(self, h, b):
        a = b.attr
        crop = tuple(map(float, a["crop"].split()))
        width = float(a["card_w"]) * 72

        with open_picture(self.s.asset(a["frame"])) as frame:
            height = width * (frame.height * crop[3]) / (frame.width * crop[2])
        require(
            len(b.body) <= 6 and height * 2 + 104 < self.H - self.d.edge_mm * 72 / 25.4,
            "cards",
            "Cards exceed the sheet",
        )
        p = self.pg
        p.box.add(self.t.small(h.attr["kicker"], self.w, 8, "center"), p.x, 49)
        p.box.add(self.t.text(h.text, self.w, 19, 26, "r", "center"), p.x, 63)
        for i, row in enumerate(b.body):
            x = p.x + (self.w / 3) * (i % 3) + (self.w / 3 - width) / 2
            y = 94 + (height + 10) * (i // 3)
            p.box.art(a["frame"], x, y, width, height, "contain", crop=crop)
            num, caption = row.split(". ", 1)
            box = Box()
            box.add(self.t.small(num.zfill(2), width - 36, 9, "center"))
            box.h += 8
            box.add(self.t.text(self.sub(caption), width - 36, 9.5, 12.2, "i", "center"))
            require(box.h <= height - 50, "cards", "Card copy exceeds frame", card=num)
            p.box.add(box, x + 18, y + (height - box.h) / 2)

    def cast(self, h, subhead, b):
        a = h.attr
        self.side("left")
        p = self.new("cast")
        self.note(h)
        self.mark(h.key)
        self.outline[h.key] = h.text
        self.note(subhead)
        p.box.add(self.t.small(a["kicker"], self.w, 8), p.x, 59)
        p.box.add(self.t.text(h.text, self.w, 20), p.x, 74)
        styled = self.d.caption_style != "classic"
        if styled:
            p.box.rect(p.x, 104, 42, 0.8, self.d.gilt)
        intro = self.t.text(
            self.sub(a["lede"]), self.w, 10 if styled else 9.5, 12, "i" if styled else "r"
        )
        top = 114 if styled else 106
        p.box.add(intro, p.x, top)
        require(
            subhead.kind == "body" and b.kind == "table",
            "cast",
            "Expected a caption and a portrait table",
        )
        caption = self.t.text(self.sub(subhead.text), self.w, 9, 11, "i")
        y = top + intro.h + 4
        require(
            y + caption.h + 4 <= (183 if styled else 162),
            "cast",
            "Introduction overlaps the portraits",
            source=subhead.src,
        )
        p.box.add(caption, p.x, y)
        slots = a["portraits"].split()
        require(len(slots) == len(b.body) - 1 == 12, "cast", "This spread needs twelve portraits")
        stats = self.special_table(b, "portraits")
        for i, (slot, row) in enumerate(zip(slots, b.body[1:])):
            if i == 6:
                p = self.new("cast")
            if i % 6 == 0:
                self.note(b)
            stats["placements"].append(p.number)
            w = self.w / 3 - 8
            x = p.x + i % 3 * self.w / 3 + 4
            y = (162 if i < 6 else 70) + (i % 6 // 3) * (241 if i < 6 else 273)
            if styled and i < 6:
                y = 183 + (i // 3) * 215
            p.box.art(slot, x + (w - 78) / 2, y, 78, 98 if i < 6 else 105, "medallion")
            copy = Box()
            if styled:
                copy.add(
                    self.t.caption(
                        "**" + row[0] + "**",
                        w,
                        9,
                        15,
                        color=self.d.accent
                        if self.d.version in ("0.8", "0.9", "1.0", "1.1")
                        else None,
                    )
                )
            else:
                copy.add(self.t.text(row[0], w, 11, 15, "b", "center"))
            for j, cell in enumerate(row[1:]):
                copy.add(self.t.text(self.sub(cell), w, 8.65, 10.55, "i" if j else "r", "center"))
            require(copy.h < 135, "cast", "Portrait caption too long", key=slot, height=copy.h)
            p.box.add(copy, x, y + (103 if i < 6 else 127))
        self.seal()

    def special_table(self, b, treatment):
        stats = dict(rows=len(b.body) - 1, headers=[], placements=[], treatment=treatment)
        self.tables[b.src] = stats
        return stats

    def clock(self, h, intro, b):
        a = h.attr
        self.side("left", a.get("lead"))
        stats = self.special_table(b, "clock")
        require(len(b.body) == 8, "clock", "Expected seven stages")
        for side in range(2):
            p = self.new("clock")
            if not side:
                self.mark(h.key)
                self.note(h)
                self.note(intro)
                self.outline[h.key] = h.text
            self.note(b)
            require(
                "clock_motif" in self.s.meta,
                "clock",
                "Name the artwork for this page as clock_motif in book.json",
                source=b.src,
            )
            motif = self.s.meta["clock_motif"]["band"]
            self.pg.box.art(
                motif,
                -self.b,
                self.H - (307 if self.d.version in ("0.8", "0.9", "1.0", "1.1") else 313),
                self.W + 2 * self.b,
                256 + self.b,
                "right" if side else "left",
            )
            for col in range(4):
                j = 4 * side + col
                x = p.x + col * (self.w + 8) / 4
                w = (self.w + 8) / 4 - 8
                block = Box()
                if j == 0:
                    block.add(self.t.small(a.get("kicker", ""), w, 7.5))
                    block.h += 5
                    block.add(self.t.text(h.text, w, 23, 24))
                    block.h += 12
                    block.add(self.t.text(self.sub(intro.text), w, 10.5, 14, "i"))
                else:
                    stats["placements"].append(p.number)
                    dish, art, desc, dev, move, sign, target = b.body[j]
                    block.art(art, 0, 0, w, 48)
                    block.h = 55
                    block.add(self.t.small(a["label"] + " " + dish, w, 7.6))
                    block.h += 5
                    block.rect(0, block.h, w, 0.75, self.d.gilt)
                    block.h += 6
                    block.add(self.t.text(self.sub(desc), w, 9.9, 13, "i"))
                    for label, words in zip(b.body[0][3:6], (dev, move, sign)):
                        block.h += 10
                        block.add(self.t.small(label, w, 7))
                        block.add(self.t.text(self.sub(words), w, 9.6, 12.7))
                    block.h += 9
                    block.add(
                        self.t.text(
                            wording(self.d.hyphen_language).page + " " + self.folio(target),
                            w,
                            10,
                            12,
                            "i",
                        )
                    )
                require(block.h < self.H - 260, "clock", "Stage overflows", stage=j, height=block.h)
                p.box.add(block, x, 62)
        self.seal()

    def cameo_reading(self, c, b, heading=None, second=None):
        # A caption sits under the picture, in its width, and the text runs around both.
        caption = self.sub(self.caption_text(c))
        caption = self.t.caption(caption, 96, 8.2, 10) if caption else None
        below = caption.h + 6 if caption else 0
        if self.d.contour_wrap:
            from .subjects import exclusions

            key = c.attr["slot"]
            side = c.attr.get("side", "right")
            mode = c.attr.get("wrap", "oval")
            point, lead = (v * self.scale for v in self.metrics())
            lead = max(point * 1.12, self.pg.story_leading or lead)
            box = Box()
            x = 3 if side == "left" else self.w - 99
            name = c.attr.get("name", "")
            top = 15 if name else 0
            box.art(key, x, top, 96, 118, "medallion" if mode == "oval" else "contain")
            if caption:
                box.add(caption, x, top + 124)
                box.h = 0
            if name:
                box.add(
                    self.t.text(name, self.w - 110, 11.5, 15, "bi"), 110 if side == "left" else 0
                )

            def beside(y):
                return exclusions(
                    self.s, key, mode, side, 96, 118, lead, y - top, self.d.wrap_gap, below
                )

            bands = beside(box.h)

            def place_contour(text, layout, limits):
                origin = Origin(
                    text, self.w, point, lead, align="justify", color=self.d.ink, role="contour"
                )
                origin.contour = tuple(
                    self.w - sum(limits[i]) if i < len(limits) else self.w
                    for i in range(len(layout))
                )
                for row in self.t.rows(layout, point, lead):
                    box.add(trace(row, origin))

            text = self.styled(b.text, "text")
            rows = self.t.wrap(
                text,
                round(self.w, 4),
                point,
                "r",
                0,
                0,
                "justify",
                0,
                self.d.hyphenate,
                bands,
            )
            place_contour(text, rows, bands)
            bands = list(bands[: len(rows)])
            count = len(rows)
            use = False
            if second and box.h < top + 116 + below:
                rest = beside(box.h + 5)
                second_text = self.styled(second.text, "text")
                extra = self.t.wrap(
                    second_text,
                    round(self.w, 4),
                    point,
                    "r",
                    0,
                    0,
                    "justify",
                    0,
                    self.d.hyphenate,
                    rest,
                )
                if len(extra) <= 6 and box.h + 5 + lead * len(extra) <= self.limit - self.d.top:
                    box.h += 5
                    place_contour(second_text, extra, rest)
                    bands.extend(rest[: len(extra)])
                    count += len(extra)
                    use = True
            box.h = max(top + 121 + below, box.h)
            self.place(box, b, 6, 7)
            if heading:
                self.mark(heading.key)
                self.note(heading)
            self.note(c)
            self.mark("art-" + key)
            if use:
                self.note(second)
                self.mark(second.key)
            self.wraps.append(
                dict(
                    page=self.pg.number,
                    key=key,
                    shape=mode,
                    side=side,
                    gap=self.d.wrap_gap,
                    bands=bands,
                    lines=count,
                    paragraphs=1 + int(use),
                )
            )
            return use
        size, lead = self.metrics() if self.d.direction != "legacy" else (10.25, 13.65)
        box = Box()
        if not heading:  # A heading above the picture has already set its name.
            box.add(self.t.text(c.attr.get("name", ""), self.w - 110, 11.5, 15, "bi"))
        text = self.styled(b.text, "text")
        box.add(
            self.t.text(text, self.w - 110, size * self.scale, lead * self.scale, "r", "justify")
        )
        box.art(c.attr["slot"], self.w - 99, 0, 96, 113, "medallion")
        if caption:
            box.add(caption, self.w - 99, 119)
        box.h = max(114 + below, box.h)
        self.place(box, b, 4, 4)
        self.note(c)
        self.mark("art-" + c.attr["slot"])
