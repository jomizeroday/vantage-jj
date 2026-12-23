"""deploy/compose.dockge.yml: compose.standalone.yml with the images built from a fork.

Everything but the image source must stay the same, so a change to the standalone file
(hardening, settings, volumes, network) can't be forgotten here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"


def _load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((DEPLOY / name).read_text(encoding="utf-8"))
    return data


def test_only_the_image_source_differs_from_the_standalone_file() -> None:
    dockge, standalone = _load("compose.dockge.yml"), _load("compose.standalone.yml")
    for data in (dockge, standalone):
        for service in data["services"].values():
            if service["image"].startswith(("vantage-", "ghcr.io/levi-xy/vantage-")):
                for key in ("image", "pull_policy", "build"):
                    service.pop(key, None)
    # Names the official release; a fork's build is not one.
    del standalone["services"]["backend"]["environment"]["VANTAGE_RELEASE"]
    assert dockge == standalone


def test_images_are_built_from_the_fork() -> None:
    services = _load("compose.dockge.yml")["services"]
    for name, part in (("backend", "backend"), ("frontend", "frontend")):
        build = services[name]["build"]
        assert build["context"].startswith("${VANTAGE_REPO")
        assert build["context"].endswith(f"#main:{part}")
        assert build["additional_contexts"] == {"license": "${VANTAGE_REPO}#main"}
    assert services["init"]["image"] == services["backend"]["image"]
