"""Internal navigation shared by IDML export and package readback."""

from collections import Counter
from xml.sax.saxutils import quoteattr as a

from .model import require


class Navigation:
    def __init__(self, edition):
        self.e = edition
        self.targets = {i: key for key, i in edition.s.targets.items()}
        self.links = []
        self.bookmarks = []
        self.pages = {}

    def mark(self, piece, page):
        """Recover digit offsets from drawn words, before merging page fragments."""
        url = getattr(piece.origin, "url", None)
        if url and piece.letters:
            piece.links.append((0, len(piece.letters), page, url))
            return
        if not any(
            getattr(op[6], "link", None) or any(getattr(w, "links", ()) for _, _, w in op[6])
            for op in piece.ops
        ):
            return
        solid = [i for i, (_, c) in enumerate(piece.letters) if not c.isspace()]
        cursor = int(piece.starts and piece.origin.initial)
        for op in piece.ops:
            runs = op[6]
            start = cursor
            for _, _, word in runs:
                for lo, hi, n in getattr(word, "links", ()):
                    left, right = [
                        cursor + sum(not c.isspace() for c in word[:i]) for i in (lo, hi)
                    ]
                    key = self.targets[n]
                    require(
                        0 <= left < right <= len(solid) and word[lo:hi] == str(self.e.anchors[key]),
                        "idml",
                        "Page citation does not match the proof",
                        page=page,
                        target=key,
                    )
                    first, end = solid[left], solid[right - 1] + 1
                    require(
                        "".join(c for _, c in piece.letters[first:end]) == word[lo:hi],
                        "idml",
                        "Page citation moved inside its story",
                        page=page,
                    )
                    piece.links.append((first, end, page, key))
                cursor += sum(not c.isspace() for c in word)
            # A discretionary hyphen is absent from the original story.
            if (
                runs
                and runs[-1][2].endswith("-")
                and (cursor > len(solid) or piece.letters[solid[cursor - 1]][1] != "-")
            ):
                cursor -= 1
            if getattr(runs, "link", None):
                piece.links.append((solid[start], solid[cursor - 1] + 1, page, runs.link[0]))

    def source(self, content, page, key):
        i = len(self.links) + 1
        destination = self.e.anchors.get(key)
        number = destination is not None and content == f"<Content>{destination}</Content>"
        self.links.append(
            dict(source=page, anchor=key, page=destination, id=f"kfs{i}", numeric=number)
        )
        return (
            f'<HyperlinkTextSource Self="kfs{i}" Name="Kernfinch {i}" Hidden="false" '
            f'AppliedCharacterStyle="n">{content}</HyperlinkTextSource>'
        )

    def xml(self):
        from .edition.printpdf import page_links, web_links
        from .edition.source import web_host

        expected = Counter((p.number, k) for p in self.e.pages for k, *_ in page_links(self.e, p))
        web = {(p.number, url) for p in self.e.pages for url, _ in web_links(p)}
        require(
            {(r["source"], r["anchor"]) for r in self.links if r["page"] is None} == web,
            "idml",
            "Source URLs differ from proof",
        )
        require(
            Counter((r["source"], r["anchor"]) for r in self.links if r["page"] is not None)
            == expected,
            "idml",
            "Internal links differ from the page proof",
        )
        dests = {key: i for i, key in enumerate(sorted({r["anchor"] for r in self.links}), 1)}
        out = []
        for key, i in dests.items():
            if key not in self.e.anchors:
                web_host(key)
                out.append(
                    f'<HyperlinkURLDestination Self="kfd{i}" Name={a(key)} DestinationURL={a(key)} Hidden="false" DestinationUniqueKey="{i}"/>'
                )
                continue
            uid = self.pages[self.e.anchors[key]]
            out.append(
                f'<HyperlinkPageDestination Self="kfd{i}" Name={a(key)} NameManually="true" '
                f'DestinationPage="{uid}" Hidden="false" DestinationUniqueKey="{i}"/>'
            )
        for i, link in enumerate(self.links, 1):
            n = dests[link["anchor"]]
            out.append(
                f'<Hyperlink Self="kfh{i}" Name="Kernfinch {i}" Source="kfs{i}" Visible="false" '
                f'Highlight="None" Width="Thin" BorderStyle="Solid" Hidden="false" DestinationUniqueKey="{n}">'
                '<Properties><BorderColor type="enumeration">Black</BorderColor>'
                f'<Destination type="object">kfd{n}</Destination></Properties></Hyperlink>'
            )
        for i, (key, title) in enumerate(self.e.outline.items(), 1):
            page = self.e.anchors[key]
            self.bookmarks.append(dict(title=title, page=page))
            out.append(
                f'<Bookmark Self="kfb{i}" Name={a(title)} Destination="{self.pages[page]}"/>'
            )
        return "".join(out)


def read_navigation(trees):
    """Follow every reference through the serialized XML to its actual page."""
    doc = trees["designmap.xml"]
    pages = {
        p.get("Self"): int(p.get("Name"))
        for name, root in trees.items()
        if name.startswith("Spreads/")
        for p in root.iter("Page")
    }
    sources = {
        s.get("Self"): s
        for name, root in trees.items()
        if name.startswith("Stories/")
        for s in root.iter("HyperlinkTextSource")
    }
    from .edition.source import web_host

    dests = {d.get("Self"): d for d in doc.findall("HyperlinkPageDestination")}
    for d in doc.findall("HyperlinkURLDestination"):
        web_host(d.get("DestinationURL"))
        require(
            d.get("DestinationURL") == d.get("Name")
            and d.get("Self") not in dests
            and d.get("DestinationPage") is None,
            "idml",
            "Changed web destination",
        )
        dests[d.get("Self")] = d
    used = set()
    links = []
    for link in doc.findall("Hyperlink"):
        d = dests.get(link.findtext("Properties/Destination"))
        s = sources.pop(link.get("Source"), None)
        require(
            d is not None
            and s is not None
            and (d.get("DestinationPage") in pages or d.tag == "HyperlinkURLDestination")
            and d.get("DestinationUniqueKey") == link.get("DestinationUniqueKey")
            and any(el.text for el in s.iter("Content")),
            "idml",
            "Broken internal hyperlink",
        )
        used.add(d.get("Self"))
        page = pages.get(d.get("DestinationPage"))
        links.append(
            dict(
                id=s.get("Self"),
                numeric=page is not None and s.findtext("Content") == str(page),
                anchor=d.get("Name"),
                page=page,
            )
        )
    require(
        not sources and used == set(dests),
        "idml",
        "Orphan hyperlink resource",
    )
    bookmarks = []
    for b in doc.iter("Bookmark"):
        require(b.get("Destination") in pages and b.get("Name"), "idml", "Invalid bookmark")
        bookmarks.append(dict(title=b.get("Name"), page=pages[b.get("Destination")]))
    return links, bookmarks
