"""Task files for reading the publisher's page of papers without PDF text (D67).

For each paper of a run without PDF text, the cells that no publisher record, two agreeing sources or ORCID record
settle (nopdf_stats.answer) go to a page reader: a small model that copies what the publisher's page prints, without
seeing any source's value. Writes <run>/publisher_pages/tasks/<id>.json: the page to open (doi.org link, else RIS's or
OpenAlex's landing page), the title and author names to recognise the paper, and the keys to read.

  uv run python scripts/publisher_page_tasks.py --run output/runs/v2-15papers --raw output/ris/raw_records.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import nopdf_stats as ns  # noqa: E402

SETTLED = ("publisher", "two sources agree", "ORCID record name")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--raw", type=Path, required=True)
    a = ap.parse_args()
    from ris_gaps.fill.http import ApiClient
    from ris_gaps.fill.v2 import Matcher
    ns.MATCHER = Matcher(ApiClient(a.run / "cache" / "api"))
    with_text = {p.stem for p in (a.run / "blind_read").glob("*.json") if re.fullmatch(r"\d+", p.stem)}
    raw = {str(r["_id"]): r for r in json.loads(a.raw.read_text(encoding="utf-8"))}
    oc_file = a.run / "orcid_check.json"
    orcid_ok = json.loads(oc_file.read_text(encoding="utf-8")) if oc_file.exists() else {}
    out = a.run / "publisher_pages" / "tasks"
    out.mkdir(parents=True, exist_ok=True)
    n_papers = n_keys = 0
    for p in json.loads((a.run / "final_metadata.json").read_text(encoding="utf-8")):
        rid = p["ris_id"]
        if rid in with_text:
            continue
        keys = []
        for part in ("decisions", "ris_checks"):
            for key, d in p[part].items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                if field in ns.SKIP:
                    continue
                _, rule = ns.answer(field, ns.sources(part, d))
                pos = int(key[6:key.index(":")]) if re.match(r"author\d+:", key) else None
                oc = orcid_ok.get(f"{rid}|{pos}")
                if field == "orcid" and oc and oc["verdict"] != "unknown":
                    rule = "ORCID record name"
                if rule not in SETTLED:
                    keys.append(key)
        if not keys:
            continue
        work = json.loads((a.run / "work" / f"{rid}.json").read_text(encoding="utf-8"))
        r = raw.get(rid, {})
        doi = work["match"].get("doi")
        links = [f"https://doi.org/{doi}"] if doi else []
        links += [l["url"] for l in r.get("main_file_link") or [] if str(l.get("url", "")).startswith("http")]
        authors = [{"position": i, "name": x.get("full_name") or f'{x.get("last_name")}, {x.get("first_name")}'}
                   for i, x in enumerate(r.get("author") or [], 1)]
        task = {"ris_id": rid, "title": r.get("title"), "year": r.get("year"), "authors": authors,
                "pages_to_open": links, "keys": sorted(keys)}
        (out / f"{rid}.json").write_text(json.dumps(task, ensure_ascii=False, indent=1), encoding="utf-8")
        n_papers, n_keys = n_papers + 1, n_keys + len(keys)
    print(f"{n_papers} papers, {n_keys} keys -> {out}")


if __name__ == "__main__":
    main()
