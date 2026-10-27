"""Step 5: validate the researcher's output, run format checks, build the verifier's input."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from .formats import blocked_source, check_value, evidence_mentions, normalize_doi

CANDIDATE_KEYS = {"target", "field", "value", "source_url", "source_type", "evidence", "confidence"}
SOURCE_TYPES = {"publisher", "paper_pdf", "index", "index_terms", "repository", "other"}
VERDICTS = {"verified", "rejected", "uncertain"}


def gap_key(item: dict) -> tuple:
    return (item.get("target"), item.get("author_position"), item.get("field"))


def validate_research(data: Any, work: dict) -> list[str]:
    errors = []
    if not isinstance(data, dict):
        return ["research file is not a JSON object"]
    if str(data.get("ris_id")) != str(work["ris_id"]):
        errors.append(f"ris_id {data.get('ris_id')!r} does not match {work['ris_id']!r}")
    wanted = {gap_key(g) for g in work["web_gaps"]}
    seen = set()
    for i, c in enumerate(data.get("candidates") or []):
        missing = CANDIDATE_KEYS - set(c)
        if missing:
            errors.append(f"candidates[{i}] missing keys {sorted(missing)}")
        if c.get("target") == "author" and not isinstance(c.get("author_position"), int):
            errors.append(f"candidates[{i}] author candidate without integer author_position")
        if c.get("source_type") not in SOURCE_TYPES:
            errors.append(f"candidates[{i}] source_type {c.get('source_type')!r} not in {sorted(SOURCE_TYPES)}")
        if gap_key(c) not in wanted:
            errors.append(f"candidates[{i}] {gap_key(c)} was not one of the requested gaps")
        seen.add(gap_key(c))
    for n in data.get("not_found") or []:
        seen.add(gap_key(n))
    unanswered = wanted - seen
    if unanswered:
        errors.append(f"no candidate or not_found for {sorted(map(str, unanswered))}")
    return errors


def validate_verify(data: Any, verify_input: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["verify file is not a JSON object"]
    errors = []
    ids = {c["id"] for c in verify_input["candidates"]}
    got = {v.get("id") for v in data.get("verdicts") or []}
    if ids - got:
        errors.append(f"no verdict for {sorted(ids - got)}")
    for v in data.get("verdicts") or []:
        if v.get("verdict") not in VERDICTS:
            errors.append(f"verdict for {v.get('id')} is {v.get('verdict')!r}")
    return errors


def _doi_exists(doi: str) -> bool:
    try:
        r = httpx.get(f"https://doi.org/api/handles/{doi}", timeout=20)
        return r.status_code == 200 and r.json().get("responseCode") == 1
    except httpx.HTTPError:
        return True  # can't tell; leave it to the verifier


def build_verify_input(work: dict, research: dict | None) -> tuple[dict, dict]:
    """Returns (verify_input, check_result)."""
    authors = {a["position"]: " ".join(x for x in (a["first_name"], a["last_name"]) if x) for a in work["authors"]}
    candidates, rejected, warnings = [], [], []

    for c in work["api_candidates"]:
        if c["skip_verifier"] and not c.get("spot_check"):
            continue
        candidates.append({
            "target": c["target"], "author_position": c.get("author_position"), "field": c["field"],
            "value": c["value"], "source_url": c["source_url"], "evidence": c["evidence"],
            "origin": f"api:{c['source']}", "spot_check": bool(c.get("spot_check")),
        })

    for c in (research or {}).get("candidates") or []:
        field = c["field"]
        problem = check_value(field, c["value"], _doi_exists if field == "doi" else None)
        if not problem and blocked_source(c.get("source_url")):
            problem = f"source is a blocked scraper/mirror: {c.get('source_url')}"
        if problem:
            rejected.append({**c, "reason": f"format_check_failed: {problem}"})
            continue
        if field == "doi":
            c = {**c, "value": normalize_doi(c["value"])}
        if not evidence_mentions(c["value"], c.get("evidence")):
            warnings.append({"field": field, "author_position": c.get("author_position"),
                             "warning": "evidence does not contain the value (paraphrased?)"})
        candidates.append({
            "target": c["target"], "author_position": c.get("author_position"), "field": field,
            "value": c["value"], "source_url": c["source_url"], "evidence": c["evidence"], "origin": "web",
            "spot_check": False,
        })

    for i, c in enumerate(candidates, start=1):
        c["id"] = f"c{i}"
        if c["target"] == "author":
            c["author_name"] = authors.get(c["author_position"])
        else:
            c.pop("author_position", None)

    verify_input = {
        "ris_id": work["ris_id"],
        "paper": {
            "title": work["title"], "year": work["year"], "type": work["type"], "venue": work["venue"],
            "authors": [authors[p] for p in sorted(authors)],
            "doi": work["match"]["doi"] or work.get("ris_doi"),
            "canonical_link": work["match"]["canonical_link"] or (research or {}).get("canonical_link"),
        },
        "candidates": candidates,
    }
    return verify_input, {"ris_id": work["ris_id"], "format_rejected": rejected, "warnings": warnings}


def run_check(out_dir: Path, ris_id: str) -> int:
    work = json.loads((out_dir / "work" / f"{ris_id}.json").read_text(encoding="utf-8"))
    res_dir = out_dir / "results"
    research_path = res_dir / f"{ris_id}.research.json"
    research = None
    if work["web_gaps"]:
        if not research_path.exists():
            print(f"{ris_id}: no research file yet ({research_path})")
            return 1
        research = json.loads(research_path.read_text(encoding="utf-8"))
        errors = validate_research(research, work)
        if errors:
            print(f"{ris_id}: research file invalid:\n  - " + "\n  - ".join(errors))
            return 2
    verify_input, check_result = build_verify_input(work, research)
    (res_dir / f"{ris_id}.verify-input.json").write_text(
        json.dumps(verify_input, ensure_ascii=False, indent=2), encoding="utf-8")
    (res_dir / f"{ris_id}.check.json").write_text(
        json.dumps(check_result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{ris_id}: {len(verify_input['candidates'])} candidates for the verifier, "
          f"{len(check_result['format_rejected'])} rejected by format checks, "
          f"{len(check_result['warnings'])} warnings")
    return 0
