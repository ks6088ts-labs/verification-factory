"""UC-01..UC-05 end to end over HTTP (local dev auth), plus Easy Auth principal parsing."""

from __future__ import annotations

import base64
import json
import re
import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request


def test_local_federation_user_switch_has_a_working_route(env):
    from fastapi import FastAPI

    from factory.web.bank_app import create_bank_app
    from factory.web.common import add_local_index
    from factory.web.fed_app import create_fed_app

    root = FastAPI()
    root.mount("/bank-a", create_bank_app("bank-a"))
    root.mount("/fed", create_fed_app())
    add_local_index(root)
    client = TestClient(root)
    start = client.get("/")
    assert start.status_code == 200 and 'href="/bank-a/dev/login?user=bob"' in start.text and 'href="/fed/"' in start.text
    page = client.get("/fed/", headers={"x-dev-user": "alice"})
    login_url = re.search(r'href="([^"]+)">switch user', page.text).group(1)
    assert client.get(login_url).status_code == 200
    # Switching keeps the page; a person without a role in the bank lands where they can work; no redirect leaves the site.
    assert client.get(f"{login_url}?user=dave&next=/fed/monitor", follow_redirects=False).headers["location"] == "/fed/monitor"
    assert client.get(f"{login_url}?user=dave", follow_redirects=False).headers["location"] == "/fed/"
    for target in ("//evil.example", "https://evil.example", "/\\evil.example", "/bank-a/../../x", "/a//evil.example"):
        assert client.get(login_url, params={"user": "alice", "next": target}, follow_redirects=False).headers["location"] == "/bank-a/"
    # Each portal serves the assets its pages link to.
    for portal in ("/bank-a/", "/fed/"):
        html = client.get(portal, headers={"x-dev-user": "alice"}).text
        assets = re.findall(r'(?:href|src)="(/[^"]+/static/[^"]+)"', html)
        assert len(assets) == 2 and all(url.startswith(f"{portal}static/") and client.get(url).status_code == 200 for url in assets)


def test_run_page_guides_each_role_and_offers_only_usable_steps(env, monkeypatch):
    _sync_dispatch(monkeypatch)
    from datetime import timedelta

    from factory.canonical import utcnow
    from factory.db import SimPermitRow
    from factory.eval.harness import _permit
    from factory.runtime import bank_db
    from factory.web.bank_app import create_bank_app

    client = TestClient(create_bank_app("bank-a"))
    permit, expired = _permit("bank-a"), _permit("bank-a")
    with bank_db("bank-a").session() as s:
        s.get(SimPermitRow, expired).expires_at = utcnow() - timedelta(hours=1)
    form = {"idempotency_key": str(uuid.uuid4()), "gateway_build": "gw-a-2.1", "ai_mode": "baseline", "permit_id": permit}
    url = client.post("/runs", data=form, headers={"x-dev-user": "alice"}, follow_redirects=False).headers["location"]

    def page(user):
        return client.get(url, headers={"x-dev-user": user}).text

    # Before the expert review: only the expert can act, and resuming is not offered because it would not continue.
    assert "Your turn" in page("expert") and f'action="{url}/catalog-review"' in page("expert")
    assert "Waiting for: Legacy expert" in page("alice") and "Resume with permit" not in page("alice")
    assert "Continue as Expert" in page("alice")
    run = client.get(f"/api{url}", headers={"x-dev-user": "alice"}).json()
    review = {"state_version": run["state_version"], "catalog_sha256": run["steps"]["a1_understanding"]["artifact_sha256"], "decision": "Approved", "reasons": "ok"}
    assert client.post(f"/api{url}/catalog-review", json=review, headers={"x-dev-user": "expert"}).status_code == 201
    ready = page("alice")
    assert "Your turn" in ready and f'action="{url}/resume"' in ready
    assert f'value="{permit}"' in ready and expired not in ready
    assert "Waiting for: Bank operator" in page("expert") and f'action="{url}/catalog-review"' not in page("expert")
    # The page state the browser compares with the API must match, or every poll would reload the page.
    run = client.get(f"/api{url}", headers={"x-dev-user": "alice"}).json()
    state = "|".join(str(run[k] or "") for k in ("status", "qualification", "reason", "state_version")) + f"|{len(run['steps'])}"
    assert f'data-state="{state}"' in ready
    assert client.post(f"{url}/resume", data={"permit_id": permit}, headers={"x-dev-user": "alice"}, follow_redirects=False).status_code == 303
    assert "data-refresh" not in page("alice") and "Waiting for: Bank auditor" in page("alice") and "Your turn" in page("bob")


