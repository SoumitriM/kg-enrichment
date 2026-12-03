"""Compare method 1 (frozen hand-check results) with method 2 (output/runs/v2-15papers), value by value.

Writes method-v1-vs-v2.xlsx: Summary (counts, agent effort) and Values (one row per paper + key).
Reads only; the hand-check workbook heike-tested-papers.xlsx is not opened.
Run: uv run --group reports python scripts/compare_methods.py
"""
import glob
import json
import sys
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from ris_gaps.fill.agreement import agrees  # noqa: E402

V1 = REPO / "output/handcheck/frozen_final_metadata.json"
V2 = REPO / "output/runs/v2-15papers/final_metadata.json"
OUT = REPO / "reports/archive/method-v1-vs-v2.xlsx"
ACCEPTED = {"verified_agreement", "verified_with_vor", "verified_by_vor", "verified_by_rule", "verified_paper_veto", "verified_one_source"}
LABEL = {"verified_agreement": "accepted: 2 databases", "verified_with_vor": "accepted: paper + database",
         "verified_by_vor": "accepted: paper only", "verified_by_rule": "accepted: one source by rule", "verified_paper_veto": "accepted: paper decides", "verified_one_source": "accepted: one source", "review_single_source": "review: one source",
         "review_disagreement": "review: sources disagree", "review_missing": "review: no source"}
SAME_DIFF, LESS_REVIEW, MORE_REVIEW = "accepted in both, DIFFERENT value", "review → accepted", "accepted → review"
FILL = {SAME_DIFF: "FFC7CE", MORE_REVIEW: "FCE4D6", LESS_REVIEW: "E2EFDA"}


def text(v):
    if v is None or v == []:
        return ""
    return "; ".join(map(str, v)) if isinstance(v, list) else str(v)


def sources(d):
    return ", ".join(sorted({c.get("source") or c.get("family") or "?" for c in d.get("support") or []}))


def change(field, a, b):
    if a is None or b is None:
        return "only in " + ("method 2" if a is None else "method 1")
    ok1, ok2 = a["status"] in ACCEPTED, b["status"] in ACCEPTED
    if ok1 and ok2:
        same = a.get("value") == b.get("value") or agrees(field, a.get("value"), b.get("value"))
        return "accepted in both, same value" if same else SAME_DIFF
    if ok2:
        return LESS_REVIEW
    if ok1:
        return MORE_REVIEW
    return "review in both"


def effort(paths):
    files = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    return len(files), sum(f.get("fetches_used") or 0 for f in files), sum(f.get("searches_used") or 0 for f in files)


def main():
    v1 = {p["ris_id"]: p for p in json.loads(V1.read_text(encoding="utf-8"))}
    v2 = {p["ris_id"]: p for p in json.loads(V2.read_text(encoding="utf-8"))}
    ids = sorted(set(v1) & set(v2), key=int)
    rows = []
    for rid in ids:
        for part, case in (("decisions", "gap filled"), ("ris_checks", "RIS value checked")):
            a, b = v1[rid].get(part) or {}, v2[rid].get(part) or {}
            for key in sorted(set(a) | set(b)):
                field = key.split(":", 1)[1] if key[:6] == "author" and ":" in key else key
                da, db = a.get(key), b.get(key)
                rows.append({"RIS id": rid, "Case": case, "Key": key,
                             "Method 1 status": LABEL.get((da or {}).get("status"), ""),
                             "Method 1 value": text((da or {}).get("value")), "Method 1 sources": sources(da or {}),
                             "Method 2 status": LABEL.get((db or {}).get("status"), ""),
                             "Method 2 value": text((db or {}).get("value")), "Method 2 sources": sources(db or {}),
                             "Change": change(field, da, db),
                             "Method 2 note": (db or {}).get("vor_note") or ""})

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    line = [1]

    def put(*vals, bold=False):
        for i, v in enumerate(vals, start=1):
            ws.cell(row=line[0], column=i, value=v).font = Font(name="Arial", bold=bold)
        line[0] += 1

    put(f"Method 1 vs method 2 on {len(ids)} papers ({len(rows)} values)", bold=True)
    put("Method 1: databases → researcher agent → verifier agent → 2-source rule → PDF → vor-checker agent.")
    put("Method 2: databases → code checks the PDF text → one vor-checker agent read per paper; any disagreeing source → review.")
    put()
    for case in ("gap filled", "RIS value checked", None):
        sel = [r for r in rows if case is None or r["Case"] == case]
        put(f"{'All values' if case is None else case.capitalize()}", "Method 1", "Method 2", bold=True)
        for lab in LABEL.values():
            put(lab, sum(r["Method 1 status"] == lab for r in sel), sum(r["Method 2 status"] == lab for r in sel))
        put("accepted, total", sum(r["Method 1 status"].startswith("accepted") for r in sel),
            sum(r["Method 2 status"].startswith("accepted") for r in sel), bold=True)
        put()
    put("What changed", "Values", bold=True)
    for k, n in Counter(r["Change"] for r in rows).most_common():
        put(k, n)
    put()
    r1, v1v, v1o = (effort(glob.glob(str(REPO / f"output/runs/v1-15papers/results/*.{k}.json"))) for k in ("research", "verify", "vor"))
    v2o = effort(glob.glob(str(REPO / "output/runs/v2-15papers/results/*.vor.json")))
    put("Agent effort (as reported by the agents)", "Agent files", "Fetches", "Searches", bold=True)
    put("Method 1: researcher", *r1)
    put("Method 1: verifier", *v1v)
    put("Method 1: vor-checker", *v1o)
    put("Method 2: vor-checker", *v2o)
    put()
    put("Accepted in both with a DIFFERENT value (red rows on Values) are the ones to look at first.", bold=True)
    ws.column_dimensions["A"].width = 60
    for col in "BCD":
        ws.column_dimensions[col].width = 14

    wv = wb.create_sheet("Values")
    heads = list(rows[0])
    for i, h in enumerate(heads, start=1):
        c = wv.cell(row=1, column=i, value=h)
        c.font, c.fill = Font(name="Arial", bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3B4D")
    for r, row in enumerate(rows, start=2):
        for i, h in enumerate(heads, start=1):
            c = wv.cell(row=r, column=i, value=row[h][:3000] if isinstance(row[h], str) else row[h])
            c.font, c.alignment = Font(name="Arial", size=10), Alignment(wrap_text=True, vertical="top")
            if row["Change"] in FILL:
                c.fill = PatternFill("solid", fgColor=FILL[row["Change"]])
    for col, w in zip("ABCDEFGHIJK", (8, 16, 34, 22, 40, 22, 22, 40, 22, 30, 40)):
        wv.column_dimensions[col].width = w
    wv.freeze_panes, wv.auto_filter.ref = "D2", f"A1:K{len(rows) + 1}"
    wb.save(OUT)
    print(f"wrote {OUT.name}: {len(rows)} values")
    for k, n in Counter(r["Change"] for r in rows).most_common():
        print(f"  {k}: {n}")


if __name__ == "__main__":
    main()
