"""Cliente de mensajería toDus sobre WebSocket (XMPP-JSON).

Síncrono y basado en hilos: un hilo lee el WebSocket y despacha eventos;
las IQ se resuelven con futures por id de stanza.

    from todus import ToDus, Credentials

    todus = ToDus("credenciales.json")
    todus.connect()
    todus.send_text("5312345678", "hola")
"""
from __future__ import annotations

import base64
import json
import logging
import threading
import time
import uuid
from typing import Any, Callable, Optional, Union

import websocket

from . import constants as C
from . import stanzas as st
from .auth import AuthClient, Credentials
from .models import Message, decode_message
from .stanzas import parse_attrs, sub_elem

log = logging.getLogger("todus")

__all__ = ["ToDus", "ToDusClient"]


class _IQFuture:
    def __init__(self):
        self.event = threading.Event()
        self.stanza: Optional[dict] = None

    def set(self, stanza: dict) -> None:
        self.stanza = stanza
        self.event.set()

    def wait(self, timeout: float) -> Optional[dict]:
        return self.stanza if self.event.wait(timeout) else None


class ToDusClient:
    """Conexión WebSocket a ws.todus.cu con API síncrona."""

    def __init__(self, creds: Credentials, resource: Optional[str] = None,
                 auth: Optional[AuthClient] = None,
                 ping_interval: float = 25.0,
                 auto_offline_del: bool = True,
                 log_traffic: Optional[str] = None):
        self.creds = creds
        self.resource = resource or f"{creds.passwd}_web"
        self.auth = auth or AuthClient()
        self.ping_interval = ping_interval
        self.auto_offline_del = auto_offline_del

        self.ws: Optional[websocket.WebSocketApp] = None
        self.jid: Optional[str] = None               # JID completo tras bind
        self._authed = False
        self._connected = threading.Event()
        self._presence_ok = threading.Event()

        self._iq_waiters: dict[str, _IQFuture] = {}
        self._msg_waiters: dict[str, threading.Event] = {}   # msg_id -> tdack
        self._offline_ids: list[str] = []
        self._offline_ids_lock = threading.Lock()

        self._handlers: dict[str, list[Callable]] = {}
        self._log_traffic = None
        if log_traffic:
            self._log_traffic = open(log_traffic, "a", buffering=1)
        self._stop = threading.Event()

    # ══════════════════════ eventos ═══════════════════════════
    def on(self, event: str, fn: Callable) -> None:
        """Suscribe un callback: message | typing | marker | call | group_event |
        presence | iq | sent | raw | disconnected."""
        self._handlers.setdefault(event, []).append(fn)

    def _emit(self, event: str, *args) -> None:
        for fn in self._handlers.get(event, []):
            try:
                fn(*args)
            except Exception:
                log.exception("error en handler %r", event)

    # ══════════════════════ conexión ══════════════════════════
    def connect(self, timeout: float = 15.0) -> bool:
        """Conecta, autentica (renovando token si hace falta) y abre presencia."""
        if not self.creds.token_valid:
            self.auth.login(self.creds)
        self._stop.clear()
        self._connected.clear()
        self._presence_ok.clear()
        self.ws = websocket.WebSocketApp(
            C.WS_URL,
            on_open=lambda ws: self._on_open(),
            on_message=lambda ws, data: self._on_message(data),
            on_error=lambda ws, e: self._on_error(e),
            on_close=lambda ws, code, msg: self._on_close(code, msg),
        )
        threading.Thread(target=self.ws.run_forever,
                         kwargs={"ping_interval": 0}, daemon=True).start()
        if not self._presence_ok.wait(timeout):
            raise ConnectionError("no se pudo completar el handshake/presencia")
        self._start_ping()
        return True

    def close(self) -> None:
        self._stop.set()
        if self.ws:
            self.ws.close()
        if self._log_traffic:
            self._log_traffic.close()

    def _start_ping(self) -> None:
        def loop():
            while not self._stop.is_set():
                time.sleep(self.ping_interval)
                try:
                    self.send_iq(st.iq_offline())
                except Exception:
                    return
        if self.ping_interval and not self._stop.is_set():
            threading.Thread(target=loop, daemon=True).start()

    # ══════════════════════ envío de stanzas ══════════════════
    def _send_obj(self, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        if self._log_traffic:
            self._log_traffic.write(">>> " + data + "\n")
        self.ws.send(data)

    def send_stanza(self, stanza: dict) -> None:
        self._send_obj(stanza)

    def send_iq(self, stanza: dict, timeout: float = 10.0) -> Optional[dict]:
        """Envía una IQ y espera su resultado (matching por atributo i)."""
        iq_id = next((x["av"] for x in stanza["a"] if x["an"] == "i"), None)
        fut = _IQFuture()
        self._iq_waiters[iq_id] = fut
        try:
            self._send_obj(stanza)
            return fut.wait(timeout)
        finally:
            self._iq_waiters.pop(iq_id, None)

    def send_message(self, to: str, body: str = " ",
                     extensions: Optional[list[dict]] = None,
                     mtype: str = C.MSG_CHAT,
                     wait_ack: bool = True, timeout: float = 10.0) -> str:
        """Envía un <m> y devuelve su msg_id. wait_ack: espera el tdack."""
        number = to.split("@")[0]
        if "@" not in to:
            to = f"{to}@{C.MUC_DOMAIN if mtype == C.MSG_GROUPCHAT else C.DOMAIN}"
        msg = st.message(to, body, extensions, mtype)
        msg_id = parse_attrs(msg)["i"]
        if wait_ack:
            ev = threading.Event()
            self._msg_waiters[msg_id] = ev
            try:
                self._send_obj(msg)
                if not ev.wait(timeout):
                    raise TimeoutError(f"sin tdack para {msg_id} (a {number})")
            finally:
                self._msg_waiters.pop(msg_id, None)
        else:
            self._send_obj(msg)
        return msg_id

    # ══════════════════════ recepción ══════════════════════════
    def _on_open(self) -> None:
        self._connected.set()

    def _on_error(self, e) -> None:
        log.error("WS: %s", e)
        self._emit("error", e)

    def _on_close(self, code, msg) -> None:
        self._emit("disconnected", code, msg)

    def _on_message(self, data: str) -> None:
        if self._log_traffic:
            self._log_traffic.write("<<< " + data[:4000] + "\n")
        try:
            stanza = json.loads(data)
        except Exception:
            return
        self._emit("raw", stanza)
        n = stanza.get("n", "")
        a = parse_attrs(stanza)

        if n == "ok":
            self._authed = True
            self._send_obj({"n": "stream:stream", "c": "", "se": [], "a": [
                {"an": "o", "av": C.DOMAIN}, {"an": "v", "av": "1.0"},
                {"an": "xmlns", "av": "jc"}, {"an": "xmlns:stream", "av": "x1"}]})

        elif n == "stream:features":
            if not self._authed:
                creds_b64 = base64.b64encode(
                    f"\0{self.creds.username}\0{self.creds.token}".encode()).decode()
                self._send_obj({"n": "ah", "c": creds_b64, "se": [], "a": [
                    {"an": "xmlns", "av": "ah:ns"}, {"an": "e", "av": "PLAIN"}]})
            elif not self.jid:
                self._send_obj(st.iq_bind(self.resource))

        elif n == "iq":
            self._on_iq(stanza, a)

        elif n == "m":
            self._on_message_stanza(stanza, a)

        elif n == "p":
            self._presence_ok.set()
            self._emit("presence", a, stanza)

        elif n == "tdack":
            ev = self._msg_waiters.get(a.get("mi"))
            if ev:
                ev.set()
            self._emit("sent", a.get("mi"))

        elif n == "stream:error":
            log.error("stream:error %s", stanza)
            self._emit("error", stanza)

    def _on_iq(self, stanza: dict, a: dict) -> None:
        if a.get("t") == "result":
            fut = self._iq_waiters.get(a.get("i"))
            if fut:
                fut.set(stanza)
            # resultado del bind → presencia inicial
            for se in stanza.get("se", []):
                if se.get("n") == "b1":
                    for s2 in se.get("se", []):
                        if s2.get("n") == "jid":
                            self.jid = s2.get("c", "")
                    self._send_obj(st.presence())
        self._emit("iq", stanza, a)

    def _on_message_stanza(self, stanza: dict, a: dict) -> None:
        msg = decode_message(stanza)
        # marcadores k/rd/dd → evento marker
        for se in stanza.get("se", []):
            ns = parse_attrs(se).get("xmlns", "")
            if ns == C.NS_MARKERS:
                kind = se.get("n")           # k | rd | dd
                ref = parse_attrs(se).get("i", "")
                self._emit("marker", kind, ref, msg)
        if msg.typing:
            self._emit("typing", msg)
        if msg.call:
            self._emit("call", msg.call, msg)
        # eventos de grupo (x/x11 afiliaciones, x/x10 config)
        if msg.is_group and not msg.attachments and not msg.body.strip():
            for se in stanza.get("se", []):
                if se.get("n") == "x":
                    self._emit("group_event", se, msg)
        # cola offline
        if msg.offline_ts and self.auto_offline_del:
            with self._offline_ids_lock:
                self._offline_ids.append(msg.id)
        if not (msg.from_jid.startswith(self.creds.username)
                and not msg.body.strip() and not msg.attachments):
            # no emitir el eco vacío de carbons propios
            self._emit("message", msg)

    # ══════════════════════ cola offline ═══════════════════════
    def confirm_offline_received(self) -> bool:
        """Borra del servidor los mensajes offline ya entregados (t:offline:del)."""
        with self._offline_ids_lock:
            ids, self._offline_ids = self._offline_ids, []
        if not ids:
            return False
        r = self.send_iq(st.iq_offline_del(ids))
        return bool(r and parse_attrs(r).get("t") != "error")


class ToDus(ToDusClient):
    """Cliente de alto nivel: mensajería + medios + grupos + contactos + llamadas."""

    def __init__(self, credentials: Union[str, dict, Credentials],
                 resource: Optional[str] = None, **kwargs):
        if isinstance(credentials, str):
            credentials = Credentials.load(credentials)
        elif isinstance(credentials, dict):
            credentials = Credentials.from_dict(credentials)
        super().__init__(credentials, resource=resource, **kwargs)
        # managers
        from .media import MediaManager
        from .groups import GroupManager
        from .contacts import ContactManager
        from .calls import CallManager
        self.media = MediaManager(self)
        self.groups = GroupManager(self)
        self.contacts = ContactManager(self)
        self.calls = CallManager(self)

    # ── atajos de mensajería ────────────────────────────────────
    def send_text(self, to: str, text: str, reply_to: Optional[Message] = None,
                  mentions: Optional[list[dict]] = None) -> str:
        exts = [st.markable()]
        if reply_to is not None:
            exts.append(st.ext_forwarded(reply_to.raw, reply_to.offline_ts))
        for m in mentions or []:
            exts.append(st.ext_mention(m["offset"], m["length"], m["user_id"]))
        return self.send_message(to, text, exts)

    def send_typing(self, to: str, active: bool = True) -> None:
        self._send_obj(st.typing_composing(to) if active else st.typing_paused(to))

    def send_marker(self, to: str, msg_id: str,
                    kind: str = "rd") -> None:
        """rd = recibido; dd = mostrado."""
        to = to if "@" in to else f"{to}@{C.DOMAIN}"
        self.send_message(to, " ", [st.marker(kind, msg_id)])

    def edit_message(self, to: str, msg_id: str, new_text: str) -> str:
        return self.send_message(to, new_text,
                                 [st.ext_edited(st.new_id(), msg_id), st.markable()])

    def delete_message(self, to: str, msg_id: str) -> str:
        return self.send_message(to, " ",
                                 [st.ext_deleted(st.new_id(), msg_id), st.markable()])

    def react(self, to: str, msg_id: str, emoji: str) -> str:
        return self.send_message(to, " ",
                                 [st.ext_reaction(msg_id, emoji, int(time.time()))])

    # ── atajos de medios (delegan en MediaManager) ──────────────
    def send_image(self, to: str, path: str, caption: str = "",
                   width: int = 0, height: int = 0) -> str:
        return self.media.send_image(to, path, caption, width, height)

    def send_file(self, to: str, path: str, caption: str = "") -> str:
        return self.media.send_file(to, path, caption)

    def send_voice(self, to: str, path: str, duration: int,
                   wave_sample: str = "") -> str:
        return self.media.send_voice(to, path, duration, wave_sample)

    def send_video(self, to: str, path: str, duration: int = 0,
                   width: int = 0, height: int = 0, caption: str = "") -> str:
        return self.media.send_video(to, path, duration, width, height, caption)

    def send_audio(self, to: str, path: str, duration: int = 0,
                   caption: str = "") -> str:
        return self.media.send_audio(to, path, duration, caption)

    def send_contact(self, to: str, name: str, number: str) -> str:
        return self.send_message(to, " ", [st.ext_contact(name, number)])

    def send_location(self, to: str, lat: float, lon: float,
                      zoom: float = 11.0, text: str = "") -> str:
        return self.send_message(to, " ", [st.ext_location(lat, lon, zoom, text)])

    def send_sticker(self, to: str, name: str, folder: str,
                     hash_: str = "", json_: str = "") -> str:
        return self.send_message(to, " ", [st.ext_sticker(name, folder,
                                                          hash_=hash_, json_=json_)])

    # ── info de usuarios ────────────────────────────────────────
    def get_profiles(self, numbers: list[str]) -> list:
        return self.contacts.get_profiles(numbers)

    def get_profile(self, number: str):
        return self.contacts.get_profile(number)
