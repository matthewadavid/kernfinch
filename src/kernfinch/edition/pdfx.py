"""Create PDF/X-4, PDF/X-1a and PDF/X-3 candidates and inspect the restricted Kernfinch CMYK output subset."""

from uuid import NAMESPACE_URL, uuid5
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    DecodedStreamObject,
    DictionaryObject,
    NumberObject,
    RectangleObject,
)
from pypdf.generic import NameObject as Name
from pypdf.generic import TextStringObject as String

from .. import __version__
from ..model import digest, require
from .color import parse_icc

VERSION = "PDF/X-4"
X1 = "PDF/X-1a:2001"
X3 = "PDF/X-3:2002"
X1_VERSION = "PDF/X-1:2001"
ID_NAMESPACE = "http://www.npes.org/pdfx/ns/id/"


def metadata(title, author, uid):
    # Deterministic dates agree with the invariant ReportLab document info.
    producer = "Kernfinch " + __version__
    timestamp = "2000-01-01T00:00:00Z"
    return f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:pdfxid="{ID_NAMESPACE}"
 xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:pdf="http://ns.adobe.com/pdf/1.3/"
 xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/" xmlns:dc="http://purl.org/dc/elements/1.1/"
 pdfxid:GTS_PDFXVersion="{VERSION}" pdf:Trapped="False" pdf:Producer="{producer}"
 xmp:CreatorTool="{producer}" xmp:CreateDate="{timestamp}" xmp:ModifyDate="{timestamp}"
 xmp:MetadataDate="{timestamp}" xmpMM:VersionID="1" xmpMM:RenditionClass="default" xmpMM:DocumentID="uuid:{uid}" xmpMM:InstanceID="uuid:{uid}">
