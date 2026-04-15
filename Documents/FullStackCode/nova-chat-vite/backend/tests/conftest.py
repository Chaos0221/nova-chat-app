import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

# Fake JWT payload so get_user_id_from_token always returns a stable user_id
FAKE_USER_ID = "user-123"
FAKE_TOKEN = "fake.jwt.token"

# Patch jwt.decode before importing the app so the module-level supabase client
# doesn't fail on missing env vars.
import os
os.environ.setdefault("SUPABASE_URL", "https://fake.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "fake-anon-key")
os.environ.setdefault("GLM_API_KEY", "fake-glm-key")


@pytest.fixture()
def mock_jwt(monkeypatch):
    """Make jwt.decode return a payload with our fake user id."""
    import jwt as pyjwt

    monkeypatch.setattr(
        pyjwt,
        "decode",
        lambda token, **kwargs: {"sub": FAKE_USER_ID},
    )


@pytest.fixture()
def mock_supabase():
    """Return a MagicMock that replaces the supabase client in main and conversations."""
    mock = MagicMock()
    with patch("main.supabase", mock), patch("api.conversations.supabase", mock):
        yield mock


@pytest.fixture()
def client(mock_jwt, mock_supabase):
    from main import app
    return TestClient(app)


AUTH_HEADERS = {"Authorization": f"Bearer {FAKE_TOKEN}"}
