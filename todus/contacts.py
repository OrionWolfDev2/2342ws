"""Contactos / roster de toDus."""
from __future__ import annotations

from typing import Optional

from . import constants as C
from . import stanzas as st
from .client import ToDusClient
from .models import Profile, parse_profile
from .stanzas import parse_attrs, sub_elem

__all__ = ["ContactManager"]


class ContactManager:
    def __init__(self, client: ToDusClient):
        self.c = client

    def get_profiles(self, numbers: list[str]) -> list[Profile]:
        """Info de usuarios por número (alias, foto, toDus ID...)."""
        r = self.c.send_iq(st.iq_users_getinfo(numbers))
        if not r:
            return []
        out = []
        for q in r.get("se", []):
            if q.get("n") == "query":
                for u in q.get("se", []):
                    if u.get("n") == "user":
                        out.append(parse_profile(u))
        return out

    def get_profile(self, number: str) -> Optional[Profile]:
        ps = self.get_profiles([number])
        return ps[0] if ps else None

    def list_contacts(self, limit: int = 50, offset: int = 0) -> list[dict]:
        """Agenda guardada en el servidor (sync web): [{phone, alias}]."""
        r = self.c.send_iq(st.iq_roster_list(limit, offset))
        if not r:
            return []
        out = []
        for q in r.get("se", []):
            if q.get("n") == "query":
                for ct in q.get("se", []):
                    if ct.get("n") == "contact":
                        out.append(parse_attrs(ct))
        return out

    def add_contacts(self, contacts: list[tuple[str, str]]) -> bool:
        """Registra contactos [(telefono, alias)] en la agenda del servidor."""
        r = self.c.send_iq(st.iq_roster_add(contacts))
        return bool(r and parse_attrs(r).get("t") != "error")

    def delete_contacts(self, phones: list[str]) -> bool:
        r = self.c.send_iq(st.iq_roster_delete(phones))
        return bool(r and parse_attrs(r).get("t") != "error")

    def roster_hash(self) -> str:
        """Hash de la agenda (para detectar cambios sin descargarla)."""
        r = self.c.send_iq(st.iq_roster_hash())
        if not r:
            return ""
        q = sub_elem(r, "query")
        return parse_attrs(q or {}).get("hash", "")
