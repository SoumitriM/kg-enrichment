"""PDF helpers: download a PDF, check it is this paper, read its first pages; is a URL on the publisher's host."""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from .apis import _norm
from .formats import blocked_source

UA = {"User-Agent": "ris-gaps/0.1 (metadata review; PDF download for human review)"}


def _host_ok(url: str | None, hosts: list[str]) -> bool:
    h = (urlparse(url or "").hostname or "").removeprefix("www.")
    return bool(h) and any(h == x or h.endswith("." + x) for x in hosts)


def _pdf_text(data: bytes) -> str | None:
    try:
        import pymupdf  # optional; run with `uv run --with pymupdf ris-fill finalize …`
    except ImportError:
        return None
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        return " ".join(doc[i].get_text() for i in range(min(2, len(doc))))
    except Exception:
        return None


TRUSTED = ("title found", "identity from the DOI link")


def trusted(note: str) -> bool:
    return any(t in note for t in TRUSTED)


def fetch_pdf(url: str | None, title: str, doi_link: bool = False, headers: dict | None = None) -> tuple[bytes | None, str]:
    """Download a PDF and check it is this paper. Returns (bytes or None, note).

    doi_link: the URL was built from the paper's DOI on the publisher's own site. Old scanned PDFs
    have no text layer to find the title in; for those the DOI link is the identity check.
    """
    if not url:
        return None, "no PDF URL"
    if blocked_source(url):
        return None, f"blocked source: {url}"
    try:
        r = httpx.get(url, headers=UA | (headers or {}), timeout=60, follow_redirects=True)
    except httpx.HTTPError as e:
        return None, f"download failed: {type(e).__name__}"
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        return None, f"not a downloadable PDF (HTTP {r.status_code}, {r.headers.get('content-type', '?')})"
    text = _pdf_text(r.content)
    if text is None:
        return r.content, "downloaded; title not checked (pymupdf not available)"
    flat = " ".join(text.split())
    if _norm(title).replace(" ", "")[:60] in _norm(text).replace(" ", ""):  # survives hyphenation and line breaks
        return r.content, "downloaded; title found in the PDF"
    if doi_link and len(flat) < 800:  # only the download stamp on its first 2 pages: a scanned paper
        return r.content, "downloaded; scanned PDF without text, identity from the DOI link"
    return None, "PDF does not look like this paper (title not found on its first pages)"
