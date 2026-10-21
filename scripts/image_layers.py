# ruff: noqa: INP001, T201 — a script folder; the report goes to stdout
"""The image's layers, and the proof that a build reused the dependency layer (ADR 0066 decision 7).

    python3 scripts/image_layers.py report <ref>
    python3 scripts/image_layers.py check <new ref> <base ref>

`report` prints each linux/amd64 layer of `ghcr.io/yoselabs/a2kay:<ref>`: its compressed size and
the Dockerfile step that made it. `check` reports both images, then compares their dependency
layers (the step that runs `uv pip sync`). When neither uv.lock nor the Dockerfile changed between
the base image's commit (its `org.opencontainers.image.revision` label) and the checkout's HEAD,
the two must be the same blob: a different digest means the build missed its cache and rebuilt
every dependency, and `check` exits 1. Any other case (inputs changed, no base image, a base commit
the checkout does not hold) is reported and passes.

Standard library only: the workflow runs it with the runner's python3. It reads the registry with
the token in `GH_TOKEN`.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, cast

REGISTRY = "ghcr.io"
REPOSITORY = "yoselabs/a2kay"
DEPENDENCY_STEP = "uv pip sync"
DEPENDENCY_INPUTS = ("uv.lock", "Dockerfile")
MEDIA_TYPES = [
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
]
ACCEPT = ", ".join(MEDIA_TYPES)


@dataclass(frozen=True)
class Layer:
    digest: str
    size: int
    step: str


@dataclass(frozen=True)
class Image:
    ref: str
    revision: str
    layers: list[Layer]

    def dependency_layer(self) -> Layer | None:
        return next((layer for layer in self.layers if DEPENDENCY_STEP in layer.step), None)


class Registry:
    def __init__(self, token: str) -> None:
        credentials = base64.b64encode(f"x:{token}".encode()).decode()
        scope = f"https://{REGISTRY}/token?scope=repository:{REPOSITORY}:pull"
        request = urllib.request.Request(scope, headers={"Authorization": f"Basic {credentials}"})
        with urllib.request.urlopen(request) as response:  # noqa: S310
            self._bearer = cast("str", json.load(response)["token"])

    def _get(self, path: str) -> dict[str, Any]:
        request = urllib.request.Request(
            f"https://{REGISTRY}/v2/{REPOSITORY}/{path}",
            headers={"Authorization": f"Bearer {self._bearer}", "Accept": ACCEPT},
        )
        with urllib.request.urlopen(request) as response:  # noqa: S310
            return cast("dict[str, Any]", json.load(response))

    def image(self, ref: str) -> Image | None:
        """The linux/amd64 image `ref` names, or None when the registry has no such tag."""
        try:
            manifest = self._get(f"manifests/{ref}")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
        if "manifests" in manifest:  # an index: the image and its attestation
            amd64 = next(entry for entry in manifest["manifests"] if entry.get("platform", {}).get("architecture") == "amd64")
            manifest = self._get(f"manifests/{amd64['digest']}")
        config = self._get(f"blobs/{manifest['config']['digest']}")
        # Each history entry that is not empty_layer made the next layer, in order.
        steps = [entry.get("created_by", "") for entry in config.get("history", []) if not entry.get("empty_layer")]
        layers = [Layer(layer["digest"], layer["size"], step) for layer, step in zip(manifest["layers"], steps, strict=True)]
        labels = config.get("config", {}).get("Labels") or {}
        return Image(ref, labels.get("org.opencontainers.image.revision", ""), layers)


def report(image: Image) -> None:
    total = sum(layer.size for layer in image.layers)
    print(f"{REGISTRY}/{REPOSITORY}:{image.ref}  ({image.revision[:7] or 'no revision'}, {total / 1e6:.0f} MB compressed)")
    for layer in image.layers:
        step = " ".join(layer.step.replace("|", " ").split())
        print(f"  {layer.size / 1e6:8.1f} MB  {layer.digest[7:19]}  {step[:110]}")


def inputs_changed(since: str) -> bool | None:
    """Whether the dependency inputs differ between `since` and HEAD; None when `since` is unknown."""
    known = subprocess.run(["git", "cat-file", "-e", f"{since}^{{commit}}"], check=False, capture_output=True)
    if known.returncode != 0:
        return None
    diff = subprocess.run(["git", "diff", "--quiet", since, "HEAD", "--", *DEPENDENCY_INPUTS], check=False)
    return diff.returncode != 0


def check(registry: Registry, new_ref: str, base_ref: str) -> int:
    new = registry.image(new_ref)
    if new is None:
        print(f"::error::{new_ref} is not in the registry")
        return 1
    report(new)
    base = registry.image(base_ref)
    if base is None:
        print(f"::notice::no {base_ref} image to compare with: nothing to check")
        return 0
    report(base)
    new_layer, base_layer = new.dependency_layer(), base.dependency_layer()
    if new_layer is not None and base_layer is not None and new_layer.digest == base_layer.digest:
        print(f"the dependency layer is {base_ref}'s ({new_layer.digest[7:19]}): reused, not rebuilt")
        return 0
    changed = inputs_changed(base.revision) if base.revision else None
    if changed is None:
        print(
            f"::warning::{base_ref}'s commit ({base.revision or 'unlabelled'}) is not in this checkout: "
            "cannot tell whether the dependency layer had to be rebuilt"
        )
        return 0
    if changed:
        print(
            f"::notice::{' or '.join(DEPENDENCY_INPUTS)} changed since {base.revision[:7]}: the dependency layer was rebuilt, as expected"
        )
        return 0
    print(
        f"::error::the dependency layer was rebuilt although {' and '.join(DEPENDENCY_INPUTS)} did not change "
        f"since {base_ref} ({base.revision[:7]}): the build missed its cache (docs/shared-server.md, 'Build speed')"
    )
    return 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="image_layers.py",
        description="The image's layers, and whether a build reused the dependency layer. Reads the registry with GH_TOKEN.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    report_command = commands.add_parser("report", help="print each layer's size and the step that made it")
    report_command.add_argument("ref", help="the image tag, e.g. sha-1234567 or main")
    check_command = commands.add_parser("check", help="report both images; exit 1 when the dependency layer was rebuilt needlessly")
    check_command.add_argument("new", help="the tag just built")
    check_command.add_argument("base", help="the tag whose dependency layer it must reuse, e.g. main")
    args = parser.parse_args(argv)
    registry = Registry(os.environ["GH_TOKEN"])
    if args.command == "check":
        return check(registry, args.new, args.base)
    image = registry.image(args.ref)
    if image is None:
        print(f"::error::{args.ref} is not in the registry")
        return 1
    report(image)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
