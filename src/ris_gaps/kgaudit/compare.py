"""Compare KG values with the true values, field by field, and note whether an error already exists in RIS."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from ..fill.apis import _norm, _title_ratio
from ..fill.formats import isbn_ok, issn_ok, normalize_doi
from .truth import _surname

MATCH, MINOR, MISMATCH = "match", "minor_difference", "mismatch"
KG_MISSING, KG_EXTRA, TRUTH_MISSING, BOTH_ABSENT = "kg_missing", "kg_extra", "truth_missing", "both_absent"
NOT_COMPARABLE = "not_comparable"

# Truth precedence (user decision 2026-10-19): paper/publisher > Crossref > OpenAlex (flagged).
RANK = {"publisher": 0, "paper_pdf": 0, "crossref": 1, "index": 2, "repository": 2, "openalex_fallback": 3, "other": 4}

KG_TYPE = {  # Crossref/OpenAlex type -> KG publicationType it should map to
    "journal-article": "Journalartikel", "article": "Journalartikel",
    "proceedings-article": "conference paper (no KG type)", "book-chapter": "Sammelbandbeitrag",
    "book": "Monographie", "edited-book": "Sammelband", "proceedings": "Konferenzband",
}

GENERIC_ORG_WORDS = {"university", "universitat", "universitaet", "universite", "of", "the", "and", "for", "tu",
                     "technische", "technical", "institute", "institut", "department", "dept", "fakultat",
                     "faculty", "fachbereich", "chair", "lehrstuhl", "school", "germany", "deutschland", "uk",
                     "united", "kingdom", "college", "centre", "center", "group", "research", "science", "sciences"}


def best_truth(truth: dict[str, list[dict]], field: str) -> dict | None:
    cands = truth.get(field) or []
    return min(cands, key=lambda c: RANK.get(c["source_type"], 9)) if cands else None


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _issn8(v: str) -> str:
    return re.sub(r"[^0-9X]", "", str(v).upper())


def _isbn13(v: str) -> str:
    s = re.sub(r"[^0-9X]", "", str(v).upper())
    if len(s) == 10:
        core = "978" + s[:9]
        check = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core)) % 10) % 10
        return core + str(check)
    return s


def _values(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            out.append(x["value"] if isinstance(x, dict) and "value" in x else x)
        return [str(x) for x in out if x not in (None, "")]
    return [str(v)]


def _org_tokens(s: str) -> set[str]:
    return {t for t in _norm(s).split() if t not in GENERIC_ORG_WORDS and len(t) > 2}


def _result(field, status, kg_value, truth, note=None, **extra) -> dict:
    r = {"field": field, "status": status, "kg_value": kg_value,
         "true_value": truth["value"] if truth else None,
         "source_type": truth["source_type"] if truth else None,
         "source_url": truth["source_url"] if truth else None,
         "evidence": truth.get("evidence") if truth else None}
    if note:
        r["note"] = note
    return r | extra


def compare_simple(field: str, kg_vals: list[str], truth: dict | None, norm=_norm) -> dict:
    kg_vals = list(dict.fromkeys(v for v in kg_vals if v not in (None, "")))
    tv = _values(truth["value"]) if truth else []
    if not kg_vals and not tv:
        return _result(field, BOTH_ABSENT if truth is None else TRUTH_MISSING, None, truth)
    if not tv:
        return _result(field, TRUTH_MISSING, kg_vals, truth)
    if not kg_vals:
        return _result(field, KG_MISSING, None, truth)
    if any(norm(k) == norm(t) for k in kg_vals for t in tv):
        status = MATCH
    elif any(_ratio(k, t) >= 0.9 for k in kg_vals for t in tv):
        status = MINOR
    else:
        status = MISMATCH
    extra = {"kg_multiple_values": kg_vals} if len({norm(k) for k in kg_vals}) > 1 else {}
    return _result(field, status, kg_vals[0] if len(kg_vals) == 1 else kg_vals, truth, **extra)


def compare_paper(kg: dict, truth: dict[str, list[dict]], ris: dict | None) -> dict:
    fields: list[dict] = []
    issues: list[dict] = []  # structural problems in the KG, independent of the true values

    # ---- title, year, doi
    t = best_truth(truth, "title")
    fields.append(compare_simple("title", kg["title"], t))
    if len(set(kg["title"])) > 1:
        issues.append({"field": "title", "issue": "multiple title variants", "values": kg["title"]})
    fields.append(compare_simple("year", kg["year"], best_truth(truth, "year")))
    if len(set(kg["year"])) > 1:
        issues.append({"field": "year", "issue": "multiple years", "values": kg["year"]})
    kg_dois = sorted({normalize_doi(d) for d in kg["identifiers"].get("doi", [])})
    fields.append(compare_simple("doi", kg_dois, best_truth(truth, "doi"), norm=lambda x: normalize_doi(x) or ""))
    if len(kg["identifiers"].get("doi", [])) > len(kg_dois):
        issues.append({"field": "doi", "issue": "same DOI stored more than once (case variants)",
                       "values": kg["identifiers"]["doi"]})

    # ---- venue, volume, issue, pages
    venue_names = [n for v in kg["venue"] for n in v["names"]]
    tv = best_truth(truth, "venue")
    r = compare_simple("venue", venue_names, tv)
    if r["status"] == MISMATCH and tv:  # container-title often holds series + volume title; accept containment
        if any(_norm(k) in _norm(x) or _norm(x) in _norm(k) for k in venue_names for x in _values(tv["value"])):
            r["status"] = MINOR
    fields.append(r)
    if len(kg["venue"]) > 1:
        issues.append({"field": "venue", "issue": f"{len(kg['venue'])} venue nodes", "values": venue_names})
    for f in ("volume", "issue", "page_start", "page_end"):
        fields.append(compare_simple(f, kg[f], best_truth(truth, f)))
    try:
        if kg["number_of_pages"] and int(kg["number_of_pages"][0]) != int(kg["page_end"][0]) - int(kg["page_start"][0]) + 1:
            issues.append({"field": "number_of_pages", "issue": "inconsistent with pageStart/pageEnd",
                           "values": [kg["number_of_pages"], kg["page_start"], kg["page_end"]]})
    except (ValueError, IndexError):
        pass

    # ---- ISSN / ISBN (validity first, then against the record)
    kg_issn = [_issn8(v) for v in kg["identifiers"].get("issn", []) + [i for v in kg["venue"] for i in v["issn"]]]
    for v in kg_issn:
        if not issn_ok(v):
            issues.append({"field": "issn", "issue": "invalid ISSN (check digit / format)", "values": [v],
                           "in_ris": v in {_issn8(x) for x in _ris_ids(ris, "issn", "eissn")}})
    t = best_truth(truth, "issn")
    fields.append(compare_simple("issn", kg_issn, t, norm=_issn8) if not kg_issn or not t else
                  _set_compare("issn", kg_issn, t, _issn8))
    kg_isbn = [_isbn13(v) for v in kg["identifiers"].get("isbn", []) + kg["isbn"]]
    t = best_truth(truth, "isbn")
    fields.append(compare_simple("isbn", kg_isbn, t, norm=_isbn13) if not kg_isbn or not t else
                  _set_compare("isbn", kg_isbn, t, _isbn13))
    for v in set(kg_isbn):
        if not isbn_ok(v):
            issues.append({"field": "isbn", "issue": "invalid ISBN", "values": [v]})

    # ---- publisher
    pub_names = [n for p in kg["publisher"] for n in p["names"]]
    t = best_truth(truth, "publisher")
    r = compare_simple("publisher", pub_names, t)
    if r["status"] == MISMATCH and t and any(_org_tokens(k) & _org_tokens(x) for k in pub_names for x in _values(t["value"])):
        r["status"] = MINOR
    fields.append(r)
    fields.append(compare_simple("publisher_place", [l for p in kg["publisher"] for l in p["locations"]],
                                 best_truth(truth, "publisher_place")))

    # ---- language, abstract, keywords, type, access
    fields.append(compare_simple("language", kg["language"], best_truth(truth, "language"),
                                 norm=lambda x: _norm(x)[:2]))
    t = best_truth(truth, "abstract")
    if kg["abstract"] and t:
        ratio = _ratio(kg["abstract"][0], _values(t["value"])[0])
        status = MATCH if ratio >= 0.95 else MINOR if ratio >= 0.8 else MISMATCH
        fields.append(_result("abstract", status, kg["abstract"][0][:300], t, similarity=round(ratio, 3)))
    else:
        fields.append(compare_simple("abstract", kg["abstract"], t))
    t = best_truth(truth, "keywords")
    fields.append(_set_compare("keywords", kg["keywords"], t, _norm) if kg["keywords"] and t
                  else compare_simple("keywords", kg["keywords"], t))
    t = best_truth(truth, "publication_type")
    expected = KG_TYPE.get(str(t["value"]).lower()) if t else None
    fields.append(_result("publication_type", (MATCH if expected in kg["publication_type"] else MISMATCH) if expected
                          else TRUTH_MISSING, kg["publication_type"], t, note=f"expected KG type: {expected}"))
    t = best_truth(truth, "open_access")
    if t and kg["access_rights"]:
        oa = str(t["value"]).lower() not in ("closed", "")
        kg_open = "Open" in kg["access_rights"]
        fields.append(_result("open_access", MATCH if oa == kg_open else MISMATCH, kg["access_rights"], t,
                              note="KG accessRights reflects RIS's OA flag ('Metadata' = no OA file in RIS)"))
    else:
        fields.append(compare_simple("open_access", kg["access_rights"], t))

    # ---- people
    fields += compare_people("author", kg["authors"], best_truth(truth, "authors"), truth, issues)
    if kg["editors"] or best_truth(truth, "editors"):
        fields += compare_people("editor", kg["editors"], best_truth(truth, "editors"), truth, issues, with_details=False)

    for r in fields:
        r["in_ris"] = _ris_value(ris, r["field"])
    return {"fields": fields, "kg_issues": issues}


def _set_compare(field: str, kg_vals: list[str], truth: dict, norm) -> dict:
    tv = {norm(v) for v in _values(truth["value"])}
    kv = {norm(v) for v in kg_vals}
    if kv == tv:
        status = MATCH
    elif kv <= tv:
        status = MINOR  # KG holds a correct subset (e.g. print ISBN only)
    elif kv & tv:
        status = MISMATCH
    else:
        status = MISMATCH
    return _result(field, status, sorted(kv), truth, kg_not_in_truth=sorted(kv - tv), truth_not_in_kg=sorted(tv - kv))


def compare_people(role: str, kg_people: list[dict], truth: dict | None, all_truth: dict, issues: list,
                   with_details: bool = True) -> list[dict]:
    out = []
    # duplicates: several KG nodes for the same person
    keys: dict[str, list[str]] = {}
    for p in kg_people:
        k = _surname(p["names"][0]) if p["names"] else p["iri"]
        keys.setdefault(k, []).append(p["iri"])
    for k, iris in keys.items():
        if len(iris) > 1:
            issues.append({"field": role, "issue": f"{len(iris)} {role} nodes for '{k}'", "values": iris})
    for p in kg_people:
        if len(p["orcids"]) > 1:
            issues.append({"field": f"{role} orcid", "issue": f"one person node with {len(p['orcids'])} ORCIDs "
                           "(possible merge of different people)", "values": [p["names"][0], p["orcids"]]})

    truth_people = truth["value"] if truth else []
    kg_keys = set(keys)
    tr_keys = {tp["surname"] for tp in truth_people}
    if not truth_people:
        out.append(_result(f"{role}s", TRUTH_MISSING if kg_people else BOTH_ABSENT,
                           [p["names"][0] for p in kg_people], truth))
        return out
    status = MATCH if kg_keys == tr_keys else MISMATCH
    out.append(_result(f"{role}s", status, sorted({p["names"][0] for p in kg_people}), truth,
                       missing_in_kg=sorted(tr_keys - kg_keys), extra_in_kg=sorted(kg_keys - tr_keys)))
    if not with_details:
        return out

    orcid_truth = {tp["surname"]: tp for c in (all_truth.get("authors") or [])
                   for tp in c["value"] if tp.get("orcid")}  # any source that names an ORCID
    for pos, tp in enumerate(truth_people, start=1):
        kp = next((p for p in kg_people if any(_surname(n) == tp["surname"] for n in p["names"])), None)
        label = f"{role} {pos} ({tp['name']})"
        if kp is None:
            continue
        # name form
        if all(re.fullmatch(r"[^,]+,\s*([A-Z]\.?\s*)+", n) for n in kp["names"]):
            out.append(_result(f"{label}: name", MINOR, kp["names"],
                               {"value": tp["name"], "source_type": truth["source_type"],
                                "source_url": truth["source_url"], "evidence": truth["evidence"]},
                               note="KG has initials only"))
        # ORCID
        src = orcid_truth.get(tp["surname"])
        t_orcid = None
        if src:
            t_orcid = next(({"value": tp2["orcid"], "source_type": c["source_type"], "source_url": c["source_url"],
                             "evidence": c["evidence"]} for c in sorted(all_truth.get("authors") or [],
                                                                         key=lambda c: RANK.get(c["source_type"], 9))
                            for tp2 in c["value"] if tp2["surname"] == tp["surname"] and tp2.get("orcid")), None)
        if kp["orcids"] or t_orcid:
            if t_orcid and kp["orcids"]:
                st = MATCH if t_orcid["value"] in kp["orcids"] else MISMATCH
            elif t_orcid:
                st = KG_MISSING
            else:
                st = TRUTH_MISSING
            out.append(_result(f"{label}: orcid", st, kp["orcids"], t_orcid))
        # affiliation at publication time (KG stores person-level affiliations only)
        printed = next(((c, tp2["affiliations"]) for c in sorted(all_truth.get("authors") or [],
                                                                   key=lambda c: RANK.get(c["source_type"], 9))
                        for tp2 in c["value"] if tp2["surname"] == tp["surname"] and tp2.get("affiliations")), None)
        kg_affs = [n for a in kp["affiliations"] for n in a["names"][:1]]
        if printed:
            c, affs = printed
            overlap = any(_org_tokens(k) & _org_tokens(a) for k in kg_affs for a in affs)
            st = MATCH if overlap else (KG_MISSING if not kg_affs else MISMATCH)
            out.append(_result(f"{label}: affiliation", st, kg_affs,
                               {"value": affs, "source_type": c["source_type"], "source_url": c["source_url"],
                                "evidence": c["evidence"]},
                               note="KG affiliations are per person, not per paper"))
        elif kg_affs:
            out.append(_result(f"{label}: affiliation", TRUTH_MISSING, kg_affs, None))
    return out


def _ris_ids(ris: dict | None, *keys) -> list[str]:
    ids = (ris or {}).get("publication_identifier") or {}
    return [v for k in keys for v in ids.get(k, [])]


def _ris_value(ris: dict | None, field: str) -> Any:
    if not ris:
        return None
    if field == "issn":
        return _ris_ids(ris, "issn", "eissn") or None
    if field == "isbn":
        return _ris_ids(ris, "isbn", "eisbn") or None
    simple = {"title": "title", "year": "year", "doi": "doi", "volume": "volume", "issue": "issue",
              "venue": "publication", "publisher": "publisher", "publisher_place": "place",
              "publication_type": "type"}
    if field in simple:
        return ris.get(simple[field])
    if field in ("page_start", "page_end"):
        return ris.get("page")
    if field == "authors":
        return [" ".join(x for x in (a.get("last_name"), a.get("first_name")) if x) for a in ris.get("author") or []]
    return None
