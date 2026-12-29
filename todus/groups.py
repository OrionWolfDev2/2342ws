"""Grupos MUC-Light de toDus.

Verificado en vivo (2026-12):
  - crear:     IQ set x16 al servicio; el servidor asigna el ID real de la sala
               y lo notifica con mensajes gc (x/x11 + x/x10) desde sala@muclight
  - miembros:  IQ get x11 a la sala → <user affiliation=...>jid</user>
  - añadir:    IQ set td:g:add_occupant {new_occupants: jids}
  - expulsar:  IQ set x11 con <user affiliation="none">
  - roles:     IQ set td:g:promote / td:g:demote
  - salir:     IQ set x13
  - enlace:    IQ get/set x14 → share-id; unirse: td:g:join; info: td:g:info_by_link
  - info:      IQ get td:g:info_by_id → mucInfo (JSON base64)
"""
from __future__ import annotations

import threading
from typing import Optional

from . import constants as C
from . import stanzas as st
from .client import ToDusClient
from .models import GroupInfo, parse_group_info_b64
from .stanzas import parse_attrs, sub_elem, sub_elems

__all__ = ["GroupManager", "GroupError"]


class GroupError(Exception):
    pass


class GroupManager:
    def __init__(self, client: ToDusClient):
        self.c = client

    # ── helpers ─────────────────────────────────────────────────
    @staticmethod
    def _jid(room_id: str) -> str:
        return room_id if "@" in room_id else f"{room_id}@{C.MUC_DOMAIN}"

    def _iq(self, stanza, timeout: float = 10.0) -> dict:
        r = self.c.send_iq(stanza, timeout)
        if r is None:
            raise GroupError("sin respuesta del servidor")
        if parse_attrs(r).get("t") == "error":
            raise GroupError(f"IQ rechazada: {r}")
        return r

    # ╀══════════════ creación y listado ════════════════════════

    def create(self, roomname: str, subject: str = "",
               member_numbers: Optional[list[str]] = None,
               timeout: float = 12.0) -> str:
        """Crea un grupo y devuelve el ID real (asignado por el servidor)."""
        occupants = [f"{n}@{C.DOMAIN}" for n in (member_numbers or [])]
        found = threading.Event()
        room_holder: dict[str, str] = {}

        def on_group_event(se, msg):
            jid = msg.from_jid.split("/", 1)[0]
            if jid.endswith("@" + C.MUC_DOMAIN) and "room_id" not in room_holder:
                room_holder["room_id"] = jid.split("@")[0]
                found.set()

        self.c.on("group_event", on_group_event)
        try:
            self._iq(st.iq_group_create(roomname, subject, occupants))
            if not found.wait(timeout):
                raise GroupError(
                    "grupo creado pero no llegó la notificación del room id; "
                    "usa list_groups() para encontrarlo")
            return room_holder["room_id"]
        finally:
            # quitar handler
            handlers = self.c._handlers.get("group_event", [])
            if on_group_event in handlers:
                handlers.remove(on_group_event)

    def list_groups(self, limit: int = 50, offset: int = 0) -> list[dict]:
        """Mis grupos: [{room_jid, version}]."""
        r = self._iq(st.iq_my_groups(limit, offset))
        out = []
        for q in r.get("se", []):
            if q.get("n") == "query":
                for muc in q.get("se", []):
                    if muc.get("n") == "muc":
                        v = parse_attrs(muc).get("v", "")
                        out.append({"room_id": (muc.get("c") or "").split("@")[0],
                                    "room_jid": muc.get("c", ""),
                                    "version": v})
        return out

    # ── info ────────────────────────────────────────────────────

    def info(self, room_id: str) -> GroupInfo:
        """td:g:info_by_id → GroupInfo (el atributo de respuesta es `info`, b64)."""
        r = self._iq(st.iq_group_info(self._jid(room_id)))
        for q in r.get("se", []):
            if q.get("n") == "query":
                a = parse_attrs(q)
                b64 = a.get("info") or a.get("mucInfo", "")
                if b64:
                    return parse_group_info_b64(b64)
        return GroupInfo(room_id=room_id.split("@")[0])

    def members(self, room_id: str) -> dict[str, str]:
        """{jid: afiliación (owner|admin|member|none)}."""
        r = self._iq(st.iq_group_members(self._jid(room_id)))
        out = {}
        for q in r.get("se", []):
            if q.get("n") == "query":
                for u in q.get("se", []):
                    if u.get("n") == "user":
                        out[u.get("c", "")] = parse_attrs(u).get("affiliation", "")
        return out

    # ── membresía ───────────────────────────────────────────────

    def add_members(self, room_id: str, numbers: list[str]) -> str:
        """Añade números (8 dígitos). Devuelve 'none'|'all'|'partial'."""
        jids = [n if "@" in n else f"{n}@{C.DOMAIN}" for n in numbers]
        r = self._iq(st.iq_group_add_occupants(self._jid(room_id), jids))
        for q in r.get("se", []):
            if q.get("n") == "query":
                return parse_attrs(q).get("result", "") or \
                    parse_attrs(q).get("error_code", "")
        return ""

    def remove_member(self, room_id: str, number: str) -> None:
        jid = number if "@" in number else f"{number}@{C.DOMAIN}"
        self._iq(st.iq_group_set_affiliations(self._jid(room_id), {jid: "none"}))

    def set_affiliations(self, room_id: str, affiliations: dict) -> None:
        self._iq(st.iq_group_set_affiliations(self._jid(room_id), affiliations))

    def promote(self, room_id: str, number: str) -> None:
        jid = number if "@" in number else f"{number}@{C.DOMAIN}"
        self._iq(st.iq_group_promote(self._jid(room_id), jid))

    def demote(self, room_id: str, number: str) -> None:
        jid = number if "@" in number else f"{number}@{C.DOMAIN}"
        self._iq(st.iq_group_demote(self._jid(room_id), jid))

    def leave(self, room_id: str) -> None:
        self._iq(st.iq_group_leave(self._jid(room_id)))

    # ── configuración ───────────────────────────────────────────

    def _version(self, room_id: str) -> str:
        r = self._iq(st.iq_my_groups())
        for q in r.get("se", []):
            for muc in q.get("se", []):
                if (muc.get("c") or "").startswith(room_id.split("@")[0]):
                    return parse_attrs(muc).get("v", "")
        return ""

    def set_name(self, room_id: str, roomname: str) -> str:
        """Cambia el nombre del grupo.

        Formato del cliente oficial (IQ x10 con attrs roomname/subject).
        NOTA verificada (2026-12): el servidor actual no responde esta IQ ni
        aplica el cambio — el nombre se fija al crear el grupo (x16) y no
        parece modificable en caliente por protocolo (la UI web tampoco lo
        ofrece). Se envía la stanza oficial por si el servidor lo habilita.
        """
        return self._send_config(room_id, {"roomname": roomname})

    def set_subject(self, room_id: str, subject: str) -> str:
        """Cambia asunto/descripción (misma advertencia que set_name)."""
        return self._send_config(room_id, {"subject": subject})

    def set_config(self, room_id: str, custom: dict) -> str:
        """Config genérica: attrs extra sobre el query x10."""
        return self._send_config(room_id, custom)

    def _send_config(self, room_id: str, attrs: dict) -> str:
        iq = st.iq("set", st.query(C.NS_MUC_CONFIG, attrs), to=self._jid(room_id))
        r = self.c.send_iq(iq, timeout=6)
        # el servidor actual no contesta; no es error fatal
        return "ok" if r is not None else "sin-respuesta"

    # ── enlace de invitación ─────────────────────────────────────

    def get_invite_link(self, room_id: str) -> str:
        """share-id actual del grupo (el link público lo monta el cliente)."""
        r = self._iq(st.iq_group_get_link(self._jid(room_id)))
        for q in r.get("se", []):
            if q.get("n") == "query":
                return parse_attrs(q).get("share-id", "")
        return ""

    def create_invite_link(self, room_id: str) -> str:
        """Genera/renueva el enlace de invitación."""
        r = self._iq(st.iq_group_create_link(self._jid(room_id)))
        for q in r.get("se", []):
            if q.get("n") == "query":
                return parse_attrs(q).get("share-id", "")
        return ""

    def join(self, link_id: str) -> None:
        """Unirse a un grupo por el id de su enlace."""
        self._iq(st.iq_group_join(link_id))

    def info_by_link(self, share_id: str) -> GroupInfo:
        r = self._iq(st.iq_group_info_by_link(share_id))
        for q in r.get("se", []):
            if q.get("n") == "query":
                b64 = parse_attrs(q).get("info", "")
                if b64:
                    return parse_group_info_b64(b64)
        return GroupInfo()

    # ── mensajería de grupo ─────────────────────────────────────

    def send_text(self, room_id: str, text: str) -> str:
        return self.c.send_message(self._jid(room_id), text,
                                   [st.markable()], C.MSG_GROUPCHAT)

    def send_media(self, room_id: str, extension: dict, caption: str = "",
                   body: Optional[bytes] = None) -> str:
        return self.c.media.send_media_message(self._jid(room_id), extension,
                                               room=room_id.split("@")[0],
                                               caption=caption,
                                               mtype=C.MSG_GROUPCHAT, body=body)

    def send_image(self, room_id: str, path: str, caption: str = "",
                   width: int = 0, height: int = 0) -> str:
        return self.c.media.send_image(self._jid(room_id), path, caption, width, height)

    def send_file(self, room_id: str, path: str, caption: str = "") -> str:
        return self.c.media.send_file(self._jid(room_id), path, caption)

    def send_voice(self, room_id: str, path: str, duration: int,
                   wave_sample: str = "") -> str:
        return self.c.media.send_voice(self._jid(room_id), path, duration, wave_sample)

    def send_video(self, room_id: str, path: str, duration: int = 0,
                   width: int = 0, height: int = 0, caption: str = "") -> str:
        return self.c.media.send_video(self._jid(room_id), path, duration,
                                       width, height, caption)

    def send_audio(self, room_id: str, path: str, duration: int = 0,
                   caption: str = "") -> str:
        return self.c.media.send_audio(self._jid(room_id), path, duration, caption)
