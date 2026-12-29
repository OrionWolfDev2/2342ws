"""Modelos de datos del SDK."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Optional

from . import constants as C
from .stanzas import parse_attrs, sub_elem


@dataclass
class Attachment:
    """Adjunto multimedia dentro de un mensaje."""
    kind: str                       # image | gif | audio | video | voice | file | ...
    url: str = ""                   # URL S3 (descargable / canjeable por enlace)
    name: str = ""
    size: int = 0
    hash: str = ""
    duration: int = 0               # audio/video/voz (segundos)
    width: int = 0
    height: int = 0
    thumbnail: str = ""             # tnail
    wave_sample: str = ""           # voz: forma de onda
    folder: str = ""                # sticker
    json: str = ""                  # sticker
    number: str = ""                # contacto
    lat: float = 0.0                # ubicación
    lon: float = 0.0
    zoom: float = 0.0
    title: str = ""                 # evento
    start: int = 0
    end: int = 0
    all_day: bool = False
    raw: dict = field(default_factory=dict)   # stanza original


@dataclass
class Reaction:
    reacted_msg_id: str = ""        # mensaje reaccionado
    content: str = ""               # emoji
    created_at: int = 0


@dataclass
class Mention:
    offset: int = 0
    length: int = 0
    user_id: str = ""


@dataclass
class CallEvent:
    """Evento de llamada (extensión tcall)."""
    call_id: str = ""
    msg_id: str = ""
    state: int = -1
    turn_username: str = ""
    turn_password: str = ""
    stun_servers: list[str] = field(default_factory=list)
    turn_servers: list[str] = field(default_factory=list)
    from_jid: str = ""

    @property
    def has_credentials(self) -> bool:
        return bool(self.turn_username and self.turn_password)

    def ice_servers(self) -> list[dict]:
        """Servidores ICE listos para aiortc/RTCPeerConnection."""
        out = []
        for u in self.turn_servers or []:
            out.append({"urls": u, "username": self.turn_username,
                        "credential": self.turn_password})
        for u in self.stun_servers or []:
            out.append({"urls": u})
        return out


@dataclass
class Message:
    """Mensaje de chat (1:1 o grupo) recibido o enviado."""
    id: str = ""
    from_jid: str = ""              # remitente (en grupos: sala/nick@dominio)
    to_jid: str = ""
    type: str = C.MSG_CHAT          # c | gc | n | hl
    body: str = ""
    attachments: list[Attachment] = field(default_factory=list)
    reactions: list[Reaction] = field(default_factory=list)
    mentions: list[Mention] = field(default_factory=list)
    call: Optional[CallEvent] = None
    forwarded: Optional["Message"] = None
    edited: bool = False
    deleted: bool = False
    typing: str = ""                # composing | paused | active...
    offline_ts: int = 0             # timestamp si venía de la cola offline
    raw: dict = field(default_factory=dict)

    # ── helpers de remitente/destinatario ───────────────────────────
    @property
    def sender_number(self) -> str:
        """Número del remitente (5XXXXXXXX). Vacío en mensajes propios."""
        f = self.from_jid
        if self.type == C.MSG_GROUPCHAT and "/" in f:
            f = f.split("/", 1)[1]          # sala/remitente@dominio
        return f.split("@")[0] if "@" in f else f

    @property
    def is_group(self) -> bool:
        return self.type == C.MSG_GROUPCHAT

    @property
    def group_jid(self) -> str:
        if self.is_group:
            return self.from_jid.split("/", 1)[0]
        return ""


def decode_message(stanza: dict) -> Message:
    """Convierte una stanza <m> recibida en un modelo Message."""
    a = parse_attrs(stanza)
    m = Message(
        id=a.get("i", ""),
        from_jid=a.get("f", ""),
        to_jid=a.get("o", ""),
        type=a.get("t", C.MSG_CHAT),
        body=stanza.get("c", "") or "",
        raw=stanza,
    )
    # el body puede venir como sub-elemento <b>
    b = sub_elem(stanza, "b")
    if b is not None and b.get("c"):
        m.body = b.get("c", "")

    for se in stanza.get("se", []):
        n, sa = se.get("n", ""), parse_attrs(se)
        ns = sa.get("xmlns", "")
        att = None

        if n == "b":
            continue
        elif ns == C.NS_IMAGE:
            att = Attachment("image", url=sa.get("url", ""), name=sa.get("n", ""),
                             size=int(sa.get("s", 0) or 0), hash=sa.get("h", ""),
                             width=int(sa.get("w", 0) or 0),
                             height=int(sa.get("he", 0) or 0),
                             thumbnail=sa.get("tnail", ""), raw=se)
        elif ns == C.NS_GIF:
            att = Attachment("gif", url=sa.get("url", ""), name=sa.get("n", ""),
                             size=int(sa.get("s", 0) or 0),
                             width=int(sa.get("w", 0) or 0),
                             height=int(sa.get("he", 0) or 0),
                             thumbnail=sa.get("tnail", ""), raw=se)
        elif ns == C.NS_VIDEO:
            att = Attachment("video", url=sa.get("url", ""), name=sa.get("n", ""),
                             size=int(sa.get("s", 0) or 0),
                             duration=int(sa.get("d", 0) or 0),
                             width=int(sa.get("w", 0) or 0),
                             height=int(sa.get("he", 0) or 0),
                             thumbnail=sa.get("tnail", ""), raw=se)
        elif ns == C.NS_AUDIO:
            att = Attachment("audio", url=sa.get("url", ""), name=sa.get("n", ""),
                             size=int(sa.get("s", 0) or 0),
                             duration=int(sa.get("d", 0) or 0), raw=se)
        elif ns == C.NS_VOICE:
            att = Attachment("voice", url=sa.get("url", ""),
                             size=int(sa.get("s", 0) or 0),
                             duration=int(sa.get("d", 0) or 0),
                             hash=sa.get("h", ""),
                             wave_sample=sa.get("ws", ""), raw=se)
        elif ns == C.NS_FILE:
            att = Attachment("file", url=sa.get("url", ""), name=sa.get("n", ""),
                             size=int(sa.get("s", 0) or 0), raw=se)
        elif ns == C.NS_STICKER:
            att = Attachment("sticker", name=sa.get("n", ""), folder=sa.get("f", ""),
                             url=sa.get("url", ""), json=sa.get("json", ""), raw=se)
        elif ns == C.NS_CONTACT:
            att = Attachment("contact", name=sa.get("n", ""), number=sa.get("num", ""), raw=se)
        elif ns == C.NS_LOCATION:
            att = Attachment("location", lat=float(sa.get("lat", 0) or 0),
                             lon=float(sa.get("lon", 0) or 0),
                             zoom=float(sa.get("z", 0) or 0),
                             thumbnail=sa.get("t", ""), raw=se)
        elif ns == C.NS_EVENT:
            att = Attachment("event", title=sa.get("ti", ""),
                             start=int(sa.get("s", 0) or 0),
                             end=int(sa.get("e", 0) or 0),
                             all_day=sa.get("ad") in ("true", "1"), raw=se)
        elif ns == C.NS_REACTION:
            m.reactions.append(Reaction(sa.get("mir", ""), sa.get("rc", ""),
                                        int(sa.get("ca", 0) or 0)))
        elif ns == C.NS_MENTION:
            m.mentions.append(Mention(int(sa.get("o", 0) or 0),
                                      int(sa.get("l", 0) or 0),
                                      sa.get("ui", "")))
        elif ns == C.NS_CALL:
            m.call = CallEvent(
                call_id=sa.get("i", ""), msg_id=sa.get("mi", ""),
                state=int(sa.get("st", -1) or -1),
                turn_username=sa.get("tu", ""),
                turn_password=sa.get("tp", ""),
                stun_servers=[s for s in sa.get("ss", "").split(",") if s],
                turn_servers=[s for s in sa.get("ts", "").split(",") if s],
                from_jid=m.from_jid,
            )
        elif ns == C.NS_EDITED:
            m.edited = True
        elif ns == C.NS_DELETED:
            m.deleted = True
        elif ns == C.NS_DELAY:
            m.offline_ts = int(sa.get("stamp", 0) or 0)
        elif n == "todus_offline":
            m.offline_ts = int(sa.get("ts", 0) or 0)
        elif ns == C.NS_CHATSTATE:
            m.typing = n            # csc / csp / csa / csi / csg
        elif ns == C.NS_FORWARDED:
            inner = sub_elem(se, "m")
            if inner is not None:
                m.forwarded = decode_message(inner)
        # rd/dd/k y demás marcadores se ignoran aquí (los maneja el cliente)

        if att is not None:
            m.attachments.append(att)
    return m


@dataclass
class GroupInfo:
    room_id: str = ""               # id sin dominio
    roomname: str = ""
    subject: str = ""
    version: str = ""
    picture: str = ""
    picture_thumbnail: str = ""
    admins: list[str] = field(default_factory=list)
    affiliation: str = ""           # mi afiliación (owner/admin/member)
    member_count: int = 0

    @property
    def jid(self) -> str:
        from .constants import MUC_DOMAIN
        return f"{self.room_id}@{MUC_DOMAIN}"


def parse_group_info_b64(b64: str) -> GroupInfo:
    """Decodifica el mucInfo (JSON en base64) de td:g:info_by_id / info_by_link."""
    try:
        data = json.loads(base64.b64decode(b64).decode("utf-8", "replace"))
    except Exception:
        return GroupInfo()
    cfg = data.get("config", {}) or {}
    admins = data.get("admin", "")
    if isinstance(admins, str):
        admins = [a for a in admins.split(",") if a]
    return GroupInfo(
        room_id=str(data.get("muc_luser", "")),
        roomname=cfg.get("roomname", ""),
        subject=cfg.get("subject", ""),
        version=str(data.get("version", "")),
        picture=cfg.get("picture", ""),
        picture_thumbnail=cfg.get("picture_thumbnail_url", ""),
        admins=admins,
        affiliation=str(data.get("aff", "")),
        member_count=int(data.get("aff_count", 0) or 0),
    )


@dataclass
class Profile:
    username: str = ""              # 53 + 8 dígitos
    alias: str = ""
    description: str = ""
    picture_url: str = ""
    picture_thumbnail: str = ""
    exists: bool = False
    official: bool = False
    blocked: bool = False
    to_dus_id: str = ""
    raw: dict = field(default_factory=dict)


def parse_profile(user_elem: dict) -> Profile:
    sa = parse_attrs(user_elem)
    return Profile(
        username=sa.get("username", ""),
        alias=sa.get("alias", ""),
        description=sa.get("description", ""),
        picture_url=sa.get("pic_url", ""),
        picture_thumbnail=sa.get("pic_thumb_url", ""),
        exists=sa.get("exists") == "1",
        official=sa.get("official") == "1",
        blocked=sa.get("blocked") == "1",
        to_dus_id=sa.get("todus_id", sa.get("toDusId", "")),
        raw=sa,
    )
