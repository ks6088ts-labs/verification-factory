"""Synthetic legacy gateway message format ("LGW-1"), documented in synthetic/legacy-gateway/README.md.

This is fabricated for the MVP; it is not any real rail's legacy format.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LegacyParty(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    address: list[str] = Field(default_factory=list)
    account: str
    bic: str


class LegacyTransfer(BaseModel):
    """Inputs may be deliberately invalid (negative tests), so fields are loosely typed and validated by the gateway."""

    model_config = ConfigDict(extra="forbid")
    msg_type: str = "CT01"
    sender_ref: str
    e2e_ref: str
    txn_id: str
    uetr: str
    value_date: str  # YYYYMMDD
    amount_minor: int
    currency: str
    debtor: LegacyParty
    creditor: LegacyParty
    remittance: list[str] = Field(default_factory=list)
    charge_code: str = "SHA"
    purpose: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LegacyTransfer:
        return cls.model_validate(data)


CHARGE_MAP = {"SHA": "SHAR", "OUR": "DEBT", "BEN": "CRED"}
