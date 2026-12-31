# /// script
# requires-python = ">=3.13"
# dependencies = ["playwright==1.64.0", "kokoro-onnx==0.6.1", "imageio-ffmpeg==0.8.2"]
# ///
"""Record the local end-to-end demo as a narrated, captioned English video (WebM, plus WebVTT of the narration).

The script starts its own `factory dev` on a free port with a temporary data directory and a temporary copy of the
kit, so a portal that is already running, `.local/` and the checkout's kit signature are never touched. It then drives
the real portals in Chromium. Every line that states a result follows a check of that result, and the recording fails
if the check does. No cloud and no model call by the product: runs use the baseline mode.

The narration is synthesized on this machine with Kokoro-82M (Apache-2.0). Its files (about 350 MB) are downloaded once
to the user cache and verified by SHA-256. Edit SCRIPT to change what is shown and said.

Usage (the tools are pinned above and are not project dependencies):
    uv run tools/demo_video.py                     # writes build/demo/local-demo.webm and .vtt
    uv run tools/demo_video.py --out FILE.webm
    uv run tools/demo_video.py --stills docs/images   # also saves the portal screenshots used in the README
    uv run --with playwright==1.64.0 playwright install chromium   # once, if the browser is missing
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import urllib.request
import uuid
import wave
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from html import escape
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlencode

import imageio_ffmpeg
import numpy as np
from kokoro_onnx import Kokoro
from playwright.sync_api import APIRequestContext, APIResponse, Locator, Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SIZE = {"width": 1280, "height": 720}
ROLES = {
    "alice": "Alice · operator and PMO",
    "bob": "Bob · resilience lead, auditor, CAB",
    "expert": "Expert · legacy reviewer",
    "dave": "Dave · second CAB member",
}
FAULTS = ("single_node", "dual_common_cause", "capacity_after_recovery", "surge_during_fallback")
# Unset anything that could point the recording at a cloud resource, a model or another database.
CLEARED = ("AOAI_ENDPOINT", "DATABASE_URL", "DATABASE_URL_TEMPLATE", "FED_URL", "ORACLE_URL", "FACTORY_DEMO_SINGLE_USER", "FACTORY_RUNTIME_POLICY", "AGENT_HOST", "DRILL_HOST", "FAULT_INJECT")

VOICE_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
VOICE_FILES = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
VOICE, SPEED, RATE = "af_heart", 0.95, 24000


class Line(NamedTuple):
    shown: str
    said: str
    note: str = ""  # second line of a chapter card


SCRIPT = {
    "intro": Line(
        "Is this payment migration ready?",
        "Is this payment migration ready? Two fictional banks plan to replace their payment gateways, and to switch over together. This demo follows the evidence, "
        "from the first test to the final decision. All data is synthetic. Fixed rules decide whether a test passes. People decide whether the migration goes ahead.",
        "Two fictional banks, synthetic data. Rules decide pass or fail. People approve.",
    ),
    "part1": Line(
        "1. Test Bank-B's new gateway",
        "Part one. We test Bank B's new gateway. The work is split between separate roles, so that nobody can approve their own work.",
        "Separate roles, so nobody approves their own work",
    ),
    "permit": Line(
        "Bob permits failure drills, in simulation only.",
        "Bob is the resilience lead. Before anyone can run a failure drill, he issues a permit. It says which failures are allowed, how severe they may be, "
        "and when the permission expires. The drills run only in a simulation, never on a production system.",
    ),
    "start": Line(
        "Alice tests build gw-b-1.3 with that permit.",
        "Alice is the operator. She selects the build to test, version one point three, attaches Bob's permit, and starts the run. This recording uses the baseline mode, which does not use AI.",
    ),
    "wait": Line(
        "The run stops until a legacy expert confirms the specification.",
        "The run soon stops, and that is intended. The system has drafted a description of how the old gateway behaves. Someone who knows the old gateway must confirm it before testing continues. Every page shows whose turn it is.",
    ),
    "expert": Line(
        "The expert approves a fixed version of the specification.",
        "The legacy expert reads the draft, and approves this exact version. If the source changes later, a new run is needed.",
    ),
    "failed": Line(
        "Failed: 180 of 200. An independent rule engine decided, not AI.",
        "Alice resumes the run, and the result is clear. The build failed. It passed one hundred and eighty of two hundred mandatory cases. "
        "This verdict comes from an independent rule engine, not from an AI model.",
    ),
    "cause": Line(
        "20 messages were valid in format, but lost remittance text.",
        "All twenty failures have the same cause. The payment messages are valid in format, but the new gateway cut off long remittance text. "
        "The receiver would lose information about what the payment is for. A format check alone would miss this.",
    ),
    "accept": Line(
        "Bob accepts the signed report as accurate. The build still failed.",
        "Bob now acts as the auditor. He accepts the report, because it describes the result accurately. This does not turn the failure into a pass. "
        "Accepting the evidence, and passing the test, are two different things.",
    ),
    "share": Line(
        "Only a signed summary leaves the bank.",
        "Alice then shares the result with the banking federation. Only a signed summary leaves the bank. The detailed test results stay inside.",
    ),
    "part2": Line(
        "2. The board cannot approve",
        "Part two. Can the change board approve the migration? Off camera, Bank A completed the same steps, and passed all two hundred cases.",
        "Bank-A did the same steps off camera and passed 200 of 200",
    ),
    "blocked": Line(
        "One failing bank blocks the shared cutover, with a reason code.",
        "Bank A is ready, but Bank B is not. The banks switch together, so one failing bank blocks everyone. The page also gives the reason: mandatory tests failed. "
        "Alice freezes this state as a snapshot, so that the board decides on fixed evidence.",
    ),
    "hold": Line(
        "The board gets no Approve option: only Hold or Reject.",
        "Bob opens the snapshot as a member of the change board. The system does not offer him approval. He can only hold or reject, and he must give a reason. He records a hold.",
    ),
    "part3": Line(
        "3. Fix, retest, approve",
        "Part three. Bank B fixes the defect. Off camera, it repeated every step with the new build, version one point four.",
        "Off camera, Bank-B repeated every step with build gw-b-1.4",
    ),
    "fixed": Line("The fixed build passes 200 of 200.", "This time, all two hundred mandatory cases pass, including the long remittance text."),
    "ready": Line(
        "Both banks are Ready. Alice freezes a new snapshot.",
        "Both banks are now ready. The new evidence made the old snapshot invalid, so Alice freezes a new one.",
    ),
    "bob": Line("Bob approves. One vote is not enough.", "Bob approves, but the migration is not approved yet. One vote is not enough."),
    "dave": Line(
        "Dave approves too. Two different people are required.", "Dave, a second board member, approves the same snapshot. With two different people in agreement, the simulated switch can begin."
    ),
    "part4": Line(
        "4. Watch the simulated cutover",
        "Part four. The simulated switch has started, and monitoring is running.",
        "Fixed rules raise alerts. People choose the response.",
    ),
    "inject": Line("Alice injects a spike of rejected payments.", "To test the monitoring, Alice simulates a problem at Bank B: a sudden rise in rejected payments."),
    "watch": Line(
        "Three bad reports in a row trigger the rule.",
        "Each bank sends a summary every five seconds. A single bad report could be noise, so this rule waits for three in a row.",
    ),
    "alert": Line(
        "The rule fires and suspends the wave.",
        "Here is the alert. The rule has suspended the migration, and it shows the numbers behind it. The system lists possible responses, but it does not choose one.",
    ),
    "decision": Line(
        "Bob records the decision. The bank acts outside this product.",
        "Bob decides to hold new payments, and records his reason. The system only stores this decision. Any action on a real payment system is taken by the bank's own staff, outside this product.",
    ),
    "outro": Line(
        "Rules judge. People decide.",
        "To sum up: rules judge the tests, people make the decisions, and each decision is recorded with its reason. This was a simulation. "
        "The product has no way to run a real migration in production. Thank you for watching.",
        "Simulation only: this product cannot run a production cutover.",
    ),
}


class Narration:
    """Synthesizes every line before recording, then places each clip where its line was shown."""

    def __init__(self) -> None:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "verification-factory" / "kokoro-v1.0"
        cache.mkdir(parents=True, exist_ok=True)
        for name, digest in VOICE_FILES.items():
            target = cache / name
            if not target.exists():
                print(f"downloading {name}")
                part = target.with_suffix(".part")
                urllib.request.urlretrieve(VOICE_URL + name, part)
                part.replace(target)
            with target.open("rb") as fh:
                if hashlib.file_digest(fh, "sha256").hexdigest() != digest:
                    raise RuntimeError(f"{target} does not match its pinned SHA-256; delete it and retry")
        kokoro = Kokoro(str(cache / "kokoro-v1.0.onnx"), str(cache / "voices-v1.0.bin"))
        self.clips: dict[str, np.ndarray] = {}
        for key, line in SCRIPT.items():
            # The phonemizer reads the letter in "Bank A" as an article ("Banka").
            self.clips[key], rate = kokoro.create(line.said.replace("Bank A", "Bank eigh"), voice=VOICE, speed=SPEED, lang="en-us")
            assert rate == RATE
        self.placed: list[tuple[str, float]] = []

    def seconds(self, key: str) -> float:
        return len(self.clips[key]) / RATE

    def mux(self, silent: Path, out: Path) -> None:
        """Add the narration to the silent recording and write the spoken text beside it as WebVTT."""
        track = np.zeros(int((self.placed[-1][1] + self.seconds(self.placed[-1][0]) + 1) * RATE), dtype=np.float32)
        cues = ["WEBVTT\n"]
        for key, at in self.placed:
            start = int(at * RATE)
            track[start : start + len(self.clips[key])] += self.clips[key]
            # One cue per sentence, timed by its share of the text; the constant stands for the pause after it.
            sentences = re.split(r"(?<=[.?!]) ", SCRIPT[key].said)
            weights = [len(sentence) + 8 for sentence in sentences]
            for sentence, weight in zip(sentences, weights, strict=True):
                end = at + self.seconds(key) * weight / sum(weights)
                cues.append(f"{timestamp(at)} --> {timestamp(end)}\n{sentence}\n")
                at = end
        wav = silent.with_suffix(".wav")
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(track, -1, 1) * 32767).astype("<i2").tobytes())
        audio = ["-af", "loudnorm=I=-16:TP=-1.5", "-ar", "48000", "-c:a", "libopus", "-b:a", "96k"]
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-i", silent, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy", *audio, out], check=True)
        out.with_suffix(".vtt").write_text("\n".join(cues), encoding="utf-8")


def timestamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3_600_000:02}:{ms // 60_000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def wait_for[T](what: str, probe: Callable[[], T | None], timeout_s: float = 60) -> T:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if (value := probe()) is not None:
            return value
        time.sleep(0.25)
    raise TimeoutError(f"timed out waiting for {what}")


@contextmanager
def portal() -> Iterator[str]:
    """Run an isolated local portal and yield its base URL."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="factory-demo-") as tmp:
        shutil.copytree(ROOT / "kit", Path(tmp) / "kit", ignore=shutil.ignore_patterns("MANIFEST.json"))
        env = {k: v for k, v in os.environ.items() if k not in (*CLEARED, "VIRTUAL_ENV")}
        env |= {"FACTORY_ENV": "local", "DATA_DIR": f"{tmp}/data", "KIT_DIR": f"{tmp}/kit"}
        log = Path(tmp) / "server.log"
        with log.open("w") as out:
            server = subprocess.Popen(["uv", "run", "--frozen", "factory", "dev", "--port", str(port)], cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT)
            try:

                def ready() -> bool | None:
                    if server.poll() is not None:
                        raise RuntimeError(f"the local portal stopped:\n{log.read_text()[-2000:]}")
                    with socket.socket() as probe:
                        return True if probe.connect_ex(("127.0.0.1", port)) == 0 else None

                wait_for("the local portal", ready)
                yield f"http://127.0.0.1:{port}"
            finally:
                server.send_signal(signal.SIGINT)
                try:
                    server.wait(15)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


