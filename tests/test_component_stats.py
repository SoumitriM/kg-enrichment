import importlib.util
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
spec = importlib.util.spec_from_file_location("component_stats", ROOT / "scripts" / "component_stats.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


def test_printed_reference_rules():
    assert cs.printed("name", "Seiler, Moritz Vinzent", ["Heike Trautmann", "Moritz Vinzent Seiler"])
    assert cs.printed("name", "Naujoks, Boris", ["B. Naujoks"])  # an initial is the same person (D59)
    assert cs.printed("volume", "LNCS, volume 12195", "12195")
    assert not cs.printed(cs.VENUE, "Evolutionary Computation", "IEEE Transactions on Evolutionary Computation")
    assert cs.printed(cs.VENUE, "2009 IEEE Congress on Evolutionary Computation", "2009 IEEE Congress on Evolutionary Computation (CEC 2009)")
    assert cs.printed(cs.AFFILIATION, ["TU Dresden, Germany; ScaDS.AI Dresden/Leipzig, Germany"],
                      ["TU Dresden, Germany", "ScaDS.AI Dresden/Leipzig, Germany"])
    assert not cs.printed("title", "A title", None)


def test_scores():
    s = cs.scores(Counter(tp=8, fp=2, fn=2, tn=8))
    assert (s["n"], s["precision"][:5], s["recall"][:5], s["accuracy"][:5], s["f1"]) == (20, "80.0%", "80.0%", "80.0%", "0.800")
    assert cs.scores(Counter())["precision"] == "n/a"


def test_scores_over_all_cells():
    # 10 cells: 6 right, 1 wrong (also a miss), 2 unverified values, 1 correctly empty
    s = cs.scores(Counter(cells=10, tp=6, fp=1, fn=1, unverified=2, tn=1))
    assert (s["n"], s["precision"][:5], s["recall"][:5], s["accuracy"][:5]) == (10, "66.7%", "85.7%", "70.0%")


def test_blind_value_matches_author_by_name_not_position():
    """RIS can list authors in another order than the paper (54450: Cimiano 5th in RIS, 7th on the paper)."""
    from component_stats import AFFILIATION, blind_value
    read = {"authors": [{"name": "Elena Esposito", "affiliations": ["Bielefeld"]},
                        {"name": "Axel-Cyrille Ngonga Ngomo", "affiliations": ["Paderborn"]},
                        {"name": "Philipp Cimiano", "affiliations": ["Bielefeld"]}]}
    assert blind_value(read, AFFILIATION, 1, "Cimiano, Philipp") == ["Bielefeld"]
    assert blind_value(read, AFFILIATION, 2, "Esposito, Elena") == ["Bielefeld"]
    assert blind_value(read, AFFILIATION, 3, "Ngonga Ngomo, Axel-Cyrille") == ["Paderborn"]
    assert blind_value(read, AFFILIATION, 2, None) == ["Paderborn"]  # no name: by position, as before


def test_printed_affiliation_ignores_order_punctuation_accents_postcode():
    """Same words in another order are the same printed affiliation (20355, 38293)."""
    A = cs.AFFILIATION
    assert cs.printed(A, "University of Paderborn,Heinz Nixdorf Insitute,Paderborn,Germany",
                      ["Heinz Nixdorf Insitute, University of Paderborn, Paderborn, Germany"])
    assert cs.printed(A, ["Information and Communication Networks, Siemens AG, Munchen, Germany"],
                      ["Siemens AG, Information and Communication Networks, München 81359 Germany"])
    assert not cs.printed(A, "Computer Science, Bielefeld University, Germany", ["Computer Science, Paderborn University, Germany"])
    # a web address or email in the printed line, and a one-letter typo, don't make it another affiliation (40719, 20355)
    assert cs.printed(A, "Signal and System Theory Group, Universität Paderborn, Germany",
                      ["Signal and System Theory Group, Universität Paderborn, Germany, http://sst.upb.de"])
    assert cs.printed(A, "University of Paderborn, Heinz Nixdorf Insitute, Paderborn, Germany",
                      ["Heinz Nixdorf Institute, University of Paderborn, Paderborn, Germany"])


def test_printed_affiliation_abbreviation_and_missing_department():
    """OpenAlex is right when it abbreviates differently (46415) or leaves out the department (63053)."""
    A = cs.AFFILIATION
    assert cs.printed(A, "Faculty of Statistics, Technical University Dortmund, Germany",
                      ["Faculty of Statistics, TU Dortmund University (Germany)"])
    assert cs.printed(A, "University of Münster, Münster, Germany",
                      ["Department of Information Systems, University of Münster, 48149 Münster, Germany"])
    # still wrong: a word the paper doesn't print, only a generic word, or another institution
    assert not cs.printed(A, "Paderborn University , 15 Purdue", ["Paderborn University"])
    assert not cs.printed(A, "University", ["Leiden University"])
    assert not cs.printed(A, "Leiden University", ["Purdue University"])


def test_printed_affiliation_country_typo_and_joined_text():
    """OpenAlex adds the country (55649), has a typo (RTWH), or joins two printed affiliations into one text (61918)."""
    A = cs.AFFILIATION
    assert cs.printed(A, "Leiden University, Leiden, Netherlands", ["RWTH Aachen University", "Leiden University"])
    assert cs.printed(A, "RTWH Aachen University, Aachen, Germany", ["RWTH Aachen University", "Leiden University"])
    assert cs.printed(A, "Paderborn University, Paderborn, Germany, University of Twente, Enschede, The Netherlands",
                      ["Paderborn University, Paderborn, Germany", "University of Twente, Enschede, The Netherlands"])
    # still wrong: an entry the paper doesn't print
    assert not cs.printed(A, ["Sorbonne Université, CNRS, LIP6, Paris, France", "RO - Recherche Opérationnelle (France)"],
                          ["Sorbonne Université, CNRS, LIP6, Paris, France"])
    assert not cs.printed(A, "Leiden University", ["Purdue University"])


def test_printed_affiliation_curly_apostrophe_and_tab_marker():
    A = cs.AFFILIATION
    assert cs.printed(A, "INRIA Lille - Nord Europe, Villeneuve d'Ascq, France",
                      ["INRIA Lille Nord-Europe, Dolphin Team, Villeneuve d’Ascq, France"])  # 46397
    assert cs.printed(A, "CINVESTAV#TAB#", ["Department of Computer Science, CINVESTAV, Mexico City, Mexico"])  # 46383
