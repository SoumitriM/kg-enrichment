"""ris-fill: fill gaps from free APIs, hand the rest to Claude Code agents, report the results."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..spec import DEFAULT_SPEC, load_spec
from .apis import build_work
from .check import run_check, validate_verify
from .http import ApiClient
from .report import build, print_summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ris-fill", description=__doc__)
    p.add_argument("--out-dir", default="output/enrichment", help="output directory")
    p.add_argument("--report", default="output/missing_metadata.json", help="ris-gaps report")
    p.add_argument("--raw", default="output/raw_records.json", help="raw RIS records")
    p.add_argument("--spec", default=str(DEFAULT_SPEC))
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("apis", help="steps 1-3: free APIs, write work files")
    a.add_argument("--limit", type=int, default=5)
    a.add_argument("--ids", help="comma-separated RIS ids")
    a.add_argument("--contact", help="email for API polite pools; enables Unpaywall")
    a.add_argument("--skip-authors", action="store_true")
    a.add_argument("--verify-all", action="store_true", help="never skip the verifier")
    a.add_argument("--required-only", action="store_true",
                   help="web-search only required fields; optional ones get API values only")

    c = sub.add_parser("check", help="step 5: validate research output, build verifier input")
    c.add_argument("ids", nargs="+")

    v = sub.add_parser("validate-verify", help="check a verifier output file")
    v.add_argument("ids", nargs="+")

    g = sub.add_parser("agree", help="2-source rule: decide each gap, write tie-break tasks")
    g.add_argument("ids", nargs="+")
    g.add_argument("--contact")

    d = sub.add_parser("fetch-pdfs", help="download publisher PDFs for papers with values to settle (use the UPB VPN)")
    d.add_argument("ids", nargs="+")
    d.add_argument("--max-downloads", type=int, default=10, help="per run; publishers forbid bulk downloads")
    d.add_argument("--contact")

    f = sub.add_parser("finalize", help="apply publisher/PDF tie-break, download review PDFs, write final ledger")
    f.add_argument("ids", nargs="+")
    f.add_argument("--contact")

    r = sub.add_parser("report", help="step 7: ledger, CSV and stats")
    r.add_argument("--apis-only", action="store_true", help="report as if web search never ran")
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
        (out_dir / "results").mkdir(parents=True, exist_ok=True)
        with ApiClient(out_dir / "cache" / "api", contact=args.contact) as api:
            for rec in _selected(report, args.limit, args.ids):
                work = build_work(api, rec, raw_by_id[str(rec["ris_id"])], args.contact,
                                  include_authors=not args.skip_authors, verify_all=args.verify_all,
                                  required_only=args.required_only)
                (out_dir / "work" / f"{rec['ris_id']}.json").write_text(
                    json.dumps(work, ensure_ascii=False, indent=2), encoding="utf-8")
                skipped = sum(c["skip_verifier"] and not c.get("spot_check") for c in work["api_candidates"])
                print(f"{rec['ris_id']}: {work['match']['status']}, doi={work['match']['doi']}, "
                      f"{len(work['api_candidates'])} API values ({skipped} accepted on agreement), "
                      f"{len(work['web_gaps'])} gaps for web search"
                      + (f", {len(work['not_searched'])} optional not searched" if work["not_searched"] else ""))
            # Accumulate across runs: a rerun served from the cache makes few or no calls.
            log_path = out_dir / "api_calls.json"
            log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}
            for key, counts in (("calls", api.calls), ("backoffs", api.backoffs)):
                merged = log.setdefault(key, {})
                for host, n in counts.items():
                    merged[host] = merged.get(host, 0) + n
            log_path.write_text(json.dumps(log, indent=2), encoding="utf-8")
        return 0

    if args.cmd == "agree":
        from .agreement import run_agree
        run_agree(out_dir, report, raw, args.ids, args.contact)
        return 0

    if args.cmd == "fetch-pdfs":
        from .vpnpdf import run_fetch_pdfs
        return run_fetch_pdfs(out_dir, raw, args.ids, args.max_downloads, contact=args.contact)

    if args.cmd == "finalize":
        from .tiebreak import run_finalize
        return run_finalize(out_dir, raw, args.ids, args.contact)

    if args.cmd == "check":
        return max(run_check(out_dir, i) for i in args.ids)

    if args.cmd == "validate-verify":
        status = 0
        for i in args.ids:
            vin = json.loads((out_dir / "results" / f"{i}.verify-input.json").read_text(encoding="utf-8"))
            path = out_dir / "results" / f"{i}.verify.json"
            errors = validate_verify(json.loads(path.read_text(encoding="utf-8")), vin) if path.exists() \
                else ["file missing"]
            print(f"{i}: " + ("ok" if not errors else "; ".join(errors)))
            status = status or bool(errors)
        return int(status)

    spec = load_spec(args.spec)
    summary = build(out_dir, report, raw, spec, apis_only=args.apis_only)
    print_summary(summary)
    print(f"\nWrote {out_dir}/enriched_metadata*.json, enrichment_report*.csv, enrichment_stats*.json",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
