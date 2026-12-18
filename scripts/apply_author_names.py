"""Apply D68 and D70 to a run's saved decisions, without re-running it: a RIS name with surname and given name swapped takes
the order the paper (or copy) prints, and the author list is the accepted author names where it doesn't fit them.
finalize applies the same rule (v2.swapped_name, v2.authors_from_names) to new runs.

  uv run python scripts/apply_author_names.py --run output/runs/v2-15papers
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src")]
from ris_gaps.fill.v2 import REVIEW_DISAGREE, _status_from, authors_from_names, paper_veto, recheck_name, swapped_name  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, required=True)
    a = ap.parse_args()
    final_file = a.run / "final_metadata.json"
    final = json.loads(final_file.read_text(encoding="utf-8"))
    counts = Counter()
    for p in final:
        checks = p.get("ris_checks") or {}
        for key, d in checks.items():
            if re.match(r"author\d+:name$", key) and d.get("status") == REVIEW_DISAGREE:  # D70
                before = [(a["value"], a.get("not_counted")) for a in d.get("alternatives") or []]
                recheck_name(d)
                if [(a["value"], a.get("not_counted")) for a in d["alternatives"]] != before:
                    d["status"] = _status_from(d["support"], d["alternatives"], "name", ris="ris_value" not in d)
                    paper_veto(d, "name")
                    counts["names no longer in review" if d["status"] != REVIEW_DISAGREE else "names still in review"] += 1
                    print(f"  {p['ris_id']} {key}: {d['value']} -> {d['status']}")
            if re.match(r"author\d+:name$", key) and "swapped_name" not in d and swapped_name(d).get("swapped_name"):
                counts["names swapped back"] += 1
                print(f"  {p['ris_id']} {key}: {d['ris_value']} -> {d['value']}")
        entries = checks | (p.get("decisions") or {})
        old = (entries.get("authors") or {}).get("value")
        authors_from_names(entries)
        if old != (entries.get("authors") or {}).get("value"):
            counts["author lists from names"] += 1
            print(f"  {p['ris_id']} authors: {old} -> {entries['authors']['value']}")
    final_file.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{a.run.name}: {dict(counts)} -> {final_file}")


if __name__ == "__main__":
    main()
