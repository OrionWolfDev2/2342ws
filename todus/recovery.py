"""Recuperación de cuentas toDus.

Hallazgos verificados en vivo (2026-12) sobre dónde vive el passwd:

  1. El passwd SOLO lo entrega el servidor en la respuesta de
     users.register (canje del código SMS).
  2. El cliente web conecta con resource = f"{passwd}_web" → el passwd
     viaja dentro del nombre del resource de cada sesión viva.
  3. Por tanto, si conservas un JWT VÁLIDO puedes:
       a) conectar (cualquier resource sirve) y hacer presence probe a tu
          propio bare JID → revela los resources de las demás sesiones;
       b) habilitar carbons y esperar mensajes propios: el from completo
          incluye el resource de la sesión que los envió.
     Con resource "{passwd}_web" → passwd = resource[:-4].
  4. NO funcionan (probado): users.reserve sobre cuenta existente
     (respuesta vacía, dispara SMS), register con código inválido
     ({"error":"sms-code-mismatch"}), users.me.json con el JWT.
  5. Un JWT vencido (24 h) no autentica nada: el WS responde
     <failure><not-authorized/>.

Este módulo automatiza 3a/3b y valida cualquier candidato contra
/v2/auth/token (si el passwd es correcto, devuelve un JWT nuevo).
"""
from __future__ import annotations

import time
from typing import Optional

from . import constants as C
from . import stanzas as st
from .auth import AuthClient, Credentials
from .client import ToDusClient
from .stanzas import parse_attrs

__all__ = ["recover_passwd_from_resources", "probe_own_resources"]


def probe_own_resources(client: ToDusClient, wait: float = 4.0) -> set[str]:
    """Devuelve los resources de las demás sesiones de la cuenta.

    Requiere una conexión viva (client.connect() previo). Usa presence
    probe + carbons. Los resources pueden contener el passwd (patrón
    oficial "{passwd}_web").
    """
    bare = client.creds.jid
    encontrados: set[str] = set()

    def _recolectar(stanza):
        a = parse_attrs(stanza)
        f = a.get("f", "")
        if stanza.get("n") == "m" and f.count("@") and "/" in f:
            encontrados.add(f.split("/", 1)[1])
        elif stanza.get("n") == "p" and f.startswith(client.creds.username):
            if "/" in f:
                encontrados.add(f.split("/", 1)[1])

    client.on("raw", _recolectar)
    try:
        # probe de presencia al propio bare JID
        client.send_stanza(st.elem("p", {"i": st.new_id(), "t": "probe", "o": bare}))
        time.sleep(wait)
    finally:
        if _recolectar in client._handlers.get("raw", []):
            client._handlers["raw"].remove(_recolectar)
    return encontrados


def recover_passwd_from_resources(client: ToDusClient,
                                  auth: Optional[AuthClient] = None,
                                  wait: float = 4.0) -> Optional[str]:
    """Intenta recuperar el passwd permanente desde los resources de otras sesiones.

    Devuelve el passwd validado (el servidor emite un JWT nuevo) o None.
    """
    recursos = probe_own_resources(client, wait)
    auth = auth or client.auth or AuthClient()
    for r in recursos:
        candidato = r[:-4] if r.endswith("_web") else r
        try:
            auth.get_token(client.creds.username, candidato)
            return candidato        # ✓ el servidor lo aceptó
        except Exception:
            continue
    return None
