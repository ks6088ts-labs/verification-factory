"""Simulation boundary for resilience drills and candidate-converter execution (ADR-I09).

``LocalBoundary`` (default) runs the deterministic twin and the converter in-process, exactly as before.
``AcaSandboxBoundary`` (``DRILL_HOST=aca-sandbox``, preview service) runs each drill and each converter batch in a fresh
Azure Container Apps sandbox created from the pinned app image, with egress ``default Deny`` and full inspection, no
identity, no secrets and no volumes, then deletes it. The worker still decides everything that matters:

- the SimPermit is checked before a sandbox is created (and re-checked before every drill);
- a drill result from the sandbox is cross-checked against the deterministic twin; a mismatch fails the drill;
- a sandbox that cannot be created, fails, or cannot be deleted leaves the step Incomplete or the environment dirty
  (blocking further drills), never Passed;
- evidence records the sandbox id, image, egress-policy digest, denied-egress count and cleanup outcome.
"""

from __future__ import annotations

import hashlib
import json
import shlex
from typing import Any, ClassVar, Protocol

from factory import obs
from factory.config import Settings
from factory.contracts import BankProfile
from factory.twin.resilience import FAULT_TYPES, run_drill

# Deny every outbound request; with "Full" inspection non-HTTP traffic is blocked too. No allow rules: the twin and the
# converter need no network, so any attempted egress is an anomaly recorded as evidence.
DENY_ALL_EGRESS: dict[str, Any] = {"default_action": "Deny", "traffic_inspection": "Full", "rules": [], "host_rules": []}
EGRESS_POLICY_SHA256 = hashlib.sha256(json.dumps(DENY_ALL_EGRESS, sort_keys=True).encode()).hexdigest()
CASES_PATH = "/tmp/factory-cases.json"  # noqa: S108 - path inside a single-use sandbox, not on the worker


class SandboxError(RuntimeError):
    def __init__(self, detail: str, *, cleaned: bool = True) -> None:
        super().__init__(detail)
        self.cleaned = cleaned


class SandboxHandle(Protocol):
    id: str

    def exec(self, command: str) -> tuple[int, str, str]: ...

    def write_file(self, path: str, content: str) -> None: ...

    def egress_denied(self) -> int | None: ...

    def delete(self) -> None: ...


class SandboxBackend(Protocol):
    def create(self, *, disk_image: str, labels: dict[str, str], tier: str, egress: dict[str, Any]) -> SandboxHandle: ...


def _twin(profile: BankProfile, scenario: str, intensity: float) -> dict[str, Any]:
    return run_drill(
        scenario,
        failover_s=profile.failover_seconds,
        secondary_capacity_tps=profile.secondary_capacity_tps,
        fallback_capacity_tps=profile.fallback_capacity_tps,
        intensity=intensity,
    ).to_dict()


class LocalBoundary:
    kind = "local-twin"

    def drill(self, profile: BankProfile, scenario: str, intensity: float, labels: dict[str, str]) -> tuple[dict[str, Any], bool]:
        result = _twin(profile, scenario, intensity)
        result["boundary"] = {"kind": self.kind}
        return result, True

    def run_cases(self, cases: list[dict[str, Any]], build: str, currency: str, labels: dict[str, str]) -> list[dict[str, Any]]:
        from factory.sut.runner import execute_case

        return [execute_case(c, build, currency) for c in cases]


