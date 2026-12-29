from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def services() -> dict[str, str]:
    """Maps each azure.yaml service to the block of its definition."""
    text = (REPO / "azure.yaml").read_text().split("\nhooks:")[0]
    return dict(re.findall(r"^  (\w+):\n((?:    .*\n?)+)", text, re.MULTILINE))


def test_last_dockerfile_stage_selects_the_target_from_a_build_argument():
    # azd remote builds in ACR ignore `docker.target` and build the last stage.
    dockerfile = (REPO / "Dockerfile").read_text()
    froms = re.findall(r"^FROM (\S+)", dockerfile, re.MULTILINE)
    assert froms[-1] == "${FACTORY_TARGET}"
    global_args = dockerfile.split("\nFROM ")[0]
    assert re.search(r"^ARG FACTORY_TARGET=app$", global_args, re.MULTILINE)


def test_each_service_passes_its_target_as_build_argument():
    found = services()
    assert set(found) == {"app", "oracle"}
    for block in found.values():
        target = re.search(r"^      target: (\w+)$", block, re.MULTILINE)
        build_args = re.search(r"^      buildArgs: \[([^\]]*)\]", block, re.MULTILINE)
        assert target and build_args
        assert [a.strip() for a in build_args.group(1).split(",")] == [f"FACTORY_TARGET={target.group(1)}"]
