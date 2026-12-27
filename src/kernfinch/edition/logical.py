"""Recover native reading order from the saved PDF, matching each drawn run once."""

from ..model import require


def transcript(pdf, lines):
    """The tagged elements of each page. A line that is None only ended a word begun earlier,
    and an element with no other text is left out unless it is a table cell."""
    tree = pdf.root_object["/StructTreeRoot"]
    numbers = tree["/ParentTree"]["/Nums"]
    parents = dict(zip(numbers[::2], numbers[1::2], strict=True))
    pages = {p.indirect_reference.idnum: i for i, p in enumerate(pdf.pages)}
    seen = set()
    visited = set()
    links = set()
    result = [[] for _ in pdf.pages]
    doc = tree["/K"][0]
    last = -1

    def walk(ref, parent, n):
        require(ref.idnum not in visited, "structure", "Structure element repeated")
        visited.add(ref.idnum)
        item = ref.get_object()
        require(
            item.raw_get("/P") == parent and pages[item.raw_get("/Pg").idnum] == n,
            "structure",
            "Wrong reading parent or page",
        )
        kind = item["/S"][1:]
        parts = []
        moved = False
        node = dict(role=kind, parts=parts)
        if "/Alt" in item:
            node["alt"] = str(item["/Alt"])
        for child in item["/K"]:
            if isinstance(child, int):
                owners = parents[pdf.pages[n]["/StructParents"]]
                require(
                    0 <= child < len(lines[n]) and owners[child] == ref and (n, child) not in seen,
                    "structure",
                    "Unreachable or duplicate marked text",
                )
                seen.add((n, child))
                if lines[n][child] is None:
                    moved = True
                else:
                    parts.append(lines[n][child])
            elif child.get_object().get("/Type") == "/MCR":
                # The other half of a picture across two pages.
                mark = child.get_object()
                there, half = pages[mark.raw_get("/Pg").idnum], mark["/MCID"]
                owners = parents[pdf.pages[there]["/StructParents"]]
                require(
                    kind == "Figure"
                    and 0 <= half < len(lines[there])
                    and owners[half] == ref
                    and (there, half) not in seen,
                    "structure",
                    "Unreachable or duplicate marked picture",
                )
                seen.add((there, half))
            elif child.get_object().get("/Type") == "/OBJR":
                obj = child.get_object()
                annotation = obj["/Obj"]
                key = annotation["/StructParent"]
                require(
                    kind == "Link"
                    and key not in links
                    and parents[key] == ref
                    and obj.raw_get("/Pg") == pdf.pages[n].indirect_reference,
                    "structure",
                    "Link outside its reading position",
                )
                links.add(key)
                if "/Dest" in annotation:
                    node["page"] = pages[annotation["/Dest"][0].idnum] + 1
                else:
                    node["url"] = str(annotation["/A"]["/URI"])
            else:
                part = walk(child, ref, n)
                if part is None:
                    moved = True
                else:
                    parts.append(part)
        return None if moved and not parts and kind not in ("TD", "TH") else node

    for ref in doc.get_object()["/K"]:
        n = pages[ref.get_object().raw_get("/Pg").idnum]
        require(n >= last, "structure", "Reading order goes backwards")
        if node := walk(ref, doc, n):
            result[n].append(node)
        last = n
    require(
        len(result) == len(lines)
        and len(seen) == sum(map(len, lines))
        and len(links) + len(result) == len(parents),
        "structure",
        "Content missing from the reading sequence",
    )
    return result
