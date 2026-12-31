"""Command line entry point. One image, role chosen by FACTORY_ROLE (Azure) or by sub-command (local)."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

import typer

from factory import obs
from factory.config import get_settings

app = typer.Typer(no_args_is_help=True, add_completion=False)
kit_app = typer.Typer(no_args_is_help=True)
eval_app = typer.Typer(no_args_is_help=True)
app.add_typer(kit_app, name="kit", help="Kit supply chain: fetch schemas, sign, verify")
app.add_typer(eval_app, name="eval", help="Evaluation harness and measurements")
hosted_app = typer.Typer(no_args_is_help=True)
app.add_typer(hosted_app, name="hosted", help="Foundry hosted agent container for A1/A2/A5 (opt-in, ADR-I08)")
governance_app = typer.Typer(no_args_is_help=True)
app.add_typer(governance_app, name="governance", help="Agent registry export")
sim_app = typer.Typer(no_args_is_help=True)
app.add_typer(sim_app, name="sim", help="Simulation-boundary commands executed inside a drill sandbox (ADR-I09)")
harness_app = typer.Typer(no_args_is_help=True)
app.add_typer(harness_app, name="harness", help="Inspect the versioned Copilot SDK harness or expose its formal-run MCP entry point")


def _harness_inspection(scope: str | None) -> dict[str, Any]:
    from factory.governance import CharterViolation
    from factory.harness.config import HarnessConfigError
    from factory.harness.mcp import inspect_harness
    from factory.policy import PolicyError

    try:
        return inspect_harness(scope or get_settings().bank_id)
    except (HarnessConfigError, PolicyError, CharterViolation) as exc:
        obs.event("harness.configuration_invalid", error=type(exc).__name__)
        typer.echo(json.dumps({"status": "invalid", "reason": str(exc)}), err=True)
        raise typer.Exit(2) from exc


@harness_app.command("validate")
def harness_validate(scope: str | None = None) -> None:
    """Validate configuration without starting a model or the Copilot runtime."""
    result = _harness_inspection(scope)
    typer.echo(json.dumps({k: result[k] for k in ("status", "scope", "profile_id", "sha256")}))


@harness_app.command("prepare-runtime")
def harness_prepare_runtime() -> None:
    """Install the SDK-pinned, checksum-verified runtime into this Python environment."""
    from factory.harness.installation import prepare_runtime

    typer.echo(str(prepare_runtime()))


@harness_app.command("runtime-check")
def harness_runtime_check() -> None:
    """Run a synthetic completion through the real SDK, without any external model call."""
    import asyncio

    from factory.harness.config import load_bundle
    from factory.harness.models import ScriptedModel
    from factory.harness.runtime import Budget, Trace, build_agent

    bundle = load_bundle()
    model = ScriptedModel(lambda messages: "{}")
    budget = Budget.default(bundle)
    result = asyncio.run(build_agent(model, "a5-evidence", [], budget, Trace("a5", "runtime-check", None, bundle=bundle)).run({"synthetic": True}))
    if result.text != "{}" or model.calls != 1:
        raise typer.Exit(1)
    typer.echo(json.dumps({"status": "passed", "provider": "scripted", "model_calls": model.calls, "runtime": bundle.runtime_version, "harness_sha256": bundle.sha256}))


@harness_app.command("inspect")
def harness_inspect(scope: str | None = None) -> None:
    """Print resolved, content-free settings and provenance."""
    typer.echo(json.dumps(_harness_inspection(scope), indent=2))


@harness_app.command("export-mcp")
def harness_export_mcp(out: Path = typer.Option(..., help="Destination for the native Copilot MCP registration")) -> None:
    """Project the canonical MCP registration for clients using a workspace-root .mcp.json."""
    from factory.harness.config import configuration_root

    if out.exists():
        raise typer.BadParameter("destination already exists; merge existing MCP configuration explicitly")
    source = json.loads((configuration_root() / "mcp.json").read_text(encoding="utf-8"))
    out.write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")
    typer.echo(str(out))


@harness_app.command("mcp")
def harness_mcp() -> None:
    """Serve only the scope-bound formal-run tools over stdio."""
    from factory.harness.mcp import FactoryBridge, create_server

    settings = get_settings()
    obs.configure("factory-mcp")
    bridge = FactoryBridge(settings.bank_id, settings.factory_api_url or f"http://127.0.0.1:8000/{settings.bank_id}")
    create_server(bridge).run()


def _monitor_loop(stop: threading.Event) -> None:
    from factory.agents.a4_explain import make_explainer
    from factory.harness.models import AzureModel
    from factory.monitor.engine import MonitorEngine
    from factory.runtime import fed_db, participants

    s = get_settings()
    explainer = make_explainer(AzureModel) if s.aoai_endpoint else None
    engine = MonitorEngine(fed_db(), s.kit_dir, [p["participant_id"] for p in participants()], explainer)
    while not stop.is_set():
        try:
            engine.tick()
            MONITOR_HEALTH["last_ok"] = time.monotonic()
        except Exception as exc:  # the loop must survive transient DB errors; /readyz turns 503 if they persist
            MONITOR_HEALTH["errors"] += 1
            obs.event("monitor.tick_error", error=type(exc).__name__)
        time.sleep(1.0)


# The sign-in sidecar keeps idle connections to this process and reuses them. If this process closes them first (the
# server's default is 5 s), a reused connection fails and the caller gets a 500 that never reaches our own telemetry.
KEEP_ALIVE_S = 130


def warm_up(role: str, first_read: Callable[[], Any]) -> None:
    """Opens the database and resolves keys before the port opens. A replica that scaling adds under load otherwise does
    this inside its first request, which took 14 s. A failure is reported and does not stop the start."""
    started = time.monotonic()
    try:
        first_read()
    except Exception as exc:
        obs.event("portal.warm_up_failed", role=role, error=type(exc).__name__)
        return
    obs.event("portal.warm_up_done", role=role, seconds=round(time.monotonic() - started, 1))


MONITOR_HEALTH: dict[str, float] = {"last_ok": 0.0, "errors": 0}


def monitor_ready() -> tuple[bool, str]:
    """Ready only while the deterministic monitor has completed a tick within the freshness limit."""
    if not MONITOR_HEALTH["last_ok"]:
        return False, "monitor has not completed a tick"
    age = time.monotonic() - MONITOR_HEALTH["last_ok"]
    limit = max(get_settings().freshness_limit_s * 2, 10.0)
    return (age <= limit, f"last tick {age:.0f}s ago (limit {limit:.0f}s)")


@app.command()
def serve(port: int = 8000, host: str = "0.0.0.0") -> None:
    """Serve the app for FACTORY_ROLE (bank-portal | oracle | fed-portal | fed-monitor)."""
    import uvicorn
    from fastapi import FastAPI

    s = get_settings()
    obs.configure(s.factory_role)
    role = s.factory_role
    stop = threading.Event()
    web: FastAPI
    if role == "bank-portal":
        from factory.runtime import bank_db
        from factory.web.bank_app import create_bank_app

        web = create_bank_app(s.bank_id)
        warm_up(role, lambda: bank_db(s.bank_id))
        threading.Thread(target=web.state.producer.loop, daemon=True).start()
    elif role == "oracle":
        from factory.web.oracle_app import create_oracle_app

        web = create_oracle_app()
    elif role == "fed-portal":
        from factory.web.fed_app import create_fed_app, federation_service

        web = create_fed_app()
        warm_up(role, lambda: federation_service().wave_status())
    elif role == "fed-monitor":
        from factory.web.common import add_common
        from factory.web.fed_app import federation_service

        federation_service()
        web = FastAPI(title="monitor", docs_url=None, redoc_url=None)
        add_common(web, "fed-monitor", ready=monitor_ready)
        threading.Thread(target=_monitor_loop, args=(stop,), daemon=True).start()
    else:
        raise typer.BadParameter(f"unsupported role for serve: {role}")
    # Only the Container Apps ingress (Envoy, in the environment's infrastructure subnet) may set forwarded headers.
    uvicorn.run(web, host=host, port=port, log_level="warning", proxy_headers=True, forwarded_allow_ips=s.forwarded_allow_ips, timeout_keep_alive=KEEP_ALIVE_S)


@app.command()
def dev(port: int = 8000, producers: bool = True) -> None:
    """Local all-in-one: /bank-a, /bank-b, /fed with the monitor loop and mock-wave producers."""
    import uvicorn
    from fastapi import FastAPI

    from factory.web.bank_app import create_bank_app
    from factory.web.common import add_local_index
    from factory.web.fed_app import create_fed_app

    obs.configure("local-dev")
    _ensure_local_kit()
    root = FastAPI(docs_url=None, redoc_url=None)
    banks = {b: create_bank_app(b) for b in ("bank-a", "bank-b")}
    for b, sub in banks.items():
        root.mount(f"/{b}", sub)
    root.mount("/fed", create_fed_app())

    add_local_index(root)

    stop = threading.Event()
    threading.Thread(target=_monitor_loop, args=(stop,), daemon=True).start()
    if producers:
        for sub in banks.values():
            threading.Thread(target=sub.state.producer.loop, daemon=True).start()
    uvicorn.run(root, host="127.0.0.1", port=port, log_level="warning")


@app.command()
def worker(once: bool = True, run_id: Annotated[str | None, typer.Option(help="process a specific run (local)")] = None) -> None:
    """Process queued runs for BANK_ID. In Azure: one Storage Queue message per job execution."""
    from factory.orchestrator import Orchestrator

    s = get_settings()
    obs.configure(f"worker-{s.bank_id}")
    if run_id:
        typer.echo(Orchestrator(s.bank_id).process(run_id).value)
        return
    if not s.storage_account_name:
        raise typer.BadParameter("STORAGE_ACCOUNT_NAME is required for queue mode")
    from azure.storage.queue import QueueClient

    from factory.runtime import credential

    q = QueueClient(f"https://{s.storage_account_name}.queue.core.windows.net", s.storage_queue_name, credential=credential())
    while True:
        msgs = list(q.receive_messages(max_messages=1, visibility_timeout=1800))
        if not msgs:
            typer.echo("queue empty")
            return
        handle_queue_message(q, msgs[0], s.bank_id, Orchestrator(s.bank_id).process)
        if once:
            return


MAX_DEQUEUE = 5


def handle_queue_message(q: Any, msg: Any, bank_id: str, process: Any) -> str:
    """Deletes a run message only when the run reached a terminal or human-wait state.

    A run still held by another worker's lease (or interrupted) keeps its message and becomes visible again after the
    lease; an exception leaves it invisible until the visibility timeout. After MAX_DEQUEUE deliveries the run is failed
    with RetryLimitExceeded and the message removed, so a poison message cannot loop or disappear silently.
    """
    from factory.contracts import TERMINAL_RUN_STATUSES, Reason, RunStatus
    from factory.orchestrator import LEASE, transition
    from factory.runtime import bank_db

    run_id = json.loads(msg.content)["run_id"]
    if int(getattr(msg, "dequeue_count", 0) or 0) > MAX_DEQUEUE:
        try:
            transition(bank_db(bank_id), run_id, RunStatus.FAILED, reason=Reason.RETRY_LIMIT.value, detail=f"run message delivered more than {MAX_DEQUEUE} times")
        except Exception as exc:  # already terminal or unknown run: the message is still removed, the event records why
            obs.event("worker.dead_letter_transition_failed", run_id=run_id, error=type(exc).__name__)
        q.delete_message(msg)
        obs.event("worker.message_dead_lettered", run_id=run_id, reason=Reason.RETRY_LIMIT.value, dequeue_count=msg.dequeue_count)
        return "dead-lettered"
    status = process(run_id)
    if status in TERMINAL_RUN_STATUSES or status == RunStatus.WAITING_FOR_HUMAN:
        q.delete_message(msg)
        obs.event("worker.message_done", run_id=run_id, status=status.value)
        return "done"
    q.update_message(msg, visibility_timeout=int(LEASE.total_seconds()))
    obs.event("worker.message_retry_later", run_id=run_id, status=status.value)
    return "retry"


# ---------------------------------------------------------------- kit


@kit_app.command("fetch-schemas")
def fetch_schemas() -> None:
    from factory.kit.schemas import fetch

    for st in fetch(get_settings().kit_dir):
        typer.echo(f"{st.message}: {'ok' if st.available else 'UNAVAILABLE ' + str(st.reason)}")


@kit_app.command("sign")
def kit_sign(
    key_file: Path | None = typer.Option(None, envvar="KIT_PUBLISHER_KEY_FILE", help="PEM release key (azd hook / CI secret)"),
    kid: str = typer.Option("", envvar="KIT_PUBLISHER_KID"),
    kv_key_id: str = typer.Option("", envvar="KIT_PUBLISHER_KEY_ID", help="Key Vault key id (when the publisher runs inside the private network)"),
    publisher_id: str = "consortium-kit-publisher",
    builder: str = typer.Option("local-dev", envvar="KIT_BUILDER"),
) -> None:
    """Sign kit/MANIFEST.json with a release key file, a Key Vault key, or the local dev key."""
    from factory.kit.manifest import sign_kit
    from factory.runtime import kit_publisher_signer
    from factory.signing import LocalSigner

    s = get_settings()
    if key_file:
        signer: Any = LocalSigner(key_file, kid=kid or None)
    elif kv_key_id:
        from azure.identity import DefaultAzureCredential

        from factory.signing import KeyVaultSigner

        signer = KeyVaultSigner(kv_key_id, DefaultAzureCredential(exclude_interactive_browser_credential=True))
    else:
        signer = kit_publisher_signer()
        publisher_id = "dev-local-publisher"
    env = sign_kit(s.kit_dir, signer, publisher_id, builder)
    typer.echo(f"signed {len(env.payload['files'])} files as {publisher_id} ({builder}) kid={env.kid}")


@kit_app.command("verify")
def kit_verify() -> None:
    from factory.kit.manifest import verify_kit
    from factory.runtime import kit_trust

    v = verify_kit(get_settings().kit_dir, kit_trust())
    typer.echo(json.dumps(v.__dict__, default=str, indent=1))
    raise typer.Exit(0 if v.ok else 1)


def _ensure_local_kit() -> None:
    from factory.kit.manifest import MANIFEST, verify_kit
    from factory.kit.schemas import fetch
    from factory.runtime import kit_trust

    s = get_settings()
    if not (s.kit_dir / "schemas" / "iso20022").exists():
        fetch(s.kit_dir)
    if not (s.kit_dir / MANIFEST).exists() or not verify_kit(s.kit_dir, kit_trust()).ok:
        kit_sign(key_file=None, kid="", kv_key_id="", publisher_id="dev-local-publisher", builder="local-dev")


# ---------------------------------------------------------------- eval (implemented in factory.eval)


@eval_app.command("all")
def eval_all(out: Path = Path("docs/evidence"), reps: int = 5) -> None:
    """Run every measurement available in this environment and write evidence JSON."""
    from factory.eval.harness import run_all

    run_all(out, reps=reps)


@eval_app.command("models")
def eval_models(out: Path = Path("docs/evidence"), reps: int = 5, models: str = "", workers: int = 1) -> None:
    from factory.eval.harness import eval_models as run
    from factory.eval.harness import export_evidence

    run(out, reps=reps, models=[m for m in models.split(",") if m] or None, workers=workers)
    export_evidence(out)


@eval_app.command("select")
def eval_select(models: str, gates_from: Path, out: Path = Path("docs/evidence"), reps: int = 3, workers: int = 1) -> None:
    """Compare candidate models on already used defects, to choose the one to confirm with `eval holdout`."""
    from factory.eval.operations import eval_select as run

    run(out, [m for m in models.split(",") if m], gates_from, reps=reps, workers=workers)


@eval_app.command("deterministic")
def eval_deterministic(out: Path = Path("docs/evidence")) -> None:
    from factory.eval.harness import eval_deterministic as run

    run(out)


@eval_app.command("monitor")
def eval_monitor(out: Path = Path("docs/evidence")) -> None:
    from factory.eval.harness import eval_monitor as run

    run(out)


@eval_app.command("api")
def eval_api(out: Path = Path("docs/evidence"), seconds: int = 30, concurrency: int = 10) -> None:
    from factory.eval.harness import eval_api as run

    run(out, seconds=seconds, concurrency=concurrency)


@eval_app.command("load")
def eval_load(out: Path = Path("docs/evidence"), seconds: float = 30) -> None:
    """Raise read concurrency step by step and record where the p95 line stops holding."""
    from factory.eval.harness import export_evidence
    from factory.eval.operations import eval_load as run

    run(out, seconds=seconds)
    export_evidence(out)


@eval_app.command("monitor-cloud")
def eval_monitor_cloud(out: Path = Path("docs/evidence"), seconds: int = 60) -> None:
    """Replay the monitoring load on a scratch Azure SQL database (its name must end with -bench)."""
    from factory.eval.harness import export_evidence
    from factory.eval.operations import eval_monitor_cloud as run

    run(out, seconds=seconds)
    export_evidence(out)


@eval_app.command("isolation")
def eval_isolation(out: Path = Path("docs/evidence")) -> None:
    """Stop one of 3, 5 and 8 synthetic participants and check the others (local, no cloud, no model)."""
    from factory.eval.operations import eval_isolation as run

    raise typer.Exit(0 if run(out)["verdict"] == "pass" else 1)


@eval_app.command("holdout")
def eval_holdout(
    out: Path = Path("docs/evidence"),
    model: str = "gpt-6.3-astra",
    reps: int = 3,
    reference: str = "",
    workers: int = 1,
    seed: Annotated[int, typer.Option(help="defect series: 20261227, 20261231 or 2026123102")] = 20261231,
    defects: Annotated[int | None, typer.Option(help="only the first defects of the series, for a pilot")] = None,
    only: Annotated[str, typer.Option(help="only these defects, for example H20,H21 (COMPLETION_PLAN)")] = "",
    attempts: Annotated[int, typer.Option(min=1, help="start a run again when its model cannot be reached")] = 1,
) -> None:
    """Compare the agent with AI-free testing on generated defects, with the same number of tests."""
    from factory.eval.harness import export_evidence
    from factory.eval.operations import eval_holdout as run

    run(out, model=model, reps=reps, reference=reference or None, workers=workers, seed=seed, defects=defects, only=[d for d in only.split(",") if d] or None, attempts=attempts)
    export_evidence(out)


probe_app = typer.Typer(no_args_is_help=True)
app.add_typer(probe_app, name="probe", help="In-cloud probes run under a real managed identity")


@probe_app.command("cross-scope")
def probe_cross_scope(target_b64: Annotated[str, typer.Argument(help="base64 JSON describing the other bank's resources")] = "") -> None:
    """Run under one bank's identity; every access to the other bank's resources must be denied."""
    import base64

    from factory.ops import cross_scope, dump

    obs.configure("probe")
    time.sleep(15)  # let the log agent attach
    target = json.loads(base64.b64decode(target_b64) if target_b64 else os.environ["PROBE_TARGET_JSON"])
    result = cross_scope(target)
    dump(result)
    raise typer.Exit(0 if result["verdict"] == "pass" else 1)


@probe_app.command("egress")
def probe_egress(host: str = "example.com", phase: str = "deny") -> None:
    """Raw IPv4 connection attempts to one Internet host; scripts/egress_check.py compares them with the rule changes."""
    from factory.ops import dump, egress

    obs.configure("probe")
    time.sleep(15)  # let the log agent attach
    dump(egress(host, phase))


@probe_app.command("net")
def probe_net() -> None:
    """Connectivity matrix from inside the environment (used to validate egress lockdown and service addressing)."""
    import socket

    import httpx

    s = get_settings()
    time.sleep(15)  # let the log agent attach before the first line
    targets = [u for u in [s.fed_url, s.oracle_url, *(os.environ.get("PROBE_EXTRA_URLS", "").split()), "https://example.com"] if u]
    for u in targets:
        host = u.split("/")[2]
        try:
            ip = socket.gethostbyname(host)
        except OSError as exc:
            ip = f"dns-fail:{type(exc).__name__}"
        t0 = time.perf_counter()
        try:
            res: Any = httpx.get(f"{u}/healthz" if "example" not in u and "iso" not in u else u, timeout=8).status_code
        except Exception as exc:
            res = type(exc).__name__
        typer.echo(f"NETPROBE {u} ip={ip} result={res} s={time.perf_counter() - t0:.2f}")


@app.command("restore-check")
def restore_check_cmd(scope: str = typer.Option("bank", help="bank | fed")) -> None:
    from factory.ops import dump, restore_check

    obs.configure("restore-check")
    dump(restore_check(scope))


@hosted_app.command("serve")
def hosted_serve() -> None:  # pragma: no cover - container entry point
    """Serve the Foundry runtime contract (port 8088, /readiness, /invocations) for HOSTED_AGENT_ROLE."""
    from factory.hosted.server import serve

    obs.configure(f"hosted-{get_settings().hosted_agent_role or 'agent'}")
    serve()


@governance_app.command("export")
def governance_export(out: Annotated[Path | None, typer.Option(help="write JSON here instead of stdout")] = None) -> None:
    """Agent registry (owner, sponsor, identity, host, data boundary, tools, policy) for an external inventory."""
    from factory.governance import registry_manifest
    from factory.harness.config import load_bundle
    from factory.policy import runtime_policy_ref

    s = get_settings()
    bundle = load_bundle(s.bank_id)
    manifest = registry_manifest(
        bank_id=s.bank_id,
        agent_host=s.agent_host,
        model=bundle.agent("a2-conversion-testing").model,
        prompt_version=bundle.prompt_version,
        policy=runtime_policy_ref(),
        deployments=s.model_deployments,
        harness=bundle,
    )
    text = json.dumps(manifest, ensure_ascii=False, indent=1)
    if out:
        out.write_text(text + "\n", encoding="utf-8")
    else:
        typer.echo(text)


@sim_app.command("drill")
def sim_drill(
    scenario: str,
    intensity: float = 1.0,
    failover_s: float = typer.Option(..., "--failover-s"),
    secondary_tps: float = typer.Option(..., "--secondary-tps"),
    fallback_tps: float = typer.Option(..., "--fallback-tps"),
) -> None:
    """Run one deterministic twin drill and print its result as JSON (no network, no identity, no state)."""
    from factory.twin.resilience import FAULT_TYPES, run_drill

    if scenario not in FAULT_TYPES:
        raise typer.BadParameter("unknown scenario")
    result = run_drill(scenario, failover_s=failover_s, secondary_capacity_tps=secondary_tps, fallback_capacity_tps=fallback_tps, intensity=intensity).to_dict()
    typer.echo(json.dumps(result, default=str))


@sim_app.command("run-cases")
def sim_run_cases(cases: Path, build: str, currency: str = "JPY") -> None:
    """Execute candidate-converter cases from a JSON file and print the gateway observations as JSON."""
    from factory.sut.runner import execute_case

    payload = json.loads(cases.read_text(encoding="utf-8"))
    typer.echo(json.dumps([execute_case(c, build, currency) for c in payload], default=str))


def main() -> None:  # pragma: no cover
    os.environ.setdefault("PYTHONUTF8", "1")
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
