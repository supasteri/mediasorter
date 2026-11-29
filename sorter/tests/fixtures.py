"""Synthetic test media: real-enough EPUB / MOBI / PDF / audio files built in code."""
import struct
import wave
import zipfile
from pathlib import Path


def epub(path: Path, title="The Final Empire", author="Brandon Sanderson", series=None, index=None,
         isbn="9780765311788", date="2006-07-17"):
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = [f"<dc:title>{title}</dc:title>"]
    if author:
        meta.append(f'<dc:creator opf:role="aut">{author}</dc:creator>')
    if isbn:
        meta.append(f'<dc:identifier opf:scheme="ISBN">{isbn}</dc:identifier>')
    if date:
        meta.append(f"<dc:date>{date}</dc:date>")
    if series:
        meta.append(f'<meta name="calibre:series" content="{series}"/>')
    if index:
        meta.append(f'<meta name="calibre:series_index" content="{index}"/>')
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">'
           + "".join(meta) + "</metadata></package>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles></container>")
        z.writestr("OEBPS/content.opf", opf)
    return path


def mobi(path: Path, title="Dune", author="Frank Herbert", isbn="9780441013593"):
    """Minimal PalmDB + MOBI header + EXTH (100 author, 503 title, 104 isbn)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    recs = [(100, author), (503, title), (104, isbn)]
    exth_body = b"".join(struct.pack(">II", t, 8 + len(v.encode())) + v.encode() for t, v in recs)
    exth = b"EXTH" + struct.pack(">II", 12 + len(exth_body), len(recs)) + exth_body
    mobi_len = 0xE8
    mobi_hdr = bytearray(mobi_len)
    mobi_hdr[0:4] = b"MOBI"
    struct.pack_into(">I", mobi_hdr, 4, mobi_len)
    struct.pack_into(">I", mobi_hdr, 0x70, 0x40)            # EXTH flag (record0 offset 0x80)
    rec0 = bytearray(16) + mobi_hdr + exth + b"\0" * 64
    palm = bytearray(78)
    palm[0:len(b"test")] = b"test"
    palm[60:68] = b"BOOKMOBI"
    struct.pack_into(">H", palm, 76, 1)
    first = 78 + 8 + 2
    path.write_bytes(bytes(palm) + struct.pack(">II", first, 0) + b"\0\0" + bytes(rec0))
    return path


def pdf(path: Path, pages=3, title=None, author=None):
    from pypdf import PdfWriter
    path.parent.mkdir(parents=True, exist_ok=True)
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    md = {}
    if title:
        md["/Title"] = title
    if author:
        md["/Author"] = author
    if md:
        w.add_metadata(md)
    with open(path, "wb") as f:
        w.write(f)
    return path


def wav(path: Path, seconds=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    w = wave.open(str(path), "w")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(8000)
    w.writeframes(b"\0\0" * 8000 * seconds)
    w.close()
    return path


def m4b(path: Path):
    """Extension is enough for audiobook detection; content need not be valid audio."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" * 1024)
    return path
