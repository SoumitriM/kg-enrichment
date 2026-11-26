"""Write the KG review sheets: one row per KG value the workflow changed, with before, after and sources.

  (default)  wrong KG values with a correction  -> kg-corrections-v2.xlsx, reviewer files in output/kg-review/
  --fills    missing KG values that were filled -> kg-fills-v2.xlsx,       reviewer files in output/kg-review-fills/

Reads output/enrichment-v2/kg_comparison.json (written by build_excel.py --final), final_metadata.json (DOI, PDF) and
output/raw_records.json (titles, author names). Writes the kg-correction-reviewer agent's input per paper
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
from kg_report import FILLED, WRONG, category  # noqa: E402  the same categories as the KG report

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / "output/enrichment-v2"
HEADERS = ["RIS id", "Paper", "Field", "Author", "KG value (before)", "Value (after)", "Sources", "Verdict",
           "Reviewer note"]
WIDTHS = [9, 40, 22, 22, 45, 55, 28, 9, 50]


def main(argv: list[str]) -> int:
    fills = "--fills" in argv
    cat, out, rdir, title = (FILLED, REPO / "kg-fills-v2.xlsx", REPO / "output/kg-review-fills", "KG fills") if fills \
        else (WRONG, REPO / "kg-corrections-v2.xlsx", REPO / "output/kg-review", "KG corrections")
    values = json.loads((RUN / "kg_comparison.json").read_text(encoding="utf-8"))
    raw = {str(r["_id"]): r for r in json.loads((REPO / "output/raw_records.json").read_text(encoding="utf-8"))}
    final = {p["ris_id"]: p for p in json.loads((RUN / "final_metadata.json").read_text(encoding="utf-8"))}
    rdir.mkdir(parents=True, exist_ok=True)
    review = {k: r for f in rdir.glob("*.review.json")
              for k, r in json.loads(f.read_text(encoding="utf-8")).get("rows", {}).items()}
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(HEADERS)
    inputs: dict[str, dict] = {}
    for v in values:
        if category(v) != cat:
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
        ws.append([rid, rec.get("title"), v["key"], f"{pos}. {name}" if name else None, before, after, sources,
                   r.get("verdict"), r.get("note")])
        p, pdf = final.get(rid, {}), final.get(rid, {}).get("pdf")
        inputs.setdefault(rid, {"ris_id": rid, "title": rec.get("title"),
                                "doi": (p.get("landing_url") or "").replace("https://doi.org/", "") or None,
                                "local_pdf": str((REPO / pdf).resolve()) if pdf else None, "rows": []})["rows"].append(
            {"row_id": row_id, "field": v["key"], "author_position": pos, "author_name": name,
             "kg_before": before, "after": after, "sources": sources})
    for rid, inp in inputs.items():
        (rdir / f"{rid}.input.json").write_text(json.dumps(inp, ensure_ascii=False, indent=1), encoding="utf-8")
    for i, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="DDDDDD")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        verdict = row[7]
        if verdict.value in ("yes", "no"):
            verdict.fill = PatternFill("solid", fgColor="C6EFCE" if verdict.value == "yes" else "FFC7CE")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(out)
    n = ws.max_row - 1
    print(f"wrote {out.name}: {n} values, {sum(1 for r in ws.iter_rows(min_row=2, values_only=True) if r[7])} reviewed; "
          f"reviewer inputs for {len(inputs)} papers in {rdir.relative_to(REPO)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
