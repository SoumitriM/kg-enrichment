"""Read paper metadata from the UPB knowledge graph (SPARQL; needs the UPB network or VPN)."""

from __future__ import annotations

import re
from collections import defaultdict

import httpx

ENDPOINT = "http://upbkg.data.dice-research.org/sparql"
S = "https://schema.org/"
UPBV = "http://upbkg.data.dice-research.org/vocab/"
DCT = "http://purl.org/dc/terms/"
PREFIXES = f"PREFIX schema: <{S}> PREFIX upbv: <{UPBV}> "

SINGLE = {  # predicate -> field name, for literal properties of the paper
    S + "name": "title", S + "datePublished": "year", S + "volumeNumber": "volume",
    S + "issueNumber": "issue", S + "pageStart": "page_start", S + "pageEnd": "page_end",
    S + "numberOfPages": "number_of_pages", S + "abstract": "abstract", S + "inLanguage": "language",
    S + "url": "url", DCT + "accessRights": "access_rights", UPBV + "publicationType": "publication_type",
    UPBV + "documentType": "document_type", S + "isbn": "isbn", S + "keywords": "keywords",
    S + "sameAs": "same_as", S + "codeRepository": "code_repository",
}


class KG:
    def __init__(self, endpoint: str = ENDPOINT, timeout: float = 120.0):
        self.endpoint = endpoint
        self._http = httpx.Client(timeout=timeout, headers={"Accept": "application/sparql-results+json"})

    def close(self):
        self._http.close()

    def select(self, query: str) -> list[dict]:
        resp = self._http.get(self.endpoint, params={"query": PREFIXES + query})
        resp.raise_for_status()
        return [{k: v["value"] for k, v in b.items()} for b in resp.json()["results"]["bindings"]]

    def _props(self, iris: list[str]) -> dict[str, dict[str, list[str]]]:
        if not iris:
            return {}
        values = " ".join(f"<{i}>" for i in iris)
        out: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for r in self.select(f"SELECT ?s ?p ?o WHERE {{ VALUES ?s {{ {values} }} ?s ?p ?o }}"):
            if r["o"] not in out[r["s"]][r["p"]]:
                out[r["s"]][r["p"]].append(r["o"])
        return out

    def oldest_works(self, person_iri: str, n: int) -> list[dict]:
        rows = self.select(
            f"SELECT ?w (MIN(STR(?d)) AS ?year) (SAMPLE(STR(?t)) AS ?title) WHERE {{ ?w schema:author <{person_iri}> ; "
            f"schema:datePublished ?d . OPTIONAL {{ ?w schema:name ?t }} }} GROUP BY ?w ORDER BY ?year ?w LIMIT {n * 3}")
        return rows

    def paper(self, iri: str) -> dict:
        props = self._props([iri])[iri]
        rec: dict = {"iri": iri, "rdf_types": props.get("http://www.w3.org/1999/02/22-rdf-syntax-ns#type", [])}
        for pred, name in SINGLE.items():
            rec[name] = props.get(pred, [])

        ids = defaultdict(list)
        for ident in props.get(S + "identifier", []):
            scheme, _, value = ident.partition(":") if re.match(r"^[A-Za-z]+:", ident) else ("ris", "", ident)
            ids[scheme.lower()].append(value)
        rec["identifiers"] = dict(ids)
        rec["about"] = props.get(S + "about", [])  # OpenAlex topics, not audited

        linked = {k: props.get(S + k, []) for k in ("author", "editor", "isPartOf", "publisher")}
        nodes = self._props([i for v in linked.values() for i in v])
        affiliation_iris = sorted({a for n in nodes.values() for a in n.get(S + "affiliation", [])})
        orgs = self._props(affiliation_iris)

        def person(i: str) -> dict:
            p = nodes.get(i, {})
            same = p.get(S + "sameAs", [])
            return {
                "iri": i,
                "names": p.get(S + "name", []),
                "orcids": sorted({re.sub(r"^.*orcid(\.org)?/", "", s) for s in same if "orcid" in s and re.search(r"\d{4}-\d{4}", s)}),
                "openalex": [s for s in same if "openalex.org" in s],
                "affiliations": [{"iri": a, "names": orgs.get(a, {}).get(S + "name", []),
                                  "ror": next((s for s in orgs.get(a, {}).get(S + "sameAs", []) if "ror.org" in s), None)}
                                 for a in p.get(S + "affiliation", [])],
            }

        rec["authors"] = [person(i) for i in linked["author"]]
        rec["editors"] = [person(i) for i in linked["editor"]]
        rec["venue"] = [{"iri": i, "names": nodes.get(i, {}).get(S + "name", []),
                         "issn": nodes.get(i, {}).get(S + "issn", []),
                         "other": {p.rsplit("/", 1)[-1]: v for p, v in nodes.get(i, {}).items()
                                   if p not in (S + "name", S + "issn", "http://www.w3.org/1999/02/22-rdf-syntax-ns#type")}}
                        for i in linked["isPartOf"]]
        rec["publisher"] = [{"iri": i, "names": nodes.get(i, {}).get(S + "name", []),
                             "locations": nodes.get(i, {}).get(S + "location", [])} for i in linked["publisher"]]
        return rec
