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

Without a 2-family majority, a gap goes to a restricted tie-break: only the publisher
landing page or the paper PDF may be used. If that still gives no majority, the gap is
marked for human review and the PDF is downloaded for the reviewer.

Values RIS already has are the original: each one is checked against every API that has it, and
needs 2 sources that confirm it. A disagreeing source or only one source sends it to human review.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..fill.formats import normalize_doi
from .apis import (AFFILIATION, PAGE_FIRST, PAGE_LAST, URL_FIELD, _api_author, _bare_orcid, _clean_affiliation, _norm, _title_ratio,
                   match_paper, orcid_lists_paper, paper_values)
from .http import ApiClient

FAMILY = {"crossref": "crossref", "openalex": "openalex", "doi": "crossref", "unpaywall": "unpaywall",
          "orcid": "orcid", "publisher": "vor", "paper_pdf": "vor", "index": "index",
          "repository": "repository", "ris": "ris"}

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
BY_VOR = "verified_by_vor"  # no 2-source majority, settled by the publisher page / paper PDF
REVIEW_DISAGREE, REVIEW_SINGLE, REVIEW_MISSING = "review_disagreement", "review_single_source", "review_missing"


# ------------------------------------------------------------------ comparing values

def _as_list(v: Any) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return [str(x) for x in v if x not in (None, "")]
    return [str(v)]


def _ids(v: Any) -> set[str]:
    return {re.sub(r"[^0-9X]", "", x.upper()) for x in _as_list(v)}


def _org_tokens(s: str) -> set[str]:
    generic = {"university", "universitat", "universitaet", "of", "the", "and", "department", "dept", "faculty",
               "fakultat", "institute", "institut", "germany", "deutschland", "uk", "chair", "group", "centre",
               "center", "for", "school", "technical", "technische", "tu"}
    return {t for t in _norm(s).split() if t not in generic and len(t) > 2 and not t.isdigit()}


def agrees(field: str, a: Any, b: Any) -> bool:
    if field == "doi":
        return normalize_doi(str(a)) == normalize_doi(str(b))
    if field in ("issn", "isbn"):
        return bool(_ids(a) & _ids(b))  # print vs electronic of the same item both count
    if field == "orcid":
        return _bare_orcid(str(a)) == _bare_orcid(str(b))
    if field == AFFILIATION:
        return any(_org_tokens(x) & _org_tokens(y) for x in _as_list(a) for y in _as_list(b))
    if field == "keywords":
        ka, kb = {_norm(x) for x in _as_list(a)}, {_norm(x) for x in _as_list(b)}
        return bool(ka and kb) and len(ka & kb) / len(ka | kb) >= 0.6
    if field == "abstract":
        return _title_ratio(" ".join(_as_list(a))[:1500], " ".join(_as_list(b))[:1500]) >= 0.9
    if field in ("publisher", "venue (journal / proceedings / book title)"):
        na, nb = _norm(" ".join(_as_list(a))), _norm(" ".join(_as_list(b)))
        return na == nb or (na and nb and (na in nb or nb in na)) or bool(_org_tokens(na) & _org_tokens(nb))
    if field == URL_FIELD:  # a DOI link and the publisher landing URL of the same DOI agree
        ua, ub = str(a).rstrip("/").lower(), str(b).rstrip("/").lower()
        doi_of = lambda u: normalize_doi(u) if "doi.org/" in u else None
        da, db = doi_of(ua), doi_of(ub)
        return ua == ub or bool(da and da in ub) or bool(db and db in ua)
    return _norm(" ".join(_as_list(a))) == _norm(" ".join(_as_list(b)))


def decide(field: str, candidates: list[dict]) -> dict:
    """candidates: [{family, source, value, source_url, evidence}]. Returns the decision for one gap."""
    if not candidates:
        return {"status": REVIEW_MISSING, "value": None, "families": [], "alternatives": []}
    groups: list[dict] = []
    for c in candidates:
        for g in groups:
            if agrees(field, g["value"], c["value"]):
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
            "doi": f"https://doi.org/{match['doi']}" if match["doi"] else None}


