"""Hardened XML adapter: no DTDs or entities, size and depth limits, namespace-qualified paths with pack aliases."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from lxml import etree

from verigate.adapters import SchemaCheck, SchemaUnavailable

MAX_BYTES = 256 * 1024
MAX_DEPTH = 32


class UnsafeXml(ValueError):
    pass


_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    dtd_validation=False,
    load_dtd=False,
    huge_tree=False,
    remove_comments=True,
    remove_pis=True,
)


def parse_secure(data: bytes) -> etree._Element:
    if len(data) > MAX_BYTES:
        raise UnsafeXml("document too large")
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise UnsafeXml("DTD / entity declarations are forbidden")
    root = etree.fromstring(data, parser=_PARSER)
    if _depth(root) > MAX_DEPTH:
        raise UnsafeXml("document too deep")
    return root


def _depth(el: etree._Element) -> int:
    best = 0
    stack = [(el, 1)]
    while stack:
        node, d = stack.pop()
        best = max(best, d)
        if d > MAX_DEPTH:
            return d
        stack.extend((c, d + 1) for c in node)
    return best


def load_xsd(path: Path, sha256: str) -> etree.XMLSchema:
    """Loads an XSD only if its digest matches the pinned value; otherwise the schema layer is Incomplete."""
    if not path.exists():
        raise SchemaUnavailable("XSD not present")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SchemaUnavailable("XSD digest does not match pinned value")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    return etree.XMLSchema(etree.fromstring(data, parser=parser))


def _short(v: Any) -> str:
    s = str(v)
    return s if len(s) <= 80 else s[:77] + "..."


class XmlDocument:
    def __init__(self, root: etree._Element, namespace: str, aliases: dict[str, str]) -> None:
        self.root = root
        self.ns = namespace
        self.aliases = aliases

    def _q(self, path: str) -> str:
        if ":" in path:
            alias, rest = path.split(":", 1)
            path = f"{self.aliases[alias]}/{rest}" if rest else self.aliases[alias]
        return "/".join(f"{{{self.ns}}}{p}" if self.ns else p for p in path.split("/"))

    def get(self, path: str) -> str | None:
        el = self.root.find(self._q(path))
        return el.text if el is not None else None

    def get_all(self, path: str) -> list[str]:
        return [e.text or "" for e in self.root.findall(self._q(path))]

    def attr(self, path: str, name: str) -> str | None:
        el = self.root.find(self._q(path))
        return el.get(name) if el is not None else None

    def texts(self) -> list[tuple[str, str]]:
        return [(etree.QName(el).localname, el.text) for el in self.root.iter() if isinstance(el.tag, str) and el.text]


class XmlAdapter:
    format = "xml"
    parse_errors = (UnsafeXml, etree.XMLSyntaxError)

    def __init__(self, output: dict[str, Any]) -> None:
        self.namespace = output.get("namespace", "")
        self.aliases = dict(output.get("aliases", {}))

    def parse(self, raw: Any) -> XmlDocument:
        data = raw.encode() if isinstance(raw, str) else raw
        return XmlDocument(parse_secure(data), self.namespace, self.aliases)

    def load_schema(self, base_dir: Path, schema: dict[str, Any]) -> etree.XMLSchema:
        return load_xsd(base_dir / schema["path"], schema["sha256"])

    def check_schema(self, validator: etree.XMLSchema, doc: XmlDocument) -> SchemaCheck:
        if validator.validate(doc.root):
            return SchemaCheck(True)
        err = validator.error_log.last_error
        return SchemaCheck(False, f"line {err.line}" if err else "/", _short(err.message if err else ""))
