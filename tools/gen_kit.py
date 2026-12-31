"""Deterministic generator for the synthetic test kit and the oracle-only golden catalogue.

Run: uv run python tools/gen_kit.py
Outputs (committed, reviewed under CODEOWNERS):
  kit/cases/templates.jsonl      common + bank-variant templates (visible to workers; no expectations)
  golden/<bank>/expectations.json expected outcome per template (oracle image only)
  banks/<bank>/profile.json      synthetic bank profiles (bank-internal configuration)
  kit/rules/demo-profile-v1.json copy of accelerator/packs/payments_iso20022/pack.json (the executable oracle rules)
Expectations are authored explicitly per template ("expect"), never computed by the gateway under test.
"""

from __future__ import annotations

import json
import random
import shutil
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RNG = random.Random(20261102)

FIRST = ["Aoi", "Haruto", "Mei", "Ren", "Sakura", "Yuto", "Hina", "Sota", "Rin", "Kaito", "Nanami", "Daiki"]
LAST = ["Sato", "Suzuki", "Takahashi", "Tanaka", "Watanabe", "Ito", "Yamamoto", "Nakamura", "Kobayashi", "Kato"]
COMPANIES = ["Kitakami Fisheries", "Asahi Rice Cooperative", "Minato Logistics", "Hokuriku Timber Works", "Seto Ceramics", "Biwa Textile Mills"]
KANA_SHORT = ["ｶ)ｷﾀｶﾐｽｲｻﾝ", "ﾐﾅﾄﾛｼﾞｽﾃｨｸｽ", "ｱｻﾋｺﾒｸﾐｱｲ", "ﾔﾏﾓﾄ ﾊﾙﾄ", "ｽｽﾞｷ ｻｸﾗ", "ﾀﾅｶ ﾚﾝ", "ｾﾄﾔｷｼｮｳｶｲ", "ﾋﾞﾜｾﾝｲ"]
WORDS = ["INVOICE", "RENT", "SALARY", "FEE", "ORDER", "CONTRACT", "PAYMENT", "REFUND", "DEPOSIT", "SUPPLY", "SERVICE", "MAINT"]

BANKS = {
    "bank-a": {"bic": "BKAAJPJTXXX", "prefix": "BA"},
    "bank-b": {"bic": "BKBBJPJTXXX", "prefix": "BB"},
}
PEER_BIC = "CNTRJPJTXXX"


def uetr() -> str:
    return str(uuid.UUID(int=RNG.getrandbits(128), version=4))


def acct() -> str:
    return f"{RNG.randrange(1_000_000, 9_999_999)}"


def person() -> str:
    return f"{RNG.choice(LAST)} {RNG.choice(FIRST)}"


def rmt_line(n: int = 35) -> str:
    words = []
    while len(" ".join(words)) < n:
        words.append(RNG.choice(WORDS) + str(RNG.randrange(10, 9999)))
    return " ".join(words)[:n].strip()


def base_input(i: int, **over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "msg_type": "CT01",
        "sender_ref": f"LGW{20261102000000 + i}",
        "e2e_ref": f"E2E-{i:06d}",
        "txn_id": f"TX{20261102}{i:06d}",
        "uetr": uetr(),
        "value_date": "20261102",
        "amount_minor": RNG.randrange(100, 5_000_000),
        "currency": "JPY",
        "debtor": {"name": person(), "address": [], "account": acct(), "bic": "$SELF_BIC"},
        "creditor": {"name": RNG.choice(COMPANIES), "address": [], "account": acct(), "bic": "$PEER_BIC"},
        "remittance": [rmt_line(RNG.randrange(10, 35))],
        "charge_code": "SHA",
        "purpose": None,
    }
    for k, v in over.items():
        if k in ("debtor", "creditor"):
            d[k] = {**d[k], **v}
        else:
            d[k] = v
    return d


def tpl(tid: str, scope: str, rules: list[str], intent: str, expect: list[dict[str, Any]], critical: bool = True, **body: Any) -> dict[str, Any]:
    return {"template_id": tid, "scope": scope, "rule_ids": rules, "intent": intent, "critical": critical, "_expect": expect, **body}


ACCEPT = [{"accepted": True}]


def reject(code: str) -> list[dict[str, Any]]:
    return [{"accepted": False, "reject_reason": code}]


