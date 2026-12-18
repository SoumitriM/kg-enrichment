"""Precision, recall and accuracy of the workflow's three checkers, against automatic references (no hand labels):

  1 code PDF check (v2.pdf_confirms)  vs  a blind read: one model call per paper that copies every field from the
    PDF text (pages 1-2) without seeing any source's value. Unit: one source value of one field; code says
    "printed" or not, the blind read says whether the paper prints that value.
  2 vor-checker agent (<run>/results)  vs  the same blind read, on the agent's own answers from the PDF.
  4 code + vor-checker together: the value each column ended with from the paper, vs the same blind read.
  5 OpenAlex alone (the openalex_eval.py dataset) vs the same blind read.
  3 equivalence judges A and B  vs  the 24 known-answer pairs (tests/fixtures/equivalence_calibration.json), plus
    how often A and B agree (Cohen's kappa) on every stored pair.

These are agreement rates with another reader, not true accuracy: the blind read can be wrong too. Disagreements
are listed in the JSON so they can be looked at.

  uv run --with pymupdf --group reports python scripts/component_stats.py [--run output/runs/v2-15papers]
      [--model opus] [--parallel 3] [--no-read]   # --no-read: use only blind reads already made
Writes <run>/blind_read/<id>.json (+ .usage.json) and <run>/component_stats.json; never changes the run.
"""
import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import vor_single_call as vsc  # noqa: E402
from build_excel import surname, text as bx_text  # noqa: E402
from ris_gaps.fill.agreement import AFFILIATION, _as_list, _title_ratio, affiliation_fits, agrees, name_fits, same_author_list  # noqa: E402
from ris_gaps.fill.apis import _norm  # noqa: E402
from ris_gaps.fill.tiebreak import _pdf_text  # noqa: E402
from ris_gaps.fill.agreement import AGREED, AGREED_VOR, BY_VOR  # noqa: E402
from ris_gaps.fill.v2 import (CALIBRATION, COPY_FIELDS, JUDGE_DIR, PAPER_VETO, VENUE, judge_key, pdf_confirms,  # noqa: E402
                              pdf_keywords, pdf_pages_text)

FIRST, LAST = "first page (or article number)", "last page (or article number)"
COUNTED = ("ris", "crossref", "openalex", "orcid")
PAPER_STATUSES = (BY_VOR, AGREED_VOR, PAPER_VETO)
BLIND = """You read the first two pages of a scientific paper (the user message, extracted PDF text) and copy what the
paper itself prints. Copy exactly as printed: no normalising, no guessing, nothing from memory. A value the text does
not print is null (or [] for lists). Fields:
- title; doi; venue = the full journal / proceedings / book title (not the series, e.g. not "Lecture Notes in
  Computer Science", and not an acronym unless that is all it prints); volume; issue; first_page; last_page (from the
  printed page range or citation line, never the PDF's own page counter); publisher; publisher_place; issn and isbn
  (every one printed); keywords (the author keywords list only); abstract (in full).
- year: the publication year in the citation line or footer ("Metrika (2006) 63", "pp. 825-836, 2008",
  "VOL. 30, NO. 4, AUGUST 2026", "$25.00 (c) 2009 IEEE"); null if only a copyright, received or online date is printed.
- authors: in printed order; name exactly as printed ("B. Naujoks" stays "B. Naujoks"); affiliations = the
  affiliation(s) printed for that author, each one as a single string; orcid if printed for that author."""
S = {"type": ["string", "null"]}
L = {"type": "array", "items": {"type": "string"}}
SCHEMA = {"type": "object", "required": ["title", "year", "authors"], "properties": {
    **{k: S for k in ("title", "year", "doi", "venue", "volume", "issue", "first_page", "last_page", "publisher",
                      "publisher_place", "abstract")},
    "issn": L, "isbn": L, "keywords": L,
    "authors": {"type": "array", "items": {"type": "object", "required": ["name"], "properties": {
        "name": {"type": "string"}, "affiliations": L, "orcid": S}}}}}
SIMPLE = {"title": "title", "year": "year", "doi": "doi", VENUE: "venue", "volume": "volume", "issue": "issue",
          FIRST: "first_page", LAST: "last_page", "publisher": "publisher", "publisher place": "publisher_place",
          "issn": "issn", "isbn": "isbn", "keywords": "keywords", "abstract": "abstract"}


UMLAUT = re.compile(r"(?<=[A-Za-z])['\"¨]([aou])")  # PDF text layers write "Würtz" as "W'urtz" or "W\"urtz"


def fix_umlauts(v):
    """The blind read copies the PDF's text layer, umlaut defects included; "d'Ascq" (uppercase) stays."""
    if isinstance(v, str):
        return UMLAUT.sub(lambda m: {"a": "ä", "o": "ö", "u": "ü"}[m.group(1)], v)
    if isinstance(v, list):
        return [fix_umlauts(x) for x in v]
    return v


def blind_value(read: dict, field: str, pos: int | None, name: str | None = None):
    return fix_umlauts(_blind_value(read, field, pos, name))