def test_package_guidance_follows_review_and_receipt_state():
    from datetime import timedelta
    from types import SimpleNamespace as NS

    from factory.auth import Principal
    from factory.canonical import utcnow
    from factory.web.guidance import package_next_step

    now = utcnow()
    operator, auditor = Principal("op", "Op", {"Bank.b.Operator"}), Principal("au", "Au", {"Bank.b.Auditor"})
    both = Principal("op", "Op", {"Bank.b.Operator", "Bank.b.Auditor"})
    run = NS(requested_by="op")

    def step(who, status="Accepted", receipts=(), **kw):
        return package_next_step("b", NS(review_status=status, kind="readiness"), run, who, receipts=receipts, reviewed_at=now, **kw)

    def receipt(status="Issued", sent="Sent", minutes=1, **payload):
        return NS(status=status, send_status=sent, issued_at=now + timedelta(minutes=minutes), payload=payload)

    assert step(auditor, "Pending").can_act and not step(operator, "Pending").can_act
    assert not step(both, "Pending").can_act and step(both, "Pending", demo=True).can_act  # nobody reviews their own run
    assert step(operator).action == "share" and step(operator).can_act
    # A receipt sent before the review, or one that did not arrive, still has to be shared.
    assert step(operator, receipts=[receipt(minutes=-1, readiness="Unknown")]).action == "share"
    assert step(operator, receipts=[receipt(sent="Failed", readiness="Ready")]).action == "share"
    assert step(operator, receipts=[receipt(readiness="Ready")]).title.endswith("as ready")
    failed = step(operator, receipts=[receipt(readiness="NotReady", reason_codes=["MANDATORY_FAILED", "NEW_CODE"])])
    assert "not ready" in failed.title and "Mandatory tests failed." in failed.detail and "NEW_CODE" in failed.detail
    assert step(operator, integrity_ok=False).tone == "blocked"


def test_wave_guidance_never_suggests_approval_without_readiness():
    from types import SimpleNamespace as NS

    from factory.auth import Principal
    from factory.web.guidance import wave_next_step

    cab, pmo = Principal("c1", "C1", {"Federation.CAB"}), Principal("p1", "P1", {"Federation.PMO", "Federation.CAB"})
    planning = NS(status="AwaitingDecision")
    ready = NS(status="Open", created_by="p1", payload={"readiness": "Ready", "cab_quorum": 2})
    not_ready = NS(status="Open", created_by="p1", payload={"readiness": "NotReady", "cab_quorum": 2})
    assert wave_next_step("Ready", planning, ready, cab).can_act and not wave_next_step("Ready", planning, ready, pmo).can_act
    assert not wave_next_step("Ready", planning, ready, cab, approvers=["c1"]).can_act  # one vote per person
    assert "approval is not possible" in wave_next_step("NotReady", planning, not_ready, cab).detail
    for readiness in ("Unknown", "NotReady"):  # readiness was lost after the freeze
        step = wave_next_step(readiness, planning, ready, cab)
        assert "approvals" not in step.title and "approval is not possible" in step.detail
        assert wave_next_step(readiness, NS(status="Planning"), None, pmo).tone == "blocked"
    assert wave_next_step("Ready", NS(status="Suspended"), ready, cab, open_alerts=1).action == "monitor"
    assert wave_next_step("Ready", NS(status="Suspended"), ready, pmo).action == "freeze"


