"""Duration of WAV and OGG files. The duration of an MP3 is not measured."""
from __future__ import annotations

import re

from .binary import MediaError, riff_chunks, unpack

# PCM, floating point, A-law, mu-law, and the extended header of these formats
_WAV_CODECS = (1, 3, 6, 7, 0xFFFE)


def read_wav(data: bytes) -> dict:
    layout = None
    for name, offset, size in riff_chunks(data, b"WAVE"):
        if name == b"fmt ":
            codec, _, rate, _, block = unpack("<HHIIH", data, offset)
            if codec not in _WAV_CODECS or not rate or not block:
                raise MediaError("the WAV uses an unknown encoding")
            layout = rate * block
        elif name == b"data":
            if layout is None:
                raise MediaError("the WAV has no valid header")
            return {"duration": size / layout}
    raise MediaError("the WAV has no sound")


def read_ogg(data: bytes) -> dict:
    """The position of the last page, for one Vorbis or Opus stream."""
    offset, stream, rate, skipped, last, ended = 0, None, 0, 0, 0, False
    while offset < len(data):
        if data[offset : offset + 4] != b"OggS":
            raise MediaError("the content is not OGG" if not offset else "the OGG is corrupted")
        flags, position, serial, segments = unpack("<BqI8xB", data, offset + 5)
        sizes = unpack(f"{segments}B", data, offset + 27)
        start = offset + 27 + segments
        offset = start + sum(sizes)
        if offset > len(data):
            raise MediaError("the file is truncated")
        if stream is None:
            stream = serial
            if data[start : start + 7] == b"\x01vorbis":
                (rate,) = unpack("<I", data, start + 12)
            elif data[start : start + 8] == b"OpusHead":
                (skipped,) = unpack("<H", data, start + 10)
                rate = 48000  # whatever the rate of the source
            if not rate:
                raise MediaError("the OGG holds neither Vorbis nor Opus sound")
        elif serial != stream or ended:
            raise MediaError("the OGG holds more than one stream")
        last = max(last, position)  # -1: no packet ends on this page
        ended = bool(flags & 4)
    if not ended:
        raise MediaError("the file is truncated" if data else "the file is empty")
    return {"duration": max(0, last - skipped) / rate}


_PADDING = re.compile(rb"\0*")
_BITRATES = {  # kbit/s of layer III, by index in the header
    True: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),  # MPEG 1
    False: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),  # MPEG 2 and 2.5
}
_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def _mp3_frame(data: bytes, offset: int) -> int | None:
    """Length of the frame at `offset`, or None if there is none."""
    head = data[offset : offset + 4]
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE6 != 0xE2:  # layer III only
        return None
    version, bitrate, rate = head[1] >> 3 & 3, head[2] >> 4, head[2] >> 2 & 3
    if version not in _RATES or bitrate in (0, 15) or rate == 3:
        return None
    samples = 144 if version == 3 else 72
    kbits = _BITRATES[version == 3][bitrate]
    return samples * kbits * 1000 // _RATES[version][rate] + (head[2] >> 1 & 1)


def read_mp3(data: bytes) -> dict:
    offset = 0
    if data[:3] == b"ID3":
        size = 0
        for byte in unpack("4B", data, 6):
            size = size << 7 | byte & 0x7F
        offset = 10 + size + (10 if data[5] & 0x10 else 0)
        offset = _PADDING.match(data, min(offset, len(data))).end()
    length = _mp3_frame(data, offset)
    if length is None:
        raise MediaError("the content is not MP3")
    after = offset + length
    if after > len(data):
        raise MediaError("the file is truncated")
    if after < len(data) and data[after : after + 3] != b"TAG" and _mp3_frame(data, after) is None:
        raise MediaError("the content is not MP3")
    return {}