<dc:format>application/pdf</dc:format>
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{escape(title)}</rdf:li></rdf:Alt></dc:title>
<dc:creator><rdf:Seq><rdf:li>{escape(author)}</rdf:li></rdf:Seq></dc:creator>
</rdf:Description></rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>""".encode()


def finish(path, profile, trim=None):
    """Attach one output condition to native DeviceCMYK marks. Never relabel an RGB proof."""
    writer = PdfWriter(clone_from=str(path))
    target = profile.standard
    classic = profile.legacy
    writer.pdf_header = "%PDF-1.3" if classic else "%PDF-1.6"
    if classic:
        writer.root_object.pop("/Version", None)
        require(profile.data[8] == 2, "icc", "Use a version 2 ICC for the classic PDF/X targets")
    info = writer.metadata
    title, author = info.title or path.stem, info.author or ""
    uid = uuid5(NAMESPACE_URL, digest(path.read_bytes()) + profile.sha)
    writer._ID = ArrayObject([ByteStringObject(uid.bytes), ByteStringObject(uid.bytes)])
    writer.add_metadata(
        {
            "/Title": title,
            "/Author": author,
            "/Creator": "Kernfinch " + __version__,
            "/Producer": "Kernfinch " + __version__,
            "/GTS_PDFXVersion": X1_VERSION if target == X1 else target,
            **({"/GTS_PDFXConformance": X1} if target == X1 else {}),
            "/CreationDate": "D:20000101000000Z",
            "/ModDate": "D:20000101000000Z",
        }
    )
    writer._info[Name("/Trapped")] = Name("/False")
    root = writer.root_object
    profile_stream = DecodedStreamObject()
    profile_stream.set_data(profile.data)
    profile_stream[Name("/N")] = NumberObject(4)
    intent = DictionaryObject(
        {
            Name("/Type"): Name("/OutputIntent"),
            Name("/S"): Name("/GTS_PDFX"),
            Name("/OutputConditionIdentifier"): String("Custom"),
            Name("/Info"): String(profile.name),
            Name("/OutputCondition"): String(profile.name),
            Name("/DestOutputProfile"): writer._add_object(profile_stream),
        }
    )
    root[Name("/OutputIntents")] = ArrayObject([writer._add_object(intent)])
    if not classic:
        xmp = DecodedStreamObject()
        xmp.set_data(metadata(title, author, uid))
        xmp[Name("/Type")] = Name("/Metadata")
        xmp[Name("/Subtype")] = Name("/XML")
        root[Name("/Metadata")] = writer._add_object(xmp)
    for p in writer.pages:
        if trim:
            p.trimbox = RectangleObject(trim)
            p.bleedbox = RectangleObject(p.mediabox)
        if classic:
            require("/Group" not in p, "opacity", "Classic output must be opaque")
            continue
        p[Name("/Group")] = DictionaryObject(
            {Name("/S"): Name("/Transparency"), Name("/CS"): Name("/DeviceCMYK")}
        )
    with path.open("wb") as f:
        writer.write(f)
    writer.close()
    result = check(path, profile.sha)
    require(result["ok"], "pdfx", "Native CMYK checks failed", failures=result["failures"][:8])
    return result


def check(path, expected_icc=None):
    """Read back every page. Report only properties that have been measured."""
    failures = []

    def flag(name, number=None):
        failures.append(dict(check=name, page=number))

    pdf = PdfReader(path, strict=True)
    require(not pdf.is_encrypted, "encrypted", "Encrypted files are outside the print profile")
    root = pdf.root_object
    info = pdf.metadata or {}
    version = info.get("/GTS_PDFXVersion")
    target = X1 if version == X1_VERSION else version
    classic = target in (X1, X3)
    if pdf.pdf_header != ("%PDF-1.3" if classic else "%PDF-1.6") or classic and "/Version" in root:
        flag("pdf_version")
    if not pdf.trailer.get("/ID"):
        flag("file_id")
    if not len(pdf.pages):
        flag("empty")
    if any(v in root for v in ["/OpenAction", "/AA", "/AcroForm", "/Names", "/OCProperties"]):
        flag("interactive_content")
    info = pdf.metadata or {}
    if not all(info.get(k) for k in ("/Title", "/CreationDate", "/ModDate")):
        flag("document_info")
    if (
        info.get("/Trapped") != "/False"
        or version not in (X1_VERSION, X3, VERSION)
        or info.get("/GTS_PDFXConformance") != (X1 if target == X1 else None)
    ):
        flag("pdfx_info")
    metadata_ok = False
    if "/Metadata" in root:
        try:
            doc = ElementTree.fromstring(root["/Metadata"].get_data())
            mm = "{http://ns.adobe.com/xap/1.0/mm/}"
            for key in ["VersionID", "RenditionClass"]:
                if not any(node.get(mm + key) or node.findtext(mm + key) for node in doc.iter()):
                    flag("xmp_" + key)
            metadata_ok = any(
                node.get("{" + ID_NAMESPACE + "}GTS_PDFXVersion") == VERSION for node in doc.iter()
            )
        except ElementTree.ParseError:
            pass
    if classic and "/Metadata" in root:
        flag("legacy_metadata")
    if not classic and not metadata_ok:
        flag("xmp_identity")
    profiles = root.get("/OutputIntents", [])
    profile_id = profile_name = None
    if len(profiles) != 1:
        flag("output_intent")
    else:
        intent = profiles[0].get_object()
        if intent.get("/S") != "/GTS_PDFX" or not intent.get("/OutputConditionIdentifier"):
            flag("intent_type")
        if "/DestOutputProfile" not in intent:
            flag("missing_profile")
        else:
            obj = intent["/DestOutputProfile"]
            data = obj.get_data()
            profile_id = digest(data)
            parsed = parse_icc(data)
            if classic and data[8] != 2:
                flag("legacy_profile")
            if (
                parsed.profile.xcolor_space != "CMYK"
                or parsed.profile.device_class != "prtr"
                or obj.get("/N") != 4
            ):
                flag("cmyk_profile")
            profile_name = parsed.profile.profile_description
            if expected_icc and profile_id != expected_icc:
                flag("wrong_profile")
    fonts = set()
    art = set()
    black = 0
    for number, page in enumerate(pdf.pages, 1):
        if page.get("/Annots") or "/AA" in page:
            flag("annotations", number)
        if "/ArtBox" in page or "/TrimBox" not in page or "/BleedBox" not in page:
            flag("print_boxes", number)
        for outer, inner in ((page.mediabox, page.bleedbox), (page.bleedbox, page.trimbox)):
            if min(inner.width, inner.height) <= 0 or any(
                float(outer[i] - inner[i]) * (1 if i < 2 else -1) > 0.002 for i in range(4)
            ):
                flag("box_order", number)
        res = page["/Resources"]
        if classic and "/Group" in page:
            flag("transparency", number)
        if "/Group" in page and page["/Group"].get("/CS") != "/DeviceCMYK":
            flag("blend_space", number)
        if any(key in res for key in ["/Pattern", "/ExtGState", "/ColorSpace"]):
            flag("unverified_resource", number)
        for ref in res.get("/Font", DictionaryObject()).get_object().values():
            font = ref.get_object()
            fonts.add(str(font["/BaseFont"]))
            if (
                "/ToUnicode" not in font
                or "/FontDescriptor" not in font
                or "/FontFile2" not in font["/FontDescriptor"]
            ):
                flag("font_embed", number)
        for ref in res.get("/XObject", DictionaryObject()).get_object().values():
            im = ref.get_object()
            if im.get("/Subtype") != "/Image" or im.get("/ColorSpace") != "/DeviceCMYK":
                flag("image_space", number)
            if classic and (
                "/SMask" in im or "/Mask" in im or "/JPXDecode" in str(im.get("/Filter"))
            ):
                flag("legacy_image", number)
            if "/SMask" in im and im["/SMask"].get("/ColorSpace") != "/DeviceGray":
                flag("invalid_mask", number)
            art.add(ref.idnum)
        for ref in res.get("/Shading", DictionaryObject()).get_object().values():
            if ref.get_object().get("/ColorSpace") != "/DeviceCMYK":
                flag("shading_space", number)
        contents = page.get_contents()
        if contents is not None:
            for operands, op in contents.operations:
                if op in (
                    b"rg",
                    b"RG",
                    b"g",
                    b"G",
                    b"cs",
                    b"CS",
                    b"scn",
                    b"SCN",
                    b"sc",
                    b"SC",
                    b"INLINE IMAGE",
                ):
                    flag("unmanaged_paint", number)
                    break
                if op in (b"k", b"K") and operands == [0, 0, 0, 1]:
                    black += 1
    return dict(
        ok=not failures,
        target=target,
        status="candidate" if not failures else "failed",
        independent_validation=False,
        pages=len(pdf.pages),
        failures=failures,
        output_condition=profile_name,
        icc_sha256=profile_id,
        fonts=sorted(fonts),
        images=len(art),
        black_only_paint_operators=black,
        pdf_sha256=digest(path.read_bytes()),
    )
