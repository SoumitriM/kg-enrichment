from ris_gaps.fill.agreement import AGREED, AGREED_VOR, BY_VOR, REVIEW_DISAGREE
from ris_gaps.fill.apis import AFFILIATION, PAGE_FIRST, PAGE_LAST
from ris_gaps.fill.v2 import decide_strict, pdf_confirms

PAGE = """A Convergence Criterion for Multi-
objective Evolutionary Algorithms Based on Systematic Statistical Testing
Heike Trautmann1, Uwe Ligges1, Jörn Mehnen2, and Mike Preuss1
G. Rudolph et al. (Eds.): PPSN X, LNCS 5199, pp. 825–836, 2008.
© Springer-Verlag Berlin Heidelberg 2008  DOI 10.1007/978-3-540-87700-4_82"""


def test_pdf_confirms_finds_printed_values():
    title = "A Convergence Criterion for Multiobjective Evolutionary Algorithms Based on Systematic Statistical Testing"
    assert pdf_confirms("title", title, PAGE)  # hyphenated across lines
    assert pdf_confirms("doi", "10.1007/978-3-540-87700-4_82", PAGE)
    assert pdf_confirms("volume", "5199", PAGE)
    assert pdf_confirms(PAGE_FIRST, "825", PAGE, [("825", "836")]) and pdf_confirms(PAGE_LAST, "836", PAGE, [("825", "836")])
    assert pdf_confirms("authors", ["Trautmann", "Ligges", "Mehnen", "Preuss"], PAGE)
    assert pdf_confirms("name", "Mehnen, Jörn", PAGE)
    assert pdf_confirms("year", "2008", PAGE)


def test_pdf_confirms_rejects_what_is_not_printed():
    assert not pdf_confirms("volume", "5200", PAGE)
    assert not pdf_confirms(PAGE_FIRST, "836", PAGE, [("836", "840")])  # range not printed
    assert not pdf_confirms(PAGE_FIRST, "1", "see Sections 1–3", [("1", "25")])  # any "1–3" is not page 1–25
    assert not pdf_confirms("authors", ["Ligges", "Trautmann", "Mehnen", "Preuss"], PAGE)  # wrong order
    assert not pdf_confirms("year", "2009", PAGE)
    assert not pdf_confirms("title", "Anything", None)


def c(family, value):
    return {"family": family, "source": family, "value": value, "source_url": family, "evidence": ""}


def test_paper_beats_a_database_majority():
    d = decide_strict(AFFILIATION, [c("crossref", ["University of Strathclyde"]),
                                    c("openalex", ["University of Strathclyde"]),
                                    c("vor", ["Cranfield University"])])
    assert d["value"] == ["Cranfield University"]  # D36: the paper decides (was: review)


def test_paper_alone_and_paper_plus_database():
    assert decide_strict("volume", [c("vor", "5199")])["status"] == BY_VOR
    assert decide_strict("volume", [c("crossref", "5199"), c("vor", "5199")])["status"] == AGREED_VOR


def test_ris_value_confirmed_by_the_paper_alone_goes_to_review():
    from ris_gaps.fill.agreement import REVIEW_SINGLE
    from ris_gaps.fill.v2 import _status_from
    assert _status_from([c("vor", "Springer")], []) == REVIEW_SINGLE
    assert _status_from([c("vor", "Springer"), c("crossref", "Springer")], []) == AGREED_VOR


def test_author_matching_uses_exact_surnames_and_position():
    from ris_gaps.fill.apis import _api_author
    match = {"crossref": {"author": [{"family": "Ligges"}, {"family": "Wang", "given": "Hao"},
                                     {"family": "Wang", "given": "Yali"}]}, "openalex": None}
    assert _api_author(match, {"last_name": "Li"}, 1)[0] is None  # not Ligges
    assert _api_author(match, {"last_name": "Wang"}, 2)[0]["given"] == "Hao"
    assert _api_author(match, {"last_name": "Wang"}, 3)[0]["given"] == "Yali"


def test_agent_values_need_the_publisher_host_or_this_pdf_and_a_matching_quote():
    from ris_gaps.fill.v2 import check_agent_value
    hosts, pdf_ok = ["link.springer.com"], lambda url: url == "paper.pdf"
    good = {"value": "5199", "source_type": "publisher", "source_url": "https://link.springer.com/x", "evidence": "LNCS, volume 5199"}
    assert check_agent_value(good, "volume", hosts, pdf_ok)[0]["family"] == "vor"
    assert check_agent_value(good | {"source_url": "https://dblp.org/x"}, "volume", hosts, pdf_ok)[0] is None
    assert check_agent_value(good | {"evidence": "LNCS, volume 5200"}, "volume", hosts, pdf_ok)[0] is None
    assert check_agent_value(good | {"source_type": "paper_pdf", "source_url": "other.pdf"}, "volume", hosts, pdf_ok)[0] is None


