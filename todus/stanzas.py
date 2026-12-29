"""Capa de stanzas: serialización/deserialización JSON-XMPP de toDus.

El servidor WebSocket de toDus usa XMPP comprimido a JSON:
    {"n": nombre, "a": [{"an": attr, "av": valor}], "se": [sub-stanzas], "c": contenido}

Todos los builders devuelven dict/listas planas; el cliente los convierte a JSON.
"""
from __future__ import annotations

import uuid
from typing import Any, Iterable, Optional

from . import constants as C


# ── helpers básicos ──────────────────────────────────────────────────────

def new_id() -> str:
    """ID de stanza (uuid v4; el servidor también acepta hex)."""
    return str(uuid.uuid4())


def _attrs(d: Optional[dict]) -> list[dict]:
    return [{"an": k, "av": str(v)} for k, v in (d or {}).items()]


def elem(n: str, attrs: Optional[dict] = None, content: Any = "",
         subels: Optional[Iterable[dict]] = None) -> dict:
    """Construye una stanza/elemento JSON."""
    return {"n": n, "a": _attrs(attrs), "se": list(subels or []), "c": content or ""}


def parse_attrs(stanza: dict) -> dict:
    return {a["an"]: a["av"] for a in stanza.get("a", []) if "an" in a}


def sub_elem(stanza: dict, name: str) -> Optional[dict]:
    for se in stanza.get("se", []):
        if se.get("n") == name:
            return se
    return None


def sub_elems(stanza: dict, name: str) -> list[dict]:
    return [se for se in stanza.get("se", []) if se.get("n") == name]


# ── mensajes ──────────────────────────────────────────────────────────────

def message(to: str, body: str = " ", extensions: Optional[list[dict]] = None,
            mtype: str = C.MSG_CHAT, msg_id: Optional[str] = None,
            from_jid: Optional[str] = None) -> dict:
    """Stanza <m>. El body por defecto es un espacio (como el cliente oficial)."""
    a: dict = {"o": to, "t": mtype, "i": msg_id or new_id()}
    if from_jid:
        a["f"] = from_jid
    se = list(extensions or [])
    return {"n": "m", "a": _attrs(a), "se": se, "c": body or " "}


def markable() -> dict:
    """<k/> — pide confirmación de recepción/lectura."""
    return elem("k", {"xmlns": C.NS_MARKERS})


def marker(kind: str, msg_id: str) -> dict:
    """<rd/> (recibido) o <dd/> (mostrado) referenciando msg_id."""
    return elem(kind, {"xmlns": C.NS_MARKERS, "i": msg_id})


def typing_active(to: str, mtype: str = C.MSG_CHAT) -> dict:
    return message(to, " ", [elem("csa", {"xmlns": C.NS_CHATSTATE})], mtype)


def typing_composing(to: str, mtype: str = C.MSG_CHAT) -> dict:
    """Está escribiendo…"""
    return message(to, " ", [elem("csc", {"xmlns": C.NS_CHATSTATE})], mtype)


def typing_paused(to: str, mtype: str = C.MSG_CHAT) -> dict:
    """Dejó de escribir."""
    return message(to, " ", [elem("csp", {"xmlns": C.NS_CHATSTATE})], mtype)


# ── adjuntos multimedia ─────────────────────────────────────────────────

def ext_image(url: str, name: str = "", size: int = 0, hash_: str = "",
              width: int = 0, height: int = 0, thumbnail: str = "",
              file_id: Optional[str] = None, msg_id: str = "") -> dict:
    return elem("image", {
        "xmlns": C.NS_IMAGE, "i": file_id or new_id(), "mi": msg_id,
        "url": url, "n": name, "s": size, "h": hash_,
        "w": width, "he": height, "tnail": thumbnail,
    })


def ext_gif(url: str, name: str = "", size: int = 0, hash_: str = "",
            width: int = 0, height: int = 0, thumbnail: str = "",
            file_id: Optional[str] = None, msg_id: str = "") -> dict:
    return elem("gif", {
        "xmlns": C.NS_GIF, "i": file_id or new_id(), "mi": msg_id,
        "url": url, "n": name, "s": size, "h": hash_,
        "w": width, "he": height, "tnail": thumbnail,
    })