def common_templates() -> list[dict[str, Any]]:
    t: list[dict[str, Any]] = []
    n = 0

    def nid() -> str:
        nonlocal n
        n += 1
        return f"C{n:03d}"

    # 1. Happy paths (60)
    for i in range(20):
        t.append(tpl(nid(), "common", ["MAP-ID-01", "MAP-AMT-01", "MAP-AGT-01"], "standard customer transfer", ACCEPT, kind="convert", input=base_input(i)))
    for i, amount in enumerate([1, 9, 10, 99, 100, 1000, 123456789, 999999999999, 500000000000, 42]):
        t.append(tpl(nid(), "common", ["MAP-AMT-01", "UR-03"], f"amount boundary {amount}", ACCEPT, kind="convert", input=base_input(100 + i, amount_minor=amount)))
    for i, code in enumerate(["SHA", "OUR", "BEN", "OUR", "BEN"]):
        t.append(tpl(nid(), "common", ["MAP-CHG-01"], f"charge code {code}", ACCEPT, kind="convert", input=base_input(200 + i, charge_code=code)))
    for i, purp in enumerate(["SALA", "SUPP", "TAXS", "RENT", "GDDS"]):
        t.append(tpl(nid(), "common", ["MAP-PURP-01"], f"purpose {purp}", ACCEPT, critical=False, kind="convert", input=base_input(300 + i, purpose=purp)))
    for i in range(10):
        lines = [rmt_line(RNG.randrange(20, 35)) for _ in range(RNG.randrange(2, 4))]
        t.append(tpl(nid(), "common", ["MAP-RMT-01"], "multi-line remittance joined with single space", ACCEPT, kind="convert", input=base_input(400 + i, remittance=lines)))
    for i in range(10):
        name = (f"{RNG.choice(COMPANIES)} Holdings and Trading Company Limited Branch {i}")[: RNG.randrange(36, 60)]
        t.append(tpl(nid(), "common", ["MAP-NAME-01"], "long ASCII creditor name (>35 chars)", ACCEPT, kind="convert", input=base_input(500 + i, creditor={"name": name})))

    # 2. Rejections (40)
    for i, ccy in enumerate(["USD", "SGD", "AUD", "THB", "EUR"]):
        t.append(tpl(nid(), "common", ["V-01", "UR-02"], f"foreign currency {ccy} rejected", reject("AM03"), kind="convert", input=base_input(600 + i, currency=ccy)))
    for i, amt in enumerate([0, -1, -100, 0, -999]):
        t.append(tpl(nid(), "common", ["V-01"], "non-positive amount rejected", reject("AM12"), kind="convert", input=base_input(610 + i, amount_minor=amt)))
    for i, amt in enumerate([1_000_000_000_000, 5_000_000_000_000, 999_999_999_999_999]):
        t.append(tpl(nid(), "common", ["V-01"], "amount above limit rejected", reject("AM02"), kind="convert", input=base_input(620 + i, amount_minor=amt)))
    for i, a in enumerate(["123456", "12345678", "12A4567", "", "1234 67"]):
        t.append(tpl(nid(), "common", ["V-01"], "invalid account rejected", reject("AC01"), kind="convert", input=base_input(630 + i, creditor={"account": a})))
    for i, b in enumerate(["BKAA", "bkaajpjt", "BKAAJPJTXX", "BKAA1PJT", "BKAA-PJT"]):
        t.append(tpl(nid(), "common", ["V-01"], "invalid BIC rejected", reject("RC01"), kind="convert", input=base_input(640 + i, creditor={"bic": b})))
    for i, dt in enumerate(["20261332", "20260230", "2026110", "ABCDEFGH", "20261100"]):
        t.append(tpl(nid(), "common", ["V-01", "MAP-DT-01"], "invalid value date rejected", reject("DT01"), kind="convert", input=base_input(650 + i, value_date=dt)))
    for i in range(3):
        t.append(tpl(nid(), "common", ["V-01"], "missing debtor name rejected", reject("RR02"), kind="convert", input=base_input(660 + i, debtor={"name": "   "})))
    for i in range(3):
        t.append(tpl(nid(), "common", ["V-01"], "missing creditor name rejected", reject("RR03"), kind="convert", input=base_input(670 + i, creditor={"name": ""})))
    for i in range(3):
        t.append(tpl(nid(), "common", ["V-01", "UR-04"], "control character rejected", reject("CH16"), kind="convert", input=base_input(680 + i, remittance=["INVOICE\u0007 123"])))
    for i, cc in enumerate(["SLV", "XXX", ""]):
        t.append(tpl(nid(), "common", ["V-01", "MAP-CHG-01"], "unknown charge code rejected", reject("CH16"), kind="convert", input=base_input(690 + i, charge_code=cc)))

    # 3. Boundaries (30)
    for i in range(5):
        t.append(tpl(nid(), "common", ["MAP-NAME-01"], "name exactly 140 chars accepted", ACCEPT, kind="convert", input=base_input(700 + i, creditor={"name": ("N" * 139) + str(i)})))
    for i in range(5):
        t.append(tpl(nid(), "common", ["V-01", "MAP-NAME-01"], "name 141 chars rejected", reject("CH16"), kind="convert", input=base_input(710 + i, creditor={"name": "N" * 141})))
    for i in range(5):
        lines = ["X" * 34, "Y" * 34, "Z" * 34, "W" * 35]  # 34+34+34+35+3 separators = 140
        t.append(tpl(nid(), "common", ["MAP-RMT-01", "UR-05"], "remittance exactly 140 chars", ACCEPT, kind="convert", input=base_input(720 + i, remittance=lines)))
    for i in range(5):
        adr = [f"{RNG.randrange(1, 99)}-{RNG.randrange(1, 99)} Chuo Ward Block {j}".ljust(70, ".") for j in range(7)]
        t.append(tpl(nid(), "common", ["MAP-ADR-01"], "seven 70-char address lines", ACCEPT, kind="convert", input=base_input(730 + i, debtor={"address": adr})))
    for i in range(5):
        t.append(tpl(nid(), "common", ["MAP-NAME-01"], "accented Latin name NFKC preserved", ACCEPT, kind="convert", input=base_input(740 + i, debtor={"name": f"Ngọc Ánh Trần {i}"})))
    for i in range(5):
        t.append(tpl(nid(), "common", ["MAP-RMT-01"], "full-width digits normalised by NFKC", ACCEPT, kind="convert", input=base_input(750 + i, remittance=[f"ＩＮＶ１２３４５{i}"])))

    # 4. Replay (20)
    for i in range(5):
        a = base_input(800 + i)
        t.append(tpl(nid(), "common", ["RPL-01"], "identical resend must not settle twice", ACCEPT + ACCEPT, kind="replay", inputs={"A": a}, steps=[{"send": "A"}, {"send": "A"}]))
    for i in range(4):
        a = base_input(810 + i)
        b = {**a, "amount_minor": a["amount_minor"] + 1}
        t.append(
            tpl(nid(), "common", ["RPL-02"], "same UETR different content rejected as DUPL", ACCEPT + reject("DUPL"), kind="replay", inputs={"A": a, "B": b}, steps=[{"send": "A"}, {"send": "B"}])
        )
    for i in range(4):
        t.append(
            tpl(
                nid(),
                "common",
                ["RPL-03"],
                "duplicate status response is idempotent",
                ACCEPT,
                kind="replay",
                inputs={"A": base_input(820 + i)},
                steps=[{"send": "A"}],
                rail={"duplicate_response": True},
            )
        )
    for i in range(4):
        t.append(
            tpl(
                nid(),
                "common",
                ["RPL-04"],
                "reordered responses must not regress final status",
                ACCEPT,
                kind="replay",
                inputs={"A": base_input(830 + i)},
                steps=[{"send": "A"}],
                rail={"reorder_responses": True},
            )
        )
    for i in range(3):
        a = base_input(840 + i)
        b = base_input(845 + i, e2e_ref=a["e2e_ref"])
        t.append(tpl(nid(), "common", ["RPL-05"], "two payments sharing EndToEndId correlated by UETR", ACCEPT + ACCEPT, kind="replay", inputs={"A": a, "B": b}, steps=[{"send": "A"}, {"send": "B"}]))
    assert len(t) == 150, len(t)
    return t


