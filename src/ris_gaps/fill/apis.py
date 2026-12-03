"""Steps 1-3: match each paper in the free APIs, collect candidate values, decide what goes to web search."""

from __future__ import annotations

import hashlib
import html
import math
import random
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import quote

from .formats import check_value, normalize_doi, pages_consistent
from .http import ApiClient

OPENALEX = "https://api.openalex.org"
CROSSREF = "https://api.crossref.org"
UNPAYWALL = "https://api.unpaywall.org/v2"
ORCID_API = "https://pub.orcid.org/v3.0"

TITLE_MATCH = 0.9
URL_FIELD = "full-text / landing-page url"
PAGE_FIRST = "first page (or article number)"
PAGE_LAST = "last page (or article number)"
AFFILIATION = "affiliation at time of publication"

# Fields no API holds in the form RIS needs (PRD 5.3, `unreliable_for_field`).
WEB_ONLY = {"keywords", "peer-reviewed flag"}
# Fields that may skip the verifier when Crossref and OpenAlex agree (PRD 5.6). issn only for journals.
SKIP_FIELDS = {"doi", "volume", "issue", PAGE_FIRST, PAGE_LAST, "issn", "isbn", "publisher",
               "open-access status", URL_FIELD}
SPOT_CHECK_SHARE = 0.10


def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", html.unescape(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _title_ratio(a: str | None, b: str | None) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _year(work_year: Any) -> int | None:
    try:
        return int(work_year)
    except (TypeError, ValueError):
        return None


def _surnames_cr(msg: dict) -> list[str]:
    return [_norm(a.get("family")) for a in msg.get("author") or []]


def _surnames_oa(work: dict) -> list[str]:
    return [_norm((a.get("author") or {}).get("display_name", "").split(" ")[-1])
            for a in work.get("authorships") or []]


def _cr_year(msg: dict) -> int | None:
    for key in ("published-print", "published-online", "issued", "published"):
        parts = (msg.get(key) or {}).get("date-parts") or [[None]]
        if parts[0] and parts[0][0]:
            return parts[0][0]
    return None


def identity(record: dict, title: str | None, year: int | None, surnames: list[str]) -> dict:
    ris_year = _year(record.get("year"))
    first = _norm((record.get("author") or [{}])[0].get("last_name"))
    ratio = round(_title_ratio(record.get("title"), title), 3)
    year_ok = ris_year is None or year is None or abs(ris_year - year) <= 1
    author_ok = not first or any(first == s or first in s or s in first for s in surnames if s)
    return {"title_ratio": ratio, "year_ok": year_ok, "first_author_ok": author_ok,
            "passed": ratio >= TITLE_MATCH and year_ok and author_ok}


# ---------------------------------------------------------------- matching

def match_paper(api: ApiClient, record: dict) -> dict:
    """Find the paper in OpenAlex and Crossref. Returns {'status', 'doi', 'openalex', 'crossref', 'identity'}."""
    doi = normalize_doi(record.get("doi"))
    year = _year(record.get("year"))
    title = record.get("title") or ""
    oa = cr = None

    if doi:
        oa = api.get_json(f"{OPENALEX}/works/doi:{doi}")
        cr_resp = api.get_json(f"{CROSSREF}/works/{quote(doi, safe='/')}")
        cr = (cr_resp or {}).get("message")
    else:
        params = {"search": title, "per-page": 5}
        if year:
            params["filter"] = f"publication_year:{year - 1}-{year + 1}"
        results = (api.get_json(f"{OPENALEX}/works", params) or {}).get("results") or []
        for w in results:
            if identity(record, w.get("title"), _year(w.get("publication_year")), _surnames_oa(w))["passed"]:
                oa = w
                break
        first = (record.get("author") or [{}])[0].get("last_name") or ""
        params = {"query.bibliographic": title, "query.author": first, "rows": 5}
        if year:
            params["filter"] = f"from-pub-date:{year - 1},until-pub-date:{year + 1}"
        items = ((api.get_json(f"{CROSSREF}/works", params) or {}).get("message") or {}).get("items") or []
        for m in items:
            if identity(record, (m.get("title") or [""])[0], _cr_year(m), _surnames_cr(m))["passed"]:
                cr = m
                break
        # Use the DOI one source found to fetch the other.
        found = normalize_doi((oa or {}).get("doi")) or normalize_doi((cr or {}).get("DOI"))
        if found:
            doi = found
            if oa is None:
                oa = api.get_json(f"{OPENALEX}/works/doi:{doi}")
            if cr is None:
                cr = (api.get_json(f"{CROSSREF}/works/{quote(doi, safe='/')}") or {}).get("message")

    checks = {}
    if oa:
        checks["openalex"] = identity(record, oa.get("title"), _year(oa.get("publication_year")), _surnames_oa(oa))
        if not checks["openalex"]["passed"]:
            oa = None
    if cr:
        checks["crossref"] = identity(record, (cr.get("title") or [""])[0], _cr_year(cr), _surnames_cr(cr))
        if not checks["crossref"]["passed"]:
            cr = None
    if oa and cr and normalize_doi(oa.get("doi")) != normalize_doi(cr.get("DOI")):
        checks["doi_mismatch"] = [oa.get("doi"), cr.get("DOI")]
    if not doi:
        doi = normalize_doi((oa or {}).get("doi")) or normalize_doi((cr or {}).get("DOI"))
    return {"status": "found" if (oa or cr) else "no_match", "doi": doi, "openalex": oa, "crossref": cr,
            "identity": checks}


