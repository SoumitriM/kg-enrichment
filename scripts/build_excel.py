"""Build heike-tested-papers.xlsx: two sheets (Papers, Authors).

Each property has an original column (RIS for the pilot, KG for the audit) and a corrected column beside it.
Only missing / wrong originals are highlighted; each row links to the paper for human review.

Inputs: output/enrichment/{enriched_metadata,final_metadata}.json, output/missing_metadata.json,
        output/kg-audit/audit_report.json, output/kg-audit/ris/*.json
Run:    uv run --group reports python scripts/build_excel.py
"""
import json
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from ris_gaps.spec import load_spec  # noqa: E402

OUT = REPO / "heike-tested-papers.xlsx"
FIELD = {f.label: f for f in load_spec(REPO / "config" / "field_spec.yaml").fields}

FONT = "Arial"
F = lambda **kw: Font(name=FONT, size=kw.pop("size", 10), **kw)
RED = PatternFill("solid", fgColor="FFC7CE")      # missing
ORANGE = PatternFill("solid", fgColor="F8CBAD")   # wrong
YELLOW = PatternFill("solid", fgColor="FFEB9C")   # corrected value not confirmed → human review
GREY = PatternFill("solid", fgColor="F2F2F2")     # not applicable
HEAD = PatternFill("solid", fgColor="1F3B4D")
HEAD2 = PatternFill("solid", fgColor="3A6E8F")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def text(v, limit=250):
    if v is None or v == "" or v == []:
        return ""
    if isinstance(v, list):
        s = "; ".join((x.get("full_name") or x.get("name") or x.get("iso") or x.get("value") or str(x)) if isinstance(x, dict) else str(x) for x in v)
    elif isinstance(v, dict):
        s = ", ".join(f"{k}: {x}" for k, x in v.items())
    else:
        s = str(v)
    return s if len(s) <= limit else s[:limit].rstrip() + " …"


def comment(cell, msg):
    c = Comment(msg, "ris-metadata-gaps")
    c.width, c.height = 380, 150
    cell.comment = c


# ------------------------------------------------------------------ properties (paper)
# (key in pilot ledger, key in KG audit, column name)
PAPER_PROPS = [
    ("title", "title", "Title"), ("year", "year", "Year"), ("authors", "authors", "Authors"),
    ("editors", "editors", "Editors"), ("doi", "doi", "DOI"),
    ("venue (journal / proceedings / book title)", "venue", "Venue"), ("issn", "issn", "ISSN"),
    ("isbn", "isbn", "ISBN"), ("volume", "volume", "Volume"), ("issue", "issue", "Issue"),
    ("first page (or article number)", "page_start", "First page"),
    ("last page (or article number)", "page_end", "Last page"),
    ("number of pages", None, "Number of pages"), ("publisher", "publisher", "Publisher"),
    ("publisher place", "publisher_place", "Publisher place"), ("language", "language", "Language"),
    ("abstract", "abstract", "Abstract"), ("keywords", "keywords", "Keywords"),
    ("full-text / landing-page url", None, "Landing-page URL"),
    ("open-access status", "open_access", "Open-access status"),
    ("peer-reviewed flag", None, "Peer-reviewed flag"), ("edition", None, "Edition"),
    (None, "publication_type", "Publication type"),
]

ledger = {r["ris_id"]: r for r in json.load(open(REPO / "output/enrichment/enriched_metadata.json"))["records"]}
final = {r["ris_id"]: r for r in json.load(open(REPO / "output/enrichment/final_metadata.json"))}
report = {str(r["ris_id"]): r for r in json.load(open(REPO / "output/missing_metadata.json"))["records"]}
audit = json.load(open(REPO / "output/kg-audit/audit_report.json"))["papers"]
kg_ris = {p["ris_id"]: json.load(open(REPO / f"output/kg-audit/ris/{p['ris_id']}.json")) for p in audit}
types = {i: report[i]["type"] for i in ledger} | {i: kg_ris[i].get("type") for i in kg_ris}