def test_every_reason_code_has_a_plain_explanation():
    from factory.contracts import Reason
    from factory.web.guidance import REASONS, explain, explained_codes

    assert not [r.value for r in Reason if r.value not in REASONS]
    assert explain("SomethingNew") == ""
    assert [c for c, _ in explained_codes("permit refused: ProductionTarget, LimitExceeded")] == ["ProductionTarget", "LimitExceeded"]


def _sync_dispatch(monkeypatch):
    from factory.orchestrator import Orchestrator
    from factory.web import bank_app

    monkeypatch.setattr(bank_app, "dispatch", lambda bank, run_id: Orchestrator(bank).process(run_id))


def test_uc01_to_uc05(env, monkeypatch):
    _sync_dispatch(monkeypatch)
    from factory import orchestrator
    from factory.eval.harness import _permit
    from factory.evidence import check_narrative
    from factory.web.bank_app import create_bank_app
    from factory.web.fed_app import create_fed_app

    build_manifest = orchestrator.build_manifest

    def with_drafted_pass_claim(**kw):
        claims, _ = check_narrative({"claims": [{"text": "The suite meets the mandatory pass criteria.", "artifact_refs": []}]}, kw["facts"], {})
        return build_manifest(**{**kw, "llm_claims": claims})

    monkeypatch.setattr(orchestrator, "build_manifest", with_drafted_pass_claim)
    banks = {b: TestClient(create_bank_app(b)) for b in ("bank-a", "bank-b")}
    fed = TestClient(create_fed_app())
    A, B = {"x-dev-user": "alice"}, {"x-dev-user": "bob"}

    def run(bank, build):
        permit = _permit(bank)
        r = banks[bank].post("/api/runs", json={"gateway_build": build, "ai_mode": "baseline", "permit_id": permit, "idempotency_key": str(uuid.uuid4())}, headers=A)
        assert r.status_code == 202
        run_id = r.json()["run_id"]
        waiting = banks[bank].get(f"/api/runs/{run_id}", headers=A).json()
        assert waiting["status"] == "WaitingForHuman"
        body = {
            "state_version": waiting["state_version"],
            "catalog_sha256": waiting["steps"]["a1_understanding"]["artifact_sha256"],
            "decision": "Approved",
            "reasons": "reviewed synthetic specification",
        }
        assert banks[bank].post(f"/api/runs/{run_id}/catalog-review", json=body, headers={"x-dev-user": "agent"}).status_code == 403
        assert banks[bank].post(f"/api/runs/{run_id}/catalog-review", json=body, headers={"x-dev-user": "expert"}).status_code == 201
        assert banks[bank].post(f"/api/runs/{run_id}/catalog-review", json=body, headers={"x-dev-user": "expert"}).status_code == 409
        assert banks[bank].post(f"/runs/{run_id}/resume", data={"permit_id": permit}, headers=A, follow_redirects=False).status_code == 303
        return banks[bank].get(f"/api/runs/{run_id}", headers=A).json()

    def accept_and_share(bank, run_id):
        page = banks[bank].get(f"/runs/{run_id}", headers=A).text
        pkg = re.search(r"pkg-[0-9a-f]{12}", page).group(0)
        failed = banks[bank].get(f"/api/runs/{run_id}", headers=A).json()["qualification"] == "Failed"
        assert ("contradict the recorded results" in banks[bank].get(f"/evidence/{pkg}", headers=B).text) is failed
        assert banks[bank].post(f"/evidence/{pkg}/review", data={"decision": "Accepted", "reasons": "complete"}, headers=B, follow_redirects=False).status_code == 303
        assert banks[bank].post(f"/evidence/{pkg}/receipt", headers=A, follow_redirects=False).status_code == 303

    ra, rb = run("bank-a", "gw-a-2.1"), run("bank-b", "gw-b-1.3")
    assert (ra["status"], ra["qualification"]) == ("Completed", "Passed")
    assert (rb["status"], rb["qualification"]) == ("Completed", "Failed")
    accept_and_share("bank-a", ra["run_id"])
    accept_and_share("bank-b", rb["run_id"])
    rd = fed.get("/api/readiness", headers=A).json()
    assert rd["readiness"] == "NotReady"
    assert fed.post("/waves/W-DEMO-01/snapshots", data={"state_version": rd["wave"]["state_version"]}, headers=A, follow_redirects=False).status_code == 303
    snap = fed.get("/api/readiness", headers=A).json()["wave"]["snapshot_id"]
    page = fed.get(f"/snapshots/{snap}", headers=B).text
    digest = re.search(r'name="digest" value="([0-9a-f]+)"', page).group(1)
    assert 'value="Hold"' in page and 'value="Approve"' not in page  # approval not offered when NotReady
    r = fed.post(f"/api/snapshots/{snap}/decision", json={"version": 1, "digest": digest, "outcome": "Approve", "reason": "x"}, headers=B)
    assert r.status_code == 409 and r.json()["error"] == "NotReady"
    hold = fed.post(
        f"/api/snapshots/{snap}/decision",
        json={"version": 1, "digest": digest, "outcome": "Hold", "reason": "Recheck remittance loss before proceeding"},
        headers=B,
    )
    assert hold.status_code == 200 and hold.json()["snapshot_status"] == "Held"
    held = fed.get("/api/readiness", headers=A).json()
    assert held["wave"]["status"] == "OnHold" and held["readiness"] == "NotReady"
    # UC-02: fixed build, re-verified, shared
    rb2 = run("bank-b", "gw-b-1.4")
    assert rb2["qualification"] == "Passed"
    accept_and_share("bank-b", rb2["run_id"])
    rd = fed.get("/api/readiness", headers=A).json()
    assert rd["readiness"] == "Ready"
    fed.post("/waves/W-DEMO-01/snapshots", data={"state_version": rd["wave"]["state_version"]}, headers=A)
    snap2 = fed.get("/api/readiness", headers=A).json()["wave"]["snapshot_id"]
    page2 = fed.get(f"/snapshots/{snap2}", headers=B).text
    assert 'value="Approve"' in page2 and 'value="Approve"' not in fed.get(f"/snapshots/{snap2}", headers={"x-dev-user": "agent"}).text
    digest2 = re.search(r'name="digest" value="([0-9a-f]+)"', page2).group(1)
    r = fed.post(f"/api/snapshots/{snap2}/decision", json={"version": 2, "digest": digest2, "outcome": "Approve", "reason": "all ready"}, headers={"x-dev-user": "agent"})
    assert r.status_code == 403
    r = fed.post(f"/api/snapshots/{snap2}/decision", json={"version": 2, "digest": digest2, "outcome": "Approve", "reason": "all ready"}, headers=B)
    assert r.status_code == 200 and r.json()["approvals"] == 1 and r.json()["snapshot_status"] == "Open"
    assert fed.get("/api/readiness", headers=A).json()["wave"]["status"] == "AwaitingDecision"  # quorum of 2 not reached
    r = fed.post(f"/api/snapshots/{snap2}/decision", json={"version": 2, "digest": digest2, "outcome": "Approve", "reason": "again"}, headers=B)
    assert r.status_code == 403 and r.json()["error"] == "DuplicateApproval"
    r = fed.post(f"/api/snapshots/{snap2}/decision", json={"version": 2, "digest": digest2, "outcome": "Approve", "reason": "independent check"}, headers={"x-dev-user": "dave"})
    assert r.status_code == 200 and r.json()["snapshot_status"] == "Approved"
    assert "rollback criteria approved with this wave" in fed.get(f"/snapshots/{snap2}", headers=B).text
    # UC-05: cutover monitoring with an injected anomaly
    from factory.bank_services import WaveProducer
    from factory.config import get_settings
    from factory.monitor.engine import MonitorEngine
    from factory.runtime import fed_db

    eng = MonitorEngine(fed_db(), get_settings().kit_dir, ["P-7F3A", "P-2C91"])
    prod_b = WaveProducer("bank-b")
    prod_a = WaveProducer("bank-a")
    prod_b.set_injection("reject_spike")
    for _ in range(4):
        prod_a.step()
        prod_b.step()
        eng.tick()
    alerts = fed.get("/api/alerts", headers=A).json()
    assert any(a["rule_id"] == "MON-REJ-01" and a["target"] == "P-2C91" for a in alerts)
    assert fed.get("/api/readiness", headers=A).json()["wave"]["status"] == "Suspended"
    page = fed.get("/monitor", headers=B).text
    assert "Record CAB decision" in page
    assert "</span> Available</span>" in page and "</span> Passed</span>" not in page
    alert_id = re.search(r"/alerts/([^/]+)/decision", page).group(1)
    assert fed.post(f"/alerts/{alert_id}/decision", data={"option": "Hold", "reason": "investigate"}, headers=B, follow_redirects=False).status_code == 303
    assert "no longer available now" not in fed.get("/monitor", headers=B).text
    eng._set_wave(irreversible=True)
    assert "plain rollback is no longer available now" in fed.get("/monitor", headers=B).text
    # pages render for both personas
    for c in (*banks.values(), fed):
        for path in ("/", "/audit"):
            assert c.get(path, headers=A).status_code == 200


