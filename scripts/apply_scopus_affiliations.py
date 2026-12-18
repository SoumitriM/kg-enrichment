"""Add Scopus's author affiliations (D65) to a run's saved affiliation decisions, without re-running it.

For each author affiliation in <run>/final_metadata.json it asks Scopus (ELSEVIER_API_KEY, UPB network; answers cached
in <run>/cache/api), adds Scopus's value as one more source and decides again with the workflow's rule
(v2.decide_strict, affiliations compared by ROR id as finalize does). Safety check: a decision is changed only if
deciding it again *without* Scopus gives back the saved status and the same value; otherwise it stays and is counted
as "skipped".

  uv run python scripts/apply_scopus_affiliations.py --run output/runs/v2-15papers --raw output/ris/raw_records.json
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src")]
from ris_gaps.fill.agreement import FAMILY  # noqa: E402
from ris_gaps.fill.apis import AFFILIATION, scopus_affiliations, scopus_record  # noqa: E402
from ris_gaps.fill.http import ApiClient  # noqa: E402
from ris_gaps.fill.v2 import Matcher, decide_strict, load_judged  # noqa: E402

KEYS = ("status", "value", "families", "support", "alternatives")


def candidates(d: dict) -> list[dict]:
    """The sources of a saved decision, one per family, as decide_strict takes them."""
    return [dict(c) for c in d.get("support") or []] + [
        {"family": f, "source": f, "value": a["value"], "source_url": u}
        for a in d.get("alternatives") or [] for f, u in zip(a.get("families") or [], a.get("sources") or [None] * 9)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--raw", type=Path, required=True, help="the run's raw RIS records")
    a = ap.parse_args()
    raw = {str(r["_id"]): r for r in json.loads(a.raw.read_text(encoding="utf-8"))}
    final_file = a.run / "final_metadata.json"
    final = json.loads(final_file.read_text(encoding="utf-8"))
    counts = Counter()
    with ApiClient(a.run / "cache" / "api") as api:
        same = Matcher(api, judged=load_judged())
        for p in final:
            wf = a.run / "work" / f"{p['ris_id']}.json"
            work = json.loads(wf.read_text(encoding="utf-8")) if wf.exists() else {}
            doi = (work.get("match") or {}).get("doi")
            authors = (raw.get(p["ris_id"]) or {}).get("author") or []
            sc = scopus_record(api, doi) if doi else None
            counts["papers in Scopus"] += bool(sc)
            for key, d in (p.get("decisions") or {}).items():
                m = re.match(rf"author(\d+):{re.escape(AFFILIATION)}$", key)
                if not m or not sc or not 0 < int(m.group(1)) <= len(authors) or any(
                        c.get("family") == "scopus" for c in candidates(d)):
                    continue
                pos = int(m.group(1))
                affs = scopus_affiliations(sc, authors[pos - 1], pos, len(authors))
                if not affs:
                    counts["author without Scopus affiliation"] += 1
                    continue
                cands = candidates(d)
                if cands:
                    before = decide_strict(AFFILIATION, [dict(c) for c in cands], same)
                    if before.get("status") != d.get("status") or not same(AFFILIATION, before.get("value"), d.get("value")):
                        counts["skipped (saved decision not reproduced)"] += 1
                        continue
                url = next((l.get("@href") for l in (sc.get("coredata") or {}).get("link") or [] if l.get("@rel") == "scopus"), None)
                cands.append({"family": FAMILY["scopus"], "source": "scopus", "value": affs, "source_url": url,
                              "evidence": "Scopus authors[].affiliation -> affiliation[].affilname (D65)"})
                new = decide_strict(AFFILIATION, cands, same)
                counts[f"{d.get('status')} -> {new.get('status')}"] += 1
                d.update({k: new.get(k) for k in KEYS})
    final_file.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{a.run.name}: " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) + f" -> {final_file}")


if __name__ == "__main__":
    main()
