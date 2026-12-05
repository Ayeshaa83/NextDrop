import asyncio
from typing import Any

from app.models import SocialAccount
from app.sec.encryption import decrypt_token, encrypt_token
from app.services.platform_accounts import refresh_account_tokens


class _FakeDB:
    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1


class _RecordingAdapter:
    """Mimics a real adapter's refresh_token: decrypts the stored token
    and returns raw (unencrypted) tokens from the provider."""

    def __init__(self):
        self.sent_refresh_token = None

    async def refresh_token(self, account: SocialAccount) -> dict[str, Any]:
        self.sent_refresh_token = decrypt_token(account.refresh_token)
        return {"access_token": "new-access", "refresh_token": "new-refresh"}


def test_refresh_sends_raw_token_and_stores_encrypted():
    account = SocialAccount(
        provider="youtube",
        access_token=encrypt_token("old-access"),
        refresh_token=encrypt_token("old-refresh"),
    )
    adapter, db = _RecordingAdapter(), _FakeDB()

    asyncio.run(refresh_account_tokens(db, account, adapter))

    assert adapter.sent_refresh_token == "old-refresh"
    assert account.access_token != "new-access"
    assert account.refresh_token != "new-refresh"
    assert decrypt_token(account.access_token) == "new-access"
    assert decrypt_token(account.refresh_token) == "new-refresh"
    assert db.commits == 1


def test_youtube_adapter_decrypts_before_calling_google(monkeypatch):
    from app.platforms.youtube.adapter import YouTubePlatformAdapter
    import app.platforms.youtube.adapter as yt_module

    sent = {}

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"access_token": "fresh", "expires_in": 3600}

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, data=None, headers=None):
            sent.update(data)
            return _Resp()

    monkeypatch.setattr(yt_module.httpx, "AsyncClient", lambda *a, **k: _Client())
    account = SocialAccount(provider="youtube", refresh_token=encrypt_token("raw-refresh"))

    result = asyncio.run(YouTubePlatformAdapter().refresh_token(account))

    assert sent["refresh_token"] == "raw-refresh"
    # Google omitted a new refresh token, so the raw existing one is kept.
    assert result["refresh_token"] == "raw-refresh"
