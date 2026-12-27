import json
import time
import urllib.error

import pytest

from desktop.kimiquant_desktop.auth import AuthClient, AuthError


class Response:
    def __init__(self, data):
        self.data = data
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.data).encode("utf-8")


def test_sms_uses_official_auth_proxy(monkeypatch, tmp_path):
    client = AuthClient("https://www.kimiquant.cn/_sig", cache_path=tmp_path / "auth.dat")
    requests = []

    def respond(request, **kwargs):
        requests.append(request)
        return Response({"ok": True})

    monkeypatch.setattr(client.opener, "open", respond)
    client.send_code("13800000000")
    assert requests[0].full_url == "https://www.kimiquant.cn/_sig/v1/auth/sms/send"
    assert requests[0].get_method() == "POST"
    assert json.loads(requests[0].data) == {"phone": "13800000000"}


def test_paid_user_is_authorized(monkeypatch, tmp_path):
    client = AuthClient("https://example.test", cache_path=tmp_path / "auth.dat")
    monkeypatch.setattr(client.opener, "open", lambda *_args, **_kwargs: Response({
        "ok": True,
        "user": {"phone": "138****0000", "plan": "paid", "paid_until": int(time.time()) + 3600},
    }))
    status = client.refresh()
    assert status.authenticated
    assert status.authorized


def test_expired_user_is_not_authorized(monkeypatch, tmp_path):
    client = AuthClient("https://example.test", cache_path=tmp_path / "auth.dat")
    monkeypatch.setattr(client.opener, "open", lambda *_args, **_kwargs: Response({
        "ok": True,
        "user": {"phone": "138****0000", "plan": "paid", "paid_until": int(time.time()) - 1},
    }))
    assert not client.refresh().authorized


def test_recent_paid_cache_allows_offline_start(monkeypatch, tmp_path):
    path = tmp_path / "auth.dat"
    client = AuthClient("https://example.test", cache_path=path, offline_grace_days=7)
    client.cache = {
        "verified_at": int(time.time()),
        "user": {"phone": "138****0000", "plan": "paid", "paid_until": int(time.time()) + 3600},
    }
    client._save_cache()

    def unavailable(*_args, **_kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(client.opener, "open", unavailable)
    status = client.refresh()
    assert status.authorized
    assert status.offline


def test_old_cache_does_not_bypass_server(monkeypatch, tmp_path):
    client = AuthClient("https://example.test", cache_path=tmp_path / "auth.dat", offline_grace_days=1)
    client.cache = {
        "verified_at": int(time.time()) - 2 * 86400,
        "user": {"phone": "138****0000", "plan": "paid", "paid_until": int(time.time()) + 3600},
    }
    monkeypatch.setattr(client.opener, "open", lambda *_args, **_kwargs: (_ for _ in ()).throw(urllib.error.URLError("offline")))
    with pytest.raises(AuthError):
        client.refresh()