def api_candidates(api: ApiClient, raw: dict, gap: dict, match: dict) -> list[dict]:
    """Every source's value for one gap, re-derived from the cached API records."""
    out, url_of = [], _urls(match)
    if gap["target"] == "paper":
        for src, (val, ev) in paper_values(gap["field"], match, None).items():
            out.append({"family": FAMILY[src], "source": src, "value": val, "source_url": url_of.get(src), "evidence": ev})
        if gap["field"] == URL_FIELD and raw.get("doi"):
            out.append({"family": "ris", "source": "ris", "value": f"https://doi.org/{normalize_doi(raw['doi'])}",
                        "source_url": None, "evidence": "DOI already in RIS"})
        return out
    pos = gap["author_position"]
    cr_a, oa_a = _api_author(match, (raw.get("author") or [])[pos - 1], pos)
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
    affs_oa = [_clean_affiliation(a) for a in (oa_a or {}).get("raw_affiliation_strings") or []]
    affs_cr = [_clean_affiliation(a["name"]) for a in (cr_a or {}).get("affiliation") or [] if a.get("name")]
    if affs_cr:
        out.append({"family": "crossref", "source": "crossref", "value": affs_cr, "source_url": url_of["crossref"],
                    "evidence": "author[].affiliation[].name"})
    if affs_oa:
        out.append({"family": "openalex", "source": "openalex", "value": affs_oa, "source_url": url_of["openalex"],
                    "evidence": "authorships[].raw_affiliation_strings"})
    return out


def web_candidates(research: dict | None, verify: dict | None, verify_input: dict | None) -> dict[str, list[dict]]:
    """Verified web values from the researcher agent, keyed like gap_key()."""
    verdicts = {v["id"]: v["verdict"] for v in (verify or {}).get("verdicts") or []}
    vin = {(c["target"], c.get("author_position"), c["field"]): c["id"]
           for c in (verify_input or {}).get("candidates") or [] if c["origin"] == "web"}
    out: dict[str, list[dict]] = {}
    for c in (research or {}).get("candidates") or []:
        cid = vin.get((c["target"], c.get("author_position"), c["field"]))
        if cid and verdicts.get(cid) == "verified":
            family = FAMILY.get(c.get("source_type"), "other")
            # An ORCID only counts if something ties the person to this paper: printed on the paper /
            # publisher page (vor) or listed in the ORCID works list (checked in api_candidates).
            # A name search on orcid.org does not.
            if c["field"] == "orcid" and family != "vor":
                family = "weak"
            out.setdefault(gap_key(c["target"], c["field"], c.get("author_position")), []).append({
                "family": family, "source": c.get("source_type"),
                "value": c["value"], "source_url": c["source_url"], "evidence": c.get("evidence")})
    return out


# ------------------------------------------------------------------ checking values RIS already has

RIS_CHECKED = ("title", "year", "authors", "venue (journal / proceedings / book title)", "doi", "issn", "isbn",
               "volume", "issue", PAGE_FIRST, PAGE_LAST, "publisher", "abstract")


def _check_values(field: str, match: dict) -> dict[str, Any]:
    """{source: value} for one paper field. Title, year, authors and venue are not in paper_values()."""
    oa, cr = match["openalex"] or {}, match["crossref"] or {}
    if field == "title":
        return {"crossref": (cr.get("title") or [None])[0], "openalex": oa.get("title")}
    if field == "year":
        parts = ((cr.get("issued") or {}).get("date-parts") or [[None]])[0]
        return {"crossref": parts[0] if parts else None, "openalex": oa.get("publication_year")}
    if field == "authors":  # surnames in printed order
        return {"crossref": [a["family"] for a in cr.get("author") or [] if a.get("family")],
                "openalex": [((a.get("author") or {}).get("display_name") or "").split()[-1]
                             for a in oa.get("authorships") or [] if (a.get("author") or {}).get("display_name")]}
    if field == "venue (journal / proceedings / book title)":
        src = (oa.get("primary_location") or {}).get("source") or {}
        # For LNCS-type chapters OpenAlex names the book series, not the proceedings: neither confirms nor contradicts.
        return {"crossref": cr.get("container-title"),
                "openalex": src.get("display_name") if src.get("type") != "book series" else None}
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
        cr_a, oa_a = _api_author(match, a, pos)
        names = {"crossref": " ".join(x for x in ((cr_a or {}).get("given"), (cr_a or {}).get("family")) if x),
                 "openalex": ((oa_a or {}).get("author") or {}).get("display_name")}
        # Same surname and same first initial; RIS often has the full first name, APIs the initial.
        same_name = lambda _f, r, v: _same_surname(r.get("last_name"), v.split()[-1]) and \
            _norm(r.get("first_name"))[:1] == _norm(v)[:1]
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


