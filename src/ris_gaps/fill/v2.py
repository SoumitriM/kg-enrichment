"""Method 2: databases first, then the paper's PDF checked by code, then one agent read per paper.

  prepare      Crossref / OpenAlex / ORCID values for every gap and every value RIS already has (cached, free),
               then code looks each value up in the text of the paper's PDF (free). Whatever that settles is
               done. The rest, plus the fields only the paper can show (affiliation, keywords, editors,
               peer-reviewed flag), become one task list per paper for the vor-checker agent.
  (agent)      vor-checker reads output/runs/v2-15papers/tiebreak/<id>.json and writes results/<id>.vor.json.
  finalize     adds the agent's checked values and decides every key; writes final_metadata.json in the
               same format as method 1, so scripts/build_excel.py can read it.

Differences from method 1: no researcher or verifier agent; the PDF is checked by code before any agent;
values RIS already has are checked against the PDF too; and a value is only accepted when no counted source
disagrees (method 1 let a 2-source majority win over a dissenting publisher page / PDF).
Reads the method-1 work files (which gaps exist, the API match) and API cache; writes only under --to.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from .agreement import (AGREED, AGREED_VOR, BY_VOR, CODE_ONLY, OA_FIELD, OPEN_KINDS, REVIEW_DISAGREE, REVIEW_MISSING, REVIEW_SINGLE, RIS_CHECKED,
                        _as_list, _ids, _name_parts, _ris_agrees, _same_surname, affiliation_fits, agrees, api_candidates, decide, gap_key,
                        landing_hosts, ris_checks, same_author_list)
from .apis import AFFILIATION, PAGE_FIRST, PAGE_LAST, _norm, _split_page, _title_ratio, match_paper
from ..checker import _field_value
from ..spec import DEFAULT_SPEC, load_spec
from .formats import evidence_mentions, normalize_doi
from .http import ApiClient
from .tiebreak import _host_ok, _pdf_text, fetch_pdf, trusted

VENUE = "venue (journal / proceedings / book title)"
PAPER_DECIDES = {"abstract", "authors"}  # the paper's value replaces RIS's (D24, D33; D33 provisional)
SKIP_IF_OPTIONAL = {"peer-reviewed flag"}  # not looked up unless required (decisions.md D25); it is optional for all types
# Only the paper can show these: always read by the agent, whatever the databases say.
PAPER_ONLY = {AFFILIATION, "keywords", "editors", "peer-reviewed flag"}
# Judgement fields: the evidence describes the page, it cannot quote the value (as in method 1).
JUDGED = {"peer-reviewed flag", "open-access status", "full-text / landing-page url"}
PAPER_VETO = "verified_paper_veto"  # sources disagree and the paper decides (D36)
ONE_SOURCE = "verified_one_source"  # D44: no paper, one counted source has the value and none disagrees
ACCEPTED = (AGREED, AGREED_VOR, ONE_SOURCE, PAPER_VETO)
# A free copy (preprint / accepted manuscript) is not the paper: it is shown but doesn't count (D44).
COPY = "copy"
# An open-access copy (preprint / accepted manuscript) may differ from the published paper in pages, volume,
# venue wording or year, so it only counts for these.
COPY_FIELDS = {"title", "authors", "name", "abstract", "keywords", "orcid", AFFILIATION}
CODE_FOUND = "printed in the PDF (found by code)"  # exact text match: beats the agent's transcription
KEPT = "the agent's reading differs from the exact PDF text found by code; the code's match is kept"
AGENT_IN_PDF = "the agent's text, found in the PDF text by code"  # e.g. the full abstract where RIS has only its start


# ------------------------------------------------------------------ the PDF, checked by code

def pdf_confirms(field: str, value: Any, text: str | None, pages: list[tuple] = ()) -> bool:
    """True if the value is printed in the PDF text (first 2 pages). Conservative: absence proves nothing.

    pages: (first, last) pairs the sources give; a page only counts when its whole range is printed.
    """
    if value in (None, "", []) or not text:
        return False
    flat = " ".join(text.split())
    nospace = _norm(text).replace(" ", "")  # also undoes hyphenation at line ends: "multi- objective"
    no_marks = re.sub(r"(?<=[^\W\d_])[\d*†‡,]+", " ", text)  # "Trautmann1," → "Trautmann"
    words = f" {_norm(no_marks)} "
    vals = value if isinstance(value, list) else [value]
    n = lambda v: re.escape(str(v).strip())
    if field == "doi":
        d = normalize_doi(str(value)) or ""
        return bool(d) and d in re.sub(r"\s+", "", text).lower()
    if field in ("title", "publisher", "publisher place", VENUE):
        keys = [_norm(str(v)).replace(" ", "") for v in vals]
        return any(len(k) >= 4 and k in nospace for k in keys)
    if field == "abstract":  # opening and closing words, as far apart as the abstract is long (a shortened copy fails)
        a = _norm(" ".join(map(str, vals))).replace(" ", "")
        i = nospace.find(a[:150])
        j = nospace.find(a[-80:], i + 1) if i >= 0 else -1
        return len(a) >= 200 and j >= 0 and abs((j + 80 - i) - len(a)) <= 0.15 * len(a)
    if field == "authors":  # surnames, in printed order
        pos = [words.find(f" {_norm(s)} ") for s in vals]
        return all(p >= 0 for p in pos) and pos == sorted(pos)
    if field == "name":  # "Last, First" or "First Last"
        s = str(value)
        last, first = (x.strip() for x in s.split(",", 1)) if "," in s else (s.split()[-1], " ".join(s.split()[:-1]))
        last, first = _norm(last), _norm(first)
        # only what is printed: "B. Naujoks" confirms "Naujoks, B." but not "Naujoks, Boris"
        return bool(last) and f" {first} {last} " in words
    if field == "year":  # print year (D19): the citation line, not "© 2005" / "Published online" (online-first)
        y = n(value)
        return bool(re.search(rf"\(\s*{y}\s*\)\s*\d"                       # journal: "Metrika (2006) 63"
                              rf"|pp\.\s*[\d\s–—−-]+,\s*{y}\b"              # proceedings footer: "pp. 825–836, 2008"
                              rf"|vol\.\s*\d+,\s*no\.\s*\d+,\s*[a-z]+\s+{y}\b"  # IEEE journal: "VOL. 30, NO. 4, AUGUST 2026"
                              rf"|\$\s*\d+\.\d\d\s*(©|\(c\))\s*{y}\s*IEEE",  # IEEE proceedings: "$25.00 © 2009 IEEE"
                              flat, re.I))  # not "© 2025 IEEE" alone: on an online-first article that is the online year
    if field in (PAGE_FIRST, PAGE_LAST):  # "Sections 1–3" must not confirm first page 1: need the exact range
        i = 0 if field == PAGE_FIRST else 1
        return any(str(p[i]) == str(value).strip() and re.search(rf"(?<![\d.]){n(p[0])}\s*[-–—−]\s*{n(p[1])}(?!\d)", flat)
                   for p in pages if p[0] and p[1])
    if field == "volume":
        return bool(re.search(rf"\b(vol(ume)?\.?|lncs|lnai|lnbip|ccis|bd\.?|band)\s*{n(value)}\b", flat, re.I))
    if field == "issue":
        return bool(re.search(rf"\b(no\.?|issue|nr\.?|heft)\s*{n(value)}\b|\d\s*\(\s*{n(value)}\s*\)", flat, re.I))
    if field == AFFILIATION:  # every database string is a whole printed line (or 2–3 lines), not part of a longer one;
        # which author it belongs to comes from the database
        lines = [_norm(re.sub(r"^[\d*†‡§¶\s]+", "", ln)).replace(" ", "") for ln in text.splitlines()]
        whole = {"".join(lines[i:i + k]) for k in (1, 2, 3) for i in range(len(lines))}
        return all(len(k) >= 10 and k in whole for k in (_norm(str(v)).replace(" ", "") for v in vals))
    if field in ("issn", "isbn", "orcid"):
        # drop DOIs first: a Springer chapter DOI (10.1007/978-3-031-21743-2_1) holds the book's ISBN digits
        no_doi = re.sub(r"(https?://(dx\.)?doi\.org/|doi:?\s*)?10\.\d{4,9}/\S+", " ", flat, flags=re.I)
        digits = re.sub(r"[^0-9X]", "", no_doi.upper())
        ids = [re.sub(r"[^0-9X]", "", str(v).upper()) for v in vals]
        if field == "isbn":  # D31 (provisional): an ISBN-13 also counts when the paper prints its ISBN-10
            ids += [isbn10(x) for x in ids if len(x) == 13 and x.startswith("978")]
        return any(len(x) >= 8 and x in digits for x in ids)
    return False


_KW = re.compile(r"(?:\bKey\s?words|\bINDEX TERMS|\bIndex Terms)\s*[:—–.-]?\s*(.+?)"
                 r"(?=\n\s*\n|\n\s*(?:1\.?|I\.)\s+[A-Z]|\n\s*(?:Introduction|INTRODUCTION|ACM Reference|CCS Concepts|"
                 r"Abstract|ABSTRACT|Mathematics Subject|AMS|JEL)\b|©|$)", re.S)


def pdf_keywords(text: str | None) -> list[str] | None:
    """The authors' keywords as printed after "Keywords" / "Index Terms" on pages 1–2, or None.
    Separators: "·", ";", ",", "•" (or one per line, as Elsevier prints them)."""
    m = _KW.search(text or "")
    if not m:
        return None
    body = unicodedata.normalize("NFKC", m.group(1)).strip().rstrip(".")  # "ﬁ" → "fi"
    body = re.sub(r"(?<=[^\W\d_])-\s*\n?\s+(?=[a-z])", "", body)  # line-break hyphen: "Algo- rithm" → "Algorithm"
    body = re.sub(r"[\x00-\x08\x0b-\x1f]", "·", body)  # a font's separator glyph read as a control character (46344)
    words = [" ".join(w.split()).rstrip(".") for w in re.split(r"[·•;,]" if re.search(r"[·•;,]", body) else r"\n", body)]
    words = [w for w in words if w]
    # shortcut: no keyword list longer than 12 or with a sentence-long item; such a match is body text, the agent reads it
    return words if 0 < len(words) <= 12 and all(len(w) <= 80 for w in words) else None


def pdf_pages_text(pdf: str | None) -> str | None:
    """Text of pages 1–2 for the agents, so they don't have to open the PDF; None for a scanned PDF (no text layer)."""
    if not pdf:
        return None
    try:
        import pymupdf
        doc = pymupdf.open(pdf)
        text = "".join(f"\n--- page {i + 1} ---\n{doc[i].get_text()}" for i in range(min(2, len(doc))))
    except Exception:
        return None
    # LaTeX PDFs print accents as separate marks: "M¨unster" → "Münster"
    marks = {"¨": "̈", "´": "́", "`": "̀", "ˆ": "̂", "˜": "̃"}
    text = unicodedata.normalize("NFC", re.sub(r"([¨´`ˆ˜])\s?([A-Za-z])", lambda m: m[2] + marks[m[1]], text))
    return text if len(text.split()) >= 150 else None


