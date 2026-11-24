"""Step 7: merge work, research and verifier files into the ledger, review CSV and stats."""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..checker import _field_value
from ..spec import Spec
from .check import gap_key

FILLED, REVIEW, REJECTED, NOT_FOUND = "filled", "needs_review", "rejected", "not_found"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _verdict_status(verdict: str | None) -> str:
    return {"verified": FILLED, "rejected": REJECTED, "uncertain": REVIEW}.get(verdict or "", REVIEW)


def resolve_gaps(work: dict, research: dict | None, verify_input: dict | None, verify: dict | None,
                 check: dict | None, apis_only: bool = False) -> list[dict]:
    """One entry per gap with its final status."""
    verdicts = {v["id"]: v for v in (verify or {}).get("verdicts") or []}
    by_key = {}
    for c in (verify_input or {}).get("candidates") or []:
        by_key[(gap_key(c), c["origin"] == "web")] = c

    entries = []
    for c in work["api_candidates"]:
        e = {k: c.get(k) for k in ("target", "author_position", "author_name", "field", "level")}
        e |= {"method": "api", "value": c["value"], "source": c["source"], "source_url": c["source_url"],
              "evidence": c["evidence"], "agreeing_sources": c["agreeing_sources"]}
        vc = by_key.get((gap_key(c), False))
        if c["skip_verifier"] and not c.get("spot_check"):
            e |= {"status": FILLED, "verifier": {"verdict": "skipped_api_agreement"}}
        elif apis_only or vc is None or vc["id"] not in verdicts:
            e |= {"status": REVIEW, "verifier": {"verdict": "not_run"}}
        else:
            v = verdicts[vc["id"]]
            e |= {"status": _verdict_status(v["verdict"]), "verifier": v, "spot_check": bool(c.get("spot_check"))}
            if c["skip_verifier"]:
                e["status"] = FILLED if v["verdict"] == "verified" else _verdict_status(v["verdict"])
        entries.append(e)

    found = {gap_key(c): c for c in (research or {}).get("candidates") or []}
    not_found = {gap_key(n): n for n in (research or {}).get("not_found") or []}
    format_rejected = {gap_key(r): r for r in (check or {}).get("format_rejected") or []}
    for g in work["web_gaps"]:
        e = {k: g.get(k) for k in ("target", "author_position", "author_name", "field", "level")}
        e["api_insufficient_reason"] = g["reason"]
        if g.get("api_values"):
            e["api_values"] = g["api_values"]
        k = gap_key(g)
        if apis_only or research is None:
            e |= {"status": NOT_FOUND, "method": None, "note": "web search not run"}
        elif k in format_rejected:
            r = format_rejected[k]
            e |= {"status": REJECTED, "method": "web_search", "value": r["value"], "source_url": r["source_url"],
                  "evidence": r.get("evidence"), "verifier": {"verdict": "not_run", "reason": r["reason"]}}
        elif k in found:
            c = found[k]
            vc = by_key.get((k, True))
            v = verdicts.get(vc["id"]) if vc else None
            e |= {"status": _verdict_status(v["verdict"]) if v else REVIEW, "method": "web_search",
                  "value": c["value"], "source_url": c["source_url"], "source_type": c.get("source_type"),
                  "evidence": c.get("evidence"), "confidence": c.get("confidence"),
                  "verifier": v or {"verdict": "not_run"}}
        else:
            n = not_found.get(k, {})
            e |= {"status": NOT_FOUND, "method": "web_search", "searched": n.get("searched"), "note": n.get("note")}
        entries.append(e)
    for g in work.get("not_searched") or []:
        e = {k: g.get(k) for k in ("target", "author_position", "author_name", "field", "level")}
        e |= {"api_insufficient_reason": g["reason"], "status": NOT_FOUND, "method": None,
              "note": "optional field, web search skipped (--required-only)"}
        entries.append(e)
    return entries


