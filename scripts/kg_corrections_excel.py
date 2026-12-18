"""Write the KG review sheets: one row per KG value the workflow changed, with before, after and sources.

  (default)  wrong KG values with a correction  -> reports/kg-corrections-v2.xlsx, reviewer files in output/review/corrections/
  --fills    missing KG values (filled, rightly empty or not found) -> reports/kg-fills-v2.xlsx, reviewer files in output/review/fills/

Reads output/runs/v2-15papers/kg_comparison.json (written by build_excel.py --final), final_metadata.json (DOI, PDF) and
output/ris/raw_records.json (titles, author names). Writes the kg-correction-reviewer agent's input per paper
(<dir>/<id>.input.json) and fills Verdict / Reviewer note from its <dir>/<id>.review.json where present.
Run: uv run --group reports python scripts/kg_corrections_excel.py [--fills]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).parent))
from kg_report import EMPTY_OK, FILLED, MISSING_REVIEW, NOWHERE, UNCHECKED, WRONG, category  # noqa: E402  as the KG report
from ris_gaps.fill.v2 import pdf_pages_text  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / "output/runs/v2-15papers"
HEADERS = ["RIS id", "Paper", "Field", "Author", "KG value (before)", "Disagreeing values (source: value)",
           "Value (after)", "Result", "Sources", "Verdict", "Reviewer note"]
WIDTHS = [9, 40, 22, 22, 45, 45, 55, 30, 28, 9, 50]
# --fills also lists the missing KG values that stay empty, with why; only changed values go to the reviewer
RESULT = {WRONG: "corrected", FILLED: "filled", EMPTY_OK: "stays empty: the paper prints none",
          NOWHERE: "stays empty: not found in any source", MISSING_REVIEW: "stays empty: needs review",
          UNCHECKED: "stays empty: not checked"}
VERDICT_COL = HEADERS.index("Verdict")
# Not sent to the reviewer: an exact-value field that 2+ counted sources give. On the 100-paper run every such row
# was a reviewer "yes"; the "no"s were all fields matched by meaning (affiliation, publisher, ISSN list, abstract).
EXACT = {"Author names", "ORCID", "First page", "Last page", "Volume", "Issue", "Year", "DOI", "Publication type", "Language"}
COUNTED = {"paper (PDF)", "crossref", "openalex", "orcid", "ris"}
NOT_SENT = "not sent to the reviewer: 2+ sources give this exact value"


def settled(field: str, sources: str) -> bool:
    return field in EXACT and len({s.strip() for s in sources.split(",")} & COUNTED) >= 2


def main(argv: list[str]) -> int:
    fills = "--fills" in argv
    cats, out, rdir, title = ({FILLED, EMPTY_OK, NOWHERE, MISSING_REVIEW, UNCHECKED}, REPO / "reports/kg-fills-v2.xlsx", REPO / "output/review/fills", "KG fills") if fills \
        else ({WRONG}, REPO / "reports/kg-corrections-v2.xlsx", REPO / "output/review/corrections", "KG corrections")
    values = json.loads((RUN / "kg_comparison.json").read_text(encoding="utf-8"))
    raw = {str(r["_id"]): r for r in json.loads((REPO / "output/ris/raw_records.json").read_text(encoding="utf-8"))}
    final = {p["ris_id"]: p for p in json.loads((RUN / "final_metadata.json").read_text(encoding="utf-8"))}
    rdir.mkdir(parents=True, exist_ok=True)
    edir = REPO / "output/review/empty"  # --fills: the reviewer also checks why a value stays empty
    review = {k: r for d in (rdir, edir) for f in d.glob("*.review.json")
              for k, r in json.loads(f.read_text(encoding="utf-8")).get("rows", {}).items()}
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(HEADERS)
    inputs: dict[str, dict] = {}
    empty: dict[str, dict] = {}
    for v in values:
        cat = category(v)
        if cat not in cats:
            continue
        rid, rec = v["ris_id"], raw.get(v["ris_id"], {})
        authors = rec.get("author") or []
        pos = v["author"]
        name = authors[pos - 1].get("full_name") if pos and 0 < pos <= len(authors) else None
        after = re.sub(r"\s*\[source:[^\]]*\]\s*$", "", v["corrected"])  # the source has its own column
        before = "; ".join(map(str, v["kg_value"])) if isinstance(v["kg_value"], list) else v["kg_value"]
        # the Excel's source list names no RIS; an accepted value without a listed source came from RIS alone (D44)
        sources = v["sources"].strip("[]").replace("paper pdf", "paper (PDF)") or ("ris" if v["outcome"] == "Accepted" else "")
        row_id = f"{rid}|{v['key']}|{pos or ''}"
        r = review.get(row_id, {})
        others = "\n".join(v.get("others") or []) or None  # empty: no source disagreed
        result = "stays empty: no source has a DOI (D27)" if cat == EMPTY_OK and v["key"] == "DOI" else RESULT[cat]
        skip = cat in (WRONG, FILLED) and settled(v["key"], sources)
        ws.append([rid, rec.get("title"), v["key"], f"{pos}. {name}" if name else None, before, others, after, result,
                   sources if cat in (WRONG, FILLED) else None, None if skip else r.get("verdict"),
                   NOT_SENT if skip else r.get("note")])
        if skip:
            continue
        p, pdf = final.get(rid, {}), final.get(rid, {}).get("pdf")
        if cat not in (WRONG, FILLED):  # nothing changes in the KG: the reviewer checks the reason it stays empty
            empty.setdefault(rid, {"ris_id": rid, "title": rec.get("title"),
                                   "doi": (p.get("landing_url") or "").replace("https://doi.org/", "") or None,
                                   "local_pdf": str((REPO / pdf).resolve()) if pdf else None, "rows": []})["rows"].append(
                {"row_id": row_id, "field": v["key"], "author_position": pos, "author_name": name,
                 "kg_before": "", "after": "", "claim": result})
            continue
        inputs.setdefault(rid, {"ris_id": rid, "title": rec.get("title"),
                                "doi": (p.get("landing_url") or "").replace("https://doi.org/", "") or None,
                                "local_pdf": str((REPO / pdf).resolve()) if pdf else None, "rows": []})["rows"].append(
            {"row_id": row_id, "field": v["key"], "author_position": pos, "author_name": name,
             "kg_before": before, "after": after, "sources": sources})
    for inp in [*empty.values(), *inputs.values()]:  # the reviewer reads the text and opens the PDF only if needed
        inp["pdf_text"] = pdf_pages_text(inp["local_pdf"])
    if empty:
        edir.mkdir(parents=True, exist_ok=True)
    for rid, inp in empty.items():
        (edir / f"{rid}.input.json").write_text(json.dumps(inp, ensure_ascii=False, indent=1), encoding="utf-8")
    for rid, inp in inputs.items():
        (rdir / f"{rid}.input.json").write_text(json.dumps(inp, ensure_ascii=False, indent=1), encoding="utf-8")
    for i, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="DDDDDD")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        verdict = row[VERDICT_COL]
        if verdict.value in ("yes", "no"):
            verdict.fill = PatternFill("solid", fgColor="C6EFCE" if verdict.value == "yes" else "FFC7CE")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(out)
    n = ws.max_row - 1
    print(f"wrote {out.name}: {n} values, {sum(1 for r in ws.iter_rows(min_row=2, values_only=True) if r[VERDICT_COL])} reviewed; "
          f"reviewer inputs for {len(inputs)} papers in {rdir.relative_to(REPO)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
