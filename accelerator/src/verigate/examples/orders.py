"""Synthetic system under test for the ``orders_edi`` pack: a fixed-width legacy order export ("ORD-1") converted to a
JSON order API ("Order API v2"), and an order-API twin that confirms orders asynchronously.

Everything here is fabricated for demonstration; it is not any real EDI standard or vendor format. The two builds are
author-chosen, like the payment-rail case study's gateway builds:

- ``ord-1.0`` correct.
- ``ord-0.9`` two seeded defects: the postal code is parsed as an integer (a leading zero is lost) and the total is
  computed from the first page of 20 lines only.

The oracle never imports this module (see tests/test_boundaries.py); it judges the produced JSON against the pack.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

CURRENCIES = {"JPY": 0, "USD": 2}
BUILDS: dict[str, set[str]] = {"ord-1.0": set(), "ord-0.9": {"postcode_int", "total_first_page"}}
PAGE = 20
# The system under test proper; the API twin and the case runner below are test infrastructure.
SUT_SCOPE = {"_nfkc", "_control", "_fields", "_parse", "export_legacy", "validate", "_money", "Converter"}

# Fixed-width layout. Widths are at least the validated maxima, so a valid order round-trips without truncation.
HEADER = [("order_no", 10), ("customer_id", 8), ("order_date", 8), ("currency", 3), ("postcode", 7), ("name", 40), ("note", 200)]
DETAIL = [("line_no", 3), ("sku", 11), ("qty", 5), ("unit_price_minor", 9), ("description", 30)]
TRAILER = [("line_count", 3), ("total_minor", 16)]


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def _control(s: str) -> bool:
    return any(unicodedata.category(c) == "Cc" for c in s)


def _fields(values: dict[str, Any], layout: list[tuple[str, int]]) -> str:
    out = []
    for name, width in layout:
        v = str(values[name])
        out.append(v.rjust(width, "0") if isinstance(values[name], int) else v.ljust(width))
    return "".join(out)


def _parse(line: str, layout: list[tuple[str, int]]) -> dict[str, str]:
    pos, out = 1, {}
    for name, width in layout:
        out[name] = line[pos : pos + width].rstrip()
        pos += width
    return out


def export_legacy(order: dict[str, Any]) -> str:
    """The legacy system's nightly export: one H record, one D record per line, one T record."""
    # The export writes NFKC text, so a validated value never exceeds its column width.
    h = {
        "order_no": order["order_no"],
        "customer_id": order["customer_id"],
        "order_date": order["order_date"],
        "currency": order["currency"],
        "postcode": order["ship_to"]["postcode"],
        "name": _nfkc(order["ship_to"]["name"]),
        "note": _nfkc(order.get("note", "")),
    }
    lines = ["H" + _fields(h, HEADER)]
    total = 0
    for i, ln in enumerate(order["lines"], start=1):
        lines.append("D" + _fields({"line_no": i, **ln, "description": _nfkc(ln["description"])}, DETAIL))
        total += ln["qty"] * ln["unit_price_minor"]
    lines.append("T" + _fields({"line_count": len(order["lines"]), "total_minor": total}, TRAILER))
    return "\n".join(lines)


def validate(order: dict[str, Any]) -> str | None:
    """Checks are performed on the structured record before export; order matters only for which code is returned."""
    if order["currency"] not in CURRENCIES:
        return "E-CUR"
    if not re.fullmatch(r"[A-Z0-9]{10}", order["order_no"]):
        return "E-ORD"
    if not re.fullmatch(r"C[0-9]{7}", order["customer_id"]):
        return "E-CUS"
    try:
        datetime.strptime(order["order_date"], "%Y%m%d")
        if len(order["order_date"]) != 8:
            raise ValueError
    except ValueError:
        return "E-DATE"
    name = _nfkc(order["ship_to"]["name"])
    if not name or len(name) > 40:
        return "E-NAME"
    if not (len(order["ship_to"]["postcode"]) == 7 and order["ship_to"]["postcode"].isdigit()):
        return "E-POST"
    texts = [order["ship_to"]["name"], order.get("note", ""), *(ln["description"] for ln in order["lines"])]
    if any(_control(t) for t in texts):
        return "E-CHAR"
    if len(_nfkc(order.get("note", ""))) > 200:
        return "E-NOTE"
    if not 1 <= len(order["lines"]) <= 50:
        return "E-LINES"
    lines = order["lines"]
    if any(not re.fullmatch(r"SKU-[0-9]{4}-[A-Z]{2}", ln["sku"]) for ln in lines):
        return "E-SKU"
    if any(not 1 <= ln["qty"] <= 99999 for ln in lines):
        return "E-QTY"
    if any(not 0 <= ln["unit_price_minor"] <= 999_999_999 for ln in lines):
        return "E-PRICE"
    if any(len(_nfkc(ln["description"])) > 30 for ln in lines):
        return "E-DESC"
    return None


