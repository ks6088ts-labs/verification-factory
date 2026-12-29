"""Pinned ISO 20022 SchemaSet (F-01). XSDs are fetched from iso20022.org and verified by SHA-256; they are not committed."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import httpx
from lxml import etree


@dataclass(frozen=True)
class SchemaStatus:
    message: str
    available: bool
    reason: str | None


def schemaset(kit_dir: Path) -> dict:
    return json.loads((kit_dir / "schemas" / "schemaset.json").read_text())


def fetch(kit_dir: Path) -> list[SchemaStatus]:
    ss = schemaset(kit_dir)
    out = []
    for m in ss["messages"]:
        path = kit_dir / "schemas" / m["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != m["sha256"]:
            r = httpx.get(m["url"], headers={"User-Agent": "migration-factory-kit/1.0"}, timeout=60, follow_redirects=True)
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != m["sha256"]:
                out.append(SchemaStatus(m["message"], False, "digest mismatch on download"))
                continue
            path.write_bytes(r.content)
        out.append(SchemaStatus(m["message"], True, None))
    return out


@lru_cache
def load_schema(kit_dir: Path, message: str) -> tuple[etree.XMLSchema | None, str | None]:
    """Returns (schema, None) or (None, reason). A missing or altered XSD makes L1 Incomplete, never Pass."""
    ss = schemaset(kit_dir)
    entry = next((m for m in ss["messages"] if m["message"] == message), None)
    if entry is None:
        return None, "message not in SchemaSet"
    path = kit_dir / "schemas" / entry["path"]
    if not path.exists():
        return None, "XSD not present (run `factory kit fetch-schemas`)"
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        return None, "XSD digest does not match pinned SchemaSet"
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    return etree.XMLSchema(etree.fromstring(data, parser=parser)), None
