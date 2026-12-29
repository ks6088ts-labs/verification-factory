"""Kit manifest build / sign / verify (US-02).

Verification order: manifest present -> signature by a trusted publisher (registry is configured independently)
-> builder allow-listed for that publisher -> version allowed -> every file digest matches.
A correct signature proves provenance only; test correctness is checked separately by the oracle.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from factory.canonical import utcnow
from factory.contracts import KitManifest, Reason, SignedEnvelope
from factory.signing import Signer, TrustedKey, TrustRegistry, sign_payload

KIT_NAME = "consortium-migration-kit"
INCLUDE = ("cases/", "rules/", "probes/", "schemas/schemaset.json", "KIT.json")
MANIFEST = "MANIFEST.json"


def _kit_files(kit_dir: Path) -> list[Path]:
    files = []
    for p in sorted(kit_dir.rglob("*")):
        rel = p.relative_to(kit_dir).as_posix()
        if p.is_file() and any(rel == inc or rel.startswith(inc) for inc in INCLUDE):
            files.append(p)
    return files


def build_manifest(kit_dir: Path, publisher_id: str, builder: str) -> dict[str, Any]:
    kit_info = json.loads((kit_dir / "KIT.json").read_text())
    schema_set = json.loads((kit_dir / "schemas" / "schemaset.json").read_text())
    files = [{"path": p.relative_to(kit_dir).as_posix(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in _kit_files(kit_dir)]
    manifest = KitManifest(
        kit_name=KIT_NAME,
        kit_version=kit_info["version"],
        publisher_id=publisher_id,
        builder=builder,
        created_at=utcnow().replace(microsecond=0),
        schema_set={"schema_set_id": schema_set["schema_set_id"], "messages": [{k: m[k] for k in ("message", "sha256")} for m in schema_set["messages"]]},
        files=files,  # type: ignore[arg-type]
    )
    return manifest.model_dump(mode="json")


def sign_kit(kit_dir: Path, signer: Signer, publisher_id: str, builder: str) -> SignedEnvelope:
    env = sign_payload(build_manifest(kit_dir, publisher_id, builder), signer)
    (kit_dir / MANIFEST).write_text(json.dumps(env.model_dump(mode="json"), indent=1, ensure_ascii=False) + "\n")
    return env


@dataclass
class KitVerification:
    ok: bool
    reason: Reason | None = None
    detail: str | None = None
    kit_version: str | None = None
    kit_digest: str | None = None
    publisher_id: str | None = None
    builder: str | None = None
    problems: list[str] = field(default_factory=list)


def verify_kit(kit_dir: Path, trust: dict[str, Any]) -> KitVerification:
    path = kit_dir / MANIFEST
    if not path.exists():
        return KitVerification(False, Reason.KIT_REJECTED, "manifest missing")
    try:
        env = SignedEnvelope.model_validate_json(path.read_text())
        manifest = KitManifest.model_validate(env.payload)
    except ValueError as exc:
        return KitVerification(False, Reason.KIT_REJECTED, f"manifest unreadable: {type(exc).__name__}")
    publishers = {p["kid"]: p for p in trust.get("publishers", [])}
    pub = publishers.get(env.kid)
    registry = TrustRegistry([TrustedKey(p["kid"], p["public_key_pem"], p["publisher_id"]) for p in publishers.values()])
    sig = registry.verify(env)

    def fail(reason: Reason, detail: str, problems: list[str] | None = None) -> KitVerification:
        return KitVerification(False, reason, detail, kit_version=manifest.kit_version, publisher_id=manifest.publisher_id, builder=manifest.builder, problems=problems or [])

    if not sig.ok or pub is None:
        return fail(sig.reason or Reason.UNTRUSTED_ISSUER, "publisher signature not trusted")
    if pub["publisher_id"] != manifest.publisher_id:
        return fail(Reason.UNTRUSTED_ISSUER, "publisher id does not match signing key")
    if not any(fnmatch.fnmatch(manifest.builder, b) for b in pub.get("allowed_builders", [])):
        return fail(Reason.KIT_REJECTED, "builder workflow not allow-listed")
    if not any(fnmatch.fnmatch(manifest.kit_version, v) for v in trust.get("allowed_kit_versions", [])):
        return fail(Reason.KIT_REJECTED, "kit version not allowed")
    problems = []
    listed = {f.path: f.sha256 for f in manifest.files}
    for p in _kit_files(kit_dir):
        rel = p.relative_to(kit_dir).as_posix()
        if rel not in listed:
            problems.append(f"unlisted:{rel}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != listed[rel]:
            problems.append(f"digest:{rel}")
    for rel in listed:
        if not (kit_dir / rel).exists():
            problems.append(f"missing:{rel}")
    if problems:
        return fail(Reason.DIGEST_MISMATCH, "kit content does not match manifest", problems)
    digest = hashlib.sha256(json.dumps(env.payload, sort_keys=True).encode()).hexdigest()
    return KitVerification(True, kit_version=manifest.kit_version, publisher_id=manifest.publisher_id, builder=manifest.builder, kit_digest=digest)


def kit_content_digest(kit_dir: Path) -> str | None:
    """Digest of the signed manifest payload if every kit file matches it, else None. No trust decision: used where
    another component (the worker) already verified the publisher and only content equality must be proven."""
    path = kit_dir / MANIFEST
    try:
        env = SignedEnvelope.model_validate_json(path.read_text())
        manifest = KitManifest.model_validate(env.payload)
    except (OSError, ValueError):
        return None
    listed = {f.path: f.sha256 for f in manifest.files}
    present = {p.relative_to(kit_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in _kit_files(kit_dir)}
    if present != listed:
        return None
    return hashlib.sha256(json.dumps(env.payload, sort_keys=True).encode()).hexdigest()