def _blind_value(read: dict, field: str, pos: int | None, name: str | None = None):
    if field in SIMPLE:
        return read.get(SIMPLE[field])
    if field in ("authors", "name"):
        return [a["name"] for a in read.get("authors") or []]
    authors = read.get("authors") or []
    # by surname first: RIS can list the authors in another order than the paper (54450)
    last = set(_norm(surname(name)).split()) if name else set()
    hits = [b for b in authors if last and last <= set(name_tokens(b.get("name") or ""))]
    a = hits[0] if len(hits) == 1 else None  # two authors with that surname: fall back to the position
    if a is None:
        a = authors[pos - 1] if pos and pos <= len(authors) else {}
    return {AFFILIATION: a.get("affiliations"), "orcid": a.get("orcid")}.get(field)


def name_tokens(n: str) -> list[str]:
    """'Seiler, Moritz V.' and 'Moritz V. Seiler' -> ['moritz', 'v', 'seiler']"""
    n = str(n)
    if "," in n:
        last, first = n.split(",", 1)
        n = f"{first} {last}"
    return _norm(n).split()


UNLINKED: set = set()  # filled in main() from the run's cached OpenAlex answers (D62)


def human_marks(path: Path = ROOT / "output" / "audit" / "openalex_marks.json") -> dict:
    """{(ris_id, author position or 0, field): "right" / "wrong"}: the user's marks on OpenAlex's value on the audit page
    (D66). A mark decides OpenAlex's cell, whatever the comparison says; the workflow's cells stay as compared."""
    marks = json.loads(path.read_text(encoding="utf-8"))["marks"] if path.exists() else []
    return {(m["ris_id"], int(m["pos"]), m["field"]): m["openalex"] for m in marks}


HUMAN = human_marks()


def printed(field: str, value, blind) -> bool:
    """Does the paper (as the blind read copied it) print this value? Stricter than agrees() where agrees() allows
    a part of the name (venue short forms, any shared organisation word), so the reference doesn't share the
    weakness being measured."""
    if blind in (None, "", []) or value in (None, "", []):
        return False
    if field == "name":  # anywhere in the author list: RIS order is not always the printed order (46300)
        return any(name_fits(str(value), str(b)) for b in _as_list(blind))  # order, initials, middle names (D59)
    if field == "authors":
        return same_author_list(value, blind)  # D61
    if field == "title":
        return _title_ratio(re.sub(r"<[^>]+>", "", str(value)), str(blind)) >= 0.95  # Crossref's <i> markup
    if field == VENUE:  # without bracketed acronyms: "... Computation (CEC 2009)"
        strip = lambda v: re.sub(r"\(.*?\)", " ", " ".join(map(str, _as_list(v))))
        return _title_ratio(strip(value), strip(blind)) >= 0.95
    if field == AFFILIATION:  # every value string is one of the printed affiliations (sources join several with "; ")
        vals = [x for v in _as_list(value) for x in str(v).split("; ")]
        vals = [v for v in vals if v not in UNLINKED] or vals  # D62: OpenAlex's team texts without an institution link
        every = "; ".join(map(str, _as_list(blind)))  # one OpenAlex text can join two printed affiliations (61918)
        return all(any(_title_ratio(v, str(b)) >= 0.9 or affiliation_fits(v, str(b)) for b in _as_list(blind))
                   or affiliation_fits(v, every) for v in vals)
    if field in ("volume", "issue", FIRST, LAST):  # "LNCS, volume 12195" = "12195"
        num = lambda v: (re.findall(r"[0-9]+[a-z]?", str(v).lower()) or [""])[-1]
        return num(value) == num(blind)
    if field == "publisher place":
        return _norm(str(value)) in _norm(str(blind)) or _norm(str(blind)) in _norm(str(value))
    if field in ("doi", "issn", "isbn", "orcid", "publisher", "keywords", "abstract"):
        return agrees(field, value, blind)
    return _norm(" ".join(map(str, _as_list(value)))) == _norm(" ".join(map(str, _as_list(blind))))


def wilson(k: int, n: int) -> str:
    if not n:
        return "n/a"
    p, z = k / n, 1.96
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{100 * p:.1f}% [{100 * (c - h):.0f}-{100 * (c + h):.0f}]"


def scores(c: Counter) -> dict:
    """With c["cells"] (every cell counted once): precision = right / values given (unverified ones count against),
    recall = right / cells with a known answer, accuracy = (right + correctly empty) / all cells.
    A wrong value is counted as fp and as fn (it also misses the right one)."""
    tp, fp, fn, tn, un = c["tp"], c["fp"], c["fn"], c["tn"], c["unverified"]
    f1 = 2 * tp / (2 * tp + fp + un + fn) if tp else 0.0
    n = c["cells"] or tp + fp + fn + tn
    return {"n": n, "tp": tp, "fp": fp, "fn": fn, "tn": tn, **({"unverified": un} if un else {}),
            "precision": wilson(tp, tp + fp + un), "recall": wilson(tp, tp + fn),
            "accuracy": wilson(tp + tn, n if c["cells"] else tp + fp + fn + tn), "f1": f"{f1:.3f}"}


