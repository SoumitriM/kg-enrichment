# UPB knowledge graph: schema

How the UPB knowledge graph (KG) stores publications and the people, venues and
organisations around them. Measured against the live KG on 2026-10-27.

- Endpoint: `http://upbkg.data.dice-research.org/sparql` (UPB network or VPN only)
- Built by the DICE group from RIS (ris.uni-paderborn.de), enriched from OpenAlex and ROR
- Vocabularies: `schema:` = `https://schema.org/`, `upbv:` = `http://upbkg.data.dice-research.org/vocab/`,
  `dcterms:` = `http://purl.org/dc/terms/`

| File | Node type |
|---|---|
| [paper.md](paper.md) | Paper (`schema:CreativeWork` with `upbv:publicationType`): mandatory, required and optional properties per publication type, with the example RIS 46420 |
| [author.md](author.md) | Person: authors and editors (`schema:Person`): mandatory, required and optional properties, with the example Heike Trautmann |
| [related-nodes.md](related-nodes.md) | Venue, publisher, organisation (affiliation), topic |

## Node types and links

```
                    schema:author / schema:editor
   ┌────────────┐  ─────────────────────────────►  ┌──────────────┐  schema:affiliation  ┌────────────────┐
   │   PAPER    │                                  │    PERSON    │ ───────────────────► │  ORGANISATION  │
   │ 35,182     │                                  │ 50,898       │                      │  (ROR) 4,047   │
   └────────────┘                                  └──────────────┘                      └────────────────┘
     │   │   │
     │   │   └─ schema:about ──────► TOPIC (OpenAlex field/subfield, 261)
     │   └───── schema:publisher ──► PUBLISHER (schema:Organization, 3,342)
     └───────── schema:isPartOf ───► VENUE (journal / proceedings / book, 27,272)
```

## Node addresses (IRIs)

| Node | IRI pattern | Example |
|---|---|---|
| Paper from RIS | `…/id/publication/ris/<RIS id>` | `…/id/publication/ris/46420` |
| Paper from a BibTeX import | `…/id/publication/ris/bib/<bibtex key>` | `…/ris/bib/Mehnen_Trautmann_2006` (often a duplicate) |
| Person with an ORCID (UPB member) | `…/orcid/<ORCID>` | `…/orcid/0000-0002-9788-8282` |
| Person with a RIS person id | `…/id/person/uni/<RIS person id>` | `…/id/person/uni/38163` |
| Any other person | `…/id/person/hash/<hash>` | `…/id/person/hash/03ed8d8a7446` |
| Venue | `…/id/venue/<hash>` | `…/id/venue/05a6acd1d987` |
| Publisher | `…/id/org/<hash>` | `…/id/org/2c3eb6218717` |
| Organisation (affiliation) | `…/ror/<ROR id>` | `…/ror/01k97gp34` (TU Dortmund) |
| Topic | `https://openalex.org/…` | `https://openalex.org/subfields/1702` |

`…` = `http://upbkg.data.dice-research.org`

## Design points that cause errors

1. **Affiliations belong to the person, not the paper.** The KG cannot say where an author
   was when a paper appeared, so old papers show the author's current institution.
2. **Author order is not stored.** `schema:author` is a set of links.
3. **Many values are stored more than once** (title variants, DOIs in two letter cases,
   duplicate editor nodes, `bib/` copies of papers).
4. **Identifiers are strings with a prefix** (`"DOI:…"`, `"ISSN:…"`, `"ISBN:…"`), and some
   ISSNs are cut from ISBNs.

Queries that find these problems: [../kg-error-queries.sparql](../kg-error-queries.sparql) and
[../kg-queries.txt](../kg-queries.txt).
