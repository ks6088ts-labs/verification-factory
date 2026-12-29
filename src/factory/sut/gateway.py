"""System under test: each bank's *new* gateway (legacy LGW-1 -> pacs.008, pacs.002 handling).

This is deliberately separate from the oracle. Builds encode realistic per-bank behaviour:
- gw-a-2.1  Bank-A build, correct for Bank-A's profile.
- gw-b-1.3  Bank-B build with two seeded defects: silent remittance truncation at 140 chars (overflow loss)
            and UTF-8 byte truncation of long full-width names (only reachable with long kana names).
- gw-b-1.4  Bank-B fixed build.
Mutants (M01..M12) are the "known critical mutations" used for NFR-02 (mutation kill rate).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from lxml import etree

from factory.canonical import digest
from factory.iso.legacy import CHARGE_MAP, LegacyTransfer
from factory.iso.xmlsafe import PACS008_NS

CURRENCY_DECIMALS = {"JPY": 0, "USD": 2, "SGD": 2, "AUD": 2, "THB": 2}
FINAL_STATUSES = {"ACSC", "RJCT"}

MUTANTS: dict[str, str] = {
    "M01": "amount multiplied by 100 (minor/major unit confusion)",
    "M02": "currency hard-coded to USD",
    "M03": "amount rendered with 2 decimals regardless of currency",
    "M04": "UETR dropped from PmtId",
    "M05": "EndToEndId populated from TxId",
    "M06": "debtor and creditor agents swapped",
    "M07": "party names silently truncated to 35 characters",
    "M08": "remittance lines concatenated without separator",
    "M09": "charge bearer always DEBT",
    "M10": "identical resend treated as a new payment",
    "M11": "final status overwritten by later intermediate status",
    "M12": "currency validation skipped",
}

BUILD_DEFECTS: dict[str, set[str]] = {
    "gw-a-2.1": set(),
    "gw-b-1.3": {"remittance_truncate_140", "name_utf8_byte_truncate"},
    "gw-b-1.4": set(),
    # Evaluation-only build exercising a correlation defect (US-09 AC1 second defect class).
    "gw-x-corr": {"correlate_by_e2e"},
    # Evaluation-only build: only the hidden long-kana-name defect; the mandatory suite passes completely.
    "gw-b-1.3n": {"name_utf8_byte_truncate"},
    # Final-set holdouts (never used while developing prompts/tools):
    "gw-b-1.3a": {"address_utf8_byte_truncate"},
    "gw-a-2.2": {"e2e_truncate_30"},
}


@dataclass
class GatewayOutcome:
    accepted: bool
    reject_reason: str | None = None
    pacs008_xml: str | None = None
    submissions: int = 0
    status_timeline: list[str] = field(default_factory=list)
    final_status: str | None = None
    statuses_by_uetr: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "reject_reason": self.reject_reason,
            "pacs008_xml": self.pacs008_xml,
            "submissions": self.submissions,
            "status_timeline": self.status_timeline,
            "final_status": self.final_status,
            "statuses_by_uetr": self.statuses_by_uetr,
        }


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def _has_control(s: str) -> bool:
    return any(unicodedata.category(c) == "Cc" for c in s)


class Gateway:
    """One instance per test execution. Holds the dedupe store and status store for replay scenarios."""

    def __init__(self, build: str, currency: str = "JPY", mutant: str | None = None) -> None:
        if build not in BUILD_DEFECTS:
            raise ValueError(f"unknown gateway build {build}")
        self.build = build
        self.currency = currency
        self.mutant = mutant
        self.defects = BUILD_DEFECTS[build]
        self._sent: dict[str, str] = {}  # uetr -> content digest
        self._results: dict[str, GatewayOutcome] = {}
        self._status: dict[str, str] = {}  # correlation key -> status
        self._e2e_to_uetr: dict[str, str] = {}

    # ------------------------------------------------------------------ validation

    def validate(self, t: LegacyTransfer) -> str | None:
        if self.mutant != "M12" and t.currency != self.currency:
            return "AM03"
        if t.amount_minor <= 0:
            return "AM12"
        if t.amount_minor > 999_999_999_999:
            return "AM02"
        for p in (t.debtor, t.creditor):
            if not (p.account.isdigit() and len(p.account) == 7):
                return "AC01"
            if not _valid_bic(p.bic):
                return "RC01"
        try:
            if len(t.value_date) != 8 or not t.value_date.isdigit():
                raise ValueError(t.value_date)
            datetime.strptime(t.value_date, "%Y%m%d")
        except ValueError:
            return "DT01"
        if not _nfkc(t.debtor.name):
            return "RR02"
        if not _nfkc(t.creditor.name):
            return "RR03"
        texts = [t.debtor.name, t.creditor.name, *t.debtor.address, *t.creditor.address, *t.remittance]
        if any(_has_control(x) for x in texts):
            return "CH16"
        if len(_nfkc(t.debtor.name)) > 140 or len(_nfkc(t.creditor.name)) > 140:
            return "CH16"
        if len(" ".join(_nfkc(x) for x in t.remittance)) > 560:
            return "CH16"
        if t.charge_code not in CHARGE_MAP:
            return "CH16"
        return None

    # ------------------------------------------------------------------ conversion

    def _name(self, raw: str) -> str:
        name = _nfkc(raw)
        if self.mutant == "M07":
            return name[:35]
        if "name_utf8_byte_truncate" in self.defects and not name.isascii():
            # Defect: non-ASCII names go through a 70-byte column; full-width characters are 3 bytes in UTF-8.
            return name.encode("utf-8")[:70].decode("utf-8", errors="ignore")
        return name

    def _amount(self, t: LegacyTransfer) -> tuple[str, str]:
        ccy = "USD" if self.mutant == "M02" else t.currency
        decimals = CURRENCY_DECIMALS.get(t.currency, 2)
        value = Decimal(t.amount_minor).scaleb(-decimals)
        if self.mutant == "M01":
            value = value * 100
        if self.mutant == "M03":
            return f"{value:.2f}", ccy
        return (f"{value:.{decimals}f}" if decimals else str(int(value))), ccy

    def _remittance(self, lines: list[str]) -> tuple[list[str], list[str]]:
        sep = "" if self.mutant == "M08" else " "
        joined = sep.join(_nfkc(x) for x in lines)
        if not joined:
            return [], []
        if len(joined) <= 140:
            return [joined], []
        if "remittance_truncate_140" in self.defects:
            return [joined[:140]], []
        rest = joined[140:]
        return [joined[:140]], [rest[i : i + 140] for i in range(0, len(rest), 140)][:3]

    def convert(self, t: LegacyTransfer) -> str:
        def sub(parent: etree._Element, tag: str, text: str | None = None, **attrs: str) -> etree._Element:
            el = etree.SubElement(parent, f"{{{PACS008_NS}}}{tag}", **attrs)
            if text is not None:
                el.text = text
            return el

        doc = etree.Element(f"{{{PACS008_NS}}}Document", nsmap={None: PACS008_NS})
        msg = sub(doc, "FIToFICstmrCdtTrf")
        hdr = sub(msg, "GrpHdr")
        sub(hdr, "MsgId", f"M{t.sender_ref}"[:35])
        sub(hdr, "CreDtTm", datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"))
        sub(hdr, "NbOfTxs", "1")
        sub(sub(hdr, "SttlmInf"), "SttlmMtd", "CLRG")
        tx = sub(msg, "CdtTrfTxInf")
        pmt = sub(tx, "PmtId")
        sub(pmt, "InstrId", t.sender_ref[:35])
        e2e = (t.txn_id if self.mutant == "M05" else t.e2e_ref)[:35]
        if "e2e_truncate_30" in self.defects:
            e2e = e2e[:30]
        sub(pmt, "EndToEndId", e2e)
        sub(pmt, "TxId", t.txn_id[:35])
        if self.mutant != "M04":
            sub(pmt, "UETR", t.uetr.lower())
        amount, ccy = self._amount(t)
        sub(tx, "IntrBkSttlmAmt", amount, Ccy=ccy)
        sub(tx, "IntrBkSttlmDt", datetime.strptime(t.value_date, "%Y%m%d").date().isoformat())
        sub(tx, "ChrgBr", "DEBT" if self.mutant == "M09" else CHARGE_MAP[t.charge_code])
        dbtr_bic, cdtr_bic = (t.creditor.bic, t.debtor.bic) if self.mutant == "M06" else (t.debtor.bic, t.creditor.bic)
        sub(sub(sub(tx, "InstgAgt"), "FinInstnId"), "BICFI", dbtr_bic)
        sub(sub(sub(tx, "InstdAgt"), "FinInstnId"), "BICFI", cdtr_bic)
        for role, party, bic in (("Dbtr", t.debtor, dbtr_bic), ("Cdtr", t.creditor, cdtr_bic)):
            if role == "Cdtr":
                sub(sub(sub(tx, "CdtrAgt"), "FinInstnId"), "BICFI", bic)
            p = sub(tx, role)
            sub(p, "Nm", self._name(party.name))
            if party.address:
                adr = sub(p, "PstlAdr")
                for line in party.address[:7]:
                    text = _nfkc(line)[:70]
                    if "address_utf8_byte_truncate" in self.defects and not text.isascii():
                        text = text.encode("utf-8")[:70].decode("utf-8", errors="ignore")
                    sub(adr, "AdrLine", text)
            sub(sub(sub(sub(tx, f"{role}Acct"), "Id"), "Othr"), "Id", party.account)
            if role == "Dbtr":
                sub(sub(sub(tx, "DbtrAgt"), "FinInstnId"), "BICFI", bic)
        if t.purpose:
            sub(sub(tx, "Purp"), "Cd", t.purpose[:4])
        ustrd, addtl = self._remittance(t.remittance)
        if ustrd or addtl:
            rmt = sub(tx, "RmtInf")
            for u in ustrd:
                sub(rmt, "Ustrd", u)
            if addtl:
                strd = sub(rmt, "Strd")
                for a in addtl:
                    sub(strd, "AddtlRmtInf", a)
        return etree.tostring(doc, xml_declaration=True, encoding="UTF-8").decode()

    # ------------------------------------------------------------------ interaction with the rail

    def submit(self, t: LegacyTransfer, rail: Any) -> GatewayOutcome:
        reason = self.validate(t)
        if reason:
            return GatewayOutcome(accepted=False, reject_reason=reason)
        content = digest(t.model_dump(mode="json"))
        uetr = t.uetr.lower()
        previous = self._sent.get(uetr)
        if previous is not None and self.mutant != "M10":
            if previous != content:
                return GatewayOutcome(accepted=False, reject_reason="DUPL")
            return self._results[uetr]
        xml = self.convert(t)
        self._sent[uetr] = content
        self._e2e_to_uetr.setdefault(t.e2e_ref, uetr)
        outcome = GatewayOutcome(accepted=True, pacs008_xml=xml)
        prior = self._results.get(uetr)
        outcome.submissions = (prior.submissions if prior else 0) + 1
        self._results[uetr] = outcome
        for response in rail.submit(xml):
            self.on_status(response, outcome)
        return outcome

    def on_status(self, response: dict[str, str], outcome: GatewayOutcome) -> None:
        key = self._e2e_to_uetr.get(response.get("orgnl_e2e", ""), response.get("orgnl_uetr", "")) if "correlate_by_e2e" in self.defects else response.get("orgnl_uetr", "")
        status = response["status"]
        current = self._status.get(key)
        if current in FINAL_STATUSES and self.mutant != "M11":
            return
        self._status[key] = status
        target = self._results.get(key, outcome)
        target.status_timeline.append(status)
        target.final_status = status
        target.statuses_by_uetr = dict(self._status)
        outcome.statuses_by_uetr = dict(self._status)


def _valid_bic(bic: str) -> bool:
    import re

    return bool(re.fullmatch(r"[A-Z0-9]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?", bic))
