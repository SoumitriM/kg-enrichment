# Paper node

- **Type:** `schema:CreativeWork`, recognised by having `upbv:publicationType`
- **IRI:** `http://upbkg.data.dice-research.org/id/publication/ris/<RIS id>`
  (or `…/ris/bib/<bibtex key>` for BibTeX imports)
- **Count:** 35,182 papers (2026-10-27)

## Mandatory or optional?

The KG itself defines no rules: it has no SHACL shapes or ontology constraints (checked
2026-10-27). This page therefore uses two sources:

1. **What the KG always fills.** A property present on 100% of papers is effectively
   mandatory in the KG.
2. **The rules in [config/field_spec.yaml](../../config/field_spec.yaml).** These say, per
   publication type, which properties a complete paper record needs. `ris-gaps` and
   `ris-fill` report gaps against these rules.

Levels used in the table:

| Level | Meaning |
|---|---|
| **Mandatory** | Always present in the KG **and** required for every publication type |
| **Required** for … | Must be present for the listed publication types, otherwise it is a gap |
| **Optional** for … | Nice to have for the listed types; a missing value is reported as optional |
| **Not checked** | Present in the KG, but deliberately not judged (derived or rare) |

Publication types are grouped as follows (RIS type names):

| Group | RIS types |
|---|---|
| Articles | `journal_article`, `review`, `newspaper_article` |
| Proceedings papers | `conference`, `conference_abstract` |
| Chapters | `book_chapter`, `encyclopedia_article` |
| Whole books | `book`, `dissertation`, `habilitation`, `mastersthesis`, `report`, `working_paper`, `preprint`, and the edited volumes |
| Edited volumes | `book_editor`, `conference_editor`, `journal_editor` |
| Other | `misc`, `research_data` |

## Properties

"Coverage" is the share of the 35,182 papers that have the property.

