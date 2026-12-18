"""Source agreement: a value counts only when 2+ sources agree (user rule, 2026-10-29).

Families (each counts once):
  crossref    Crossref; doi.org too, which returns Crossref's own record for a Crossref DOI
  openalex    OpenAlex (it copies many fields from Crossref, but counts on its own)
  unpaywall   Unpaywall
  vor         version of record: the publisher's landing page or the paper PDF
  orcid       the person's ORCID record (works list contains the paper)
  index       DBLP, DNB, WorldCat, ISSN Portal …
  repository  arXiv, institutional repositories
  ris         the value is derived from data already in RIS (e.g. the DOI link)
  weak        kept for the reviewer but never counted (e.g. an ORCID found by name search)

decide() turns the candidates for one value into a decision; v2.py adds the paper (PDF / publisher page)
and the stricter rule that any disagreeing source means review.

Values RIS already has are the original: each one is checked against every API that has it, and
needs 2 sources that confirm it. A disagreeing source or only one source sends it to human review.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import urlparse

from ..fill.formats import normalize_doi
from .apis import (AFFILIATION, display_given, display_surname, _cr_year, springer_year, PAGE_FIRST, PAGE_LAST, URL_FIELD, _api_author, _bare_orcid, _clean_affiliation, openalex_affiliations, _norm, _title_ratio,
                   orcid_lists_paper, paper_values, scopus_affiliations, semantic_scholar)
from .http import ApiClient

FAMILY = {"crossref": "crossref", "openalex": "openalex", "doi": "crossref", "unpaywall": "unpaywall",
          "orcid": "orcid", "publisher": "vor", "paper_pdf": "vor", "index": "index",
          "repository": "repository", "ris": "ris", "semanticscholar": "semanticscholar",
          "springer": "springer",  # D52: Springer's own record; stands in for the paper when there is no PDF (v2)
          "scopus": "scopus"}  # D65: Scopus's author affiliations (Elsevier's index, independent of OpenAlex)  # D52: Springer's own record; stands in for the paper when there is no PDF (v2)

# Known landing hosts per DOI prefix, in addition to the host the DOI actually resolves to.
PUBLISHER_HOSTS = {
    "10.1007": ["link.springer.com", "springer.com"],
    "10.1109": ["ieeexplore.ieee.org"],
    "10.1162": ["direct.mit.edu", "mitpressjournals.org"],
    "10.1080": ["tandfonline.com"],
    "10.1145": ["dl.acm.org"],
    "10.1016": ["sciencedirect.com"],
    "10.1002": ["onlinelibrary.wiley.com"],
    "10.3390": ["mdpi.com"],
}

AGREED, AGREED_VOR = "verified_agreement", "verified_with_vor"
OA_FIELD = "open-access status"
OPEN_KINDS = {"diamond", "gold", "hybrid", "bronze", "green"}  # OpenAlex / Unpaywall oa_status values that are open
BY_VOR = "verified_by_vor"  # no 2-source majority, settled by the publisher page / paper PDF
REVIEW_DISAGREE, REVIEW_SINGLE, REVIEW_MISSING = "review_disagreement", "review_single_source", "review_missing"


# ------------------------------------------------------------------ comparing values

# D46: RIS stores ISO 639-2 ("eng"), Crossref, OpenAlex and the KG ISO 639-1 ("en").
LANG = {"eng": "en", "ger": "de", "deu": "de", "fre": "fr", "fra": "fr", "spa": "es", "ita": "it", "dut": "nl", "nld": "nl",
        "por": "pt", "english": "en", "german": "de", "deutsch": "de"}
# D47: the RIS types a database or KG type name is consistent with. Crossref types LNCS proceedings papers as
# book-chapter, and conference papers are also chapters of the proceedings, so those two families overlap.
TYPE_FITS = {
    "journal-article": {"journal_article", "review"}, "article": {"journal_article", "review"},
    "review": {"review", "journal_article"}, "Journalartikel": {"journal_article", "review"},
    "proceedings-article": {"conference", "book_chapter"}, "conference-paper": {"conference", "book_chapter"},
    "book-chapter": {"book_chapter", "conference"}, "Sammelbandbeitrag": {"book_chapter", "conference"},
    "proceedings": {"conference_editor"}, "edited-book": {"conference_editor", "edited_volume"},
    "book": {"book", "conference_editor", "edited_volume"}, "Konferenzband": {"conference_editor"},
    "report": {"report", "working_paper"}, "preprint": {"preprint", "report", "working_paper"},
    "posted-content": {"preprint", "report", "working_paper"},
}


def _lang(v: Any) -> set[str]:
    return {LANG.get(x.strip().lower(), x.strip().lower()) for x in _as_list(v)}


def _type_fits(a: Any, b: Any) -> bool:
    """Two type names agree when they fit a common RIS type (RIS, database and KG names can all be compared)."""
    fits = lambda v: {v} | TYPE_FITS.get(v, set())
    return any(fits(x) & fits(y) for x in _as_list(a) for y in _as_list(b))

def _as_list(v: Any) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return [str(x) for x in v if x not in (None, "")]
    return [str(v)]


def _ids(v: Any) -> set[str]:
    return {re.sub(r"[^0-9X]", "", x.upper()) for x in _as_list(v)}


def _umlaut_fold(word: str) -> str:
    """'muenster' -> 'munster', as 'Münster' folds: German writes ä ö ü out as ae oe ue."""
    return word.replace("ae", "a").replace("oe", "o").replace("ue", "u")


def _org_tokens(s: str) -> set[str]:
    generic = {"university", "universitat", "universitaet", "of", "the", "and", "department", "dept", "faculty",
               "fakultat", "institute", "institut", "germany", "deutschland", "uk", "chair", "group", "centre",
               "center", "for", "school", "technical", "technische", "tu"}
    return {_umlaut_fold(t) for t in _norm(s).split() if t not in generic and len(t) > 2 and not t.isdigit()}


# one form per word, so "TU Dortmund University" = "Technical University Dortmund" (46415)
_AFF_FORMS = {"tu": ("technical", "university"), "univ": ("university",), "uni": ("university",),
              "universitat": ("university",), "universita": ("university",), "universite": ("university",),
              "universidad": ("university",), "dept": ("department",), "inst": ("institute",), "institut": ("institute",),
              "techn": ("technical",), "technische": ("technical",), "technischen": ("technical",),
              "fakultat": ("faculty",), "lehrstuhl": ("chair",), "fachbereich": ("department",)}
_AFF_FILLER = {"of", "the", "and", "for", "at", "in", "de", "der", "die", "das", "fur", "und", "von", "a"}
# words that don't name a place or institution by themselves ("University" alone fits anything)
_AFF_GENERIC = {"university", "department", "faculty", "institute", "technical", "chair", "group", "school", "centre",
                "center", "college", "laboratory", "lab", "division", "research", "science", "sciences", "germany",
                "usa", "uk", "united", "states", "kingdom", "america", "france", "italy", "spain", "netherlands",
                "china", "japan", "india", "canada", "australia", "austria", "switzerland", "deutschland"}


def affiliation_words(text: str) -> frozenset:
    """The words of an affiliation, for comparing two texts of it: no order, punctuation, accents, postcodes, emails,
    web addresses or filler words, and one form per word (TU = technical university, Univ. = university)."""
    text = re.sub(r"\S+@\S+|https?://\S+|www\.\S+|#TAB#", " ", str(text), flags=re.I)  # email, web address, OpenAlex's tab marker
    text = re.sub(r"[^\w\s]", " ", text)  # every punctuation mark splits words: "d’Ascq" = "d'Ascq"
    folded = unicodedata.normalize("NFKD", text.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    out = set()
    for w in re.findall(r"[a-z0-9]+", folded):
        w = _umlaut_fold(w)
        if not w.isdigit() and w not in _AFF_FILLER:
            out.update(_AFF_FORMS.get(w, (w,)))
    return frozenset(out)


_AFF_KIND = {"university", "department", "faculty", "institute", "technical", "chair", "group", "school", "centre",
             "center", "college", "laboratory", "lab", "division", "research", "hospital", "company", "gmbh", "inc"}


def _address_words(value: str) -> set:
    """Words of `value` that only say where the institution is (D62): a trailing comma part of at most three words
    with no number and no institution word ("…, Enschede, Netherlands", "…, Albany, USA"), and a bracketed part with
    a number (a postal address: "(Niels Bohrweg 1 2333 CA Leiden - Netherlands)")."""
    value = str(value)
    out = set()
    for m in re.findall(r"[(\[]([^)\]]*\d[^)\]]*)[)\]]", value):
        out |= affiliation_words(m)
    parts = [p for p in re.sub(r"[(\[][^)\]]*[)\]]", " ", value).split(",")]
    # shortcut: a trailing one-word part naming another institution ("…, Purdue") passes as a city; a list of cities would catch it
    rest = list(parts)
    for p in reversed(parts[1:]):  # from the end; the first part is the institution itself
        w = affiliation_words(p)
        if not w or len(p.split()) > 3 or re.search(r"\d", p) or w & _AFF_KIND:
            break
        out |= w
        rest.pop()
    # a word that also names the institution is not just its place ("University of Bremen, Bremen")
    return out - affiliation_words(", ".join(rest))


def affiliation_fits(value: str, printed: str) -> bool:
    """`value` is the printed affiliation, written another way: the same words in any order (allowing a typo), or a
    shorter or fuller form of it. Every word of `value` is printed, or is a country or other generic word, or differs
    from a printed word by a typo ("RTWH" / "RWTH"); and at least one word of `value` names the place or institution
    ("University of Münster, Münster, Germany" for "Department of Information Systems, University of Münster, ...").
    A word naming something the paper doesn't print ("Purdue", "Recherche Opérationnelle") never fits; a city or
    postal address around the institution doesn't count (D62: "University of Twente, Enschede" = "University of Twente")."""
    wv, wp = affiliation_words(value), affiliation_words(printed)
    if same_affiliation_text(value, printed):
        return True
    extra = {w for w in wv - wp - _address_words(value) if w not in _AFF_GENERIC
             and not (len(w) >= 4 and any(len(p) >= 4 and _title_ratio(w, p) >= 0.75 for p in wp))}
    return bool(wv and not extra and (wv & wp) - _AFF_GENERIC)


