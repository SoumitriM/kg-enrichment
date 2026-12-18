"""Read the publisher's page of papers without PDF text by its metadata tags, with code (D67).

Publishers put `citation_*` tags in an article page for Google Scholar (authors in order, each followed by their
institutions and ORCID, DOI, pages, volume, ISSN, ISBN, publisher, venue, date, keywords). This opens each task's
page (`publisher_page_tasks.py`) from this machine, with one ordinary request (on the UPB network a licensed page loads;
a page that refuses is left), and writes <run>/publisher_pages/<id>.json in the page reader's format. A page already
read (page_status "read") is kept.

  uv run python scripts/publisher_page_meta.py --run output/runs/v2-15papers [--ids 46382 ...]
"""
import argparse
import html
import json
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src")]
from ris_gaps.fill.apis import _norm, display_surname  # noqa: E402
from ris_gaps.fill.tiebreak import UA  # noqa: E402

AFF, VENUE = "affiliation at time of publication", "venue (journal / proceedings / book title)"
SIMPLE = {"title": "citation_title", "doi": "citation_doi", "volume": "citation_volume", "issue": "citation_issue",
          "first page (or article number)": "citation_firstpage", "last page (or article number)": "citation_lastpage",
          "publisher": "citation_publisher"}
LISTS = {"issn": "citation_issn", "isbn": "citation_isbn", "editors": "citation_editor"}
VENUES = ("citation_journal_title", "citation_conference_title", "citation_inbook_title", "citation_book_title")


def meta_tags(page: str) -> list[tuple[str, str]]:
    """(name, content) of every <meta name="citation_…"> in page order."""
    out = []
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        name = re.search(r'\bname\s*=\s*["\']([^"\']+)', tag, re.I)
        content = re.search(r'\bcontent\s*=\s*"([^"]*)"', tag, re.I) or re.search(r"\bcontent\s*=\s*'([^']*)'", tag, re.I)
        if name and content and name.group(1).lower().startswith("citation_"):
            out.append((name.group(1).lower(), html.unescape(content.group(1)).strip()))
    return out


def page_authors(tags: list[tuple[str, str]]) -> list[dict]:
    """Authors in order, each with the institutions and ORCID listed after them."""
    authors = []
    for name, value in tags:
        if name == "citation_author":
            authors.append({"name": value, "affs": [], "orcid": None})
        elif authors and name == "citation_author_institution" and value:
            authors[-1]["affs"].append(value)
        elif authors and name == "citation_author_orcid" and value:
            authors[-1]["orcid"] = re.sub(r"^https?://orcid\.org/", "", value)
    return authors


def first_last(name: str) -> str:
    return " ".join(reversed([x.strip() for x in name.split(",", 1)])) if "," in name else name


def read(task: dict, tags: list[tuple[str, str]]) -> dict:
    one = lambda n: next((v for k, v in tags if k == n and v), None)
    many = lambda n: [v for k, v in tags if k == n and v]
    authors = page_authors(tags)
    values = {}
    for key in task["keys"]:
        m = re.match(r"author(\d+):(.+)$", key)
        if m:
            pos, field = int(m.group(1)), m.group(2)
            ris = next((a for a in task["authors"] if a["position"] == pos), None)
            surname = _norm(display_surname(ris["name"])) if ris else ""
            hits = [a for a in authors if surname and _norm(display_surname(first_last(a["name"]))) == surname]
            a = hits[0] if len(hits) == 1 else (authors[pos - 1] if len(authors) == len(task["authors"]) and pos <= len(authors) else None)
            if not a:
                continue
            v = {"name": first_last(a["name"]), AFF: a["affs"] or None, "orcid": a["orcid"]}.get(field)
            if v:
                values[key] = {"value": v, "quote": f'citation_author "{a["name"]}"'}
            continue
        if key in SIMPLE and (v := one(SIMPLE[key])):
            values[key] = {"value": v, "quote": f"{SIMPLE[key]}: {v[:150]}"}
        elif key in LISTS and (v := many(LISTS[key])):
            values[key] = {"value": list(dict.fromkeys(v)), "quote": f"{LISTS[key]}: {'; '.join(v)[:150]}"}
        elif key == VENUE and (v := next((one(n) for n in VENUES if one(n)), None)):
            values[key] = {"value": v, "quote": f"venue tag: {v[:150]}"}
        elif key == "year" and (v := one("citation_publication_date") or one("citation_date") or one("citation_online_date")):
            if y := re.search(r"(19|20)\d\d", v):
                values[key] = {"value": y.group(0), "quote": f"citation date: {v}"}
        elif key == "keywords" and (v := many("citation_keywords")):
            kws = [k.strip() for x in v for k in re.split(r"[;,]", x) if k.strip()] if len(v) == 1 else v
            values[key] = {"value": kws, "quote": f"citation_keywords: {'; '.join(v)[:150]}"}
        elif key == "authors" and authors:
            values[key] = {"value": [display_surname(first_last(a["name"])) for a in authors],
                           "quote": "citation_author tags in order"}
    return values


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--ids", nargs="+")
    a = ap.parse_args()
    out = a.run / "publisher_pages"
    with httpx.Client(headers=UA, timeout=40, follow_redirects=True) as http:
        for f in sorted((out / "tasks").glob("*.json")):
            task = json.loads(f.read_text(encoding="utf-8"))
            rid, target = task["ris_id"], out / f"{task['ris_id']}.json"
            if a.ids and rid not in a.ids:
                continue
            if target.exists() and json.loads(target.read_text(encoding="utf-8")).get("page_status") == "read":
                print(f"{rid}: read before, kept")
                continue
            res = {"ris_id": rid, "url_read": None, "page_status": "blocked", "reader": "code: citation_ meta tags",
                   "values": {}, "not_shown": []}
            for url in task["pages_to_open"]:
                try:
                    r = http.get(url)
                except httpx.HTTPError as e:
                    res["note"] = f"{url}: {type(e).__name__}"
                    continue
                time.sleep(2)  # one paper at a time, slowly
                tags = meta_tags(r.text) if r.status_code == 200 else []
                if not tags:
                    res["note"] = f"{url}: HTTP {r.status_code}, {len(tags)} citation tags"
                    continue
                title = next((v for k, v in tags if k == "citation_title"), "")
                same = _norm(title).replace(" ", "")[:50] == _norm(task["title"] or "").replace(" ", "")[:50]
                res["url_read"] = str(r.url)
                res["page_status"] = "read" if same else "not this paper"
                res["values"] = read(task, tags) if same else {}
                break
            res["not_shown"] = [k for k in task["keys"] if k not in res["values"]]
            target.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{rid}: {res['page_status']}, {len(res['values'])} of {len(task['keys'])} keys"
                  + (f" ({res.get('note')})" if res["page_status"] != "read" and res.get("note") else ""))


if __name__ == "__main__":
    main()
