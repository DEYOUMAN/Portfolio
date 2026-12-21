import pytest

from adnis_studio import ingest

LONG = " ".join(["This sentence adds enough words for the minimum length check."] * 6)


def test_markdown_text_headings_and_title():
    art = ingest.from_text(f"# My title\n\nIntro paragraph. {LONG}\n\n## First step\n\nDo this. {LONG}")
    assert art["title"] == "My title"
    assert art["headings"] == ["First step"]
    assert len(art["paragraphs"]) == 2


def test_too_short_is_rejected():
    with pytest.raises(ingest.IngestError):
        ingest.from_text("Too short.")


def test_html_extracts_article_and_drops_nav():
    html = f"""<html><head><title>T</title><meta property="og:title" content="OG title"></head>
    <body><nav>Menu Home About</nav><article><h1>OG title</h1><h2>Section</h2><p>{LONG}</p>
    <ul><li>Point one</li></ul></article><footer>Footer</footer></body></html>"""
    art = ingest.from_html(html, "https://example.com/a")
    assert art["title"] == "OG title"
    assert "Menu" not in art["text"] and "Footer" not in art["text"]
    assert art["headings"] == ["Section"]
    assert any(p.startswith("• Point one") for p in art["paragraphs"])
    assert art["source"]["url"] == "https://example.com/a"


def test_docx(tmp_path):
    import docx
    d = docx.Document()
    d.add_heading("Doc title", 0)
    d.add_heading("Part one", 1)
    d.add_paragraph(LONG)
    p = tmp_path / "a.docx"
    d.save(p)
    art = ingest.from_file(p)
    assert art["title"] == "Doc title"
    assert art["headings"] == ["Part one"]
    assert art["source"]["type"] == "docx"


def _minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def test_pdf(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(_minimal_pdf(LONG[:400]))
    art = ingest.from_file(p)
    assert "minimum length" in art["text"]
    assert art["source"]["type"] == "pdf"


def test_url_uses_client():
    import httpx

    def handler(req):
        return httpx.Response(200, text=f"<html><body><article><h1>Hi</h1><p>{LONG}</p></article></body></html>")
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        art = ingest.from_url("https://example.com/post", client=c)
    assert art["title"] == "Hi"


def test_unsupported(tmp_path):
    p = tmp_path / "a.xyz"
    p.write_text("x")
    with pytest.raises(ingest.IngestError):
        ingest.from_file(p)
