"""jpeg.py -- a JPEG reader faithful to what S-Boot's parser actually consumes.

Not a general decoder. It reads exactly the structure that `jpeg_parse`
(0x23E146DC) walks, so a forged logo can be checked before it goes anywhere near
a device:

  * SOI          0xFF 0xD8                         <- the two bytes it checks
  * APP0         0xFF 0xE0  length "JFIF\\0" ...
  * DQT/ DHT     0xFF 0xDB / 0xFF 0xC4  (the tables the decoder needs)
  * SOF0/SOF2    0xFF 0xC0 / 0xFF 0xC2  width, height, component count
  * SOS          0xFF 0xDA  the entropy-coded data follows
  * EOI          0xFF 0xD9

The point is `structure()`: it returns the facts that decide whether a forged
image will be accepted -- dimensions, the marker order, where the entropy data
starts -- and refuses to guess about anything it does not recognise.

The calibration of the forged block is NOT done here (it needs S-Boot's decoder
in Unicorn). This module exists so that the *inputs* to that calibration are
correct and checkable, which is the part that can be done without hardware.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass


class JpegError(ValueError):
    """The image is not something S-Boot's parser would accept."""


@dataclass
class Segment:
    marker: int
    offset: int          # offset of the 0xFF byte
    length: int          # segment length as stored (includes the 2 length bytes)
    payload: bytes


@dataclass
class Structure:
    width: int
    height: int
    components: int
    precision: int
    progressive: bool
    quant_tables: int
    huffman_tables: int
    app0_jfif: bool
    scan_offset: int
    entropy_length: int
    segments: list[Segment]
    trailing_bytes: int

    def describe(self) -> str:
        lines = [
            f"dims           {self.width} x {self.height}",
            f"components     {self.components}   precision {self.precision} bit",
            f"encoding       {'progressive' if self.progressive else 'baseline'}",
            f"quant tables   {self.quant_tables}",
            f"huffman tables {self.huffman_tables}",
            f"JFIF APP0      {'yes' if self.app0_jfif else 'no'}",
            f"scan data      starts at 0x{self.scan_offset:x}, {self.entropy_length} bytes",
            f"after EOI      {self.trailing_bytes} bytes",
        ]
        order = " ".join(f"{s.marker:02X}" for s in self.segments[:10])
        lines.append(f"marker order   FF {order}")
        return "\n".join(lines)


SOI, EOI, SOS = 0xD8, 0xD9, 0xDA
APP0, DQT, DHT = 0xE0, 0xDB, 0xC4
SOF0, SOF2 = 0xC0, 0xC2


def _u16(data: bytes, offset: int) -> int:
    if offset + 2 > len(data):
        raise JpegError(f"truncated at {offset:#x}")
    return struct.unpack_from(">H", data, offset)[0]


def structure(data: bytes) -> Structure:
    """Walk the marker chain the way S-Boot's parser does."""
    if len(data) < 4:
        raise JpegError("file too short to be an image")

    # The exact check jpeg_parse performs first.
    if data[0] != 0xFF or data[1] != SOI:
        raise JpegError(
            f"first bytes are {data[0]:#04x} {data[1]:#04x}; "
            f"jpeg_parse requires 0xff 0xd8"
        )

    segments: list[Segment] = []
    width = height = components = precision = 0
    progressive = False
    quant = huff = 0
    app0_jfif = False
    scan_offset = 0

    pos = 2
    while pos < len(data):
        if data[pos] != 0xFF:
            # Fill bytes are allowed; anything else means we were not where we
            # thought. Refuse rather than resynchronise and invent an answer.
            raise JpegError(
                f"expected a marker at {pos:#x}, found {data[pos]:#04x}"
            )
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            raise JpegError("file ends inside a marker")
        marker = data[pos]
        pos += 1

        if marker == EOI:
            segments.append(Segment(marker, pos - 2, 0, b""))
            trailing = len(data) - pos
            if height == 0 or width == 0:
                raise JpegError("frame header missing before EOI")
            return Structure(
                width, height, components, precision, progressive,
                quant, huff, app0_jfif, scan_offset,
                pos - 2 - scan_offset, segments, trailing,
            )

        if marker in (0x01,) or 0xD0 <= marker <= 0xD7:
            segments.append(Segment(marker, pos - 2, 0, b""))
            continue

        length = _u16(data, pos)
        if length < 2:
            raise JpegError(f"segment {marker:02X} at {pos - 2:#x} has length {length}")
        payload = data[pos + 2: pos + length]
        if len(payload) != length - 2:
            raise JpegError(f"segment {marker:02X} at {pos - 2:#x} runs past EOF")
        segments.append(Segment(marker, pos - 2, length, payload))

        if marker == APP0 and payload[:4] == b"JFIF":
            app0_jfif = True
        elif marker == DQT:
            quant += 1
        elif marker == DHT:
            huff += 1
        elif marker in (SOF0, SOF2):
            if len(payload) < 6:
                raise JpegError("frame header too short")
            precision = payload[0]
            height = struct.unpack_from(">H", payload, 1)[0]
            width = struct.unpack_from(">H", payload, 3)[0]
            components = payload[5]
            progressive = marker == SOF2
            if width == 0 or height == 0:
                raise JpegError(f"degenerate dimensions {width}x{height}")
            if components not in (1, 3, 4):
                raise JpegError(f"unsupported component count {components}")
        elif marker == SOS:
            if height == 0:
                raise JpegError("scan starts before any frame header")
            scan_offset = pos + length
            # Entropy-coded data runs until a marker that is not a stuffed
            # 0xFF00 and not a restart.
            i = scan_offset
            while i < len(data) - 1:
                if data[i] == 0xFF:
                    nxt = data[i + 1]
                    if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                        i += 2
                        continue
                    break
                i += 1
            segments[-1] = Segment(marker, pos - 2, length, payload)
            trailing = len(data) - i
            return Structure(
                width, height, components, precision, progressive,
                quant, huff, app0_jfif, scan_offset,
                i - scan_offset, segments, max(0, trailing - 2),
            )
        pos += length

    raise JpegError("no EOI and no scan: file ends unexpectedly")