def table(title: str, by: dict[str, Counter], note: str) -> None:
    print(f"\n{title}\n  ({note})")
    print(f"  {'field':38} {'n':>5} {'can\'t':>4} {'TP':>5} {'FP':>4} {'FN':>4} {'TN':>4}  {'precision [95% CI]':20} {'recall':20} {'accuracy':20} F1")
    for f in sorted(by, key=lambda f: (f == "ALL", f)):
        s = scores(by[f])
        print(f"  {f[:38]:38} {s['n']:>5} {s.get('cant_check', ''):>4} {s['tp']:>5} {s['fp']:>4} {s['fn']:>4} {s['tn']:>4}  {s['precision']:20} "
              f"{s['recall']:20} {s['accuracy']:20} {s['f1']}")


def full_text(pdf: Path) -> str | None:
    """Every page's text: some papers print the affiliations at the end (65374, page 9 of 9)."""
    import pymupdf
    try:
        doc = pymupdf.open(str(pdf))
        return "\n".join(page.get_text() for page in doc)
    except Exception:
        return None


flat = lambda t: _norm(t or "").replace(" ", "")  # also joins lines and undoes "Neuro- and"
# names an institution, as a word: "Hochschulen" in a sentence of the paper's text (51256) is no affiliation
INSTITUTION = re.compile(r"universit|institut|\bhochschule\b|\bcollege\b|\bschool\b|laborator|\bhospital|klinik|clinic|"
                         r"\bcent(er|re)\b|zentrum|department|\bfacult|fakultat|academ|akadem|\bgmbh\b|\bdivision\b|research|"
                         r"foundation|stiftung|ministr|agency|corporation|observator|museum|\binc\b|\bltd\b")


def printed_anywhere(value, full_flat: str | None) -> bool:
    """D71: every affiliation of the value is in the PDF's text, ignoring spaces, line breaks and punctuation; each at
    least 20 letters (a bare "Paderborn University" from a footer doesn't count) and naming an institution."""
    vals = [str(v) for v in _as_list(value)]
    return bool(full_flat and vals) and all(len(flat(v)) >= 20 and flat(v) in full_flat and INSTITUTION.search(_norm(v))
                                            for v in vals)


def candidates(d: dict) -> list[tuple[str, object]]:
    """(family, value) of every counted source's value of one field."""
    out = [(s.get("family"), s.get("value")) for s in d.get("support") or []]
    out += [(f, a.get("value")) for a in d.get("alternatives") or [] for f in a.get("families") or []]
    seen, res = set(), []
    for f, v in out:
        k = (f, json.dumps(v, sort_keys=True, ensure_ascii=False))
        if f in COUNTED and v not in (None, "", []) and k not in seen:
            seen.add(k)
            res.append((f, v))
    return res


def page_pairs(p: dict) -> list[tuple]:
    """(first, last) per source, as prepare builds them for pdf_confirms."""
    by = defaultdict(dict)
    for part in ("decisions", "ris_checks"):
        for fld in (FIRST, LAST):
            for f, v in candidates(p[part].get(fld) or {}):
                by[f][fld] = v
    return [(x.get(FIRST), x.get(LAST)) for x in by.values()]


def blind_reads(run: Path, papers: dict, model: str, parallel: int, read: bool) -> dict:
    out = run / "blind_read"
    out.mkdir(exist_ok=True)
    todo = [r for r, x in papers.items() if not (out / f"{r}.json").exists()]
    if read and todo:
        def one(rid):
            res = vsc.call(papers[rid]["pages"], model, BLIND, SCHEMA)
            (out / f"{rid}.json").write_text(json.dumps(res["structured_output"], ensure_ascii=False, indent=1), encoding="utf-8")
            (out / f"{rid}.usage.json").write_text(json.dumps({k: res.get(k) for k in ("total_cost_usd", "usage", "duration_ms")}), encoding="utf-8")
            print(f"  blind read {rid}: ${res.get('total_cost_usd', 0):.3f}")
        one(todo[0])  # warm the prompt cache before the parallel calls
        with ThreadPoolExecutor(parallel) as pool:
            for f in [pool.submit(one, r) for r in todo[1:]]:
                try:
                    f.result()
                except Exception as e:  # one failed paper doesn't stop the rest
                    print(f"  blind read failed: {e}")
    return {r: json.loads((out / f"{r}.json").read_text(encoding="utf-8")) for r in papers if (out / f"{r}.json").exists()}


