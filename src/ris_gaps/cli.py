"""Command line: fetch RIS records and write a JSON report of missing metadata."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .checker import check_record
from .report import build_report
from .ris_client import RisClient
from .spec import DEFAULT_SPEC, load_spec


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ris-gaps", description=__doc__)
    who = p.add_mutually_exclusive_group()
    who.add_argument("--author", help='author name, e.g. "Heike Trautmann"')
    who.add_argument("--person-id", help="RIS person id, e.g. 100740")
    who.add_argument("--cql", help='raw CQL query, e.g. "type=journal_article"')
    p.add_argument("--limit", type=int, default=100, help="number of records (default 100)")
    p.add_argument("--sort", default="id.asc", help="RIS sort order (default id.asc)")
    p.add_argument("--spec", default=str(DEFAULT_SPEC), help="field spec YAML")
    p.add_argument("--out", default="output/ris/missing_metadata.json", help="report path")
    p.add_argument("--raw", default="output/ris/raw_records.json", help="where to save fetched RIS records")
    p.add_argument("--from-file", help="check records from a saved RIS JSON file instead of fetching")
    p.add_argument("--contact", help="contact email for the User-Agent header")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    spec = load_spec(args.spec)
    query: dict = {"limit": args.limit, "sort": args.sort}

    if args.from_file:
        records = json.loads(Path(args.from_file).read_text(encoding="utf-8"))[: args.limit]
        query["from_file"] = args.from_file
    else:
        with RisClient(contact=args.contact) as ris:
            cql = args.cql
            if args.author:
                args.person_id = ris.find_person_id(args.author)
                query["author"] = args.author
                print(f"Resolved {args.author!r} to RIS person id {args.person_id}", file=sys.stderr)
            if args.person_id:
                cql = f"person={args.person_id}"
                query["person_id"] = args.person_id
            query["cql"] = cql
            records = ris.export(cql=cql, sort=args.sort, limit=args.limit)
        print(f"Fetched {len(records)} records", file=sys.stderr)
        if args.raw:
            Path(args.raw).parent.mkdir(parents=True, exist_ok=True)
            Path(args.raw).write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    report = build_report([check_record(r, spec) for r in records], spec, query)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    s = report["summary"]
    print(f"Wrote {out} ({s['records']} records, {s['records_complete']} complete, "
          f"average completeness {s['average_completeness']})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
