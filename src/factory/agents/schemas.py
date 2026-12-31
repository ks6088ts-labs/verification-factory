"""Typed tool contracts for agents. The shared SDK binding turns these into JSON schemas, so malformed calls are rejected at the
function-call boundary instead of reaching business code (found necessary by EV-MODEL v3: models copied catalogue
ranges into parameters)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Field_ = Literal["remittance", "creditor_name", "debtor_name", "address", "e2e_ref", "txn_id", "sender_ref"]
Charset = Literal["ascii", "halfwidth-kana", "fullwidth-kana", "latin-accented"]


class ProbeSpec(BaseModel):
    """One probe with SINGLE values (not ranges). Only the parameters relevant to probe_id are used."""

    model_config = ConfigDict(extra="forbid")
    probe_id: Literal["text_length", "remittance_lines", "amount_edge", "resend", "response_pattern", "identifier_edge"]
    field: Field_ | None = Field(None, description="text_length: remittance|creditor_name|debtor_name|address; identifier_edge: e2e_ref|txn_id|sender_ref")
    length: int | None = Field(None, ge=1, le=600, description="exact character count")
    charset: Charset | None = None
    lines: int | None = Field(None, ge=1, le=8)
    line_length: int | None = Field(None, ge=1, le=35)
    kind: Literal["min_unit", "max_allowed", "over_max", "zero", "negative", "large_round"] | None = None
    variant: Literal["identical", "same_uetr_changed_amount", "same_uetr_changed_creditor", "duplicate_response", "reordered_responses", "shared_e2e_pair", "shared_e2e_triple"] | None = None

    def to_probe(self) -> dict[str, Any]:
        params = {k: v for k, v in self.model_dump().items() if k != "probe_id" and v is not None}
        return {"probe_id": self.probe_id, "params": params}


class DefectReport(BaseModel):
    model_config = ConfigDict(extra="ignore")
    rule_id: str
    field: str
    condition: str = Field(description="what triggers the defect, e.g. 'non-ASCII names longer than 23 characters'")
    evidence_case_ids: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    path: str = Field(description="path relative to the asset root, e.g. src/LGWRMT02.cbl")
    line: int = Field(ge=1, description="exact line number shown by read_asset")


class CatalogClaim(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["flow", "dependency", "edge_case", "unresolved", "risk"]
    text: str
    components: list[str] = Field(default_factory=list, description="identifiers that appear on or next to the cited lines")
    citations: list[Citation] = Field(default_factory=list, description="at least one; uncited claims are marked Unverified")


class DrillFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scenario: str
    intensity: float
    passed: bool
    reasons: list[str] = Field(default_factory=list)


def as_dict(obj: Any) -> dict[str, Any]:
    return obj.model_dump() if isinstance(obj, BaseModel) else dict(obj)
