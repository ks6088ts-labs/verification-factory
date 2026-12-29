"""JSON adapter: bounded parsing, dotted paths with ``[]`` for every array element, pinned JSON Schema validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from verigate.adapters import SchemaCheck, SchemaUnavailable

MAX_BYTES = 256 * 1024
MAX_DEPTH = 32


class UnsafeJson(ValueError):
    pass


def _depth(v: Any, d: int = 1) -> int:
    if d > MAX_DEPTH:
        return d
    if isinstance(v, dict):
        return max([d, *(_depth(x, d + 1) for x in v.values())])
    if isinstance(v, list):
        return max([d, *(_depth(x, d + 1) for x in v)])
    return d


def _reject_constant(name: str) -> Any:
    raise UnsafeJson(f"non-finite number {name}")


def parse_secure(raw: str | bytes) -> Any:
    data = raw.encode() if isinstance(raw, str) else raw
    if len(data) > MAX_BYTES:
        raise UnsafeJson("document too large")
    value = json.loads(data, parse_float=str, parse_constant=_reject_constant)
    if _depth(value) > MAX_DEPTH:
        raise UnsafeJson("document too deep")
    return value


def _walk(value: Any, parts: list[str]) -> list[Any]:
    if not parts:
        return [value]
    head, rest = parts[0], parts[1:]
    many = head.endswith("[]")
    key = head[:-2] if many else head
    if key:
        if not isinstance(value, dict) or key not in value:
            return []
        value = value[key]
    if many:
        if not isinstance(value, list):
            return []
        return [x for item in value for x in _walk(item, rest)]
    return _walk(value, rest)


class JsonDocument:
    def __init__(self, root: Any, aliases: dict[str, str]) -> None:
        self.root = root
        self.aliases = aliases

    def _parts(self, path: str) -> list[str]:
        if ":" in path:
            alias, rest = path.split(":", 1)
            path = f"{self.aliases[alias]}.{rest}" if rest else self.aliases[alias]
        return [p for p in path.split(".") if p]

    def get(self, path: str) -> Any:
        found = _walk(self.root, self._parts(path))
        return found[0] if found else None

    def get_all(self, path: str) -> list[Any]:
        return _walk(self.root, self._parts(path))

    def attr(self, path: str, name: str) -> str | None:
        return None

    def texts(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []

        def visit(v: Any, name: str) -> None:
            if isinstance(v, dict):
                for k, x in v.items():
                    visit(x, k)
            elif isinstance(v, list):
                for x in v:
                    visit(x, name)
            elif isinstance(v, str) and v:
                out.append((name, v))

        visit(self.root, "")
        return out


class JsonAdapter:
    format = "json"
    parse_errors = (UnsafeJson, json.JSONDecodeError, UnicodeDecodeError)

    def __init__(self, output: dict[str, Any]) -> None:
        self.aliases = dict(output.get("aliases", {}))

    def parse(self, raw: Any) -> JsonDocument:
        return JsonDocument(parse_secure(raw) if isinstance(raw, str | bytes) else raw, self.aliases)

    def load_schema(self, base_dir: Path, schema: dict[str, Any]) -> Any:
        from jsonschema import Draft202012Validator

        path = base_dir / schema["path"]
        if not path.exists():
            raise SchemaUnavailable("JSON Schema not present")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != schema["sha256"]:
            raise SchemaUnavailable("JSON Schema digest does not match pinned value")
        document = json.loads(data)
        Draft202012Validator.check_schema(document)
        return Draft202012Validator(document)

    def check_schema(self, validator: Any, doc: JsonDocument) -> SchemaCheck:
        errors = sorted(validator.iter_errors(doc.root), key=lambda e: [str(p) for p in e.absolute_path])
        if not errors:
            return SchemaCheck(True)
        first = errors[0]
        where = "/" + "/".join(str(p) for p in first.absolute_path)
        message = first.message if len(first.message) <= 80 else first.message[:77] + "..."
        return SchemaCheck(False, where, message)