def test_portal_form_honours_scoped_run_type(env, monkeypatch):
    """A scope picked in the form must not silently fall back to a full regression."""
    _sync_dispatch(monkeypatch)
    from factory.web.bank_app import create_bank_app

    client = TestClient(create_bank_app("bank-a"))
    A = {"x-dev-user": "alice"}
    form = {"idempotency_key": str(uuid.uuid4()), "gateway_build": "gw-a-2.1", "ai_mode": "baseline", "run_type": "understanding-only"}
    response = client.post("/runs", data=form, headers=A, follow_redirects=False)
    assert response.status_code == 303
    run = client.get(f"/api/runs/{response.headers['location'].rsplit('/', 1)[-1]}", headers=A).json()
    assert run["run_type"] == "understanding-only" and set(run["steps"]) == {"preflight", "a1_understanding", "finalize"}
    page = client.get(f"/runs/{run['run_id']}", headers=A).text
    assert "Scoped run" in page and "a2_mandatory" not in page
    assert client.post("/runs", data={**form, "idempotency_key": str(uuid.uuid4()), "run_type": "everything"}, headers=A).status_code == 400


def test_charts_never_show_a_missing_result_as_passed():
    from factory.web.guidance import chart_segments, shared_counts

    assert chart_segments(180, 20, 200) == [("ok", 0.0, 90.0), ("bad", 90.0, 10.0)]
    # A single failure or unknown among many stays visible, and the parts still fill the chart exactly.
    for passed, failed, tones in ((9999, 1, ["ok", "bad"]), (9999, 0, ["ok", "unk"]), (1, 9998, ["ok", "bad", "unk"]), (0, 0, ["unk"])):
        segments = chart_segments(passed, failed, 10000)
        assert [t for t, _, _ in segments] == tones
        assert all(length >= 1 for t, _, length in segments if t != "ok") and abs(sum(length for _, _, length in segments) - 100) < 0.05
    assert chart_segments(0, 0, 0) == chart_segments(201, 0, 200) == chart_segments(-1, 0, 200) == []
    assert shared_counts("150/200 passed, 20 failed, 30 undetermined") == (150, 20, 200)
    assert shared_counts("no data") is None and shared_counts("0/0 passed, 0 failed, 0 undetermined") is None
    assert shared_counts("200/200 passed, 20 failed, 0 undetermined") is None


