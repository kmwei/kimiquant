from __future__ import annotations

import base64
import ctypes
import json
import os
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from dataclasses import asdict, dataclass
from http.cookiejar import Cookie, CookieJar
from pathlib import Path

from .paths import app_data_dir


@dataclass
class LicenseStatus:
    authenticated: bool
    authorized: bool
    phone: str = ""
    plan: str = ""
    paid_until: int = 0
    offline: bool = False
    message: str = ""

    def to_dict(self):
        return asdict(self)


class AuthError(RuntimeError):
    pass


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes):
    buffer = ctypes.create_string_buffer(data)
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def protect(data: bytes) -> bytes:
    if os.name != "nt":
        return base64.b64encode(data)
    incoming, keep = _blob(data)
    outgoing = _DataBlob()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(incoming), "KimiQuant", None, None, None, 0, ctypes.byref(outgoing)
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)


def unprotect(data: bytes) -> bytes:
    if os.name != "nt":
        return base64.b64decode(data)
    incoming, keep = _blob(data)
    outgoing = _DataBlob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(incoming), None, None, None, None, 0, ctypes.byref(outgoing)
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)


class AuthClient:
    def __init__(self, base_url: str, cache_path: Path | None = None, timeout: float = 12, offline_grace_days: int = 7):
        self.base_url = base_url.rstrip("/")
        self.cache_path = cache_path or (app_data_dir() / "auth.dat")
        self.timeout = timeout
        self.offline_grace_days = max(0, int(offline_grace_days))
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.cache = self._load_cache()
        if self.cache.get("session"):
            self._set_session_cookie(self.cache["session"])

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        url = self.base_url + path
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=body, method=method)
        request.add_header("Accept", "application/json")
        request.add_header("User-Agent", "KimiQuant-Desktop/0.1")
        if body is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                data = json.loads(exc.read().decode("utf-8"))
                message = data.get("error") or data.get("detail") or str(exc)
            except Exception:
                message = str(exc)
            raise AuthError(message) from exc
        except (OSError, ValueError) as exc:
            raise AuthError("授权服务器暂时无法访问：%s" % exc) from exc
        if not data.get("ok", False):
            raise AuthError(data.get("error") or "授权请求失败")
        return data

    def _set_session_cookie(self, token: str) -> None:
        self.jar.set_cookie(
            Cookie(0, "kq_sig", token, None, False, ".kimiquant.cn", True, True, "/", True, False, None, True, None, None, {}, False)
        )

    def _session_cookie(self) -> str:
        for cookie in self.jar:
            if cookie.name == "kq_sig":
                return cookie.value
        return ""

    def _load_cache(self) -> dict:
        try:
            raw = unprotect(self.cache_path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_bytes(protect(json.dumps(self.cache, ensure_ascii=False).encode("utf-8")))

    def send_code(self, phone: str) -> dict:
        return self._request("POST", "/v1/auth/sms/send", {"phone": phone})

    def verify_code(self, phone: str, code: str) -> LicenseStatus:
        self._request("POST", "/v1/auth/sms/verify", {"phone": phone, "code": code})
        token = self._session_cookie()
        if not token:
            raise AuthError("登录成功但没有收到安全会话")
        self.cache["session"] = token
        self._save_cache()
        return self.refresh()

    def login_password(self, phone: str, password: str) -> LicenseStatus:
        self._request("POST", "/v1/auth/password/login", {"phone": phone, "password": password})
        token = self._session_cookie()
        if not token:
            raise AuthError("登录成功但没有收到安全会话")
        self.cache["session"] = token
        self._save_cache()
        return self.refresh()

    @staticmethod
    def _status_from_user(user: dict, offline: bool = False, message: str = "") -> LicenseStatus:
        now = int(time.time())
        paid_until = int(user.get("paid_until") or 0)
        plan = str(user.get("plan") or "")
        authorized = plan == "paid" and paid_until > now
        return LicenseStatus(True, authorized, str(user.get("phone") or ""), plan, paid_until, offline, message)

    def refresh(self) -> LicenseStatus:
        try:
            data = self._request("GET", "/v1/me")
            user = data.get("user")
            if not user:
                return LicenseStatus(False, False, message="请使用手机号登录")
            status = self._status_from_user(user)
            self.cache.update({"user": user, "verified_at": int(time.time()), "session": self._session_cookie()})
            self._save_cache()
            return status
        except AuthError as exc:
            cached = self.cache.get("user") if isinstance(self.cache.get("user"), dict) else None
            verified_at = int(self.cache.get("verified_at") or 0)
            if cached and int(time.time()) <= verified_at + self.offline_grace_days * 86400:
                status = self._status_from_user(cached, offline=True, message="离线授权：%s" % exc)
                if status.authorized:
                    return status
            raise

    def logout(self) -> None:
        try:
            self._request("POST", "/v1/auth/logout", {})
        except AuthError:
            pass
        self.jar.clear()
        self.cache = {}
        try:
            self.cache_path.unlink()
        except OSError:
            pass
