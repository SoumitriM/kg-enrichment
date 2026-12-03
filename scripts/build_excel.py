"""Build heike-tested-papers.xlsx: one row per paper, each key one column.

Sheets
  KG          KG value + corrected column per key; red = missing or different, corrected empty = KG agrees
  Workflow    workflow value + sources + check column per key, a link to the paper; pink row = KG needed a correction
  Stats       Excel formulas over the check columns
  Re-check    a fixed 10% of the values, to check a second time
  Rules       how to fill the check columns, what counts as a match
  Stats data  (hidden) one row per value, turns the check columns into verdicts for Stats

Rebuilding keeps what you typed in the check columns (matched on RIS id + key) and in Re-check (matched on Row ID).
The KG sheet is computed at build time, so re-run this script after hand checking to compare the KG with the checked values.

The workflow results are frozen in output/handcheck/frozen_final_metadata.json the first time this runs;
--refreeze replaces that copy (only do this deliberately, checks may no longer fit the values).

Inputs: a final_metadata.json (--final, or the frozen copy), output/runs/v1-15papers/work/*.json, output/kg/papers/*.json (KG values)
Run:    uv run --group reports python scripts/build_excel.py [--refreeze] [--out FILE]
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from ris_gaps.fill.agreement import _ris_agrees, _same_surname, agrees  # noqa: E402
from ris_gaps.fill.apis import _norm  # noqa: E402
from ris_gaps.fill.formats import issn_ok  # noqa: E402
from ris_gaps.fill.http import ApiClient  # noqa: E402
from ris_gaps.fill.v2 import JUDGE_DIR, Matcher, load_judged, write_pending  # noqa: E402
from ris_gaps.kgaudit.kg import kg_values  # noqa: E402

PDF_DIR = REPO / "reports/archive/paper-pdfs"  # next to the Excel, so relative links work when both are uploaded together
HANDCHECK = REPO / "output/handcheck"
FROZEN = HANDCHECK / "frozen_final_metadata.json"

FONT = "Arial"
F = lambda **kw: Font(name=FONT, size=kw.pop("size", 10), **kw)
fill = lambda c: PatternFill("solid", fgColor=c)
RED, PINK, GREY = fill("FFC7CE"), fill("F8BBD9"), fill("EDEDED")
HEAD, HEAD_CORR, HEAD_YOU, HEAD_SRC = fill("1F3B4D"), fill("3A6E8F"), fill("9C5700"), fill("5B7F95")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

VERDICTS = ["Correct", "Wrong", "Missed", "Truly absent", "Can't check"]

# Workflow key, row-id slug, label, KG audit field (None: not in the KG audit)
PAPER_KEYS = [
    ("title", "title", "Title", "title"), ("year", "year", "Year", "year"), ("authors", "authors", "Authors", "authors"),
    ("editors", "editors", "Editors", "editors"), ("doi", "doi", "DOI", "doi"),
    ("venue (journal / proceedings / book title)", "venue", "Venue", "venue"), ("issn", "issn", "ISSN", "issn"),
    ("isbn", "isbn", "ISBN", "isbn"), ("volume", "volume", "Volume", "volume"), ("issue", "issue", "Issue", "issue"),
    ("first page (or article number)", "page_first", "First page", "page_start"),
    ("last page (or article number)", "page_last", "Last page", "page_end"),
    ("publisher", "publisher", "Publisher", "publisher"),
    ("publisher place", "publisher_place", "Publisher place", "publisher_place"),
    ("language", "language", "Language", "language"), ("abstract", "abstract", "Abstract", "abstract"),
    ("keywords", "keywords", "Keywords", "keywords"),
    ("open-access status", "open_access", "Open-access status", "open_access"),
    ("publication type", "publication_type", "Publication type", "publication_type"),
    ("full-text / landing-page url", "url", "Landing-page URL", None),
    ("peer-reviewed flag", "peer_reviewed", "Peer-reviewed flag", None),
]
AFF = "affiliation at time of publication"
AUTHOR_KEYS = [("name", "name", "Author names"), ("orcid", "orcid", "ORCID"), (AFF, "affiliation", "Affiliation at publication")]
LABELS = [k[2] for k in PAPER_KEYS] + [k[2] for k in AUTHOR_KEYS]
LIST_KEYS = {"authors", "editors", "issn", "isbn", "keywords", AFF}
# KG accessRights copies RIS's own flag ("Metadata", "Open Access" …), which is not an open-access status.
NEVER_COMPARED = {"open-access status": "KG stores RIS's access flag, not an open-access status"}
# Provisional until the supervisor confirms them (docs/ambiguities-for-review.md): D29, D30, D32.
# D29: a paper may print none. Not editors / publisher place: those are in the book's front matter, not the chapter.
EMPTY_OK_KEYS = {"keywords", "volume", "issue", "abstract"}
INITIALS_ONLY = re.compile(r"^(?:[A-ZÄÖÜ]\.?[\s-]*)+$")

ROUTE = {"verified_agreement": "Two sources agreed", "verified_with_vor": "Publisher/PDF + another source",
         "verified_by_vor": "Publisher/PDF alone", "verified_by_rule": "One source, by rule (older runs)", "verified_one_source": "One source, none disagreeing (D44)", "verified_paper_veto": "Paper decides (D36)", "review_single_source": "Review: one source",
         "review_missing": "Review: no source", "review_disagreement": "Review: disagreement"}
SOURCE = {"openalex": "openalex", "crossref": "crossref", "doi": "doi.org", "unpaywall": "unpaywall", "orcid": "orcid",
          "publisher": "publisher site", "paper_pdf": "paper pdf", "index": "index", "repository": "repository",
          "ris": "ris", "semanticscholar": "semantic scholar", "copy": "free copy (preprint)", "other": "other"}
SOURCE_ORDER = ["openalex", "crossref", "doi.org", "publisher site", "paper pdf", "free copy (preprint)", "orcid", "index", "repository", "unpaywall", "semantic scholar", "ris", "other"]
PUBLISHER_BY_PREFIX = {"10.1007": "Springer", "10.1109": "IEEE", "10.1162": "MIT Press", "10.1145": "ACM", "10.1016": "Elsevier",
                       "10.1080": "Taylor & Francis", "10.1002": "Wiley", "10.3390": "MDPI"}

DATA_COLS = ["Row ID", "RIS id", "Publisher", "Key", "Case", "Outcome", "Route", "Sources", "Verdict", "Re-check verdict"]
C = {name: L(i) for i, name in enumerate(DATA_COLS, start=1)}
RECHECK_SHARE = 0.10


def text(v):
    if v is None or v == "" or v == []:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return "; ".join(text(x) for x in v)
    if isinstance(v, dict):
        return v.get("full_name") or v.get("name") or v.get("value") or json.dumps(v, ensure_ascii=False)
    return str(v)


def surname(name):
    name = text(name).strip()
    return name.split(",")[0].strip() if "," in name else (name.split() or [""])[-1]


def given_initial(name):
    name = text(name).strip()
    part = name.split(",", 1)[1].strip() if "," in name else name
    return _norm(part)[:1]


def source_list(d):
    names = []
    for c in d.get("support") or []:
        names.append("orcid name search (not counted)" if c.get("family") == "weak" else SOURCE.get(c.get("source"), c.get("source") or "unknown"))
    names = list(dict.fromkeys(names))
    names.sort(key=lambda n: SOURCE_ORDER.index(n) if n in SOURCE_ORDER else 99)
    return "[" + ", ".join(names) + "]"


def paper_link(rid, final_rec, work):
    if (PDF_DIR / f"{rid}.pdf").exists():
        return "Open PDF", f"{PDF_DIR.name}/{rid}.pdf"
    return "Open publisher page", final_rec.get("landing_url") or work["match"].get("canonical_link")


def make_rows(final, works):
    """One entry per value (paper + key, or author + key)."""
    rows = []
    for rec in sorted(final, key=lambda r: int(r["ris_id"])):
        rid, work = rec["ris_id"], works[rec["ris_id"]]
        doi = work["match"].get("doi") or ""
        publisher = PUBLISHER_BY_PREFIX.get(doi.split("/")[0], "Other") if doi else "No DOI"
        names = {a["position"]: " ".join(x for x in (a.get("first_name"), a.get("last_name")) if x) for a in work["authors"]}

        entries = []
        for order, (key, slug, label, _) in enumerate(PAPER_KEYS):
            for src, case in ((rec["decisions"], "Gap filled"), (rec["ris_checks"], "RIS value checked")):
                if key in src:
                    entries.append(((order, 0), slug, label, None, src[key], case, key))
        for pos in sorted(names):
            for order, (key, slug, label) in enumerate(AUTHOR_KEYS, start=len(PAPER_KEYS)):
                k = f"author{pos}:{key}"
                for src, case in ((rec["decisions"], "Gap filled"), (rec["ris_checks"], "RIS value checked")):
                    if k in src:
                        entries.append(((order, pos), slug, label, pos, src[k], case, key))

        for _, slug, label, pos, d, case, key in sorted(entries, key=lambda e: e[0]):
            others = [f"{'/'.join(a.get('families') or [])}: {text(a.get('value'))}" for a in d.get("alternatives") or []]
            rows.append({
                "Row ID": f"{rid}|author{pos}|{slug}" if pos else f"{rid}|{slug}",
                "RIS id": rid, "Publisher": publisher, "Author": names[pos] if pos else "", "Key": label, "Case": case,
                "Workflow value": text(d.get("value")), "Sources": source_list(d),
                "Outcome": "Accepted" if d["status"].startswith("verified") else "Needs review", "Route": ROUTE[d["status"]],
                "_key": key, "_value": d.get("value"), "_pos": pos, "_others": others,
                # D29: the paper was read (PDF on disk) and prints no value: an empty KG value is correct
                "_absent_on_paper": d["status"] == "review_missing" and bool(rec.get("pdf")) and key in EMPTY_OK_KEYS,
            })
    return rows


def recheck_rows(rows):
    """A fixed 10% of the values, chosen from the Row ID, so rebuilding never changes the sample."""
    ordered = sorted(rows, key=lambda r: hashlib.sha1(r["Row ID"].encode()).hexdigest())
    return sorted(ordered[:math.ceil(len(rows) * RECHECK_SHARE)], key=lambda r: (int(r["RIS id"]), r["Row ID"]))


def load_kept(path):
    """({(RIS id, key label): check text}, {Row ID: re-check verdict}) typed into an earlier build."""
    if not path.exists():
        return {}, {}
    wb = load_workbook(path, data_only=True)
    checks, rechecks = {}, {}
    if "Workflow" in wb.sheetnames:
        ws = wb["Workflow"]
        heads = [(c.column, c.value[: -len(" – check")]) for c in ws[2] if c.value and c.value.endswith(" – check")]
        for r in range(3, ws.max_row + 1):
            rid = ws.cell(r, 1).value
            for col, label in heads:
                v = ws.cell(r, col).value
                if rid and v not in (None, ""):
                    checks[(str(rid), label)] = str(v)
    if "Re-check" in wb.sheetnames:
        ws = wb["Re-check"]
        head = {c.value: c.column for c in ws[2]}
        for r in range(3, ws.max_row + 1):
            v = ws.cell(r, head["Re-check verdict"]).value
            if v not in (None, ""):
                rechecks[ws.cell(r, head["Row ID"]).value] = v
    return checks, rechecks


def author_entry(check, pos):
    """What a check cell says about one author: the text after "2:", or None if that author is not mentioned."""
    for part in re.split(r"[|\n]", check):
        if part.replace(" ", "").startswith(f"{pos}:"):
            return part.split(":", 1)[1].strip()
    return None


def hand_for(row, check):
    """Turn the text in a check cell into {Verdict, True value} for one value. Mirrors the Stats data formulas."""
    if not check or not check.strip():
        return {}
    check = check.strip()
    low = check.lower()
    has_value = row["Workflow value"] != ""
    if low == "ok":
        return {"Verdict": "Correct"}
    if low == "can't check":
        return {"Verdict": "Can't check"}
    typed = check
    if row["_pos"]:
        typed = author_entry(check, row["_pos"])
        if typed is None:
            return {"Verdict": "Correct" if has_value else "Truly absent"}
    if typed.lower() == "absent":
        return {"Verdict": "Wrong" if has_value else "Truly absent"}
    return {"Verdict": "Wrong" if has_value else "Missed", "True value": typed}


# ------------------------------------------------------------------ comparing with the KG

def truth_for(row, hand):
    """(state, value, source label). state: value | absent | pending; provisional values are unchecked workflow values."""
    verdict = hand.get("Verdict")
    workflow_src = row["Sources"].strip("[]")
    if verdict == "Correct":
        return "value", row["_value"], f"{workflow_src}; hand checked"
    if verdict in ("Wrong", "Missed"):
        typed = hand.get("True value")
        if not typed:  # Wrong with nothing typed: the paper prints no value
            return ("absent", None, "hand check") if verdict == "Wrong" else ("pending", None, "")
        value = [x.strip() for x in str(typed).split(";") if x.strip()] if row["_key"] in LIST_KEYS else str(typed)
        return "value", value, "hand check"
    if verdict == "Truly absent":
        return "absent", None, "hand check"
    if not verdict and row.get("_absent_on_paper"):
        return "absent", None, "paper read, value not printed (D29)"
    if verdict == "Can't check" or row["Outcome"] != "Accepted":
        return "pending", None, ""
    return "value", row["_value"], f"{workflow_src}; not yet hand checked"


def same_people(a, b, with_initial=False):
    a, b = [x for x in (a if isinstance(a, list) else [a]) if x], [x for x in (b if isinstance(b, list) else [b]) if x]
    if len(a) != len(b):
        return False
    rest = list(b)
    for x in a:
        hit = next((y for y in rest if _same_surname(surname(x), surname(y))
                    and (not with_initial or given_initial(x)[:1] == given_initial(y)[:1])), None)
        if hit is None:
            return False
        rest.remove(hit)
    return True


MATCHER = None  # --final: the workflow's own matcher, so KG and source names are compared the same way (D40)
JUDGED_KEYS = ("venue (journal / proceedings / book title)", "publisher", AFF)


def kg_agrees(key, truth, kg):
    if key in ("authors", "editors"):
        return same_people(truth, kg)
    if key == "name":
        k = kg if not isinstance(kg, list) else (kg[:1] or [""])[0]
        kg_given = text(k).split(",", 1)[1].strip() if "," in text(k) else ""
        truth_given = text(truth).split(",", 1)[1].strip() if "," in text(truth) else " ".join(text(truth).split()[:-1])
        if INITIALS_ONLY.match(kg_given or "x") and not INITIALS_ONLY.match(truth_given or "X."):
            return False  # D32: "Weihs, C" is incomplete; the correction is the full name
        return same_people(truth, k, with_initial=True)
    if key == "orcid":
        return any(agrees("orcid", t, k) for t in (truth if isinstance(truth, list) else [truth]) for k in (kg if isinstance(kg, list) else [kg]))
    if key in JUDGED_KEYS and MATCHER:  # code or a stored judge verdict; a pair neither settles goes to the judges
        return any(agrees(key, truth, k) or MATCHER(key, truth, k) for k in (kg if isinstance(kg, list) and key != AFF else [kg]))
    if isinstance(kg, list) and key not in LIST_KEYS:  # the KG sometimes stores several spellings: any one may match
        return any(kg_agrees(key, truth, k) for k in kg)
    if key in ("title", "year"):
        return _ris_agrees(key, truth, kg)
    return bool(agrees(key, truth, kg))


def kg_compare(row, kg_value, hand):
    """(corrected text, state). state: ok | differs | pending | not_compared"""
    if row is None:
        return "", "not_compared"
    has_kg = text(kg_value) != ""
    state, value, src = truth_for(row, hand)
    if state == "pending" or (state == "value" and value in (None, "", [])):
        return "", "pending"
    if state == "absent":
        if has_kg and src.startswith("paper read"):  # D29 only says an empty KG value is right, not that a KG value is wrong
            return "", "pending"
        return ("", "ok") if not has_kg else ("not on the paper  [source: hand check]", "differs")
    if has_kg and kg_agrees(row["_key"], value, kg_value):
        return "", "ok"
    return f"{text(value)}  [source: {src}]", "differs"


def unique(values):
    return list(dict.fromkeys(values)) if isinstance(values, list) else values


# ------------------------------------------------------------------ sheets

def style_header(ws, row, names):
    for i, name in enumerate(names, start=1):
        c = ws.cell(row=row, column=i, value=name)
        c.font = F(bold=True, color="FFFFFF")
        c.fill = (HEAD_YOU if name.endswith(" – check") or name == "Re-check verdict" else HEAD_CORR if name.endswith(" – corrected")
                  else HEAD_SRC if name.endswith(" – sources") else HEAD)
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = BORDER
    ws.row_dimensions[row].height = 34


def finish(ws, header_row, freeze, row_height):
    for row in ws.iter_rows(min_row=header_row + 1, max_row=ws.max_row):
        for c in row:
            c.border = BORDER
            if c.font.name != FONT:
                c.font = F()
            c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row[0].row].height = row_height
    ws.freeze_panes = freeze
    ws.auto_filter.ref = f"A{header_row}:{L(ws.max_column)}{ws.max_row}"


def link(cell, label, url):
    cell.value = label
    if url:
        cell.hyperlink = url
        cell.font = F(color="0563C1", underline="single")


KG_LOG = []  # one entry per KG value compared, written next to the run's results (for scripts/kg_report.py)


def _log(rid, key, pos, kg_val, corr, state, row):
    return {"ris_id": rid, "key": key, "author": pos, "kg_value": text(kg_val), "kg_has_value": text(kg_val) != "",
            "state": state, "corrected": corr, "workflow_value": (row or {}).get("Workflow value", ""),
            "sources": (row or {}).get("Sources", ""), "route": (row or {}).get("Route", ""),
            "outcome": (row or {}).get("Outcome", ""),
            "others": (row or {}).get("_others", [])}  # values the sources disagreeing with the workflow give


def build_kg(wb, by_id, hand, kg_records, finals, works, n_checked, n_rows):
    ws = wb.active
    ws.title = "KG"
    keys = [k for k in PAPER_KEYS if k[3]]
    author_labels = [("Author names", "name"), ("ORCID", "orcid"), ("Affiliation at publication", "affiliation")]
    style_header(ws, 2, ["RIS id", "Paper to verify"] + [h for label in [k[2] for k in keys] + [a for a, _ in author_labels]
                                                         for h in (label, f"{label} – corrected")])
    corrected, tally = set(), {"ok": 0, "differs": 0, "pending": 0, "not_compared": 0}

    def put(r, col, shown, corr, state):
        tally[state] += 1
        kg_cell, corr_cell = ws.cell(r, col, shown), ws.cell(r, col + 1, corr)
        if state == "differs":
            kg_cell.fill = RED
        elif state == "not_compared":
            kg_cell.fill = corr_cell.fill = GREY
        if state == "pending" and not corr:
            corr_cell.value = "pending hand check"

    for rid in sorted(kg_records, key=int):
        ws.append([rid])
        r = ws.max_row
        link(ws.cell(r, 2), *paper_link(rid, finals[rid], works[rid]))
        values = kg_values(kg_records[rid])
        col = 3
        for key, slug, label, kg_field in keys:
            row_id = f"{rid}|{slug}"
            kg_val = unique(values.get(kg_field))
            if key in NEVER_COMPARED:
                put(r, col, text(kg_val), f"not compared: {NEVER_COMPARED[key]}", "not_compared")
                state, corr = "not_compared", ""
            elif key == "publication type" and (by_id.get(row_id) or {}).get("_value") == "conference":
                # O18 / D47: the KG has no type for conference papers ("Sonstiger Publikationstyp" for all of them):
                # one mapping issue for DICE, not counted per paper
                put(r, col, text(kg_val), "not compared: the KG has no conference-paper type (O18)", "not_compared")
                state, corr = "not_compared", ""
            elif kg_field == "issn" and kg_val and [x for x in (kg_val if isinstance(kg_val, list) else [kg_val]) if not issn_ok(x)]:
                bad = [x for x in (kg_val if isinstance(kg_val, list) else [kg_val]) if not issn_ok(x)]
                corr, state = f"delete {', '.join(bad)} (not a valid ISSN)  [source: ISSN check digit, D30]", "differs"
                put(r, col, text(kg_val), corr, state)
            else:
                corr, state = kg_compare(by_id.get(row_id), kg_val, hand.get(row_id, {}))
                put(r, col, text(kg_val), corr, state)
            if state == "differs":
                corrected.add(rid)
            KG_LOG.append(_log(rid, label, None, kg_val, corr, state, by_id.get(row_id)))
            if corr.startswith("delete"):  # D30: the evidence is the check digit, not a database
                KG_LOG[-1]["sources"] = "[ISSN check digit]"
            col += 2

        # Authors: one cell per key, one line per author.
        people = list(kg_records[rid].get("authors") or [])
        matched = []
        for ra in works[rid]["authors"]:
            person = next((x for x in people if any(_same_surname(surname(n), ra.get("last_name")) for n in x.get("names") or [])), None)
            if person:
                people.remove(person)
            matched.append((ra["position"], " ".join(x for x in (ra.get("first_name"), ra.get("last_name")) if x), person))
        for author_label, slug in author_labels:
            shown_lines, corr_lines, states = [], [], []
            for pos, name, person in matched:
                person = person or {}
                kg_val = unique({"name": (person.get("names") or [])[:1], "orcid": person.get("orcids"),
                                 "affiliation": [(a.get("names") or [""])[0] for a in person.get("affiliations") or []]}[slug])
                row_id = f"{rid}|author{pos}|{slug}"
                corr, state = kg_compare(by_id.get(row_id), kg_val, hand.get(row_id, {}))
                states.append(state)
                KG_LOG.append(_log(rid, author_label, pos, kg_val, corr, state, by_id.get(row_id)))
                if text(kg_val):
                    shown_lines.append(text(kg_val) if slug == "name" else f"{name}: {text(kg_val)}")
                if state == "differs":
                    corr_lines.append(f"{pos}. {name}: {corr}")
            state = "differs" if "differs" in states else "pending" if "pending" in states else "ok" if "ok" in states else "not_compared"
            if slug == "name" and people:  # in the KG, not in the paper's RIS author list
                shown_lines += [f"{text((x.get('names') or [''])[:1])} (KG only)" for x in people]
                corr_lines += [f"{text((x.get('names') or [''])[:1])}: not in the RIS author list, check the paper" for x in people]
                state = "differs"
            if state == "differs" and "pending" in states:
                corr_lines.append("others: pending hand check")
            put(r, col, "\n".join(shown_lines), "\n".join(corr_lines), state)
            if state == "differs":
                corrected.add(rid)
            col += 2

    finish(ws, 2, "C3", 120)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 9, 16
    for i in range(3, ws.max_column + 1):
        ws.column_dimensions[L(i)].width = 26
    ws["A1"] = (f"KG values, one row per paper. {n_checked} of {n_rows} workflow values are hand checked so far: \"not yet hand checked\" in a "
                "corrected cell means the unchecked workflow value was used. Red = KG missing or different. Corrected empty = KG agrees. "
                "Grey = not compared. Re-run scripts/build_excel.py after hand checking to refresh.")
    ws["A1"].font = F(italic=True)
    return corrected, tally


def build_workflow(wb, rows, checks, finals, works, corrected):
    ws = wb.create_sheet("Workflow")
    used = [lb for lb in LABELS if any(r["Key"] == lb for r in rows)]
    headers = ["RIS id", "Paper", "Paper to verify"] + [h for lb in used for h in (lb, f"{lb} – sources", f"{lb} – check")]
    style_header(ws, 2, headers)
    column = {h: i for i, h in enumerate(headers, start=1)}
    check_cells = []
    rids = sorted({r["RIS id"] for r in rows}, key=int)
    row_of = {rid: i for i, rid in enumerate(rids, start=3)}
    for rid in rids:
        r = row_of[rid]
        ws.cell(r, 1, rid)
        ws.cell(r, 2, works[rid].get("title") or "")
        link(ws.cell(r, 3), *paper_link(rid, finals[rid], works[rid]))
        for lb in used:
            group = [x for x in rows if x["RIS id"] == rid and x["Key"] == lb]
            value_c, source_c, check_c = (ws.cell(r, column[h]) for h in (lb, f"{lb} – sources", f"{lb} – check"))
            if not group:
                value_c.fill = source_c.fill = check_c.fill = GREY
                continue
            suffix = lambda x: "  – needs review" if x["Outcome"] != "Accepted" else ""
            if group[0]["_pos"]:
                value_c.value = "\n".join(f"{x['_pos']}. {x['Author']}: {x['Workflow value'] or '(not found)'}" for x in group)
                source_c.value = "\n".join(f"{x['_pos']}: {x['Sources']}{suffix(x)}" for x in group)
            else:
                value_c.value = group[0]["Workflow value"] or None
                source_c.value = group[0]["Sources"] + suffix(group[0])
            others = [f"{x['Author'] + ' – ' if x['Author'] else ''}{o}" for x in group for o in x["_others"]]
            if others:
                c = Comment("Other values found:\n" + "\n".join(others), "ris-metadata-gaps")
                c.width, c.height = 420, 180
                value_c.comment = c
            check_c.value = checks.get((rid, lb))
            check_cells.append(check_c.coordinate)
        if rid in corrected:
            for i in range(1, len(headers) + 1):
                ws.cell(r, i).fill = PINK
    finish(ws, 2, "D3", 120)
    dv = DataValidation(type="list", formula1='"ok,absent,can\'t check"', allow_blank=True, showErrorMessage=False)
    ws.add_data_validation(dv)
    for coord in check_cells:
        dv.add(coord)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 9, 34, 16
    for h, i in column.items():
        if i > 3:
            ws.column_dimensions[L(i)].width = 20 if h.endswith(" – sources") else 18 if h.endswith(" – check") else 30
    ws["A1"] = ("Workflow results, one row per paper. Check each value against the paper and fill the orange \"– check\" columns: ok, absent, "
                "can't check, or type the right value. For several authors type only the wrong ones, e.g. 2: Cranfield University | 3: absent. "
                "Pink row = the KG needed a correction for this paper. Grey = no workflow value for this key. See Rules.")
    ws["A1"].font = F(italic=True)
    return {(rid, lb): f"Workflow!${L(column[lb + ' – check'])}${row_of[rid]}" for rid in rids for lb in used}


def build_recheck(wb, sample, rechecks, finals, works):
    ws = wb.create_sheet("Re-check")
    ws["A1"] = "Check these values a second time, on a later day and without looking at your first check. Choose a verdict from the list; see Rules."
    ws["A1"].font = F(italic=True)
    head = ["Row ID", "RIS id", "Paper", "Key", "Author", "Paper to verify", "Re-check verdict"]
    style_header(ws, 2, head)
    row_of = {}
    for r, x in enumerate(sample, start=3):
        row_of[x["Row ID"]] = r
        rid = x["RIS id"]
        for i, v in enumerate((x["Row ID"], rid, works[rid].get("title") or "", x["Key"], x["Author"]), start=1):
            ws.cell(r, i, v)
        link(ws.cell(r, 6), *paper_link(rid, finals[rid], works[rid]))
        ws.cell(r, 7, rechecks.get(x["Row ID"]))
    finish(ws, 2, "A3", 30)
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True, showErrorMessage=True,
                        errorTitle="Verdict", error="Choose a value from the list.")
    ws.add_data_validation(dv)
    dv.add(f"G3:G{ws.max_row}")
    for col, w in zip("ABCDEFG", (28, 9, 40, 22, 22, 18, 14)):
        ws.column_dimensions[col].width = w
    return row_of


def verdict_formula(row, ref):
    has = row["Workflow value"] != ""
    low = f"LOWER(TRIM({ref}))"
    wrong_or_absent = "Wrong" if has else "Truly absent"
    wrong_or_missed = "Wrong" if has else "Missed"
    if row["_pos"]:
        flat = f'"|"&SUBSTITUTE(SUBSTITUTE({ref},CHAR(10),"|")," ","")'
        pos = row["_pos"]
        last = (f'IF(ISNUMBER(SEARCH("|{pos}:absent",{flat})),"{wrong_or_absent}",'
                f'IF(ISNUMBER(SEARCH("|{pos}:",{flat})),"{wrong_or_missed}","{"Correct" if has else "Truly absent"}"))')
    else:
        last = f'IF({low}="absent","{wrong_or_absent}","{wrong_or_missed}")'
    return f'=IF({ref}="","",IF({low}="ok","Correct",IF({low}="can\'t check","Can\'t check",{last})))'


def build_stats_data(wb, rows, refs, recheck_row):
    ws = wb.create_sheet("Stats data")
    ws["A1"] = "Helper for Stats: one row per value. Built by the script; do not edit."
    style_header(ws, 2, DATA_COLS)
    for r, x in enumerate(rows, start=3):
        for i, name in enumerate(DATA_COLS[:-2], start=1):
            ws.cell(r, i, x[name])
        ws.cell(r, 9, verdict_formula(x, refs[(x["RIS id"], x["Key"])]))
        if x["Row ID"] in recheck_row:
            ref = f"'Re-check'!$G${recheck_row[x['Row ID']]}"
            ws.cell(r, 10, f'=IF({ref}="","",{ref})')
    ws.sheet_state = "hidden"
    return ws.max_row


def build_stats(wb, rows, last):
    ws = wb.create_sheet("Stats", 2)
    rng = lambda col: f"'Stats data'!${C[col]}$3:${C[col]}${last}"
    ws["A1"] = "Workflow quality, calculated from the check columns. Cells stay blank until the checks they need are filled in."
    ws["A1"].font = F(italic=True)
    ws["A2"], ws["B2"] = "z for the 95% confidence interval", 1.96
    ws["C2"] = "Standard normal value for 95%. Change it for another confidence level."
    ws["A3"], ws["B3"] = "Values checked", f'=COUNTIF({rng("Verdict")},"?*")&" of "&COUNTA({rng("Row ID")})'
    ws["A4"], ws["B4"] = "Re-check rows done", f'=COUNTIF({rng("Re-check verdict")},"?*")'
    ws["A5"], ws["B5"] = "Re-check agreement with first check", (
        f'=IF(B4=0,"",SUMPRODUCT(({rng("Re-check verdict")}<>"")*({rng("Re-check verdict")}={rng("Verdict")}))/B4)')
    ws["B5"].number_format = "0.0%"
    head = ["Group", "Values", "Checked", "Correct", "Wrong", "Missed", "Truly absent", "Can't check", "Accepted and judged (n)",
            "Accuracy of accepted", "95% CI low", "95% CI high", "Coverage", "Unnecessary review", "Miss rate"]
    z, r = "$B$2", 7

    def table(title, column, groups):
        nonlocal r
        ws.cell(row=r, column=1, value=title).font = F(bold=True, size=11)
        r += 1
        for i, h in enumerate(head, start=1):
            c = ws.cell(row=r, column=i, value=h)
            c.font, c.fill, c.border = F(bold=True, color="FFFFFF"), HEAD, BORDER
            c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[r].height = 34
        r += 1
        for g in groups:
            ws.cell(row=r, column=1, value=g)
            cond = f'{rng(column)},$A{r},' if column else f'{rng("Row ID")},"*",'
            count = lambda *extra: "COUNTIFS(" + cond + ",".join(f'{rng(c)},"{v}"' for c, v in extra) + ")"
            ws.cell(row=r, column=2, value="=COUNTIFS(" + cond.rstrip(",") + ")")
            ws.cell(row=r, column=3, value=f"=SUM(D{r}:H{r})")
            for i, v in enumerate(VERDICTS, start=4):
                ws.cell(row=r, column=i, value="=" + count(("Verdict", v)))
            good = count(("Outcome", "Accepted"), ("Verdict", "Correct"))
            bad = count(("Outcome", "Accepted"), ("Verdict", "Wrong"))
            ws.cell(row=r, column=9, value=f"={good}+{bad}")
            ws.cell(row=r, column=10, value=f'=IF(I{r}=0,"",{good}/I{r})')
            for col, sign in ((11, "-"), (12, "+")):
                ws.cell(row=r, column=col, value=(
                    f'=IF(I{r}=0,"",(J{r}+{z}^2/(2*I{r}){sign}{z}*SQRT(J{r}*(1-J{r})/I{r}+{z}^2/(4*I{r}^2)))/(1+{z}^2/I{r}))'))
            ws.cell(row=r, column=13, value=f'=IF(D{r}+E{r}+F{r}=0,"",D{r}/(D{r}+E{r}+F{r}))')
            review_judged = "+".join(count(("Outcome", "Needs review"), ("Verdict", v)) for v in VERDICTS[:4])
            ws.cell(row=r, column=14, value=f'=IF(({review_judged})=0,"",{count(("Outcome", "Needs review"), ("Verdict", "Correct"))}/({review_judged}))')
            ws.cell(row=r, column=15, value=f'=IF(D{r}+E{r}+F{r}=0,"",F{r}/(D{r}+E{r}+F{r}))')
            for col in range(1, 16):
                c = ws.cell(row=r, column=col)
                c.font, c.border = F(), BORDER
                if col >= 10:
                    c.number_format = "0.0%"
            r += 1
        r += 1

    distinct = lambda name: sorted({x[name] for x in rows if x[name] != ""})
    table("Overall", None, ["All values"])
    table("By route", "Route", [v for v in ROUTE.values() if v in distinct("Route")])
    table("By case", "Case", distinct("Case"))
    table("By key", "Key", [k for k in LABELS if k in distinct("Key")])
    table("By source combination", "Sources", distinct("Sources"))
    table("By publisher", "Publisher", distinct("Publisher"))
    table("By paper", "RIS id", sorted(distinct("RIS id"), key=int))
    ws.cell(row=r, column=1, value=(
        "Each author's ORCID, name and affiliation counts as one value. Accuracy of accepted = Correct ÷ (Correct + Wrong), accepted values; Wilson interval. "
        "Coverage = Correct ÷ (Correct + Wrong + Missed). Unnecessary review = Correct ÷ needs-review values with a verdict "
        "other than Can't check. Miss rate = Missed ÷ (Correct + Wrong + Missed). Small sample from one researcher: "
        "values from one paper are not independent, so read the By paper table too.")).font = F(italic=True)
    ws.column_dimensions["A"].width = 40
    for i in range(2, 16):
        ws.column_dimensions[L(i)].width = 12
    ws.column_dimensions["B"].width = 14
    ws.freeze_panes = "B7"


def build_rules(wb):
    ws = wb.create_sheet("Rules", 4)
    lines = [
        ("How to hand check", None),
        ("Order", "1. Fill the \"– check\" columns of Workflow. 2. Read Stats. 3. Close Excel and re-run scripts/build_excel.py, which compares the KG with your checks."),
        ("What to edit", "Only the orange columns: \"– check\" on Workflow and Re-check verdict on Re-check. Your entries are kept when the workbook is rebuilt."),
        ("Truth", "The paper (PDF) or the publisher's page for this paper. Not Crossref, OpenAlex or other copies."),
        ("Re-check", "A fixed 10% of the values. Do these on a later day, without looking at your first check."),
        ("", None),
        ("What to type in a check cell", None),
        ("ok", "The workflow value matches the paper (for author columns: for all authors)."),
        ("absent", "The paper does not have this value."),
        ("can't check", "The paper or page cannot be opened."),
        ("Any other text", "The right value, as printed on the paper. Separate several values with ;"),
        ("Several authors", "Type only the wrong authors, by the number shown in the cell, separated by | on one line, e.g. 2: Cranfield University | 3: absent. Authors you do not mention count as ok."),
        ("", None),
        ("How a check counts in Stats", None),
        ("Correct", "ok, or an author you did not mention."),
        ("Wrong", "The workflow had a value and you typed another one, or absent."),
        ("Missed", "The workflow had no value and you typed one."),
        ("Truly absent", "The workflow had no value and you typed absent, or did not mention that author."),
        ("Can't check", "can't check"),
        ("", None),
        ("Example (not part of the data)", None),
        ("Affiliation at publication", "Cell shows: 1. Heike Trautmann: University of Münster / 2. Jörn Mehnen: Cranfield University"),
        ("Affiliation at publication – check", "1: Technische Universität Dortmund   (author 1 was wrong, author 2 counts as ok)"),
        ("", None),
        ("Matching rules (draft: change them here before you start, and keep them fixed afterwards)", None),
        ("Title, abstract", "Same words; differences in case, punctuation or hyphenation do not count."),
        ("Authors", "Same people; order is not compared with the KG, because the KG does not keep it."),
        ("Author name", "Same surname and first initial."),
        ("ISSN, ISBN", "Correct if it is any valid identifier of this venue or book (print or electronic). Hyphens do not matter."),
        ("Series ISSN", "For a book-series chapter (e.g. LNCS), the series ISSN is correct."),
        ("Volume", "Journal volume; for a chapter in a book series, the series volume."),
        ("Pages", "First and last page as printed; an article number counts as the first page."),
        ("Affiliation", "Correct if it names the institution printed for this author on this paper. Department and spelling differences are fine; the current employer is wrong."),
        ("Publisher", "Same publisher; imprint or location wording does not count (Springer = Springer Berlin Heidelberg)."),
        ("", None),
        ("Colours and sources", None),
        ("Pink row (Workflow)", "The KG needed a correction for this paper."),
        ("Red cell (KG)", "The KG value is missing or different."),
        ("Grey cells", "Workflow: no value for this key. KG: not compared, because the workflow has no value for this key or the KG stores something else."),
        ("Corrected column (KG)", "Empty when the KG agrees. Otherwise the value and [source: …]. \"pending hand check\" means no trusted value yet."),
        ("Sources", "Only sources that support the value. \"– needs review\" means the workflow did not accept it. Hover over a value with a red corner to see disagreeing values."),
    ]
    for r, (a, b) in enumerate(lines, start=1):
        ws.cell(row=r, column=1, value=a).font = F(bold=b is None)
        if b:
            ws.cell(row=r, column=2, value=b).font = F()
        ws.cell(row=r, column=1).alignment = ws.cell(row=r, column=2).alignment = Alignment(wrap_text=b is not None, vertical="top")
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 42, 110


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refreeze", action="store_true", help="replace the frozen workflow results with the current ones")
    ap.add_argument("--out", default=str(REPO / "reports/archive/heike-tested-papers.xlsx"))
    ap.add_argument("--final", help="build from this final_metadata.json (e.g. method 2) instead of the frozen copy")
    args = ap.parse_args()
    out = Path(args.out)
    if args.final and out.resolve() == (REPO / "reports/archive/heike-tested-papers.xlsx").resolve():
        raise SystemExit("--final needs its own --out, so the hand-check workbook is not replaced")

    HANDCHECK.mkdir(parents=True, exist_ok=True)
    if not args.final and (args.refreeze or not FROZEN.exists()):
        shutil.copyfile(REPO / "output/runs/v1-15papers/final_metadata.json", FROZEN)
    final = json.load(open(args.final or FROZEN))
    finals = {r["ris_id"]: r for r in final}
    base = Path(args.final).parent if args.final else REPO / "output/runs/v1-15papers"  # the run's work files and PDFs
    works = {i: json.load(open(base / "work" / f"{i}.json")) for i in finals}
    kg_records = {i: json.load(open(REPO / f"output/kg/papers/{i}.json")) for i in finals
                  if (REPO / f"output/kg/papers/{i}.json").exists()}  # papers `ris-kg-audit extract` fetched

    global PDF_DIR
    if args.final:  # its own copy: the hand-check workbook links to reports/archive/paper-pdfs/
        PDF_DIR = REPO / "reports/paper-pdfs-v2"
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for src in sorted((base / "review_pdfs").glob("*.pdf")):
        dst = PDF_DIR / src.name
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            dst.write_bytes(src.read_bytes())

    rows = make_rows(final, works)
    ids = [r["Row ID"] for r in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate Row IDs: " + str(sorted({i for i in ids if ids.count(i) > 1})))
    by_id = {r["Row ID"]: r for r in rows}

    checks, rechecks = load_kept(out)
    cells = {(r["RIS id"], r["Key"]) for r in rows}
    orphans = sorted(set(checks) - cells) + sorted(set(rechecks) - set(ids))
    if orphans:
        raise SystemExit(f"{len(orphans)} entries you typed no longer have a value to attach to, not overwriting {out.name}: {orphans[:10]}")
    if checks or rechecks:
        shutil.copyfile(out, HANDCHECK / f"{out.stem}.before-last-build.xlsx")
    hand = {r["Row ID"]: hand_for(r, checks.get((r["RIS id"], r["Key"]))) for r in rows}

    wb = Workbook()
    n_checked = sum(1 for h in hand.values() if h)
    global MATCHER
    with ApiClient(base / "cache" / "api") as api:
        if args.final:
            MATCHER = Matcher(api, judged=load_judged(REPO / JUDGE_DIR))
        corrected, tally = build_kg(wb, by_id, hand, kg_records, finals, works, n_checked, len(rows))
    if MATCHER:  # the judges get the sources' unsettled pairs and the KG's together, after the KG comparison (D40)
        src_pairs = base / "unsettled_pairs.json"
        pairs = (json.load(open(src_pairs)) if src_pairs.exists() else {}) | MATCHER.unsettled
        pairs = {k: v for k, v in pairs.items() if k not in MATCHER.judged}
        if write_pending(pairs, REPO / JUDGE_DIR):
            print(f"{len(pairs)} name pairs for the judges ({len(MATCHER.unsettled)} with the KG's value) -> "
                  f"{JUDGE_DIR / 'pending.json'}: run the two equivalence-judge agents, `ris-fill judge-merge`, "
                  "then finalize and this script again")
    refs = build_workflow(wb, rows, checks, finals, works, corrected)
    sample = recheck_rows(rows)
    recheck_row = build_recheck(wb, sample, rechecks, finals, works)
    last = build_stats_data(wb, rows, refs, recheck_row)
    build_stats(wb, rows, last)
    build_rules(wb)
    wb.calculation.fullCalcOnLoad = True
    wb.save(out)
    if args.final:
        (base / "kg_comparison.json").write_text(json.dumps(KG_LOG, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} | papers: {len(finals)} | values: {len(rows)} ({n_checked} checked, {len(checks)} check cells kept) | "
          f"pink papers: {len(corrected)} | KG cells: {tally}")


if __name__ == "__main__":
    main()
