import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("oc", Path(__file__).parent.parent / "scripts" / "orcid_check.py")
oc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oc)


def test_orcid_profile_name_fits_the_author():
    assert oc.fits("Preuß, Mike", "Mike", "Preuss")                 # ß = ss
    assert oc.fits("Whitley, Darrell", "L. Darrell", "Whitley")       # goes by a middle name
    assert oc.fits("Jing, N", "Jing", "Ning")                         # given / family swapped in the record
    assert oc.fits("Kessaci-Marmion, Marie-Éléonore", "Marie-Éléonore", "Kessaci")
    assert not oc.fits("Trautmann, Heike", "Heike", "Wehrheim")       # someone else