def code_check(papers: dict, reads: dict) -> tuple[dict, list]:
    by, diffs = defaultdict(Counter), []
    for rid, x in papers.items():
        if rid not in reads:
            continue
        p, pages = x["final"], page_pairs(x["final"])
        for part in ("decisions", "ris_checks"):
            for key, d in p[part].items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                pos = int(key[6:key.index(":")]) if key.startswith("author") and ":" in key else None
                if field not in SIMPLE and field not in ("authors", "name", AFFILIATION, "orcid") or field == "keywords":
                    continue  # keywords: found by pdf_keywords below; others: no text check
                if x["kind"] != "publisher" and field not in COPY_FIELDS:
                    continue  # a free copy is only searched for these
                blind = blind_value(reads[rid], field, pos, d.get("author_name"))
                for fam, v in candidates(d):
                    code, ref = pdf_confirms(field, v, x["text"], pages), printed(field, v, blind)
                    cell = "tp" if code and ref else "fp" if code else "fn" if ref else "tn"
                    by[field][cell] += 1
                    by["ALL"][cell] += 1
                    if cell in ("fp", "fn"):
                        diffs.append({"ris_id": rid, "key": key, "source": fam, "value": v, "code": code, "blind_read": blind,
                                      "case": "code confirmed, blind read differs" if code else "printed, code missed it"})
        if x["kind"] == "publisher" or "keywords" in COPY_FIELDS:  # the keywords list code reads (pdf_keywords)
            kw, blind = pdf_keywords(x["text"]), reads[rid].get("keywords")
            cell = ("tp" if printed("keywords", kw, blind) else "fp") if kw else ("fn" if blind else "tn")
            by["keywords"][cell] += 1
            by["ALL"][cell] += 1
            if cell in ("fp", "fn"):
                diffs.append({"ris_id": rid, "key": "keywords", "source": "pdf_keywords", "value": kw, "code": bool(kw), "blind_read": blind})
    return by, diffs


def paper_stage(papers: dict, reads: dict) -> tuple[dict, list]:
    """Code + vor-checker together: the value each column ended with from the paper (status by_vor / with_vor /
    paper_veto, found by code or read by the agent) vs the blind read. No paper value = the stage found nothing."""
    by, diffs = defaultdict(Counter), []
    for rid, x in papers.items():
        if rid not in reads:
            continue
        for part in ("decisions", "ris_checks"):
            for key, d in x["final"][part].items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                pos = int(key[6:key.index(":")]) if re.match(r"author\d+:", key) else None
                if field not in SIMPLE and field not in ("authors", "name", AFFILIATION, "orcid"):
                    continue
                if x["kind"] != "publisher" and field not in COPY_FIELDS:
                    continue
                val = d.get("value") if d.get("status") in PAPER_STATUSES else None
                blind = blind_value(reads[rid], field, pos, d.get("author_name"))
                has_b = blind not in (None, "", [])
                cell = ("tp" if printed(field, val, blind) else "fp") if val not in (None, "", []) else ("fn" if has_b else "tn")
                for c in [cell] + (["fn"] if cell == "fp" and has_b else []):
                    by[field][c] += 1
                    by["ALL"][c] += 1
                if cell in ("fp", "fn"):
                    diffs.append({"ris_id": rid, "key": key, "status": d.get("status"), "paper_value": val, "blind_read": blind})
    return by, diffs


OA_COLUMNS = {"Title": "title", "Year": "year", "DOI": "doi", "Venue": VENUE, "ISSN": "issn", "ISBN": "isbn",
              "Volume": "volume", "Issue": "issue", "First page": FIRST, "Last page": LAST, "Publisher": "publisher",
              "Publisher place": "publisher place", "Abstract": "abstract", "Keywords": "keywords", "Authors": "authors"}


def openalex_check(papers: dict, reads: dict, dataset: Path) -> tuple[dict, list]:
    """OpenAlex alone (scripts/openalex_eval.py's openalex_dataset.json) vs the blind read, per column. Per-author
    columns pair OpenAlex's author with the printed one by surname (RIS / OpenAlex order is not always printed order)."""
    oa_all = json.loads(dataset.read_text(encoding="utf-8"))
    by, diffs = defaultdict(Counter), []

    def add(rid, field, key, val, blind):
        has_b, has_v = blind not in (None, "", []), val not in (None, "", [])
        if has_v and not has_b:  # OpenAlex claims a value, not that it is printed: the PDF can't check it
            by[field]["cant_check"] += 1
            by["ALL"]["cant_check"] += 1
            return
        cell = ("tp" if printed(field, val, blind) else "fp") if has_v else ("fn" if has_b else "tn")
        for c in [cell] + (["fn"] if cell == "fp" else []):
            by[field][c] += 1
            by["ALL"][c] += 1
        if cell in ("fp", "fn"):
            diffs.append({"ris_id": rid, "key": key, "openalex": val, "blind_read": blind})

    for rid, x in papers.items():
        if rid not in reads or rid not in oa_all:
            continue
        ok = lambda f: x["kind"] == "publisher" or f in COPY_FIELDS  # a free copy only shows these
        oa, read = oa_all[rid], reads[rid]
        for label, field in OA_COLUMNS.items():
            if ok(field):
                add(rid, field, label, oa["paper"].get(label), blind_value(read, field, None))
        printed_authors = read.get("authors") or []
        used = set()
        for a in oa["authors"]:
            hit = next((i for i, b in enumerate(printed_authors) if i not in used
                        and _norm(surname(a.get("Author names") or "")) == _norm(surname(b["name"]))), None)
            b = printed_authors[hit] if hit is not None else {}
            if hit is not None:
                used.add(hit)
            if ok("name"):
                add(rid, "name", "Author names", a.get("Author names"), [b["name"]] if b else None)
            if ok(AFFILIATION):
                add(rid, AFFILIATION, "Affiliation", a.get("Affiliation at publication"), b.get("affiliations"))
            if ok("orcid"):
                add(rid, "orcid", "ORCID", a.get("ORCID"), b.get("orcid"))
        for i, b in enumerate(printed_authors):  # printed authors OpenAlex doesn't list
            if i not in used and ok("name"):
                add(rid, "name", "Author names", None, [b["name"]])
    return by, diffs


