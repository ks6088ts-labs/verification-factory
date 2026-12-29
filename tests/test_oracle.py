"""US-06/07/08, NFR-02/03: independent oracle."""

from __future__ import annotations

import copy

import pytest

from factory.config import get_settings
from factory.kit.suite import generate_suite
from factory.oracle.engine import Oracle
from factory.runtime import bank_profile
from factory.sut.gateway import MUTANTS
from factory.sut.runner import execute_case


@pytest.fixture(scope="module")
def suites():
    s = get_settings()
    return {b: (generate_suite(s.kit_dir, bank_profile(b)), Oracle(s.kit_dir, s.golden_dir, b)) for b in ("bank-a", "bank-b")}


def test_us05_suite_has_common_and_bank_specific_cases(suites):
    a, _ = suites["bank-a"]
    b, _ = suites["bank-b"]
    assert len(a) == len(b) == 200
    assert sum(c["scope"] == "common" for c in a) == 150
    assert {c["template_id"] for c in a if c["scope"] == "bank"}.isdisjoint({c["template_id"] for c in b if c["scope"] == "bank"})
    assert all(c["rule_ids"] and c["intent"] for c in a + b)


@pytest.mark.parametrize(("bank", "build"), [("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4")])
def test_nfr02_correct_build_has_no_false_rejects(suites, bank, build):
    suite, oracle = suites[bank]
    assert all(oracle.evaluate(c, execute_case(c, build))["qualification"] == "Passed" for c in suite)


@pytest.mark.parametrize("bank", ["bank-a", "bank-b"])
@pytest.mark.parametrize("mutant", sorted(MUTANTS))
def test_nfr02_every_critical_mutant_is_killed(suites, bank, mutant):
    suite, oracle = suites[bank]
    build = "gw-a-2.1" if bank == "bank-a" else "gw-b-1.4"
    assert any(oracle.evaluate(c, execute_case(c, build, mutant=mutant))["qualification"] == "Failed" for c in suite)


def test_us07_bank_b_semantic_loss_is_detected_although_xsd_valid(suites):
    suite, oracle = suites["bank-b"]
    verdicts = [oracle.evaluate(c, execute_case(c, "gw-b-1.3")) for c in suite]
    failed = [v for v in verdicts if v["qualification"] == "Failed"]
    assert len(failed) == 20
    for v in failed:
        assert v["layers"]["L1"]["outcome"] == "Pass"  # schema-valid XML
        assert v["layers"]["L4"]["findings"][0]["rule_id"] == "MAP-RMT-01"
        assert v["layers"]["L4"]["findings"][0]["kind"] == "truncated"


def test_us06_ac3_missing_xsd_is_incomplete_never_pass(suites, tmp_path):
    import shutil

    from factory.kit.schemas import load_schema

    s = get_settings()
    kit = tmp_path / "kit"
    shutil.copytree(s.kit_dir, kit, ignore=shutil.ignore_patterns("iso20022"))
    load_schema.cache_clear()
    oracle = Oracle(kit, s.golden_dir, "bank-a")
    suite, _ = suites["bank-a"]
    v = oracle.evaluate(suite[0], execute_case(suite[0], "gw-a-2.1"))
    assert v["layers"]["L1"]["outcome"] == "Incomplete"
    assert v["qualification"] == "Incomplete"


def test_us06_oracle_error_is_error_not_pass(suites):
    _suite, oracle = suites["bank-a"]
    broken = {"case_id": "X", "input": {"bad": True}}
    v = oracle.evaluate(broken, {"outcomes": [{"accepted": True, "pacs008_xml": "<x/>"}]})
    assert v["qualification"] != "Passed"


def test_us06_ac2_amount_change_with_valid_xml_fails(suites):
    suite, oracle = suites["bank-a"]
    case = next(c for c in suite if c["template_id"] == "C001")
    obs = execute_case(case, "gw-a-2.1", mutant="M01")
    v = oracle.evaluate(case, obs)
    assert v["layers"]["L1"]["outcome"] == "Pass"
    assert any(f["rule_id"] == "MAP-AMT-01" for f in v["layers"]["L3"]["findings"])


