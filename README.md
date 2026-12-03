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
uv run ris-gaps --from-file output/ris/raw_records.json   # re-check saved records offline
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
4. **Write**: `output/ris/missing_metadata.json` (report) and `output/ris/raw_records.json` (the input).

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
| 6 `ris-kg-audit extract` | the KG's values for each paper (SPARQL, UPB VPN) | Python |
| 7 `build_excel.py` | Excel: workflow values, sources, hand-check columns, KG vs. checked values. Steps 1–5 keep differently written names apart; here the name pairs code can't match (sources against each other, and the KG's value against the workflow's) go to the judges | Python |
| 7a `equivalence-judge` ×2, `judge-merge` | publisher, venue and affiliation pairs: two agents say same / different / unsure, a verdict counts only when both give it and both pass 24 known-answer pairs; stored for all runs in `output/equivalence/verdicts.json` (D40). Then `finalize` and `build_excel.py` again | 2 agents per run, Python |
| 7b `kg_corrections_excel.py`, `kg-correction-reviewer` | sheets of the wrong and the missing KG values (before, after, sources), re-checked row by row by a reviewer agent against the PDF and live Crossref / OpenAlex / RIS (Verdict yes / no) | Python, 1 agent per few papers |

The recipe is [.claude/skills/fill-gaps/SKILL.md](.claude/skills/fill-gaps/SKILL.md), the agent's instructions
[.claude/agents/vor-checker.md](.claude/agents/vor-checker.md). Run headless with `claude -p "/fill-gaps --limit 5"`
(allow the tools first, see below).

```bash
uv sync --group reports
uv run ris-fill apis --ids 46297,46298                 # → output/runs/v2-15papers/work/
uv run --group reports ris-fill fetch-pdfs 46297 46298 # → output/runs/v2-15papers/review_pdfs/ (UPB VPN for licensed PDFs)
uv run --group reports ris-fill prepare 46297 46298    # → output/runs/v2-15papers/tiebreak/, then the vor-checker agent
uv run --group reports ris-fill finalize 46297 46298   # → output/runs/v2-15papers/final_metadata.json (+ unsettled_pairs.json)
uv run ris-kg-audit extract --ids 46297,46298            # → output/kg/papers/ (UPB VPN; or --oldest 10)
uv run --group reports python scripts/build_excel.py --final output/runs/v2-15papers/final_metadata.json --out reports/heike-tested-papers-v2.xlsx   # (+ output/equivalence/pending.json)
uv run ris-fill judge-merge                             # after the two equivalence-judge agents; then finalize and build_excel.py again
uv run --group reports python scripts/compare_methods.py   # earlier method vs this one → reports/archive/method-v1-vs-v2.xlsx
uv run --group reports python scripts/kg_corrections_excel.py [--fills]   # wrong (or, --fills, missing: filled or why empty) KG values: before, disagreeing values, after, sources, reviewer verdict → reports/kg-corrections-v2.xlsx / reports/kg-fills-v2.xlsx
#   reviewer: kg-correction-reviewer agent per paper on output/review/{corrections,fills}/<id>.input.json, then re-run the script
uv run --group reports python scripts/openalex_eval.py --out reports/openalex-eval-45papers.xlsx --data output/openalex-eval-45papers   # OpenAlex alone vs the workflow on the run's papers (needs OPENALEX_KEY in .env; defaults: reports/openalex-eval-15papers.xlsx, output/openalex-eval/)
```

**OpenAlex-only evaluation** (`scripts/openalex_eval.py`): reads the run's `kg_comparison.json` and `final_metadata.json`
(never changes them, never queries the KG), fetches each paper from OpenAlex by the KG's DOI (else RIS's, else a title
search), and grades every value with the workflow's own comparison rules. Ground truth = the workflow's accepted
values, except those whose only source was OpenAlex (circular). Three datasets, the raw OpenAlex answers and its own
name-pair verdicts (`eval_verdicts.json`, D20/D22) go to the `--data` folder; `output/equivalence/` is left alone. Papers with no KG
node get rows with an empty KG value. Where OpenAlex hosts the PDF (content.openalex.org, 100 credits each), code
searches its text for values the metadata lacks (sheet 7: an upper bound, since it searches for the known answer).

