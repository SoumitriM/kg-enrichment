# Person node (authors and editors)

- **Type:** `schema:Person`
- **Count:** 50,898 person nodes (2026-10-27); 28,524 of them are authors of at least one paper
- **Linked from papers by:** `schema:author` (128,314 links) and `schema:editor` (38,030 links)

The same node type is used for authors and editors. Whether someone is an author or an
editor depends only on which property links the paper to them.

## Node addresses

| IRI pattern | Who | Count | Share |
|---|---|---|---|
| `…/orcid/<ORCID>` | UPB members with an ORCID in RIS | 399 | 0.8% |
| `…/id/person/uni/<RIS person id>` | UPB members without an ORCID | 1,355 | 2.7% |
| `…/id/person/hash/<hash>` | Everyone else (external co-authors, editors) | 49,144 | 96.6% |

`…` = `http://upbkg.data.dice-research.org`

## Mandatory or optional?

The KG defines no rules of its own: it has no SHACL shapes or ontology constraints. The
levels below combine what the KG always fills with the author rules in
[config/field_spec.yaml](../../config/field_spec.yaml) (`author_fields`), which `ris-gaps`
checks **for every author of every paper**, whatever the publication type.

| Level | Meaning |
|---|---|
| **Mandatory** | Always present, and must be usable (e.g. a full name, not initials only) |
| **Required** | Checked for every author; a missing value is reported as a gap |
| **Optional** | Useful when present, never reported as missing |
| **Should not exist** | Present on some nodes, but only as the result of an error |

## Properties

Coverage = share of the 50,898 person nodes.

| Property | Level | Value type | Coverage | Source | Notes |
|---|---|---|---|---|---|
| `rdf:type` | **Mandatory** | `schema:Person` | 100% | KG | |
| `schema:name` | **Mandatory**, as a full name | text, `"Last, First"` | 100% | RIS | Always present, but the rule needs first **and** last name, and a first name that is more than initials. "Weihs, C" fails it. Several variants on one node are common (1,966 nodes), e.g. "Mehnen, Jorn" · "Mehnen, J." · "Mehnen, Jörn". No separate given / family name. |
| ORCID (`https://orcid.org/…` in `schema:sameAs`) | **Required** | IRI | 23.1% | RIS, OpenAlex | The most common author gap. Must belong to this person; one node with two ORCIDs is an error. |
| `schema:affiliation` | **Required**, as affiliation *at time of publication* | → Organisation (ROR) | 38.1% | OpenAlex | The KG **cannot meet this rule**: it stores one affiliation list per person, usually the current institution, not one per paper. So even a present value may be wrong for older papers. See [related-nodes.md](related-nodes.md). |
| OpenAlex author id (in `schema:sameAs`) | **Optional** | IRI | 40.3% | OpenAlex | Added by the KG. One person can have several. |
| Self-link (in `schema:sameAs`) | **Optional** | IRI | 0.8% | KG | Only on `…/orcid/` nodes, pointing to the node itself. |
| `upbv:uniId` | **Optional** (only UPB members) | text | 3.4% | RIS | RIS person id. Its presence means "UPB member now", not "at UPB when the paper appeared". |
| `upbv:personMeta/token_1`, `token_2` | **Should not exist** | text | 31 / 24 nodes | name parser | Leftovers from badly parsed names, e.g. "(Hg.)" editor markers or organisations read as people ("the Advancement of Artificial Intelligence"). |

The same rules apply to editors in principle, but `ris-gaps` checks them only for authors.

In the first 100 RIS records for Heike Trautmann, 440 author entries were checked: all 440
lack an affiliation and 319 lack an ORCID.

Not stored: affiliation at the time of each paper, position in the author list, given /
family name as separate fields, email, roles.

## Example: Heike Trautmann

Node `http://upbkg.data.dice-research.org/orcid/0000-0002-9788-8282`

| Property | Value | Comment |
|---|---|---|
| `rdf:type` | `schema:Person` | |
| `schema:name` | "Trautmann, Heike" | one variant |
| `upbv:uniId` | 100740 | her RIS person id |
| `schema:sameAs` | `https://orcid.org/0000-0002-9788-8282` | |
| | `https://openalex.org/A5084825454` | two OpenAlex author ids for one person |
| | `https://openalex.org/A5014953281` | |
| | `http://upbkg.data.dice-research.org/orcid/0000-0002-9788-8282` | link to itself |
| `schema:affiliation` | → `…/ror/058kzsd48` Paderborn University | correct today (ORCID: since 2023-10-01) |
| | → `…/ror/00pd74e08` University of Münster | |
| **Incoming** `schema:author` | 147 papers, 2006–2025 | all inherit the two affiliations above |
| **Incoming** `schema:editor` | 7 papers, 2019–2024 | |

**Consequence:** her 2006–2009 papers, written at TU Dortmund, appear in the KG as
Paderborn / Münster papers. The audit confirmed this on all 7 of her 10 oldest papers where
the printed affiliation could be found.

## Examples of person-node problems

| Problem | Example | How common |
|---|---|---|
| Wrong institution (OpenAlex name mix-up) | Naujoks, B → "Kreiskrankenhaus Gummersbach" (a hospital); Tiwari, Ashutosh → "Oldham Council" | 506 person–organisation rows match hospital/council/company names (some are real) |
| Two people merged into one node | "Wagner, Tobias": 2 ORCIDs, affiliations Mainz and TU Wien | 207 nodes with 2+ ORCIDs |
| One person split into two nodes on the same paper | "Köhler, D." + "Köhler, Daniel"; "Heins, J" + "Heins, Jonathan" | authors split on 492 papers |
| Editors stored twice | "Beume, Nicola" ×2 on paper 46420 | 5,498 papers |
| Initials only | "Weihs, C" (Claus Weihs) | common for external co-authors |
| Broken name parsing | name "Pater", token "Hg.)", "Monika (UNI-ID:NA" | 31 nodes |

## Queries

Everything stored on one person:

```sparql
PREFIX schema: <https://schema.org/>
SELECT ?property ?value ?valueLabel WHERE {
  <http://upbkg.data.dice-research.org/orcid/0000-0002-9788-8282> ?property ?value .
  OPTIONAL { ?value schema:name ?valueLabel }
} ORDER BY ?property
```

Find a person's node by name:

```sparql
PREFIX schema: <https://schema.org/>
SELECT ?person ?name (COUNT(?paper) AS ?papers) WHERE {
  ?person a schema:Person ; schema:name ?name .
  FILTER(CONTAINS(LCASE(STR(?name)), "trautmann"))
  OPTIONAL { ?paper schema:author ?person }
} GROUP BY ?person ?name ORDER BY DESC(?papers)
```

More (paper counts, duplicates on a person's papers): [../kg-queries.txt](../kg-queries.txt).