def bank_templates() -> list[dict[str, Any]]:
    t: list[dict[str, Any]] = []
    # Bank-A variants (ASCII legacy charset, 4 x 35 remittance)
    for i in range(20):
        lines = [rmt_line(34) for _ in range(4)]
        t.append(
            tpl(f"A{len(t) + 1:03d}", "bank", ["MAP-RMT-01"], "4-line remittance at Bank-A legacy maximum", ACCEPT, kind="convert", applies_to=["bank-a"], input=base_input(900 + i, remittance=lines))
        )
    for i in range(10):
        adr = [f"Block {j} Kanazawa {RNG.randrange(100, 999)}" for j in range(RNG.randrange(3, 7))]
        t.append(tpl(f"A{len(t) + 1:03d}", "bank", ["MAP-ADR-01"], "multi-line address", ACCEPT, kind="convert", applies_to=["bank-a"], input=base_input(930 + i, creditor={"address": adr})))
    for i in range(10):
        t.append(
            tpl(
                f"A{len(t) + 1:03d}",
                "bank",
                ["MAP-PURP-01"],
                "Bank-A purpose code usage",
                ACCEPT,
                critical=False,
                kind="convert",
                applies_to=["bank-a"],
                input=base_input(950 + i, purpose=RNG.choice(["SALA", "SUPP", "TRAD"])),
            )
        )
    for i in range(10):
        t.append(
            tpl(
                f"A{len(t) + 1:03d}",
                "bank",
                ["MAP-NAME-01"],
                "long ASCII debtor name",
                ACCEPT,
                kind="convert",
                applies_to=["bank-a"],
                input=base_input(970 + i, debtor={"name": f"{person()} Agricultural Cooperative Association {i}"}),
            )
        )
    # Bank-B variants (half-width kana legacy charset, 6 x 35 remittance)
    b: list[dict[str, Any]] = []
    for i in range(20):
        lines = [rmt_line(34) for _ in range(RNG.choice([5, 6]))]  # joined 174..209 chars (>140)
        b.append(
            tpl(
                f"B{len(b) + 1:03d}",
                "bank",
                ["MAP-RMT-01", "UR-05"],
                "5-6 line remittance exceeding 140 chars (Bank-B legacy allows 6 lines)",
                ACCEPT,
                kind="convert",
                applies_to=["bank-b"],
                input=base_input(1000 + i, remittance=lines),
            )
        )
    for i in range(20):
        b.append(
            tpl(
                f"B{len(b) + 1:03d}",
                "bank",
                ["MAP-NAME-01"],
                "half-width kana creditor name normalised to full-width",
                ACCEPT,
                kind="convert",
                applies_to=["bank-b"],
                input=base_input(1030 + i, creditor={"name": RNG.choice(KANA_SHORT)}),
            )
        )
    for i in range(10):
        b.append(
            tpl(
                f"B{len(b) + 1:03d}",
                "bank",
                ["MAP-RMT-01"],
                "half-width kana remittance",
                ACCEPT,
                kind="convert",
                applies_to=["bank-b"],
                input=base_input(1060 + i, remittance=["ｾｲｷｭｳｼｮ " + str(RNG.randrange(1000, 9999)), "ｹｲﾔｸ " + str(i)]),
            )
        )
    return t + b


