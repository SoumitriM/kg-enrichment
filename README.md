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
| 1 `apis` | Crossref, OpenAlex, ORCID for each paper; Scopus's author affiliations for any paper with a DOI (needs `ELSEVIER_API_KEY` and the UPB network; Scopus confirms a value, it never overrules one, D65); for Springer DOIs (10.1007/…) also Springer Nature's Meta API, read in `prepare` (needs `SPRINGER_META_KEY` in `.env`, D52) | Python, free |
| 2 `fetch-pdfs` | first the RIS record's own file links (a DOI in a link goes through its publisher, a Zenodo record gives its PDF; D64), then the publisher's PDF from the DOI (UPB VPN), else a free copy OpenAlex (or, failing that, Semantic Scholar) knows (for a HAL record OpenAlex gives only as a landing page, its `/document` PDF), and last the PDF OpenAlex hosts itself (content.openalex.org, needs `OPENALEX_KEY`, 100 credits each, D56); for Elsevier DOIs (10.1016/…) the publisher's PDF comes from Elsevier's article API (needs `ELSEVIER_API_KEY` in `.env` and the VPN, D63); for a paper with no DOI, the free copy Semantic Scholar has for exactly that title (D64); a free copy is shown but doesn't count (D44) | Python, free |
| 3 `prepare` | code looks each value up in the PDF text; writes the agent's tasks | Python, free |
| 4 `vor-checker` | reads the text of PDF pages 1–2 (`pdf_text` in its task file; the PDF itself only when scanned or unclear) for what is left: affiliations and keywords code did not find printed, editors (D48) | 1 agent per paper |
| 5 `finalize` | the paper is always right when it shows the value; otherwise accepted when one source (RIS, Crossref, OpenAlex, ORCID works list, Springer) has it or several agree, review when they disagree (D44). Without the publisher's PDF, Springer's record stands in for the paper (D52) | Python |
| 6 `ris-kg-audit extract` | the KG's values for each paper (SPARQL, UPB VPN) | Python |
| 7 `build_excel.py` | Excel: workflow values, sources, hand-check columns, KG vs. checked values. Steps 1–5 keep differently written names apart; here the name pairs code can't match (sources against each other, and the KG's value against the workflow's) go to the judges | Python |
| 7a `equivalence-judge` ×2, `judge-merge` | publisher, venue and affiliation pairs: two agents say same / different / unsure, a verdict counts only when both give it and both pass 24 known-answer pairs; stored for all runs in `output/equivalence/verdicts.json` (D40). Then `finalize` and `build_excel.py` again | 2 Haiku agents per run, Python |
| 7b `kg_corrections_excel.py`, `kg-correction-reviewer` | sheets of the wrong and the missing KG values (before, after, sources), re-checked row by row by a reviewer agent against the PDF and live Crossref / OpenAlex / RIS (Verdict yes / no) | Python, 1 agent per few papers |

The recipe is [.claude/skills/fill-gaps/SKILL.md](.claude/skills/fill-gaps/SKILL.md), the agent's instructions
[.claude/agents/vor-checker.md](.claude/agents/vor-checker.md). Run headless with `claude -p "/fill-gaps --limit 5"`
(allow the tools first, see below).