def test_board_band_is_not_green_while_the_wave_is_stopped(env, monkeypatch):
    from starlette.testclient import TestClient

    from factory.contracts import Readiness
    from factory.db import WaveRow
    from factory.federation.service import DEFAULT_WAVE
    from factory.web.fed_app import create_fed_app, federation_service

    fed = federation_service()
    monkeypatch.setattr(fed, "wave_status", lambda: (Readiness.READY, []))
    client = TestClient(create_fed_app())

    def band() -> str:
        match = re.search(r'class="hero (\w+)"', client.get("/", headers={"x-dev-user": "bob"}).text)
        assert match
        return match.group(1)

    fed.wave()
    assert band() == "ok"
    with fed.db.session() as s:
        s.get_one(WaveRow, DEFAULT_WAVE).status = "Suspended"
    assert band() == "warn"


def test_trace_page_renders_summarised_tool_results(env):
    """Agent tool calls store a digest summary (dict), not text; the trace page must render it instead of failing."""
    from types import SimpleNamespace

    from factory.config import get_settings
    from factory.harness.runtime import _summarise
    from factory.web.common import TEMPLATES

    summary = _summarise(json.dumps({"status": "executed", "rule_id": "MAP-RMT-01"}))
    data = {
        "mode": "hybrid",
        "stop_reason": "converged",
        "budget": {},
        "trace": [{"seq": 1, "kind": "tool_call", "tool": "run_probe", "args": {"probe_id": "p1"}, "result": summary}, {"seq": 2, "kind": "note", "result": "plain text"}],
        "probe_results": [],
    }
    html = TEMPLATES.env.get_template("bank_trace.html").render(
        title="t", principal=SimpleNamespace(name="u", kind="user", roles=[]), prefix="", settings=get_settings(), is_local=True, nav=[], run_id="run-1", data=data
    )
    assert summary["sha256"] in html and "MAP-RMT-01" in html and "plain text" in html