def pdf_contradicts_name(value: Any, text: str | None) -> bool:
    """True if the paper prints this surname only with initials, and none fits the value's first name
    ("B. Naujoks" printed, the value is "Naujoks, Karl"). Absence proves nothing, so no initial printed → False."""
    s = str(value or "")
    if not text or "," not in s:
        return False
    last, first = (_norm(x) for x in s.split(",", 1))
    if not last or not first:
        return False
    tokens = _norm(re.sub(r"(?<=[^\W\d_])[\d*†‡,]+", " ", text)).split()
    n = len(last.split())
    before = [tokens[i - 1] for i in range(1, len(tokens) - n + 1) if tokens[i:i + n] == last.split()]
    initials = {t for t in before if len(t) == 1}
    given = first.split()  # "Dennis Maximilian": a printed "M." (middle initial) fits too
    return bool(initials) and not initials & {g[0] for g in given} and not any(t in given for t in before)


def name_check(d: dict, field: str, text: str | None) -> dict:
    """A name accepted from the databases goes to review when the paper's printed initial doesn't fit it."""
    if field == "name" and d.get("status") in ACCEPTED and "vor" not in (d.get("families") or []) \
            and pdf_contradicts_name(d.get("value"), text):
        d["status"] = REVIEW_DISAGREE
        d["vor_note"] = "the paper prints an initial that doesn't fit this first name"
    return d