class Api:
    """The same portal endpoints, used to wait for asynchronous runs and to do the steps the video skips."""

    def __init__(self, request: APIRequestContext) -> None:
        self.request = request

    def get(self, user: str, path: str) -> Any:
        r = self.request.get(path, headers={"x-dev-user": user})
        assert r.ok, f"GET {path}: {r.status} {r.text()[:300]}"
        return r.json()

    def post(self, user: str, path: str, form: dict[str, Any]) -> APIResponse:
        headers = {"x-dev-user": user, "content-type": "application/x-www-form-urlencoded"}
        r = self.request.post(path, headers=headers, data=urlencode(form, doseq=True))
        assert r.ok, f"POST {path}: {r.status} {r.text()[:300]}"
        return r

    def permit(self, bank: str) -> str:
        form = {"env_id": f"sim-{bank}-01", "fault_types": FAULTS, "max_intensity": 1.5, "max_duration_s": 600, "valid_hours": 8}
        match = re.search(r"permit-[0-9a-f]+", self.post("bob", f"/{bank}/permits", form).text())
        assert match, "no permit was issued"
        return match.group(0)

    def run_in(self, bank: str, run_id: str, status: str) -> dict[str, Any]:
        def probe() -> dict[str, Any] | None:
            run = self.get("alice", f"/{bank}/api/runs/{run_id}")
            return run if run["status"] == status else None

        return wait_for(f"{run_id} to be {status}", probe)

    def alert(self, rule_id: str) -> dict[str, Any]:
        return wait_for(rule_id, lambda: next((a for a in self.get("alice", "/fed/api/alerts") if a["rule_id"] == rule_id), None))

    def verify_and_share(self, bank: str, build: str, permit_id: str) -> tuple[str, dict[str, Any]]:
        """Run, expert review, resume, audit and receipt with the same roles as on screen."""
        form = {"idempotency_key": str(uuid.uuid4()), "gateway_build": build, "ai_mode": "baseline", "permit_id": permit_id, "run_type": "bank-regression"}
        run_id = self.post("alice", f"/{bank}/runs", form).url.rsplit("/", 1)[1]
        waiting = self.run_in(bank, run_id, "WaitingForHuman")
        review = {"state_version": waiting["state_version"], "catalog_sha256": waiting["steps"]["a1_understanding"]["artifact_sha256"], "decision": "Approved", "reasons": "Specification confirmed"}
        self.post("expert", f"/{bank}/runs/{run_id}/catalog-review", review)
        self.post("alice", f"/{bank}/runs/{run_id}/resume", {"permit_id": permit_id})
        done = self.run_in(bank, run_id, "Completed")
        package = done["steps"]["a5_evidence"]["summary"]["package_id"]
        self.post("bob", f"/{bank}/evidence/{package}/review", {"decision": "Accepted", "reasons": "Report is accurate"})
        self.post("alice", f"/{bank}/evidence/{package}/receipt", {})
        return run_id, done