# ---------------------------------------------------------------- extraction helpers

def _jats_to_text(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"<jats:title>.*?</jats:title>", " ", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip() or None


def _inverted_to_text(inv: dict | None) -> str | None:
    if not inv:
        return None
    words = sorted((pos, w) for w, positions in inv.items() for pos in positions)
    return " ".join(w for _, w in words) or None


def _split_page(page: str | None) -> tuple[str | None, str | None]:
    if not page:
        return None, None
    parts = [p for p in re.split(r"\s*[-‐-―−]+\s*", str(page).strip()) if p]
    return (parts[0] if parts else None), (parts[1] if len(parts) > 1 else None)


def _same(field: str, a: Any, b: Any) -> bool:
    if field in ("issn", "isbn"):
        norm = lambda v: {re.sub(r"[-\s]", "", str(x)).upper() for x in (v if isinstance(v, list) else [v])}
        return norm(a) == norm(b)
    if field == "doi":
        return normalize_doi(str(a)) == normalize_doi(str(b))
    return _norm(str(a)) == _norm(str(b))


def _abstract_incomplete(text: str) -> bool:
    return len(text) < 300 or not text.rstrip().endswith((".", "?", "!", ")", "]"))


def _source_urls(match: dict, contact: str | None) -> dict:
    doi = match["doi"]
    oa_id = ((match["openalex"] or {}).get("id") or "").rsplit("/", 1)[-1]
    return {
        "crossref": f"{CROSSREF}/works/{doi}" if doi else None,
        "openalex": f"{OPENALEX}/works/{oa_id}" if oa_id else None,
        "unpaywall": f"{UNPAYWALL}/{doi}?email={contact}" if doi and contact else None,
        "doi": f"https://doi.org/{doi}" if doi else None,
    }


# ---------------------------------------------------------------- per-field candidates

def paper_values(field: str, match: dict, unpaywall: dict | None) -> dict[str, tuple[Any, str]]:
    """{source: (value, evidence)} for one paper-level field, from every API that has it."""
    oa, cr = match["openalex"] or {}, match["crossref"] or {}
    biblio = oa.get("biblio") or {}
    src = ((oa.get("primary_location") or {}).get("source") or {})
    out: dict[str, tuple[Any, str]] = {}

    def put(source, value, evidence):
        if value not in (None, "", []):
            out[source] = (value, evidence)

    if field == "doi":
        put("crossref", normalize_doi(cr.get("DOI")), f'DOI = "{cr.get("DOI")}"')
        put("openalex", normalize_doi(oa.get("doi")), f'doi = "{oa.get("doi")}"')
    elif field == "volume":
        put("crossref", cr.get("volume"), f'volume = "{cr.get("volume")}"')
        put("openalex", biblio.get("volume"), f'biblio.volume = "{biblio.get("volume")}"')
    elif field == "issue":
        put("crossref", cr.get("issue"), f'issue = "{cr.get("issue")}"')
        put("openalex", biblio.get("issue"), f'biblio.issue = "{biblio.get("issue")}"')
    elif field in (PAGE_FIRST, PAGE_LAST):
        first, last = _split_page(cr.get("page"))
        if cr.get("article-number"):
            put("crossref", cr["article-number"], f'article-number = "{cr["article-number"]}"')
        else:
            put("crossref", first if field == PAGE_FIRST else last, f'page = "{cr.get("page")}"')
        key = "first_page" if field == PAGE_FIRST else "last_page"
        put("openalex", biblio.get(key), f'biblio.{key} = "{biblio.get(key)}"')
    elif field == "issn":
        put("crossref", cr.get("ISSN"), f'ISSN = {cr.get("ISSN")}, issn-type = {cr.get("issn-type")}')
        put("openalex", src.get("issn"), f'primary_location.source.issn = {src.get("issn")}')
    elif field == "isbn":
        put("crossref", cr.get("ISBN"), f'ISBN = {cr.get("ISBN")}, isbn-type = {cr.get("isbn-type")}')
    elif field == "publisher":
        # OpenAlex host_organization is the parent company, so it is not compared with Crossref.
        put("crossref", cr.get("publisher"), f'publisher = "{cr.get("publisher")}"')
    elif field == "publisher place":
        put("crossref", cr.get("publisher-location"), f'publisher-location = "{cr.get("publisher-location")}"')
    elif field == "editors":
        eds = [" ".join(x for x in (e.get("given"), e.get("family")) if x) for e in cr.get("editor") or []]
        put("crossref", eds, f"editor = {eds}")
    elif field == "abstract":
        put("crossref", _jats_to_text(cr.get("abstract")), "abstract (JATS)")
        put("openalex", _inverted_to_text(oa.get("abstract_inverted_index")), "abstract_inverted_index (rebuilt)")
    elif field == "open-access status":
        if unpaywall:
            put("unpaywall", unpaywall.get("oa_status"),
                f'oa_status = "{unpaywall.get("oa_status")}", is_oa = {unpaywall.get("is_oa")}')
        oa_access = oa.get("open_access") or {}
        put("openalex", oa_access.get("oa_status"),
            f'open_access.oa_status = "{oa_access.get("oa_status")}", oa_url = {oa_access.get("oa_url")}')
    elif field == URL_FIELD:
        if match["doi"]:
            put("doi", f"https://doi.org/{match['doi']}", "canonical DOI link")
        landing = (oa.get("primary_location") or {}).get("landing_page_url")
        put("openalex", landing, f'primary_location.landing_page_url = "{landing}"')
    elif field == "language":  # ISO 639-1 in both; compared with RIS's ISO 639-2 by agrees() (D46)
        put("crossref", cr.get("language"), f'language = "{cr.get("language")}"')
        put("openalex", oa.get("language"), f'language = "{oa.get("language")}"')
    elif field == "publication type":  # each database's own type name; agrees() maps it to RIS's types (D47)
        put("crossref", cr.get("type"), f'type = "{cr.get("type")}"')
        put("openalex", oa.get("type"), f'type = "{oa.get("type")}"')
    return out


def orcid_lists_paper(api: ApiClient, orcid: str, doi: str | None, title: str) -> bool:
    oid = re.sub(r"^https?://orcid\.org/", "", orcid)
    works = api.get_json(f"{ORCID_API}/{oid}/works") or {}
    for group in works.get("group") or []:
        for summary in group.get("work-summary") or []:
            ids = ((summary.get("external-ids") or {}).get("external-id")) or []
            if doi and any(i.get("external-id-type") == "doi" and normalize_doi(i.get("external-id-value")) == doi
                           for i in ids):
                return True
            t = (((summary.get("title") or {}).get("title")) or {}).get("value")
            if _title_ratio(t, title) >= TITLE_MATCH:
                return True
    return False


def _api_author(match: dict, ris_author: dict, position: int) -> tuple[dict | None, dict | None]:
    """The Crossref and OpenAlex author entries for one RIS author (by surname, then position)."""
    last = _norm(ris_author.get("last_name"))
    cr_authors = (match["crossref"] or {}).get("author") or []
    oa_authors = (match["openalex"] or {}).get("authorships") or []

    def pick(entries, surname_of):
        if not last:
            return entries[position - 1] if 0 < position <= len(entries) else None
        key = last.replace(" ", "")
        names = [(surname_of(e) or "").replace(" ", "") for e in entries]
        hits = [i for i, n in enumerate(names) if n == key]
        if not hits:  # spelling variants ("garciaperez" / "perez"): only if exactly one entry fits; "li" ≠ "ligges"
            hits = [i for i, n in enumerate(names) if min(len(n), len(key)) >= 4 and (key in n or n in key)]
            if len(hits) != 1:
                return None
        return entries[min(hits, key=lambda i: abs(i + 1 - position))]  # two "Wang"s: the nearest position

    cr = pick(cr_authors, lambda a: _norm(a.get("family")))
    oa = pick(oa_authors, lambda a: _norm((a.get("author") or {}).get("display_name", "").split(" ")[-1]))
    return cr, oa


# ---------------------------------------------------------------- work file

def build_work(api: ApiClient, report_rec: dict, raw: dict, contact: str | None,
               include_authors: bool = True, verify_all: bool = False, required_only: bool = False) -> dict:
    match = match_paper(api, raw)
    urls = _source_urls(match, contact)
    doi_exists = lambda d: bool((api.get_json(f"https://doi.org/api/handles/{d}") or {}).get("responseCode") == 1)
    unpaywall = api.get_json(f"{UNPAYWALL}/{match['doi']}", {"email": contact}) if match["doi"] and contact else None

    gaps = ([{"target": "paper", "field": m["field"], "level": "required"} for m in report_rec["missing_required"]]
            + [{"target": "paper", "field": m["field"], "level": "optional"} for m in report_rec["missing_optional"]])
    if include_authors:
        for a in report_rec["authors"]:
            for m in a["missing"]:
                if m["field"] in ("orcid", AFFILIATION):
                    gaps.append({"target": "author", "author_position": a["position"],
                                 "author_name": a["full_name"], "field": m["field"], "level": "author"})

    api_candidates, web_gaps = [], []
    is_journal = raw.get("type") in ("journal_article", "review", "newspaper_article")

    for gap in gaps:
        field = gap["field"]
        key = {k: gap[k] for k in ("target", "author_position", "author_name", "field", "level") if k in gap}

        if match["status"] == "no_match":
            web_gaps.append(key | {"reason": "no_match"})
            continue
        if gap["target"] == "paper" and field in WEB_ONLY:
            web_gaps.append(key | {"reason": "unreliable_for_field"})
            continue

        if gap["target"] == "paper":
            values = paper_values(field, match, unpaywall)
        else:
            values = _author_values(api, match, raw, gap)
            if values == "orcid_unconfirmed":
                web_gaps.append(key | {"reason": "orcid_unconfirmed"})
                continue

        if not values:
            web_gaps.append(key | {"reason": "empty"})
            continue

        order = ["crossref", "doi", "unpaywall", "orcid", "openalex"]
        primary = min(values, key=lambda s: order.index(s) if s in order else 99)
        value, evidence = values[primary]
        others = {s: v for s, (v, _) in values.items() if s != primary}
        agreeing = [s for s, v in others.items() if _same(field, value, v)]
        conflicting = {s: v for s, v in others.items() if not _same(field, value, v)}

        if conflicting and field not in (URL_FIELD, AFFILIATION, "abstract"):
            web_gaps.append(key | {"reason": "conflict", "api_values": {primary: value} | conflicting})
            continue
        problem = check_value("orcid" if field == "orcid" else field, value,
                              doi_exists if field == "doi" else None)
        if problem:
            web_gaps.append(key | {"reason": "format_failed", "api_values": {primary: value}, "detail": problem})
            continue
        if field == "abstract":
            if _abstract_incomplete(value):
                alt = next((v for v in others.values() if not _abstract_incomplete(v)), None)
                if alt is None:
                    web_gaps.append(key | {"reason": "incomplete", "api_values": {primary: value[:200] + "…"}})
                    continue
                primary, value = next(s for s, v in others.items() if v == alt), alt
                evidence = values[primary][1]
        if field == PAGE_LAST and gap["target"] == "paper":
            first = paper_values(PAGE_FIRST, match, unpaywall).get(primary, (None,))[0]
            if first is not None and not pages_consistent(first, value):
                web_gaps.append(key | {"reason": "format_failed", "detail": f"first page {first} > last page {value}"})
                continue

        skip = (not verify_all and gap["target"] == "paper" and field in SKIP_FIELDS and bool(agreeing)
                and (field != "issn" or is_journal))
        if field == URL_FIELD and primary == "doi":
            # The DOI link is as good as the DOI: skip if RIS had the DOI or the DOI itself was agreed on.
            skip = not verify_all and (bool(raw.get("doi")) or bool(agreeing))
        api_candidates.append(key | {
            "value": value, "source": primary,
            "source_url": _source_url(primary, value, urls),
            "evidence": evidence, "agreeing_sources": agreeing, "skip_verifier": skip,
        })

    # Spot-check a share of the skipped values (PRD 5.6), deterministically per record.
    skipped = [c for c in api_candidates if c["skip_verifier"]]
    if skipped:
        rng = random.Random(int(hashlib.sha1(str(report_rec["ris_id"]).encode()).hexdigest(), 16))
        for c in rng.sample(skipped, math.ceil(len(skipped) * SPOT_CHECK_SHARE)):
            c["spot_check"] = True

    oa, cr = match["openalex"] or {}, match["crossref"] or {}
    return {
        "ris_id": report_rec["ris_id"],
        "ris_url": report_rec["ris_url"],
        "type": raw.get("type"),
        "year": raw.get("year"),
        "title": raw.get("title"),
        "venue": raw.get("publication"),
        "ris_doi": raw.get("doi"),
        "authors": [{"position": i, "first_name": a.get("first_name"), "last_name": a.get("last_name"),
                     "orcid": a.get("orcid")} for i, a in enumerate(raw.get("author") or [], start=1)],
        "ris_values": {k: raw.get(k) for k in ("publication", "publisher", "place", "page", "volume", "issue",
                                               "publication_identifier") if raw.get(k)},
        "match": {
            "status": match["status"],
            "doi": match["doi"],
            "openalex_id": oa.get("id"),
            "crossref_doi": cr.get("DOI"),
            "canonical_link": urls["doi"] or (oa.get("primary_location") or {}).get("landing_page_url"),
            "identity": match["identity"],
            "api_record_urls": {k: v for k, v in urls.items() if v and k != "unpaywall"},
            "container_title": cr.get("container-title"),
        },
        "api_candidates": api_candidates,
        "web_gaps": [g for g in web_gaps if not (required_only and g["level"] == "optional")],
        # Optional fields the APIs could not fill, left out of the web search by --required-only.
        "not_searched": [g for g in web_gaps if required_only and g["level"] == "optional"],
    }


def _source_url(source: str, value: Any, urls: dict) -> str | None:
    if source == "orcid":
        return f"{ORCID_API}/{_bare_orcid(str(value))}/works"
    return urls.get(source)


def _author_values(api: ApiClient, match: dict, raw: dict, gap: dict):
    pos = gap["author_position"]
    ris_author = (raw.get("author") or [])[pos - 1]
    cr_a, oa_a = _api_author(match, ris_author, pos)
    out: dict[str, tuple[Any, str]] = {}
    if gap["field"] == "orcid":
        cr_orcid = (cr_a or {}).get("ORCID")
        oa_orcid = ((oa_a or {}).get("author") or {}).get("orcid")
        if cr_orcid and (cr_a or {}).get("authenticated-orcid"):
            out["crossref"] = (_bare_orcid(cr_orcid), f"author[{pos}].ORCID = {cr_orcid} (authenticated)")
        candidate = cr_orcid or oa_orcid
        if candidate and "crossref" not in out:
            if orcid_lists_paper(api, candidate, match["doi"], raw.get("title") or ""):
                out["orcid"] = (_bare_orcid(candidate), "ORCID works list contains this paper")
            else:
                return "orcid_unconfirmed"
        if oa_orcid and out and "openalex" not in out:
            out["openalex"] = (_bare_orcid(oa_orcid), f"authorships[{pos}].author.orcid = {oa_orcid}")
        return out
    # affiliation: what is printed on the paper
    raw_affs = (oa_a or {}).get("raw_affiliation_strings") or []
    if raw_affs:
        out["openalex"] = ([_clean_affiliation(a) for a in raw_affs], "authorships[].raw_affiliation_strings")
    cr_affs = [_clean_affiliation(a["name"]) for a in (cr_a or {}).get("affiliation") or [] if a.get("name")]
    if cr_affs:
        out["crossref"] = (cr_affs, "author[].affiliation[].name")
    return out


def semantic_scholar(api: ApiClient, doi: str | None) -> dict:
    """Semantic Scholar's record (abstract, free PDF link). Used only when no other source has the value (D38)."""
    return (api.get_json(f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}",
                         {"fields": "abstract,openAccessPdf"}) or {}) if doi else {}


def _clean_affiliation(text: str) -> str:
    text = re.sub(r"\S+@\S+", "", html.unescape(text))  # some deposits append the author's email
    return re.sub(r"\s+", " ", text).strip(" ,;")


def _bare_orcid(orcid: str) -> str:
    return re.sub(r"^https?://orcid\.org/", "", orcid.strip())
