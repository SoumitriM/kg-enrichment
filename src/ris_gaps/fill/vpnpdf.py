"""Download the publisher's PDF of each paper that still has values to settle.

Runs on this machine, so on the UPB VPN the publisher sees a university IP and licensed PDFs
download without a login. No credentials are used or stored. Off the VPN only open-access PDFs work.

The PDF is kept only if the paper's title is on its first pages. It is saved to
review_pdfs/<id>.pdf and recorded in tiebreak/<id>.json (`local_pdf`, `local_pdf_source`), so the
vor-checker agent reads it from disk and finalize reuses it instead of downloading again.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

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


def pdf_candidates(api: ApiClient, doi: str | None) -> list[str]:
    """PDF URLs for a DOI on the publisher's own site: its PDF link pattern, then Crossref's full-text links."""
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
    elif prefix == "10.1002":
        urls.append(f"https://onlinelibrary.wiley.com/doi/pdfdirect/{doi}")
    work = (api.get_json(f"https://api.crossref.org/works/{doi}") or {}).get("message") or {}
    urls += [l["URL"].replace("http://", "https://", 1) for l in work.get("link") or [] if l.get("content-type") == "application/pdf" and l.get("URL")]
    return list(dict.fromkeys(urls))


def run_fetch_pdfs(out_dir: Path, raw_records: list[dict], ids: list[str], max_downloads: int = 10,
                   pause: float = 5.0, contact: str | None = None) -> int:
    raw_by_id = {str(r.get("_id")): r for r in raw_records}
    tbdir, pdf_dir = out_dir / "tiebreak", out_dir / "review_pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    vpn = on_upb_network()
    print("UPB network / VPN: " + ("yes, licensed PDFs should download" if vpn
                                   else "NO, only open-access PDFs will download"))
    downloads = 0
    with ApiClient(out_dir / "cache" / "api", contact=contact) as api:
        for rid in ids:
            task_file = tbdir / f"{rid}.json"
            if not task_file.exists():
                print(f"{rid}: nothing to settle, skipped")
                continue
            tb = json.loads(task_file.read_text(encoding="utf-8"))
            target = pdf_dir / f"{rid}.pdf"
            if tb.get("local_pdf") and target.exists():
                print(f"{rid}: already downloaded ({tb['local_pdf_source']})")
                continue
            urls = pdf_candidates(api, tb.get("doi"))
            if not urls:
                tb["local_pdf_note"] = "no DOI or no known PDF link for this publisher"
            notes = []
            for url in urls:
                if downloads >= max_downloads:
                    notes.append("download limit for this run reached")
                    break
                if downloads:
                    time.sleep(pause)  # publishers' licences forbid bulk downloading; stay slow
                downloads += 1
                data, note = fetch_pdf(url, tb.get("title") or raw_by_id.get(rid, {}).get("title") or "", doi_link=True)
                notes.append(f"{url}: {note}")
                if data is not None and trusted(note):
                    target.write_bytes(data)
                    tb |= {"local_pdf": str(target), "local_pdf_source": url, "local_pdf_check": note}
                    break
            if notes:
                tb["local_pdf_note"] = "; ".join(notes)
            task_file.write_text(json.dumps(tb, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{rid}: " + (f"saved {target.name} from {tb['local_pdf_source']}" if tb.get("local_pdf")
                                else "no PDF — " + (tb.get("local_pdf_note") or "")))
    return 0