def isbn10(isbn13: str) -> str:
    core = isbn13[3:12]
    check = (11 - sum((10 - i) * int(c) for i, c in enumerate(core)) % 11) % 11
    return core + ("X" if check == 10 else str(check))


def local_pdf(dirs: list[Path], rid: str, title: str) -> tuple[str | None, str | None, str, str | None]:
    """(path, source url, note, kind) of a PDF `fetch-pdfs` downloaded into one of dirs, re-checked: the title
    must be in its text. kind: "publisher" or "open-access copy" (a copy only counts for COPY_FIELDS)."""
    for d in dirs:
        path = d / "review_pdfs" / f"{rid}.pdf"
        if not path.exists():
            continue
        info = next((f for f in (d / "review_pdfs" / f"{rid}.json", d / "tiebreak" / f"{rid}.json") if f.exists()), None)
        tb = json.loads(info.read_text(encoding="utf-8")) if info else {}  # where fetch-pdfs got it
        kind = tb.get("local_pdf_kind") or "publisher"  # method-1 downloads were publisher links only
        text = _pdf_text(path.read_bytes()) or ""
        if _norm(title).replace(" ", "")[:60] in _norm(text).replace(" ", ""):
            return str(path), tb.get("local_pdf_source") or str(path), f"title found in the PDF ({kind})", kind
        if len(text.split()) < 150 and kind == "publisher" and "identity from the DOI link" in (tb.get("local_pdf_check") or ""):
            return str(path), tb.get("local_pdf_source"), "scanned PDF, identity from the DOI link", kind
        return None, None, "PDF on disk does not contain the title: not used", None
    return None, None, "no PDF (no DOI, the publisher refused the download, or no free copy)", None


# ------------------------------------------------------------------ matching

ROR = "https://api.ror.org/v2/organizations"


def pair_key(a: Any, b: Any) -> frozenset:
    key = lambda v: "|".join(sorted(_norm(x) for x in _as_list(v)))
    return frozenset((key(a), key(b)))


# ------------------------------------------------------------------ equivalence judge (D40)

# Shared by every run and author: a pair of names is judged once, and re-runs read the stored verdict.
JUDGE_DIR = Path("output/equivalence")
CALIBRATION = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "equivalence_calibration.json"
VERDICT = {"same": True, "different": False}


def judge_key(field: str, a: Any, b: Any) -> str:
    return "\n".join([field, *sorted(pair_key(a, b))])


def load_judged(d: Path = JUDGE_DIR) -> dict[str, bool | None]:
    """{judge_key: True / False / None (the judges disagreed or were unsure: stays with a human)}."""
    p = d / "verdicts.json"
    return {r["key"]: r["verdict"] for r in json.loads(p.read_text(encoding="utf-8"))} if p.exists() else {}


