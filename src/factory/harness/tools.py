"""Typed tool bindings shared by all SDK entry points; configuration cannot supply executable code."""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Callable
from importlib.resources import files
from typing import Any, get_type_hints

from copilot import Tool, ToolInvocation, define_tool
from pydantic import BaseModel, ConfigDict, create_model

from factory.canonical import digest
from factory.governance import CHARTER


def tool(*, name: str, description: str) -> Callable[[Callable[..., Any]], Tool]:
    """Adapt typed keyword arguments to the SDK's single Pydantic parameter object."""

    def decorate(function: Callable[..., Any]) -> Tool:
        hints = get_type_hints(function, include_extras=True)
        fields = {}
        for key, parameter in inspect.signature(function).parameters.items():
            if key not in hints or parameter.kind not in (parameter.POSITIONAL_OR_KEYWORD, parameter.KEYWORD_ONLY):
                raise TypeError(f"{name}: every tool parameter needs a concrete annotation")
            fields[key] = (hints[key], ... if parameter.default is inspect.Parameter.empty else parameter.default)
        parameters = create_model(f"{name}Parameters", __config__=ConfigDict(extra="forbid"), **fields)

        def invoke(values: BaseModel, invocation: ToolInvocation) -> Any:
            return function(**{key: getattr(values, key) for key in fields})

        return define_tool(name, description=description, params_type=parameters, handler=invoke, defer="never")

    return decorate


def tool_contract_digest() -> str:
    sources = (
        "agents/schemas.py",
        "agents/a1_understanding.py",
        "agents/a2_testing.py",
        "agents/a3_drill.py",
        "agents/a4_explain.py",
        "agents/a5_evidence.py",
        "harness/tools.py",
        "harness/config.py",
        "harness/models.py",
        "harness/runtime.py",
        "policy.py",
        "governance.py",
        "hosted/contract.py",
        "orchestrator.py",
    )
    root = files("factory")
    return digest(
        {
            "charter": {c.runtime_name: sorted(c.tools) for c in CHARTER},
            "implementation": {path: hashlib.sha256(root.joinpath(path).read_bytes()).hexdigest() for path in sources},
        }
    )