def test_matcher_affiliations_by_ror_id():
    from ris_gaps.fill.v2 import Matcher, pair_key
    ids = {"Dept. of Statistics, University of Dortmund": "tu", "TU Dortmund University": "tu",
           "Cranfield University, UK": "cr", "University of Strathclyde": "st"}
    m = Matcher(api=None)
    m._ror = dict(ids)  # pretend ROR answered
    assert m(AFFILIATION, ["Dept. of Statistics, University of Dortmund"], ["TU Dortmund University"])
    assert not m(AFFILIATION, ["Cranfield University, UK"], ["University of Strathclyde"])
    m._ror["Dortmund University, UK"] = None  # ROR found nothing: the agent's verdict decides
    m.verdicts = {pair_key(["Dortmund University, UK"], ["TU Dortmund University"]): True}
    assert m(AFFILIATION, ["Dortmund University, UK"], ["TU Dortmund University"])


def test_year_is_the_print_year_from_the_citation_line():
    metrika = "Published online: 28 October 2005 © Springer-Verlag 2005  Metrika (2006) 63: 283–296"
    assert pdf_confirms("year", "2006", metrika)
    assert not pdf_confirms("year", "2005", metrika)  # online / copyright year
    assert pdf_confirms("year", "2009", "978-1-4244-2959-2/09/$25.00 (c) 2009 IEEE")


def test_ris_year_check_uses_the_print_date():
    from ris_gaps.fill.agreement import _check_values
    match = {"crossref": {"published-print": {"date-parts": [[2006, 4]]}, "published-online": {"date-parts": [[2005, 10, 28]]},
                          "issued": {"date-parts": [[2005, 10, 28]]}}, "openalex": {"publication_year": 2005}}
    assert _check_values("year", match) == {"crossref": 2006, "openalex": None}


def test_pdf_candidates_publisher_first_then_open_access_copies():
    from ris_gaps.fill.vpnpdf import OA_COPY, PUBLISHER, pdf_candidates

    class FakeApi:
        def get_json(self, url, params=None):
            if "openalex" in url:
                return {"best_oa_location": {"pdf_url": "https://arxiv.org/pdf/1.pdf"},
                        "locations": [{"pdf_url": "https://arxiv.org/pdf/1.pdf"}, {"pdf_url": None}]}
            return {"message": {"link": []}}

    assert pdf_candidates(FakeApi(), "10.1007/x") == [("https://link.springer.com/content/pdf/10.1007/x.pdf", PUBLISHER),
                                                      ("https://arxiv.org/pdf/1.pdf", OA_COPY)]


def test_abstract_same_at_0_8_and_open_access_from_openalex_alone():
    from ris_gaps.fill.agreement import agrees
    from ris_gaps.fill.v2 import BY_RULE
    text = "Multi-objective evolutionary algorithms such as NSGA-II are compared on noisy benchmark problems. " * 3
    assert agrees("abstract", text, text.replace("NSGA-II", "XSGA-II"))  # a typo: same abstract, RIS's stays
    assert not agrees("abstract", text, "A completely different abstract about hate speech moderation online. " * 3)
    assert decide_strict("open-access status", [c("openalex", "closed")])["status"] == BY_RULE
    assert decide_strict("volume", [c("openalex", "5")])["status"] != BY_RULE  # the rule is only for open access


def test_a_shortened_abstract_is_not_confirmed_by_the_full_one():
    full = " ".join(f"Sentence number {i} of the printed abstract explains one more detail of the method." for i in range(12))
    short = " ".join(full.split(". ")[:3] + full.split(". ")[-2:])  # opening and ending kept, middle cut
    assert pdf_confirms("abstract", full, "Abstract. " + full + " 1 Introduction")
    assert not pdf_confirms("abstract", short, "Abstract. " + full + " 1 Introduction")


def test_isbn_10_in_an_ieee_footer_confirms_the_isbn_13():
    from ris_gaps.fill.v2 import isbn10
    assert isbn10("9781424413409") == "1424413400"
    assert pdf_confirms("isbn", ["978-1-4244-1340-9"], "1-4244-1340-0/07/$25.00 ©2007 IEEE")


def test_initials_only_kg_name_is_incomplete():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from build_excel import kg_agrees
    assert not kg_agrees("name", "Weihs, Claus", ["Weihs, C"])  # D32: needs the full name
    assert kg_agrees("name", "Weihs, Claus", ["Weihs, Claus"])
    assert kg_agrees("name", "Weihs, C.", ["Weihs, C"])  # RIS has initials too: nothing better to offer


def test_doi_with_a_leading_slash_is_cleaned():
    from ris_gaps.fill.formats import normalize_doi
    assert normalize_doi("/10.1145/3712255.3734260") == "10.1145/3712255.3734260"
    assert normalize_doi("https://doi.org/10.1145/X") == "10.1145/x"


