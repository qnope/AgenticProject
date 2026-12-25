import json
import struct

import pytest
from media import font, glb, jpeg, mp3, ogg, png, png_chunk, svg, wav, webp, woff2

from agentic_project.formats import MediaError, measure
from agentic_project.specification import file_faults

VALID = {
    "png": png(), "jpg": jpeg(), "webp": webp(), "svg": svg(), "wav": wav(), "ogg": ogg(),
    "mp3": mp3(), "glb": glb(), "ttf": font(), "otf": font(b"OTTO"), "woff2": woff2(),
}


@pytest.mark.parametrize(
    "format, data, expected",
    [
        ("png", png(), {"size": (64, 16), "alpha": True}),
        ("png", png(3, 5, alpha=False), {"size": (3, 5), "alpha": False}),
        ("png", png(alpha=False, extra=png_chunk(b"tRNS", b"\0" * 6)), {"size": (64, 16), "alpha": True}),
        ("jpg", jpeg(), {"size": (64, 16), "alpha": False}),
        ("webp", webp(), {"size": (64, 16), "alpha": True}),
        ("webp", webp(alpha=False), {"size": (64, 16), "alpha": False}),
        ("webp", webp(kind="VP8 "), {"size": (64, 16), "alpha": False}),
        ("webp", webp(kind="VP8X"), {"size": (64, 16), "alpha": True}),
        ("svg", svg(), {"size": (64, 16)}),
        ("svg", svg(attributes='width="64px" height="16.0"'), {"size": (64, 16)}),
        ("svg", svg(attributes='width="100%" viewBox="0 0 64, 16"'), {"size": (64, 16)}),
        ("svg", svg(attributes=""), {}),
        ("wav", wav(0.5), {"duration": 0.5}),
        ("ogg", ogg(0.5), {"duration": 0.5}),
        ("ogg", ogg(0.5, "opus"), {"duration": 0.5}),
        ("mp3", mp3(), {}),
        ("mp3", mp3(1, tag=False), {}),
        ("glb", glb(12), {"triangles": 12}),
        ("ttf", font(), {}),
        ("otf", font(b"OTTO"), {}),
        ("woff2", woff2(), {}),
    ],
)
def test_measures(format, data, expected):
    assert measure(data, format) == expected


def test_triangles_count_each_mesh_shown_and_every_mode():
    primitive = {"attributes": {"POSITION": 0}}
    document = {
        "nodes": [{"mesh": 0}, {"mesh": 0}, {}],
        "meshes": [
            {"primitives": [primitive, {**primitive, "mode": 5}, {**primitive, "mode": 1}]},
            {"primitives": [primitive]},
        ],
        "accessors": [{"count": 9}],
    }
    assert measure(glb(document=document), "glb") == {"triangles": 2 * (3 + 7) + 3}


@pytest.mark.parametrize("format", VALID)
def test_other_or_truncated_content_is_refused(format):
    for other, data in VALID.items():
        if other != format:
            with pytest.raises(MediaError):
                measure(data, format)
    data = VALID[format]
    first_frame = 140 + 417  # an MP3 has no end mark: only its first frame is checked
    for length in range(first_frame if format == "mp3" else len(data)):
        with pytest.raises(MediaError):
            measure(data[:length], format)


@pytest.mark.parametrize("format", VALID)
def test_corrupted_content_never_crashes(format):
    data = VALID[format]
    for i in range(min(len(data), 300)):
        for value in (0, 0x7F, 0xFF):
            try:
                measure(data[:i] + bytes([value]) + data[i + 1 :], format)
            except MediaError:
                pass


LINK = "http://example.com/a.png"


@pytest.mark.parametrize(
    "content",
    [
        "<script>1</script>",
        '<rect onclick="a()"/>',
        "<foreignObject/>",
        f'<image href="{LINK}"/>',
        f'<image xmlns:x="http://www.w3.org/1999/xlink" x:href="{LINK}"/>',
        '<image href="//example.com/a.png"/>',
        '<image href="../a.png"/>',
        '<a href="javascript:a()"/>',
        '<image href="data:image/svg+xml;base64,AA"/>',
        f'<rect fill="url({LINK})"/>',
        '<rect fill="\\75rl(//example.com)"/>',
        f"<rect style=\"fill:URL( '{LINK}')\"/>",
        f"<style>rect {{ fill: url({LINK}) }}</style>",
        f'<style>@import "{LINK}";</style>',
        f"<style>a<style/>@import '{LINK}';</style>",
        f'<set attributeName="href" to="{LINK}"/>',
        '<set attributeName="onclick" to="a()"/>',
        f'<g xml:base="{LINK}"/>',
        f'<?xml-stylesheet href="{LINK}"?>',
        "<g>",
        "&unknown;",
    ],
)
def test_dangerous_svg(content):
    with pytest.raises(MediaError):
        measure(svg(content), "svg")


