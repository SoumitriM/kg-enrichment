"""Papers without PDF text: the workflow without the PDF and the vor-checker vs OpenAlex alone, per column.

There is no paper to check against, so a value's answer is, in this order:
  1 the publisher's own record (Springer's, D52),
  2 else a value two or more sources agree on (RIS, Crossref, OpenAlex, ORCID works list, Scopus (D65)),
  3 else the value of one source that isn't OpenAlex (Crossref, RIS, ORCID, Scopus), if those don't disagree,
  4 else no answer: a value given there is "unverified" and counts against precision.
Where 2 and the ORCID record don't settle a cell, what the publisher's page prints decides it, if a page reader read it
(<run>/publisher_pages/<id>.json, D67).
The workflow is built from these same sources, so its numbers are agreement with them, not accuracy; OpenAlex is
graded against the others plus itself only where a second source agrees (2).

  uv run --group reports ris-fill --out-dir output/runs/v2-dbonly prepare <ids>        # with an empty review_pdfs/
  uv run --group reports ris-fill --out-dir output/runs/v2-dbonly finalize --no-agent <ids>
  uv run --group reports python scripts/nopdf_stats.py [--run output/runs/v2-dbonly]
Writes <run>/nopdf_stats_<papers>.json (with openalex_wrong_cells: every cell OpenAlex gets wrong; all_cells: every cell with both statuses, for the audit page). --papers with-pdf: the papers that have PDF text, decided without it.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from component_stats import HUMAN, scores, side_by_side  # noqa: E402
from ris_gaps.fill.agreement import agrees, name_fits  # noqa: E402
from ris_gaps.fill.apis import AFFILIATION  # noqa: E402

MATCHER = None  # set in main: the workflow's ROR lookup (v2.Matcher), cached in the run


def same_institution(a, b) -> bool:
    """Two affiliation values name the same institution by ROR id, as finalize compares them (Scopus's official names,
    D65: "Ludwig-Maximilians-Universität München" = "LMU Munich, Munich, Germany")."""
    if MATCHER is None:
        return False
    return MATCHER(AFFILIATION, a, b)

SKIP = {"full-text / landing-page url", "language", "publication type", "peer-reviewed flag"}


def same(field: str, a, b) -> bool:
    if field == "name":  # order, initials, middle names (D59)
        return name_fits(str(a), str(b))
    return agrees(field, a, b) or (field == AFFILIATION and same_institution(a, b))


def sources(part: str, d: dict) -> list[tuple[str, object]]:
    """(family, value) of every source for one value; a RIS check also has RIS's own value."""
    out = [(c.get("family"), c.get("value")) for c in d.get("support") or []]
    out += [(f, a.get("value")) for a in d.get("alternatives") or [] for f in a.get("families") or []]
    if part == "ris_checks" and d.get("ris_value", d.get("value")) not in (None, "", []):
        out.append(("ris", d.get("ris_value", d.get("value"))))
    return [(f, v) for f, v in out if f and v not in (None, "", [])]