def build(out_dir: Path, report: dict, raw_records: list[dict], spec: Spec, apis_only: bool = False) -> dict:
    raw_by_id = {str(r.get("_id")): r for r in raw_records}
    res = out_dir / "results"
    ledger_records, rows = [], []
    stats = defaultdict(Counter)
    per_field: dict[str, Counter] = defaultdict(Counter)
    effort = Counter()
    unfinished = []
    comp_before, comp_after = [], []

    for rec in report["records"]:
        rid = str(rec["ris_id"])
        work = _load(out_dir / "work" / f"{rid}.json")
        if work is None:
            continue
        research = _load(res / f"{rid}.research.json")
        verify_input = _load(res / f"{rid}.verify-input.json")
        verify = _load(res / f"{rid}.verify.json")
        check = _load(res / f"{rid}.check.json")
        if not apis_only and ((work["web_gaps"] and research is None) or (verify_input and verify is None)):
            unfinished.append(rid)
        effort["researcher_runs"] += research is not None
        effort["verifier_runs"] += verify is not None
        effort["web_searches"] += int((research or {}).get("searches_used") or 0)
        effort["researcher_fetches"] += int((research or {}).get("fetches_used") or 0)
        effort["verifier_fetches"] += int((verify or {}).get("fetches_used") or 0)

        gaps = resolve_gaps(work, research, verify_input, verify, check, apis_only)
        raw = raw_by_id.get(rid, {})
        fields = []
        for f in spec.fields:
            level = f.level_for(rec["type"])
            if level is None:
                continue
            value = _field_value(raw, f)
            if value is not None:
                fields.append({"field": f.label, "level": level, "status": "present_in_ris", "value": value})
        fields += [g for g in gaps if g["target"] == "paper"]

        authors = []
        for a in rec["authors"]:
            a_fields = [{"field": "orcid", "status": "present_in_ris", "value": a["orcid"]}] if a["orcid"] else []
            a_fields += [g for g in gaps if g["target"] == "author" and g["author_position"] == a["position"]]
            authors.append({"position": a["position"], "full_name": a["full_name"], "fields": a_fields})

        n_req = sum(1 for f in fields if f.get("level") == "required")
        filled_req = sum(1 for f in fields if f.get("level") == "required" and f["status"] in ("present_in_ris", FILLED))
        after = round(filled_req / n_req, 3) if n_req else 1.0
        comp_before.append(rec["completeness"])
        comp_after.append(after)

        ledger_records.append({
            "ris_id": rid, "ris_url": rec["ris_url"], "title": rec["title"],
            "canonical_link": work["match"]["canonical_link"] or (research or {}).get("canonical_link"),
            "openalex_id": work["match"]["openalex_id"],
            "paper_status": "found" if work["match"]["status"] == "found" or (research or {}).get("paper_found")
            else "paper_not_found",
            "completeness_before": rec["completeness"], "completeness_after": after,
            "fields": fields, "authors": authors,
        })

        for g in gaps:
            label = g["field"] if g["target"] == "paper" else f"author: {g['field']}"
            per_field[label]["missing"] += 1
            per_field[label][g["status"] if g["status"] != FILLED else f"filled_by_{g['method']}"] += 1
            stats["status"][g["status"]] += 1
            if g["status"] == FILLED:
                stats["filled_by_method"][g["method"]] += 1
                stats["filled_by_source"][g.get("source") or g.get("source_type") or "?"] += 1
            if g.get("api_insufficient_reason"):
                stats["sent_to_web_search_by_reason"][g["api_insufficient_reason"]] += 1
            verdict = (g.get("verifier") or {}).get("verdict")
            if verdict:
                stats[f"verifier_{g.get('method') or 'none'}"][verdict] += 1
            if g.get("spot_check"):
                stats["spot_check"][verdict] += 1
            if verdict == "rejected":
                stats["rejection_reasons"][((g.get("verifier") or {}).get("reason") or "")[:100]] += 1
            rows.append({
                "ris_id": rid, "title": rec["title"], "field": label, "level": g.get("level"),
                "author": g.get("author_name") or "", "status": g["status"], "method": g.get("method") or "",
                "api_insufficient_reason": g.get("api_insufficient_reason") or "",
                "value": json.dumps(g.get("value"), ensure_ascii=False) if g.get("value") is not None else "",
                "source_url": g.get("source_url") or "", "evidence": (g.get("evidence") or "")[:500],
                "verdict": verdict or "", "reason": (g.get("verifier") or {}).get("reason") or g.get("note") or "",
            })

    total_gaps = sum(stats["status"].values())
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "apis_only" if apis_only else "full",
        "records": len(ledger_records),
        "papers_matched_by_api": sum(1 for r in ledger_records if r["openalex_id"] or r["canonical_link"]),
        "papers_not_found": sum(1 for r in ledger_records if r["paper_status"] == "paper_not_found"),
        "unfinished_records": unfinished,
        "gaps_before": total_gaps,
        "gaps_by_status": dict(stats["status"]),
        "still_missing": stats["status"][NOT_FOUND] + stats["status"][REJECTED],
        "fill_rate": round(stats["status"][FILLED] / total_gaps, 3) if total_gaps else None,
        "filled_by_method": dict(stats["filled_by_method"]),
        "filled_by_source": dict(stats["filled_by_source"]),
        "sent_to_web_search_by_reason": dict(stats["sent_to_web_search_by_reason"]),
        "verification": {
            "api": dict(stats["verifier_api"]),
            "web_search": dict(stats["verifier_web_search"]),
            "spot_check_of_skipped": dict(stats["spot_check"]),
            "top_rejection_reasons": dict(stats["rejection_reasons"].most_common(5)),
        },
        "completeness": {
            "average_before": round(sum(comp_before) / len(comp_before), 3) if comp_before else None,
            "average_after": round(sum(comp_after) / len(comp_after), 3) if comp_after else None,
            "complete_before": sum(1 for c in comp_before if c == 1.0),
            "complete_after": sum(1 for c in comp_after if c == 1.0),
        },
        "per_field": {k: dict(v) for k, v in sorted(per_field.items())},
        "effort": dict(effort),
    }
    api_calls = _load(out_dir / "api_calls.json")
    if api_calls:
        summary["effort"]["free_api_calls"] = api_calls

    suffix = "_apis_only" if apis_only else ""
    ledger = {"generated_at": summary["generated_at"], "input_report": "output/missing_metadata.json",
              "agents": {"researcher": {"runner": "claude-code", "model": "sonnet"},
                         "verifier": {"runner": "claude-code", "model": "sonnet"}},
              "records": ledger_records}
    (out_dir / f"enriched_metadata{suffix}.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2),
                                                             encoding="utf-8")
    (out_dir / f"enrichment_stats{suffix}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                                            encoding="utf-8")
    with (out_dir / f"enrichment_report{suffix}.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["ris_id"])
        writer.writeheader()
        writer.writerows(rows)
    return summary


def print_summary(s: dict) -> None:
    print(f"\nRecords: {s['records']}   gaps: {s['gaps_before']}   fill rate: {s['fill_rate']}   "
          f"still missing: {s['still_missing']}   mode: {s['mode']}")
    print(f"Status: {s['gaps_by_status']}")
    print(f"Filled by method: {s['filled_by_method']}")
    print(f"Completeness: {s['completeness']['average_before']} -> {s['completeness']['average_after']} "
          f"(complete records {s['completeness']['complete_before']} -> {s['completeness']['complete_after']})")
    if s["unfinished_records"]:
        print(f"Unfinished: {s['unfinished_records']}")
    print(f"\n{'field':<42}{'missing':>8}{'api':>6}{'web':>6}{'review':>8}{'rejected':>9}{'not found':>10}")
    for field, c in s["per_field"].items():
        print(f"{field:<42}{c.get('missing', 0):>8}{c.get('filled_by_api', 0):>6}{c.get('filled_by_web_search', 0):>6}"
              f"{c.get('needs_review', 0):>8}{c.get('rejected', 0):>9}{c.get('not_found', 0):>10}")
