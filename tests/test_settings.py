import pytest

from minute import settings


@pytest.fixture
def tmp_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE", tmp_path / "settings.json")
    monkeypatch.setattr(settings, "_startup_enabled", lambda: False)


def test_pill_pos_default_none(tmp_settings):
    assert settings.load()["pill_pos"] is None


def test_pill_pos_round_trip(tmp_settings):
    settings.save({"pill_pos": [640, 12]})
    assert settings.load()["pill_pos"] == [640, 12]


@pytest.mark.parametrize("saved, now", [("it-IT", "it"), ("pt-BR", "pt"), ("sv-SE", "auto"), ("auto", "auto"),
                                        ("el", "el")])
def test_language_saved_for_the_old_model(tmp_settings, saved, now):
    settings.save({"language": saved})
    assert settings.load()["language"] == now


def test_default_language_falls_back_to_english(monkeypatch):
    monkeypatch.setattr(settings, "_windows_language", lambda: "it-IT")
    assert settings.default_language() == "it"
    monkeypatch.setattr(settings, "_windows_language", lambda: "sv-SE")
    assert settings.default_language() == "en"
