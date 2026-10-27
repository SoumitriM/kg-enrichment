"""ris-kg-audit: compare UPB KG paper metadata with the version of record.

Steps: extract -> apis -> tasks -> [metadata-researcher agent] -> claims -> [metadata-verifier agent] -> report
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ..fill.apis import _norm
from ..fill.http import ApiClient
from ..ris_client import RisClient
from .compare import (BOTH_ABSENT, KG_MISSING, MATCH, MINOR, MISMATCH, TRUTH_MISSING, best_truth,
                      compare_paper)
from .kg import KG
from .truth import _surname, find_records, truth_values

KG_BASE = "http://upbkg.data.dice-research.org"
WEB_ALWAYS = ["authors", "abstract", "keywords"]  # only the paper/publisher page can settle these
WEB_FIELDS = ["title", "year", "doi", "venue", "volume", "issue", "page_start", "page_end", "issn", "isbn",
              "publisher", "publisher_place", "editors", "language", "publication_type"]


def _paths(out: Path) -> dict[str, Path]:
    p = {k: out / k for k in ("kg", "ris", "truth_api", "tasks", "truth_web", "claims", "verdicts")}
    for d in p.values():
        d.mkdir(parents=True, exist_ok=True)
    return p


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _ids(out: Path) -> list[str]:
    return [p["id"] for p in json.loads((out / "selection.json").read_text())["papers"]]


# ------------------------------------------------------------------ steps

def cmd_extract(args, out: Path, p: dict) -> int:
    person = f"{KG_BASE}/orcid/{args.orcid}"
    kg = KG()
    rows = kg.oldest_works(person, args.oldest)
    chosen, duplicates, seen = [], [], {}
    # prefer RIS-numbered nodes over bib/ nodes when the same title appears twice
    rows.sort(key=lambda r: (r["year"], "/bib/" in r["w"], r["w"]))
    for r in rows:
        key = _norm(r.get("title"))
        if key in seen:
            duplicates.append({"iri": r["w"], "duplicate_of": seen[key], "title": r.get("title")})
            continue
        if len(chosen) < args.oldest:
            seen[key] = r["w"]
            chosen.append({"id": r["w"].rsplit("/ris/", 1)[-1].replace("/", "_"), "iri": r["w"], "year": r["year"],
                           "title": r.get("title")})
    for c in chosen:
        _dump(p["kg"] / f"{c['id']}.json", kg.paper(c["iri"]))
    for d in duplicates:
        d["kg"] = kg.paper(d["iri"])
    _dump(out / "selection.json", {"person": person, "rule": f"{args.oldest} oldest by schema:datePublished, "
                                   "duplicates by normalized title removed", "papers": chosen, "duplicates": duplicates})
    print(f"{len(chosen)} papers, {len(duplicates)} duplicate nodes: " + ", ".join(c["id"] for c in chosen))
    return 0


def cmd_apis(args, out: Path, p: dict) -> int:
    ids = _ids(out)
    numeric = [i for i in ids if i.isdigit()]
    with RisClient(contact=args.contact) as ris:
        for r in ris.export(cql=" OR ".join(f"id={i}" for i in numeric), sort=None, limit=len(numeric)):
            _dump(p["ris"] / f"{r['_id']}.json", r)
    with ApiClient(out / "cache" / "api", contact=args.contact) as api:
        for i in ids:
            rec = find_records(api, _load(p["kg"] / f"{i}.json"))
            _dump(p["truth_api"] / f"{i}.json", {"ris_id": i, "lookups": rec["lookups"], "identity": rec["identity"],
                                                  "crossref_found": bool(rec["crossref"]),
                                                  "openalex_found": bool(rec["openalex"]),
                                                  "values": truth_values(rec)})
            print(f"{i}: crossref={'yes' if rec['crossref'] else 'no'} openalex={'yes' if rec['openalex'] else 'no'}")
    return 0


def _truth(p: dict, i: str, with_web: bool = True) -> dict:
    truth = {k: list(v) for k, v in _load(p["truth_api"] / f"{i}.json")["values"].items()}
    web = _load(p["truth_web"] / f"{i}.json") if with_web else None
    for field, w in ((web or {}).get("values") or {}).items():
        value = w["value"]
        if field in ("authors", "editors") and isinstance(value, list):
            value = [{"name": x["name"] if isinstance(x, dict) else x,
                      "surname": _surname(x["name"] if isinstance(x, dict) else x),
                      "orcid": (x.get("orcid") if isinstance(x, dict) else None) or None,
                      "affiliations": (x.get("affiliations") if isinstance(x, dict) else None) or []} for x in value]
        truth.setdefault(field, []).insert(0, {"value": value, "source": "web", "source_type": w.get("source_type", "other"),
                                               "source_url": w.get("source_url"), "evidence": w.get("evidence")})
    return truth


def cmd_tasks(args, out: Path, p: dict) -> int:
    for i in _ids(out):
        kg = _load(p["kg"] / f"{i}.json")
        truth = _truth(p, i, with_web=False)
        res = compare_paper(kg, truth, _load(p["ris"] / f"{i}.json"))
        need = list(WEB_ALWAYS)
        for f in WEB_FIELDS:
            bt = best_truth(truth, f)
            row = next((r for r in res["fields"] if r["field"] == f or r["field"] == f + "s"), None)
            weak = bt is None or bt["source_type"] == "openalex_fallback"
            if (row and row["status"] in (MISMATCH, TRUTH_MISSING) and weak) or (weak and row and row["status"] == KG_MISSING):
                need.append(f)
            elif f == "issn" and row and row["status"] == TRUTH_MISSING:
                need.append(f)
            elif f == "editors" and kg["editors"] and best_truth(truth, "editors") is None:
                need.append(f)
            elif f == "publisher" and row and row["status"] == MISMATCH:
                need.append(f)
        kg_view = {k: kg[k] for k in ("title", "year", "volume", "issue", "page_start", "page_end", "language")}
        kg_view |= {"doi": kg["identifiers"].get("doi", []), "venue": [n for v in kg["venue"] for n in v["names"]],
                    "authors": [a["names"][0] for a in kg["authors"]], "editors": [e["names"][0] for e in kg["editors"]]}
        _dump(p["tasks"] / f"{i}.json", {
            "ris_id": i, "kg_record_summary": kg_view,
            "known_doi": (best_truth(truth, "doi") or {}).get("value"),
            "landing_hint": f"https://doi.org/{best_truth(truth, 'doi')['value']}" if best_truth(truth, "doi") else None,
            "fields_needed": sorted(set(need), key=need.index)})
        print(f"{i}: {', '.join(sorted(set(need), key=need.index))}")
    return 0


def cmd_claims(args, out: Path, p: dict) -> int:
    for i in _ids(out):
        res = compare_paper(_load(p["kg"] / f"{i}.json"), _truth(p, i), _load(p["ris"] / f"{i}.json"))
        claims = []
        for r in res["fields"]:
            if r["status"] == MISMATCH:
                claims.append({"id": f"m{len(claims) + 1}", "field": r["field"], "kg_value": r["kg_value"],
                               "claimed_true_value": r["true_value"], "source_url": r["source_url"],
                               "evidence": r["evidence"], "note": r.get("note")})
            elif r["status"] == TRUTH_MISSING and r["field"] == "issn" and r["kg_value"]:
                # No ISSN on record for the venue: ask whether the KG's ISSN belongs to it at all.
                claims.append({"id": f"m{len(claims) + 1}", "field": "issn", "kg_value": r["kg_value"],
                               "claimed_true_value": None, "source_url": None, "evidence": None,
                               "note": "No source lists an ISSN for this venue. Check whether the KG ISSN "
                                       "belongs to this venue or to something else."})
        kg = _load(p["kg"] / f"{i}.json")
        _dump(p["claims"] / f"{i}.json", {"ris_id": i, "paper": {"title": kg["title"][0] if kg["title"] else None,
                                                                   "year": kg["year"][0] if kg["year"] else None},
                                           "claims": claims})
        print(f"{i}: {len(claims)} mismatch claims")
    return 0


def cmd_report(args, out: Path, p: dict) -> int:
    rows, papers, kg_issues = [], [], []
    stats = Counter()
    per_field: dict[str, Counter] = {}
    by_source = Counter()
    for i in _ids(out):
        kg = _load(p["kg"] / f"{i}.json")
        res = compare_paper(kg, _truth(p, i), _load(p["ris"] / f"{i}.json"))
        claims = {c["field"]: c for c in (_load(p["claims"] / f"{i}.json") or {}).get("claims", [])}
        verdicts = {v["id"]: v for v in (_load(p["verdicts"] / f"{i}.json") or {}).get("verdicts", [])}
        web = _load(p["truth_web"] / f"{i}.json") or {}
        for r in res["fields"]:
            if r["status"] == TRUTH_MISSING and r["field"] == "issn" and r["field"] in claims:
                v = verdicts.get(claims["issn"]["id"])
                r["verifier"] = v or {"verdict": "not_run"}
                if (v or {}).get("verdict") == "confirmed":
                    r["status"] = "mismatch_confirmed"
            if r["status"] == MISMATCH:
                c = claims.get(r["field"])
                v = verdicts.get(c["id"]) if c else None
                r["verifier"] = v or {"verdict": "not_run"}
                r["status"] = {"confirmed": "mismatch_confirmed", "rejected": "mismatch_rejected"}.get(
                    (v or {}).get("verdict"), "mismatch_unconfirmed")
                if v and v.get("corrected_true_value") is not None:
                    r["true_value"] = v["corrected_true_value"]
            group = r["field"].split(" (")[0].split(":")[-1].strip() if ":" in r["field"] else r["field"]
            group = {"author": "author", "editor": "editor"}.get(group.split(" ")[0], group)
            if ":" in r["field"]:
                group = "author " + r["field"].rsplit(": ", 1)[-1]
            per_field.setdefault(group, Counter())[r["status"]] += 1
            stats[r["status"]] += 1
            if r["status"] not in (BOTH_ABSENT,) and r.get("source_type"):
                by_source[r["source_type"]] += 1
            rows.append({"ris_id": i, "field": r["field"], "status": r["status"],
                         "kg_value": json.dumps(r["kg_value"], ensure_ascii=False) if r["kg_value"] is not None else "",
                         "true_value": json.dumps(r["true_value"], ensure_ascii=False)[:600] if r["true_value"] is not None else "",
                         "source_type": r.get("source_type") or "", "source_url": r.get("source_url") or "",
                         "evidence": (r.get("evidence") or "")[:300],
                         "in_ris": json.dumps(r.get("in_ris"), ensure_ascii=False)[:200] if r.get("in_ris") is not None else "",
                         "verdict": (r.get("verifier") or {}).get("verdict", ""),
                         "reason": (r.get("verifier") or {}).get("reason", "") or r.get("note", "") or ""})
        for x in res["kg_issues"]:
            kg_issues.append({"ris_id": i} | x)
        papers.append({"ris_id": i, "kg_iri": kg["iri"], "title": kg["title"][0] if kg["title"] else None,
                       "year": kg["year"][0] if kg["year"] else None,
                       "landing_url": web.get("landing_url"), "paper_found": web.get("paper_found"),
                       "fields": res["fields"], "kg_issues": res["kg_issues"]})

    sel = json.loads((out / "selection.json").read_text())
    compared = sum(v for k, v in stats.items() if k not in (BOTH_ABSENT, TRUTH_MISSING))
    correct = stats[MATCH] + stats[MINOR] + stats["mismatch_rejected"]
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "selection": sel["rule"], "papers": len(papers),
        "duplicate_nodes": [{k: d[k] for k in ("iri", "duplicate_of", "title")} for d in sel["duplicates"]],
        "field_checks": dict(stats),
        "kg_accuracy_where_truth_known": round(correct / compared, 3) if compared else None,
        "confirmed_errors": stats["mismatch_confirmed"],
        "truth_sources_used": dict(by_source),
        "per_field": {k: dict(v) for k, v in sorted(per_field.items())},
        "kg_structural_issues": Counter(x["issue"].split(" for ")[0] if "nodes for" in x["issue"] else x["issue"]
                                        for x in kg_issues),
    }
    _dump(out / "audit_report.json", {"summary": summary, "papers": papers, "kg_issues": kg_issues})
    _dump(out / "audit_stats.json", summary)
    with (out / "audit_report.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ris-kg-audit", description=__doc__)
    ap.add_argument("--out-dir", default="output/kg-audit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="pick papers from the KG and save their metadata")
    e.add_argument("--orcid", default="0000-0002-9788-8282", help="person ORCID (default: Heike Trautmann)")
    e.add_argument("--oldest", type=int, default=10)
    a = sub.add_parser("apis", help="true values from Crossref/OpenAlex, plus the RIS records")
    a.add_argument("--contact", help="email for API polite pools")
    sub.add_parser("tasks", help="write research tasks: fields that need the paper/publisher page")
    sub.add_parser("claims", help="compare with all truth and write mismatch claims for the verifier")
    sub.add_parser("report", help="final report, CSV and stats")
    args = ap.parse_args(argv)
    out = Path(args.out_dir)
    p = _paths(out)
    return {"extract": cmd_extract, "apis": cmd_apis, "tasks": cmd_tasks, "claims": cmd_claims,
            "report": cmd_report}[args.cmd](args, out, p)


if __name__ == "__main__":
    raise SystemExit(main())
