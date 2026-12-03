"""ris-kg-audit: read a person's oldest papers from the UPB knowledge graph (SPARQL; needs the UPB network / VPN).

  extract   KG values of each paper (title, ids, venue, people, affiliations …) -> output/kg/papers/<id>.json

The Excel (scripts/build_excel.py) compares these KG values with the checked values from ris-fill.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..fill.apis import _norm
from .kg import KG

KG_BASE = "http://upbkg.data.dice-research.org"


def _dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def cmd_extract(args, out: Path, kg_dir: Path) -> int:
    kg = KG()
    if args.ids:  # given RIS ids: …/id/publication/ris/<id>, else the node carrying the paper's DOI
        dois = {str(r.get("_id")): r.get("doi") for f in args.raw for r in json.loads(Path(f).read_text(encoding="utf-8"))}
        for i in (x.strip() for x in args.ids.split(",")):
            rec, how = kg.paper(f"{KG_BASE}/id/publication/ris/{i}"), "by RIS id"
            if not rec["title"] and dois.get(i):
                nodes = kg.find_by_doi(dois[i])
                rec, how = (kg.paper(nodes[0]), f"by DOI, node {nodes[0]}") if nodes else (rec, "")
            if rec["title"]:
                _dump(kg_dir / f"{i}.json", rec)
            print(f"{i}: " + (f"saved ({how})" if rec["title"] else "not in the KG (neither RIS id nor DOI)"))
        return 0
    person = f"{KG_BASE}/orcid/{args.orcid}"
    n, which = (args.newest, "newest") if args.newest else (args.oldest, "oldest")
    rows = kg.oldest_works(person, n, newest=bool(args.newest))
    chosen, duplicates, seen = [], [], {}
    # prefer RIS-numbered nodes over bib/ nodes when the same title appears twice
    rows.sort(key=lambda r: ((-int(r["year"][:4]) if args.newest else int(r["year"][:4])), "/bib/" in r["w"], r["w"]))
    for r in rows:
        key = _norm(r.get("title"))
        if key in seen:
            duplicates.append({"iri": r["w"], "duplicate_of": seen[key], "title": r.get("title")})
            continue
        if len(chosen) < n:
            seen[key] = r["w"]
            chosen.append({"id": r["w"].rsplit("/ris/", 1)[-1].replace("/", "_"), "iri": r["w"], "year": r["year"],
                           "title": r.get("title")})
    for c in chosen:
        _dump(kg_dir / f"{c['id']}.json", kg.paper(c["iri"]))
    for d in duplicates:
        d["kg"] = kg.paper(d["iri"])
    _dump(out / ("selection.json" if which == "oldest" else "selection_newest.json"),
          {"person": person, "rule": f"{n} {which} by schema:datePublished, "
                                   "duplicates by normalized title removed", "papers": chosen, "duplicates": duplicates})
    print(f"{len(chosen)} papers, {len(duplicates)} duplicate nodes: " + ", ".join(c["id"] for c in chosen))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ris-kg-audit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default="output/kg")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="pick papers from the KG and save their metadata")
    e.add_argument("--orcid", default="0000-0002-9788-8282", help="person ORCID (default: Heike Trautmann)")
    e.add_argument("--oldest", type=int, default=10)
    e.add_argument("--newest", type=int, help="the person's N newest papers instead (written to selection_newest.json)")
    e.add_argument("--ids", help="comma-separated RIS ids instead of the person's oldest papers")
    e.add_argument("--raw", action="append", default=None,
                   help="RIS records JSON with the papers' DOIs (repeatable; default output/ris/raw_records.json)")
    args = ap.parse_args(argv)
    args.raw = args.raw or ["output/ris/raw_records.json"]
    out = Path(args.out_dir)
    (out / "papers").mkdir(parents=True, exist_ok=True)
    return cmd_extract(args, out, out / "papers")


if __name__ == "__main__":
    raise SystemExit(main())