class Film:
    """Captions and chapter cards block while their line is spoken and then remove themselves."""

    def __init__(self, page: Page, narration: Narration, stills: Path | None = None) -> None:
        self.page = page
        self.narration = narration
        self.stills = stills
        self.started = time.monotonic()
        self.user = ""

    def show_actions(self) -> None:
        self.page.screencast.show_actions(style={"title": "display:none"})

    def still(self, name: str) -> None:
        """Save the top of the page, without captions, for the documentation."""
        if self.stills:
            self.page.screencast.hide_actions()
            self.page.screenshot(path=self.stills / f"ui-{name}.png", full_page=True, clip={"x": 0, "y": 0, "width": SIZE["width"], "height": 860}, animations="disabled")
            self.show_actions()

    def _speak(self, key: str) -> float:
        """Place the clip now and return how long its line stays on screen, in milliseconds."""
        self.narration.placed.append((key, time.monotonic() - self.started + 0.2))
        return (self.narration.seconds(key) + 0.6) * 1000

    def chapter(self, key: str) -> None:
        self.page.screencast.show_chapter(SCRIPT[key].shown, description=SCRIPT[key].note, duration=self._speak(key))

    def say(self, key: str) -> None:
        self.page.screencast.show_overlay(
            '<div style="position:fixed;left:0;right:0;bottom:0;padding:12px 32px 16px;background:#091626;color:#fff;font-family:system-ui,sans-serif;text-align:center">'
            f'<div style="font-size:15px;color:#8fc7ff;font-weight:600">{escape(ROLES[self.user])}</div><div style="font-size:25px;line-height:1.3">{escape(SCRIPT[key].shown)}</div></div>',
            duration=self._speak(key),
        )

    def act_as(self, user: str, path: str) -> None:
        """Switch person through the local sign-in page, then open the page they work on."""
        self.user = user
        self.page.goto(f"/bank-b/dev/login?user={user}")
        self.page.goto(path)

    def show(self, target: Locator) -> None:
        expect(target).to_be_visible()
        target.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'smooth'})")
        self.page.wait_for_timeout(500)

    def press(self, name: str) -> None:
        button = self.page.get_by_role("button", name=name)
        self.show(button)
        button.click()

    def kpi(self, label: str, value: str) -> None:
        card = self.page.locator(".card").filter(has=self.page.get_by_text(label, exact=True))
        expect(card.locator(".kpi")).to_contain_text(value)


