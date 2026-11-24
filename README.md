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

## Filling gaps and auditing the knowledge graph

Two more tools build on `ris-gaps`. Both mix plain Python steps (deterministic, API responses
cached under `output/*/cache/`) with Claude Code agents, which hand work to each other
through JSON files. Design and results: [docs/PRD-metadata-fill.md](docs/PRD-metadata-fill.md);
KG data model: [docs/schema/](docs/schema/).

| Run in Claude Code | What it does |
|---|---|
| `/fill-gaps 46297 46298 …` or `/fill-gaps --limit 5`, optional `--required-only` | Fill missing RIS metadata: free databases (Crossref, OpenAlex, ORCID) → `metadata-researcher` agent → `metadata-verifier` agent → 2-source rule → publisher PDF download (UPB VPN) → `vor-checker` agent (PDF / publisher page only) → review list → Excel |
| `/kg-audit` (options `--orcid`, `--oldest N`) | Check the UPB KG against the published papers: KG (SPARQL, needs UPB VPN) → Crossref/OpenAlex → `kg-audit-researcher` → compare → `kg-audit-verifier` → report → Excel |

The step-by-step recipes are in [.claude/skills/fill-gaps/SKILL.md](.claude/skills/fill-gaps/SKILL.md)
and [.claude/skills/kg-audit/SKILL.md](.claude/skills/kg-audit/SKILL.md); the agents'
instructions in [.claude/agents/](.claude/agents/). Run headless with
`claude -p "/fill-gaps --limit 5"` (allow the tools first, see below).

**Python steps** (each also runnable by hand):

```bash
uv sync --group reports
uv run ris-fill apis --ids 46297,46298        # databases → output/enrichment/work/ (--required-only: web-search required fields only)
uv run ris-fill check 46297 46298             # after the researcher agent
uv run ris-fill validate-verify 46297 46298   # after the verifier agent
uv run ris-fill report
uv run ris-fill agree 46297 46298             # 2-source rule → tie-break tasks
uv run --group reports ris-fill fetch-pdfs 46297 46298 # publisher PDFs; on the UPB VPN licensed ones work
uv run --group reports ris-fill finalize 46297 46298   # after the vor-checker agent

uv run ris-kg-audit extract --oldest 10 && uv run ris-kg-audit apis && uv run ris-kg-audit tasks
uv run ris-kg-audit claims                    # after the researcher agent
uv run ris-kg-audit report                    # after the verifier agent
```

**Outputs**: `heike-tested-papers.xlsx` (one row per paper, each key one column. Sheets: KG, KG value plus a corrected column with
`[source: …]`, red where the KG is missing or different, empty when it agrees; Workflow, value, sources
`[openalex, crossref, …]` and a check column per key, a link to the paper, pink rows where the KG needed a correction;
Stats, formulas over the checks; Re-check, a fixed 10% to check twice; Rules.
Rebuilding keeps what you typed. The workflow results are frozen in
`output/handcheck/frozen_final_metadata.json`; pass `--refreeze` to replace them),
`output/enrichment/review_list.csv`, `output/enrichment/review_pdfs/` and `paper-pdfs/` (copy next to the Excel, which links to it: upload the Excel
and this folder together, e.g. to SharePoint; not committed: publisher
PDFs), `output/kg-audit/audit_report.csv`, [docs/kg-queries.txt](docs/kg-queries.txt) (SPARQL queries).

**Reports**: `uv run --group reports python scripts/build_excel.py` (Excel);
`cd scripts/deck && npm install && ./screenshots.sh && node build.js` (slide deck in
`docs/presentation/`, PDF via LibreOffice); `node build_brief.js` for the short brief
`UPB-KG-and-source-checks` (how the KG gets its data, the plan, the source rule with Excel examples).

**Publisher PDFs and the VPN**: `fetch-pdfs` runs locally, so on the UPB VPN publishers (Springer, IEEE, ACM,
T&F, Wiley) recognise the university IP. No login is needed; do **not** put UPB credentials in `.env` or any
file here. Publishers forbid bulk downloads, so it fetches at most 10 PDFs per run, 5 s apart, and only for
papers with values still to settle. PDFs stay local (`.gitignore`).

**Reproducibility**: the Python steps give the same result from the same inputs and cache.
Agent steps are language-model runs on live web pages; re-runs can differ, so their outputs
(`results/`, `truth_web/`, `verdicts/`) are committed as the record of each run.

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
