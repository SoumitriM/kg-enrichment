"""True metadata from Crossref (publisher-deposited) and OpenAlex (flagged fallback), each value with its source."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from ..fill.apis import CROSSREF, OPENALEX, _cr_year, _inverted_to_text, _jats_to_text, _norm, _split_page, _title_ratio
from ..fill.formats import normalize_doi
from ..fill.http import ApiClient


def _surname(name: str) -> str:
    """Surname key from 'Last, First' or 'First Last'."""
    name = name.strip()
    last = name.split(",")[0] if "," in name else name.split(" ")[-1]
    return _norm(last).replace(" ", "")


def kg_surnames(kg: dict) -> set[str]:
    return {_surname(n) for a in kg["authors"] for n in a["names"]}


def _plausible(kg: dict, title: str | None, year: Any, surnames: list[str]) -> dict:
    kg_title = max(kg["title"], key=lambda t: _title_ratio(t, title), default="")
    ratio = round(_title_ratio(kg_title, title), 3)
    try:
        year_ok = abs(int(kg["year"][0]) - int(year)) <= 1
    except (TypeError, ValueError, IndexError):
        year_ok = True
    overlap = sorted(kg_surnames(kg) & {s.replace(" ", "") for s in surnames})
    return {"title_ratio": ratio, "year_ok": year_ok, "shared_authors": overlap,
            "passed": ratio >= 0.9 and year_ok and bool(overlap)}


def find_records(api: ApiClient, kg: dict) -> dict:
    """Crossref and OpenAlex records for the KG paper: by KG DOI, else by title search."""
    dois = sorted({normalize_doi(d) for d in kg["identifiers"].get("doi", []) if d})
    title = kg["title"][0] if kg["title"] else ""
    cr = oa = None
    lookups = []
    for doi in dois:
        cr = cr or (api.get_json(f"{CROSSREF}/works/{quote(doi, safe='/')}") or {}).get("message")
        oa = oa or api.get_json(f"{OPENALEX}/works/doi:{doi}")
        lookups.append(f"doi:{doi}")
    if not cr and title:
        items = ((api.get_json(f"{CROSSREF}/works", {"query.bibliographic": title, "rows": 5}) or {})
                 .get("message") or {}).get("items") or []
        cr = next((m for m in items if _plausible(kg, (m.get("title") or [""])[0], _cr_year(m),
                                                    [_norm(a.get("family")) for a in m.get("author") or []])["passed"]), None)
        lookups.append("crossref title search")
    if not oa and title:
        results = (api.get_json(f"{OPENALEX}/works", {"search": title, "per-page": 5}) or {}).get("results") or []
        oa = next((w for w in results if _plausible(kg, w.get("title"), w.get("publication_year"),
                                                     [_surname(a["author"]["display_name"]) for a in w.get("authorships") or []])["passed"]), None)
        lookups.append("openalex title search")

    checks = {}
    if cr:
        checks["crossref"] = _plausible(kg, (cr.get("title") or [""])[0], _cr_year(cr),
                                        [_norm(a.get("family")) for a in cr.get("author") or []])
        cr = cr if checks["crossref"]["passed"] else None
    if oa:
        checks["openalex"] = _plausible(kg, oa.get("title"), oa.get("publication_year"),
                                        [_surname(a["author"]["display_name"]) for a in oa.get("authorships") or []])
        oa = oa if checks["openalex"]["passed"] else None
    return {"crossref": cr, "openalex": oa, "lookups": lookups, "identity": checks}


def _person_cr(a: dict) -> dict:
    return {"name": " ".join(x for x in (a.get("given"), a.get("family")) if x), "surname": _norm(a.get("family")).replace(" ", ""),
            "orcid": re.sub(r"^https?://orcid\.org/", "", a.get("ORCID") or "") or None,
            "affiliations": [x["name"] for x in a.get("affiliation") or [] if x.get("name")]}


def _person_oa(a: dict) -> dict:
    name = (a.get("author") or {}).get("display_name") or a.get("raw_author_name") or ""
    return {"name": name, "surname": _surname(name),
            "orcid": re.sub(r"^https?://orcid\.org/", "", (a.get("author") or {}).get("orcid") or "") or None,
            "affiliations": a.get("raw_affiliation_strings") or []}


def truth_values(records: dict) -> dict[str, list[dict]]:
    """{field: [{value, source, source_type, source_url, evidence}]}, Crossref first, OpenAlex flagged as fallback."""
    cr, oa = records["crossref"], records["openalex"]
    out: dict[str, list[dict]] = {}

    def add(field, value, source, evidence):
        if value in (None, "", [], {}):
            return
        url = (f"{CROSSREF}/works/{cr['DOI']}" if source == "crossref"
               else f"{OPENALEX}/works/{oa['id'].rsplit('/', 1)[-1]}")
        out.setdefault(field, []).append({
            "value": value, "source": source, "source_type": "crossref" if source == "crossref" else "openalex_fallback",
            "source_url": url, "evidence": evidence})

    if cr:
        start, end = _split_page(cr.get("page"))
        add("title", (cr.get("title") or [None])[0], "crossref", "title")
        add("year", _cr_year(cr), "crossref", "published-print / published-online / issued")
        add("doi", normalize_doi(cr.get("DOI")), "crossref", "DOI")
        add("authors", [_person_cr(a) for a in cr.get("author") or []], "crossref", "author")
        add("editors", [_person_cr(a) for a in cr.get("editor") or []], "crossref", "editor")
        add("venue", cr.get("container-title"), "crossref", "container-title")
        add("volume", cr.get("volume"), "crossref", "volume")
        add("issue", cr.get("issue"), "crossref", "issue")
        add("page_start", start, "crossref", f"page = {cr.get('page')}")
        add("page_end", end, "crossref", f"page = {cr.get('page')}")
        add("issn", cr.get("issn-type") or cr.get("ISSN"), "crossref", "issn-type")
        add("isbn", cr.get("isbn-type") or cr.get("ISBN"), "crossref", "isbn-type")
        add("publisher", cr.get("publisher"), "crossref", "publisher")
        add("publisher_place", cr.get("publisher-location"), "crossref", "publisher-location")
        add("language", cr.get("language"), "crossref", "language")
        add("abstract", _jats_to_text(cr.get("abstract")), "crossref", "abstract")
        add("publication_type", cr.get("type"), "crossref", "type")
    if oa:
        biblio = oa.get("biblio") or {}
        src = (oa.get("primary_location") or {}).get("source") or {}
        add("title", oa.get("title"), "openalex", "title")
        add("year", oa.get("publication_year"), "openalex", "publication_year")
        add("doi", normalize_doi(oa.get("doi")), "openalex", "doi")
        add("authors", [_person_oa(a) for a in oa.get("authorships") or []], "openalex", "authorships")
        add("venue", [src.get("display_name")] if src.get("display_name") else None, "openalex", "primary_location.source")
        add("volume", biblio.get("volume"), "openalex", "biblio.volume")
        add("issue", biblio.get("issue"), "openalex", "biblio.issue")
        add("page_start", biblio.get("first_page"), "openalex", "biblio.first_page")
        add("page_end", biblio.get("last_page"), "openalex", "biblio.last_page")
        add("issn", src.get("issn"), "openalex", "primary_location.source.issn")
        add("publisher", src.get("host_organization_name"), "openalex", "source.host_organization_name")
        add("language", oa.get("language"), "openalex", "language")
        add("abstract", _inverted_to_text(oa.get("abstract_inverted_index")), "openalex", "abstract_inverted_index")
        add("open_access", (oa.get("open_access") or {}).get("oa_status"), "openalex", "open_access.oa_status")
        add("publication_type", oa.get("type"), "openalex", "type")
    return out
