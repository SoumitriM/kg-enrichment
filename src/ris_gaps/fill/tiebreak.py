"""Apply the publisher-page / PDF tie-break, download PDFs for human review, write the final ledger."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .agreement import AGREED, AGREED_VOR, BY_VOR, REVIEW_DISAGREE, REVIEW_MISSING, REVIEW_SINGLE, decide
from .apis import _title_ratio
from .formats import blocked_source, evidence_mentions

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


def fetch_pdf(url: str | None, title: str, doi_link: bool = False) -> tuple[bytes | None, str]:
    """Download a PDF and check it is this paper. Returns (bytes or None, note).

    doi_link: the URL was built from the paper's DOI on the publisher's own site. Old scanned PDFs
    have no text layer to find the title in; for those the DOI link is the identity check.
    """
    if not url:
        return None, "no PDF URL"
    if blocked_source(url):
        return None, f"blocked source: {url}"
    try:
        r = httpx.get(url, headers=UA, timeout=60, follow_redirects=True)
    except httpx.HTTPError as e:
        return None, f"download failed: {type(e).__name__}"
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        return None, f"not a downloadable PDF (HTTP {r.status_code}, {r.headers.get('content-type', '?')})"
    text = _pdf_text(r.content)
    if text is None:
        return r.content, "downloaded; title not checked (pymupdf not available)"
    flat = " ".join(text.split())
    if _title_ratio(title, flat[: len(title) + 400]) >= 0.5 or title.lower()[:60] in flat.lower():
        return r.content, "downloaded; title found in the PDF"
    if doi_link and len(flat) < 800:  # only the download stamp on its first 2 pages: a scanned paper
        return r.content, "downloaded; scanned PDF without text, identity from the DOI link"
    return None, "PDF does not look like this paper (title not found on its first pages)"


def run_finalize(out_dir: Path, raw_records: list[dict], ids: list[str], contact: str | None = None) -> int:
    res, tbdir = out_dir / "results", out_dir / "tiebreak"
    pdf_dir = out_dir / "review_pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    raw_by_id = {str(r.get("_id")): r for r in raw_records}
    review_rows, ledger = [], []

    for rid in ids:
        agreed = json.loads((res / f"{rid}.agreement.json").read_text(encoding="utf-8"))
        agreement = agreed["decisions"]
        task_file = tbdir / f"{rid}.json"
        tb = json.loads(task_file.read_text(encoding="utf-8")) if task_file.exists() else {"tasks": [], "allowed_publisher_hosts": []}
        vor_path = res / f"{rid}.vor.json"
        vor = json.loads(vor_path.read_text(encoding="utf-8")) if vor_path.exists() else {}
        title = raw_by_id[rid].get("title") or ""
        hosts = tb.get("allowed_publisher_hosts") or []

        # PDFs are only trusted after download + title check. Cache by URL.
        fetched: dict[str, tuple[bytes | None, str]] = {}
        local = Path(tb["local_pdf"]) if tb.get("local_pdf") else None
        if local and local.exists():  # downloaded by `fetch-pdfs` (title already checked)
            fetched[tb["local_pdf_source"]] = (local.read_bytes(), tb.get("local_pdf_check") or "downloaded; title found in the PDF")

        def pdf_ok(url: str | None) -> bool:
            if not url:
                return False
            if url not in fetched:
                fetched[url] = fetch_pdf(url, title)
            data, note = fetched[url]
            return data is not None and trusted(note)

        pdf_url = vor.get("pdf_url") or tb.get("local_pdf_source")
        pdf_ok(pdf_url)
        pdf_bytes, pdf_note = fetched.get(pdf_url, (None, "no PDF URL found by the agent"))

        rejected = {}
        final = {}
        for key, d in agreement.items():
            cands = list(d.get("support") or [])
            for alt in d.get("alternatives") or []:
                cands += [{"family": f, "source": "alt", "value": alt["value"], "source_url": u, "evidence": None}
                          for f, u in zip(alt["families"] or ["registry"], alt["sources"] or [None])]
            v = (vor.get("values") or {}).get(key)
            if v and d["status"] not in (AGREED, AGREED_VOR):
                st = v.get("source_type")
                ok_src = (st == "publisher" and _host_ok(v.get("source_url"), hosts)) or \
                         (st == "paper_pdf" and pdf_ok(v.get("source_url")))
                # Judgement fields: the evidence describes the page (e.g. "Access provided by …"), it can't quote the value.
                judged = d["field"] in ("peer-reviewed flag", "open-access status", "full-text / landing-page url")
                ok_ev = judged and bool(v.get("evidence")) or evidence_mentions(v.get("value"), v.get("evidence"))
                if ok_src and ok_ev:
                    cands.append({"family": "vor", "source": st, "value": v["value"], "source_url": v["source_url"],
                                  "evidence": v.get("evidence")})
                else:
                    rejected[key] = ("source is neither on the publisher's host nor a downloadable PDF of this paper" if not ok_src
                                     else "quoted evidence does not contain the value")
            nd = decide(d["field"], cands) if cands else d | {"status": REVIEW_MISSING}
            # No 2-family majority: the publisher page / PDF settles it (user rule, 2026-10-27).
            # If it agrees with everything else -> accepted; if other sources say something else ->
            # the publisher/PDF value is used but flagged as a disagreement for human review.
            if nd["status"] in (REVIEW_SINGLE, REVIEW_DISAGREE) and any(c["family"] == "vor" for c in nd.get("support") or []):
                nd["status"] = BY_VOR if not nd.get("alternatives") else REVIEW_DISAGREE
            nd |= {k: d.get(k) for k in ("target", "field", "author_position", "author_name", "level")}
            if key in rejected:
                nd["vor_rejected"] = rejected[key]
            if key in (vor.get("not_found") or {}):
                nd["vor_note"] = vor["not_found"][key]
            final[key] = nd

        needs_review = [k for k, d in final.items() if d["status"] in (REVIEW_DISAGREE, REVIEW_SINGLE, REVIEW_MISSING)]
        pdf_file = None
        if needs_review:
            if pdf_bytes is None:  # fall back to any PDF the agent used as a source
                for url, (data, note) in fetched.items():
                    if data is not None and trusted(note):
                        pdf_bytes, pdf_note = data, note
                        break
            if pdf_bytes:
                pdf_file = pdf_dir / f"{rid}.pdf"
                pdf_file.write_bytes(pdf_bytes)
            else:
                pdf_note += f" — open the publisher page instead: {tb.get('landing_url') or vor.get('landing_url_used')}"
        for k in needs_review:
            d = final[k]
            review_rows.append({
                "ris_id": rid, "field": k, "status": d["status"],
                "best_value": json.dumps(d.get("value"), ensure_ascii=False) if d.get("value") is not None else "",
                "families": ", ".join(d.get("families") or []),
                "other_values": json.dumps([a["value"] for a in d.get("alternatives") or []], ensure_ascii=False),
                "pdf": str(pdf_file.relative_to(out_dir.parent.parent)) if pdf_file else "",
                "pdf_note": pdf_note, "landing_page": tb.get("landing_url") or "",
                "note": d.get("vor_rejected") or d.get("vor_note") or "",
            })
        ledger.append({"ris_id": rid, "landing_url": tb.get("landing_url"), "pdf": str(pdf_file) if pdf_file else None,
                       "pdf_note": pdf_note, "decisions": final, "ris_checks": agreed.get("ris_checks") or {}})
        counts = {}
        for d in final.values():
            counts[d["status"]] = counts.get(d["status"], 0) + 1
        print(f"{rid}: {counts} · PDF: {pdf_note}")

    # Merge with earlier runs: replace only the papers processed now.
    ledger_path, csv_path = out_dir / "final_metadata.json", out_dir / "review_list.csv"
    if ledger_path.exists():
        ledger = [p for p in json.loads(ledger_path.read_text(encoding="utf-8")) if p["ris_id"] not in ids] + ledger
    if csv_path.exists():
        with csv_path.open(newline="", encoding="utf-8") as fh:
            review_rows = [r for r in csv.DictReader(fh) if r.get("ris_id") not in ids] + review_rows
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(review_rows[-1]) if review_rows else ["ris_id"])
        w.writeheader()
        w.writerows(review_rows)
    print(f"\n{len(review_rows)} values need human review → {out_dir}/review_list.csv, PDFs in {pdf_dir}")
    return 0
