"""Tiny asset files, made in the code so that the repository holds no binary."""
import json
import struct
import zlib


def png_chunk(name, content):
    return struct.pack(">I", len(content)) + name + content + struct.pack(">I", zlib.crc32(name + content))


def png(width=64, height=16, alpha=True, extra=b""):
    colour, pixel = (6, b"\x10\x20\x30\x80") if alpha else (2, b"\x10\x20\x30")
    rows = (b"\0" + pixel * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, colour, 0, 0, 0))
        + extra
        + png_chunk(b"IDAT", zlib.compress(rows))
        + png_chunk(b"IEND", b"")
    )


def jpeg(width=64, height=16):
    """Only the structure: enough for a header reader."""
    def segment(code, content):
        return bytes([0xFF, code]) + struct.pack(">H", len(content) + 2) + content

    return (
        b"\xff\xd8" + segment(0xE1, b"Exif\0\0\xff\xd8\xff\xd9") + b"\xff"  # padding
        + segment(0xC0, struct.pack(">BHHB", 8, height, width, 1) + b"\1\x11\0")
        + segment(0xDA, b"\1\1\0\0\x3f\0") + b"\x12\x34\xff\0\x56" + b"\xff\xd9"
    )


def riff(form, *chunks):
    content = b"".join(n + struct.pack("<I", len(c)) + c + b"\0" * (len(c) % 2) for n, c in chunks)
    return b"RIFF" + struct.pack("<I", len(content) + 4) + form + content


def webp(width=64, height=16, alpha=True, kind="VP8L"):
    lossy = (b"VP8 ", b"\0\0\0\x9d\x01\x2a" + struct.pack("<HH", width, height) + b"\0\0")
    if kind == "VP8 ":
        return riff(b"WEBP", lossy)
    if kind == "VP8X":
        side = [(n - 1).to_bytes(3, "little") for n in (width, height)]
        return riff(b"WEBP", (b"VP8X", bytes([0x10 * alpha, 0, 0, 0]) + side[0] + side[1]), lossy)
    bits = (width - 1) | (height - 1) << 14 | alpha << 28
    return riff(b"WEBP", (b"VP8L", b"\x2f" + struct.pack("<I", bits) + b"\0\0"))


def svg(content="", attributes='width="64" height="16"'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" {attributes}>{content}</svg>'.encode()


def wav(seconds=0.5, rate=8000):
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    return riff(b"WAVE", (b"fmt ", fmt), (b"data", b"\0\0" * int(seconds * rate)))


def ogg_page(content, position, flags=0, serial=7):
    sizes = [255] * (len(content) // 255) + [len(content) % 255]
    head = struct.pack("<4sBBqIIIB", b"OggS", 0, flags, position, serial, 0, 0, len(sizes))
    return head + bytes(sizes) + content


def ogg(seconds=0.5, codec="vorbis"):
    if codec == "vorbis":
        rate, skipped = 44100, 0
        first = b"\x01vorbis" + struct.pack("<IBIiiiBB", 0, 2, rate, 0, 0, 0, 0xB8, 1)
    else:
        rate, skipped = 48000, 312
        first = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, skipped, 44100, 0, 0)
    end = int(seconds * rate) + skipped
    return ogg_page(first, 0, 2) + ogg_page(b"x" * 300, -1) + ogg_page(b"y", end, 4)


def mp3(frames=3, tag=True):
    # MPEG 1 layer III, 128 kbit/s, 44100 Hz: 417 bytes a frame
    frame = b"\xff\xfb\x90\x00" + b"\0" * 413
    return (b"ID3\x04\0\0\0\0\1\2" + b"t" * 130 if tag else b"") + frame * frames


def glb(triangles=12, document=None):
    if document is None:
        document = {
            "asset": {"version": "2.0"},
            "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            "accessors": [{"count": 8}, {"count": triangles * 3}],
        }
    text = document if isinstance(document, bytes) else json.dumps(document).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 20 + len(text), len(text), b"JSON") + text


def font(signature=b"\0\1\0\0"):
    tables = [b"cmap", b"head"]
    content = signature + struct.pack(">HHHH", len(tables), 0, 0, 0)
    for i, name in enumerate(tables):
        content += name + struct.pack(">III", 0, 44 + 4 * i, 4)
    return content + b"\0" * 8


def woff2():
    return b"wOF2" + struct.pack(">IIHH", 0x10000, 60, 2, 0) + b"\0" * 44