class AcaSandboxBoundary:
    kind = "aca-sandbox"

    def __init__(self, backend: SandboxBackend, *, disk_image: str, tier: str = "S") -> None:
        self.backend = backend
        self.disk_image = disk_image
        self.tier = tier

    def _open(self, labels: dict[str, str]) -> SandboxHandle:
        try:
            return self.backend.create(disk_image=self.disk_image, labels=labels, tier=self.tier, egress=DENY_ALL_EGRESS)
        except Exception as exc:
            raise SandboxError(f"create_failed:{type(exc).__name__}") from exc

    def _close(self, sbx: SandboxHandle) -> bool:
        try:
            sbx.delete()
            return True
        except Exception as exc:
            obs.event("sandbox.delete_failed", sandbox=sbx.id, error=type(exc).__name__)
            return False

    def _evidence(self, sbx: SandboxHandle, denied: int | None, cleaned: bool) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "sandbox_id": sbx.id,
            "disk_image": self.disk_image,
            "egress_policy_sha256": EGRESS_POLICY_SHA256,
            "egress_denied": denied,
            "cleanup": "deleted" if cleaned else "delete_failed",
        }

    def _run(self, sbx: SandboxHandle, command: str) -> Any:
        code, out, _ = sbx.exec(command)
        if code != 0:
            raise SandboxError(f"exit_{code}")
        lines = [line for line in out.strip().splitlines() if line.strip()]
        if not lines:
            raise SandboxError("no_output")
        try:
            return json.loads(lines[-1])
        except ValueError as exc:
            raise SandboxError("invalid_output") from exc

    def drill(self, profile: BankProfile, scenario: str, intensity: float, labels: dict[str, str]) -> tuple[dict[str, Any], bool]:
        if scenario not in FAULT_TYPES:  # never reaches a shell, but defence in depth
            raise SandboxError("unknown_scenario")
        args = [
            "sim",
            "drill",
            scenario,
            "--intensity",
            repr(float(intensity)),
            "--failover-s",
            repr(float(profile.failover_seconds)),
            "--secondary-tps",
            repr(float(profile.secondary_capacity_tps)),
            "--fallback-tps",
            repr(float(profile.fallback_capacity_tps)),
        ]
        sbx = self._open(labels)
        denied: int | None = None
        try:
            result = self._run(sbx, "factory " + shlex.join(args))
            denied = sbx.egress_denied()
        except SandboxError as exc:
            raise SandboxError(str(exc), cleaned=self._close(sbx)) from exc
        except Exception as exc:
            raise SandboxError(f"exec_failed:{type(exc).__name__}", cleaned=self._close(sbx)) from exc
        cleaned = self._close(sbx)
        expected = _twin(profile, scenario, intensity)
        if not isinstance(result, dict) or result != expected:
            # The boundary must not change a deterministic result; a difference fails the drill (never a pass).
            result = {**expected, "passed": False, "reasons": [*expected["reasons"], "BOUNDARY_RESULT_MISMATCH"]}
        result["boundary"] = self._evidence(sbx, denied, cleaned)
        return result, cleaned

    def run_cases(self, cases: list[dict[str, Any]], build: str, currency: str, labels: dict[str, str]) -> list[dict[str, Any]]:
        sbx = self._open(labels)
        try:
            sbx.write_file(CASES_PATH, json.dumps(cases, ensure_ascii=False))
            observations = self._run(sbx, "factory " + shlex.join(["sim", "run-cases", CASES_PATH, build, "--currency", currency]))
            denied = sbx.egress_denied()
        except SandboxError as exc:
            raise SandboxError(str(exc), cleaned=self._close(sbx)) from exc
        except Exception as exc:
            raise SandboxError(f"exec_failed:{type(exc).__name__}", cleaned=self._close(sbx)) from exc
        cleaned = self._close(sbx)
        if not isinstance(observations, list) or len(observations) != len(cases) or not all(isinstance(o, dict) for o in observations):
            raise SandboxError("observation_count_mismatch", cleaned=cleaned)
        obs.event("sandbox.batch_done", sandbox=sbx.id, cases=len(cases), egress_denied=denied, cleaned=cleaned)
        return observations


class SdkSandboxBackend:
    """Adapter over the preview ``azure-containerapps-sandbox`` SDK (optional ``sandbox`` extra). Not exercised in CI."""

    TIERS: ClassVar[dict[str, tuple[str, str]]] = {"XS": ("250m", "512Mi"), "S": ("500m", "1024Mi"), "M": ("1000m", "2048Mi")}

    def __init__(self, settings: Settings) -> None:
        from azure.containerapps.sandbox import SandboxGroupClient, endpoint_for_region  # type: ignore[import-not-found]

        from factory.runtime import credential

        parts = (settings.sandbox_group_id or "").strip("/").split("/")
        if len(parts) < 8 or parts[0].lower() != "subscriptions":
            raise SandboxError("sandbox_group_id not configured")
        self.client = SandboxGroupClient(
            settings.sandbox_group_endpoint or endpoint_for_region(settings.factory_region),
            credential(),
            subscription_id=parts[1],
            resource_group=parts[3],
            sandbox_group=parts[-1],
        )

    def create(self, *, disk_image: str, labels: dict[str, str], tier: str, egress: dict[str, Any]) -> SandboxHandle:
        from azure.containerapps.sandbox import EgressPolicy  # type: ignore[import-not-found]

        cpu, memory = self.TIERS.get(tier, self.TIERS["S"])
        policy = EgressPolicy(default_action=egress["default_action"], traffic_inspection=egress["traffic_inspection"])
        sandbox = self.client.begin_create_sandbox(
            disk=None, disk_id=disk_image, cpu=cpu, memory=memory, labels=labels, egress_policy=policy, auto_suspend_seconds=300, skip_egress_proxy=False
        ).result()
        return _SdkHandle(sandbox)


class _SdkHandle:
    def __init__(self, sandbox: Any) -> None:
        self._sandbox = sandbox
        self.id = str(getattr(sandbox, "id", None) or getattr(sandbox, "sandbox_id", "unknown"))

    def exec(self, command: str) -> tuple[int, str, str]:
        r = self._sandbox.exec(command)
        return int(r.exit_code), str(r.stdout), str(r.stderr)

    def write_file(self, path: str, content: str) -> None:
        self._sandbox.write_file(path, content)

    def egress_denied(self) -> int | None:
        decisions = self._sandbox.get_egress_decisions()
        network = getattr(decisions, "network_egress", None)
        return None if network is None else len(network.denied)

    def delete(self) -> None:
        self._sandbox.delete()


def simulation_boundary(settings: Settings) -> LocalBoundary | AcaSandboxBoundary:
    if settings.drill_host != "aca-sandbox":
        return LocalBoundary()
    if not settings.sandbox_disk_image:
        raise SandboxError("sandbox_disk_image not configured")
    return AcaSandboxBoundary(SdkSandboxBackend(settings), disk_image=settings.sandbox_disk_image, tier=settings.sandbox_tier)