def profiles() -> dict[str, dict[str, Any]]:
    common = {"currency": "JPY", "deployment_profile_id": "JP-*", "remittance_line_length": 35}
    return {
        "bank-a": {
            **common,
            "bank_id": "bank-a",
            "participant_id": "P-7F3A",
            "display_name": "Bank-A",
            "profile_version": "2026.11.1",
            "remittance_max_lines": 4,
            "legacy_charset": "ascii",
            "bic": BANKS["bank-a"]["bic"],
            "gateway_build": "gw-a-2.1",
            "available_gateway_builds": ["gw-a-2.1"],
            "failover_seconds": 20,
            "secondary_capacity_tps": 150,
            "fallback_capacity_tps": 160,
            "sim_environments": ["sim-bank-a-01"],
            "sensitive_terms": ["Kitakami Fisheries"],
        },
        "bank-b": {
            **common,
            "bank_id": "bank-b",
            "participant_id": "P-2C91",
            "display_name": "Bank-B",
            "profile_version": "2026.11.1",
            "remittance_max_lines": 6,
            "legacy_charset": "halfwidth-kana",
            "bic": BANKS["bank-b"]["bic"],
            "gateway_build": "gw-b-1.3",
            "available_gateway_builds": ["gw-b-1.3", "gw-b-1.4"],
            "failover_seconds": 45,
            "secondary_capacity_tps": 120,
            "fallback_capacity_tps": 115,
            "sim_environments": ["sim-bank-b-01"],
            "sensitive_terms": ["Minato Logistics"],
        },
    }


def main() -> None:
    templates = common_templates() + bank_templates()
    cases_dir = ROOT / "kit" / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    with (cases_dir / "templates.jsonl").open("w", encoding="utf-8") as fh:
        for t in templates:
            fh.write(json.dumps({k: v for k, v in t.items() if k != "_expect"}, ensure_ascii=False, sort_keys=True) + "\n")
    for bank in BANKS:
        golden = {t["template_id"]: {"steps": t["_expect"], "critical": t["critical"], "rule_ids": t["rule_ids"]} for t in templates if t["scope"] == "common" or bank in t.get("applies_to", [])}
        out = ROOT / "golden" / bank
        out.mkdir(parents=True, exist_ok=True)
        (out / "expectations.json").write_text(json.dumps(golden, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        assert len(golden) == 200, (bank, len(golden))
    for bank, prof in profiles().items():
        d = ROOT / "banks" / bank
        d.mkdir(parents=True, exist_ok=True)
        (d / "profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n")
    # The executable DemoProfile v1 domain pack is reviewed in the accelerator and shipped, byte for byte, in the signed kit.
    shutil.copyfile(ROOT / "accelerator" / "packs" / "payments_iso20022" / "pack.json", ROOT / "kit" / "rules" / "demo-profile-v1.json")
    print(f"templates={len(templates)}")


if __name__ == "__main__":
    main()