def required_for_any(label):
    return label is not None and any(FIELD[label].level_for(t) == "required" for t in set(types.values()))


def review_link(rid, test):
    if test == "pilot":
        f = final.get(rid, {})
        if f.get("pdf"):
            p = Path(f["pdf"]).as_posix()
            return p[p.index("output/"):], "PDF"
        return f.get("landing_url") or ledger[rid].get("canonical_link"), "publisher page"
    p = next(x for x in audit if x["ris_id"] == rid)
    doi = next((fld["true_value"] for fld in p["fields"] if fld["field"] == "doi" and fld.get("true_value")), None)
    url = p.get("landing_url") or (f"https://doi.org/{doi}" if doi else None)
    return url or f"https://ris.uni-paderborn.de/record/{rid}", "publisher page" if url else "RIS record"


CORRECT_NOTE = {
    "verified_agreement": "Confirmed by 2+ independent sources",
    "verified_with_vor": "Confirmed by 2+ independent sources, incl. the publisher page / PDF",
    "verified_by_vor": "Taken from the publisher page / paper PDF (no other source contradicts it)",
}


def pilot_cells(rid, label):
    """(original, corrected, state, note). state: ok | missing | wrong | na."""
    rtype = types[rid]
    by = {f["field"]: f for f in ledger[rid]["fields"]}
    f = by.get(label)
    if f is None:
        return ("n/a", "", "na", "") if FIELD[label].level_for(rtype) is None else ("", "", "ok", "")
    if f["status"] == "present_in_ris":
        return text(f["value"]), "", "ok", ""
    d = (final[rid]["decisions"] or {}).get(label)
    return "", *pilot_correction(d)


def pilot_correction(d):
    if d is None:
        return "", "missing", "Missing in RIS"
    st = d["status"]
    if st.startswith("verified"):
        return text(d["value"]), "missing", f"Missing in RIS. {CORRECT_NOTE[st]}: " + ", ".join(
            c.get("source_url") or c.get("source") or "" for c in d.get("support") or [])
    if st == "review_missing":
        return "not found – review", "missing", "Missing in RIS; not found in any source or on the publisher page / PDF."
    alts = d.get("alternatives") or []
    val = text(d["value"])
    if st == "review_disagreement":
        val = "? " + " | ".join([val] + [text(a["value"]) for a in alts]) + "  (sources disagree – review)"
        return val, "missing", ("Missing in RIS; sources disagree. First value is from the publisher page / PDF where available: "
                                + ", ".join(c.get("source_url") or "" for c in d.get("support") or []))
    return "? " + val + "  (one source only – review)", "missing", \
        "Missing in RIS; only one source has this value and the publisher page / PDF did not confirm it."


def kg_cells(rid, key):
    p = next(x for x in audit if x["ris_id"] == rid)
    f = next((x for x in p["fields"] if x["field"] in (key, key + "s")), None)
    rtype = types[rid]
    label = next((pl for pl, kk, _ in PAPER_PROPS if kk == key), None)
    level = FIELD[label].level_for(rtype) if label else "required"
    if f is None:
        return ("n/a", "", "na", "") if level is None else ("", "", "ok", "")
    st, kgv, tv = f["status"], f["kg_value"], f["true_value"]
    if isinstance(kgv, list) and kgv and isinstance(kgv[0], str):
        kgv = list(dict.fromkeys(kgv))
    if st in ("match", "minor_difference", "mismatch_rejected"):
        return text(kgv), "", "ok", ""
    if st == "mismatch_confirmed":
        return text(kgv), text(tv) or "(no valid value)", "wrong", \
            f"Wrong in the KG (confirmed). Correct value from {f.get('source_type')}: {f.get('source_url')}"
    if st == "kg_missing":
        return "", text(tv), "missing", f"Missing in the KG. Found in {f.get('source_type')}: {f.get('source_url')}"
    if not kgv:
        if level == "required":
            return "", "not found – review", "missing", "Missing in the KG and not found in any source."
        return ("n/a" if level is None else ""), "", "na" if level is None else "ok", ""
    return text(kgv), "", "ok", "Not verifiable: no source found for the true value."


