"""ris-fill: fill and check RIS metadata against the databases and the paper itself.

Everything goes to --out-dir (default output/runs/v2-15papers):
  apis         Crossref / OpenAlex / ORCID for each paper's gaps            -> work/<id>.json
  fetch-pdfs   the publisher's PDF (UPB VPN) or a free copy OpenAlex knows   -> review_pdfs/<id>.pdf (+ .json: source)
  prepare      code checks the values against the PDF, writes agent tasks   -> tiebreak/<id>.json
  (agent)      vor-checker reads the PDF for what is left                    -> results/<id>.vor.json
  finalize     decides every value (D44); name pairs code can't settle stay apart -> final_metadata.json
               (+ unsettled_pairs.json)
  (scripts/build_excel.py --final compares with the KG and writes output/equivalence/pending.json: the sources'
   unsettled pairs plus the KG value vs the workflow value)
  (agents)     two equivalence-judge agents judge those pairs              -> output/equivalence/judge-a|b.json
  judge-merge  keeps the verdicts both judges give, if they pass calibration -> output/equivalence/verdicts.json
               (then finalize and build_excel.py again)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .apis import build_work
from .http import ApiClient

RESULTS = "output/runs/v2-15papers"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ris-fill", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", default=RESULTS, help="where every step reads and writes")
    p.add_argument("--report", default="output/ris/missing_metadata.json", help="ris-gaps report")
    p.add_argument("--raw", default="output/ris/raw_records.json", help="raw RIS records")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("apis", help="free databases, write work files")
    a.add_argument("--limit", type=int, default=5)
    a.add_argument("--ids", help="comma-separated RIS ids")
    a.add_argument("--contact", help="email for API polite pools; enables Unpaywall")
    a.add_argument("--skip-authors", action="store_true")
    a.add_argument("--required-only", action="store_true", help="leave optional fields the databases can't fill")

    d = sub.add_parser("fetch-pdfs", help="download each paper's PDF (use the UPB VPN)")
    d.add_argument("ids", nargs="+")
    d.add_argument("--max-downloads", type=int, default=10, help="per run; publishers forbid bulk downloads")
    d.add_argument("--contact")

    for name, text in (("prepare", "databases + code check of the PDF, write agent tasks"),
                       ("finalize", "add the vor-checker's values, decide, write final_metadata.json")):
        m = sub.add_parser(name, help=text)
        m.add_argument("ids", nargs="+")
        m.add_argument("--contact")
        if name == "finalize":
            m.add_argument("--no-agent", action="store_true", help="decide without the vor-checker's answers (test)")
    sub.add_parser("judge-merge", help="store the verdicts both equivalence judges agree on (D40)")
    return p.parse_args(argv)


def _selected(report: dict, limit: int | None, ids: str | None) -> list[dict]:
    if ids:
        wanted = {i.strip() for i in ids.split(",")}
        return [r for r in report["records"] if str(r["ris_id"]) in wanted]
    return report["records"][:limit]


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out_dir)
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    raw = json.loads(Path(args.raw).read_text(encoding="utf-8"))

    if args.cmd == "apis":
        raw_by_id = {str(r.get("_id")): r for r in raw}
        (out_dir / "work").mkdir(parents=True, exist_ok=True)
        with ApiClient(out_dir / "cache" / "api", contact=args.contact) as api:
            for rec in _selected(report, args.limit, args.ids):
                work = build_work(api, rec, raw_by_id[str(rec["ris_id"])], args.contact,
                                  include_authors=not args.skip_authors, required_only=args.required_only)
                (out_dir / "work" / f"{rec['ris_id']}.json").write_text(
                    json.dumps(work, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"{rec['ris_id']}: {work['match']['status']}, doi={work['match']['doi']}, "
                      f"{len(work['api_candidates'])} database values, {len(work['web_gaps'])} gaps without one"
                      + (f", {len(work['not_searched'])} optional left out" if work["not_searched"] else ""))
            # Accumulate across runs: a rerun served from the cache makes few or no calls.
            log_path = out_dir / "api_calls.json"
            log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}
            for key, counts in (("calls", api.calls), ("backoffs", api.backoffs)):
                merged = log.setdefault(key, {})
                for host, n in counts.items():
                    merged[host] = merged.get(host, 0) + n
            log_path.write_text(json.dumps(log, indent=2), encoding="utf-8")
        return 0

    if args.cmd == "fetch-pdfs":
        from .vpnpdf import run_fetch_pdfs
        return run_fetch_pdfs(out_dir, raw, args.ids, args.max_downloads, contact=args.contact)

    from .v2 import run_finalize, run_judge_merge, run_prepare
    if args.cmd == "judge-merge":
        return run_judge_merge()
    if args.cmd == "prepare":
        return run_prepare(out_dir, out_dir, report, raw, args.ids, args.contact)
    return run_finalize(out_dir, out_dir, args.ids, no_agent=args.no_agent)


if __name__ == "__main__":
    raise SystemExit(main())