def ext_video(url: str, name: str = "", size: int = 0, duration: int = 0,
              hash_: str = "", width: int = 0, height: int = 0,
              thumbnail: str = "", file_id: Optional[str] = None,
              msg_id: str = "") -> dict:
    return elem("video", {
        "xmlns": C.NS_VIDEO, "i": file_id or new_id(), "mi": msg_id,
        "url": url, "n": name, "s": size, "h": hash_, "d": duration,
        "w": width, "he": height, "tnail": thumbnail,
    })


def ext_audio(url: str, name: str = "", size: int = 0, duration: int = 0,
              hash_: str = "", file_id: Optional[str] = None,
              msg_id: str = "") -> dict:
    return elem("audio", {
        "xmlns": C.NS_AUDIO, "i": file_id or new_id(), "mi": msg_id,
        "url": url, "n": name, "s": size, "h": hash_, "d": duration,
    })


def ext_voice(url: str, size: int = 0, duration: int = 0, hash_: str = "",
              wave_sample: str = "", file_id: Optional[str] = None,
              msg_id: str = "") -> dict:
    """Nota de voz. wave_sample = forma de onda (string del cliente oficial)."""
    return elem("voice", {
        "xmlns": C.NS_VOICE, "i": file_id or new_id(), "mi": msg_id,
        "url": url, "s": size, "h": hash_, "d": duration, "ws": wave_sample,
    })


def ext_file(url: str, name: str = "", size: int = 0, hash_: str = "",
             file_id: Optional[str] = None, msg_id: str = "") -> dict:
    return elem("file", {
        "xmlns": C.NS_FILE, "i": file_id or new_id(), "mi": msg_id,
        "url": url, "n": name, "s": size, "h": hash_,
    })


def ext_sticker(name: str = "", folder: str = "", url: str = "", size: int = 0,
               hash_: str = "", json_: str = "", file_id: Optional[str] = None,
               msg_id: str = "") -> dict:
    return elem("sticker", {
        "xmlns": C.NS_STICKER, "i": file_id or new_id(), "mi": msg_id,
        "n": name, "f": folder, "url": url, "s": size, "h": hash_,
        "json": json_,
    })


def ext_contact(name: str = "", number: str = "",
                file_id: Optional[str] = None, msg_id: str = "") -> dict:
    return elem("contact", {
        "xmlns": C.NS_CONTACT, "i": file_id or new_id(), "mi": msg_id,
        "n": name, "num": number,
    })


def ext_location(lat: float, lon: float, zoom: float = 11.0,
                 text: str = "", file_id: Optional[str] = None,
                 msg_id: str = "") -> dict:
    return elem("location", {
        "xmlns": C.NS_LOCATION, "i": file_id or new_id(), "mi": msg_id,
        "lat": lat, "lon": lon, "z": zoom, "t": text,
    })


def ext_event(title: str = "", start: int = 0, end: int = 0, all_day: bool = False,
              ics: str = "", file_id: Optional[str] = None, msg_id: str = "") -> dict:
    return elem("event", {
        "xmlns": C.NS_EVENT, "i": file_id or new_id(), "mi": msg_id,
        "ti": title, "s": start, "e": end, "ad": str(all_day).lower(), "ics": ics,
    })


def ext_reaction(reacted_msg_id: str, content: str, created_at: int = 0,
                 msg_id: str = "") -> dict:
    """Reacción (emoji) al mensaje reacted_msg_id."""
    return elem("reaction", {
        "xmlns": C.NS_REACTION, "i": new_id(), "mi": msg_id,
        "mir": reacted_msg_id, "rc": content, "ca": created_at,
    })


def ext_mention(offset: int, length: int, user_id: str) -> dict:
    """Mención dentro del body (offset/length en caracteres)."""
    return elem("mention", {
        "xmlns": C.NS_MENTION, "o": offset, "l": length, "ui": user_id,
    })


def ext_edited(edit_id: str, original_msg_id: str) -> dict:
    return elem("edited", {
        "xmlns": C.NS_EDITED, "i": edit_id, "mi": original_msg_id,
    })


def ext_deleted(delete_id: str, target_msg_id: str) -> dict:
    return elem("deleted", {
        "xmlns": C.NS_DELETED, "i": delete_id, "mi": target_msg_id,
    })


