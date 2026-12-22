from app.core.config import Settings


def test_settings_accept_the_former_names_and_prefer_the_new_ones(monkeypatch):
    monkeypatch.delenv('KREDENZ_COOKIE_SECURE', raising=False)
    monkeypatch.setenv('MISE_COOKIE_SECURE', 'false')
    assert Settings().cookie_secure is False
    monkeypatch.setenv('KREDENZ_COOKIE_SECURE', 'true')
    assert Settings().cookie_secure is True
