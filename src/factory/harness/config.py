"""Resolve a reviewed configuration bundle without ambient IDE or home-directory discovery."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from factory.canonical import digest
from factory.config import PROJECT_ROOT, get_settings
from factory.governance import BY_RUNTIME_NAME, CharterViolation, charter_for
from factory.policy import active_policy, parse_policy

SCHEMA = "factory.harness/v1"
SDK_VERSION = "2.0.1"
RUNTIME_VERSION = "1.0.114"
MAX_FILE_BYTES = 128_000
MAX_BUNDLE_BYTES = 1_000_000
LEGACY_SETTINGS = ("AOAI_DEPLOYMENT", "BUDGET_MAX_PLANS", "BUDGET_MAX_LLM_CALLS", "BUDGET_MAX_TOKENS", "LLM_TIMEOUT_S", "LLM_MAX_RETRIES")
_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
Scope = Annotated[str, Field(pattern=r"^(?:bank-[a-z0-9-]{1,32}|federation)$")]


class HarnessConfigError(ValueError):
    """Invalid or unavailable configuration; never replace it with an implicit default."""


ReasoningEffort = Literal["low", "medium", "high", "xhigh"]


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Limits(ConfigModel):
    max_plans: int = Field(ge=0, strict=True)
    max_llm_calls: int = Field(ge=0, strict=True)
    max_tokens: int = Field(ge=0, strict=True)


class LimitOverride(ConfigModel):
    max_plans: int | None = Field(default=None, ge=0, strict=True)
    max_llm_calls: int | None = Field(default=None, ge=0, strict=True)
    max_tokens: int | None = Field(default=None, ge=0, strict=True)


class AgentOverride(ConfigModel):
    definition: str | None = None
    model: str | None = Field(default=None, min_length=1)
    tools: tuple[str, ...] | None = None
    skills: tuple[str, ...] | None = None
    limits: LimitOverride = Field(default_factory=LimitOverride)
    reasoning_effort: ReasoningEffort | None = None
    llm_timeout_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    llm_max_retries: int | None = Field(default=None, ge=0, le=5, strict=True)
    deadline_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    max_optional_drills: int | None = Field(default=None, ge=0, le=3, strict=True)


class Profile(ConfigModel):
    profile_id: str = Field(min_length=1, max_length=64)
    model: str | None = Field(default=None, min_length=1)
    limits: LimitOverride = Field(default_factory=LimitOverride)
    reasoning_effort: ReasoningEffort | None = None
    llm_timeout_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    llm_max_retries: int | None = Field(default=None, ge=0, le=5, strict=True)
    deadline_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    max_optional_drills: int | None = Field(default=None, ge=0, le=3, strict=True)
    agents: dict[str, AgentOverride] = Field(default_factory=dict)


class Manifest(ConfigModel):
    schema_version: Literal["factory.harness/v1"]
    sdk_version: Literal["2.0.1"]
    runtime_version: Literal["1.0.114"]
    default_profile: str
    agents: dict[str, str]
    scopes: dict[Scope, str]


class AgentHeader(ConfigModel):
    name: str
    description: str = Field(min_length=1)
    tools: tuple[str, ...]
    skills: tuple[str, ...]
    user_invocable: bool = Field(default=False, alias="user-invocable")
    disable_model_invocation: bool = Field(default=True, alias="disable-model-invocation")


class SkillHeader(ConfigModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1024)
    license: str | None = None
    compatibility: str | None = Field(default=None, max_length=500)
    metadata: dict[str, str] = Field(default_factory=dict)


def _relative(path: str) -> str:
    p = PurePosixPath(path)
    if not path or "\\" in path or p.is_absolute() or ".." in p.parts or str(p) != path:
        raise HarnessConfigError(f"invalid bundle-relative path: {path!r}")
    return path


class Asset(ConfigModel):
    path: str
    content: str

    @field_validator("path")
    @classmethod
    def relative_path(cls, value: str) -> str:
        return _relative(value)


class AgentDefinition(ConfigModel):
    name: str
    description: str
    prompt: str = Field(min_length=1)
    tools: tuple[str, ...]
    skills: tuple[str, ...]
    model: str = Field(min_length=1)
    limits: Limits
    reasoning_effort: ReasoningEffort = "medium"  # sent only to reasoning models (governance.MODEL_LIFECYCLE)
    llm_timeout_s: float = Field(gt=0, allow_inf_nan=False)
    llm_max_retries: int = Field(ge=0, le=5, strict=True)
    deadline_s: float = Field(gt=0, allow_inf_nan=False)
    max_optional_drills: int = Field(ge=0, le=3, strict=True)


class HarnessBundle(ConfigModel):
    schema_version: Literal["factory.harness/v1"] = SCHEMA
    sdk_version: Literal["2.0.1"] = SDK_VERSION
    runtime_version: Literal["1.0.114"] = RUNTIME_VERSION
    scope: Scope
    profile_id: str
    model_override: str | None = None
    limits: Limits
    agents: tuple[AgentDefinition, ...]
    assets: tuple[Asset, ...]
    policy_document: str | None = None
    tool_contract_sha256: str

    @property
    def sha256(self) -> str:
        return digest(self.model_dump(mode="json"))

    @property
    def prompt_version(self) -> str:
        # Legacy display field is VARCHAR(32). Full provenance is always carried separately.
        return self.sha256[:32]

    def agent(self, name: str) -> AgentDefinition:
        for agent in self.agents:
            if agent.name == name:
                return agent
        raise HarnessConfigError(f"agent not in bundle: {name}")

    def ref(self) -> dict[str, str]:
        return {"schema_version": SCHEMA, "sha256": self.sha256, "profile_id": self.profile_id, "scope": self.scope, "sdk_version": self.sdk_version, "runtime_version": self.runtime_version}

    def policy(self):
        return parse_policy(self.policy_document.encode(), "<run snapshot>") if self.policy_document is not None else None

    def materialize_skills(self, target: Path, agent: AgentDefinition) -> Path:
        root = target / "skills"
        root.mkdir(parents=True, exist_ok=True)
        prefixes = tuple(f"skills/{name}/" for name in agent.skills)
        for asset in self.assets:
            if asset.path.startswith(prefixes):
                path = target / asset.path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(asset.content, encoding="utf-8")
        return root

    def resources(self, agent: AgentDefinition) -> list[dict[str, str]]:
        prefixes = tuple(f"skills/{name}/" for name in agent.skills)
        return [{"path": a.path, "content": a.content} for a in self.assets if a.path.startswith(prefixes) and not a.path.endswith("/SKILL.md")]


class _UniqueLoader(yaml.SafeLoader):
    pass


def _unique_mapping(loader: _UniqueLoader, node: yaml.MappingNode) -> dict[str, Any]:
    pairs = loader.construct_pairs(node)
    return _unique_pairs(pairs)


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise HarnessConfigError("configuration contains a duplicate or non-string key")
        result[key] = value
    return result


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _merge(base: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in changes.items():
        if value is None:
            raise HarnessConfigError(f"null override is not allowed: {key}")
        result[key] = _merge(result[key], value) if isinstance(result.get(key), dict) and isinstance(value, dict) else value
    return result


def configuration_root() -> Path:
    configured = get_settings().factory_harness_dir
    if configured is not None:
        return configured.resolve()
    source = PROJECT_ROOT / ".github"
    return source if (source / "harness/harness.json").is_file() else Path(str(files("factory") / "_harness_bundle"))


class _Reader:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.assets: dict[str, Asset] = {}

    def read(self, path: str) -> str:
        _relative(path)
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise HarnessConfigError(f"bundle path escapes root: {path}")
        if not resolved.is_file() or resolved.stat().st_size > MAX_FILE_BYTES:
            raise HarnessConfigError(f"missing or oversized configuration: {path}")
        try:
            content = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise HarnessConfigError(f"cannot read configuration: {path}") from exc
        self.assets[path] = Asset(path=path, content=content)
        if sum(len(a.content.encode()) for a in self.assets.values()) > MAX_BUNDLE_BYTES:
            raise HarnessConfigError("configuration bundle exceeds size limit")
        return content

    def json(self, path: str) -> Any:
        return json.loads(self.read(path), object_pairs_hook=_unique_pairs)

    def markdown(self, path: str) -> tuple[dict[str, Any], str]:
        text = self.read(path)
        header_text, separator, body = text[4:].partition("\n---\n") if text.startswith("---\n") else ("", "", "")
        if not separator or not body.strip():
            raise HarnessConfigError(f"frontmatter and body are required: {path}")
        loader = _UniqueLoader(header_text)
        try:
            header = loader.get_single_data()
        finally:
            loader.dispose()
        if not isinstance(header, dict):
            raise HarnessConfigError(f"frontmatter must be an object: {path}")
        return header, body.strip()


def load_bundle(scope: str | None = None, *, root: Path | None = None, model: str | None = None) -> HarnessBundle:
    from factory.harness.tools import tool_contract_digest

    scope = scope or get_settings().bank_id
    model = model or get_settings().factory_default_model
    legacy = [key for key in LEGACY_SETTINGS if os.environ.get(key)]
    if legacy:
        raise HarnessConfigError(f"move legacy agent settings to .github/harness/profiles: {', '.join(legacy)}")
    reader = _Reader(root or configuration_root())
    try:
        manifest = Manifest.model_validate(reader.json("harness/harness.json"))
        if set(manifest.agents) != set(BY_RUNTIME_NAME):
            raise HarnessConfigError("manifest must declare exactly the charter's five roles")
        if scope not in manifest.scopes:
            raise HarnessConfigError(f"scope has no harness profile: {scope}")
        default = Profile.model_validate(reader.json(manifest.default_profile))
        selected = Profile.model_validate(reader.json(manifest.scopes[scope]))
        for profile in (default, selected):
            if set(profile.agents) - set(manifest.agents):
                raise HarnessConfigError("profile contains an unregistered agent")
        effective = _merge(default.model_dump(exclude_unset=True), selected.model_dump(exclude_unset=True))
        limits = Limits.model_validate(effective["limits"])
        agents: list[AgentDefinition] = []
        for name, path in manifest.agents.items():
            changes = effective.get("agents", {}).get(name, {})
            header_data, prompt = reader.markdown(changes.get("definition", path))
            header = AgentHeader.model_validate(header_data)
            if header.name != name:
                raise HarnessConfigError(f"agent identity mismatch: {name}")
            values = {k: v for k, v in effective.items() if k not in {"agents", "profile_id"}}
            values = _merge(values, {k: v for k, v in changes.items() if k != "definition"})
            agent = AgentDefinition.model_validate(
                {"name": name, "description": header.description, "prompt": prompt, "tools": header.tools, "skills": header.skills, **values, **({"model": model} if model else {})}
            )
            if len(set(agent.tools)) != len(agent.tools) or len(set(agent.skills)) != len(agent.skills):
                raise HarnessConfigError(f"duplicate tool or skill: {name}")
            charter_for(name, set(agent.tools))
            for skill_name in agent.skills:
                if not _NAME.fullmatch(skill_name):
                    raise HarnessConfigError(f"invalid skill name: {skill_name}")
                skill_path = f"skills/{skill_name}/SKILL.md"
                skill_data, _ = reader.markdown(skill_path)
                skill = SkillHeader.model_validate(skill_data)
                if skill.name != skill_name:
                    raise HarnessConfigError(f"skill name does not match directory: {skill_name}")
                directory = reader.root / "skills" / skill_name
                for resource in sorted(directory.rglob("*")):
                    if resource.is_file() and resource.name != "SKILL.md":
                        relative = resource.relative_to(directory)
                        if relative.parts[0] not in {"references", "assets"} or resource.suffix not in {".md", ".txt", ".json"}:
                            raise HarnessConfigError(f"only read-only skill resources are allowed: {skill_name}/{relative}")
                        reader.read(resource.relative_to(reader.root).as_posix())
            agents.append(agent)
        policy = active_policy()
        return HarnessBundle(
            scope=scope,
            profile_id=selected.profile_id,
            model_override=model,
            limits=limits,
            agents=tuple(agents),
            assets=tuple(reader.assets[p] for p in sorted(reader.assets)),
            policy_document=policy.document if policy is not None else None,
            tool_contract_sha256=tool_contract_digest(),
        )
    except (ValidationError, json.JSONDecodeError, yaml.YAMLError, KeyError, OSError, CharterViolation) as exc:
        raise HarnessConfigError(f"invalid harness configuration for {scope}: {type(exc).__name__}") from exc


def restore_bundle(data: dict[str, Any], expected_sha256: str, scope: str) -> HarnessBundle:
    from factory.harness.tools import tool_contract_digest

    try:
        bundle = HarnessBundle.model_validate(data)
    except ValidationError as exc:
        raise HarnessConfigError("invalid run harness snapshot") from exc
    if bundle.sha256 != expected_sha256 or bundle.scope != scope or bundle.tool_contract_sha256 != tool_contract_digest():
        raise HarnessConfigError("run harness snapshot, scope or tool contract mismatch")
    if {a.name for a in bundle.agents} != set(BY_RUNTIME_NAME):
        raise HarnessConfigError("snapshot role catalogue mismatch")
    try:
        for agent in bundle.agents:
            charter_for(agent.name, set(agent.tools))
    except CharterViolation as exc:
        raise HarnessConfigError("snapshot capabilities exceed the charter") from exc
    return bundle
