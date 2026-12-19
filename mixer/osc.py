"""Minimal OSC 1.0 message encoding and decoding.

The X32 speaks plain OSC over UDP. It only uses int32 ("i"), float32 ("f"),
string ("s") and blob ("b") arguments, so this module supports exactly those.
Keeping our own small codec means the client and the simulated console share
one well-tested implementation.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

OscArg = int | float | str | bytes


class OscError(ValueError):
    """Raised when a packet is not a valid OSC message."""


@dataclass(frozen=True)
class OscMessage:
    address: str
    args: tuple[OscArg, ...] = field(default_factory=tuple)


def _pad(data: bytes) -> bytes:
    """Pad to a multiple of four bytes, as OSC requires."""
    return data + b"\x00" * (-len(data) % 4)


def _encode_string(text: str) -> bytes:
    return _pad(text.encode("utf-8") + b"\x00")


def encode(address: str, *args: OscArg) -> bytes:
    """Encode one OSC message."""
    if not address.startswith("/"):
        raise OscError(f"OSC address must start with '/': {address!r}")

    tags = ","
    payload = b""
    for arg in args:
        if isinstance(arg, bool):
            raise OscError("OSC booleans are not used by the X32; send 0 or 1")
        if isinstance(arg, int):
            tags += "i"
            payload += struct.pack(">i", arg)
        elif isinstance(arg, float):
            tags += "f"
            payload += struct.pack(">f", arg)
        elif isinstance(arg, str):
            tags += "s"
            payload += _encode_string(arg)
        elif isinstance(arg, (bytes, bytearray)):
            tags += "b"
            payload += struct.pack(">i", len(arg)) + _pad(bytes(arg))
        else:
            raise OscError(f"Unsupported OSC argument type: {type(arg).__name__}")

    return _encode_string(address) + _encode_string(tags) + payload


def _read_string(data: bytes, offset: int) -> tuple[str, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        raise OscError("Unterminated OSC string")
    text = data[offset:end].decode("utf-8", errors="replace")
    offset = end + 1
    offset += -offset % 4
    return text, offset


def decode(data: bytes) -> OscMessage:
    """Decode one OSC message. Bundles are not used by the X32."""
    if not data.startswith(b"/"):
        raise OscError("Not an OSC message")

    address, offset = _read_string(data, 0)
    if offset >= len(data):
        return OscMessage(address)

    tags, offset = _read_string(data, offset)
    if not tags.startswith(","):
        raise OscError("Missing OSC type tag string")

    args: list[OscArg] = []
    try:
        for tag in tags[1:]:
            if tag == "i":
                args.append(struct.unpack_from(">i", data, offset)[0])
                offset += 4
            elif tag == "f":
                args.append(struct.unpack_from(">f", data, offset)[0])
                offset += 4
            elif tag == "s":
                text, offset = _read_string(data, offset)
                args.append(text)
            elif tag == "b":
                size = struct.unpack_from(">i", data, offset)[0]
                offset += 4
                args.append(bytes(data[offset:offset + size]))
                offset += size + (-size % 4)
            else:
                raise OscError(f"Unsupported OSC type tag {tag!r}")
    except struct.error as error:
        raise OscError("Truncated OSC message") from error

    return OscMessage(address, tuple(args))
