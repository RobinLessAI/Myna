import sys

import pytest


@pytest.fixture(autouse=True)
def kein_echtes_mac_mikrofon(monkeypatch):
    """Auf einem echten Mac: Die Tests fragen weder die Freigabe an, noch hängen sie von ihr ab."""
    if sys.platform == "darwin":
        from myna import recorder
        monkeypatch.setattr(recorder, "mac_mic_permission", lambda: "erlaubt")
        monkeypatch.setattr(recorder, "_send_access_request", lambda on_answer: None)