def test_svg_doctype_whatever_the_encoding():
    bomb = '<!DOCTYPE svg [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>' + svg("&b;").decode()
    for data in (bomb.encode(), bomb.encode("utf-16")):
        with pytest.raises(MediaError, match="DOCTYPE"):
            measure(data, "svg")
    with pytest.raises(MediaError):
        measure(b'<?xml version="1.0" encoding="nope"?>' + svg(), "svg")
    with pytest.raises(MediaError, match="not SVG"):
        measure(b"<html/>", "svg")


def test_harmless_svg():
    content = (
        '<style>rect { fill: url(#g) }</style><rect fill="url(#g)" style="stroke: red"/>'
        '<use href="#a"/><image href="data:image/png;base64,AA"/>'
    )
    assert measure(svg(content), "svg") == {"size": (64, 16)}


@pytest.mark.parametrize(
    "document",
    [
        b"{", b"[" * 100_000, b"[]", b"\xff", {}, {"meshes": 3}, {"meshes": [{}]},
        {"meshes": [{"primitives": [{"attributes": {"POSITION": -1}}]}], "accessors": [{"count": 3}]},
        {"meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}], "accessors": [{"count": "3"}]},
        {"meshes": [{"primitives": []}], "nodes": [{"mesh": 5}]},
        {"meshes": [{"primitives": []}], "buffers": [{"uri": "a.bin"}]},
    ],
)
def test_malformed_glb(document):
    with pytest.raises(MediaError):
        measure(glb(document=document), "glb")


def test_announced_sizes_are_not_trusted():
    huge = struct.pack("<I", 0xFFFFFFF0)
    for format, data in (
        ("webp", b"RIFF" + huge + b"WEBPVP8L" + huge),
        ("wav", b"RIFF" + huge + b"WAVEdata" + huge),
        ("glb", b"glTF\2\0\0\0" + huge + huge + b"JSON"),
        ("png", b"\x89PNG\r\n\x1a\n\xff\xff\xff\xffIHDR"),
    ):
        with pytest.raises(MediaError, match="truncated"):
            measure(data, format)
    zero = wav().replace(struct.pack("<II", 8000, 16000), struct.pack("<II", 0, 0))
    with pytest.raises(MediaError):
        measure(zero, "wav")


@pytest.mark.parametrize(
    "spec, data, words",
    [
        ({"format": "png", "size": (64, 16), "grid": (4, 1), "alpha": True, "max_kb": 1}, png(), []),
        ({"format": "png", "size": (64, 32)}, png(), ["size is 64x16, expected 64x32"]),
        ({"format": "png", "grid": (5, 1)}, png(), ["grid of 5x1"]),
        ({"format": "png", "alpha": False}, png(), ["has transparency"]),
        ({"format": "jpg", "alpha": False}, jpeg(), []),
        ({"format": "svg", "size": (64, 16)}, svg(attributes=""), ["does not tell its size"]),
        ({"format": "svg", "alpha": True}, svg(), []),
        ({"format": "wav", "duration": (1, 2), "max_kb": 1}, wav(), ["max_kb is 1", "duration is 0.500 s"]),
        ({"format": "wav", "duration": (0.5, 0.5)}, wav(), []),
        ({"format": "mp3", "duration": (1, 2)}, mp3(), []),
        ({"format": "glb", "max_triangles": 11}, glb(), ["12 triangles, max_triangles is 11"]),
        ({"format": "png", "size": (1, 1)}, wav(), ["not PNG"]),
    ],
)
def test_faults(spec, data, words):
    found = file_faults(spec, data)
    assert len(found) == len(words) and all(w in f for w, f in zip(words, found))


def test_json_of_a_glb_may_be_followed_by_binary_data():
    text = json.dumps({"meshes": [{"primitives": []}]}).encode()
    text += b" " * (-len(text) % 4)
    data = struct.pack("<4sIII4s", b"glTF", 2, 32 + len(text), len(text), b"JSON") + text
    assert measure(data + struct.pack("<I4s", 4, b"BIN\0") + b"abcd", "glb") == {"triangles": 0}