def test_ieee_journal_year_is_the_issue_year_not_the_copyright_year():
    page = "IEEE TRANSACTIONS ON EVOLUTIONARY COMPUTATION, VOL. 30, NO. 4, AUGUST 2026  ... © 2025 IEEE. Personal use is permitted"
    assert pdf_confirms("year", "2026", page)
    assert not pdf_confirms("year", "2025", page)


def test_evidence_ignores_punctuation_and_line_breaks():
    from ris_gaps.fill.formats import evidence_mentions
    assert evidence_mentions(["Paderborn University, Paderborn, Germany"], "Oliver Preuß Paderborn University\nPaderborn, Germany")


def test_the_paper_vetoes_a_disagreement():
    from ris_gaps.fill.v2 import PAPER_VETO, paper_veto
    assert decide_strict(AFFILIATION, [c("crossref", ["University of Strathclyde"]), c("openalex", ["University of Strathclyde"]),
                                       c("vor", ["Cranfield University"])])["status"] == PAPER_VETO
    ris_year = {"status": REVIEW_DISAGREE, "value": "2025", "families": ["openalex"], "support": [c("openalex", "2025")],
                "alternatives": [{"value": "2026", "families": ["crossref"], "sources": ["cr"]},
                                 {"value": "2026", "families": ["vor"], "sources": ["pdf"]}]}
    d = paper_veto(ris_year, "year")
    assert d["value"] == "2026" and d["ris_value"] == "2025" and d["status"] in (AGREED_VOR, PAPER_VETO)
    no_paper = {"status": REVIEW_DISAGREE, "value": "1", "families": [], "support": [],
                "alternatives": [{"value": "211", "families": ["crossref"], "sources": ["cr"]}]}
    assert paper_veto(no_paper, "first page (or article number)")["status"] == REVIEW_DISAGREE  # one source against: review
    two_against = no_paper | {"alternatives": [{"value": "211", "families": ["crossref"], "sources": ["cr"]},
                                               {"value": "211", "families": ["openalex"], "sources": ["oa"]}]}
    d = paper_veto(two_against, "first page (or article number)")  # D37: 2 agreeing sources correct RIS
    assert d["value"] == "211" and d["ris_value"] == "1" and d["status"] == AGREED


def test_no_paper_crossref_and_openalex_settle_an_affiliation():
    # D38 / N3: the paper decides only when there is one; without it two agreeing databases are enough
    d = decide_strict(AFFILIATION, [c("crossref", ["TU Dortmund"]), c("openalex", ["TU Dortmund"])])
    assert d["status"] == AGREED


class FakeApi:
    def __init__(self, bodies):
        self.bodies, self.urls = bodies, []

    def get_json(self, url, params=None):
        self.urls.append(url)
        return next((b for k, b in self.bodies.items() if k in url), None)


def test_semantic_scholar_only_when_nothing_else():
    from ris_gaps.fill.vpnpdf import pdf_candidates
    s2 = {"semanticscholar": {"openAccessPdf": {"url": "https://arxiv.org/pdf/1.pdf"}}}
    api = FakeApi(s2 | {"openalex": {"best_oa_location": {"pdf_url": "https://repo.example/p.pdf"}}})
    assert [u for u, _ in pdf_candidates(api, "10.1145/1.2")] == ["https://dl.acm.org/doi/pdf/10.1145/1.2", "https://repo.example/p.pdf"]
    assert not any("semanticscholar" in u for u in api.urls)  # OpenAlex had a copy: not asked
    assert ("https://arxiv.org/pdf/1.pdf", "open-access copy") in pdf_candidates(FakeApi(s2), "10.1145/1.2")


def test_free_copy_needs_a_database_and_never_vetoes():
    from ris_gaps.fill.agreement import REVIEW_SINGLE
    from ris_gaps.fill.v2 import COPY, PAPER_VETO, _status_from
    aff = ["TU Dortmund"]
    assert decide_strict(AFFILIATION, [c(COPY, aff)])["status"] == REVIEW_SINGLE  # alone: review
    assert decide_strict(AFFILIATION, [c(COPY, aff), c("crossref", aff)])["status"] == AGREED
    assert decide_strict("orcid", [c(COPY, "0000-0002-9788-8282"), c("orcid", "0000-0002-9788-8282")])["status"] == REVIEW_SINGLE
    d = decide_strict(AFFILIATION, [c(COPY, aff), c("crossref", ["Paderborn University"])])
    assert d["status"] == REVIEW_DISAGREE and d["status"] != PAPER_VETO  # no veto
    assert _status_from([c(COPY, aff)], []) == REVIEW_SINGLE and _status_from([c(COPY, aff), c("orcid", aff)], []) == REVIEW_SINGLE
