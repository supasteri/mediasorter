from app.plugins.books import extract, isbn
from app.plugins.books.lookup import score
from app.plugins.books.model import BookMeta, book_dir, fmt_volume, norm

from . import fixtures as fx


def test_isbn():
    assert isbn.normalise("0-7653-1178-X") == "9780765311788"
    assert isbn.normalise("978-0-7653-1178-8") == "9780765311788"
    assert isbn.normalise("978-0-7653-1178-9") is None
    assert isbn.find("Copyright 2006. ISBN-13: 978-0-441-01359-3 and junk 1234567890") == ["9780441013593"]


def test_epub_metadata(tmp_path):
    m = extract.epub(fx.epub(tmp_path / "x.epub", series="Mistborn", index="1.0"))
    assert (m.title, m.author, m.series, m.volume, m.year, m.isbn) == (
        "The Final Empire", "Brandon Sanderson", "Mistborn", "1.0", "2006", "9780765311788")
    assert m.confidence >= 0.7


def test_mobi_metadata(tmp_path):
    m = extract.mobi(fx.mobi(tmp_path / "d.mobi"))
    assert (m.title, m.author, m.isbn) == ("Dune", "Frank Herbert", "9780441013593")


def test_pdf_metadata(tmp_path):
    m, facts = extract.pdf(fx.pdf(tmp_path / "a.pdf", pages=5, title="Microsoft Word - report.docx", author="X"))
    assert facts["pages"] == 5 and m.title is None          # junk producer title discarded


def test_name_patterns():
    m = extract.from_name("Brandon Sanderson - Mistborn 02 - The Well of Ascension (2007) [Unabridged]")
    assert (m.author, m.series, m.volume, m.title, m.year) == (
        "Brandon Sanderson", "Mistborn", "02", "The Well of Ascension", "2007")
    m = extract.from_name("Frank Herbert - Dune")
    assert (m.author, m.title, m.series) == ("Frank Herbert", "Dune", None)
    m = extract.from_name("03 - The Hero of Ages", parents=["Brandon Sanderson", "Mistborn"])
    assert (m.author, m.series, m.volume, m.title) == ("Brandon Sanderson", "Mistborn", "03", "The Hero of Ages")


def test_layout():
    assert book_dir(BookMeta(title="The Final Empire", authors=["Sanderson, Brandon"], series="Mistborn",
                             volume="1", year="2006")) == ["Brandon Sanderson", "Mistborn", "Vol 01 - The Final Empire (2006)"]
    assert book_dir(BookMeta(title="Dune", authors=["Frank Herbert"])) == ["Frank Herbert", "Dune"]
    assert fmt_volume("2.5") == "02.5"


def test_match_scoring():
    want = BookMeta(title="the final empire", authors=["B. Sanderson"])
    good = BookMeta(title="The Final Empire: Mistborn Book One", authors=["Brandon Sanderson"])
    bad = BookMeta(title="Final Fantasy Guide", authors=["Someone Else"])
    assert score(want, good) > 0.85 > score(want, bad)
    assert norm("The Hobbit, or There and Back Again") == "hobbit or there and back again"