wb = Workbook()

# ================================================================== Papers
ws = wb.active
ws.title = "Papers"
ws["A1"] = ("Heike Trautmann papers we tested. Original = value in RIS (pilot) or in the UPB knowledge graph (KG audit). "
            "Red = missing, orange = wrong, yellow = corrected value still needs human review. * = required field. "
            "Hover a cell for its source.")
ws["A1"].font = F(italic=True)
fixed = ["RIS id", "Test", "Original from", "RIS type", "Paper link for review"]
cols = list(fixed)
for pl, kk, name in PAPER_PROPS:
    star = " *" if (required_for_any(pl) or (pl is None and kk == "publication_type")) else ""
    cols += [name + star, name + " – corrected"]
for i, h in enumerate(cols, start=1):
    c = ws.cell(row=2, column=i, value=h)
    c.font = F(bold=True, color="FFFFFF")
    c.fill = HEAD2 if h.endswith("corrected") else HEAD
    c.alignment = Alignment(wrap_text=True, vertical="center")
    c.border = BORDER
ws.row_dimensions[2].height = 34

rows = [(rid, "pilot") for rid in ledger] + [(p["ris_id"], "kg") for p in audit]
for rid, test in rows:
    link, kind = review_link(rid, test)
    ws.append([rid, "Gap filling (pilot)" if test == "pilot" else "KG audit", "RIS" if test == "pilot" else "KG", types[rid], ""])
    r = ws.max_row
    lc = ws.cell(row=r, column=5, value=f"Open {kind}")
    if link:
        lc.hyperlink = link
        lc.font = F(color="0563C1", underline="single")
        comment(lc, link)
    col = len(fixed) + 1
    for pl, kk, name in PAPER_PROPS:
        if test == "pilot":
            orig, corr, state, msg = pilot_cells(rid, pl) if pl else ("", "", "ok", "")
        else:
            orig, corr, state, msg = kg_cells(rid, kk) if kk else ("", "", "ok", "")
        oc, cc = ws.cell(row=r, column=col, value=orig), ws.cell(row=r, column=col + 1, value=corr)
        if state == "missing":
            oc.fill = RED
        elif state == "wrong":
            oc.fill = ORANGE
        elif state == "na":
            oc.fill = GREY
            oc.font = F(color="808080", italic=True)
        if isinstance(corr, str) and (corr.startswith("?") or corr.startswith("not found")):
            cc.fill = YELLOW
        if msg:
            comment(oc if state in ("missing", "wrong") else cc, msg)
        col += 2

# ================================================================== Authors
wa = wb.create_sheet("Authors")
wa["A1"] = ("Authors of the tested papers. Original = RIS (pilot) or KG (audit). RIS stores no affiliations, so they are "
            "always missing there. Red = missing, orange = wrong, yellow = needs human review. * = required.")
wa["A1"].font = F(italic=True)
acols = ["RIS id", "Test", "Original from", "Paper link for review", "Position", "Author name *", "Author name – corrected",
         "ORCID *", "ORCID – corrected", "Affiliation at publication *", "Affiliation at publication – corrected"]
for i, h in enumerate(acols, start=1):
    c = wa.cell(row=2, column=i, value=h)
    c.font = F(bold=True, color="FFFFFF")
    c.fill = HEAD2 if h.endswith("corrected") else HEAD
    c.alignment = Alignment(wrap_text=True, vertical="center")
    c.border = BORDER
wa.row_dimensions[2].height = 34


def put(r, col, orig, corr, state, msg):
    oc, cc = wa.cell(row=r, column=col, value=orig), wa.cell(row=r, column=col + 1, value=corr)
    if state == "missing":
        oc.fill = RED
    elif state == "wrong":
        oc.fill = ORANGE
    if isinstance(corr, str) and (corr.startswith("?") or corr.startswith("not found")):
        cc.fill = YELLOW
    if msg:
        comment(oc if state in ("missing", "wrong") else cc, msg)


