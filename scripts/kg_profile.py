"""Profile which properties each KG node type uses (the numbers in docs/schema/).

Needs the UPB network or VPN. Run: python3 scripts/kg_profile.py  → prints counts, writes output/kg_profile.json
"""
import json
import urllib.parse
import urllib.request

ENDPOINT = "http://upbkg.data.dice-research.org/sparql"
PREFIX = ("PREFIX schema: <https://schema.org/> "
          "PREFIX upbv: <http://upbkg.data.dice-research.org/vocab/> ")

Q = {
    "person_total": 'SELECT (COUNT(DISTINCT ?p) AS ?n) WHERE { ?p a schema:Person }',
    "person_props": 'SELECT ?prop (COUNT(DISTINCT ?p) AS ?persons) (COUNT(*) AS ?triples) WHERE { ?p a schema:Person ; ?prop ?o } GROUP BY ?prop ORDER BY DESC(?persons)',
    "person_iri_kinds": '''SELECT ?kind (COUNT(DISTINCT ?p) AS ?n) WHERE { ?p a schema:Person .
        BIND(IF(CONTAINS(STR(?p),"/orcid/"),"orcid",IF(CONTAINS(STR(?p),"/person/uni/"),"uni",IF(CONTAINS(STR(?p),"/person/hash/"),"hash","other"))) AS ?kind) } GROUP BY ?kind''',
    "person_incoming": 'SELECT ?prop (COUNT(*) AS ?links) WHERE { ?p a schema:Person . ?s ?prop ?p } GROUP BY ?prop ORDER BY DESC(?links)',
    "sameAs_kinds": '''SELECT ?kind (COUNT(DISTINCT ?p) AS ?persons) WHERE { ?p a schema:Person ; schema:sameAs ?s .
        BIND(IF(CONTAINS(STR(?s),"orcid.org"),"orcid.org",IF(CONTAINS(STR(?s),"openalex"),"openalex",IF(CONTAINS(STR(?s),"upbkg"),"upbkg self-link","other"))) AS ?kind) } GROUP BY ?kind''',
    "person_multi_names": 'SELECT (COUNT(*) AS ?n) WHERE { { SELECT ?p WHERE { ?p a schema:Person ; schema:name ?nm } GROUP BY ?p HAVING (COUNT(DISTINCT ?nm) > 1) } }',
    "authors_on_papers": 'SELECT (COUNT(DISTINCT ?p) AS ?n) WHERE { ?w upbv:publicationType ?t ; schema:author ?p }',
    "org_props": 'SELECT ?prop (COUNT(DISTINCT ?o) AS ?orgs) WHERE { ?x schema:affiliation ?o . ?o ?prop ?v } GROUP BY ?prop ORDER BY DESC(?orgs)',
    "venue_props": 'SELECT ?prop (COUNT(DISTINCT ?v) AS ?venues) WHERE { ?x schema:isPartOf ?v . ?v ?prop ?val } GROUP BY ?prop ORDER BY DESC(?venues)',
    "publisher_props": 'SELECT ?prop (COUNT(DISTINCT ?v) AS ?orgs) WHERE { ?x schema:publisher ?v . ?v ?prop ?val } GROUP BY ?prop ORDER BY DESC(?orgs)',
    "topic_props": 'SELECT ?prop (COUNT(DISTINCT ?v) AS ?topics) WHERE { ?x schema:about ?v . ?v ?prop ?val } GROUP BY ?prop ORDER BY DESC(?topics)',
    "paper_total": 'SELECT (COUNT(DISTINCT ?w) AS ?n) WHERE { ?w upbv:publicationType ?t }',
    "paper_props": 'SELECT ?prop (COUNT(DISTINCT ?w) AS ?papers) WHERE { ?w upbv:publicationType ?t ; ?prop ?o } GROUP BY ?prop ORDER BY DESC(?papers)',
}

out = {}
for name, q in Q.items():
    url = ENDPOINT + "?" + urllib.parse.urlencode({"query": PREFIX + q})
    req = urllib.request.Request(url, headers={"Accept": "application/sparql-results+json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            rows = [{k: v["value"] for k, v in b.items()} for b in json.load(r)["results"]["bindings"]]
    except Exception as e:
        print(f"== {name}: ERROR {e}")
        continue
    out[name] = rows
    print(f"== {name}")
    for row in rows:
        print("   ", " | ".join(f"{k}={v}" for k, v in row.items()))
from pathlib import Path
dest = Path(__file__).resolve().parents[1] / "output" / "kg_profile.json"
dest.parent.mkdir(exist_ok=True)
json.dump(out, open(dest, "w"), indent=1)