def ext_forwarded(inner_message: dict, stamp: int = 0) -> dict:
    """Cita/reenvío: contiene el mensaje original anidado."""
    delay = elem("delay", {"xmlns": C.NS_DELAY, "stamp": stamp})
    inner = dict(inner_message)
    inner.setdefault("a", []).append({"an": "xmlns", "av": "jc"})
    return elem("forwarded", {"xmlns": C.NS_FORWARDED},
                subels=[delay, inner])


# ── llamadas ────────────────────────────────────────────────────────────

def ext_call(state: int, call_id: Optional[str] = None, msg_id: str = "",
             turn_username: str = "", turn_password: str = "",
             stun_servers: str = "", turn_servers: str = "") -> dict:
    """Extensión <tcall>. tu/tp/ss/ts viajan cuando el servidor entrega TURN."""
    a = {"xmlns": C.NS_CALL, "i": call_id or new_id(), "mi": msg_id, "st": state}
    if turn_username:
        a["tu"] = turn_username
    if turn_password:
        a["tp"] = turn_password
    if stun_servers:
        a["ss"] = stun_servers
    if turn_servers:
        a["ts"] = turn_servers
    return elem("tcall", a)


# ── IQ ──────────────────────────────────────────────────────────────────

def iq(kind: str, payload: Optional[dict] = None, to: Optional[str] = None,
       iq_id: Optional[str] = None, extra_attrs: Optional[dict] = None) -> dict:
    a: dict = {"t": kind, "i": iq_id or new_id()}
    if to:
        a["o"] = to
    if extra_attrs:
        a.update(extra_attrs)
    return {"n": "iq", "a": _attrs(a), "se": [payload] if payload else [], "c": ""}


def query(ns: str, attrs: Optional[dict] = None,
          subels: Optional[Iterable[dict]] = None) -> dict:
    return elem("query", {"xmlns": ns, **(attrs or {})}, subels=subels)


# IQ listos para usar ------------------------------------------------------

def iq_offline() -> dict:
    """Keepalive + petición de cola offline (el oficial lo manda cada 5-25 s)."""
    return iq("get", query(C.NS_OFFLINE), to=C.DOMAIN)


def iq_offline_del(ids: list[str]) -> dict:
    """Confirma recepción de mensajes offline (para borrarlos del servidor)."""
    return iq("set", query(C.NS_OFFLINE_DEL, subels=[elem("id", content=i) for i in ids]),
              to=C.DOMAIN)


def iq_purl(file_type: int, size: int, room: str = " ", persistent: bool = False) -> dict:
    """Pide URL prefirmada de subida S3. Devuelve {put, get, status}."""
    return iq("get", query(C.NS_PURL, {
        "type": file_type, "persistent": str(persistent).lower(),
        "size": size, "room": room,
    }))


def iq_gurl(url: str) -> dict:
    """Pide enlace de descarga autorizado (du) para una URL de media."""
    return iq("get", query(C.NS_GURL, {"url": url}))


def iq_users_getinfo(numbers: list[str]) -> dict:
    """Info de usuarios (roster) por número de teléfono."""
    return iq("get", query(C.NS_USERS_GETINFO, {"users": ",".join(numbers)}))


def iq_roster_list(limit: int = 50, offset: int = 0) -> dict:
    return iq("get", query(C.NS_ROSTER_LIST, {"limit": limit, "offset": offset}),
              to=C.DOMAIN)


def iq_roster_add(contacts: list[tuple[str, str]]) -> dict:
    """Añade contactos [(telefono, alias), ...] (sync de agenda web)."""
    return iq("set", query(C.NS_ROSTER_UPDATE,
                           subels=[elem("tr_c", {"tr_u": ph, "tr_a": alias})
                                   for ph, alias in contacts]),
              to=C.DOMAIN)


def iq_roster_delete(phones: list[str]) -> dict:
    return iq("set", query(C.NS_ROSTER_DELETE, {"contacts": ",".join(phones)}),
              to=C.DOMAIN)


def iq_roster_hash() -> dict:
    return iq("get", query(C.NS_ROSTER_HASH), to=C.DOMAIN)


def iq_my_groups(limit: int = 50, offset: int = 0) -> dict:
    return iq("get", query(C.NS_MY_MUCS, {"limit": limit, "offset": offset}),
              to=C.MUC_DOMAIN)


