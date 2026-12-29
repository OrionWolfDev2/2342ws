"""Llamadas toDus: señalización <tcall> + transporte WebRTC/TURN.

Hallazgos verificados (2026-12):
  - La extensión de llamada es <tcall xmlns="tcall:n"> con atributos:
      i  (id de llamada), mi (id de mensaje), st (estado 0..7)
      tu (TURN username), tp (TURN password), ss (STUN servers), ts (TURN servers)
  - El cliente WEB no implementa WebRTC: solo renderiza el evento.
  - Las apps nativas usan WebRTC con ICE restringido a RELAY (solo TURN) usando
    las credenciales tu/tp entregadas en la señalización.
  - Estados observados (mapeo aproximado según clientes abiertos):
      0 idle · 1 calling · 2 incoming · 3 accept · 4 busy · 5 deny · 6 end · 7 time

Este módulo ofrece:
  1) CallManager: eventos de llamada entrante/saliente y envío de estados.
  2) VoiceCall (opcional, requiere `pip install todus-sdk[webrtc]`):
     llamada de audio real entre dos cuentas usando aiortc + TURN de toDus.
     La negociación SDP viaja en mensajes normales del chat (JSON), igual
     que hacen las implementaciones abiertas existentes.
"""
from __future__ import annotations

import json
import time
from typing import Optional

from . import constants as C
from . import stanzas as st
from .client import ToDusClient
from .models import CallEvent, Message
from .stanzas import parse_attrs

__all__ = ["CallManager", "CallError", "VoiceCall"]


class CallError(Exception):
    pass


# Estados de tcall
IDLE, CALLING, INCOMING, ACCEPT, BUSY, DENY, END, TIME = range(8)


class CallManager:
    """Señalización de llamadas sobre <tcall>."""

    def __init__(self, client: ToDusClient):
        self.c = client

    # ── señalización básica ──────────────────────────────────────
    def start_call(self, number: str, mtype: str = C.MSG_CHAT) -> str:
        """Inicia una llamada saliente (st=1). El peer recibe el evento 'call'."""
        to = number if "@" in number else f"{number}@{C.DOMAIN}"
        mid = st.new_id()
        return self.c.send_message(to, " ",
                                   [st.ext_call(CALLING, msg_id=mid),
                                    st.markable()], mtype, wait_ack=False)

    def send_state(self, number: str, state: int, call_id: str = "",
                   msg_id: str = "", mtype: str = C.MSG_CHAT,
                   turn_username: str = "", turn_password: str = "",
                   stun_servers: str = "", turn_servers: str = "") -> str:
        """Envía un estado de llamada (ACCEPT con TURN creds, DENY, END, ...)."""
        to = number if "@" in number else f"{number}@{C.DOMAIN}"
        return self.c.send_message(
            to, " ",
            [st.ext_call(state, call_id, msg_id, turn_username, turn_password,
                         stun_servers, turn_servers), st.markable()],
            mtype, wait_ack=False)

    # ── aceptar/rechazar/colgar ─────────────────────────────────
    def accept(self, number: str, call_id: str, msg_id: str = "",
               turn_username: str = "", turn_password: str = "",
               turn_servers: str = "") -> str:
        """Aceptar llamada entrante; opcionalmente entrega credenciales TURN."""
        return self.send_state(number, ACCEPT, call_id, msg_id,
                               turn_username=turn_username,
                               turn_password=turn_password,
                               turn_servers=turn_servers)

    def deny(self, number: str, call_id: str) -> str:
        return self.send_state(number, DENY, call_id)

    def hangup(self, number: str, call_id: str) -> str:
        return self.send_state(number, END, call_id)

    # ── registro de eventos ─────────────────────────────────────
    def on_incoming(self, fn) -> None:
        """Callback(call: CallEvent, msg: Message) cuando entra una llamada."""
        def _wrap(call_event: CallEvent, msg: Message):
            if call_event.state in (CALLING, INCOMING):
                fn(call_event, msg)
        self.c.on("call", _wrap)


# ═════════════════ VoiceCall con aiortc (opcional) ═════════════════