def answer(field: str, srcs: list[tuple[str, object]]):
    """The value counted as right for one cell, and which rule gave it (1 publisher, 2 agreement, 3 one source)."""
    pub = [v for f, v in srcs if f == "vor"]  # without a PDF only Springer's record is "vor" (D52)
    if pub:
        return pub[0], "publisher"
    groups: list[dict] = []
    for f, v in srcs:
        g = next((g for g in groups if same(field, g["value"], v)), None)
        if g:
            g["families"].add(f)
        else:
            groups.append({"value": v, "families": {f}})
    if len(groups) > 1:  # D65: Scopus confirms, it never decides alone against another source
        groups = [g for g in groups if g["families"] != {"scopus"}]
    agreed = [g for g in groups if len(g["families"] & {"ris", "crossref", "openalex", "orcid", "springer", "scopus"}) >= 2]
    if len(agreed) == 1:
        return agreed[0]["value"], "two sources agree"
    if agreed:
        return None, None  # two agreeing camps: no answer
    single = [g for g in groups if g["families"] & {"ris", "crossref", "orcid", "springer", "scopus"}]
    if len(single) == 1:
        return single[0]["value"], "one source, not OpenAlex"
    return None, None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, default=ROOT / "output/runs/v2-dbonly")
    ap.add_argument("--blind", type=Path, default=ROOT / "output/runs/v2-15papers/blind_read",
                    help="papers with a blind read have PDF text; all others are measured")
    ap.add_argument("--papers", choices=("without-pdf", "with-pdf"), default="without-pdf",
                    help="with-pdf: the papers that have PDF text, still decided without it (same answer rule)")
    ap.add_argument("--ids", nargs="+", help="only these RIS ids")
    a = ap.parse_args()
    a.run = a.run.resolve()
    global MATCHER
    from ris_gaps.fill.http import ApiClient
    from ris_gaps.fill.v2 import Matcher
    MATCHER = Matcher(ApiClient(a.run / "cache" / "api"))
    with_text = {p.stem for p in a.blind.glob("*.json") if re.fullmatch(r"\d+", p.stem)}
    final = [p for p in json.loads((a.run / "final_metadata.json").read_text(encoding="utf-8"))
             if (p["ris_id"] in with_text) == (a.papers == "with-pdf") and (not a.ids or p["ris_id"] in a.ids)]
    by = {m: defaultdict(Counter) for m in ("Workflow, no PDF, no agent", "OpenAlex alone")}
    oc_file = a.run / "orcid_check.json"
    orcid_ok = json.loads(oc_file.read_text(encoding="utf-8")) if oc_file.exists() else {}
    rules, oa_wrong, oa_unverified, wf_wrong, all_cells = Counter(), [], [], [], []
    pages = {}  # D67: what the publisher's page prints, read by page-reader for cells nothing else settles
    for f in (a.run / "publisher_pages").glob("*.json"):
        pg = json.loads(f.read_text(encoding="utf-8"))
        if pg.get("page_status") == "read":
            pages[pg["ris_id"]] = {k: v.get("value") for k, v in (pg.get("values") or {}).items()  # not the DOI: the page
                                   if k != "doi" and isinstance(v, dict) and v.get("value") not in (None, "", [])}  # is found by it (Zenodo prints a version DOI)
    for p in final:
        for part in ("decisions", "ris_checks"):
            for key, d in p[part].items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                if field in SKIP:
                    continue
                srcs = sources(part, d)
                ref, rule = answer(field, srcs)
                pos = int(key[6:key.index(":")]) if re.match(r"author\d+:", key) else None
                if field == "orcid" and (oc := orcid_ok.get(f"{p['ris_id']}|{pos}")) and oc["verdict"] != "unknown" \
                        and rule != "publisher":  # the name on the ORCID record decides (scripts/orcid_check.py)
                    ref, rule = (oc["orcid"] if oc["verdict"] == "right" else f"not {oc['orcid']}"), "ORCID record name"
                if rule not in ("publisher", "two sources agree", "ORCID record name") and \
                        (pv := pages.get(p["ris_id"], {}).get(key)) is not None:
                    ref, rule = pv, "publisher page"  # D67
                rules[rule or "no answer"] += 1
                wf = d.get("value") if str(d.get("status")).startswith("verified") else None
                oa = next((v for f, v in srcs if f == "openalex"), None)
                if ref is not None and oa not in (None, "", []) and not same(field, oa, ref):  # OpenAlex wrong, cell by cell
                    oa_wrong.append({"ris_id": p["ris_id"], "key": key, "field": field, "author": d.get("author_name"),
                                     "openalex": oa, "answer": ref, "rule": rule, "workflow": wf,
                                     "workflow_right": same(field, wf, ref) if wf not in (None, "", []) else None})
                if ref is None and oa not in (None, "", []):  # OpenAlex's value nothing else can check
                    oa_unverified.append({"ris_id": p["ris_id"], "key": key, "field": field, "author": d.get("author_name"),
                                          "openalex": oa, "sources": sorted({f for f, _ in srcs}), "workflow": wf})
                st = {}
                for m, val in zip(by, (wf, oa)):
                    has_v, cells = val not in (None, "", []), []
                    if m == "OpenAlex alone" and has_v and (hv := HUMAN.get((p["ris_id"], pos or 0, field))):
                        cells = ["tp"] if hv == "right" else ["fp", "fn"]  # D66: the user's mark on the audit page
                    elif ref is None:
                        cells = ["unverified" if has_v else "tn"]
                    else:
                        cell = ("tp" if same(field, val, ref) else "fp") if has_v else "fn"
                        cells = [cell] + (["fn"] if cell == "fp" else [])
                    st[m] = cells[0]
                    if m == "Workflow, no PDF, no agent" and "fp" in cells:  # listed on the audit page
                        wf_wrong.append({"ris_id": p["ris_id"], "key": key, "field": field, "author": d.get("author_name"),
                                         "workflow": val, "openalex": oa, "right": ref, "rule": rule})
                    for f in (field, "ALL"):
                        by[m][f]["cells"] += 1
                        for c in cells:
                            by[m][f][c] += 1
                all_cells.append({"ris_id": p["ris_id"], "key": key, "field": field, "author": d.get("author_name"), "openalex": oa,
                                  "workflow": wf, "right": ref, "rule": rule, "sources": sorted({f for f, _ in srcs}),
                                  "oa": st["OpenAlex alone"], "wf": st["Workflow, no PDF, no agent"]})  # every cell, for the audit page
    out = {m: {k: scores(v) for k, v in b.items()} for m, b in by.items()}
    print(f"{len(final)} papers ({a.papers}) in {a.run.relative_to(ROOT)}; answers by rule: {dict(rules)}")
    print("precision / recall / accuracy")
    print("\n".join(side_by_side(out)))
    (a.run / f"nopdf_stats_{a.papers}{'_subset' if a.ids else ''}.json").write_text(json.dumps({"papers": [p["ris_id"] for p in final], "answers_by_rule": rules,
                                                       "stats": out, "openalex_wrong_cells": oa_wrong,
                                                       "openalex_unverified_cells": oa_unverified,
                                                       "workflow_wrong_cells": wf_wrong, "all_cells": all_cells}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
