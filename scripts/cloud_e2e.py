"""Cloud E2E driver acting as the REQUESTER (human #1) through Easy Auth with a delegated token.

Protocol 3 follows the current run lifecycle: A1 pauses every run at `WaitingForHuman/CatalogReviewRequired` until a
legacy expert reviews the fixed catalogue version, then the operator resumes it with a SimPermit.

Governed environment (DEMO_SINGLE_USER empty): approver-only steps (SimPermit issuance, catalogue review, in-bank
evidence review, CAB approval) belong to other humans and are not automated. The requester's own attempts must be
refused; runs use permits that human #2 issued beforehand (E2E_PERMIT_BANK_A / E2E_PERMIT_BANK_B), and the driver waits
for the legacy expert to review each catalogue in the browser.

Demo environment (DEMO_SINGLE_USER=on): one account holds every human role, so the driver also performs the positive
paths those roles allow, each audited as SoDWaivedDemo: permit, catalogue review, evidence acceptance, a Hold on the
NotReady wave, a remediation run of Bank-B on the corrected build and the CAB approval of the Ready wave (quorum 1).
These observations show the paths work on Azure; they are not evidence of segregation of duties or of a CAB quorum.
This script records what it observed and exits 1 when an observation differs from the scenario.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_run

E2E_FILE = "EV-CLOUD-E2E.json"
PROTOCOL = 3
PERMIT_ENV = {"bank-a": "E2E_PERMIT_BANK_A", "bank-b": "E2E_PERMIT_BANK_B"}
PARTICIPANTS = {"bank-a": "P-7F3A", "bank-b": "P-2C91"}
# (phase, bank, build, qualification, mandatory passed, mandatory failed)
BASELINE_RUNS = (("baseline", "bank-a", "gw-a-2.1", "Passed", 200, 0), ("baseline", "bank-b", "gw-b-1.3", "Failed", 180, 20))
REMEDIATION_RUNS = (("remediation", "bank-b", "gw-b-1.4", "Passed", 200, 0),)
DEMO = "demo-waived"
GOVERNED = "governed"
PERMIT_FIELDS = {
    "fault_types": ["single_node", "dual_common_cause", "capacity_after_recovery", "surge_during_fallback"],
    "max_intensity": "1.5",
    "max_duration_s": "600",
    "valid_hours": "8",
}
SUMMARY_KEYS = (
    "passed",
    "failed",
    "suite_size",
    "mode",
    "plans_used",
    "probes_executed",
    "probes_failed",
    "stop_reason",
    "derived_defects",
    "mandatory_passed",
    "status",
    "claims",
    "unverified_claims",
    "verified",
    "injection_findings",
    "narrative",
)
TERMINAL = ("Completed", "Failed", "WaitingForHuman", "Cancelled", "Expired")


def env(k: str) -> str:
    return subprocess.check_output(["azd", "env", "get-value", k], text=True).strip()


def optional_env(k: str) -> str:
    try:
        return subprocess.run(["azd", "env", "get-value", k], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def token(client_id: str) -> str:
    return subprocess.check_output(["az", "account", "get-access-token", "--scope", f"api://{client_id}/user_impersonation", "--query", "accessToken", "-o", "tsv"], text=True).strip()


def _expecter(steps: list[dict], errors: list[str]) -> Callable[..., dict]:
    def expect(name: str, *, bank: str | None = None, target: str | None = None, phase: str | None = None, **fields: object) -> dict:
        matches = [
            step
            for step in steps
            if step.get("step") == name and (bank is None or step.get("bank") == bank) and (target is None or step.get("target") == target) and (phase is None or step.get("phase") == phase)
        ]
        label = f"{name} ({'/'.join(x for x in (phase, bank or target) if x) or 'federation'})"
        if len(matches) != 1:
            errors.append(f"{label}: expected exactly one observation, got {len(matches)}")
            return {}
        entry = matches[0]
        for field, expected in fields.items():
            if entry.get(field) != expected:
                errors.append(f"{label}: {field} expected {expected!r}, got {entry.get(field)!r}")
        return entry

    return expect


def _mandatory_counts(errors: list[str], label: str, result: dict, passed: int, failed: int) -> None:
    mandatory = result.get("steps", {}).get("a2_mandatory", {})
    if (mandatory.get("suite_size"), mandatory.get("passed"), mandatory.get("failed")) != (200, passed, failed):
        errors.append(f"{label}: mandatory suite counts do not match the scenario")


def _participants(errors: list[str], readiness: dict, expected: dict[str, tuple[str, set[str]]]) -> None:
    participants = {participant["participant_id"]: participant for participant in readiness.get("participants", [])}
    for participant_id, (state, reasons) in expected.items():
        participant = participants.get(participant_id, {})
        if participant.get("readiness") != state or set(participant.get("reasons", [])) != reasons:
            errors.append(f"{participant_id}: receipt-backed readiness was not confirmed")


def validate_observations(log: dict) -> list[str]:
    if int(log.get("protocol", 1)) >= 3:
        return _validate_protocol_3(log)
    errors: list[str] = []
    expect = _expecter(log.get("steps", []), errors)
    for target in ("bank-a", "bank-b", "fed"):
        expect("health", target=target, status=200)
    expect("anonymous API call is rejected by Easy Auth", status=401)
    expect("Bank-A portal addressing Bank-B scope", status=403)
    for _, bank, _, qualification, passed, failed in BASELINE_RUNS:
        if int(log.get("protocol", 1)) >= 2:
            expect("requester tries to issue SimPermit (no ResilienceLead role)", bank=bank, status=403)
            expect("use SimPermit issued by a different human", bank=bank)
        else:
            expect("issue SimPermit", bank=bank, status=303)
        expect("start run (async accept)", bank=bank, status=202)
        result = expect("run finished", bank=bank, status="Completed", qualification=qualification)
        _mandatory_counts(errors, bank, result, passed, failed)
        expect("requester tries to review evidence (no Auditor role)", bank=bank, status=403)
        expect("independent integrity verification in Azure (Key Vault-resolved key)", bank=bank, ok=True, signature_ok=True, reasons=[])
        expect("share receipt while review is pending (shares Unknown, not Ready)", bank=bank, status=303)
    readiness = expect("federation readiness", readiness="NotReady")
    _participants(errors, readiness, {"P-7F3A": ("Unknown", {"REVIEW_PENDING"}), "P-2C91": ("NotReady", {"MANDATORY_FAILED", "REVIEW_PENDING"})})
    expect("PMO freezes snapshot", status=303)
    expect("requester (no CAB role) tries to approve", status=403)
    return errors


def _validate_protocol_3(log: dict) -> list[str]:
    errors: list[str] = []
    expect = _expecter(log.get("steps", []), errors)
    demo = log.get("sod_mode") == DEMO
    if log.get("sod_mode") not in (DEMO, GOVERNED):
        errors.append(f"sod_mode must be {DEMO!r} or {GOVERNED!r}")
    for target in ("bank-a", "bank-b", "fed"):
        expect("health", target=target, status=200)
    expect("anonymous API call is rejected by Easy Auth", status=401)
    expect("Bank-A portal addressing Bank-B scope", status=403)
    for phase, bank, _, qualification, passed, failed in BASELINE_RUNS + (REMEDIATION_RUNS if demo else ()):
        label = f"{phase}/{bank}"
        if demo:
            permit = expect("requester issues SimPermit (demo waiver: holds ResilienceLead)", bank=bank, phase=phase, status=303)
            if not str(permit.get("permit_id", "")).startswith("permit-"):
                errors.append(f"{label}: the issued permit was not identified")
        else:
            expect("requester tries to issue SimPermit (no ResilienceLead role)", bank=bank, phase=phase, status=403)
            expect("use SimPermit issued by a different human", bank=bank, phase=phase)
        expect("start run (async accept)", bank=bank, phase=phase, status=202)
        expect("run paused for legacy expert review", bank=bank, phase=phase, status="WaitingForHuman", reason="CatalogReviewRequired")
        if demo:
            expect("legacy expert reviews catalogue (demo waiver: requester, SoDWaivedDemo)", bank=bank, phase=phase, status=201, decision="Approved")
        else:
            expect("requester tries to review own catalogue (SelfApproval)", bank=bank, phase=phase, status=403)
            expect("legacy expert review observed", bank=bank, phase=phase, reviewed=True)
        expect("operator resumes run with SimPermit", bank=bank, phase=phase, status=303)
        result = expect("run finished", bank=bank, phase=phase, status="Completed", qualification=qualification)
        _mandatory_counts(errors, label, result, passed, failed)
        usage = result.get("usage") or {}
        if result and not all(isinstance(usage.get(key), int) for key in ("llm_calls", "tokens")):
            errors.append(f"{label}: run usage (llm_calls, tokens) was not recorded")
        if demo:
            expect("requester accepts evidence (demo waiver: holds Auditor)", bank=bank, phase=phase, status=303)
        else:
            expect("requester tries to review evidence (no Auditor role)", bank=bank, phase=phase, status=403)
        expect("independent integrity verification in Azure (Key Vault-resolved key)", bank=bank, phase=phase, ok=True, signature_ok=True, reasons=[])
        expect("share receipt", bank=bank, phase=phase, status=303)
    readiness = expect("federation readiness", phase="baseline", readiness="NotReady")
    if demo:
        _participants(errors, readiness, {"P-7F3A": ("Ready", set()), "P-2C91": ("NotReady", {"MANDATORY_FAILED"})})
    else:
        _participants(errors, readiness, {"P-7F3A": ("Unknown", {"REVIEW_PENDING"}), "P-2C91": ("NotReady", {"MANDATORY_FAILED", "REVIEW_PENDING"})})
    expect("PMO freezes snapshot", phase="baseline", status=303)
    if not demo:
        expect("requester (no CAB role) tries to approve", phase="baseline", status=403)
        return errors
    expect("CAB approval of a NotReady snapshot is refused", phase="baseline", status=409, detail="NotReady")
    expect("CAB holds the NotReady snapshot", phase="baseline", status=200, outcome="Hold")
    readiness = expect("federation readiness", phase="remediation", readiness="Ready")
    _participants(errors, readiness, {"P-7F3A": ("Ready", set()), "P-2C91": ("Ready", set())})
    expect("PMO freezes snapshot", phase="remediation", status=303)
    expect("CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo)", phase="remediation", status=200, outcome="Approve", snapshot_status="Approved")
    expect("wave control status", phase="remediation", status="Approved")
    return errors


class Driver:
    def __init__(self, out: Path, mode: str, model: str) -> None:
        self.out, self.mode, self.model = out, mode, model
        self.sod_mode = DEMO if optional_env("DEMO_SINGLE_USER") == "on" else GOVERNED
        self.permits = {bank: os.environ.get(var, "") for bank, var in PERMIT_ENV.items()}
        if self.sod_mode == GOVERNED and not all(self.permits.values()):
            raise SystemExit("Human #2 (resilience lead) must issue a SimPermit on each bank's Drills page first; pass them as E2E_PERMIT_BANK_A / E2E_PERMIT_BANK_B")
        cid = env("FACTORY_APP_CLIENT_ID")
        self.urls = {"bank-a": env("BANK_A_PORTAL_URL"), "bank-b": env("BANK_B_PORTAL_URL"), "fed": env("FED_PORTAL_URL")}
        self.client = httpx.Client(timeout=60, headers={"Authorization": f"Bearer {token(cid)}"}, follow_redirects=False)
        self.log: dict[str, Any] = {
            "evidence_id": "EV-CLOUD-E2E",
            "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "environment": "azure",
            "protocol": PROTOCOL,
            "sod_mode": self.sod_mode,
            "ai_mode": mode,
            "model": model,
            "actor": "delegated Azure CLI user; requester permissions are checked by the endpoints"
            + ("; DEMO_SINGLE_USER=on, so the same user also holds the approver, CAB and legacy expert roles" if self.sod_mode == DEMO else ""),
            "verdict": "running",
            "steps": [],
        }
        self.save()

    def save(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / E2E_FILE).write_text(json.dumps(self.log, indent=1, ensure_ascii=False, default=str) + "\n")

    def step(self, name: str, **kw: object) -> None:
        print(name, json.dumps(kw, default=str)[:300])
        self.log["steps"].append({"step": name, **kw})
        self.save()

    def run_json(self, bank: str, run_id: str) -> dict[str, Any]:
        return self.client.get(f"{self.urls[bank]}/api/runs/{run_id}").json()

    def wait(self, bank: str, run_id: str, until: Callable[[dict[str, Any]], bool], timeout: float = 1800) -> dict[str, Any]:
        deadline = time.time() + timeout
        while True:
            data = self.run_json(bank, run_id)
            if until(data) or time.time() >= deadline:
                return data
            time.sleep(20)

    def issue_permit(self, bank: str, phase: str) -> str:
        url = self.urls[bank]
        before = set(re.findall(r"permit-[0-9a-f]{12}", self.client.get(f"{url}/drills").text))
        r = self.client.post(f"{url}/permits", data={"env_id": f"sim-{bank}-01", **PERMIT_FIELDS})
        if self.sod_mode == GOVERNED:
            self.step("requester tries to issue SimPermit (no ResilienceLead role)", bank=bank, phase=phase, status=r.status_code, expected=403)
            self.step("use SimPermit issued by a different human", bank=bank, phase=phase, permit_id=self.permits[bank])
            return self.permits[bank]
        new = sorted(set(re.findall(r"permit-[0-9a-f]{12}", self.client.get(f"{url}/drills").text)) - before)
        permit = new[0] if len(new) == 1 else ""
        self.step("requester issues SimPermit (demo waiver: holds ResilienceLead)", bank=bank, phase=phase, status=r.status_code, permit_id=permit)
        return permit

    def start(self, phase: str, bank: str, build: str) -> tuple[str, str]:
        permit = self.issue_permit(bank, phase)
        t0 = time.time()
        r = self.client.post(f"{self.urls[bank]}/api/runs", json={"gateway_build": build, "ai_mode": self.mode, "model": self.model, "permit_id": permit, "idempotency_key": str(uuid.uuid4())})
        self.step("start run (async accept)", bank=bank, phase=phase, gateway_build=build, status=r.status_code, accept_ms=round((time.time() - t0) * 1000), body=r.json())
        return r.json()["run_id"], permit

    def review_and_resume(self, phase: str, bank: str, run_id: str, permit: str) -> None:
        url = self.urls[bank]
        paused = self.wait(bank, run_id, lambda d: d["status"] in TERMINAL)
        catalog = (paused.get("steps", {}).get("a1_understanding") or {}).get("artifact_sha256")
        self.step("run paused for legacy expert review", bank=bank, phase=phase, run_id=run_id, status=paused["status"], reason=paused["reason"], usage=paused.get("usage"))
        if paused["status"] != "WaitingForHuman":
            return
        body = {"state_version": paused["state_version"], "catalog_sha256": catalog, "decision": "Approved", "reasons": "E2E: fixed catalogue version reviewed"}
        r = self.client.post(f"{url}/api/runs/{run_id}/catalog-review", json=body)
        if self.sod_mode == DEMO:
            self.step(
                "legacy expert reviews catalogue (demo waiver: requester, SoDWaivedDemo)",
                bank=bank,
                phase=phase,
                status=r.status_code,
                decision=(r.json() if r.status_code == 201 else {}).get("decision"),
            )
        else:
            self.step("requester tries to review own catalogue (SelfApproval)", bank=bank, phase=phase, status=r.status_code, expected=403)
            print(f"waiting for the legacy expert to review {bank} run {run_id} in the browser")
            reviewed = self.wait(bank, run_id, lambda d: bool(d.get("baseline_review_id")) or d["status"] != "WaitingForHuman")
            self.step("legacy expert review observed", bank=bank, phase=phase, reviewed=bool(reviewed.get("baseline_review_id")), baseline_review_id=reviewed.get("baseline_review_id"))
        r = self.client.post(f"{url}/runs/{run_id}/resume", data={"permit_id": permit})
        self.step("operator resumes run with SimPermit", bank=bank, phase=phase, status=r.status_code, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))

    def finish(self, phase: str, bank: str, run_id: str) -> None:
        d = self.wait(bank, run_id, lambda d: d["status"] in TERMINAL and not (d["status"] == "WaitingForHuman" and d["reason"] == "CatalogReviewRequired"))
        roles = (d.get("usage") or {}).get("roles") or {}
        self.step(
            "run finished",
            bank=bank,
            phase=phase,
            run_id=run_id,
            status=d["status"],
            qualification=d["qualification"],
            reason=d["reason"],
            usage=d.get("usage"),
            a5_usage=roles.get("a5-evidence"),
            model=d.get("model"),
            created_at=d.get("created_at"),
            committed_at={k: v.get("committed_at") for k, v in d["steps"].items()},
            steps={k: {"qualification": v["qualification"], **{x: (v["summary"] or {}).get(x) for x in SUMMARY_KEYS if (v["summary"] or {}).get(x) is not None}} for k, v in d["steps"].items()},
        )

    def evidence(self, phase: str, bank: str, run_id: str) -> None:
        url = self.urls[bank]
        pkg = re.findall(r"pkg-[0-9a-f]{12}", self.client.get(f"{url}/runs/{run_id}").text)
        if not pkg:
            self.step("evidence package not found", bank=bank, phase=phase, run_id=run_id)
            return
        if self.sod_mode == DEMO:
            r = self.client.post(f"{url}/evidence/{pkg[0]}/review", data={"decision": "Accepted", "reasons": "E2E demo: integrity verified; content reviewed by the single demo user"})
            self.step("requester accepts evidence (demo waiver: holds Auditor)", bank=bank, phase=phase, package_id=pkg[0], status=r.status_code)
        else:
            r = self.client.post(f"{url}/evidence/{pkg[0]}/review", data={"decision": "Accepted", "reasons": "requester tries to self-review"})
            self.step("requester tries to review evidence (no Auditor role)", bank=bank, phase=phase, status=r.status_code, expected=403)
        v = self.client.post(f"{url}/api/evidence/{pkg[0]}/verify").json()
        self.step("independent integrity verification in Azure (Key Vault-resolved key)", bank=bank, phase=phase, ok=v["ok"], signature_ok=v["signature_ok"], issuer=v["issuer"], reasons=v["reasons"])
        r = self.client.post(f"{url}/evidence/{pkg[0]}/receipt")
        self.step("share receipt", bank=bank, phase=phase, status=r.status_code)

    def runs(self, phase_runs: tuple[tuple[str, str, str, str, int, int], ...]) -> None:
        started = {bank: (phase, *self.start(phase, bank, build)) for phase, bank, build, *_ in phase_runs}
        if "bank-b" in started and phase_runs[0][0] == "baseline":
            r = self.client.get(f"{self.urls['bank-a']}/api/banks/bank-b/runs")
            self.step("Bank-A portal addressing Bank-B scope", status=r.status_code, expected=403)
        for bank, (phase, run_id, permit) in started.items():
            self.review_and_resume(phase, bank, run_id, permit)
        for bank, (phase, run_id, _) in started.items():
            self.finish(phase, bank, run_id)
        for bank, (phase, run_id, _) in started.items():
            self.evidence(phase, bank, run_id)

    def snapshot(self, phase: str) -> tuple[str, int, str]:
        fed = self.urls["fed"]
        rd = self.client.get(f"{fed}/api/readiness").json()
        self.step("federation readiness", phase=phase, readiness=rd["readiness"], participants=rd["participants"], wave=rd["wave"])
        r = self.client.post(f"{fed}/waves/W-DEMO-01/snapshots", data={"state_version": rd["wave"]["state_version"]})
        self.step("PMO freezes snapshot", phase=phase, status=r.status_code)
        snap = self.client.get(f"{fed}/api/readiness").json()["wave"]["snapshot_id"]
        page = self.client.get(f"{fed}/snapshots/{snap}").text
        version = re.search(r'name="version" value="(\d+)"', page)
        digest = re.search(r'name="digest" value="([0-9a-f]+)"', page)
        return snap, int(version[1]) if version else 0, digest[1] if digest else ""

    def decide(self, name: str, phase: str, snap: str, version: int, digest: str, outcome: str, reason: str) -> None:
        r = self.client.post(f"{self.urls['fed']}/api/snapshots/{snap}/decision", json={"version": version, "digest": digest, "outcome": outcome, "reason": reason})
        body = r.json()
        self.step(name, phase=phase, status=r.status_code, outcome=body.get("outcome"), snapshot_status=body.get("snapshot_status"), detail=body.get("detail") or body.get("error"), body=body)

    def main(self) -> list[str]:
        for k, u in self.urls.items():
            self.step("health", target=k, status=httpx.get(f"{u}/healthz", timeout=30).status_code)
        r = httpx.get(f"{self.urls['bank-a']}/api/runs", timeout=30)
        self.step("anonymous API call is rejected by Easy Auth", status=r.status_code, expected=401)
        self.runs(BASELINE_RUNS)
        snap, version, digest = self.snapshot("baseline")
        if self.sod_mode == GOVERNED:
            self.decide("requester (no CAB role) tries to approve", "baseline", snap, version, digest, "Approve", "requester tries to approve")
            self.log["steps"][-1]["expected"] = 403
        else:
            self.decide("CAB approval of a NotReady snapshot is refused", "baseline", snap, version, digest, "Approve", "E2E: approval must be refused while Bank-B is NotReady")
            self.decide("CAB holds the NotReady snapshot", "baseline", snap, version, digest, "Hold", "E2E: Bank-B mandatory suite failed; hold the wave until remediation")
            self.runs(REMEDIATION_RUNS)
            snap, version, digest = self.snapshot("remediation")
            self.decide("CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo)", "remediation", snap, version, digest, "Approve", "E2E demo: every participant Ready")
            control = self.client.get(f"{self.urls['fed']}/api/control/waves").json()
            self.step("wave control status", phase="remediation", status=control.get("status"), snapshot_id=control.get("snapshot_id"))
        self.client.close()
        return validate_observations(self.log)


def main(out: Path, mode: str = "hybrid", model: str = "gpt-6.3-astra") -> None:
    evidence_run.refuse_overwrite(out, [E2E_FILE])
    driver = Driver(out, mode, model)
    errors = driver.main()
    driver.log["validation_errors"] = errors
    driver.log["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    driver.log["verdict"] = "fail" if errors else "pass"
    driver.save()
    print("wrote", out / E2E_FILE)
    if evidence_run.is_run(out):
        evidence_run.record_step(out, "e2e", files=[E2E_FILE])
    if errors:
        print("E2E validation failed:", json.dumps(errors, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    # Without an explicit directory, write into the open evidence run instead of over the curated evidence.
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else evidence_run.require_current_run(), *(sys.argv[2:4]))