class VoiceCall:
    """Prototipo de llamada de audio P2P sobre el chat de toDus.

    Usa aiortc con TURN obligatorio (como las apps nativas). La oferta/respuesta
    SDP se intercambia como mensajes de texto JSON con prefijo RTC1:, igual que
    hacen las implementaciones abiertas del protocolo.

        from todus.calls import VoiceCall
        call = VoiceCall(todus, "5312345678")
        call.call()          # lado que llama
        # lado que responde:
        @todus.on("message")
        def _(m):
            if VoiceCall.is_signal(m):
                VoiceCall(todus, m.sender_number).answer(m)

    Requiere: pip install "todus-sdk[webrtc]"
    """

    SIGNAL_PREFIX = "RTC1:"

    def __init__(self, todus: ToDusClient, peer_number: str,
                 turn_user: str = "", turn_password: str = "",
                 turn_uris: Optional[list[str]] = None):
        self.todus = todus
        self.peer = peer_number
        self.turn_user = turn_user
        self.turn_password = turn_password
        self.turn_uris = turn_uris or []
        self._pc = None
        self._pending: list[Message] = []

    # ── señalización por chat ───────────────────────────────────
    @classmethod
    def is_signal(cls, msg: Message) -> bool:
        return (msg.type == C.MSG_CHAT and not msg.attachments
                and msg.body.startswith(cls.SIGNAL_PREFIX))

    def _send_signal(self, obj: dict) -> None:
        self.todus.send_text(self.peer, self.SIGNAL_PREFIX + json.dumps(obj))

    # ── WebRTC ───────────────────────────────────────────────────
    def _build_pc(self):
        try:
            from aiortc import RTCPeerConnection, RTCConfiguration, RTCIceServer
        except ImportError as e:
            raise CallError(
                "aiortc no está instalado. Usa: pip install \"todus-sdk[webrtc]\""
            ) from e
        servers = []
        if self.turn_uris:
            for uri in self.turn_uris:
                servers.append(RTCIceServer(urls=[uri],
                                            username=self.turn_user,
                                            credential=self.turn_password))
        cfg = RTCConfiguration(iceServers=servers)
        pc = RTCPeerConnection(cfg)
        # audio en ambos sentidos
        pc.addTransceiver("audio", direction="sendrecv")
        return pc

    async def _wait_pc_connected(self, pc, timeout: float = 30.0) -> bool:
        import asyncio
        end = time.time() + timeout
        while time.time() < end:
            if pc.connectionState in ("connected", "completed"):
                return True
            if pc.connectionState in ("failed", "closed"):
                return False
            await asyncio.sleep(0.5)
        return False

    def call(self, timeout: float = 30.0) -> bool:
        """Inicia la llamada (bloqueante). Devuelve True si conectó."""
        import asyncio
        from aiortc import RTCSessionDescription

        async def run():
            self._pc = pc = self._build_pc()
            # cola de señales entrantes
            self.todus.on("message", self._collect_signal)
            offer = await pc.createOffer()
            await pc.setLocalDescription(offer)
            self._send_signal({"t": "offer",
                               "sdp": pc.localDescription.sdp,
                               "u": self.turn_user, "p": self.turn_password,
                               "uris": self.turn_uris})
            ok = await self._wait_answer(pc, timeout)
            if not ok:
                self.hangup()
                return False
            return await self._wait_pc_connected(pc, timeout)

        return asyncio.get_event_loop().run_until_complete(run())

    async def _wait_answer(self, pc, timeout: float) -> bool:
        import asyncio
        from aiortc import RTCSessionDescription

        end = time.time() + timeout
        while time.time() < end:
            for m in list(self._pending):
                try:
                    obj = json.loads(m.body[len(self.SIGNAL_PREFIX):])
                except Exception:
                    self._pending.remove(m)
                    continue
                if obj.get("t") == "answer":
                    await pc.setRemoteDescription(
                        RTCSessionDescription(obj["sdp"], "answer"))
                    self._pending.remove(m)
                    return True
                if obj.get("t") == "deny":
                    return False
            await asyncio.sleep(0.3)
        return False

    def _collect_signal(self, msg: Message) -> None:
        if msg.sender_number == self.peer and self.is_signal(msg):
            self._pending.append(msg)

    def answer(self, offer_msg: Message) -> bool:
        """Responde a una oferta recibida (bloqueante)."""
        import asyncio
        from aiortc import RTCSessionDescription

        obj = json.loads(offer_msg.body[len(self.SIGNAL_PREFIX):])
        self.turn_user = obj.get("u", "")
        self.turn_password = obj.get("p", "")
        self.turn_uris = obj.get("uris", [])

        async def run():
            self._pc = pc = self._build_pc()
            await pc.setRemoteDescription(
                RTCSessionDescription(obj["sdp"], "offer"))
            answer = await pc.createAnswer()
            await pc.setLocalDescription(answer)
            self._send_signal({"t": "answer", "sdp": pc.localDescription.sdp})
            return await self._wait_pc_connected(pc, 30.0)

        return asyncio.get_event_loop().run_until_complete(run())

    def hangup(self) -> None:
        if self._pc:
            import asyncio
            asyncio.get_event_loop().run_until_complete(self._pc.close())
            self._pc = None
