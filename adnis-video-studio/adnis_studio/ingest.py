"""Article ingestion: pasted text, URL, PDF, DOCX, Markdown/TXT.

Returns a normalized article: {"title", "text", "paragraphs", "headings", "source"}.
"""
from __future__ import annotations

import re
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

USER_AGENT = "ADNIS-Video-Studio/0.1 (article ingestion)"


class IngestError(ValueError):
    pass


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _paragraphs(text: str) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    # Re-join hard-wrapped lines inside a paragraph (common in PDFs)
    return [re.sub(r"\s*\n\s*", " ", p) for p in paras]


def _build(title: str, blocks: list[tuple[str, str]], source: dict) -> dict:
    """blocks: list of (kind, text) with kind in {"h", "p"}."""
    blocks = [(k, _clean(t)) for k, t in blocks if t and _clean(t)]
    headings = [t for k, t in blocks if k == "h"]
    paragraphs = [t for k, t in blocks if k == "p"]
    if not title:
        title = headings[0] if headings else (paragraphs[0][:80] if paragraphs else "Untitled")
    text = "\n\n".join(t for _, t in blocks)
    if len(text.split()) < 40:
        raise IngestError("Article is too short (fewer than 40 words) to make a video")
    return {"title": title.strip(), "text": text, "paragraphs": paragraphs,
            "headings": headings, "blocks": [{"kind": k, "text": t} for k, t in blocks],
            "source": source}


def from_text(text: str, title: str = "", source_label: str = "pasted text") -> dict:
    text = _clean(text)
    blocks: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        lines = para.split("\n")
        # Markdown headings or short single-line title-like paragraphs
        if lines[0].startswith("#"):
            blocks.append(("h", lines[0].lstrip("#").strip()))
            rest = "\n".join(lines[1:]).strip()
            if rest:
                blocks.append(("p", re.sub(r"\s*\n\s*", " ", rest)))
        elif len(lines) == 1 and len(para) < 90 and not para.endswith((".", "!", "?", ":")):
            blocks.append(("h", para))
        else:
            blocks.append(("p", re.sub(r"\s*\n\s*", " ", para)))
    if not title and blocks and blocks[0][0] == "h":
        title = blocks.pop(0)[1]
    return _build(title, blocks, {"type": "text", "label": source_label})


def from_html(html: str, url: str = "") -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "iframe"]):
        tag.decompose()
    title = ""
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        title = og["content"]
    elif soup.find("h1"):
        title = soup.find("h1").get_text(" ", strip=True)
    elif soup.title:
        title = soup.title.get_text(" ", strip=True)
    root = soup.find("article") or soup.find("main") or soup.body or soup
    blocks: list[tuple[str, str]] = []
    for el in root.find_all(["h1", "h2", "h3", "p", "li"]):
        txt = el.get_text(" ", strip=True)
        if not txt:
            continue
        if el.name in ("h1", "h2", "h3"):
            if el.name == "h1" and txt == title:
                continue
            blocks.append(("h", txt))
        elif el.name == "li":
            blocks.append(("p", "• " + txt))
        else:
            blocks.append(("p", txt))
    return _build(title, blocks, {"type": "url", "url": url})


def from_url(url: str, client: httpx.Client | None = None) -> dict:
    if not re.match(r"^https?://", url):
        raise IngestError("URL must start with http:// or https://")
    c = client or httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    try:
        resp = c.get(url)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise IngestError(f"Could not fetch {url}: {exc}") from exc
    finally:
        if client is None:
            c.close()
    return from_html(resp.text, url)


def from_pdf(path: Path) -> dict:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
    title = (reader.metadata.title if reader.metadata and reader.metadata.title else "") or ""
    art = from_text(text, title=title, source_label=path.name)
    art["source"] = {"type": "pdf", "file": path.name}
    return art


def from_docx(path: Path) -> dict:
    import docx

    d = docx.Document(str(path))
    blocks: list[tuple[str, str]] = []
    title = (d.core_properties.title or "").strip()
    for p in d.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        style = (p.style.name or "").lower() if p.style is not None else ""
        if style == "title" and not title:
            title = txt
        elif style.startswith("heading") or style == "title":
            blocks.append(("h", txt))
        elif "list" in style:
            blocks.append(("p", "• " + txt))
        else:
            blocks.append(("p", txt))
    return _build(title, blocks, {"type": "docx", "file": path.name})


def from_file(path: str | Path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise IngestError(f"File not found: {path}")
    ext = path.suffix.lower()
    if ext == ".pdf":
        return from_pdf(path)
    if ext == ".docx":
        return from_docx(path)
    if ext in (".html", ".htm"):
        return from_html(path.read_text(encoding="utf-8", errors="replace"))
    if ext in (".txt", ".md", ".markdown", ""):
        art = from_text(path.read_text(encoding="utf-8", errors="replace"), source_label=path.name)
        art["source"] = {"type": ext.lstrip(".") or "text", "file": path.name}
        return art
    raise IngestError(f"Unsupported file type '{ext}'. Use PDF, DOCX, HTML, TXT or MD.")
