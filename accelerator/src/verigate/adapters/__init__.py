"""Format adapters turn a produced artefact into a ``Document`` and validate it against a pinned schema."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class SchemaUnavailable(RuntimeError):
    """The pinned schema is missing or altered: the schema layer becomes Incomplete, never Pass."""


@dataclass(frozen=True)
class SchemaCheck:
    ok: bool
    field: str = "/"
    message: str = ""


def adapter_for(output: dict[str, Any]) -> Any:
    fmt = output.get("format")
    if fmt == "xml":
        from verigate.adapters.xml import XmlAdapter

        return XmlAdapter(output)
    if fmt == "json":
        from verigate.adapters.json import JsonAdapter

        return JsonAdapter(output)
    raise ValueError(f"unsupported output format {fmt!r}")