def agent_check(run: Path, papers: dict, reads: dict) -> tuple[dict, list, Counter]:
    """Each value the agent took from the PDF (or said is not printed) vs the blind read of the same PDF."""
    by, diffs, other = defaultdict(Counter), [], Counter()
    for rid in reads:
        f = run / "results" / f"{rid}.vor.json"
        if not f.exists():
            continue
        vor = json.loads(f.read_text(encoding="utf-8"))
        items = [(k, v.get("value"), v.get("source_type")) for k, v in (vor.get("values") or {}).items()]
        items += [(k, None, "paper_pdf") for k in vor.get("not_found") or {}]
        for key, val, src in items:
            field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
            pos = int(key[6:key.index(":")]) if re.match(r"author\d+:", key) else None
            if field not in SIMPLE and field not in ("authors", "name", AFFILIATION, "orcid"):
                other["field without a blind-read value (open access, URL, editors, ...)"] += 1
                continue
            if src != "paper_pdf":
                other[f"answered from {src}, not the PDF"] += 1
                continue
            fin = papers[rid]["final"] if rid in papers else {}
            who = ((fin.get("decisions") or {}).get(key) or (fin.get("ris_checks") or {}).get(key) or {}).get("author_name")
            blind = blind_value(reads[rid], field, pos, who)
            has_b = blind not in (None, "", [])
            if val in (None, "", []):
                cell = "fn" if has_b else "tn"  # agent: not printed
            else:
                cell = "tp" if printed(field, val, blind) else "fp"
            if cell == "fp" and has_b:
                by[field]["fn"] += 1  # a wrong value also misses the right one
                by["ALL"]["fn"] += 1
            by[field][cell] += 1
            by["ALL"][cell] += 1
            if cell in ("fp", "fn"):
                diffs.append({"ris_id": rid, "key": key, "agent": val, "blind_read": blind})
    return by, diffs, other


def judge_check() -> dict:
    """Per field: each judge vs the known-answer pairs, and judge A vs judge B on every stored pair."""
    VERDICT = {"same": True, "different": False}
    cal = {judge_key(c["field"], c["a"], c["b"]): c["same"] for c in json.loads(CALIBRATION.read_text(encoding="utf-8"))}
    pend = json.loads((JUDGE_DIR / "pending.json").read_text(encoding="utf-8"))["pairs"]
    out = {}
    for j in "ab":
        v = json.loads((JUDGE_DIR / f"judge-{j}.json").read_text(encoding="utf-8")).get("verdicts") or {}
        by = defaultdict(Counter)
        for p in pend:
            if p["key"] not in cal:
                continue
            got = VERDICT.get((v.get(p["id"]) or {}).get("verdict"))  # positive = "same"
            c = "unsure" if got is None else ("t" if got == cal[p["key"]] else "f") + ("p" if got else "n")
            by[p["field"]][c] += 1
            by["ALL"][c] += 1
        out[f"judge {j.upper()} vs the {len(cal)} known-answer pairs"] = {
            f: scores(c) | {"unsure": c["unsure"]} for f, c in by.items()}
    stored = json.loads((JUDGE_DIR / "verdicts.json").read_text(encoding="utf-8"))
    groups = defaultdict(list)
    for r in stored:
        groups[r["field"]].append((VERDICT.get(r.get("judge_a")), VERDICT.get(r.get("judge_b"))))
    groups["ALL"] = [x for f in list(groups) for x in groups[f]]
    ab = {}
    for f, pairs in groups.items():
        both = [(x, y) for x, y in pairs if x is not None and y is not None]
        agree = sum(x == y for x, y in both)
        pa, pb = (sum(t[i] for t in both) / len(both) if both else 0 for i in (0, 1))
        pe = pa * pb + (1 - pa) * (1 - pb)
        kappa = (agree / len(both) - pe) / (1 - pe) if both and pe < 1 else float("nan")
        ab[f] = {"pairs": len(pairs), "both answered": len(both), "agree": wilson(agree, len(both)),
                 "cohen_kappa": f"{kappa:.2f}", "A unsure": sum(x is None for x, _ in pairs),
                 "B unsure": sum(y is None for _, y in pairs)}
    out[f"judge A vs judge B on {len(stored)} stored pairs"] = ab
    return out


