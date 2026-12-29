"""Constantes del protocolo toDus.

Derivado de ingeniería inversa pasiva del cliente web (web.todus.cu) y
verificado en vivo contra los servidores oficiales (2026-12).
"""
from __future__ import annotations

# ── Servidores ──────────────────────────────────────────────────────────
AUTH_BASE = "https://auth.todus.cu"
WS_URL = "wss://ws.todus.cu/ws"
S3_BASE = "https://s3.todus.cu"
MAPS_URL = "https://map.todus.cu/styles/basic-preview/static"

DOMAIN = "im.todus.cu"
MUC_DOMAIN = "muclight.im.todus.cu"
CHANNELS_DOMAIN = "ch.im.todus.cu"

AUTH_VERSION = "21846"          # Version del ProtoUserAuthTokenRequest
MAX_MSG_TEXT_SIZE = 4000        # límite del servidor para <b>

# ── Stanzas JSON ────────────────────────────────────────────────────────
# Formato: {"n": nombre, "a": [{"an","av"}...], "se": [...], "c": texto}

# tipos de mensaje (attr t de <m>)
MSG_CHAT = "c"        # 1:1
MSG_GROUPCHAT = "gc"  # grupo MUC-Light
MSG_NORMAL = "n"      # sin tipo explícito
MSG_HEADLINE = "hl"

# namespaces cortos (map server-side del XMPP original)
NS_BIND = "x4"
NS_SESSION = "x5"
NS_MARKERS = "x8"            # <k/> <rd/> <dd/>
NS_MUC_CONFIG = "x10"        # crear/config MUC-Light (por mensaje) / notificaciones
NS_MUC_AFFILIATIONS = "x11"  # miembros / afiliaciones
NS_MUC_DESTROY = "x13"       # salir del grupo
NS_MUC_SHARE_LINK = "x14"    # enlace de invitación
NS_MUC_CREATE = "x16"        # crear grupo (IQ set al servicio)
NS_CHATSTATE = "uc1"         # <csc/> <csp/> <csa/> <csi/> <csg/>

# IQ de toDus
NS_OFFLINE = "t:offline"
NS_OFFLINE_DEL = "t:offline:del"
NS_PURL = "todus:purl"             # URL de subida S3
NS_GURL = "todus:gurl"             # URL de descarga autorizada
NS_USERS_GETINFO = "todus:users:getinfo"
NS_ROSTER_LIST = "todus:roster:web:list:2"
NS_ROSTER_UPDATE = "todus:roster:web:update"
NS_ROSTER_DELETE = "todus:roster:web:delete"
NS_ROSTER_HASH = "todus:roster:hash"
NS_MY_MUCS = "todus:muclight:my_mucs:2"
NS_GROUP_INFO_BY_ID = "td:g:info_by_id"
NS_GROUP_INFO_BY_LINK = "td:g:info_by_link"
NS_GROUP_JOIN = "td:g:join"
NS_GROUP_ADD_OCCUPANT = "td:g:add_occupant"
NS_GROUP_PROMOTE = "td:g:promote"
NS_GROUP_DEMOTE = "td:g:demote"

# extensiones de mensaje (xmlns)
NS_IMAGE = "image:n"
NS_GIF = "gif:n"
NS_AUDIO = "audio:n"
NS_VIDEO = "video:n"
NS_VOICE = "voice:n"
NS_FILE = "file:n"
NS_STICKER = "sticker:n"
NS_CONTACT = "contact:n"
NS_LOCATION = "location:n"
NS_EVENT = "event:n"
NS_REACTION = "reaction:n"
NS_MENTION = "mention:n"
NS_EDITED = "edited:n"
NS_DELETED = "deleted:n"
NS_LIVE_LOCATION = "statusexistence:n"
NS_LINKINFO = "linkInfo:n"
NS_BUTTON = "button:n"
NS_CALL = "tcall:n"             # llamadas (con TURN tu/tp/ss/ts)
NS_STREAMVIDEO = "streamvideo:n"
NS_FORWARDED = "urn:xmpp:forward:0"
NS_DELAY = "urn:xmpp:delay"

# ── Medios (attr type de todus:purl) ────────────────────────────────────
MEDIA_FILE = 0
MEDIA_VOICE = 1
MEDIA_AUDIO = 2
MEDIA_VIDEO = 3
MEDIA_PICTURE = 4
MEDIA_PROFILE = 5

# ── Tipos de adjunto reconocibles en un mensaje recibido ────────────────
ATTACH_IMAGE = "image"
ATTACH_GIF = "gif"
ATTACH_AUDIO = "audio"
ATTACH_VIDEO = "video"
ATTACH_VOICE = "voice"
ATTACH_FILE = "file"
ATTACH_STICKER = "sticker"
ATTACH_CONTACT = "contact"
ATTACH_LOCATION = "location"
ATTACH_EVENT = "event"
ATTACH_REACTION = "reaction"
ATTACH_CALL = "tcall"
ATTACH_STREAMVIDEO = "streamvideo"

# ── Estados de llamada (attr st de tcall) — según cliente Android ──────
CALL_IDLE = 0        # en reposo
CALL_CALLING = 1     # saliente sonando
CALL_INCOMING = 2    # entrante sonando
CALL_ACCEPT = 3      # aceptada (el receptor manda TURN creds al aceptar)
CALL_BUSY = 4        # ocupado
CALL_DENY = 5        # rechazada
CALL_END = 6         # terminada
CALL_TIME = 7        # duración (con el tiempo en el id)

# ── HTTP ────────────────────────────────────────────────────────────────
UA_TODUS = "ToDus-Web 1.0"      # header User-Agent-toDus para S3