```bash
uv sync --group reports
uv run ris-fill apis --ids 46297,46298                 # → output/runs/v2-15papers/work/
uv run --group reports ris-fill fetch-pdfs 46297 46298 # → output/runs/v2-15papers/review_pdfs/ (UPB VPN for licensed PDFs); at most 10 downloads a run, run it again until no paper says "run again"; a paper tried without a PDF is skipped (delete its review_pdfs/<id>.json to retry)
uv run --group reports ris-fill prepare 46297 46298    # → output/runs/v2-15papers/tiebreak/, then the vor-checker agent
uv run --group reports ris-fill finalize 46297 46298   # → output/runs/v2-15papers/final_metadata.json (+ unsettled_pairs.json)
uv run ris-kg-audit extract --ids 46297,46298            # → output/kg/papers/ (UPB VPN; or --oldest 10)
uv run --group reports python scripts/build_excel.py --final output/runs/v2-15papers/final_metadata.json --out reports/heike-tested-papers-v2.xlsx   # (+ output/equivalence/pending.json)
uv run ris-fill judge-merge                             # after the two equivalence-judge agents; then finalize and build_excel.py again
uv run --group reports python scripts/compare_methods.py   # earlier method vs this one → reports/archive/method-v1-vs-v2.xlsx
uv run --group reports python scripts/kg_corrections_excel.py [--fills]   # wrong (or, --fills, missing: filled or why empty) KG values: before, disagreeing values, after, sources, reviewer verdict → reports/kg-corrections-v2.xlsx / reports/kg-fills-v2.xlsx
#   reviewer: kg-correction-reviewer agent per paper on output/review/{corrections,fills}/<id>.input.json, then re-run the script
uv run python scripts/vor_single_call.py --run output/runs/opt-20papers   # dev test: the vor-checker step as one model call per paper (no tools, like the API) via `claude -p`; writes <run>/single_call/, compares with the agent, records API-rate cost
uv run --with pymupdf --group reports python scripts/component_stats.py --run output/runs/v2-15papers   # precision / recall / accuracy of the code PDF check, the vor-checker and the two judges against automatic references (an Opus blind read of each PDF, the 24 known-answer pairs); writes <run>/blind_read/ and <run>/component_stats.json (--no-read: no model calls); its `openalex_wrong_paper_cells` lists every cell where OpenAlex differs from what the paper prints, beside the workflow's value (--openalex /nonexistent: OpenAlex's values as the run fetched them, as the dashboard uses)
uv run --group reports python scripts/nopdf_stats.py --run output/runs/v2-dbonly   # papers without PDF text: the workflow without PDF and agent (prepare with an empty review_pdfs/, then `finalize --no-agent`) vs OpenAlex alone; answer = publisher record, else 2 sources agree, else 1 non-OpenAlex source; the JSON also lists `openalex_wrong_cells`, each cell OpenAlex gets wrong with the answer and the rule that gave it
uv run python scripts/orcid_check.py   # every accepted ORCID against the name on its public ORCID record -> <run>/orcid_check.json, used by the stats scripts (D57)
uv run --group reports python scripts/openalex_eval.py --out reports/openalex-eval-156papers.xlsx --data output/openalex-eval-156papers   # OpenAlex alone vs the workflow on the run's papers (needs OPENALEX_KEY in .env; defaults: reports/openalex-eval-15papers.xlsx, output/openalex-eval/)
```

**OpenAlex-only evaluation** (`scripts/openalex_eval.py`): reads the run's `kg_comparison.json` and `final_metadata.json`
(never changes them, never queries the KG), fetches each paper from OpenAlex by the KG's DOI (else RIS's, else a title
search), and grades every value with the workflow's own comparison rules. Ground truth = the workflow's accepted
values, except those whose only source was OpenAlex (circular). Three datasets, the raw OpenAlex answers and its own
name-pair verdicts (`eval_verdicts.json`, D20/D22) go to the `--data` folder; `output/equivalence/` is left alone. Papers with no KG
node get rows with an empty KG value. Per-author values (name, ORCID, affiliation) are paired with OpenAlex's author
by surname (shared surname: same first initial, then the nearest position), not by RIS position, since RIS order is not
always the printed order (46300 lists authors 5 and 6 swapped). OpenAlex's affiliations are reduced to one text per institution, and two affiliation texts with the same words in any order count as the same (D58). OpenAlex's "Last, First" display names give the part before the comma as surname, and author lists in different name forms (surnames only, "Last, First", "First Last") are compared name by name (D61). A city or postal address around the printed institution, and OpenAlex affiliation texts with no institution link beside a linked one (HAL team names), don't make an affiliation wrong (D62). To apply the OpenAlex rules (D58, D61) to a saved run without re-running it: `uv run python scripts/apply_openalex_affiliations.py --run output/runs/v2-15papers --raw output/ris/raw_records.json`, then the stats again. Where OpenAlex hosts the PDF (content.openalex.org, 100 credits each), code
To add Scopus's affiliations (D65) to a saved run: `uv run python scripts/apply_scopus_affiliations.py --run output/runs/<run> --raw <raw_records.json>`.
To fix swapped RIS names, author lists of wrong surnames (D68) and names in review only for their form (D70) in a saved run: `uv run python scripts/apply_author_names.py --run output/runs/<run>` (finalize does it for new runs).
The stats dashboard's datasets (allstats, judges, coverage): `uv run --group reports python scripts/export_dashboard.py output/runs/v2-15papers <out dir> "output/runs/sample20:output/ris/sample20/raw_records.json:Stratified 20" "output/runs/sample100:output/ris/sample100/raw_records.json:Stratified 100" "output/runs/sample_years:output/ris/sample_years/raw_records.json:2024–2026"`.
The user's marks on the audit page (D66) are kept in `output/audit/openalex_marks.json` and decide OpenAlex's cells in both stats scripts; after new marks, export them again and re-run the stats.
For papers without PDF text, `scripts/publisher_page_tasks.py` and `scripts/publisher_page_meta.py` (or the `page-reader` agent) read the publisher's page for cells no two sources settle (D67).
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
T&F, Wiley, and Elsevier through its API) recognise the university IP. No login is needed; do **not** put UPB credentials in `.env` or any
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