def record(film: Film, api: Api) -> None:
    page = film.page

    film.chapter("intro")

    film.chapter("part1")
    film.act_as("bob", "/bank-b/drills")
    film.say("permit")
    film.press("Issue permit")
    row = page.get_by_role("row").filter(has_text=re.compile("permit-.*Approved"))
    film.show(row)
    permit_b = row.get_by_role("cell").first.inner_text().split()[0]

    film.act_as("alice", "/bank-b/")
    film.say("start")
    page.get_by_label("Gateway build under test").select_option("gw-b-1.3")
    page.get_by_label("Adaptive testing mode").select_option("baseline")
    page.get_by_label("SimPermit for drills").select_option(permit_b)
    film.press("Start run")
    page.wait_for_url("**/bank-b/runs/run-*")
    run_url = page.url
    run_id = run_url.rsplit("/", 1)[1]
    api.run_in("bank-b", run_id, "WaitingForHuman")
    expect(page.get_by_text("Waiting for: Legacy expert")).to_be_visible()  # the page updates by itself
    film.show(page.get_by_text("Waiting for: Legacy expert"))
    film.say("wait")

    film.act_as("expert", run_url)
    page.get_by_role("radio", name="Approve").check()
    page.get_by_label("Reasons", exact=True).fill("Specification confirmed")
    film.say("expert")
    film.press("Record review")
    film.show(page.get_by_text("Review v1"))
    page.wait_for_timeout(600)

    film.act_as("alice", run_url)
    page.get_by_label("SimPermit", exact=True).select_option(permit_b)
    film.press("Resume with permit")
    failed = api.run_in("bank-b", run_id, "Completed")
    expect(page.get_by_role("heading", name="gw-b-1.3: failed")).to_be_visible()
    film.kpi("Mandatory tests", "180 / 200")
    film.still("run-failed")
    film.show(page.get_by_text("Waiting for: Bank auditor"))
    film.say("failed")
    failures = api.request.get(f"/bank-b/runs/{run_id}/failures", headers={"x-dev-user": "alice"}).text()
    assert len(re.findall(r"L1 <span[^>]*><span[^>]*>[^<]*</span> Passed</span>", failures)) == 20, "not every failed case passed the format layer"
    assert "20 failed or undetermined tests" in failures and failures.count("MAP-RMT-01") == 20, "the failures have another cause"
    film.show(page.get_by_role("cell", name="MAP-RMT-01").first)
    film.say("cause")

    package = failed["steps"]["a5_evidence"]["summary"]["package_id"]
    film.act_as("bob", f"/bank-b/evidence/{package}")
    page.get_by_role("radio", name="Accept the report").check()
    page.get_by_label("Reasons (required)").fill("Report is accurate")
    film.show(page.get_by_text("Is this report accurate and complete?"))
    film.say("accept")
    film.press("Record review")
    film.kpi("3. Accepted by a person", "Accepted")

    film.act_as("alice", f"/bank-b/evidence/{package}")
    film.show(page.get_by_role("button", name="Share signed readiness receipt"))
    film.say("share")
    film.press("Share signed readiness receipt")
    page.wait_for_url("**/bank-b/evidence")

    bank_a_id, bank_a = api.verify_and_share("bank-a", "gw-a-2.1", api.permit("bank-a"))
    assert (bank_a["qualification"], bank_a["steps"]["a2_mandatory"]["summary"]["passed"]) == ("Passed", 200)

    film.chapter("part2")
    film.act_as("alice", "/fed/")
    expect(page.get_by_role("heading", name="Not every bank is ready")).to_be_visible()
    film.still("wave-not-ready")
    film.show(page.get_by_text("What is missing", exact=True))
    film.say("blocked")
    page.get_by_text("Freeze a snapshot now").click()
    film.press("Freeze a new snapshot for CAB")
    page.wait_for_url("**/fed/snapshots/*")
    film.act_as("bob", page.url)
    decision = page.get_by_role("group", name="Decision")
    expect(decision.get_by_role("radio")).to_have_count(2)
    expect(decision.get_by_role("radio", name="Approve")).to_have_count(0)
    decision.get_by_role("radio", name="Hold").check()
    page.get_by_label("Reason (required)").fill("Fix the remittance loss first")
    film.show(decision)
    film.say("hold")
    film.press("Record decision")
    expect(page.get_by_text("Hold by Bob")).to_be_visible()
    film.show(page.get_by_text("Hold by Bob"))
    page.wait_for_timeout(800)

    fixed_id, fixed = api.verify_and_share("bank-b", "gw-b-1.4", permit_b)
    assert fixed["qualification"] == "Passed", fixed["qualification"]

    film.chapter("part3")
    film.act_as("alice", f"/bank-b/runs/{fixed_id}")
    film.kpi("Mandatory tests", "200 / 200")
    film.show(page.get_by_text("Mandatory tests", exact=True).last)
    film.say("fixed")
    page.goto("/fed/")
    expect(page.get_by_role("heading", name="Every bank is ready")).to_be_visible()
    film.say("ready")
    film.press("Freeze a new snapshot for CAB")
    page.wait_for_url("**/fed/snapshots/*")
    snapshot = page.url
    for user, count in (("bob", "1 of 2"), ("dave", "2 of 2")):
        film.act_as(user, snapshot)
        if user == "bob":
            film.still("board-decision")
        page.get_by_role("radio", name="Approve").check()
        page.get_by_label("Reason (required)").fill("Both banks are ready")
        film.press("Record decision")
        film.kpi("Board approvals", count)
        film.show(page.get_by_text("Board approvals", exact=True))
        film.say(user)

    film.chapter("part4")
    film.act_as("alice", "/bank-b/wave")
    page.get_by_label("Problem to simulate").select_option("reject_spike")
    film.say("inject")
    film.press("Apply")
    film.act_as("bob", "/fed/monitor")
    film.say("watch")
    api.alert("MON-REJ-01")
    api.post("alice", "/bank-b/wave/inject", {"mode": ""})  # otherwise the same problem raises a second alert
    alert = page.get_by_role("region", name="Alert MON-REJ-01")
    expect(alert).to_be_visible(timeout=10_000)  # the page updates by itself
    expect(page.locator(".head")).to_contain_text("Suspended")
    film.still("monitoring-alert")
    film.show(alert)
    film.say("alert")
    alert.get_by_label("Record CAB decision").select_option("Hold")
    alert.get_by_label("Reason (required)").fill("Investigate the rejects")
    film.press("Record decision")
    expect(page.get_by_role("cell", name="Investigate the rejects")).to_be_visible()
    film.show(page.get_by_role("heading", name="Decision history"))
    film.say("decision")
    print(f"bank-b {run_id} Failed 180/200; bank-a {bank_a_id} Passed; bank-b {fixed_id} Passed; {Path(snapshot).name} Approved; MON-REJ-01, wave Suspended")
    film.chapter("outro")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "demo" / "local-demo.webm")
    parser.add_argument("--stills", type=Path, help="also save portal screenshots as ui-*.png in this directory")
    args = parser.parse_args()
    out = args.out.resolve()
    if out.suffix != ".webm":
        parser.error("--out must end in .webm")
    out.parent.mkdir(parents=True, exist_ok=True)
    print("synthesizing the narration")
    narration = Narration()
    silent = out.with_suffix(".silent.webm")
    with portal() as url, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(base_url=url, viewport=SIZE).new_page()
        api = Api(p.request.new_context(base_url=url))
        page.goto("/")
        page.screencast.start(path=silent, size=SIZE)
        film = Film(page, narration, args.stills)
        try:
            film.show_actions()
            record(film, api)
        except BaseException:
            page.screenshot(path=out.with_suffix(".failed.png"))
            print(f"recording failed; the partial video is {silent}")
            raise
        finally:
            page.screencast.stop()
            browser.close()
    narration.mux(silent, out)
    silent.unlink()
    silent.with_suffix(".wav").unlink()
    print(f"wrote {out} ({time.monotonic() - film.started:.0f} s, {out.stat().st_size / 1e6:.1f} MB) and {out.with_suffix('.vtt').name}")


if __name__ == "__main__":
    main()
