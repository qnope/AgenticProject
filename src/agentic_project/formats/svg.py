"""Size of SVG files, refusing whatever could run code or load something else."""
from __future__ import annotations

import re
from xml.parsers import expat

from .binary import MediaError

_SVG = "http://www.w3.org/2000/svg"
_LENGTH = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:px)?\s*")
_EMBEDDED = r"data:(?:image/(?:png|jpeg|gif|webp)|font/|application/(?:x-)?font-)"
_ALLOWED_LINK = re.compile(rf"\s*(?:#|{_EMBEDDED}|$)", re.IGNORECASE)
_URL = re.compile(r"url\(\s*[\"']?", re.IGNORECASE)
_FORBIDDEN_CSS = re.compile(r"@import|image-set\(|expression\(|\bsrc\(|\\", re.IGNORECASE)
# Elements that hold another document or a program.
_FORBIDDEN = {"script", "foreignobject", "iframe", "embed", "object", "handler", "listener"}


class _Reader:
    def __init__(self) -> None:
        self.root: dict[str, str] | None = None
        self.styles = 0  # number of <style> elements being read, one inside the other
        self.css: list[str] = []

    def refuse_doctype(self, *_) -> None:
        raise MediaError("the SVG contains a DOCTYPE, which is refused")

    def refuse_instruction(self, *_) -> None:
        raise MediaError("the SVG contains a processing instruction, which is refused")

    def start(self, tag: str, attributes: dict[str, str]) -> None:
        namespace, _, name = tag.rpartition(" ")
        if self.root is None:
            if (namespace, name) != (_SVG, "svg"):
                raise MediaError("the content is not SVG")
            self.root = attributes
        if name.casefold() in _FORBIDDEN:
            raise MediaError(f"the SVG contains a <{name}>, which is refused")
        for key, value in attributes.items():
            self._check_attribute(key, value)
        if name.casefold() == "style":
            self.styles += 1

    def end(self, tag: str) -> None:
        if tag.rpartition(" ")[2].casefold() == "style":
            self.styles -= 1
            if not self.styles:
                _check_css("".join(self.css))
                self.css.clear()

    def text(self, text: str) -> None:
        if self.styles:
            self.css.append(text)

    def _check_attribute(self, key: str, value: str) -> None:
        namespace, _, name = key.rpartition(" ")
        name = name.casefold()
        animated = value.rpartition(":")[2].strip().casefold() if name == "attributename" else ""
        if name.startswith("on") or animated.startswith("on"):
            raise MediaError("the SVG contains a script, which is refused")
        if animated == "href" or (name in ("href", "src") and not _ALLOWED_LINK.match(value)):
            raise MediaError("the SVG contains an external link, which is refused")
        if name == "base":
            raise MediaError("the SVG changes the base of its links, which is refused")
        # Most attributes without a namespace are CSS properties: fill, filter, mask...
        if not namespace and name not in ("href", "src"):
            _check_css(value)


def _check_css(text: str) -> None:
    if _FORBIDDEN_CSS.search(text):
        raise MediaError("the style of the SVG contains an import or an escape, which is refused")
    _check_urls(text)


def _check_urls(text: str) -> None:
    for link in _URL.finditer(text):
        if not _ALLOWED_LINK.match(text, link.end()):
            raise MediaError("the SVG contains an external link, which is refused")


def read_svg(data: bytes) -> dict:
    reader = _Reader()
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartDoctypeDeclHandler = reader.refuse_doctype
    parser.ProcessingInstructionHandler = reader.refuse_instruction
    parser.StartElementHandler = reader.start
    parser.EndElementHandler = reader.end
    parser.CharacterDataHandler = reader.text
    try:
        parser.Parse(data, True)
    except expat.ExpatError as e:
        raise MediaError(f"the content is not valid SVG: {e}") from None
    # LookupError and ValueError: unknown or unsupported encoding
    except (LookupError, UnicodeError) as e:
        raise MediaError(f"the SVG cannot be decoded: {e}") from None
    size = _size(reader.root or {})
    return {"size": size} if size else {}


def _size(root: dict[str, str]) -> tuple[float, float] | None:
    """`width` and `height` in pixels, else those of `viewBox`, else nothing."""
    sides = [_LENGTH.fullmatch(root.get(key, "")) for key in ("width", "height")]
    if not all(sides):
        box = re.split(r"[\s,]+", root.get("viewBox", "").strip())
        sides = [_LENGTH.fullmatch(side) for side in box[2:]] if len(box) == 4 else []
    if len(sides) != 2 or not all(sides):
        return None
    width, height = (float(side[1]) for side in sides)
    return (width, height) if width and height else None
