"""todus-sdk — SDK no oficial de toDus (Cuba).

Mensajería XMPP-JSON, grupos MUC-Light, medios S3 (enlaces de descarga),
contactos y señalización de llamadas WebRTC/TURN.

    from todus import ToDus

    todus = ToDus("credenciales.json")
    todus.connect()
    todus.send_text("5312345678", "hola desde el SDK")

    grupo = todus.groups.create("Mi grupo", member_numbers=["5312345678"])
    todus.groups.send_text(grupo, "hola grupo")
    todus.groups.send_image(grupo, "foto.png")

    link = todus.media.get_download_link(url_media)   # enlace S3 autorizado
"""
from . import constants
from .auth import AuthClient, Credentials, ToDusAuthError
from .client import ToDus, ToDusClient
from .constants import *          # noqa: F401,F403 — re-exporta constantes útiles
from .groups import GroupError, GroupManager
from .media import MediaError, MediaManager
from .models import (Attachment, CallEvent, GroupInfo, Message, Profile,
                     Reaction, parse_group_info_b64)
from .recovery import recover_passwd_from_resources, probe_own_resources
from .stanzas import (elem, message, new_id, parse_attrs, sub_elem, sub_elems)

__version__ = "1.0.0"

__all__ = [
    "ToDus", "ToDusClient", "AuthClient", "Credentials", "ToDusAuthError",
    "MediaManager", "MediaError", "GroupManager", "GroupError",
    "Message", "Attachment", "CallEvent", "GroupInfo", "Profile", "Reaction",
    "parse_group_info_b64", "constants",
    "recover_passwd_from_resources", "probe_own_resources",
    "elem", "message", "new_id", "parse_attrs", "sub_elem", "sub_elems",
]