| Property | Level | Value type | Coverage | Source | Notes |
|---|---|---|---|---|---|
| `rdf:type` | **Mandatory** | `schema:CreativeWork` | 100% | KG | |
| `schema:name` | **Mandatory** | text | 100% | RIS | Title. Can hold several variants (e.g. straight vs curly apostrophe). |
| `schema:datePublished` | **Mandatory** | text (year) | 100% | RIS | Often stored twice. |
| `schema:inLanguage` | **Mandatory** | text (`en`, `de`, …) | 100% | RIS | `und` (undetermined) counts as missing. |
| `upbv:publicationType` | **Mandatory** (not checked) | text (German RIS label) | 100% | RIS, mapped | `Journalartikel`, `Sammelbandbeitrag`, `Konferenzband`, `Monographie`, `Preprint`, … There is **no conference-paper type**: RIS `conference` becomes `Sonstiger Publikationstyp` ("other"). |
| `schema:identifier` | **Mandatory** (the RIS id) | text with prefix | 100% | RIS + KG | Always holds the RIS id (`"46420"`). The other identifiers inside it have their own rules: see DOI, ISSN, ISBN rows. DOIs can appear twice in different case; some ISSNs are cut from the ISBN. |
| `dcterms:accessRights` | Always present · **Optional** as open-access status (all types) | text | 100% | RIS OA flag | `Open` or `Metadata` (no OA file in RIS). Not a real open-access status. |
| `schema:author` | **Required** for all types except edited volumes | → Person | 98.6% | RIS | **Unordered.** See [author.md](author.md). |
| `schema:keywords` | **Required** for all types | text | 12.8% | RIS | Author keywords. The most often missing required field. |
| DOI (`"DOI:…"` in `schema:identifier`, `schema:sameAs`) | **Required** for articles, proceedings papers, chapters · **Optional** for whole books, other | text / IRI | 39.0% (`sameAs`) | RIS `doi` | `schema:sameAs` is always the `https://doi.org/…` link. |
| `schema:isPartOf` | **Required** for articles, proceedings papers, chapters | → Venue | 84.1% | RIS `publication` | Journal, proceedings or book. See [related-nodes.md](related-nodes.md). |
| `schema:pageStart` / `schema:pageEnd` | **Required** for articles, proceedings papers, chapters | text | 61.1% / 57.0% | RIS `page` | An article number counts instead of pages. |
| `schema:abstract` | **Required** for articles, proceedings papers, chapters, books, dissertations, habilitations, reports, working papers, preprints · **Optional** for edited volumes, master's theses, other | text | 19.6% | RIS | |
| `schema:volumeNumber` | **Required** for articles · **Optional** for proceedings papers, chapters | text | 35.1% | RIS | For LNCS-type series: the series volume. |
| `schema:issueNumber` | **Required** for journal articles | text | 25.7% | RIS | |
| ISSN (`"ISSN:…"` in `schema:identifier`) | **Required** for articles · **Optional** for proceedings papers | text | n/a | RIS | ISSN is not its own property on papers (only on venue nodes). |
| `schema:isbn` (and `"ISBN:…"`) | **Required** for chapters, books, edited books and proceedings volumes · **Optional** for proceedings papers, dissertations, habilitations, reports, working papers | text | 11.8% | RIS | Usually only one of print / electronic. |
| `schema:publisher` | **Required** for proceedings papers, chapters, books, edited books and proceedings volumes · **Optional** for articles, dissertations, habilitations, reports, working papers | → Organization | 43.1% | RIS | Name + location node. |
| `schema:editor` | **Required** for chapters and edited volumes · **Optional** for proceedings papers | → Person | 23.8% | RIS | Editors are often stored twice as separate nodes. |
| Publisher place (`schema:location` on the publisher node) | **Optional** for proceedings papers, chapters, whole books | text | 25% of publishers | RIS `place` | |
| `schema:numberOfPages` | **Optional** for whole books | text | 56.7% | RIS / derived | On articles and chapters it is derived from the page range. |
| `schema:url` | **Optional** for all types | text | 12.2% | RIS | Full text or landing page. |
| `upbv:peerReviewed` | **Optional** for articles, proceedings papers | `true` | 8.4% | RIS `quality_controlled` | Only `true` is stored; absent ≠ not reviewed. |
| `schema:bookEdition` | **Optional** for books, edited books | text | 1.2% | RIS | |
| `upbv:documentType` | Not checked | text | 61.6% | RIS, mapped | `Artikel` or `Sonstiger Dokumenttyp` |
| `schema:about` | Not checked | → Topic | 62.4% | OpenAlex | Research topics added by the KG, not author keywords. |
| `schema:alternateName` | Not checked | text | 1.4% | RIS | Alternative title; only applies to a few papers. |
| `dcterms:license` | Not checked | text | 0.9% | RIS | Rare. |
| `schema:codeRepository` | Not checked | text | 0.8% | RIS | Rare. |

A paper's **completeness** in `ris-gaps` is the share of its *required* properties that are
present. Optional and not-checked properties don't count.

Not stored at all: author order, affiliation per paper, ISSN as its own property (only as
`"ISSN:…"` text inside `schema:identifier`), open-access status (gold/green/…).

## Example: RIS 46420

*A Convergence Criterion for Multiobjective Evolutionary Algorithms Based on Systematic
Statistical Testing*, PPSN X, 2008. The "Correct?" column is the result of the audit in
`output/kg-audit/` (truth = publisher page, then Crossref).

### Paper node `…/id/publication/ris/46420`

