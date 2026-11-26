# ris-metadata-gaps

Fetches publication records from the Paderborn University research information system
(<https://ris.uni-paderborn.de>) and reports which metadata properties are missing,
judged against the paper schema of the UPB knowledge graph
(<http://upbkg.data.dice-research.org/sparql>). The tool is read-only: it never writes to RIS.

## Usage

```bash
uv sync
uv run ris-gaps --author "Heike Trautmann" --limit 100
```

Other selections:

```bash
uv run ris-gaps --person-id 100740            # skip the name lookup
uv run ris-gaps --cql "type=journal_article"  # any RIS CQL query
uv run ris-gaps --from-file output/raw_records.json   # re-check saved records offline
```

Options: `--limit` (default 100), `--sort` (default `id.asc`, i.e. oldest RIS ids first),
`--spec`, `--out`, `--raw`, `--contact` (email for the User-Agent).

## Pipeline

1. **Fetch**: `GET /export?fmt=json&cql=person=<id>&sort=id.asc&limit=…` (pages of up to 300).
   `--author` first resolves the name to a RIS person id by searching RIS.
2. **Check**: every record is evaluated against `config/field_spec.yaml`, which maps each
   KG paper property (`schema:name`, `schema:volumeNumber`, `schema:abstract`, …) to RIS
   JSON fields and says for which publication types it is required or optional.
   Blank strings, empty lists and language `und` count as missing.
3. **Authors**: per author, checks full name (flags initials-only first names), ORCID
   (`schema:sameAs`) and affiliation at publication time (`schema:affiliation`).
4. **Write**: `output/missing_metadata.json` (report) and `output/raw_records.json` (the input).

## Report format

```jsonc
{
  "generated_at": "...", "query": {...}, "not_checked": {...},
  "summary": { "records": 100, "average_completeness": 0.84,
               "missing_required_counts": {"keywords": 94, ...},
               "missing_optional_counts": {...}, "author_missing_counts": {...} },
  "records": [{
    "ris_id": "46297", "ris_url": "...", "type": "conference", "year": "2023", "title": "...",
    "completeness": 0.818,               // share of required fields present
    "missing_required": [{"kg_property": "schema:keywords", "field": "keywords", "ris_fields": ["keyword"]}],
    "missing_optional": [...],
    "present": [...],
    "authors": [{"position": 1, "full_name": "...", "orcid": null, "missing": [...]}]
  }]
}
```

## Filling gaps and checking values against the paper

`/fill-gaps 46297 46298 …` (or `/fill-gaps --limit 5`) in Claude Code runs the whole workflow. Python does
everything deterministic (API responses cached under `output/*/cache/`); one Claude Code agent reads each
paper's PDF for what code can't settle. Design and results: [docs/PRD-metadata-fill.md](docs/PRD-metadata-fill.md);
rules for ambiguous values (year, venue, ISSN, publisher …): [docs/decisions.md](docs/decisions.md);
KG data model: [docs/schema/](docs/schema/).

| Step | What | Who |
|---|---|---|
| 1 `apis` | Crossref, OpenAlex, ORCID for each paper | Python, free |
| 2 `fetch-pdfs` | the publisher's PDF from the DOI (UPB VPN), else a free copy OpenAlex (or, failing that, Semantic Scholar) knows; a free copy is shown but doesn't count (D44) | Python, free |
| 3 `prepare` | code looks each value up in the PDF text; writes the agent's tasks | Python, free |
| 4 `vor-checker` | reads PDF pages 1–2 for what is left (always affiliations, keywords, editors, peer-reviewed) | 1 agent per paper |
| 5 `finalize` | the paper is always right when it shows the value; otherwise accepted when one source (RIS, Crossref, OpenAlex, ORCID works list) has it or several agree, review when they disagree (D44) | Python |
| 5b `equivalence-judge` ×2, `judge-merge` | name pairs code can't match (publisher, venue, affiliation): two agents say same / different / unsure, a verdict counts only when both give it and both pass 24 known-answer pairs; stored for all runs in `output/equivalence/verdicts.json` (D40) | 2 agents per run, Python |
| 6 `ris-kg-audit extract` | the KG's values for each paper (SPARQL, UPB VPN) | Python |
| 7 `build_excel.py` | Excel: workflow values, sources, hand-check columns, KG vs. checked values | Python |
| 7b `kg_corrections_excel.py`, `kg-correction-reviewer` | sheets of the wrong and the missing KG values (before, after, sources), re-checked row by row by a reviewer agent against the PDF and live Crossref / OpenAlex / RIS (Verdict yes / no) | Python, 1 agent per few papers |

The recipe is [.claude/skills/fill-gaps/SKILL.md](.claude/skills/fill-gaps/SKILL.md), the agent's instructions
[.claude/agents/vor-checker.md](.claude/agents/vor-checker.md). Run headless with `claude -p "/fill-gaps --limit 5"`
(allow the tools first, see below).

```bash
uv sync --group reports
uv run ris-fill apis --ids 46297,46298                 # → output/enrichment/work/
uv run --group reports ris-fill fetch-pdfs 46297 46298 # → output/enrichment-v2/review_pdfs/ (UPB VPN for licensed PDFs)
uv run --group reports ris-fill prepare 46297 46298    # → output/enrichment-v2/tiebreak/, then the vor-checker agent
uv run --group reports ris-fill finalize 46297 46298   # → output/enrichment-v2/final_metadata.json (+ output/equivalence/pending.json)
uv run ris-fill judge-merge                             # after the two equivalence-judge agents; then finalize again
uv run ris-kg-audit extract --ids 46297,46298            # → output/kg-audit/kg/ (UPB VPN; or --oldest 10)
uv run --group reports python scripts/build_excel.py --final output/enrichment-v2/final_metadata.json --out heike-tested-papers-v2.xlsx
uv run --group reports python scripts/compare_methods.py   # earlier method vs this one → method-v1-vs-v2.xlsx
uv run --group reports python scripts/kg_corrections_excel.py [--fills]   # wrong (or, --fills, missing) KG values: before, after, sources, reviewer verdict → kg-corrections-v2.xlsx / kg-fills-v2.xlsx
#   reviewer: kg-correction-reviewer agent per paper on output/kg-review[-fills]/<id>.input.json, then re-run the script
```

**Outputs**: `heike-tested-papers-v2.xlsx` (one row per paper, each key one column. Sheets: KG, the KG value plus a
corrected column with `[source: …]`, red where the KG is missing or different, empty when it agrees; Workflow,
value, sources and a check column per key, a link to the paper; Stats, formulas over the checks; Re-check, a fixed
10% to check twice; Rules. Rebuilding keeps what you typed), `output/enrichment-v2/final_metadata.json`,
`paper-pdfs/` (PDF copies next to the Excel, which links to them; not committed), [docs/kg-queries.txt](docs/kg-queries.txt).

**The earlier method** (researcher → verifier → 2-source majority → publisher tie-break, plus a separate KG audit
with its own two agents) was replaced on 2026-11-24. Its code is at git tag `method-v1-two-source`; its results stay
in `output/enrichment/results/`, `output/kg-audit/` and the hand-check workbook `heike-tested-papers.xlsx`
(frozen results: `output/handcheck/frozen_final_metadata.json`), which `build_excel.py` without `--final` still builds.

**Reports**: `cd scripts/deck && npm install && ./screenshots.sh && node build.js` (slide deck in
`docs/presentation/`, PDF via LibreOffice); `node build_brief.js` for the short brief. Both still describe the
earlier method.

**Publisher PDFs and the VPN**: `fetch-pdfs` runs locally, so on the UPB VPN publishers (Springer, IEEE, ACM,
T&F, Wiley) recognise the university IP. No login is needed; do **not** put UPB credentials in `.env` or any
file here. Publishers forbid bulk downloads, so it fetches at most 10 PDFs per run, 5 s apart. MIT Press and
Taylor & Francis refuse scripted downloads even on the VPN: save those PDFs by hand as
`output/enrichment-v2/review_pdfs/<id>.pdf`. PDFs stay local (`.gitignore`).

**Reproducibility**: the Python steps give the same result from the same inputs and cache. The agent reads live
files and pages, so re-runs can differ; its outputs (`output/enrichment-v2/results/`) are committed as the record.

**Permissions for unattended runs**: add `.claude/settings.json` with an allow list for
`Bash(uv run ris-fill *)`, `Bash(uv run ris-kg-audit *)`, `Bash(uv run --group reports *)`,
`WebSearch`, `WebFetch` and `Edit(output/**)`; otherwise Claude Code asks before each step.

## Known limitations

- RIS stores no author affiliations, so "affiliation at time of publication" is always
  reported missing. Authors with a RIS person id are UPB members, but that says nothing
  about where they were when the paper appeared.
- Required/optional rules per type are hand-mapped from the KG schema; edit the YAML to change them.

## Tests

```bash
uv run pytest
```