**Outputs**: `reports/heike-tested-papers-v2.xlsx` (one row per paper, each key one column. Sheets: KG, the KG value plus a
corrected column with `[source: …]`, red where the KG is missing or different, empty when it agrees; Workflow,
value, sources and a check column per key, a link to the paper; Stats, formulas over the checks; Re-check, a fixed
10% to check twice; Rules. Rebuilding keeps what you typed), `output/runs/v2-15papers/final_metadata.json`,
`reports/paper-pdfs-v2/` (PDF copies next to the Excel, which links to them; not committed), [docs/kg-queries.txt](docs/kg-queries.txt).

**The earlier method** (researcher → verifier → 2-source majority → publisher tie-break, plus a separate KG audit
with its own two agents) was replaced on 2026-11-24. Its code is at git tag `method-v1-two-source`; its results stay
in `output/runs/v1-15papers/results/`, `output/kg/` and the hand-check workbook `reports/archive/heike-tested-papers.xlsx`
(frozen results: `output/handcheck/frozen_final_metadata.json`), which `build_excel.py` without `--final` still builds.

**Reports**: `cd scripts/deck && npm install && ./screenshots.sh && node build.js` (slide deck in
`docs/presentation/`, PDF via LibreOffice); `node build_brief.js` for the short brief. Both still describe the
earlier method.

**Publisher PDFs and the VPN**: `fetch-pdfs` runs locally, so on the UPB VPN publishers (Springer, IEEE, ACM,
T&F, Wiley) recognise the university IP. No login is needed; do **not** put UPB credentials in `.env` or any
file here. Publishers forbid bulk downloads, so it fetches at most 10 PDFs per run, 5 s apart. MIT Press and
Taylor & Francis refuse scripted downloads even on the VPN: save those PDFs by hand as
`output/runs/v2-15papers/review_pdfs/<id>.pdf`. PDFs stay local (`.gitignore`).

**Reproducibility**: the Python steps give the same result from the same inputs and cache. The agent reads live
files and pages, so re-runs can differ; its outputs (`output/runs/v2-15papers/results/`) are committed as the record.

**Permissions for unattended runs**: add `.claude/settings.json` with an allow list for
`Bash(uv run ris-fill *)`, `Bash(uv run ris-kg-audit *)`, `Bash(uv run --group reports *)`,
`WebSearch`, `WebFetch` and `Edit(output/**)`; otherwise Claude Code asks before each step.

## Project layout

```
src/ris_gaps/          the code: ris-gaps (cli, checker, spec), ris-fill (fill/), ris-kg-audit (kgaudit/)
scripts/               Excel and report builders (build_excel, kg_corrections_excel, kg_report, compare_methods, openalex_eval)
tests/                 pytest, with the judges' calibration pairs in tests/fixtures/
config/field_spec.yaml which fields each publication type needs
.claude/               the agents (vor-checker, equivalence-judge, kg-correction-reviewer) and the /fill-gaps skill
docs/                  PRD, decisions, ambiguities for review, KG schema and queries, old slide decks
reports/               the Excel deliverables, next to the PDF copies they link to (PDFs not committed)
  archive/             method-1 hand-check workbook and the method comparison
output/
  ris/                 RIS records and the gap report (ris-gaps)
  runs/<run>/          one folder per run: work/, review_pdfs/, tiebreak/, results/, final_metadata.json,
                       kg_comparison.json. v2-15papers is the current test run; latest10, kgnewest10 are
                       earlier method-2 runs; v1-15papers is method 1
  kg/papers/           the KG's values per paper (ris-kg-audit extract)
  equivalence/         the judges' input, answers and stored verdicts (shared by all runs)
  review/              the reviewer agent's input and verdicts (corrections/, fills/)
  handcheck/           frozen method-1 results for the hand-check workbook
```

## Known limitations

- RIS stores no author affiliations, so "affiliation at time of publication" is always
  reported missing. Authors with a RIS person id are UPB members, but that says nothing
  about where they were when the paper appeared.
- Required/optional rules per type are hand-mapped from the KG schema; edit the YAML to change them.

## Tests

```bash
uv run pytest
```