for rid in ledger:
    link, kind = review_link(rid, "pilot")
    rep_authors = {a["position"]: a for a in report[rid]["authors"]}
    for a in ledger[rid]["authors"]:
        pos = a["position"]
        wa.append([rid, "Gap filling (pilot)", "RIS", f"Open {kind}", pos, a["full_name"], ""])
        r = wa.max_row
        lc = wa.cell(row=r, column=4)
        lc.hyperlink, lc.font = link, F(color="0563C1", underline="single")
        issues = rep_authors.get(pos, {}).get("issues")
        if issues:
            wa.cell(row=r, column=6).fill = RED
            comment(wa.cell(row=r, column=6), "Incomplete: " + "; ".join(i["issue"] for i in issues))
            wa.cell(row=r, column=7, value="not found – review").fill = YELLOW
        fields = {f["field"]: f for f in a["fields"]}
        for col, fname in ((8, "orcid"), (10, "affiliation at time of publication")):
            f = fields.get(fname)
            if f and f["status"] == "present_in_ris":
                put(r, col, text(f["value"]), "", "ok", "")
            else:
                d = (final[rid]["decisions"] or {}).get(f"author{pos}:{fname}")
                put(r, col, "", *pilot_correction(d))

for p in audit:
    rid = p["ris_id"]
    link, kind = review_link(rid, "kg")
    people = {}
    for f in p["fields"]:
        if f["field"].startswith("author ") and ": " in f["field"]:
            head, k = f["field"].split(": ", 1)
            people.setdefault(int(head.split(" ")[1]), {"_name": head.split("(", 1)[1].rstrip(")")})[k] = f
    for pos in sorted(people):
        d = people[pos]
        nf = d.get("name")
        wa.append([rid, "KG audit", "KG", f"Open {kind}", pos,
                   text(nf["kg_value"]) if nf else d["_name"], text(nf["true_value"]) if nf else ""])
        r = wa.max_row
        lc = wa.cell(row=r, column=4)
        lc.hyperlink, lc.font = link, F(color="0563C1", underline="single")
        if nf:
            wa.cell(row=r, column=6).fill = RED
            comment(wa.cell(row=r, column=6), "Initials only in the KG; full name from " + str(nf.get("source_type")))
        for col, k in ((8, "orcid"), (10, "affiliation")):
            f = d.get(k)
            if not f:
                put(r, col, "", "not found – review", "missing", "Missing in the KG and not found in any source.")
                continue
            st = f["status"]
            if st == "mismatch_confirmed":
                put(r, col, text(f["kg_value"]), text(f["true_value"]), "wrong",
                    f"Wrong for this paper (confirmed). Printed on the paper per {f.get('source_type')}: {f.get('source_url')}")
            elif st == "kg_missing":
                put(r, col, "", text(f["true_value"]), "missing", f"Missing in the KG. Found in {f.get('source_type')}: {f.get('source_url')}")
            elif st == "truth_missing":
                put(r, col, text(f["kg_value"]), "", "ok", "Could not be verified: the printed value was not found.")
            else:
                put(r, col, text(f["kg_value"]), "", "ok", "")

# ------------------------------------------------------------------ layout
for sheet, widths in ((ws, None), (wa, [9, 18, 8, 16, 8, 24, 24, 22, 22, 40, 48])):
    for row in sheet.iter_rows(min_row=3, max_row=sheet.max_row):
        for c in row:
            c.border = BORDER
            if c.font is None or c.font.name != FONT:
                c.font = F()
            c.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "F3" if sheet is ws else "G3"
    sheet.auto_filter.ref = f"A2:{get_column_letter(sheet.max_column)}{sheet.max_row}"
    if widths:
        for i, w in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(i)].width = w
for i in range(1, ws.max_column + 1):
    ws.column_dimensions[get_column_letter(i)].width = [9, 18, 8, 15, 16][i - 1] if i <= 5 else 22

wb.save(OUT)
print("wrote", OUT, "| papers rows:", ws.max_row - 2, "| author rows:", wa.max_row - 2)