def same_affiliation_text(a: str, b: str) -> bool:
    """Two texts of one affiliation: the same words in any order ("University of Paderborn, Heinz Nixdorf Institute"
    = "Heinz Nixdorf Institute, University of Paderborn"), allowing a typo, ignoring emails and web addresses."""
    wa, wb = affiliation_words(a), affiliation_words(b)
    # same words; else nearly the same once sorted (a typo like "Insitute")
    return bool(wa and wb) and (wa == wb or _title_ratio(" ".join(sorted(wa)), " ".join(sorted(wb))) >= 0.95)


_NAME_TITLES = re.compile(r"\b(prof|dr|ing|phd|dipl|habil|msc|bsc|mag|rer|nat)\b\.?", re.I)


def _name_parts(name: str) -> tuple[list[str], list[str]]:
    """(surname words, given-name words) of "Last, First" or "First Last" (a hyphenated surname is one surname):
    accents, ß, ä/ae, titles and the kind of dash or dot don't matter."""
    name = re.sub(r"[\u2010-\u2015\u2212]", "-", _NAME_TITLES.sub(" ", str(name)))  # Unicode dashes: one hyphen
    fold = lambda t: [_umlaut_fold(w) for w in re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", t.replace("ß", "ss")).encode("ascii", "ignore").decode().lower())]
    if "," in name:
        last, first = name.split(",", 1)
        return fold(last), fold(first)
    parts = name.replace(".", ". ").split()
    return (fold(parts[-1]), fold(" ".join(parts[:-1]))) if parts else ([], [])


def name_fits(a: str, b: str) -> bool:
    """One person: the same surname ("Last, First" or "First Last", multi-word surnames too) and given names that fit in
    order, an initial standing for a name ("T. Pertsch" = "Thomas Pertsch") and middle names allowed to be missing
    ("Falk L. Lederer" = "F. Lederer"). A name without a given name, or with another surname, doesn't fit."""
    (la, ga), (lb, gb) = _name_parts(a), _name_parts(b)
    if not la or not lb:
        return False
    wa, wb = la + ga, lb + gb
    if not (set(la) <= set(wb) and set(lb) <= set(wa)):
        return False
    ga = [w for w in wa if w not in set(la) | set(lb)]  # a multi-word surname written as "First Last" leaves the given names
    gb = [w for w in wb if w not in set(la) | set(lb)]
    if not ga or not gb:
        return False
    short, long_ = sorted((ga, gb), key=len)
    i = 0
    for w in long_:  # every word of the shorter name, in order; one letter is an initial
        if i < len(short) and (w == short[i] or (len(short[i]) == 1 and w[0] == short[i]) or (len(w) == 1 and short[i][0] == w)):
            i += 1
    return i == len(short)


def same_author_list(a: Any, b: Any) -> bool:
    """One author list: as many names, in the same order, each surname found in the other's name. Surnames alone,
    "Last, First" and "First Last" mix ("Haller" = "Haller, Melanie"), and so does a surname's last word for a
    multi-word surname ("Wouw" = "van de Wouw"); part of a double surname doesn't ("Kessaci" ≠ "Kessaci-Marmion", D59)."""
    a, b = [str(x) for x in _as_list(a)], [str(x) for x in _as_list(b)]
    def fits(x, y):
        (sx, gx), (sy, gy) = _name_parts(x), _name_parts(y)
        return bool(sx and sy) and set(sx) <= set(sy + gy) and set(sy) <= set(sx + gx)
    return bool(a) and len(a) == len(b) and all(fits(x, y) for x, y in zip(a, b))


def agrees(field: str, a: Any, b: Any) -> bool:
    if field == "authors":  # D61
        return same_author_list(a, b)
    if field == "doi":  # a source writing "...-0 28" for "...-0_28" means the same DOI (46356)
        return normalize_doi(str(a)).replace(" ", "_") == normalize_doi(str(b)).replace(" ", "_")
    if field in ("issn", "isbn"):
        return bool(_ids(a) & _ids(b))  # print vs electronic of the same item both count
    if field == "orcid":
        return _bare_orcid(str(a)) == _bare_orcid(str(b))
    if field == "language":
        return bool(_lang(a) & _lang(b))
    if field == "publication type":
        return _type_fits(a, b)
    if field == OA_FIELD:  # the page's plain "open" (vor-checker) fits any open kind from a database
        oa, ob = _norm(str(a)), _norm(str(b))
        return oa == ob or (oa == "open" and ob in OPEN_KINDS) or (ob == "open" and oa in OPEN_KINDS)
    if field == AFFILIATION:
        return any(_org_tokens(x) & _org_tokens(y) for x in _as_list(a) for y in _as_list(b))
    if field == "keywords":
        ka, kb = {_norm(x) for x in _as_list(a)}, {_norm(x) for x in _as_list(b)}
        return bool(ka and kb) and len(ka & kb) / len(ka | kb) >= 0.6
    if field == "abstract":
        # similarity >= 0.8: the same abstract (typos, hyphenation); below: a different text (decisions.md D24)
        return _title_ratio(" ".join(_as_list(a))[:1500], " ".join(_as_list(b))[:1500]) >= 0.8
    if field in ("publisher", "venue (journal / proceedings / book title)"):
        na, nb = _norm(" ".join(_as_list(a))), _norm(" ".join(_as_list(b)))
        # same name, or one is a whole-word short form of the other ("Springer" / "Springer Nature"). One shared word
        # is not enough ("Cambridge University Press" ≠ "Oxford University Press"): the equivalence judge decides (D40).
        return na == nb or bool(na and nb and (f" {na} " in f" {nb} " or f" {nb} " in f" {na} "))
    if field == URL_FIELD:  # a DOI link and the publisher landing URL of the same DOI agree
        ua, ub = str(a).rstrip("/").lower(), str(b).rstrip("/").lower()
        doi_of = lambda u: normalize_doi(u) if "doi.org/" in u else None
        da, db = doi_of(ua), doi_of(ub)
        # an arXiv DOI (10.48550/arxiv.<id>) is the paper's arxiv.org/abs/<id> page (63633)
        arx = lambda d, u: bool(d and d.startswith("10.48550/arxiv.") and f"arxiv.org/abs/{d[15:]}" in u)
        return ua == ub or bool(da and da in ub) or bool(db and db in ua) or arx(da, ub) or arx(db, ua)
    return _norm(" ".join(_as_list(a))) == _norm(" ".join(_as_list(b)))


def decide(field: str, candidates: list[dict], same=agrees) -> dict:
    """candidates: [{family, source, value, source_url, evidence}]. Returns the decision for one gap.
    same(field, a, b): when two values count as one (method 2 passes ROR-based matching)."""
    if not candidates:
        return {"status": REVIEW_MISSING, "value": None, "families": [], "alternatives": []}
    groups: list[dict] = []
    for c in candidates:
        for g in groups:
            if same(field, g["value"], c["value"]):
                g["support"].append(c)
                break
        else:
            groups.append({"value": c["value"], "support": [c]})
    for g in groups:
        # "weak" sources (e.g. an ORCID name search) are kept for review but never count as a family
        g["families"] = sorted({c["family"] for c in g["support"] if c["family"] != "weak"})
        g["has_vor"] = "vor" in g["families"]
        if g["has_vor"]:  # show the value as printed on the paper / publisher page, not an API's wording
            g["value"] = next(c["value"] for c in g["support"] if c["family"] == "vor")
    groups.sort(key=lambda g: (len(g["families"]), g["has_vor"]), reverse=True)
    best = groups[0]
    strong = [g for g in groups if len(g["families"]) >= 2]
    alternatives = [{"value": g["value"], "families": g["families"],
                     "sources": [c["source_url"] for c in g["support"]]} for g in groups[1:]]
    if len(strong) == 1:
        return {"status": AGREED_VOR if best["has_vor"] else AGREED, "value": best["value"],
                "families": best["families"], "support": best["support"], "alternatives": alternatives}
    status = REVIEW_DISAGREE if len(groups) > 1 else REVIEW_SINGLE
    return {"status": status, "value": best["value"], "families": best["families"], "support": best["support"],
            "alternatives": alternatives}


# ------------------------------------------------------------------ collecting candidates

def gap_key(target: str, field: str, pos: int | None) -> str:
    return f"author{pos}:{field}" if target == "author" else field


def _urls(match: dict) -> dict[str, str | None]:
    oa_id = ((match["openalex"] or {}).get("id") or "").rsplit("/", 1)[-1]
    return {"crossref": f"https://api.crossref.org/works/{match['doi']}" if match["doi"] else None,
            "openalex": f"https://api.openalex.org/works/{oa_id}" if oa_id else None,
            "doi": f"https://doi.org/{match['doi']}" if match["doi"] else None,
            # the Springer API needs a key, so the value names the paper's public page on SpringerLink
            "springer": f"https://link.springer.com/{match['doi']}" if match.get("springer") else None,
            # Scopus's API needs a key: the value names Scopus's record page (UPB licence)
            "scopus": next((l.get("@href") for l in (((match.get("scopus") or {}).get("coredata") or {}).get("link") or [])
                            if l.get("@rel") == "scopus"), None)}


def api_candidates(api: ApiClient, raw: dict, gap: dict, match: dict) -> list[dict]:
    """Every source's value for one gap, re-derived from the cached API records."""
    out, url_of = [], _urls(match)
    if gap["target"] == "paper":
        for src, (val, ev) in paper_values(gap["field"], match, None).items():
            out.append({"family": FAMILY[src], "source": src, "value": val, "source_url": url_of.get(src), "evidence": ev})
        if gap["field"] == URL_FIELD and raw.get("doi"):
            out.append({"family": "ris", "source": "ris", "value": f"https://doi.org/{normalize_doi(raw['doi'])}",
                        "source_url": None, "evidence": "DOI already in RIS"})
        if gap["field"] == "abstract" and not out and (ab := semantic_scholar(api, match["doi"]).get("abstract")):
            out.append({"family": "semanticscholar", "source": "semanticscholar", "value": ab, "evidence": "abstract",
                        "source_url": f"https://api.semanticscholar.org/graph/v1/paper/DOI:{match['doi']}"})  # D38: last resort
        return out
    pos = gap["author_position"]
    cr_a, oa_a = _api_author(match, (raw.get("author") or [])[pos - 1], pos, len(raw.get("author") or []))
    if gap["field"] == "orcid":
        seen = set()
        for src, raw_id in (("crossref", (cr_a or {}).get("ORCID")), ("openalex", ((oa_a or {}).get("author") or {}).get("orcid"))):
            if raw_id:
                oid = _bare_orcid(raw_id)
                out.append({"family": FAMILY[src], "source": src, "value": oid, "source_url": url_of[src],
                            "evidence": f"{src} author ORCID {oid}"})
                seen.add(oid)
        for oid in seen:  # the ORCID record itself is a second, independent family
            if orcid_lists_paper(api, oid, match["doi"], raw.get("title") or ""):
                out.append({"family": "orcid", "source": "orcid", "value": oid,
                            "source_url": f"https://pub.orcid.org/v3.0/{oid}/works",
                            "evidence": "ORCID works list contains this paper"})
        return out
    affs_oa = openalex_affiliations(oa_a or {})
    affs_cr = [_clean_affiliation(a["name"]) for a in (cr_a or {}).get("affiliation") or [] if a.get("name")]
    if affs_cr:
        out.append({"family": "crossref", "source": "crossref", "value": affs_cr, "source_url": url_of["crossref"],
                    "evidence": "author[].affiliation[].name"})
    if affs_oa:
        ror = [{"ror": i["ror"], "name": i.get("display_name")} for i in (oa_a or {}).get("institutions") or [] if i.get("ror")]
        out.append({"family": "openalex", "source": "openalex", "value": affs_oa, "source_url": url_of["openalex"],
                    "evidence": "authorships[].affiliations, one per institution"} | ({"ror": ror} if ror else {}))
    if affs_sc := scopus_affiliations(match.get("scopus"), (raw.get("author") or [])[pos - 1], pos, len(raw.get("author") or [])):
        out.append({"family": "scopus", "source": "scopus", "value": affs_sc, "source_url": url_of.get("scopus"),
                    "evidence": "Scopus authors[].affiliation -> affiliation[].affilname (D65)"})
    return out


# ------------------------------------------------------------------ checking values RIS already has

RIS_CHECKED = ("title", "year", "authors", "venue (journal / proceedings / book title)", "doi", "issn", "isbn",
               "volume", "issue", PAGE_FIRST, PAGE_LAST, "publisher", "abstract", "language", "publication type")
CODE_ONLY = {"language", "publication type"}  # checked against the databases only, never an agent task (D46, D47)


def _check_values(field: str, match: dict) -> dict[str, Any]:
    """{source: value} for one paper field. Title, year, authors and venue are not in paper_values()."""
    oa, cr, sp = match["openalex"] or {}, match["crossref"] or {}, match.get("springer") or {}
    if field == "title":
        return {"crossref": (cr.get("title") or [None])[0], "openalex": oa.get("title")} | ({"springer": sp.get("title")} if sp else {})
    if field == "year":  # the print / issue year (decisions.md D19); OpenAlex always gives the earliest date
        year = lambda k: (((cr.get(k) or {}).get("date-parts") or [[None]])[0] or [None])[0]
        first = year("published-online") or year("issued")  # some records have no published-online, only issued
        online_first = bool(year("published-print") and first and year("published-print") != first)
        return {"crossref": _cr_year(cr), "openalex": None if online_first else oa.get("publication_year")} \
            | ({"springer": springer_year(sp)} if sp else {})
    if field == "authors":  # surnames in printed order
        return {"crossref": [a["family"] for a in cr.get("author") or [] if a.get("family")],
                "openalex": [display_surname((a.get("author") or {}).get("display_name"))
                             for a in oa.get("authorships") or [] if (a.get("author") or {}).get("display_name")]}
    if field == "venue (journal / proceedings / book title)":
        src = (oa.get("primary_location") or {}).get("source") or {}
        # For LNCS-type chapters OpenAlex names the book series, not the proceedings: neither confirms nor contradicts.
        return {"crossref": cr.get("container-title"),
                "openalex": src.get("display_name") if src.get("type") != "book series" else None} \
            | ({"springer": sp.get("publicationName")} if sp else {})  # the book or journal title, never the series (D20)
    return {src: val for src, (val, _) in paper_values(field, match, None).items()}


def _same_surname(a: str | None, b: str | None) -> bool:
    na, nb = _norm(a).replace(" ", ""), _norm(b).replace(" ", "")
    return bool(na and nb) and (na == nb or na.endswith(nb) or nb.endswith(na))


def _ris_agrees(field: str, ris_val: Any, api_val: Any) -> bool:
    if field == "title":
        return _title_ratio(str(ris_val), str(api_val)) >= 0.95
    if field == "year":
        return str(ris_val).strip()[:4] == str(api_val).strip()[:4]
    if field == "authors":
        return len(ris_val) == len(api_val) and all(_same_surname(r, a) for r, a in zip(ris_val, api_val))
    return agrees(field, ris_val, api_val)


def _check(field: str, ris_val: Any, api_vals: dict[str, Any], url_of: dict, same=_ris_agrees) -> dict:
    confirm, differ = [], []
    for src, val in api_vals.items():
        if val in (None, "", []):
            continue
        c = {"family": FAMILY[src], "source": src, "value": val, "source_url": url_of.get(src)}
        (confirm if same(field, ris_val, val) else differ).append(c)
    fams = sorted({c["family"] for c in confirm})
    status = (REVIEW_DISAGREE if differ else AGREED if len(fams) >= 2 else REVIEW_SINGLE if fams else REVIEW_MISSING)
    return {"status": status, "value": ris_val, "families": fams, "support": confirm,
            "alternatives": [{"value": c["value"], "families": [c["family"]], "sources": [c["source_url"]]} for c in differ]}


def ris_checks(api: ApiClient, raw: dict, ris_fields: dict[str, Any], match: dict) -> dict[str, dict]:
    """Check each value RIS already has against every API that has it (RIS is the original)."""
    url_of, out = _urls(match), {}
    for field, ris_val in ris_fields.items():
        if field == "authors":
            ris_val = [a.get("last_name") for a in raw.get("author") or []]
        out[field] = _check(field, ris_val, _check_values(field, match), url_of)
    for pos, a in enumerate(raw.get("author") or [], start=1):
        cr_a, oa_a = _api_author(match, a, pos, len(raw.get("author") or []))
        names = {"crossref": " ".join(x for x in ((cr_a or {}).get("given"), (cr_a or {}).get("family")) if x),
                 "openalex": ((oa_a or {}).get("author") or {}).get("display_name")}
        # Same surname and same first initial; RIS often has the full first name, APIs the initial.
        same_name = lambda _f, r, v: _same_surname(r.get("last_name"), display_surname(v)) and \
            _norm(r.get("first_name"))[:1] == _norm(display_given(v) or v)[:1]
        out[f"author{pos}:name"] = _check("name", a, names, url_of, same_name) | {"value": a.get("full_name")}
        if a.get("orcid"):
            oid = _bare_orcid(a["orcid"])
            ids = {"crossref": (cr_a or {}).get("ORCID"), "openalex": ((oa_a or {}).get("author") or {}).get("orcid")}
            d = _check("orcid", oid, {k: _bare_orcid(v) for k, v in ids.items() if v}, url_of, lambda f, x, y: agrees(f, x, y))
            if orcid_lists_paper(api, oid, match["doi"], raw.get("title") or ""):  # the person's own works list
                d["support"].append({"family": "orcid", "source": "orcid", "value": oid,
                                     "source_url": f"https://pub.orcid.org/v3.0/{oid}/works"})
                d["families"] = sorted({c["family"] for c in d["support"]})
                if not d["alternatives"]:
                    d["status"] = AGREED if len(d["families"]) >= 2 else REVIEW_SINGLE
            out[f"author{pos}:orcid"] = d
    return out


def landing_hosts(api: ApiClient, doi: str | None) -> list[str]:
    if not doi:
        return []
    hosts = list(PUBLISHER_HOSTS.get(doi.split("/")[0], []))
    data = api.get_json(f"https://doi.org/api/handles/{doi}") or {}
    for v in data.get("values") or []:
        if v.get("type") == "URL":
            h = urlparse((v.get("data") or {}).get("value") or "").hostname
            if h:
                hosts.append(h)
    return sorted(set(h.removeprefix("www.") for h in hosts))
