"""Synthetic system under test for the ``api_v2`` pack: a facade that serves legacy Customer API v1 records as
Customer API v2 responses (JSON to JSON).

Everything here is fabricated for demonstration; it is not any real vendor API. The pack differs from ``orders_edi`` on
purpose: different layer names, different observation keys, no replay layer, no golden file, a code table and a
per-participant setting (``name_order``) that changes the expected output. The two builds are author-chosen:

- ``v2-1.0`` correct.
- ``v2-0.9`` three seeded defects: ``displayName`` is cut to a 48-character column, a negative balance is split with
  floor division (``-0.50`` becomes ``-1.50``) and only the first page of five tags is copied.

The oracle never imports this module; it judges the produced JSON against the pack.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from typing import Any

CURRENCIES = {"USD": 2, "JPY": 0, "EUR": 2}
STATUS = {"A": "active", "S": "suspended", "C": "closed"}
MAX_TAGS = 10
BUILDS: dict[str, set[str]] = {"v2-1.0": set(), "v2-0.9": {"name_column_48", "balance_floor_division", "tags_first_page"}}
TAG_PAGE = 5
DEFAULT_SETTINGS = {"name_order": "given_family"}
# The system under test proper; the case runner below is test infrastructure.
SUT_SCOPE = {"_nfkc", "_control", "validate", "Facade"}


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def _control(s: str) -> bool:
    return any(unicodedata.category(c) == "Cc" for c in s)


def validate(record: dict[str, Any]) -> str | None:
    """The legacy API's own validation; the order of checks decides which error code is returned."""
    if not re.fullmatch(r"CUS[0-9]{7}", record["customer_id"]):
        return "E-ID"
    if record["status_code"] not in STATUS:
        return "E-STATUS"
    if record["currency"] not in CURRENCIES:
        return "E-CUR"
    try:
        datetime.strptime(record["opened_on"], "%Y%m%d")
        if len(record["opened_on"]) != 8:
            raise ValueError
    except ValueError:
        return "E-DATE"
    given, family = _nfkc(record["given_name"]), _nfkc(record["family_name"])
    if not family or len(family) > 50 or len(given) > 50:
        return "E-NAME"
    if _control(record["given_name"]) or _control(record["family_name"]):
        return "E-CHAR"
    if not -99_999_999 <= record["balance_minor"] <= 99_999_999:
        return "E-BAL"
    tags = record.get("tags", [])
    if len(tags) > MAX_TAGS:
        return "E-TAGS"
    if any(not re.fullmatch(r"[a-z][a-z0-9-]{0,19}", t) for t in tags):
        return "E-TAG"
    return None


class Facade:
    """The new v2 endpoint: reads a v1 record (JSON text) and renders the v2 response."""

    def __init__(self, build: str, settings: dict[str, Any] | None = None) -> None:
        if build not in BUILDS:
            raise ValueError(f"unknown build {build}")
        self.defects = BUILDS[build]
        self.settings = {**DEFAULT_SETTINGS, **(settings or {})}

    def _amount(self, minor: int, places: int) -> str:
        if places == 0:
            return str(minor)
        if "balance_floor_division" in self.defects:
            units, cents = divmod(minor, 10**places)
            return f"{units}.{cents:0{places}d}"
        return f"{Decimal(minor).scaleb(-places):.{places}f}"

    def _display_name(self, given: str, family: str) -> str:
        parts = [family, given] if self.settings["name_order"] == "family_given" else [given, family]
        name = " ".join(p for p in parts if p)
        return name[:48] if "name_column_48" in self.defects else name

    def get(self, v1_json: str) -> dict[str, Any]:
        record = json.loads(v1_json)
        error = validate(record)
        if error:
            return {"ok": False, "error": error, "body": None}
        tags = list(record.get("tags", []))
        if "tags_first_page" in self.defects:
            tags = tags[:TAG_PAGE]
        cid = record["customer_id"]
        body = {
            "id": cid,
            "displayName": self._display_name(_nfkc(record["given_name"]), _nfkc(record["family_name"])),
            "status": STATUS[record["status_code"]],
            "balance": {"amount": self._amount(record["balance_minor"], CURRENCIES[record["currency"]]), "currency": record["currency"]},
            "openedOn": f"{record['opened_on'][0:4]}-{record['opened_on'][4:6]}-{record['opened_on'][6:8]}",
            "tags": tags,
            "links": {"self": f"/v2/customers/{cid}"},
        }
        return {"ok": True, "error": None, "body": json.dumps(body, ensure_ascii=False)}


def execute_case(case: dict[str, Any], build: str, settings: dict[str, Any] | None = None, facade_cls: type[Facade] = Facade) -> dict[str, Any]:
    """Runs a case against a build configured for one participant and returns the observation the oracle judges."""
    inputs = case.get("inputs") or {"main": case["input"]}
    steps = case.get("steps") or [{"send": "main"}]
    facade = facade_cls(build, settings)
    return {"responses": [facade.get(json.dumps(copy.deepcopy(inputs[s["send"]]), ensure_ascii=False)) for s in steps]}