def _money(minor: int, places: int) -> str:
    value = Decimal(minor).scaleb(-places)
    return f"{value:.{places}f}" if places else str(int(value))


class Converter:
    """The new integration: parses the fixed-width export and calls the order API."""

    def __init__(self, build: str) -> None:
        if build not in BUILDS:
            raise ValueError(f"unknown build {build}")
        self.defects = BUILDS[build]
        self._sent: dict[str, str] = {}
        self._results: dict[str, dict[str, Any]] = {}
        self._status: dict[str, str] = {}

    def convert(self, text: str) -> dict[str, Any]:
        records = text.split("\n")
        h = _parse(records[0], HEADER)
        details = [_parse(r, DETAIL) for r in records[1:-1]]
        places = CURRENCIES[h["currency"]]
        postcode = h["postcode"]
        if "postcode_int" in self.defects:
            postcode = str(int(postcode))
        lines, amounts = [], []
        for d in details:
            qty, price = int(d["qty"]), int(d["unit_price_minor"])
            amounts.append(qty * price)
            lines.append(
                {"lineNo": int(d["line_no"]), "sku": d["sku"], "quantity": qty, "unitPrice": _money(price, places), "amount": _money(qty * price, places), "description": _nfkc(d["description"])}
            )
        counted = amounts[:PAGE] if "total_first_page" in self.defects else amounts
        return {
            "orderId": h["order_no"],
            "customerId": h["customer_id"],
            "orderDate": f"{h['order_date'][0:4]}-{h['order_date'][4:6]}-{h['order_date'][6:8]}",
            "currency": h["currency"],
            "shipTo": {"name": _nfkc(h["name"]), "postalCode": f"{postcode[0:3]}-{postcode[3:]}"},
            "note": _nfkc(h["note"]),
            "lines": lines,
            "totalAmount": _money(sum(counted), places),
        }

    def submit(self, order: dict[str, Any], api: OrderApiTwin) -> dict[str, Any]:
        reason = validate(order)
        if reason:
            return {"accepted": False, "reject_reason": reason, "order_json": None}
        content = json.dumps(order, sort_keys=True)
        key = order["order_no"]
        if key in self._sent:
            if self._sent[key] != content:
                return {"accepted": False, "reject_reason": "E-DUP", "order_json": None}
            return self._results[key]
        body = json.dumps(self.convert(export_legacy(order)), ensure_ascii=False)
        self._sent[key] = content
        result = {"accepted": True, "reject_reason": None, "order_json": body}
        self._results[key] = result
        for response in api.submit(body):
            current = self._status.get(response["orderId"])
            if current != "CONFIRMED":
                self._status[response["orderId"]] = response["status"]
        return result


@dataclass
class OrderApiTwin:
    """Accepts an order, records it once per orderId, answers RECEIVED then CONFIRMED (or switches)."""

    scenario: dict[str, bool] = field(default_factory=dict)
    orders: dict[str, dict[str, Any]] = field(default_factory=dict)

    def submit(self, body: str) -> list[dict[str, str]]:
        order = json.loads(body)
        entry = self.orders.setdefault(order["orderId"], {"count": 0, "total": order["totalAmount"]})
        entry["count"] += 1
        statuses = ["RECEIVED", "CONFIRMED"]
        if self.scenario.get("reordered_responses"):
            statuses.reverse()
        if self.scenario.get("duplicate_response"):
            statuses.append(statuses[-1])
        return [{"orderId": order["orderId"], "status": s} for s in statuses]


def execute_case(case: dict[str, Any], build: str, converter_cls: type[Converter] = Converter) -> dict[str, Any]:
    """Runs a case (single or replay) against a build and returns the observation the oracle judges."""
    inputs = case.get("inputs") or {"main": case["input"]}
    steps = case.get("steps") or [{"send": "main"}]
    converter = converter_cls(build)
    api = OrderApiTwin(dict(case.get("scenario", {})))
    outcomes = [converter.submit(copy.deepcopy(inputs[s["send"]]), api) for s in steps]
    return {"outcomes": outcomes, "orders": api.orders, "statuses_by_key": dict(converter._status)}