def test_easy_auth_principal_parsing(monkeypatch):
    from factory.auth import principal_from_request

    def req(claims):
        hdr = base64.b64encode(json.dumps({"claims": claims}).encode()).decode()
        return Request({"type": "http", "headers": [(b"x-ms-client-principal", hdr.encode())]})

    user = principal_from_request(
        req(
            [
                {"typ": "http://schemas.microsoft.com/identity/claims/objectidentifier", "val": "u1"},
                {"typ": "name", "val": "Ann"},
                {"typ": "roles", "val": "Federation.CAB"},
                {"typ": "http://schemas.microsoft.com/identity/claims/scope", "val": "user_impersonation"},
            ]
        )
    )
    assert user.kind == "user" and user.has_role("Federation.CAB")
    app_ = principal_from_request(req([{"typ": "oid", "val": "mi-1"}, {"typ": "idtyp", "val": "app"}, {"typ": "roles", "val": "Federation.CAB"}]))
    assert app_.is_agent


def test_server_outlives_idle_connections_of_the_sign_in_sidecar(env, monkeypatch):
    """The sidecar reuses a connection for up to two minutes; closing it earlier turns the next request into a 500."""
    import uvicorn

    from factory import cli

    captured: dict = {}
    monkeypatch.setenv("FACTORY_ROLE", "fed-portal")
    cli.get_settings.cache_clear()
    monkeypatch.setattr(uvicorn, "run", lambda *_, **options: captured.update(options))
    cli.serve()
    assert captured["timeout_keep_alive"] > 120


@pytest.mark.parametrize("broken", [False, True])
def test_portal_reads_its_database_before_it_accepts_traffic(env, monkeypatch, broken):
    """A replica added under load must not open its first connection inside a user's request; an outage must not stop it."""
    import uvicorn

    from factory import cli
    from factory.web import fed_app

    order: list[str] = []

    class Service:
        def wave_status(self) -> None:
            order.append("read")
            if broken:
                raise ConnectionError

    monkeypatch.setenv("FACTORY_ROLE", "fed-portal")
    cli.get_settings.cache_clear()
    monkeypatch.setattr(fed_app, "federation_service", Service)
    monkeypatch.setattr(uvicorn, "run", lambda *_, **__: order.append("serve"))
    cli.serve()
    assert order == ["read", "serve"]
