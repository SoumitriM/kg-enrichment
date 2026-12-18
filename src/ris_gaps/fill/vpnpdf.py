"""Download the publisher's PDF of each paper that still has values to settle.

Runs on this machine, so on the UPB VPN the publisher sees a university IP and licensed PDFs
download without a login. No credentials are used or stored. Off the VPN only open-access PDFs work.

The PDF is kept only if the paper's title is on its first pages. It is saved to
review_pdfs/<id>.pdf and recorded in tiebreak/<id>.json (`local_pdf`, `local_pdf_source`), so the
vor-checker agent reads it from disk and finalize reuses it instead of downloading again.
"""

from __future__ import annotations

import re

import json
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .apis import _env, semantic_scholar
from .http import ApiClient
from .tiebreak import fetch_pdf, trusted

KG_ASK = "http://upbkg.data.dice-research.org/sparql"


def on_upb_network() -> bool:
    """The UPB knowledge graph only answers inside the UPB network, so it doubles as a VPN check."""
    try:
        r = httpx.get(KG_ASK, params={"query": "ASK {}"}, timeout=10)
        return r.status_code == 200
    except httpx.HTTPError:
        return False


PUBLISHER, OA_COPY = "publisher", "open-access copy"
ELSEVIER_API = "https://api.elsevier.com/content/article/doi"


def hal_pdf(landing: str | None) -> str | None:
    """The PDF of a HAL record from its landing page: https://inria.hal.science/hal-00722060 -> …/hal-00722060/document."""
    m = re.match(r"https?://([a-z0-9-]+\.)?(hal\.science|archives-ouvertes\.fr)/((hal|inria|tel|cel)-\d+)(v\d+)?/?$", landing or "")
    return f"https://{m.group(1) or ''}{m.group(2)}/{m.group(3)}{m.group(5) or ''}/document" if m else None