def springer_venue(rid: str) -> str | None:
    """Springer's own book / journal title for a Springer paper (output/springer/raw, saved from the Meta API)."""
    f = ROOT / "output" / "springer" / "raw" / f"{rid}.json"
    recs = json.loads(f.read_text(encoding="utf-8")).get("records") if f.exists() else None
    return (recs or [{}])[0].get("publicationName")


def same_units(run: Path, papers: dict, reads: dict, dataset: Path) -> dict[str, dict]:
    """Every method on the same cells: each column of each paper (each author for name / affiliation / ORCID), as
    the run's decisions list them. A method's answer for a cell: code = a source value it found printed (keywords:
    pdf_keywords); vor-checker = its value from the PDF (nothing if it wasn't asked); code + vor-checker = the
    value the paper stage ended with; OpenAlex = its value. OpenAlex values the paper doesn't print can't be checked."""
    oa_all = json.loads(dataset.read_text(encoding="utf-8")) if dataset.exists() else {}
    by = {m: defaultdict(Counter) for m in ("Code PDF check", "vor-checker", "Code + vor-checker",
                                            "Paper + agreement", "All accepted (workflow)", "OpenAlex alone")}
    alt_diffs, oa_wrong, oa_unverified, wf_wrong, all_cells = [], [], [], [], []
    oc_file = run / "orcid_check.json"
    orcid_ok = json.loads(oc_file.read_text(encoding="utf-8")) if oc_file.exists() else {}
    for rid, x in papers.items():
        if rid not in reads:
            continue
        f = run / "results" / f"{rid}.vor.json"
        vor = json.loads(f.read_text(encoding="utf-8")).get("values") or {} if f.exists() else {}
        oa = oa_all.get(rid) or {"paper": {}, "authors": []}
        pages = page_pairs(x["final"])
        for part in ("decisions", "ris_checks"):
            for key, d in x["final"][part].items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                pos = int(key[6:key.index(":")]) if re.match(r"author\d+:", key) else None
                if field not in SIMPLE and field not in ("authors", "name", AFFILIATION, "orcid"):
                    continue
                if x["kind"] != "publisher" and field not in COPY_FIELDS:
                    continue
                blind = blind_value(reads[rid], field, pos, d.get("author_name"))
                if field == VENUE and (sp_venue := springer_venue(rid)):
                    blind = sp_venue  # pages 1-2 print only "EMO 2023"; Springer names the book (D20, D52)
                if field == "keywords":
                    code = pdf_keywords(x["text"])
                else:
                    code = next((v for _, v in candidates(d) if pdf_confirms(field, v, x["text"], pages)), None)
                v = vor.get(key) or {}
                agent = v.get("value") if v.get("source_type") == "paper_pdf" else None
                stage = d.get("value") if d.get("status") in PAPER_STATUSES else None
                label = next((lb for lb, fl in OA_COLUMNS.items() if fl == field), None)
                if pos:
                    who = _norm(surname(d.get("author_name") or bx_text(d.get("value")) or ""))
                    hit = next((a for a in oa["authors"] if who and _norm(surname(a.get("Author names") or "")) == who), {})
                    oav = hit.get({"name": "Author names", AFFILIATION: "Affiliation at publication", "orcid": "ORCID"}[field])
                else:
                    oav = oa["paper"].get(label) if label else None
                if rid not in oa_all:  # not in the OpenAlex evaluation: OpenAlex's value as the run fetched it
                    oav = next((v for f, v in candidates(d) if f == "openalex"), None)
                has_b = blind not in (None, "", [])
                ref = next((v for fam in ("crossref", "ris") for f2, v in candidates(d) if f2 == fam), None)
                rule = "paper" if has_b else "Crossref, else RIS (the paper doesn't print it)" if ref is not None else None
                # D71: an affiliation pages 1-2 don't print can be printed further on: code finds a value there, whole lines
                in_pdf = lambda v: field == AFFILIATION and not has_b and printed_anywhere(v, x.get("full_flat"))
                printed_later = next((v for _, v in candidates(d) if in_pdf(v)), None)
                if printed_later is not None:
                    rule = "paper, beyond pages 1-2 (code found it printed)"
                if field == "orcid" and ref is None and (oc := orcid_ok.get(f"{rid}|{pos}")) and oc["verdict"] != "unknown":
                    # the name on the person's ORCID record (scripts/orcid_check.py): right = that ORCID; wrong = never
                    ref = oc["orcid"] if oc["verdict"] == "right" else f"not {oc['orcid']}"
                    rule = "ORCID record"
                agreed = d.get("value") if d.get("status") in PAPER_STATUSES + (AGREED,) else None
                accepted = d.get("value") if str(d.get("status")).startswith("verified") else None
                st = {}
                for m, val in zip(by, (code, agent, stage, agreed, accepted, oav)):
                    by[m][field]["cells"] += 1
                    by[m]["ALL"]["cells"] += 1
                    has_v = val not in (None, "", [])
                    if has_b:  # the paper prints it: the paper is the answer
                        cell = ("tp" if printed(field, val, blind) else "fp") if has_v else "fn"
                    elif printed_later is not None and (in_pdf(val) or not has_v):  # D71; a value not found stays as before
                        cell = "tp" if has_v else "fn"
                    elif ref is not None:  # the paper doesn't print it: Crossref's value, else RIS's
                        cell = ("tp" if agrees(field, val, ref) else "fp") if has_v else "fn"
                    else:  # no answer anywhere: a value given can't be confirmed (counts against precision)
                        cell = "unverified" if has_v else "tn"
                    if m == "OpenAlex alone" and has_v and (hv := HUMAN.get((rid, pos or 0, field))):
                        cell = "tp" if hv == "right" else "fp"  # D66: the user's mark on the audit page
                    cells, st[m] = [cell] + (["fn"] if cell == "fp" else []), cell
                    if m == "All accepted (workflow)" and cell == "fp":  # listed on the audit page
                        wf_wrong.append({"ris_id": rid, "key": key, "field": field, "author": d.get("author_name"),
                                         "workflow": val, "openalex": oav, "right": blind if has_b else ref,
                                         "rule": "paper" if has_b else "Crossref, else RIS (the paper doesn't print it)"})
                    if m == "OpenAlex alone" and has_v and not has_b:  # for the table of cells the paper can't check
                        cells.append("alt_none" if ref is None else "alt_right" if cell == "tp" else "alt_wrong")
                        if cell == "unverified":
                            oa_unverified.append({"ris_id": rid, "key": key, "field": field, "author": d.get("author_name"),
                                                  "openalex": val, "workflow": accepted})
                        if cell == "fp":
                            alt_diffs.append({"ris_id": rid, "key": key, "openalex": val, "crossref_or_ris": ref})
                    for c in cells:
                        by[m][field][c] += 1
                        by[m]["ALL"][c] += 1
                all_cells.append({"ris_id": rid, "key": key, "field": field, "author": d.get("author_name"), "openalex": oav,
                                  "workflow": accepted, "right": blind if has_b else printed_later if printed_later is not None else ref, "rule": rule,
                                  "oa": st["OpenAlex alone"], "wf": st["All accepted (workflow)"]})  # every cell, for the audit page
                if has_b and oav not in (None, "", []) and not printed(field, oav, blind):  # OpenAlex wrong where the paper prints the answer
                    oa_wrong.append({"ris_id": rid, "key": key, "field": field, "author": d.get("author_name"), "openalex": oav,
                                     "paper": blind, "workflow": accepted, "workflow_status": d.get("status"),
                                     "workflow_right": printed(field, accepted, blind) if accepted not in (None, "", []) else None})
    out = {m: {k: scores(v) for k, v in b.items()} for m, b in by.items()}
    for k, c in by["OpenAlex alone"].items():
        out["OpenAlex alone"][k] |= {x: c[x] for x in ("alt_right", "alt_wrong", "alt_none") if c[x]}
    out["openalex_cant_check_wrong"] = alt_diffs
    out["openalex_wrong_paper_cells"] = oa_wrong
    out["openalex_unverified_cells"] = oa_unverified
    out["workflow_wrong_cells"] = wf_wrong
    out["all_cells"] = all_cells
    return out


