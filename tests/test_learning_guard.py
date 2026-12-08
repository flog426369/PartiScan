"""Learning safeguards: a profile that makes reading worse is disabled; a disabled profile
has no effect (neither thresholds nor examples)."""
import os

from partiscan import learning as L


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTISCAN_LEARNING_DIR", str(tmp_path))
    L._cache.clear()
    pdf, xml = tmp_path / "a.pdf", tmp_path / "a.xml"
    pdf.write_text("x")
    xml.write_text("x")
    pd = L.get_profile("score|modern|good")
    pd.params = {"stem_open": 2.2}
    pd.references = [{"pdf": str(pdf), "xml": str(xml), "name": "a.pdf"}]
    L.save_profile(pd)
    return pd


class _Doc:
    def __init__(self, pdf, xml):
        self.ref = None

    def read(self, cancelled=None):
        return (L.active_profile(), None)


def test_revalidate_disables_harmful_profile(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(L, "ReferenceDoc", _Doc)
    # with the profile: 0.49; without: 0.60
    monkeypatch.setattr(L, "evaluate", lambda ref, s: {"events": 0.49 if s else 0.60})
    assert L.profiles_to_check() == ["score|modern|good"]
    rep = L.revalidate_profiles()
    assert rep[0]["status"] == "disabled"
    L._cache.clear()
    pd = L.get_profile("score|modern|good", create=False)
    assert pd.disabled and pd.engine
    assert L.resolved_params("score|modern|good") == {}
    assert L.related_profiles("score|modern|good") == []
    assert L.profiles_to_check() == []
    L.set_profile_enabled("score|modern|good", True)
    assert L.resolved_params("score|modern|good") == {"stem_open": 2.2}


def test_revalidate_keeps_useful_profile(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(L, "ReferenceDoc", _Doc)
    monkeypatch.setattr(L, "evaluate", lambda ref, s: {"events": 0.70 if s else 0.60})
    rep = L.revalidate_profiles()
    assert rep[0]["status"] == "kept"
    assert not L.get_profile("score|modern|good", create=False).disabled


def test_revalidate_without_reference_files(tmp_path, monkeypatch):
    pd = _setup(tmp_path, monkeypatch)
    os.remove(pd.references[0]["pdf"])
    rep = L.revalidate_profiles()
    assert rep[0]["status"] == "unverifiable"
