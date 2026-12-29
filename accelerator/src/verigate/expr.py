"""A closed expression language for domain-pack specifications.

Packs describe expectations as JSON data, never as code. An expression is a JSON scalar, a JSON list of expressions, or
an object with exactly one operator key:

``{"const": v}``                     literal value (use it for literal lists and objects)
``{"input": "a.b", "default": v}``   value from the case input (dotted path; integer segments index lists)
``{"param": "name"}``                pack setting, possibly overridden per participant
``{"item": "a.b"}``                  field of the current element inside ``map`` ("" is the element itself)
``{"ref": "name"}``                  value of the pack's reference model (``derive``), computed once per stage
``{"out": "alias:path"}``            first value at a path in the produced document (None when absent)
``{"out_all": "alias:path"}``        every value at a path, as a list
``{"out_attr": ["alias:path", "n"]}`` attribute of the first element at a path (XML only)
``{"concat": [e1, e2]}``             list concatenation
``{"map": {"over": e, "do": e}}``    element-wise evaluation
``{"fn": "name", "args": [e...]}``   call of a function from the fixed registry below

The registry is the only way to compute: a specification cannot introduce functions, imports or code. Evaluation depth and
regular-expression size are bounded. Unknown operators or functions are rejected when the pack is loaded.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any, Protocol

MAX_DEPTH = 32
MAX_PATTERN = 256
OPERATORS = ("const", "input", "param", "item", "ref", "out", "out_all", "out_attr", "concat", "map", "fn")
_PATH_OPERATORS = ("input", "param", "item", "ref", "out", "out_all")


class SpecError(ValueError):
    """The specification is malformed; raised at load time, never turned into a verdict."""


class Document(Protocol):
    """A produced artefact, parsed by a format adapter. Paths are adapter-specific and may use pack aliases."""

    def get(self, path: str) -> Any: ...

    def get_all(self, path: str) -> list[Any]: ...

    def attr(self, path: str, name: str) -> str | None: ...

    def texts(self) -> list[tuple[str, str]]:
        """(field name, text) for every non-empty text leaf, in document order."""
        ...


@dataclass
class Context:
    input: Any = None
    params: dict[str, Any] = field(default_factory=dict)
    doc: Document | None = None
    item: Any = None
    derived: dict[str, Any] = field(default_factory=dict)


_MISSING = object()


def resolve_path(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split(".") if path else []:
        if isinstance(cur, dict):
            if part not in cur:
                return _MISSING
            cur = cur[part]
        elif isinstance(cur, list) and part.lstrip("-").isdigit():
            idx = int(part)
            if not -len(cur) <= idx < len(cur):
                return _MISSING
            cur = cur[idx]
        else:
            return _MISSING
    return cur


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def has_control(value: Any) -> bool:
    items = value if isinstance(value, list) else [value]
    return any(isinstance(s, str) and any(unicodedata.category(c) == "Cc" for c in s) for s in items)


def valid_date_yyyymmdd(v: Any) -> bool:
    try:
        date(int(v[0:4]), int(v[4:6]), int(v[6:8]))
        return len(v) == 8
    except (ValueError, IndexError, TypeError):
        return False


@lru_cache(maxsize=256)
def _regex(pattern: str) -> re.Pattern[str]:
    if len(pattern) > MAX_PATTERN:
        raise SpecError("regular expression too long")
    return re.compile(pattern)


def _decimal_or_none(v: Any) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return None


def _lookup(key: Any, table: dict[str, Any], *default: Any) -> Any:
    """Code-table lookup. Without a default an unknown key raises, which the engine reports as Error, never Pass."""
    if default:
        return table.get(key, default[0])
    return table[key]


def format_minor(minor: int, places: int) -> str:
    value = Decimal(minor).scaleb(-places)
    return f"{value:.{places}f}" if places else str(int(value))


def _sum(items: list[Any]) -> Any:
    return sum(items, start=Decimal(0)) if any(isinstance(i, Decimal) for i in items) else sum(items)


FUNCTIONS: dict[str, Callable[..., Any]] = {
    # text
    "nfkc": nfkc,
    "lower": lambda s: s.lower(),
    "upper": lambda s: s.upper(),
    "strip": lambda s: s.strip(),
    "len": len,
    "str": str,
    "int": int,
    "join": lambda items, sep: sep.join(items),
    "slice": lambda v, start, stop=None: v[start:stop],
    "chunks": lambda s, size: [s[i : i + size] for i in range(0, len(s), size)],
    "startswith": lambda s, prefix: isinstance(s, str) and s.startswith(prefix),
    "matches": lambda s, pattern: isinstance(s, str) and _regex(pattern).match(s) is not None,
    "digits": lambda s: isinstance(s, str) and s.isdigit(),
    "has_control": has_control,
    # dates
    "valid_date_yyyymmdd": valid_date_yyyymmdd,
    "iso_date_from_yyyymmdd": lambda v: f"{v[0:4]}-{v[4:6]}-{v[6:8]}",
    # numbers (Decimal only; no floating point)
    "decimal": _decimal_or_none,
    "decimal_minor": lambda minor, places: Decimal(minor).scaleb(-places),
    "format_minor": format_minor,
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "sum": _sum,
    "max": max,
    "min": min,
    # logic and comparison (arguments are evaluated eagerly)
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "lt": lambda a, b: a < b,
    "le": lambda a, b: a <= b,
    "gt": lambda a, b: a > b,
    "ge": lambda a, b: a >= b,
    "not": lambda a: not a,
    "or": lambda a, b: a or b,
    "any": any,
    "all": all,
    "in": lambda a, items: a in items,
    "not_in": lambda a, items: a not in items,
    "if": lambda cond, a, b: a if cond else b,
    "coalesce": lambda a, b: a if a is not None else b,
    "is_none": lambda a: a is None,
    "is_int": lambda a: isinstance(a, int) and not isinstance(a, bool),
    # tables and collections
    "lookup": _lookup,
    "get": lambda table, key, default=None: table.get(key, default) if isinstance(table, dict) else default,
    "unique": lambda items: len(items) == len(set(items)),
    "range": lambda start, stop: list(range(start, stop)),
}


def validate(node: Any, depth: int = 0) -> None:
    """Static check applied when a pack is loaded: operators and functions must exist and depth is bounded."""
    if depth > MAX_DEPTH:
        raise SpecError("expression too deep")
    if isinstance(node, list):
        for n in node:
            validate(n, depth + 1)
        return
    if not isinstance(node, dict):
        return
    ops = [k for k in node if k in OPERATORS]
    extra = set(node) - set(OPERATORS) - {"default", "args"}
    if len(ops) != 1 or extra:
        raise SpecError(f"expression must have exactly one operator, got {sorted(node)}")
    op = ops[0]
    if ("args" in node and op != "fn") or ("default" in node and op not in ("input", "item")):
        raise SpecError(f"unexpected keys for {op}")
    if op == "fn":
        if node["fn"] not in FUNCTIONS:
            raise SpecError(f"unknown function {node['fn']!r}")
        args = node.get("args", [])
        if not isinstance(args, list):
            raise SpecError("args must be a list")
        if node["fn"] == "matches" and len(args) == 2 and isinstance(args[1], str):
            _regex(args[1])
        for a in args:
            validate(a, depth + 1)
    elif op in _PATH_OPERATORS:
        if not isinstance(node[op], str):
            raise SpecError(f"{op} expects a string path")
    elif op == "out_attr":
        if not (isinstance(node[op], list) and len(node[op]) == 2 and all(isinstance(x, str) for x in node[op])):
            raise SpecError("out_attr expects [path, attribute]")
    elif op == "concat":
        if not isinstance(node[op], list):
            raise SpecError("concat expects a list")
        validate(node[op], depth + 1)
    elif op == "map":
        body = node[op]
        if not (isinstance(body, dict) and set(body) == {"over", "do"}):
            raise SpecError("map expects {over, do}")
        validate(body["over"], depth + 1)
        validate(body["do"], depth + 1)


def evaluate(node: Any, ctx: Context, depth: int = 0) -> Any:
    if depth > MAX_DEPTH:
        raise SpecError("expression too deep")
    if isinstance(node, list):
        return [evaluate(n, ctx, depth + 1) for n in node]
    if not isinstance(node, dict):
        return node
    if "const" in node:
        return node["const"]
    if "fn" in node:
        args = [evaluate(a, ctx, depth + 1) for a in node.get("args", [])]
        return FUNCTIONS[node["fn"]](*args)
    if "input" in node or "item" in node:
        key = "input" if "input" in node else "item"
        v = resolve_path(ctx.input if key == "input" else ctx.item, node[key])
        if v is _MISSING:
            if "default" in node:
                return node["default"]
            raise KeyError(node[key])
        return v
    if "ref" in node:
        return ctx.derived[node["ref"]]
    if "param" in node:
        v = resolve_path(ctx.params, node["param"])
        if v is _MISSING:
            raise KeyError(node["param"])
        return v
    if "out" in node:
        return None if ctx.doc is None else ctx.doc.get(node["out"])
    if "out_all" in node:
        return [] if ctx.doc is None else ctx.doc.get_all(node["out_all"])
    if "out_attr" in node:
        path, name = node["out_attr"]
        return None if ctx.doc is None else ctx.doc.attr(path, name)
    if "concat" in node:
        out: list[Any] = []
        for part in node["concat"]:
            out.extend(evaluate(part, ctx, depth + 1))
        return out
    if "map" in node:
        items = evaluate(node["map"]["over"], ctx, depth + 1)
        return [evaluate(node["map"]["do"], Context(ctx.input, ctx.params, ctx.doc, it, ctx.derived), depth + 1) for it in items]
    raise SpecError(f"unknown expression {sorted(node)}")
