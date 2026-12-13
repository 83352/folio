"""Bounded local parsers. Every truncation or unsupported format raises for review."""

import os
import re
import resource
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image

MAX_TEXT = 48000


def bounded(text):
    text = text.strip()
    if not text or len(text) > MAX_TEXT:
        raise ValueError("Empty or oversized extracted text")
    return text


def run(args):
    def limits():
        resource.setrlimit(resource.RLIMIT_AS, (1400 * 1024**2, 1400 * 1024**2))
        resource.setrlimit(resource.RLIMIT_FSIZE, (24 * 1024**2, 24 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (80, 80))

    with tempfile.TemporaryFile() as output:
        subprocess.run(
            args,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.DEVNULL,
            timeout=90,
            preexec_fn=limits,
        )
        output.seek(0)
        result = output.read(512_001)
        if len(result) > 512_000:
            raise ValueError("Parser output exceeds limit")
        return result.decode("utf-8", "replace")


def ocr(path):
    return run(
        ["tesseract", str(path), "stdout", "-l", os.getenv("OCR_LANG", "eng")]
    )


def extract(data, mime):
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "input"
        path.write_bytes(data)
        if data.startswith(b"%PDF-"):
            info = run(["pdfinfo", str(path)])
            pages = int(re.search(r"^Pages:\s+(\d+)", info, re.M)[1])
            if pages > 40:
                raise ValueError("PDF page limit")
            text = []
            for page in range(1, pages + 1):
                p = str(page)
                s = run(["pdftotext", "-f", p, "-l", p, str(path), "-"])
                if len(s.strip()) < 12:
                    run(
                        [
                            "pdftoppm",
                            "-f",
                            p,
                            "-l",
                            p,
                            "-scale-to",
                            "1800",
                            "-singlefile",
                            "-png",
                            str(path),
                            str(path),
                        ]
                    )
                    s = ocr(path.with_suffix(".png"))
                text.append(bounded(s))
            return bounded("\n".join(text))
        if data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
            tool = {
                "application/msword": "antiword",
                "application/vnd.ms-excel": "xls2csv",
                "application/vnd.ms-powerpoint": "catppt",
            }.get(mime)
            if not tool:
                raise ValueError("Unknown binary Office type")
            return bounded(run([tool, str(path)]))
        if zipfile.is_zipfile(path):
            return office(path)
        if mime.startswith("image/"):
            with Image.open(path) as img:
                if (
                    img.format not in ("PNG", "JPEG", "WEBP")
                    or img.width * img.height > 20000000
                ):
                    raise ValueError("Unsupported image")
                img.verify()
            return bounded(ocr(path))
        raise ValueError("Unsupported media for local extraction")


def office(path):
    with zipfile.ZipFile(path) as z:
        members = z.infolist()
        if len(members) > 4000 or sum(f.file_size for f in members) > 48 * 1024**2:
            raise ValueError("Office document exceeds expansion limit")

        def xml(name):
            raw = z.read(name)
            if (
                b"\x00" in raw
                or b"<!DOCTYPE" in raw.upper()
                or b"<!ENTITY" in raw.upper()
            ):
                raise ValueError("Unsafe XML")
            return ET.fromstring(raw)

        def texts(node):
            return " ".join(t.text for t in node.findall(".//{*}t") if t.text)

        names = z.namelist()
        if "word/document.xml" in names:
            return bounded(texts(xml("word/document.xml")))
        slides = sorted(
            n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)
        )
        if slides:
            return bounded("\n".join(texts(xml(n)) for n in slides))
        if "xl/workbook.xml" in names:
            shared = (
                [texts(e) for e in xml("xl/sharedStrings.xml")]
                if "xl/sharedStrings.xml" in names
                else []
            )
            lines = []
            for name in sorted(
                n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)
            ):
                lines.append(name)
                for row in xml(name).findall(".//{*}row"):
                    cells = []
                    for cell in row.findall("{*}c"):
                        val = cell.findtext("{*}v", "")
                        if cell.get("t") == "s":
                            val = shared[int(val)]
                        cells.append(cell.get("r", "") + " " + (val or texts(cell)))
                    lines.append(" | ".join(cells))
            return bounded("\n".join(lines))
        raise ValueError("Unsupported ZIP content")