def pdf_candidates(api: ApiClient, doi: str | None) -> list[tuple[str, str]]:
    """(url, kind) for a DOI: the publisher's PDF link pattern, Crossref's full-text links, then free copies
    OpenAlex knows (arXiv, repositories, author pages; no email needed). Publisher links come first."""
    if not doi:
        return []
    prefix, urls = doi.split("/")[0], []
    if prefix == "10.1007":
        urls.append(f"https://link.springer.com/content/pdf/{doi}.pdf")
    elif prefix == "10.1109":
        handle = api.get_json(f"https://doi.org/api/handles/{doi}") or {}
        for v in handle.get("values") or []:
            value = (v.get("data") or {}).get("value")
            path = urlparse(value).path if v.get("type") == "URL" and isinstance(value, str) else ""
            if "/document/" in path:
                number = path.rstrip("/").rsplit("/", 1)[-1]
                urls.append(f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={number}")
    elif prefix == "10.1145":
        urls.append(f"https://dl.acm.org/doi/pdf/{doi}")
    elif prefix == "10.1080":
        urls.append(f"https://www.tandfonline.com/doi/pdf/{doi}")
    elif prefix == "10.1016":  # Elsevier's article API (ELSEVIER_API_KEY, sent as a header); full text on the UPB network
        urls.append(f"{ELSEVIER_API}/{doi}?httpAccept=application/pdf")
    elif prefix == "10.1002":
        urls.append(f"https://onlinelibrary.wiley.com/doi/pdfdirect/{doi}")
    work = (api.get_json(f"https://api.crossref.org/works/{doi}") or {}).get("message") or {}
    urls += [l["URL"].replace("http://", "https://", 1) for l in work.get("link") or [] if l.get("content-type") == "application/pdf" and l.get("URL")]
    oa = api.get_json(f"https://api.openalex.org/works/doi:{doi}") or {}
    copies = [loc.get("pdf_url") for loc in [oa.get("best_oa_location")] + (oa.get("locations") or [])
              if loc and loc.get("pdf_url")]
    # HAL (open archive, allows scripts): OpenAlex often gives only the record's landing page; its PDF is <record>/document
    copies += [hal_pdf(u) for loc in [oa.get("best_oa_location")] + (oa.get("locations") or []) if loc
               for u in (loc.get("landing_page_url"), loc.get("pdf_url")) if hal_pdf(u)]  # a HAL page given as either
    # last, as it costs OpenAlex credits (100 per PDF): the PDF OpenAlex hosts itself (content.openalex.org, needs OPENALEX_KEY)
    if (oa.get("has_content") or {}).get("pdf") and (hosted := (oa.get("content_urls") or {}).get("pdf")):
        copies.append(hosted)
    out = [(u, PUBLISHER) for u in dict.fromkeys(urls)] + [(u, OA_COPY) for u in dict.fromkeys(copies) if u not in urls]
    if not copies:  # D38: Semantic Scholar's free copy only when OpenAlex knows none
        s2 = (semantic_scholar(api, doi).get("openAccessPdf") or {}).get("url")
        out += [(s2, OA_COPY)] if s2 and s2 not in urls else []
    return out


def ris_link_candidates(api: ApiClient, record: dict, title: str, doi: str | None) -> list[tuple[str, str]]:
    """(url, kind) beyond the DOI's own: the file links in the RIS record (a DOI in a link, such as a Springer
    chapter page, goes through pdf_candidates; a Zenodo record gives its PDF files), and for a paper with no DOI
    the free copy Semantic Scholar has for exactly this title."""
    out: list[tuple[str, str]] = []
    for link in record.get("main_file_link") or []:
        url = (link or {}).get("url") or ""
        if (m := re.search(r"(10\.\d{4,}/[^\s?#]+)", url)) and m.group(1) != doi:
            out += pdf_candidates(api, m.group(1))
        elif m := re.match(r"https?://zenodo\.org/records?/(\d+)", url):
            files = (api.get_json(f"https://zenodo.org/api/records/{m.group(1)}") or {}).get("files") or []
            out += [(f["links"]["self"], OA_COPY) for f in files if str(f.get("key", "")).lower().endswith(".pdf")]
        elif url.startswith("http"):
            out.append((url, OA_COPY))
    if not doi and title:
        norm = lambda t: re.sub(r"\W+", "", t.lower())
        hit = ((api.get_json("https://api.semanticscholar.org/graph/v1/paper/search/match",
                             {"query": title[:300], "fields": "title,openAccessPdf"}) or {}).get("data") or [{}])[0]
        if norm(hit.get("title") or "") == norm(title) and (u := (hit.get("openAccessPdf") or {}).get("url")):
            out.append((u, OA_COPY))
    return out


def run_fetch_pdfs(out_dir: Path, raw_records: list[dict], ids: list[str], max_downloads: int = 10,
                   pause: float = 5.0, contact: str | None = None) -> int:
    """Download each paper's PDF to review_pdfs/<id>.pdf, with review_pdfs/<id>.json saying where it came from.
    Reads the DOI from the database step's work file, so it runs before `prepare`."""
    raw_by_id = {str(r.get("_id")): r for r in raw_records}
    pdf_dir = out_dir / "review_pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    vpn = on_upb_network()
    print("UPB network / VPN: " + ("yes, licensed PDFs should download" if vpn
                                   else "NO, only open-access PDFs will download"))
    downloads = 0
    with ApiClient(out_dir / "cache" / "api", contact=contact) as api:
        for rid in ids:
            target, info_file = pdf_dir / f"{rid}.pdf", pdf_dir / f"{rid}.json"
            if target.exists():
                print(f"{rid}: already downloaded")
                continue
            if info_file.exists() and "limit for this run" not in info_file.read_text(encoding="utf-8"):
                print(f"{rid}: tried before, no PDF (delete {info_file.name} to try again)")  # failed papers would eat every run's budget
                continue
            work = json.loads((out_dir / "work" / f"{rid}.json").read_text(encoding="utf-8"))
            title = work.get("title") or raw_by_id.get(rid, {}).get("title") or ""
            doi = work["match"].get("doi")
            # the RIS record's own links first: a match can carry the book's DOI for a chapter (58587)
            urls = list(dict.fromkeys(ris_link_candidates(api, raw_by_id.get(rid, {}), title, doi) + pdf_candidates(api, doi)))
            info, notes = {}, [] if urls else ["no DOI or no known PDF link for this publisher"]
            for url, kind in urls:
                if downloads >= max_downloads:
                    notes.append("download limit for this run reached: run again")
                    break
                if downloads:
                    time.sleep(pause)  # publishers' licences forbid bulk downloading; stay slow
                downloads += 1
                # a scan without text is only trusted from the publisher's DOI link, never from a copy elsewhere
                if "content.openalex.org" in url:  # OpenAlex's own copy: the key goes only into the request, never into a note
                    key = _env("OPENALEX_KEY")
                    if not key:
                        notes.append(f"{url}: skipped, no OPENALEX_KEY in .env")
                        continue
                    data, note = fetch_pdf(f"{url}?api_key={key}", title)
                    note = note.replace(key, "***")
                elif url.startswith(ELSEVIER_API):  # the key goes only into a request header, never into the URL or a note
                    key = _env("ELSEVIER_API_KEY")
                    if not key:
                        notes.append(f"{url}: skipped, no ELSEVIER_API_KEY in .env")
                        continue
                    data, note = fetch_pdf(url, title, doi_link=True, headers={"X-ELS-APIKey": key})
                    note = note.replace(key, "***")
                else:
                    data, note = fetch_pdf(url, title, doi_link=kind == PUBLISHER)
                notes.append(f"{url}: {note}")
                if data is not None and trusted(note):
                    target.write_bytes(data)
                    info = {"local_pdf_source": url, "local_pdf_check": note, "local_pdf_kind": kind}
                    break
            info_file.write_text(json.dumps(info | {"local_pdf_note": "; ".join(notes)}, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
            print(f"{rid}: " + (f"saved {target.name} ({info['local_pdf_kind']}) from {info['local_pdf_source']}"
                                if info else "no PDF — " + "; ".join(notes)))
    return 0
