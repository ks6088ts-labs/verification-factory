"""Functional interbank rail twin: accepts pacs.008, settles in a ledger, answers with pacs.002 (ACSP then ACSC).

Scenario switches reproduce interbank-interface behaviour needed for replay tests (US-08): duplicate responses,
reordered responses and rejection of every payment. Delays, timeouts and partial rejection are not modelled; a pack
that needs them must add a scenario switch and a replay expectation (see ADR-I11 "known limits").
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from lxml import etree

from factory.iso.xmlsafe import PACS002_NS, PACS008_NS, parse_secure, text


@dataclass
class RailScenario:
    duplicate_response: bool = False
    reorder_responses: bool = False
    reject_all: str | None = None


@dataclass
class Settlement:
    uetr: str
    amount: Decimal
    currency: str
    count: int = 0


@dataclass
class RailTwin:
    scenario: RailScenario = field(default_factory=RailScenario)
    ledger: dict[str, Settlement] = field(default_factory=dict)
    received: int = 0

    def submit(self, pacs008_xml: str) -> list[dict[str, str]]:
        self.received += 1
        root = parse_secure(pacs008_xml.encode())
        msg_id = text(root, "FIToFICstmrCdtTrf/GrpHdr/MsgId", PACS008_NS) or ""
        e2e = text(root, "FIToFICstmrCdtTrf/CdtTrfTxInf/PmtId/EndToEndId", PACS008_NS) or ""
        tx_id = text(root, "FIToFICstmrCdtTrf/CdtTrfTxInf/PmtId/TxId", PACS008_NS) or ""
        uetr = text(root, "FIToFICstmrCdtTrf/CdtTrfTxInf/PmtId/UETR", PACS008_NS) or f"missing-{uuid.uuid4()}"
        amt_el = root.find(f"{{{PACS008_NS}}}FIToFICstmrCdtTrf/{{{PACS008_NS}}}CdtTrfTxInf/{{{PACS008_NS}}}IntrBkSttlmAmt")
        amount = Decimal(amt_el.text or "0") if amt_el is not None else Decimal(0)
        ccy = amt_el.get("Ccy", "") if amt_el is not None else ""
        if self.scenario.reject_all:
            statuses = [("RJCT", self.scenario.reject_all)]
        else:
            entry = self.ledger.setdefault(uetr, Settlement(uetr, amount, ccy))
            entry.count += 1
            statuses = [("ACSP", None), ("ACSC", None)]
        if self.scenario.reorder_responses:
            statuses = list(reversed(statuses))
        if self.scenario.duplicate_response:
            statuses = statuses + statuses[-1:]
        return [self._pacs002(msg_id, e2e, tx_id, uetr, s, r) for s, r in statuses]

    def _pacs002(self, msg_id: str, e2e: str, tx_id: str, uetr: str, status: str, reason: str | None) -> dict[str, str]:
        def sub(parent: etree._Element, tag: str, value: str | None = None) -> etree._Element:
            el = etree.SubElement(parent, f"{{{PACS002_NS}}}{tag}")
            if value is not None:
                el.text = value
            return el

        doc = etree.Element(f"{{{PACS002_NS}}}Document", nsmap={None: PACS002_NS})
        rpt = sub(doc, "FIToFIPmtStsRpt")
        hdr = sub(rpt, "GrpHdr")
        sub(hdr, "MsgId", f"S{uuid.uuid4().hex[:20]}")
        sub(hdr, "CreDtTm", datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"))
        tx = sub(rpt, "TxInfAndSts")
        grp = sub(tx, "OrgnlGrpInf")
        sub(grp, "OrgnlMsgId", msg_id)
        sub(grp, "OrgnlMsgNmId", "pacs.008.001.08")
        sub(tx, "OrgnlEndToEndId", e2e)
        sub(tx, "OrgnlTxId", tx_id)
        if not uetr.startswith("missing-"):
            sub(tx, "OrgnlUETR", uetr)
        sub(tx, "TxSts", status)
        if reason:
            sub(sub(sub(tx, "StsRsnInf"), "Rsn"), "Cd", reason)
        xml = etree.tostring(doc, xml_declaration=True, encoding="UTF-8")
        parsed = parse_secure(xml)
        base = "FIToFIPmtStsRpt/TxInfAndSts/"
        return {
            "xml": xml.decode(),
            "orgnl_e2e": text(parsed, base + "OrgnlEndToEndId", PACS002_NS) or "",
            "orgnl_uetr": text(parsed, base + "OrgnlUETR", PACS002_NS) or "",
            "status": text(parsed, base + "TxSts", PACS002_NS) or "",
        }
