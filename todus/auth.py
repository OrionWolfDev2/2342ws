"""Autenticación toDus (auth.todus.cu) sobre protobuf + HTTP.

Flujo:
  1) users.reserve  → pide SMS al teléfono
  2) users.register → canjea el código SMS → passwd PERMANENTE
  3) token          → username + passwd → JWT de 24 h (renovable sin SMS)
"""
from __future__ import annotations

import base64
import json
import time
import uuid
from typing import Optional

import requests

from . import constants as C
from .pb import decode_message, encode_string, try_utf8

__all__ = ["AuthClient", "Credentials", "ToDusAuthError"]


class ToDusAuthError(Exception):
    """Error de autenticación (respuesta no-200 o protobuf inválido)."""

    def __init__(self, status: int, body: bytes, paso: str):
        self.status, self.body, self.paso = status, body, paso
        detalle = try_utf8(body)
        if isinstance(detalle, bytes):
            detalle = detalle.decode("utf-8", "replace")
        super().__init__(f"[{paso}] HTTP {status}: {detalle[:200]}")


def _decode_jwt_exp(token: str) -> float:
    """Extrae el 'exp' del JWT sin verificar firma."""
    try:
        part = token.split(".")[1]
        part += "=" * ((4 - len(part) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(part))
        return float(payload.get("exp", 0))
    except Exception:
        return 0.0


class Credentials:
    """Credenciales persistentes de una cuenta (guárdalas cifradas)."""

    def __init__(self, phone: str, username: str, passwd: str,
                 token: str = "", to_dus_id: str = "", alias: str = "",
                 client_token: Optional[str] = None):
        self.phone = phone                    # 8 dígitos sin el 53
        self.username = username or f"53{phone}"   # 53 + 8 dígitos
        self.passwd = passwd                  # permanente (del register)
        self.token = token                    # JWT 24 h
        self.to_dus_id = to_dus_id
        self.alias = alias
        self.client_token = client_token or str(uuid.uuid4())

    # ── serialización ─────────────────────────────────────────────
    def to_dict(self) -> dict:
        return {"phone": self.phone, "username": self.username,
                "passwd": self.passwd, "token": self.token,
                "toDusId": self.to_dus_id, "alias": self.alias,
                "clientToken": self.client_token}

    @classmethod
    def from_dict(cls, d: dict) -> "Credentials":
        return cls(d.get("phone", ""), d.get("username", ""),
                   d.get("passwd", ""), d.get("token", ""),
                   d.get("toDusId", ""), d.get("alias", ""),
                   d.get("clientToken"))

    @classmethod
    def load(cls, path: str) -> "Credentials":
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

    # ── utilidades ────────────────────────────────────────────────
    @property
    def token_exp(self) -> float:
        return _decode_jwt_exp(self.token)

    @property
    def token_valid(self) -> bool:
        return bool(self.token) and self.token_exp > time.time() + 300

    @property
    def jid(self) -> str:
        return f"{self.username}@{C.DOMAIN}"

    def __repr__(self) -> str:
        return (f"Credentials({self.username}, alias={self.alias!r}, "
                f"token_valid={self.token_valid})")


class AuthClient:
    """Cliente HTTP de autenticación."""

    def __init__(self, base_url: str = C.AUTH_BASE, timeout: int = 45,
                 session: Optional[requests.Session] = None):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.s = session or requests.Session()
        self.s.headers.update({
            "Content-Type": "application/octet-stream",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://web.todus.cu",
            "Referer": "https://web.todus.cu/",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        })

    # ── protobuf helpers ──────────────────────────────────────────
    def _post_pb(self, path: str, body: bytes) -> bytes:
        r = self.s.post(f"{self.base}{path}", data=body, timeout=self.timeout)
        if r.status_code != 200:
            raise ToDusAuthError(r.status_code, r.content, path)
        return r.content

    @staticmethod
    def _decode_fields(data: bytes) -> dict[int, list]:
        return decode_message(data)

    # ── API ───────────────────────────────────────────────────────

    def reserve(self, phone: str, client_token: Optional[str] = None) -> bytes:
        """Paso 1: pedir SMS. phone = 8 dígitos (se antepone 53)."""
        ct = client_token or str(uuid.uuid4())
        body = encode_string(1, f"53{phone}") + encode_string(2, ct)
        return self._post_pb("/v2/auth/users.reserve", body)

    def register(self, phone: str, code: str,
                 client_token: Optional[str] = None) -> Credentials:
        """Paso 2: canjear código SMS → devuelve credenciales con passwd permanente."""
        ct = client_token or str(uuid.uuid4())
        body = (encode_string(1, f"53{phone}") +
                encode_string(2, ct) +
                encode_string(3, code))
        data = self._post_pb("/v2/auth/users.register", body)
        f = self._decode_fields(data)
        passwd = try_utf8(f[1][0]) if 1 in f else ""
        if not passwd:
            raise ToDusAuthError(200, data, "users.register (sin passwd)")
        roster = f.get(2, [b""])[0]
        alias = to_dus_id = ""
        if roster and isinstance(roster, bytes):
            sub = self._decode_fields(roster)
            if 1 in sub:
                alias = try_utf8(sub[1][0])
            if 6 in sub:
                to_dus_id = try_utf8(sub[6][0])
        return Credentials(phone=phone, username=f"53{phone}", passwd=passwd,
                            to_dus_id=to_dus_id if isinstance(to_dus_id, str) else "",
                            alias=alias if isinstance(alias, str) else "",
                            client_token=ct)

    def get_token(self, username: str, passwd: str,
                  version: str = C.AUTH_VERSION) -> str:
        """Paso 3: JWT de 24 h. Renovable sin SMS mientras el passwd siga vivo."""
        body = (encode_string(1, username) +
                encode_string(2, passwd) +
                encode_string(3, version))
        data = self._post_pb("/v2/auth/token", body)
        f = self._decode_fields(data)
        if 2 not in f:
            raise ToDusAuthError(200, data, "token (sin tokenString)")
        return try_utf8(f[2][0])

    def login(self, creds: Credentials, force: bool = False) -> str:
        """Renueva el token del Credentials si está por expirar (<5 min)."""
        if not force and creds.token_valid:
            return creds.token
        creds.token = self.get_token(creds.username, creds.passwd)
        return creds.token

    # ── perfil HTTP ───────────────────────────────────────────────
    def update_profile(self, token: str, alias: Optional[str] = None,
                       description: Optional[str] = None,
                       picture_url: Optional[str] = None,
                       picture_thumbnail: Optional[str] = None) -> bytes:
        """POST /v2/todus/users.me.json — actualizar perfil propio."""
        payload: dict = {}
        if alias is not None:
            payload["alias"] = alias
        if description is not None:
            payload["description"] = description
        if picture_url is not None:
            payload["picture_url"] = picture_url
        if picture_thumbnail is not None:
            payload["picture_thumbnail_url"] = picture_thumbnail
        r = self.s.post(f"{self.base}/v2/todus/users.me.json", json=payload,
                        headers={"Authorization": token,
                                 "User-Agent": "ToDus 2.0.0 Auth"},
                        timeout=self.timeout)
        r.raise_for_status()
        return r.content