def write_pending(pairs: dict[str, dict], d: Path = JUDGE_DIR, calibration: Path = CALIBRATION) -> int:
    """Write the pairs code could not settle for the two judges, shuffled with known-answer pairs from
    the calibration file. The judges see no paper and no labels, so they can't tell the two apart."""
    if not pairs:
        return 0
    cal = json.loads(calibration.read_text(encoding="utf-8"))
    rows = {k: {"field": v["field"], "a": v["a"], "b": v["b"]} for k, v in pairs.items()}
    rows |= {judge_key(c["field"], c["a"], c["b"]): {"field": c["field"], "a": c["a"], "b": c["b"]} for c in cal}
    order = sorted(rows, key=lambda k: hashlib.sha1(k.encode()).hexdigest())  # deterministic shuffle
    d.mkdir(parents=True, exist_ok=True)
    (d / "pending.json").write_text(json.dumps({"pairs": [{"id": f"p{i:03d}", "key": k} | rows[k] for i, k in
                                                         enumerate(order, 1)]}, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    return len(pairs)


def run_judge_merge(d: Path = JUDGE_DIR, calibration: Path = CALIBRATION) -> int:
    """Merge judge-a.json and judge-b.json into verdicts.json. A verdict counts only if both judges give it.
    Gate: if either judge is confidently wrong on a calibration pair, nothing is stored."""
    pend = json.loads((d / "pending.json").read_text(encoding="utf-8"))["pairs"]
    ja, jb = (json.loads((d / f"judge-{x}.json").read_text(encoding="utf-8")).get("verdicts") or {} for x in "ab")
    truth = {judge_key(c["field"], c["a"], c["b"]): c["same"] for c in json.loads(calibration.read_text(encoding="utf-8"))}
    stored = {r["key"]: r for r in json.loads((d / "verdicts.json").read_text(encoding="utf-8"))} \
        if (d / "verdicts.json").exists() else {}
    wrong, cal_ok, cal_unsure, new = [], 0, 0, {}
    for p in pend:
        va, vb = ((j.get(p["id"]) or {}).get("verdict") for j in (ja, jb))
        if p["key"] in truth:
            for name, v in (("a", va), ("b", vb)):
                if v not in VERDICT:
                    cal_unsure += 1
                elif VERDICT[v] == truth[p["key"]]:
                    cal_ok += 1
                else:
                    wrong.append(f"judge {name}: {v} for {p['field']}: {p['a']!r} / {p['b']!r}")
            continue
        new[p["key"]] = {"key": p["key"], "field": p["field"], "a": p["a"], "b": p["b"],
                         "verdict": VERDICT.get(va) if va == vb else None, "judge_a": va, "judge_b": vb,
                         "reason_a": (ja.get(p["id"]) or {}).get("reason"), "reason_b": (jb.get(p["id"]) or {}).get("reason")}
    print(f"calibration: {cal_ok} right, {len(wrong)} wrong, {cal_unsure} unsure (2 judges × {len(truth)} pairs)")
    if wrong:
        print("gate failed, no verdict stored:\n  " + "\n  ".join(wrong))
        return 1
    stored |= new
    (d / "verdicts.json").write_text(json.dumps(sorted(stored.values(), key=lambda r: r["key"]), ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    vs = [r["verdict"] for r in new.values()]
    print(f"{len(new)} pairs: {vs.count(True)} same, {vs.count(False)} different, {vs.count(None)} to a human "
          f"(judges disagreed or unsure) -> {d / 'verdicts.json'}")
    return 0


_ROMAN = re.compile(r"m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})")


def _numbers(s: str) -> set[str]:
    """Years, edition and volume numbers in a title ("PPSN X", "GECCO 2019"): different numbers, different venue."""
    return {t for t in _norm(s).split() if t.isdigit() or _ROMAN.fullmatch(t)}


class Matcher:
    """When two values name the same thing (passed to decide() as `same`).

    Affiliations: same ROR id (ROR's affiliation matching, free and cached). Venues: near-identical titles with the
    same numbers. Publishers: the same name or a whole-word short form. Pairs code can't settle: the vor-checker's
    same/different verdict (`same_as`), else the two judges' stored verdict (D40), else exact text; unsettled pairs
    are collected in `unsettled` for the judges (decisions.md D15, D20, D22, D40).
    """

    def __init__(self, api: ApiClient, verdicts: dict | None = None, judged: dict | None = None):
        self.api, self.verdicts, self._ror = api, verdicts or {}, {}
        self.judged, self.unsettled = judged or {}, {}

    def ror(self, s: str) -> str | None:
        if s not in self._ror:
            items = (self.api.get_json(ROR, {"affiliation": s}) or {}).get("items") or []
            self._ror[s] = next((i["organization"]["id"] for i in items if i.get("chosen")), None)
        return self._ror[s]

    def ror_names(self, ror_id: str) -> list[str]:
        """Every name of a ROR organization (display name, labels, aliases)."""
        org = (self.api.get_json(f"{ROR}/{ror_id.rsplit('/', 1)[-1]}") or {}) if self.api else {}
        return [n["value"] for n in org.get("names") or [] if n.get("value")]

    def __call__(self, field: str, a: Any, b: Any) -> bool:
        if field == AFFILIATION:
            la, lb = _as_list(a), _as_list(b)
            ra, rb = {self.ror(x) for x in la} - {None}, {self.ror(x) for x in lb} - {None}
            if ra & rb:
                return True
            if len(ra) == len(la) and len(rb) == len(lb) and ra and rb:
                return False  # every string resolved, to different institutions
            # one side resolved (Scopus's official names do, printed texts often don't, D65): one of that institution's
            # names in ROR fits a text of the other side ("Paderborn University" in "University of Paderborn, Germany")
            for ids, texts in ((ra, lb), (rb, la)):
                if any(affiliation_fits(n, t) for i in ids for n in self.ror_names(i) for t in texts):
                    return True
        elif field == VENUE:
            if any(_title_ratio(x, y) >= 0.9 and _numbers(x) == _numbers(y) for x in _as_list(a) for y in _as_list(b)):
                return True
        elif field == "publisher":
            if agrees(field, a, b):  # same company name, or a short form of it
                return True
        else:
            return agrees(field, a, b)
        verdict = self.verdicts.get(pair_key(a, b))
        key = judge_key(field, a, b)
        if verdict is None:
            verdict = self.judged.get(key)
        if verdict is None and key not in self.judged and len(pair_key(a, b)) == 2:
            self.unsettled[key] = {"field": field, "a": a, "b": b}
        return verdict if verdict is not None else _norm(" ".join(_as_list(a))) == _norm(" ".join(_as_list(b)))


def venue_check(d: dict, raw: dict, match: dict, same) -> dict:
    """Re-decide RIS's venue: the same ISBN (or ISSN, for journals) or the same title confirms it."""
    pid = raw.get("publication_identifier") or {}
    ris_isbn, ris_issn = _ids(pid.get("isbn", []) + pid.get("eisbn", [])), _ids(pid.get("issn", []) + pid.get("eissn", []))
    journal = raw.get("type") in ("journal_article", "review", "newspaper_article")  # LNCS shares one series ISSN
    cr = match["crossref"] or {}
    src = ((match["openalex"] or {}).get("primary_location") or {}).get("source") or {}
    ids_of = {"crossref": (_ids(cr.get("ISBN")), _ids(cr.get("ISSN"))), "openalex": (set(), _ids(src.get("issn")))}
    cands = d["support"] + [{"family": f, "source": f, "value": a["value"], "source_url": u}
                            for a in d["alternatives"] for f, u in zip(a["families"], a["sources"])]
    support, differ = [], []
    for c in cands:
        isbn, issn = ids_of.get(c["family"], (set(), set()))
        ok = bool(ris_isbn & isbn) or (journal and bool(ris_issn & issn)) or same(VENUE, d["value"], c["value"])
        (support if ok else differ).append(c)
    d["support"], d["families"] = support, sorted({c["family"] for c in support})
    d["alternatives"] = [{"value": c["value"], "families": [c["family"]], "sources": [c["source_url"]]} for c in differ]
    return d


# ------------------------------------------------------------------ deciding

# D44: the sources that count. RIS counts like any source; free copies, Semantic Scholar, Unpaywall don't.
COUNTED = {"vor", "crossref", "openalex", "orcid", "ris", "springer", "scopus"}  # D65: scopus


def springer_as_paper(cands: list[dict], pdf_kind: str | None) -> list[dict]:
    """D52: without the publisher's PDF, Springer's own record stands in for the paper (family "vor"); with it, the
    PDF decides and Springer is one more counted source."""
    if pdf_kind != "publisher":
        for c in cands:
            if c.get("source") == "springer":
                c["family"], c["evidence"] = "vor", (c.get("evidence") or "") + " (Springer's record, no PDF: stands in for the paper, D52)"
    return cands


def settles(field: str, fams) -> str | None:
    """D44: the status one group of agreeing sources earns when no counted source disagrees, or None (review).
    The paper is always right (alone or with others). Without it: one source, or several that agree."""
    f = set(fams) & COUNTED
    if "vor" in f:
        return AGREED_VOR if f - {"vor"} else BY_VOR
    return AGREED if len(f) >= 2 else ONE_SOURCE if f else None


def decide_strict(field: str, cands: list[dict], same=agrees) -> dict:
    """D65: Scopus confirms a value, it never overrules or blocks one. A Scopus value no other source shares (Scopus
    names institutions its own way, and has errors: 46328's author groups are shifted) is decided as if Scopus weren't
    there and listed as an alternative that doesn't count. Alone, Scopus is one source like any other."""
    others = [c for c in cands if c.get("family") != "scopus"]
    loose = [c for c in cands if c.get("family") == "scopus" and others
             and not any(same(field, c["value"], o["value"]) for o in others)]
    d = _decide_strict(field, [c for c in cands if not any(c is x for x in loose)], same)
    if loose:
        d["alternatives"] = (d.get("alternatives") or []) + [
            {"value": c["value"], "families": ["scopus"], "sources": [c.get("source_url")], "not_counted": "D65"} for c in loose]
    return d


def _decide_strict(field: str, cands: list[dict], same=agrees) -> dict:
    """decide(), with D44's rule: the paper's value wins, also a disagreement (D36). Without the paper the value is
    accepted only if the counted sources don't disagree; a disagreement goes to review."""
    d = decide(field, cands, same)
    if d["value"] is None:
        return d
    groups = [{"value": d["value"], "families": d["families"], "sources": [c["source_url"] for c in d["support"]]}] \
        + d["alternatives"]
    counted = [g for g in groups if set(g["families"]) & COUNTED]
    pick = next((g for g in groups if "vor" in g["families"]), None) or (counted[0] if len(counted) == 1 else None)
    if pick is None:
        d["status"] = REVIEW_DISAGREE if len(counted) > 1 else REVIEW_SINGLE
        return d
    if pick is not groups[0]:
        d["alternatives"] = [g for g in groups if g is not pick]
        d["value"], d["families"] = pick["value"], pick["families"]
        d["support"] = [c for c in cands if same(field, c["value"], pick["value"])]
    d["status"] = settles(field, pick["families"])
    if "vor" in pick["families"] and any(set(a["families"]) & COUNTED for a in d["alternatives"]):
        d["status"] = PAPER_VETO  # D36: the paper decides a disagreement
    if field == OA_FIELD and d["value"] == "open":  # the page confirms open: keep the database's kind (gold, …)
        d["value"] = next((c["value"] for c in d["support"] if c["value"] in OPEN_KINDS), "open")
    return d


def _status_from(support: list[dict], differ: list[dict], field: str = "", ris: bool = True) -> str:
    """D44 status of a value the KG / RIS already has. ris: the value is still RIS's own, so RIS is one of its sources."""
    if any(set(a.get("families") or [a.get("family")]) & COUNTED for a in differ if not a.get("not_counted")):
        return REVIEW_DISAGREE
    fams = {c["family"] for c in support} | ({"ris"} if ris else set())
    return settles(field, fams) or (REVIEW_SINGLE if fams - {"weak"} else REVIEW_MISSING)


def paper_veto(d: dict, field: str, same=agrees) -> dict:
    """D36 for a value the KG / RIS already has, when sources disagree: the paper decides. It confirms the value
    (accepted despite the disagreeing database) or prints another one, which replaces it (the old one is kept as
    ris_value). No paper: the disagreement stays in review (D44)."""
    if d["status"] != REVIEW_DISAGREE:
        return d
    if "vor" in d["families"]:
        d["status"] = PAPER_VETO
        return d
    paper = next((a for a in d["alternatives"] if "vor" in a["families"]), None)
    if paper is None:
        return d
    agree = [a for a in d["alternatives"] if a is paper or _ris_same(field, a["value"], paper["value"], same)]
    d["ris_value"], d["value"] = d["value"], paper["value"]
    d["support"] = [{"family": f, "source": "paper_pdf" if f == "vor" else f, "value": a["value"], "source_url": u}
                    for a in agree for f, u in zip(a["families"], a["sources"])]
    d["alternatives"] = [a for a in d["alternatives"] if not any(a is x for x in agree)]
    d["families"] = sorted({c["family"] for c in d["support"]})
    st = _status_from(d["support"], d["alternatives"], field, ris=False)
    d["status"] = PAPER_VETO if st == REVIEW_DISAGREE else st
    return d


def regroup(d: dict, field: str, same) -> dict:
    """A value RIS already has: database values that name the same venue / publisher (matcher, agent or judge
    verdict) move from the alternatives to the confirming sources."""
    if field not in (VENUE, "publisher"):
        return d
    moved = [a for a in d["alternatives"] if same(field, d["value"], a["value"])]
    paper_src = lambda u: "springer" if u and "link.springer.com" in u else "paper_pdf"  # D52: Springer standing in
    d["support"] += [{"family": f, "source": paper_src(u) if f == "vor" else f, "value": a["value"], "source_url": u}
                     for a in moved for f, u in zip(a["families"], a["sources"])]
    d["alternatives"] = [a for a in d["alternatives"] if not any(a is m for m in moved)]
    d["families"] = sorted({c["family"] for c in d["support"]})
    return d


def _ris_same(field: str, ris_val: Any, v: Any, same=agrees) -> bool:
    if field in (VENUE, "publisher"):
        return same(field, ris_val, v)
    if field == "authors":
        names = v if isinstance(v, list) else [v]
        return _ris_agrees("authors", ris_val, [str(x).split(",")[0] if "," in str(x) else str(x).split()[-1] for x in names])
    if field == "name":
        s = str(v)
        last, first = (x.strip() for x in s.split(",", 1)) if "," in s else (s.split()[-1], " ".join(s.split()[:-1]))
        rl, rf = (x.strip() for x in str(ris_val).split(",", 1)) if "," in str(ris_val) else (str(ris_val).split()[-1], str(ris_val))
        return _same_surname(rl, last) and _norm(rf)[:1] == _norm(first)[:1]
    return _ris_agrees(field, ris_val, v)


def recheck_name(d: dict) -> dict:
    """D70: a source name that differs from RIS's only in form is no disagreement. Same surname and first initial in
    "Last, First" or "First Last" (OpenAlex writes some as "Tornede, Alexander") moves to the confirming sources; a
    name of RIS's given names alone (Crossref without a family name: "Katharina J.") is no name: kept, not counted."""
    ris = str(d.get("ris_value") or d.get("value") or "")
    (rs, rg) = _name_parts(ris)
    if not rs:
        return d
    keep = []
    for a in d.get("alternatives") or []:
        s_, g_ = _name_parts(str(a["value"]))
        if s_ and s_ == rs and g_[:1] and rg[:1] and g_[0][:1] == rg[0][:1]:
            d["support"] += [{"family": f, "source": f, "value": a["value"], "source_url": u}
                             for f, u in zip(a["families"], a["sources"])]
        else:
            if set(s_ + g_) & set(rg) and all(w in rg or len(w) == 1 for w in s_ + g_):  # given names / initials only
                a["not_counted"] = "D70"  # kept on record, no disagreement
            keep.append(a)
    d["alternatives"] = keep
    d["families"] = sorted({c["family"] for c in d["support"]})
    return d


def swapped_name(d: dict) -> dict:
    """D68: RIS has a name with surname and given name swapped ("Marcel, Graf-Schlattmann") and a paper or copy prints
    the same words the other way ("Marcel Graf-Schlattmann"): the printed order replaces RIS's."""
    ris = str(d.get("value") or "")
    if "," not in ris:
        return d
    last, first = (x.strip() for x in ris.split(",", 1))
    for a in d.get("alternatives") or []:
        if {"vor", COPY} & set(a["families"]) and _name_parts(str(a["value"])) == _name_parts(f"{first}, {last}") != _name_parts(ris):
            d["ris_value"], d["value"] = ris, f"{first}, {last}"
            d["support"] = [{"family": f, "source": "paper_pdf" if f == "vor" else f, "value": a["value"], "source_url": u}
                            for f, u in zip(a["families"], a["sources"])]
            d["alternatives"] = [x for x in d["alternatives"] if x is not a]
            d["families"], d["status"], d["swapped_name"] = sorted(a["families"]), PAPER_VETO, "D68"
            break
    return d


def authors_from_names(entries: dict) -> None:
    """D68: in an author list, a bare one-word surname that is the wrong word of the accepted author name at that
    position becomes that name: RIS's surnames come from its own names, which can take a given name for the surname
    ("Adrián, Sosa Hernández V" -> "Adrián"), and the PDF check confirms such a list because each word is printed.
    Only a surname that is one of that name's words: the list's order can differ from the names' (D33)."""
    d = entries.get("authors")
    if not d or not str(d.get("status")).startswith("verified") or not isinstance(d.get("value"), list):
        return
    names = list(d["value"])
    for i, s in enumerate(names):
        n = entries.get(f"author{i + 1}:name")
        if "," in str(s) or " " in str(s).strip() or not n or not str(n.get("status")).startswith("verified") or not n.get("value"):
            continue
        sur, given = _name_parts(str(n["value"]))
        words = _name_parts(f"{s},")[0]
        if words and set(words) <= set(sur + given) and not set(sur) <= set(words):
            names[i] = str(n["value"])
    if names != d["value"]:
        d.setdefault("ris_value", d["value"])
        d["value"], d["from_names"] = names, "D68"


# ------------------------------------------------------------------ steps

def run_prepare(v1_dir: Path, to: Path, report: dict, raw_records: list[dict], ids: list[str],
                contact: str | None = None) -> int:
    raw_by_id = {str(r.get("_id")): r for r in raw_records}
    spec = load_spec(DEFAULT_SPEC)

    def in_ris(raw: dict) -> dict:  # the values RIS already has, for the fields we check (as ris-gaps reads them)
        vals = {f.label: v for f in spec.fields if f.label in RIS_CHECKED and f.level_for(raw.get("type", "")) is not None
                and (v := _field_value(raw, f)) is not None}
        if raw.get("type"):  # not a field in the spec: RIS's record type itself (D47)
            vals["publication type"] = raw["type"]
        # ris-gaps wraps an article number as {"article_number": …}; the databases give the bare number
        return {k: v["article_number"] if isinstance(v, dict) and "article_number" in v else v for k, v in vals.items()}
    (to / "results").mkdir(parents=True, exist_ok=True)
    (to / "tiebreak").mkdir(parents=True, exist_ok=True)
    judged = load_judged()
    with ApiClient(v1_dir / "cache" / "api", contact=contact) as api:
        for rid in ids:
            raw = raw_by_id[rid]
            work = json.loads((v1_dir / "work" / f"{rid}.json").read_text(encoding="utf-8"))
            match = match_paper(api, raw)
            same = Matcher(api, judged=judged)
            pdf, pdf_src, pdf_note, pdf_kind = local_pdf(list(dict.fromkeys([to, v1_dir])), rid, raw.get("title") or "")
            text = _pdf_text(Path(pdf).read_bytes()) if pdf else None
            usable = lambda f: pdf_kind == "publisher" or f in COPY_FIELDS
            pdf_cand = lambda v: {"family": "vor" if pdf_kind == "publisher" else COPY,
                                  "source": "paper_pdf" if pdf_kind == "publisher" else COPY, "value": v, "source_url": pdf_src,
                                  "evidence": CODE_FOUND}
            oa_b = (match["openalex"] or {}).get("biblio") or {}
            pages = [_split_page((match["crossref"] or {}).get("page")), _split_page(raw.get("page")),
                     (oa_b.get("first_page"), oa_b.get("last_page"))]
            gaps, tasks = {}, []

            for g in work["api_candidates"] + work["web_gaps"]:
                key = gap_key(g["target"], g["field"], g.get("author_position"))
                if key in gaps or (g["field"] in SKIP_IF_OPTIONAL and g.get("level") != "required"):
                    continue
                cands = springer_as_paper(api_candidates(api, raw, g, match), pdf_kind)
                if g["field"] == "keywords" and pdf_kind == "publisher":
                    if pdf_keywords(text):  # the paper prints its keywords: they win, Springer's aren't used (D52)
                        cands = [c for c in cands if c.get("source") != "springer"]
                    else:  # the paper prints none: Springer's are used, but may be machine-made (older chapters)
                        for c in cands:
                            if c.get("source") == "springer":
                                c["evidence"] = "keyword; the paper prints no keywords, so these may be machine-made (D52)"
                for v in list({json.dumps(c["value"], sort_keys=True): c["value"] for c in cands}.values()):
                    if usable(g["field"]) and pdf_confirms(g["field"], v, text, pages):
                        cands.append(pdf_cand(v))
                if g["field"] == "keywords" and usable("keywords") and (kw := pdf_keywords(text)):
                    cands.append(pdf_cand(kw))
                d = name_check(decide_strict(g["field"], cands, same), g["field"], text if usable(g["field"]) else None)
                gaps[key] = {"gap": {k: g.get(k) for k in ("target", "field", "author_position", "author_name", "level")},
                             "candidates": cands, "after_code": d["status"]}
                # a paper-only value code found printed (affiliation line, keyword list) needs no agent read
                # (a free copy found by code settles nothing itself, but the agent's reading of it wouldn't count either)
                by_code = any(c.get("evidence") == CODE_FOUND or (c.get("source") == "springer" and c.get("family") == "vor")
                              for c in d.get("support", []))
                ok = d["status"] in ACCEPTED or (by_code and d["status"] == BY_VOR)
                if (g["field"] in PAPER_ONLY and not (by_code and ok)) or not ok or (pdf and d["status"] == ONE_SOURCE):
                    tasks.append(_task(key, g, d))

            checks = ris_checks(api, raw, in_ris(raw), match)
            for key, d in checks.items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                if field == VENUE:
                    venue_check(d, raw, match, same)
                springer_as_paper(d["support"], pdf_kind)
                for a in d["alternatives"]:  # alternatives keep only families: relabel a Springer one the same way
                    if pdf_kind != "publisher" and "springer" in a["families"]:
                        a["families"] = sorted(set(a["families"]) - {"springer"} | {"vor"})
                d["families"] = sorted({c["family"] for c in d["support"]})
                regroup(d, field, same)
                if usable(field) and pdf_confirms(field, d["value"], text, pages):
                    d["support"].append(pdf_cand(d["value"]))
                    d["families"] = sorted({c["family"] for c in d["support"]})
                d["status"] = _status_from(d["support"], d["alternatives"], field)
                paper_veto(d, field, same)  # the code already found RIS's value printed in the paper
                name_check(d, field, text if usable(field) else None)
                if field not in CODE_ONLY and (d["status"] not in ACCEPTED or (pdf and d["status"] == ONE_SOURCE)):  # the paper may say otherwise
                    tasks.append({"key": f"ris:{key}", "field": field, "target": "ris value", "why": d["status"],
                                  "author_position": int(key[6:key.index(":")]) if re.match(r"author\d+:", key) else None,
                                  "values_so_far": [{"value": d["value"], "families": ["ris"] + d["families"]}]
                                  + d["alternatives"]})

            (to / "results" / f"{rid}.prepare.json").write_text(json.dumps(
                {"ris_id": rid, "pdf": pdf, "pdf_source": pdf_src, "pdf_note": pdf_note, "pdf_kind": pdf_kind, "gaps": gaps,
                 "ris_checks": checks}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            tb = to / "tiebreak" / f"{rid}.json"
            if tasks:
                tb.write_text(json.dumps({
                    "ris_id": rid, "title": raw.get("title"), "year": raw.get("year"),
                    "authors": [a.get("full_name") for a in raw.get("author") or []], "doi": match["doi"],
                    "landing_url": f"https://doi.org/{match['doi']}" if match["doi"] else None,
                    "allowed_publisher_hosts": landing_hosts(api, match["doi"]),
                    "local_pdf": pdf, "local_pdf_source": pdf_src, "local_pdf_kind": pdf_kind,
                    "pdf_text": pdf_pages_text(pdf), "tasks": tasks},
                    ensure_ascii=False, indent=2),
                    encoding="utf-8")
            elif tb.exists():
                tb.unlink()
            settled = sum(1 for x in gaps.values() if x["after_code"] in ACCEPTED)
            print(f"{rid}: PDF {'yes' if pdf else 'no'} ({pdf_note}) · gaps {len(gaps)}, settled by code {settled} · "
                  f"RIS values {len(checks)}, confirmed {sum(d['status'] in ACCEPTED for d in checks.values())} · "
                  f"agent tasks {len(tasks)}")
    return 0


def _task(key: str, g: dict, d: dict) -> dict:
    return {"key": key, "field": g["field"], "target": g["target"], "author_position": g.get("author_position"),
            "author_name": g.get("author_name"), "why": d["status"] if d["status"] not in ACCEPTED else "read from the paper",
            "values_so_far": ([{"value": d["value"], "families": d["families"]}] + d["alternatives"])
            if d["value"] is not None else []}


def check_agent_value(v: dict | None, field: str, hosts: list[str], pdf_ok) -> tuple[dict | None, str | None]:
    """The agent's value as a 'vor' candidate, or (None, reason). The value must come from the publisher's own host
    or this paper's PDF (pdf_ok(url)), and its quote must contain it (judgement fields excepted)."""
    if not v:
        return None, None
    if field == "volume" and isinstance(v.get("value"), str):  # "LNCS, volume 12195" / "Vol. 5" -> the number (46329)
        m = re.fullmatch(r"[A-Za-z .,]*?\b(?:volume|vol\.?|LNCS|LNAI|CCIS)\s*,?\s*(\d+)", v["value"].strip(), re.I)
        v = v | {"value": m.group(1)} if m else v
    st, url = v.get("source_type"), v.get("source_url")
    ok_src = pdf_ok(url) if st == "paper_pdf" else st == "publisher" and _host_ok(url, hosts)
    ok_ev = (field in JUDGED and bool(v.get("evidence"))) or evidence_mentions(v.get("value"), v.get("evidence"))
    if not (ok_src and ok_ev):
        return None, "agent value rejected: " + ("source is neither the publisher's host nor this paper's PDF"
                                                 if not ok_src else "quoted evidence does not contain the value")
    return {"family": "vor", "source": st, "value": v["value"], "source_url": url, "evidence": v.get("evidence")}, None


def agent_verdicts(tasks: list[dict], vor: dict) -> dict:
    """{pair_key(paper value, earlier value): same?} from the agent's optional `same_as` list (one flag per values_so_far)."""
    out = {}
    for t in tasks:
        v = (vor.get("values") or {}).get(t["key"]) or {}
        for prior, flag in zip(t.get("values_so_far") or [], v.get("same_as") or []):
            if isinstance(flag, bool):
                out[pair_key(v["value"], prior["value"])] = flag
    return out


def run_finalize(v1_dir: Path, to: Path, ids: list[str], no_agent: bool = False) -> int:
    """no_agent: decide from the databases and code alone, without the vor-checker's answers (a test of that variant)."""
    ledger, judged, unsettled = [], load_judged(), {}
    with ApiClient(v1_dir / "cache" / "api") as api:
        for rid in ids:
            prep = json.loads((to / "results" / f"{rid}.prepare.json").read_text(encoding="utf-8"))
            tb_path, vor_path = to / "tiebreak" / f"{rid}.json", to / "results" / f"{rid}.vor.json"
            tb = json.loads(tb_path.read_text(encoding="utf-8")) if tb_path.exists() else {}
            vor = json.loads(vor_path.read_text(encoding="utf-8")) if vor_path.exists() and not no_agent else {}
            if tb.get("tasks") and not vor and not no_agent:
                print(f"{rid}: no vor.json yet: run the vor-checker agent first")
                return 1
            hosts = tb.get("allowed_publisher_hosts") or []
            same = Matcher(api, agent_verdicts(tb.get("tasks") or [], vor), judged)
            pdf_ok_cache: dict = {}

            def pdf_ok(url):
                if url not in pdf_ok_cache:
                    pdf_ok_cache[url] = bool(url) and (url in (prep["pdf"], prep["pdf_source"])
                                                       or trusted(fetch_pdf(url, tb.get("title") or "")[1]))
                return pdf_ok_cache[url]

            pdf_text = _pdf_text(Path(prep["pdf"]).read_bytes()) if prep.get("pdf") and Path(prep["pdf"]).exists() else None
            paper_text = pdf_text if prep.get("pdf_kind") == "publisher" else None  # a free copy doesn't count

            def agent(key, field):
                c, note = _agent(key, field)
                local = c and c.get("source_url") in (prep["pdf"], prep["pdf_source"])
                # D44: a free copy is shown, not counted: the downloaded one, or one the agent found off the publisher's host
                web_copy = c and c.get("source") == "paper_pdf" and not local and not _host_ok(c.get("source_url"), hosts)
                if web_copy and field not in COPY_FIELDS:
                    return None, "from a free copy found on the web, which only counts for authors, affiliations, abstract, keywords"
                if c and ((prep.get("pdf_kind") == "open-access copy" and local) or web_copy):
                    c |= {"family": COPY, "source": COPY}
                return c, note

            def _agent(key, field):
                v = (vor.get("values") or {}).get(key)
                if v and field == "abstract" and v.get("source_type") == "paper_pdf" and pdf_confirms("abstract", v["value"], pdf_text):
                    # a long quote can't be repeated in `evidence`; code checks the text is in the PDF instead
                    return {"family": "vor", "source": "paper_pdf", "value": v["value"], "source_url": v.get("source_url"),
                            "evidence": AGENT_IN_PDF}, None
                if v and v.get("source_type") == "paper_pdf" and prep.get("pdf_kind") == "open-access copy" \
                        and field not in COPY_FIELDS and v.get("source_url") in (prep["pdf"], prep["pdf_source"]):
                    return None, "from an open-access copy, which only counts for authors, affiliations, abstract, keywords"
                c, note = check_agent_value(v, field, hosts, pdf_ok)
                return c, note or (vor.get("not_found") or {}).get(key)

            decisions = {}
            for key, x in prep["gaps"].items():
                cands = list(x["candidates"])
                c, note = agent(key, x["gap"]["field"])
                code = [k for k in cands if k.get("evidence") == CODE_FOUND]
                if c and code and not any(same(x["gap"]["field"], k["value"], c["value"]) for k in code):
                    c, note = None, KEPT
                if c:
                    cands.append(c)
                d = name_check(decide_strict(x["gap"]["field"], cands, same) | x["gap"], x["gap"]["field"], paper_text)
                if ror := next((c["ror"] for c in cands if c.get("ror")), None):
                    d["ror"] = ror  # OpenAlex's institutions of this author on this paper, with their ROR ids
                if note:
                    d["vor_note"] = note
                decisions[key] = d

            checks = {}
            for key, d in prep["ris_checks"].items():
                field = key.split(":", 1)[1] if re.match(r"author\d+:", key) else key
                c, note = agent(f"ris:{key}", field)
                if c and c.get("evidence") != AGENT_IN_PDF and any(k.get("evidence") == CODE_FOUND for k in d["support"]) \
                        and not _ris_same(field, d["value"], c["value"], same):
                    c, note = None, KEPT
                replaced = False
                if c:
                    if _ris_same(field, d["value"], c["value"], same):
                        d["support"].append(c)
                    elif field in PAPER_DECIDES and c["family"] == "vor":  # D24 abstract (similarity < 0.8), D33 author order: the paper's value replaces RIS's
                        agree = [a for a in d["alternatives"] if _ris_same(field, a["value"], c["value"], same)]
                        d["ris_value"], d["value"] = d["value"], c["value"]
                        d["support"] = [c] + [{"family": f, "source": f, "value": a["value"], "source_url": u}
                                              for a in agree for f, u in zip(a["families"], a["sources"])]
                        d["alternatives"] = [a for a in d["alternatives"] if a not in agree]
                        replaced = True
                    else:
                        d["alternatives"].append({"value": c["value"], "families": [c["family"]], "sources": [c["source_url"]]})
                    d["families"] = sorted({s["family"] for s in d["support"]})
                regroup(d, field, same)
                if field == "name":
                    recheck_name(d)
                d["status"] = _status_from(d["support"], d["alternatives"], field,
                                           ris=not replaced and "ris_value" not in d)  # D44
                paper_veto(d, field, same)
                if field == "name":
                    swapped_name(d)
                name_check(d, field, paper_text)
                if replaced:
                    d["replaces_ris"] = True
                if note:
                    d["vor_note"] = note
                checks[key] = d

            authors_from_names(checks | decisions)
            ledger.append({"ris_id": rid, "landing_url": tb.get("landing_url"), "pdf": prep["pdf"],
                           "pdf_note": prep["pdf_note"], "decisions": decisions, "ris_checks": checks})
            count = lambda ds: {s: sum(1 for d in ds.values() if d["status"] == s) for s in
                                sorted({d["status"] for d in ds.values()})}
            print(f"{rid}: gaps {count(decisions)} · RIS values {count(checks)}")
            unsettled |= same.unsettled

    # Not judged yet: both values are kept. build_excel.py --final adds the KG's pairs and writes the judges' input (D40).
    pairs_path = to / "unsettled_pairs.json"
    old = json.loads(pairs_path.read_text(encoding="utf-8")) if pairs_path.exists() else {}
    pairs_path.write_text(json.dumps({k: v for k, v in old.items() if k not in judged} | unsettled, ensure_ascii=False,
                                     indent=1, default=str), encoding="utf-8")
    print(f"{len(unsettled)} source name pairs code could not settle, kept apart -> {pairs_path}")
    path = to / "final_metadata.json"
    if path.exists():
        ledger = [p for p in json.loads(path.read_text(encoding="utf-8")) if p["ris_id"] not in ids] + ledger
    path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"wrote {path}")
    return 0
