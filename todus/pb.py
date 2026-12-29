"""Codec protobuf mínimo (wire format) para la API de autenticación de toDus.

Sin dependencias externas. Los mensajes protobuf usados por auth.todus.cu son
planos (solo campos 1..3, wire types 0 y 2), así que este subconjunto basta.
"""
from __future__ import annotations

import struct

__all__ = [
    "encode_varint", "decode_varint", "encode_field", "encode_string",
    "encode_int64", "encode_bool", "decode_message", "try_utf8", "pretty",
]


def encode_varint(n: int) -> bytes:
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])


def decode_varint(data: bytes, pos: int) -> tuple[int, int]:
    result, shift = 0, 0
    while True:
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7


def encode_field(field_number: int, wire_type: int, payload: bytes) -> bytes:
    tag = (field_number << 3) | wire_type
    return encode_varint(tag) + payload


def encode_string(field_number: int, s: str | None) -> bytes:
    if s is None:
        s = ""
    b = s.encode("utf-8")
    return encode_field(field_number, 2, encode_varint(len(b)) + b)


def encode_int64(field_number: int, n: int) -> bytes:
    return encode_field(field_number, 0, encode_varint(n))


def encode_bool(field_number: int, v: bool) -> bytes:
    return encode_field(field_number, 0, encode_varint(1 if v else 0))


def decode_message(data: bytes) -> dict[int, list]:
    """Decodifica un mensaje protobuf plano a dict {numero_de_campo: [valores]}."""
    fields: dict[int, list] = {}
    pos = 0
    while pos < len(data):
        tag, pos = decode_varint(data, pos)
        field_number, wire_type = tag >> 3, tag & 0x07
        if wire_type == 0:
            val, pos = decode_varint(data, pos)
        elif wire_type == 1:
            val, pos = data[pos:pos + 8], pos + 8
        elif wire_type == 2:
            ln, pos = decode_varint(data, pos)
            val, pos = data[pos:pos + ln], pos + ln
        elif wire_type == 5:
            val, pos = data[pos:pos + 4], pos + 4
        else:
            raise ValueError(f"wire_type desconocido: {wire_type}")
        fields.setdefault(field_number, []).append(val)
    return fields


def try_utf8(b: bytes):
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b


def pretty(data: bytes, depth: int = 0) -> str:
    """Pretty-print de un mensaje protobuf con indentación."""
    lines = []
    for fn, vals in sorted(decode_message(data).items()):
        for v in vals:
            if isinstance(v, bytes):
                try:
                    nested = decode_message(v)
                    if nested:
                        lines.append("  " * depth + f"{fn}:")
                        lines.append("  " * depth + pretty(v, depth + 1))
                        continue
                except Exception:
                    pass
                lines.append("  " * depth + f'{fn}: "{try_utf8(v)}"')
            else:
                lines.append("  " * depth + f"{fn}: {v}")
    return "\n".join(lines)
