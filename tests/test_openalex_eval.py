import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from openalex_eval import oa_author  # noqa: E402

# OpenAlex in printed order; RIS 46300 lists Becker 5th and Trautmann 6th.
OA = [{"Author names": n} for n in ["Marco Niemann", "Dennis M. Riehle", "Heike Trautmann", "Jörg Becker"]]


def test_pairs_by_surname_not_ris_position():
    assert oa_author(OA, 3, "Becker, Jörg")["Author names"] == "Jörg Becker"
    assert oa_author(OA, 4, "Trautmann, Heike")["Author names"] == "Heike Trautmann"


def test_same_position_still_matches():
    assert oa_author(OA, 1, "Niemann, Marco")["Author names"] == "Marco Niemann"


def test_shared_surname_uses_given_name_then_position():
    # RIS 63633 has Tanja and Alexander Tornede
    two = [{"Author names": n} for n in ["Tanja Tornede", "Eyke Hüllermeier", "Alexander Tornede"]]
    assert oa_author(two, 3, "Tornede, Alexander")["Author names"] == "Alexander Tornede"
    assert oa_author(two, 1, "Tornede, Tanja")["Author names"] == "Tanja Tornede"
    assert oa_author(two, 3, "Tornede")["Author names"] == "Alexander Tornede"  # no given name: nearest position


def test_falls_back_to_position_when_no_surname_matches():
    # RIS 46327 swaps first and last name ("Lena, Clever"): no surname hit, so the position decides
    assert oa_author(OA, 1, "Lena, Clever")["Author names"] == "Marco Niemann"
    assert oa_author(OA, 9, "Lena, Clever") == {}
    assert oa_author(OA, 2, "")["Author names"] == "Dennis M. Riehle"