# ------------------------------------------------------------------ steps

def run_agree(out_dir: Path, report: dict, raw_records: list[dict], ids: list[str], contact: str | None = None) -> None:
    """Decide every gap from the existing results; write tie-break tasks for gaps without a majority."""
    raw_by_id = {str(r.get("_id")): r for r in raw_records}
    enriched = out_dir / "enriched_metadata.json"
    in_ris = {r["ris_id"]: {f["field"]: f["value"] for f in r["fields"] if f["status"] == "present_in_ris" and f["field"] in RIS_CHECKED}
              for r in json.loads(enriched.read_text(encoding="utf-8"))["records"]} if enriched.exists() else {}
    res, tb = out_dir / "results", out_dir / "tiebreak"
    tb.mkdir(parents=True, exist_ok=True)
    with ApiClient(out_dir / "cache" / "api", contact=contact) as api:
        for rid in ids:
            work = json.loads((out_dir / "work" / f"{rid}.json").read_text(encoding="utf-8"))
            raw = raw_by_id[rid]
            match = match_paper(api, raw)
            load = lambda n: json.loads((res / n).read_text(encoding="utf-8")) if (res / n).exists() else None
            web = web_candidates(load(f"{rid}.research.json"), load(f"{rid}.verify.json"), load(f"{rid}.verify-input.json"))
            gaps = work["api_candidates"] + work["web_gaps"]
            decisions, tasks = {}, []
            for g in gaps:
                key = gap_key(g["target"], g["field"], g.get("author_position"))
                if key in decisions:
                    continue
                cands = api_candidates(api, raw, g, match) + web.get(key, [])
                d = decide(g["field"], cands)
                d |= {"target": g["target"], "field": g["field"], "author_position": g.get("author_position"),
                      "author_name": g.get("author_name"), "level": g.get("level")}
                decisions[key] = d
                if d["status"] not in (AGREED, AGREED_VOR):
                    tasks.append({"key": key, "field": g["field"], "target": g["target"],
                                  "author_position": g.get("author_position"), "author_name": g.get("author_name"),
                                  "why": d["status"],
                                  "values_so_far": [{"value": d["value"], "families": d["families"]}] + d["alternatives"]
                                  if d["value"] is not None else []})
            checks = ris_checks(api, raw, in_ris.get(rid, {}), match)
            (res / f"{rid}.agreement.json").write_text(json.dumps(
                {"ris_id": rid, "decisions": decisions, "ris_checks": checks}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            if tasks:
                old = json.loads((tb / f"{rid}.json").read_text(encoding="utf-8")) if (tb / f"{rid}.json").exists() else {}
                (tb / f"{rid}.json").write_text(json.dumps({k: v for k, v in old.items() if k.startswith("local_pdf")} | {
                    "ris_id": rid, "title": raw.get("title"), "year": raw.get("year"),
                    "authors": [a.get("full_name") for a in raw.get("author") or []],
                    "doi": match["doi"], "landing_url": f"https://doi.org/{match['doi']}" if match["doi"] else None,
                    "allowed_publisher_hosts": landing_hosts(api, match["doi"]),
                    "tasks": tasks}, ensure_ascii=False, indent=2), encoding="utf-8")
            counts = {}
            for d in decisions.values():
                counts[d["status"]] = counts.get(d["status"], 0) + 1
            print(f"{rid}: {counts} · {len(tasks)} tie-break tasks")
