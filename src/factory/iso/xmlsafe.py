"""Hardened XML parsing shared by the oracle and the interbank twin (PRD 14.1.3: no external entities, size/depth limits).

The parser itself lives in the domain-neutral ``verigate`` toolkit so that the oracle and the twins use one implementation."""

from __future__ import annotations

from lxml import etree

from verigate.adapters.xml import MAX_BYTES, MAX_DEPTH, UnsafeXml, parse_secure

PACS008_NS = "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"
PACS002_NS = "urn:iso:std:iso:20022:tech:xsd:pacs.002.001.10"

__all__ = ["MAX_BYTES", "MAX_DEPTH", "PACS002_NS", "PACS008_NS", "UnsafeXml", "parse_secure", "text", "texts"]


def text(root: etree._Element, path: str, ns: str) -> str | None:
    found = root.find(_qualify(path, ns))
    return found.text if found is not None else None


def texts(root: etree._Element, path: str, ns: str) -> list[str]:
    return [e.text or "" for e in root.findall(_qualify(path, ns))]


def _qualify(path: str, ns: str) -> str:
    parts = []
    for part in path.split("/"):
        if part in ("", ".") or part.startswith("@"):
            parts.append(part)
        else:
            parts.append(f"{{{ns}}}{part}")
    return "/".join(parts)
