"""Gestión de medios: subida/descarga S3 y generación de enlaces.

Flujo verificado en vivo:
  upload:  IQ todus:purl (type, size, room, persistent) → {put, get}
           PUT binario a `put` → 200
           el `get` es la URL permanente que viaja en el mensaje
  download: IQ todus:gurl (url) → {du, status}     → enlace prefirmado (expira)
            o GET directo a `get` (sin auth)       → también funciona
"""
from __future__ import annotations

import hashlib
import mimetypes
import os
from typing import Optional

import requests

from . import constants as C
from . import stanzas as st
from .client import ToDusClient
from .stanzas import parse_attrs, sub_elem

__all__ = ["MediaManager"]


class MediaError(Exception):
    pass


class MediaManager:
    def __init__(self, client: ToDusClient):
        self.c = client
        self.http = requests.Session()
        # IMPORTANTE: el gateway S3 de toDus rechaza el UA por defecto de
        # requests (403 AccessDenied). Con UA de navegador funciona (verificado).
        self.http.headers["User-Agent"] = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        self.http.headers["User-Agent-toDus"] = C.UA_TODUS

    # ═════════════════ URLs de S3 ═════════════════════════════

    def get_put_url(self, file_type: int, size: int, room: str = " ",
                    persistent: bool = False) -> tuple[str, str]:
        """IQ purl → (put_url, get_url). El room habilita medios de grupo."""
        r = self.c.send_iq(st.iq_purl(file_type, size, room, persistent))
        if not r:
            raise MediaError("sin respuesta a todus:purl")
        q = sub_elem(r, "query")
        qa = parse_attrs(q or {})
        status = int(qa.get("status", 0) or 0)
        if status != 200 or not qa.get("put"):
            raise MediaError(f"purl status {status}")
        return qa["put"], qa.get("get", "")

    def get_download_link(self, media_url: str) -> str:
        """IQ gurl → enlace de descarga autorizado (prefirmado, expira)."""
        r = self.c.send_iq(st.iq_gurl(media_url))
        if not r:
            raise MediaError("sin respuesta a todus:gurl")
        q = sub_elem(r, "query")
        qa = parse_attrs(q or {})
        status = int(qa.get("status", 0) or 0)
        if status != 200 or not qa.get("du"):
            raise MediaError(f"gurl status {status}")
        return qa["du"]

    # ═══════════════════ subida ═══════════════════════════════

    def upload_file(self, path: str, file_type: int = C.MEDIA_FILE,
                    room: str = " ", persistent: bool = False) -> str:
        """Sube un archivo y devuelve la URL `get` para incrustar en el mensaje."""
        with open(path, "rb") as f:
            data = f.read()
        return self.upload_bytes(data, file_type, room, persistent)

    def upload_bytes(self, data: bytes, file_type: int = C.MEDIA_FILE,
                     room: str = " ", persistent: bool = False) -> str:
        put, get = self.get_put_url(file_type, len(data), room, persistent)
        # El cliente oficial pide el doble del tamaño; con el real también funciona
        r = self.http.put(put, data=data,
                          headers={"Content-Type": "application/octet-stream"},
                          timeout=300)
        if r.status_code != 200:
            raise MediaError(f"PUT a S3 → HTTP {r.status_code}")
        return get

    # ═════════════════ descarga ════════════════════════════════

    def download(self, media_url: str, timeout: int = 300) -> bytes:
        """Descarga el contenido. Prueba el GET directo y luego el prefirmado."""
        try:
            r = self.http.get(media_url, timeout=timeout)
            if r.status_code == 200:
                return r.content
        except requests.RequestException:
            pass
        du = self.get_download_link(media_url)
        r = self.http.get(du, timeout=timeout)
        r.raise_for_status()
        return r.content

    def download_to(self, media_url: str, dest_path: str,
                    timeout: int = 300) -> str:
        data = self.download(media_url, timeout)
        with open(dest_path, "wb") as f:
            f.write(data)
        return dest_path

    # ═════════════════ envío con medios ═══════════════════════

    @staticmethod
    def _sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def send_media_message(self, to: str, extension: dict, room: str = " ",
                           caption: str = "", mtype: str = C.MSG_CHAT,
                           body: Optional[bytes] = None) -> str:
        """Subida + envío genérico. `extension` se completa con url/s/h tras subir."""
        if body is None:
            raise MediaError("se requiere el contenido para calcular hash/size")
        url = self.upload_bytes(body, room=room)
        extension["a"] = [{"an": k, "av": str(v)} for k, v in
                          [(x["an"], x["av"]) for x in extension.get("a", [])]]
        # reemplazar url/s/h en la extensión
        fixed = []
        for kv in extension["a"]:
            if kv["an"] == "url":
                kv["av"] = url
            elif kv["an"] == "s":
                kv["av"] = str(len(body))
            elif kv["an"] == "h":
                kv["av"] = self._sha256(body)
            fixed.append(kv)
        extension["a"] = fixed
        return self.c.send_message(to, caption or " ", [extension, st.markable()],
                                   mtype=mtype)

    def _guess_type(self, path: str) -> int:
        mime = mimetypes.guess_type(path)[0] or ""
        if mime.startswith("image/"):
            return C.MEDIA_PICTURE
        if mime.startswith("video/"):
            return C.MEDIA_VIDEO
        if mime.startswith("audio/"):
            return C.MEDIA_AUDIO
        return C.MEDIA_FILE

    def send_image(self, to: str, path: str, caption: str = "",
                   width: int = 0, height: int = 0) -> str:
        mtype = C.MSG_GROUPCHAT if "@" in to and C.MUC_DOMAIN in to else C.MSG_CHAT
        room = to.split("@")[0] if mtype == C.MSG_GROUPCHAT else " "
        with open(path, "rb") as f:
            data = f.read()
        ext = st.ext_image("", os.path.basename(path), len(data),
                           self._sha256(data), width, height)
        return self.send_media_message(to, ext, room, caption, mtype, data)

    def send_file(self, to: str, path: str, caption: str = "") -> str:
        mtype = C.MSG_GROUPCHAT if "@" in to and C.MUC_DOMAIN in to else C.MSG_CHAT
        room = to.split("@")[0] if mtype == C.MSG_GROUPCHAT else " "
        with open(path, "rb") as f:
            data = f.read()
        ext = st.ext_file("", os.path.basename(path), len(data),
                          self._sha256(data))
        return self.send_media_message(to, ext, room, caption, mtype, data)

    def send_voice(self, to: str, path: str, duration: int,
                   wave_sample: str = "") -> str:
        mtype = C.MSG_GROUPCHAT if "@" in to and C.MUC_DOMAIN in to else C.MSG_CHAT
        room = to.split("@")[0] if mtype == C.MSG_GROUPCHAT else " "
        with open(path, "rb") as f:
            data = f.read()
        ext = st.ext_voice("", len(data), duration, self._sha256(data), wave_sample)
        return self.send_media_message(to, ext, room, "", mtype, data)

    def send_video(self, to: str, path: str, duration: int = 0,
                   width: int = 0, height: int = 0, caption: str = "") -> str:
        mtype = C.MSG_GROUPCHAT if "@" in to and C.MUC_DOMAIN in to else C.MSG_CHAT
        room = to.split("@")[0] if mtype == C.MSG_GROUPCHAT else " "
        with open(path, "rb") as f:
            data = f.read()
        ext = st.ext_video("", os.path.basename(path), len(data), duration,
                           self._sha256(data), width, height)
        return self.send_media_message(to, ext, room, caption, mtype, data)

    def send_audio(self, to: str, path: str, duration: int = 0,
                   caption: str = "") -> str:
        mtype = C.MSG_GROUPCHAT if "@" in to and C.MUC_DOMAIN in to else C.MSG_CHAT
        room = to.split("@")[0] if mtype == C.MSG_GROUPCHAT else " "
        with open(path, "rb") as f:
            data = f.read()
        ext = st.ext_audio("", os.path.basename(path), len(data), duration,
                           self._sha256(data))
        return self.send_media_message(to, ext, room, caption, mtype, data)