| Property | Value in KG | Correct? |
|---|---|---|
| `schema:name` | "A Convergence Criterion for Multiobjective Evolutionary Algorithms Based on Systematic Statistical Testing" (stored twice) | ✓ |
| `schema:datePublished` | "2008" (stored twice) | ✓ |
| `schema:abstract` | "A systematic approach for determining the generation number…" | not checked |
| `schema:inLanguage` | "en" | ✓ |
| `schema:pageStart` / `pageEnd` | 825 / 836 | ✓ |
| `schema:numberOfPages` | 12 | ✓ |
| `schema:isbn` | "9783540877004" | ✓ (electronic; print 9783540876991 missing) |
| `schema:identifier` | "46420" | ✓ |
| | "DOI:10.1007/978-3-540-87700-4_82" | ✓ |
| | "ISBN:9783540877004" | ✓ |
| | "ISSN:54087700" | ✗ invalid, cut from the ISBN (real: 0302-9743 / 1611-3349) |
| | "bibtex:Trautmann_Ligges_Mehnen_Preuss_2008" | n/a |
| `upbv:publicationType` | "Sonstiger Publikationstyp" | ✗ conference paper (RIS: `conference`) |
| `dcterms:accessRights` | "Metadata" | n/a |
| `schema:volumeNumber`, `issueNumber`, `keywords`, `url` | none | volume missing (LNCS 5199) |
| `schema:author` | → 4 person nodes | see below |
| `schema:editor` | → 8 person nodes | see below |
| `schema:isPartOf` | → venue node | ✓ |
| `schema:publisher` | → organisation node | ✓ |
| `schema:about` | → 3 OpenAlex topics | n/a |

### Authors (printed order: Trautmann, Ligges, Mehnen, Preuss)

| Node | `schema:name` (all variants) | `schema:sameAs` | `schema:affiliation` | Printed on paper (2008) |
|---|---|---|---|---|
| `…/orcid/0000-0002-9788-8282` | Trautmann, Heike · `upbv:uniId` 100740 | ORCID · 2 OpenAlex ids | Paderborn University; University of Münster ✗ | Dept. of Statistics, TU Dortmund |
| `…/person/hash/36b227b9f922` | Ligges, Uwe | 0000-0001-5875-6167 · OpenAlex | TU Dortmund University | TU Dortmund ✓ |
| `…/person/hash/03ed8d8a7446` | Mehnen, Jorn · Mehnen, J. · Mehnen, J · Mehnen, Jörn | 0000-0001-6625-436X · OpenAlex | University of Strathclyde ✗ | Cranfield University |
| `…/person/hash/12339560c729` | Preuss, Mike · Preuß, Mike | 0000-0003-4681-1346 · OpenAlex | Leiden University ✗ | TU Dortmund |

### Editors: 5 people stored as 8 nodes

| Editor | Nodes | Extra data |
|---|---|---|
| Rudolph, Günter | 1 (Rudolph, Günter · Rudolph, G · Rudolph, Guenter) | ORCID 0000-0003-4223-5257 · TU Dortmund |
| Jansen, Thomas | 1 | ORCID 0000-0002-1596-086X · affiliation ROR `016xsfp80` |
| Beume, Nicola | **2** ✗ | none |
| Lucas, Simon | **2** ✗ | none |
| Poloni, Carlo | **2** ✗ | none |

### Venue, publisher, topics

| Link | Node | Values |
|---|---|---|
| `schema:isPartOf` | `…/id/venue/05a6acd1d987` | name "Parallel Problem Solving from Nature – PPSN X" ✓ |
| `schema:publisher` | `…/id/org/2c3eb6218717` | name "Springer Berlin Heidelberg" ✓ · location "Berlin, Heidelberg" ✓ |
| `schema:about` | `openalex.org/subfields/1702` · `fields/17` · `subfields/1703` | Artificial Intelligence · Computer Science · Computational Theory and Mathematics |

## Query

All properties of one paper, with names for linked nodes:

```sparql
PREFIX schema: <https://schema.org/>
SELECT ?property ?value ?valueLabel WHERE {
  <http://upbkg.data.dice-research.org/id/publication/ris/46420> ?property ?value .
  OPTIONAL { ?value schema:name ?valueLabel }
} ORDER BY ?property
```