def side_by_side(parts: dict[str, dict]) -> list[str]:
    """One row per column, precision / recall / n of each part (markdown): parts = {name: {field: scores}}."""
    fields = sorted({f for v in parts.values() for f in v}, key=lambda f: (f == "ALL", f))
    pr = lambda s: "–" if not s else (f"{s['precision'].split(' ')[0]} / {s['recall'].split(' ')[0]} / {s['accuracy'].split(' ')[0]}"
                                      + (f" ({s['unverified']} unverified)" if s.get("unverified") else ""))
    rows = ["| Column | Cells | " + " | ".join(parts) + " |", "|---" * (len(parts) + 2) + "|"]
    first = next(iter(parts.values()))
    rows += [f"| {'**ALL**' if f == 'ALL' else f} | {(first.get(f) or {}).get('n', '')} | " + " | ".join(pr(v.get(f)) for v in parts.values()) + " |" for f in fields]
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, default=ROOT / "output/runs/v2-15papers")
    ap.add_argument("--model", default="opus", help="the blind reader; another model than the agent's (Sonnet) on purpose")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--no-read", action="store_true", help="make no model calls; use the blind reads already there")
    ap.add_argument("--openalex", type=Path, default=ROOT / "output/openalex-eval-100papers/openalex_dataset.json")
    ap.add_argument("--ids", nargs="+", help="only these RIS ids (default: every paper of the run)")
    a = ap.parse_args()
    run = a.run.resolve()
    from apply_openalex_affiliations import cached_works  # noqa: E402
    from ris_gaps.fill.apis import openalex_unlinked  # noqa: E402
    for w in cached_works(run / "cache" / "api").values():
        for au in w.get("authorships") or []:
            UNLINKED.update(openalex_unlinked(au))
    papers = {}
    for p in json.loads((run / "final_metadata.json").read_text(encoding="utf-8")):
        if a.ids and p["ris_id"] not in a.ids:
            continue
        pdf, meta = run / "review_pdfs" / f"{p['ris_id']}.pdf", run / "review_pdfs" / f"{p['ris_id']}.json"
        if not pdf.exists():
            continue
        kind = json.loads(meta.read_text(encoding="utf-8")).get("local_pdf_kind") if meta.exists() else None
        text, pages = _pdf_text(pdf.read_bytes()), pdf_pages_text(str(pdf))
        if text and pages:  # scanned PDFs have no text to check
            papers[p["ris_id"]] = {"final": p, "kind": kind, "text": text, "pages": pages, "full_flat": flat(full_text(pdf))}
    print(f"{len(papers)} papers with PDF text in {run.relative_to(ROOT)}")
    reads = blind_reads(run, papers, a.model, a.parallel, not a.no_read)
    print(f"{len(reads)} blind reads")

    code_by, code_diffs = code_check(papers, reads)
    table("1 Code PDF check (pdf_confirms) vs blind read", code_by,
          "unit: one source value; positive = the paper prints it. FP = code confirmed a value the paper doesn't print")
    agent_by, agent_diffs, skipped = agent_check(run, papers, reads)
    table("2 vor-checker agent vs blind read", agent_by,
          "unit: one agent answer from the PDF; TP = same value, FP = a different value or a value the blind read didn't find, "
          "FN = blind read found a value the agent missed or got wrong")
    for k, v in skipped.items():
        print(f"  not compared: {v} {k}")
    both_by, both_diffs = paper_stage(papers, reads)
    table("4 Code + vor-checker (the paper stage) vs blind read", both_by,
          "unit: one column of one paper; the value it ended with from the paper. FN = printed but the stage gave nothing "
          "(or a different value)")
    oa_by, oa_diffs = openalex_check(papers, reads, a.openalex) if a.openalex.exists() else ({}, [])
    table("5 OpenAlex alone (openalex_eval workflow) vs blind read", oa_by,
          "unit: one OpenAlex value per column (per author for name / affiliation / ORCID); FN = printed, OpenAlex "
          "has nothing or something else")
    judges = judge_check()
    print("\n3 Equivalence judges (positive = 'same')")
    for k, v in judges.items():
        print(f"  {k}")
        for f, x in sorted(v.items(), key=lambda t: (t[0] == "ALL", t[0])):
            print(f"    {f[:36]:36} " + ", ".join(f"{a}={b}" for a, b in x.items()))
    same = same_units(run, papers, reads, a.openalex)
    print("\nSide by side, every cell of every paper: precision / recall / accuracy. Answer = the paper (blind read), "
          "else Crossref, else RIS; a value nothing confirms is 'unverified' and counts against precision")
    print("\n".join(side_by_side({k: v for k, v in same.items() if k not in ("openalex_cant_check_wrong", "openalex_wrong_paper_cells", "openalex_unverified_cells", "workflow_wrong_cells", "all_cells")})))
    print("\nOpenAlex on the cells the paper can't check, against Crossref (else RIS):")
    print("| Column | Can't check | Same as Crossref/RIS | Different | No Crossref/RIS value |\n|---|---|---|---|---|")
    for f, x in sorted(same["OpenAlex alone"].items(), key=lambda t: (t[0] == "ALL", t[0])):
        if x.get("alt_right", 0) + x.get("alt_wrong", 0) + x.get("alt_none", 0):
            print(f"| {f} | {x.get('alt_right', 0) + x.get('alt_wrong', 0) + x.get('alt_none', 0)} | {x.get('alt_right', 0)} | {x.get('alt_wrong', 0)} | {x.get('alt_none', 0)} |")
    for r in same["openalex_cant_check_wrong"]:
        print(f"  different: {r['ris_id']} {r['key']}: OpenAlex {r['openalex']!r} vs {r['crossref_or_ris']!r}")
    cost = sum(json.loads(f.read_text()).get("total_cost_usd") or 0 for f in (run / "blind_read").glob("*.usage.json"))
    (run / ("component_stats_subset.json" if a.ids else "component_stats.json")).write_text(json.dumps({
        "reference": f"blind read by {a.model} (claude -p) of PDF pages 1-2, ${cost:.2f} at API rates; agreement, not true accuracy",
        "code_check": {k: scores(v) for k, v in code_by.items()}, "code_check_disagreements": code_diffs,
        "agent": {k: scores(v) for k, v in agent_by.items()}, "agent_not_compared": skipped, "agent_disagreements": agent_diffs,
        "paper_stage": {k: scores(v) for k, v in both_by.items()}, "paper_stage_disagreements": both_diffs,
        "openalex": {k: scores(v) for k, v in oa_by.items()}, "openalex_disagreements": oa_diffs,
        "side_by_side_same_cells": same,
        "judges": judges}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"\nblind reads ${cost:.2f} at API rates -> {(run / 'component_stats.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
