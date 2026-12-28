"""Чытанне радкоў #US з лакальнай зборкі Mono без запуску ці змены яе кода."""
from __future__ import annotations

import struct
from collections.abc import Iterator


def user_strings(data: bytes) -> Iterator[str]:
    """Радкі UTF-16LE з кучы #US (ECMA-335, II.24.2.6)."""
    base = data.find(b"BSJB")
    if base < 0 or base + 16 > len(data):
        raise ValueError("Няма загалоўка метаданых Mono")
    version_size, = struct.unpack_from("<I", data, base + 12)
    pos = base + 16 + version_size
    if pos + 4 > len(data):
        raise ValueError("Абарваны загаловак Mono")
    streams, = struct.unpack_from("<H", data, pos + 2)
    pos += 4
    for _ in range(streams):
        if pos + 8 > len(data):
            raise ValueError("Абарваны загаловак патоку Mono")
        offset, size = struct.unpack_from("<II", data, pos)
        pos += 8
        end = data.index(b"\0", pos, pos + 32)
        if data[pos:end] == b"#US":
            break
        pos = (end + 4) & ~3
    else:
        raise ValueError("У зборцы Mono няма патоку #US")

    pos = base + offset + 1  # першы байт зарэзерваваны
    end = base + offset + size
    if end > len(data):
        raise ValueError("Абарваны паток #US")
    while pos < end:
        lead = data[pos]
        pos += 1
        if not lead:  # выраўноўванне
            continue
        if lead < 0x80:
            length = lead
        elif lead < 0xc0 and pos < end:
            length = (lead & 0x3f) << 8 | data[pos]
            pos += 1
        elif 0xc0 <= lead < 0xe0 and pos + 3 <= end:
            length = (lead & 0x1f) << 24 | int.from_bytes(data[pos:pos + 3], "big")
            pos += 3
        else:
            raise ValueError("Няправільная даўжыня ў #US")
        if length % 2 == 0 or pos + length > end:
            raise ValueError("Пашкоджаны радок у #US")
        # Апошні байт — службовая пазнака, не частка тэксту.
        yield data[pos:pos + length - 1].decode("utf-16-le", errors="replace")
        pos += length
