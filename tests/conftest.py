"""Shared test fixtures."""
import pytest


@pytest.fixture(autouse=True)
def _no_real_external_api(monkeypatch, tmp_path_factory):
    """Never let a test reach the real Sightengine API (it would upload test clips and spend the user's quota).

    Hides the project's ``.env`` and any ``SIGHTENGINE_*`` environment variables.  Tests that exercise the
    client set their own fake credentials and a fake HTTP layer (see ``tests/test_external.py``).
    """
    from sentinel import external
    monkeypatch.setattr(external, "_ROOT", tmp_path_factory.mktemp("no_dotenv"))
    monkeypatch.setitem(external._VIDEO_UNAVAILABLE, "flag", False)
    import os
    for k in [k for k in os.environ if k.startswith(("SIGHTENGINE_", "FIREBASE_", "SENTINEL_SERVER_"))]:
        monkeypatch.delenv(k, raising=False)
    # The sign-in check (sentinel/cloud.py) is off unless a test turns it on.
    from sentinel import cloud
    monkeypatch.setattr(cloud, "_ROOT", tmp_path_factory.mktemp("no_dotenv_cloud"))
