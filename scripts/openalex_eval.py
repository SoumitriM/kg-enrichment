"""OpenAlex as the only source vs the current workflow, on the papers of one finished run (read-only on the run and the KG).

Three datasets, kept apart in output/openalex-eval/:
  kg_dataset.json        the KG values the run compared (from <run>/kg_comparison.json; the KG itself is not queried)
  workflow_dataset.json  the workflow's values and whether each counts as ground truth
  openalex_dataset.json  values from OpenAlex only (work + source records, fetched live with OPENALEX_KEY from .env)
plus openalex_raw/ (the raw OpenAlex answers, no key inside), rows.json (one graded row per value) and
reports/openalex-eval-15papers.xlsx (the tables).

Values are compared with the workflow's own rules (scripts/build_excel.py kg_agrees, the stored equivalence verdicts,
ROR for affiliations). Ground truth = values the workflow accepted. Not ground truth: values still in review, fields
the workflow does not settle, and values whose only source was OpenAlex (grading OpenAlex against them is circular).

  uv run --group reports python scripts/openalex_eval.py [--run output/runs/v2-15papers]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "src")]
import build_excel as bx  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from ris_gaps.fill.agreement import _ids, _title_ratio, agrees  # noqa: E402
from ris_gaps.fill.apis import _norm, openalex_affiliations  # noqa: E402
from ris_gaps.fill.formats import normalize_doi  # noqa: E402
from ris_gaps.fill.http import ApiClient  # noqa: E402
from ris_gaps.fill.v2 import JUDGE_DIR, Matcher, judge_key, load_judged  # noqa: E402

OUT = REPO / "output" / "openalex-eval"
XLSX = REPO / "reports" / "openalex-eval-15papers.xlsx"
LABEL_KEY = {k[2]: k[0] for k in bx.PAPER_KEYS} | {k[2]: k[0] for k in bx.AUTHOR_KEYS}
URL_LABEL = "Landing-page URL"
ORDER = ["Title", "Year", "Authors", "Editors", "DOI", "Venue", "ISSN", "ISBN", "Volume", "Issue", "First page",
         "Last page", "Publisher", "Publisher place", "Language", "Abstract", "Keywords", "Open-access status",
         "Publication type", URL_LABEL, "Author names", "ORCID", "Affiliation at publication"]
SPLIT_KEYS = bx.LIST_KEYS  # truth values of these keys are lists joined with "; "
WHERE = {  # where each column comes from in OpenAlex, or why it is not there
    "Title": "work.title", "Year": "work.publication_year", "Authors": "work.authorships[].author.display_name",
    "Editors": "not in OpenAlex (works list authors only)", "DOI": "work.doi",
    "Venue": "work.primary_location.source.display_name", "ISSN": "source.issn",
    "ISBN": "not in OpenAlex (no ISBN on works or sources)", "Volume": "work.biblio.volume", "Issue": "work.biblio.issue",
    "First page": "work.biblio.first_page", "Last page": "work.biblio.last_page",
    "Publisher": "source.host_organization_name", "Publisher place": "not in OpenAlex (publishers carry a country only)",
    "Language": "work.language", "Abstract": "work.abstract_inverted_index (rebuilt)",
    "Keywords": "work.keywords (OpenAlex-assigned, not the author keywords)", "Open-access status": "work.open_access.oa_status",
    "Publication type": "work.type", URL_LABEL: "work.primary_location.landing_page_url",
    "Author names": "authorship.author.display_name", "ORCID": "authorship.author.orcid",
    "Affiliation at publication": "authorship.affiliations, one text per institution (else institutions[].display_name)",
}


def oa_get(path: str, key: str):
    sep = "&" if "?" in path else "?"
    req = urllib.request.Request(f"https://api.openalex.org/{path}{sep}api_key={key}", headers={"User-Agent": "ris-gaps-eval"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    except Exception as e:  # never print the key
        print(f"  OpenAlex {path}: {str(e).replace(key, '***')}")
        return None


def fetch(rid: str, work: dict, kg_doi: str, key: str, raw_dir: Path) -> dict:
    """The paper's OpenAlex work as OpenAlex alone finds it: by the record's own DOI (KG, else RIS), else by title search.
    Never by a DOI the workflow found through other sources."""
    cached = raw_dir / f"{rid}.json"
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))
    doi = normalize_doi(kg_doi or work.get("ris_doi") or "") or None
    title = work.get("title") or ""
    w, how = None, ""
    if doi:
        w, how = oa_get(f"works/doi:{urllib.parse.quote(doi)}", key), f"DOI {doi} ({'KG' if kg_doi else 'RIS'})"
    if not w:
        hits = (oa_get(f"works?search={urllib.parse.quote(title)}&per-page=5", key) or {}).get("results") or []
        w = next((h for h in hits if _title_ratio(title, h.get("title") or "") >= 0.9), None)
        how = "title search" + ("" if w else ": no result with a matching title")
    src = None
    sid = ((((w or {}).get("primary_location") or {}).get("source")) or {}).get("id")
    if sid:
        src = oa_get(f"sources/{sid.rsplit('/', 1)[-1]}", key)
    rec = {"found_by": how, "work": w, "source": src,
           "workflow_openalex_id": (work.get("match") or {}).get("openalex_id")}
    cached.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec


def abstract(inv: dict | None) -> str | None:
    if not inv:
        return None
    pos = sorted((i, w) for w, idx in inv.items() for i in idx)
    return " ".join(w for _, w in pos)


def oa_values(rec: dict) -> tuple[dict, list[dict], dict]:
    """(paper values, per-author values, content info). None = OpenAlex gives nothing."""
    w, s = rec.get("work") or {}, rec.get("source") or {}
    loc = w.get("primary_location") or {}
    ws = loc.get("source") or {}
    b = w.get("biblio") or {}
    paper = {
        "Title": w.get("title"), "Year": str(w["publication_year"]) if w.get("publication_year") else None,
        "Authors": [a["author"]["display_name"] for a in w.get("authorships") or []] or None, "Editors": None,
        "DOI": w.get("doi"), "Venue": ws.get("display_name"), "ISSN": s.get("issn") or ws.get("issn") or None,
        "ISBN": None, "Volume": b.get("volume"), "Issue": b.get("issue"), "First page": b.get("first_page"),
        "Last page": b.get("last_page"), "Publisher": s.get("host_organization_name") or ws.get("host_organization_name"),
        "Publisher place": None, "Language": w.get("language"), "Abstract": abstract(w.get("abstract_inverted_index")),
        "Keywords": [k["display_name"] for k in w.get("keywords") or []] or None,
        "Open-access status": (w.get("open_access") or {}).get("oa_status"), "Publication type": w.get("type"),
        URL_LABEL: loc.get("landing_page_url"),
    }
    authors = [{"Author names": a["author"].get("display_name"), "ORCID": a["author"].get("orcid"),
                "Affiliation at publication": openalex_affiliations(a)
                or [i["display_name"] for i in a.get("institutions") or []] or None}
               for a in w.get("authorships") or []]
    pdfs = [l.get("pdf_url") for l in [w.get("best_oa_location")] + (w.get("locations") or []) if l and l.get("pdf_url")]
    content = {"openalex_id": w.get("id"), "has_content": w.get("has_content"), "content_urls": w.get("content_urls"),
               "pdf_urls": list(dict.fromkeys(pdfs)), "oa_url": (w.get("open_access") or {}).get("oa_url")}
    return paper, authors, content


def oa_author(authors: list[dict], pos: int, who: str) -> dict:
    """OpenAlex's entry for the RIS author at `pos`: the one with `who`'s surname, else the one at `pos`.
    Name, ORCID and affiliation all belong to the person: RIS order is not always the printed order (46300)."""
    by_pos = authors[pos - 1] if 0 < pos <= len(authors) else {}
    if not who:
        return by_pos
    hits = [i for i, x in enumerate(authors) if x.get("Author names") and bx._same_surname(
        bx.surname(who), bx.surname(x["Author names"]))]
    if not hits:
        return by_pos
    # two people with one surname (Tanja and Alexander Tornede): same first initial, then the nearest position
    initial = bx.given_initial(who) if "," in who or len(who.split()) > 1 else ""  # a bare surname has no initial
    return authors[min(hits, key=lambda i: (bool(initial) and initial != bx.given_initial(authors[i]["Author names"]),
                                            abs(i + 1 - pos)))]


def pdf_text(rid: str, url: str | None, key: str) -> str | None:
    """The text of the PDF OpenAlex hosts (content.openalex.org, 100 credits per download; kept in OUT/openalex_pdfs)."""
    if not url:
        return None
    pdf = OUT / "openalex_pdfs" / f"{rid}.pdf"
    if not pdf.exists():
        pdf.parent.mkdir(parents=True, exist_ok=True)
        try:
            req = urllib.request.Request(f"{url}?api_key={key}", headers={"User-Agent": "ris-gaps-eval"})
            data = urllib.request.urlopen(req, timeout=90).read()
        except Exception as e:
            print(f"  OpenAlex PDF {rid}: {str(e).replace(key, '***')}")
            return None
        if data[:5] != b"%PDF-":
            print(f"  OpenAlex PDF {rid}: not a PDF")
            return None
        pdf.write_bytes(data)
    out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True)
    return out.stdout or None


def printed_in(label: str, truth: str, text: str) -> bool:
    """Is the known true value printed in the text? (a search for the right answer: an upper bound on what a reader finds)"""
    key = LABEL_KEY.get(label, "")
    items = split(truth, key) if key in SPLIT_KEYS else [truth]
    norm, digits = _norm(text), re.sub(r"[^0-9X]", "", text.upper())
    def one(v: str) -> bool:
        if key in ("issn", "isbn", "orcid"):
            d = re.sub(r"[^0-9X]", "", v.upper())
            return bool(d) and d in digits
        if key == "abstract":
            return _norm(v)[:150] in norm
        if label == "Author names":
            return _norm(bx.surname(v)) in norm
        return bool(_norm(v)) and _norm(v) in norm
    return bool(items) and all(one(v) for v in items)


def split(v: str, key: str):
    return [x.strip() for x in v.split("; ") if x.strip()] if key in SPLIT_KEYS else v


def truth_of(r: dict, decided_url: dict | None) -> tuple[str, object, str]:
    """(state, value, note). state: value | absent | unverified | circular | not_produced"""
    if r is None:  # the landing URL is not a KG column: use the workflow's decision directly
        d = decided_url or {}
        if d.get("status", "").startswith("verified"):
            fams = {x["family"] for x in d.get("support") or []}
            return ("circular" if fams == {"openalex"} else "value"), d.get("value"), "workflow decision"
        return "unverified", None, "workflow left it for review"
    corr, wf, out = r["corrected"], r["workflow_value"], r["outcome"]
    if r["state"] == "differs" and corr.startswith("delete") and not wf:
        return "unverified", None, "KG value invalid; the right value is unknown"
    if out == "Needs review":
        if r["state"] == "ok" and not r["kg_has_value"] and not wf:
            return "absent", None, "paper read, value not printed (D29)"
        return "unverified", None, "workflow left it for review"
    if out != "Accepted":
        return "not_produced", None, "the workflow does not settle this field"
    if r["state"] == "differs" and corr.startswith("not on the paper"):
        return "absent", None, "not on the paper"
    value = corr.split("  [source:")[0] if r["state"] == "differs" and not corr.startswith("delete") else wf
    # circular only when OpenAlex was the only source the workflow counted; "[openalex]" with two sources agreeing
    # means RIS's own value plus OpenAlex (the source list leaves RIS out), which is an independent check
    if r["sources"].strip() == "[openalex]" and r["route"].startswith("One source"):
        return "circular", value, "the workflow's only source was OpenAlex"
    return "value", value, r["sources"]


def complete(key: str, truth, oa) -> bool:
    if key in ("issn",):
        return _ids(truth) <= _ids(oa)
    if key == "keywords":
        return {_norm(x) for x in truth} <= {_norm(x) for x in oa}
    if key == bx.AFF:
        return all(any(agrees(key, t, o) or bx.MATCHER(key, t, o) for o in oa) for t in truth)
    return True


def same(key: str, truth, val) -> str:
    """yes | no | unsettled (a name pair neither code nor a stored judge verdict decides)."""
    seen, bx.MATCHER.unsettled = bx.MATCHER.unsettled, {}  # catch this call's unsettled pairs, even ones seen before
    try:
        ok = bx.kg_agrees(key, truth, val)
    except Exception as e:  # a value of an unexpected shape: no equivalence claimed
        print(f"  compare {key}: {e}")
        ok = False
    hit, bx.MATCHER.unsettled = bool(bx.MATCHER.unsettled), seen | bx.MATCHER.unsettled
    if not ok and hit:
        return "unsettled"
    return "yes" if ok else "no"


def strip_venue(v) -> str:
    """A venue without years and bracketed acronyms: '2009 IEEE Congress on Evolutionary Computation' ~ 'IEEE ... (CEC)'."""
    return _norm(re.sub(r"\(.*?\)|\b(19|20)\d\d\b", " ", bx.text(v)))


def grade(label: str, kgv: str, truth: tuple, oa) -> dict:
    key = LABEL_KEY.get(label, "full-text / landing-page url")
    t_state, t_val, t_note = truth[:3]
    has_oa = oa not in (None, "", [])
    has_kg = bool(kgv)
    kg_list = [x.strip() for x in kgv.split("; ") if x.strip()] if has_kg else []
    kg_arg = kg_list if (key in SPLIT_KEYS or len(kg_list) > 1) else (kg_list[0] if kg_list else "")
    tv = split(t_val, key) if isinstance(t_val, str) else t_val
    oa_s = bx.text(oa)
    # OpenAlex against the ground truth
    if not has_oa:
        oa_out = "missing"
    elif t_state == "value":
        m = same(key, tv, oa)
        if m == "no" and key.startswith("venue") and strip_venue(tv) == strip_venue(oa):
            m = "partial"  # the same conference series, without the year the proceedings title carries
        oa_out = ("unverifiable" if m == "unsettled" else "incorrect" if m == "no" else "partial" if m == "partial"
                  else "correct" if complete(key, tv, oa if isinstance(oa, list) else [oa]) else "partial")
    elif t_state == "absent":
        oa_out = "incorrect"  # the paper prints no value, OpenAlex gives one
    else:
        oa_out = "unverifiable"
    fmt = oa_out == "correct" and _norm(oa_s) != _norm(bx.text(t_val))
    # the KG against the ground truth (the run's own comparison)
    if label == URL_LABEL:
        kg_status = "no KG column"
    elif not has_kg:
        kg_status = {"value": "missing", "circular": "missing", "absent": "correctly empty"}.get(t_state, "missing (truth unknown)")
    else:
        kg_status = truth[3] if len(truth) > 3 else "unknown"
    # OpenAlex against the KG value
    oa_vs_kg = None
    if has_kg and has_oa:
        m = same(key, oa if not isinstance(oa, list) or key in SPLIT_KEYS or key == "authors" else oa[0], kg_arg)
        oa_vs_kg = {"yes": "agrees", "no": "differs", "unsettled": "unsettled"}[m]
    return {"label": label, "kg_value": kgv, "truth_state": t_state, "truth_value": bx.text(t_val), "truth_note": t_note,
            "openalex_value": oa_s, "openalex_outcome": oa_out, "format_only_difference": fmt,
            "kg_status": kg_status, "openalex_vs_kg": oa_vs_kg}


def kg_status_of(r: dict) -> str:
    if r["state"] == "ok":
        return "correct"
    if r["state"] == "differs":
        return "incorrect"
    if r["state"] == "not_compared":
        return "not compared"
    return "unknown"


def pct(a: int, b: int) -> str:
    return "N/A" if not b else f"{100 * a / b:.1f}%"


def tables(rows: list[dict]) -> dict[str, list[list]]:
    by = defaultdict(list)
    for r in rows:
        by[r["label"]].append(r)
    labels = [l for l in ORDER if l in by]
    T: dict[str, list[list]] = {}

    def total_row(name, data):
        sums = [sum(x[i] for x in data if isinstance(x[i], int)) if all(isinstance(x[i], int) for x in data) else "" for i in range(len(data[0]))]
        return [name] + sums[1:]

    # 1 coverage
    hdr = ["Column", "Applicable", "KG non-missing", "KG %", "OpenAlex non-missing", "OpenAlex %", "Workflow non-missing (accepted)",
           "Workflow %", "OpenAlex − workflow (pp)", "Workflow has, OpenAlex lacks", "OpenAlex has, workflow lacks"]
    data = []
    for l in labels:
        g = by[l]
        n = len(g)
        kg = sum(bool(r["kg_value"]) for r in g)
        oa = sum(r["openalex_outcome"] != "missing" for r in g)
        wf = sum(r["truth_state"] in ("value", "circular") for r in g)
        data.append([l, n, kg, pct(kg, n), oa, pct(oa, n), wf, pct(wf, n),
                     "N/A" if not n else f"{100 * (oa - wf) / n:+.1f}",
                     sum(r["truth_state"] in ("value", "circular") and r["openalex_outcome"] == "missing" for r in g),
                     sum(r["truth_state"] not in ("value", "circular") and r["openalex_outcome"] != "missing" for r in g)])
    tot = [sum(d[i] for d in data) for i in (1, 2, 4, 6, 9, 10)]
    data.append(["All columns", tot[0], tot[1], pct(tot[1], tot[0]), tot[2], pct(tot[2], tot[0]), tot[3], pct(tot[3], tot[0]),
                 f"{100 * (tot[2] - tot[3]) / tot[0]:+.1f}", tot[4], tot[5]])
    T["1 Coverage"] = [hdr] + data

    # 2 accuracy
    hdr = ["Column", "Applicable", "Correct", "of which format differs only", "Correct but incomplete", "Incorrect / conflicting",
           "Missing", "Unverifiable", "Verifiable (correct+incomplete+incorrect)", "Accuracy % (correct / verifiable)",
           "Correct coverage % (correct / applicable)"]
    data = []
    for l in labels + ["All columns"]:
        g = rows if l == "All columns" else by[l]
        c = Counter(r["openalex_outcome"] for r in g)
        fmt = sum(r["format_only_difference"] for r in g)
        ver = c["correct"] + c["partial"] + c["incorrect"]
        data.append([l, len(g), c["correct"], fmt, c["partial"], c["incorrect"], c["missing"], c["unverifiable"], ver,
                     pct(c["correct"], ver), pct(c["correct"], len(g))])
    T["2 Accuracy"] = [hdr] + data

    # 3 enrichment (KG empty)
    hdr = ["Column", "Missing in KG", "OpenAlex gives a candidate", "OpenAlex fills correctly", "OpenAlex fills incorrectly",
           "Candidate unverifiable", "Still missing with OpenAlex", "Workflow fills (accepted value)",
           "OpenAlex recovery % (correct / missing)", "Workflow recovery % (filled / missing)"]
    data = []
    for l in labels + ["All columns"]:
        g = [r for r in (rows if l == "All columns" else by[l]) if not r["kg_value"] and r["kg_status"] != "no KG column"]
        c = Counter(r["openalex_outcome"] for r in g)
        wf = sum(r["truth_state"] in ("value", "circular") for r in g)
        data.append([l, len(g), len(g) - c["missing"], c["correct"], c["incorrect"] + c["partial"], c["unverifiable"],
                     c["missing"], wf, pct(c["correct"], len(g)), pct(wf, len(g))])
    T["3 Enrichment"] = [hdr] + data

    # 4 correction (KG value wrong)
    hdr = ["Column", "Incorrect in KG", "OpenAlex replaces correctly", "OpenAlex cannot correct", "Workflow corrects",
           "Correct KG values OpenAlex contradicts wrongly", "KG values in conflict needing a manual check",
           "OpenAlex correction % (replaced / incorrect)"]
    data = []
    for l in labels + ["All columns"]:
        g = rows if l == "All columns" else by[l]
        bad = [r for r in g if r["kg_status"] == "incorrect"]
        fixed = sum(r["openalex_outcome"] == "correct" for r in bad)
        wf = sum(r["truth_state"] in ("value", "circular", "absent") or r["truth_note"].startswith("KG value invalid") for r in bad)  # D30: deleted
        contra = sum(r["kg_status"] == "correct" and r["openalex_vs_kg"] == "differs" and r["openalex_outcome"] != "correct" for r in g)
        manual = sum(r["kg_status"] == "unknown" and r["openalex_vs_kg"] in ("differs", "unsettled") for r in g)
        data.append([l, len(bad), fixed, len(bad) - fixed, wf, contra, manual, pct(fixed, len(bad))])
    T["4 Correction"] = [hdr] + data

    # 5 verification of KG values
    cats = ["correctly confirmed", "correctly flagged as incorrect", "incorrectly contradicted", "incorrectly confirmed",
            "not verifiable: OpenAlex has no value", "not judged: KG value has no ground truth", "not judged: name pair unsettled",
            "not judged: ground truth rests on OpenAlex alone"]
    hdr = ["Column", "KG values"] + cats
    data = []
    for l in labels + ["All columns"]:
        g = [r for r in (rows if l == "All columns" else by[l]) if r["kg_value"]]
        c = Counter(r["verification"] for r in g)
        data.append([l, len(g)] + [c[x] for x in cats])
    T["5 Verification"] = [hdr] + data

    # 7 the PDFs OpenAlex hosts: values its metadata lacks (or gets wrong) that the PDF prints
    hdr = ["Column", "Papers with an OpenAlex PDF", "Values missing/wrong in OpenAlex metadata (ground truth known)",
           "Printed in the OpenAlex PDF", "Share % (printed / missing-or-wrong)"]
    data = []
    for l in labels + ["All columns"]:
        g = [r for r in (rows if l == "All columns" else by[l]) if r.get("in_openalex_pdf") is not None]
        found = sum(bool(r["in_openalex_pdf"]) for r in g)
        data.append([l, len({r["ris_id"] for r in g}), len(g), found, pct(found, len(g))])
    T["7 OpenAlex PDFs"] = [hdr] + data
    return T


def verification(r: dict) -> str | None:
    if not r["kg_value"]:
        return None
    if r["openalex_vs_kg"] is None:
        return "not verifiable: OpenAlex has no value"
    if r["truth_state"] == "circular":
        return "not judged: ground truth rests on OpenAlex alone"
    if r["kg_status"] not in ("correct", "incorrect"):
        return "not judged: KG value has no ground truth"
    if r["openalex_vs_kg"] == "unsettled":
        return "not judged: name pair unsettled"
    # OpenAlex's value equals the ground truth: it confirms a correct KG value even when it is more complete
    # ("Oliver Schütze" vs the accepted "Schütze, O"), which the KG comparison alone would call a difference
    agree = r["openalex_vs_kg"] == "agrees" or (r["kg_status"] == "correct" and r["openalex_outcome"] == "correct")
    if r["kg_status"] == "correct":
        return "correctly confirmed" if agree else "incorrectly contradicted"
    return "incorrectly confirmed" if agree else "correctly flagged as incorrect"


def write_xlsx(T: dict, rows: list[dict], overall: list[list], content: list[list], examples: list[list], notes: list[str]):
    wb = Workbook()
    ws = wb.active
    ws.title = "Read me"
    for line in notes:
        ws.append([line])
    ws.column_dimensions["A"].width = 150
    head = PatternFill("solid", fgColor="2F5D8A")

    def sheet(name, data, widths=None):
        s = wb.create_sheet(name)
        for row in data:
            s.append(row)
        for c in s[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), head
            c.alignment = Alignment(wrap_text=True, vertical="center")
        s.row_dimensions[1].height = 48
        for i, col in enumerate(s.columns, start=1):
            s.column_dimensions[col[0].column_letter].width = (widths or {}).get(i, 16 if i > 1 else 26)
        for row in s.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
            if str(row[0].value).startswith("All columns") or str(row[0].value).startswith("Overall"):
                for c in row:
                    c.font = Font(bold=True)
        s.freeze_panes = "B2"
    for name, data in T.items():
        sheet(name, data)
    sheet("6 Overall", overall, {1: 48, 2: 22, 3: 22, 4: 60})
    sheet("Examples", examples, {1: 34, 2: 10, 3: 22, 4: 34, 5: 34, 6: 34, 7: 40})
    sheet("OpenAlex PDFs", content, {1: 10, 2: 34, 3: 26, 4: 40, 5: 40, 6: 40})
    keys = ["ris_id", "author", "label", "kg_value", "kg_status", "openalex_value", "truth_state", "truth_value", "truth_note",
            "openalex_outcome", "format_only_difference", "openalex_vs_kg", "verification", "in_openalex_pdf"]
    sheet("All values", [keys] + [[bx.text(r.get(k)) if not isinstance(r.get(k), (int, float)) or isinstance(r.get(k), bool)
                                    else r.get(k) for k in keys] for r in rows], {4: 40, 6: 40, 8: 40})
    XLSX.parent.mkdir(exist_ok=True)
    wb.save(XLSX)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", default="output/runs/v2-15papers")
    ap.add_argument("--out", default=str(XLSX))
    ap.add_argument("--data", default=str(OUT), help="where the datasets, raw OpenAlex answers and own verdicts go")
    args = ap.parse_args()
    run = REPO / args.run
    globals()["XLSX"], globals()["OUT"] = Path(args.out).resolve(), Path(args.data).resolve()
    env = dict(l.split("=", 1) for l in (REPO / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
    key = (os.environ.get("OPENALEX_KEY") or env.get("OPENALEX_KEY", "")).strip().strip('"')
    if not key:
        sys.exit("OPENALEX_KEY missing in .env")
    comparison = json.loads((run / "kg_comparison.json").read_text(encoding="utf-8"))
    final = json.loads((run / "final_metadata.json").read_text(encoding="utf-8"))
    finals = {p["ris_id"]: p for p in final}
    in_kg = {r["ris_id"] for r in comparison}
    not_in_kg = sorted(set(finals) - in_kg, key=int)
    if not_in_kg:  # the KG has no node for these papers: every KG value is missing (rows made as build_excel does)
        works = {i: json.loads((run / "work" / f"{i}.json").read_text(encoding="utf-8")) for i in not_in_kg}
        by_id = {r["Row ID"]: r for r in bx.make_rows([finals[i] for i in not_in_kg], works)}
        for rid in not_in_kg:
            for fkey, slug, label, kg_field in [k for k in bx.PAPER_KEYS if k[3]]:
                row = by_id.get(f"{rid}|{slug}")
                corr, state = ("", "not_compared") if fkey in bx.NEVER_COMPARED else bx.kg_compare(row, "", {})
                comparison.append(bx._log(rid, label, None, "", corr, state, row))
            for ra in works[rid]["authors"]:
                for label, slug in (("Author names", "name"), ("ORCID", "orcid"), ("Affiliation at publication", "affiliation")):
                    row = by_id.get(f"{rid}|author{ra['position']}|{slug}")
                    corr, state = bx.kg_compare(row, "", {})
                    comparison.append(bx._log(rid, label, ra["position"], "", corr, state, row))
    ids = list(dict.fromkeys(r["ris_id"] for r in comparison))
    raw_dir = OUT / "openalex_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    oa_data, content_rows = {}, [["RIS id", "OpenAlex work", "Found by", "has_content.pdf", "content_urls.pdf", "Free PDF links (pdf_url)"]]
    for rid in ids:
        work = json.loads((run / "work" / f"{rid}.json").read_text(encoding="utf-8"))
        kg_doi = next((r["kg_value"].split("; ")[0] for r in comparison if r["ris_id"] == rid and r["key"] == "DOI"), "")
        rec = fetch(rid, work, kg_doi, key, raw_dir)
        paper, authors, content = oa_values(rec)
        oa_data[rid] = {"found_by": rec["found_by"], "workflow_openalex_id": rec["workflow_openalex_id"], "paper": paper,
                        "authors": authors, "content": content}
        content_rows.append([rid, content["openalex_id"], rec["found_by"], bx.text((content["has_content"] or {}).get("pdf")),
                             bx.text((content["content_urls"] or {}).get("pdf")), "\n".join(content["pdf_urls"]) or "none"])

    rows = []
    with ApiClient(OUT / "cache") as api:
        # the workflow's stored verdicts, plus this evaluation's own (eval_verdicts.json, with reasons; D20/D22)
        own = OUT / "eval_verdicts.json"
        extra = {judge_key(v["field"], v["a"], v["b"]): v["same"] for v in json.loads(own.read_text(encoding="utf-8"))} if own.exists() else {}
        bx.MATCHER = Matcher(api, judged=load_judged(REPO / JUDGE_DIR) | extra)
        names = {(r["ris_id"], r["author"]): r["workflow_value"] or r["kg_value"] for r in comparison if r["key"] == "Author names"}
        for r in comparison:
            label, rid, pos = r["key"], r["ris_id"], r["author"]
            if pos:
                oa = oa_author(oa_data[rid]["authors"], int(pos), names.get((rid, pos), "")).get(label)
            else:
                oa = oa_data[rid]["paper"].get(label)
            t = truth_of(r, None) + (kg_status_of(r),)
            g = grade(label, r["kg_value"], t, oa)
            rows.append({"ris_id": rid, "author": pos} | g)
        for rid in ids:  # landing URL: a workflow field with no KG column
            d = finals[rid]["decisions"].get("full-text / landing-page url")
            g = grade(URL_LABEL, "", truth_of(None, d), oa_data[rid]["paper"].get(URL_LABEL))
            rows.append({"ris_id": rid, "author": None} | g)
        unsettled = dict(bx.MATCHER.unsettled)
    texts = {rid: pdf_text(rid, (oa_data[rid]["content"]["content_urls"] or {}).get("pdf"), key) for rid in ids}
    for r in rows:
        r["verification"] = verification(r)
        t = texts.get(r["ris_id"])
        r["in_openalex_pdf"] = (printed_in(r["label"], r["truth_value"], t) if t and r["truth_state"] == "value"
                                and r["openalex_outcome"] in ("missing", "incorrect", "partial") else None)

    T = tables(rows)
    c = Counter(r["openalex_outcome"] for r in rows)
    n = len(rows)
    wf = sum(r["truth_state"] in ("value", "circular") for r in rows)
    ver = c["correct"] + c["partial"] + c["incorrect"]
    enr, cor = T["3 Enrichment"][-1], T["4 Correction"][-1]
    oa_vals = n - c["missing"]
    overall = [["Measure", "OpenAlex only", "Current workflow", "Denominator / note"],
               ["Values in scope (cells)", n, n, f"{len(ids)} papers × 20 paper columns + {sum(1 for r in rows if r['label'] == 'Author names')} authors × 3 author columns"],
               ["Values given", oa_vals, wf, "workflow: accepted values only"],
               ["Coverage %", pct(oa_vals, n), pct(wf, n), "values given / values in scope"],
               ["Correct (verified against ground truth)", c["correct"], "ground truth", "ground truth = workflow's accepted values"],
               ["Correct but incomplete", c["partial"], "", "multi-value fields"],
               ["Incorrect / conflicting", c["incorrect"], "", ""],
               ["Unverifiable", c["unverifiable"], "", "no ground truth, OpenAlex-only truth, or unsettled name pair"],
               ["Accuracy %", pct(c["correct"], ver), "", "correct / (correct + incomplete + incorrect)"],
               ["Correct coverage %", pct(c["correct"], n), pct(wf, n), "correct / values in scope (workflow: accepted / in scope)"],
               ["Missing KG values recovered", f"{enr[3]} of {enr[1]} ({enr[8]})", f"{enr[7]} of {enr[1]} ({enr[9]})", "KG-empty cells"],
               ["Incorrect KG values corrected", f"{cor[2]} of {cor[1]} ({cor[7]})", f"{cor[4]} of {cor[1]}", "KG cells the run found wrong"],
               ["New errors if OpenAlex were used alone", f"{c['incorrect'] + c['partial']} of {oa_vals} values ({pct(c['incorrect'] + c['partial'], oa_vals)})",
                "", "incorrect or incomplete OpenAlex values / OpenAlex values given"],
               ["Correct KG values OpenAlex would overwrite wrongly", cor[5], "", ""],
               ["Values OpenAlex gives that the workflow does not settle", T["1 Coverage"][-1][10], "", "cannot be graded"],
               ["Missing/wrong in OpenAlex metadata but printed in an OpenAlex-hosted PDF", f"{T['7 OpenAlex PDFs'][-1][3]} of {T['7 OpenAlex PDFs'][-1][2]}",
                "", f"{sum(1 for x in texts.values() if x)} papers with an OpenAlex PDF; a text search for the known value (upper bound)"],
               ["Correct coverage if OpenAlex PDFs were read perfectly", pct(c["correct"] + T["7 OpenAlex PDFs"][-1][3], n), pct(wf, n),
                "(correct + printed in OpenAlex PDF) / values in scope"]]

    examples = [["Case", "RIS id", "Field", "KG value", "OpenAlex value", "Ground truth", "Outcome"]]

    def pick(case, cond, k=3):
        for r in [r for r in rows if cond(r)][:k]:
            examples.append([case, r["ris_id"], r["label"] + (f" (author {r['author']})" if r["author"] else ""),
                             r["kg_value"][:300], r["openalex_value"][:300], r["truth_value"][:300] or r["truth_state"],
                             r["openalex_outcome"] + ("; format differs only" if r["format_only_difference"] else "")])
    pick("OpenAlex fills a missing KG value", lambda r: not r["kg_value"] and r["kg_status"] != "no KG column" and r["openalex_outcome"] == "correct")
    pick("OpenAlex corrects a wrong KG value", lambda r: r["kg_status"] == "incorrect" and r["openalex_outcome"] == "correct")
    pick("OpenAlex wrong", lambda r: r["openalex_outcome"] == "incorrect", 6)
    pick("OpenAlex incomplete", lambda r: r["openalex_outcome"] == "partial", 4)
    pick("OpenAlex gives what the workflow does not settle", lambda r: r["truth_state"] in ("not_produced", "unverified") and r["openalex_outcome"] != "missing", 4)
    pick("Workflow has it, OpenAlex does not", lambda r: r["truth_state"] == "value" and r["openalex_outcome"] == "missing", 6)
    pick("Still needs a manual check", lambda r: r["openalex_outcome"] == "unverifiable" and r["truth_state"] == "unverified", 4)
    pick("Name pair no rule settles", lambda r: r["openalex_outcome"] == "unverifiable" and r["truth_state"] == "value", 4)

    notes = [
        f"OpenAlex as the only source vs the current workflow: {len(ids)} papers of {args.run}. Built by scripts/openalex_eval.py.",
        f"Papers with no node in the KG (every KG value counts as missing): {', '.join(not_in_kg) or 'none'}.",
        "",
        "Datasets (output/openalex-eval/): kg_dataset.json (KG values as the run read them; the KG is not queried or changed),",
        "workflow_dataset.json (the workflow's values and their ground-truth state), openalex_dataset.json (OpenAlex only),",
        "openalex_raw/ (raw OpenAlex answers), rows.json (every graded value).",
        "",
        "Ground truth = values the workflow accepted (sources agreeing, or the paper's PDF). None of them has been hand checked yet.",
        "Not ground truth: values left for review; fields the workflow does not settle (language, publication type, most editors,",
        "publisher place); values whose only source was OpenAlex (grading OpenAlex against them would be circular).",
        "A value the paper is known not to print (D29) is ground truth 'absent': an OpenAlex value there counts as incorrect.",
        "",
        "Comparison: the workflow's own rules (scripts/build_excel.py kg_agrees): DOI forms, ISSN/ISBN digits, ORCID forms, names by",
        "surname (+ initial), titles by similarity, venues/publishers/affiliations by code, ROR and the stored equivalence verdicts.",
        "Name pairs none of these settles are counted unverifiable (not correct). 'Format differs only' = equivalent but not identical text.",
        "Multi-value fields: Authors must list the same people; ISSN, keywords and affiliations are 'correct but incomplete' when OpenAlex",
        "has only part of the true set.",
        "",
        "Percentages: Coverage = values given / applicable; Accuracy = correct / (correct + incomplete + incorrect);",
        "Correct coverage = correct / applicable; Recovery = correctly filled / KG-empty; Correction = correctly replaced / KG-incorrect.",
        "Applicable = every cell (15 per paper column, 41 per author column). N/A where the denominator is 0.",
        "",
        "OpenAlex PDFs: see sheet 'OpenAlex PDFs'. Where OpenAlex has no PDF, nothing was extracted from documents.",
        "Unsettled name pairs (not sent to the judges, to leave output/equivalence unchanged): " + str(len(unsettled)),
    ]
    write_xlsx(T, rows, overall, content_rows, examples, notes)

    dump = lambda name, data: (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    dump("kg_dataset.json", [{k: r[k] for k in ("ris_id", "key", "author", "kg_value")} for r in comparison])
    dump("workflow_dataset.json", [{k: r[k] for k in ("ris_id", "label", "author", "truth_state", "truth_value", "truth_note")} for r in rows])
    dump("openalex_dataset.json", oa_data)
    dump("rows.json", rows)
    dump("tables.json", T | {"6 Overall": overall})
    dump("unsettled_pairs.json", unsettled)
    print(f"{n} values graded -> {XLSX.relative_to(REPO)}; datasets in {OUT.relative_to(REPO)}")
    for row in overall[1:]:
        print("  " + " | ".join(str(x) for x in row[:3]))


if __name__ == "__main__":
    main()