def iq_group_info(group_jid: str) -> dict:
    """Info del grupo (config, versión, admins...) via td:g:info_by_id."""
    return iq("get", query(C.NS_GROUP_INFO_BY_ID), to=group_jid)


def iq_group_members(group_jid: str) -> dict:
    """Lista de miembros con su afiliación (x11 get)."""
    return iq("get", query(C.NS_MUC_AFFILIATIONS), to=group_jid)


def iq_group_set_affiliations(group_jid: str,
                              affiliations: dict[str, str]) -> dict:
    """Cambiar afiliaciones: {jid: 'member'|'admin'|'none'}. none = expulsar."""
    return iq("set", query(C.NS_MUC_AFFILIATIONS,
                           subels=[elem("user", {"affiliation": aff}, content=jid)
                                   for jid, aff in affiliations.items()]),
              to=group_jid)


def iq_group_add_occupants(group_jid: str, jids: list[str]) -> dict:
    """Añadir miembros (td:g:add_occupant, new_occupants separado por coma)."""
    return iq("set", query(C.NS_GROUP_ADD_OCCUPANT,
                           {"new_occupants": ",".join(jids)}), to=group_jid)


def iq_group_promote(group_jid: str, jid: str) -> dict:
    return iq("set", query(C.NS_GROUP_PROMOTE, {"occupant": jid}), to=group_jid)


def iq_group_demote(group_jid: str, jid: str) -> dict:
    return iq("set", query(C.NS_GROUP_DEMOTE, {"admin": jid}), to=group_jid)


def iq_group_create(roomname: str, subject: str = "",
                    occupants: Optional[list[str]] = None) -> dict:
    """Crear grupo (x16). El servidor asigna el ID real de la sala.

    occupants: lista de JIDs (numero@im.todus.cu). El creador queda owner.
    """
    occ = [elem("user", content=j) for j in (occupants or [])]
    config = elem("configuration", subels=[elem("roomname", content=roomname),
                                          elem("subject", content=subject)])
    return iq("set", query(C.NS_MUC_CREATE, subels=[config, elem("occupants", subels=occ)]),
              to=C.MUC_DOMAIN)


def iq_group_leave(group_jid: str) -> dict:
    """Salir del grupo (x13 set)."""
    return iq("set", query(C.NS_MUC_DESTROY), to=group_jid)


def iq_group_get_link(group_jid: str) -> dict:
    return iq("get", query(C.NS_MUC_SHARE_LINK), to=group_jid)


def iq_group_create_link(group_jid: str) -> dict:
    """Genera/renueva el enlace de invitación (x14 set)."""
    return iq("set", query(C.NS_MUC_SHARE_LINK), to=group_jid)


def iq_group_info_by_link(share_id: str) -> dict:
    """Info de un grupo por el id de su enlace (td:g:info_by_link)."""
    return iq("get", query(C.NS_GROUP_INFO_BY_LINK, {"share_id": share_id}),
              to=C.MUC_DOMAIN)


def iq_group_join(link_or_id: str) -> dict:
    """Unirse a un grupo por enlace de invitación (td:g:join)."""
    return iq("set", query(C.NS_GROUP_JOIN, {"link": link_or_id}),
              to=f"{link_or_id}@{C.MUC_DOMAIN}")


def iq_group_config(group_jid: str, roomname: Optional[str] = None,
                    subject: Optional[str] = None,
                    custom: Optional[dict] = None) -> dict:
    """Cambiar nombre/asunto/config (x10 set sobre la sala)."""
    attrs = {}
    if roomname is not None:
        attrs["roomname"] = roomname
    if subject is not None:
        attrs["subject"] = subject
    attrs.update(custom or {})
    return iq("set", query(C.NS_MUC_CONFIG, attrs), to=group_jid)


def iq_bind(resource: str, iq_id: Optional[str] = None) -> dict:
    return iq("set", elem("bind", {"xmlns": C.NS_BIND},
                          subels=[elem("re", content=resource)]), iq_id=iq_id)


def presence(priority: int = 1, ptype: str = "available") -> dict:
    return {"n": "p", "a": _attrs({"i": new_id(), "t": ptype}),
            "se": [elem("priority", content=str(priority))], "c": ""}