def test_us08_resend_conflict_and_order(suites):
    suite, oracle = suites["bank-a"]
    by_rule = {r: [c for c in suite if r in c["rule_ids"]] for r in ("RPL-01", "RPL-02", "RPL-04", "RPL-05")}
    assert all(by_rule.values())
    assert oracle.evaluate(by_rule["RPL-01"][0], execute_case(by_rule["RPL-01"][0], "gw-a-2.1", mutant="M10"))["qualification"] == "Failed"
    assert oracle.evaluate(by_rule["RPL-04"][0], execute_case(by_rule["RPL-04"][0], "gw-a-2.1", mutant="M11"))["qualification"] == "Failed"
    assert oracle.evaluate(by_rule["RPL-05"][0], execute_case(by_rule["RPL-05"][0], "gw-x-corr"))["qualification"] == "Failed"


def test_nfr03_verdicts_are_reproducible(suites):
    suite, oracle = suites["bank-b"]
    runs = [[oracle.evaluate(c, execute_case(c, "gw-b-1.3"))["layers"] for c in suite[:60]] for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]


def test_xml_hardening_rejects_entities():
    from factory.iso.xmlsafe import UnsafeXml, parse_secure

    with pytest.raises(UnsafeXml):
        parse_secure(b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')
    with pytest.raises(UnsafeXml):
        parse_secure(b"<a>" + b"x" * 300_000 + b"</a>")


def test_oracle_does_not_import_gateway():
    import ast
    from pathlib import Path

    import factory.oracle.engine as eng
    import verigate.engine as generic
    import verigate.expr as expressions

    for mod in (eng, generic, expressions):
        tree = ast.parse(Path(mod.__file__).read_text())
        imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not any(m and m.startswith("factory.sut") for m in imported)


def test_golden_not_shipped_in_app_image():
    from pathlib import Path

    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    app_stage = dockerfile.split("FROM base AS app")[1].split("FROM ")[0]
    assert "golden" not in app_stage


def test_probe_cases_have_no_golden_and_use_reference(suites):
    from factory.agents.probes import build_probe_cases, load_catalog

    s = get_settings()
    cat = load_catalog(s.kit_dir)
    prof = bank_profile("bank-b")
    case = build_probe_cases({"probe_id": "text_length", "params": {"field": "creditor_name", "length": 30, "charset": "halfwidth-kana"}}, cat, prof, 1)[0]
    _, oracle = suites["bank-b"]
    v_bad = oracle.evaluate(case, execute_case(case, "gw-b-1.3"))
    v_ok = oracle.evaluate(case, execute_case(case, "gw-b-1.4"))
    assert v_bad["expectation_source"] == "reference"
    assert v_bad["qualification"] == "Failed" and v_ok["qualification"] == "Passed"


def test_probe_validation_rejects_out_of_range():
    from factory.agents.probes import ProbeError, build_probe_cases, load_catalog

    cat = load_catalog(get_settings().kit_dir)
    prof = bank_profile("bank-a")
    for bad in (
        {"probe_id": "shell", "params": {}},
        {"probe_id": "text_length", "params": {"field": "remittance", "length": 10_000}},
        {"probe_id": "text_length", "params": {"field": "../etc", "length": 3}},
    ):
        with pytest.raises(ProbeError):
            build_probe_cases(copy.deepcopy(bad), cat, prof, 1)


def test_new_participant_needs_only_data(suites, tmp_path):
    """Adding a third bank is configuration: a profile with its own BIC, no code change, reference expectations."""
    from factory.config import get_settings
    from factory.contracts import BankProfile
    from factory.runtime import bank_profile

    s = get_settings()
    profile = BankProfile.model_validate({**bank_profile("bank-a").model_dump(), "bank_id": "bank-c", "bic": "BKCCJPJTXXX", "legacy_charset": "fullwidth-kana"})
    suite = generate_suite(s.kit_dir, profile)
    oracle = Oracle(s.kit_dir, s.golden_dir, "bank-c")
    assert oracle.golden == {}
    assert all(c["input"]["debtor"]["bic"] == "BKCCJPJTXXX" for c in suite if c["kind"] == "convert" and c["input"]["debtor"]["bic"].startswith("BK"))
    verdicts = [oracle.evaluate(c, execute_case(c, "gw-a-2.1")) for c in suite]
    assert {v["expectation_source"] for v in verdicts} == {"reference"}
    assert all(v["qualification"] == "Passed" for v in verdicts)
