import subprocess
from io import BytesIO
from zipfile import ZipFile

from coreidml import Document


def parts(data):
    z = ZipFile(BytesIO(data))
    return {k: z.read(k) for k in z.namelist()}


for n in [1, 100]:
    s = {
        "page": {"size": "A4"},
        "pages": [
            {
                "items": [
                    {
                        "type": "text",
                        "name": "slug",
                        "x": 36,
                        "y": 36,
                        "width": 190,
                        "height": 26,
                        "text": "A {{subject}}",
                    },
                    {
                        "type": "text",
                        "name": "other",
                        "x": 36,
                        "y": 300,
                        "width": 190,
                        "height": 26,
                        "text": "Unchanged.",
                    },
                ]
            }
        ],
    }
    with Document.create(s) as d:
        before = parts(d.save())
        print(d.fill({"text": {"subject": "test " * n + "ENDMARK"}}))
        after = parts(d.save())
        print(n, len(after), [k for k in after if after[k] != before.get(k)], d.validate())
        pdf, r = d.export_pdf_bytes()
        print(str(r)[:1200])
        txt = subprocess.check_output(["pdftotext", "-", "-"], input=pdf)
        print(txt[:200], b"ENDMARK" in txt)
