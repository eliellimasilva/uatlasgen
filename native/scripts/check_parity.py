#!/usr/bin/env python3
"""Compare the native CLI against the Python CLI.

Each scenario runs both implementations on the same inputs and checks that:

* the manifests are byte-identical,
* the generated images are pixel-identical,
* the ``--json`` reports match after normalizing output paths,
* failure cases agree on the exit status.

Usage::

    python scripts/check_parity.py --binary target/release/uatlasgen

Run from ``native/``. The Python package is imported from ``../src`` and needs
Pillow and jsonschema installed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON_SRC = ROOT / "src"
PACKAGE = "uatlasgen"


class ParityError(RuntimeError):
    """Raised when the two implementations disagree."""


def python_environment() -> dict[str, str]:
    environment = os.environ.copy()
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = f"{PYTHON_SRC}{os.pathsep}{existing}" if existing else str(PYTHON_SRC)
    return environment


def run(command: list[str], cwd: Path, environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True, check=False)


def compare_pixels(first: Path, second: Path) -> None:
    from PIL import Image, ImageChops

    with Image.open(first) as left, Image.open(second) as right:
        if left.size != right.size:
            raise ParityError(f"image sizes differ: {first.name} {left.size} != {right.name} {right.size}")
        difference = ImageChops.difference(left.convert("RGBA"), right.convert("RGBA"))
        if difference.getbbox() is not None:
            raise ParityError(f"pixels differ in {first.name}")


def normalize_report(text: str, directory: Path) -> dict:
    return json.loads(text.replace(str(directory), "<out>"))


def check_scenario(
    name: str,
    arguments: list[str],
    image: str,
    manifest: str,
    python_environment: dict[str, str],
    binary: Path,
) -> None:
    with tempfile.TemporaryDirectory() as workspace:
        root = Path(workspace)
        outputs = {}
        for label, command in (("python", [sys.executable, "-m", PACKAGE]), ("rust", [str(binary)])):
            directory = root / label
            directory.mkdir()
            result = run(command + arguments, directory, python_environment)
            if result.returncode != 0:
                raise ParityError(f"{name}: {label} exited with {result.returncode}\n{result.stderr}{result.stdout}")
            outputs[label] = (directory, result.stdout)

        python_dir, python_stdout = outputs["python"]
        rust_dir, rust_stdout = outputs["rust"]

        python_manifest = (python_dir / manifest).read_bytes()
        rust_manifest = (rust_dir / manifest).read_bytes()
        if python_manifest != rust_manifest:
            raise ParityError(
                f"{name}: manifests differ\n--- python\n{python_manifest.decode()}\n--- rust\n{rust_manifest.decode()}"
            )

        if normalize_report(python_stdout, python_dir) != normalize_report(rust_stdout, rust_dir):
            raise ParityError(f"{name}: JSON reports differ\n--- python\n{python_stdout}\n--- rust\n{rust_stdout}")

        compare_pixels(python_dir / image, rust_dir / image)


def check_failure(
    name: str,
    arguments: list[str],
    python_environment: dict[str, str],
    binary: Path,
    *,
    as_json: bool,
) -> None:
    with tempfile.TemporaryDirectory() as workspace:
        root = Path(workspace)
        expected = 1 if as_json else 2
        for label, command in (("python", [sys.executable, "-m", PACKAGE]), ("rust", [str(binary)])):
            directory = root / label
            directory.mkdir()
            result = run(command + arguments, directory, python_environment)
            if result.returncode != expected:
                raise ParityError(
                    f"{name}: {label} exited with {result.returncode}, expected {expected}\n{result.stderr}{result.stdout}"
                )
            if as_json:
                payload = json.loads(result.stdout)
                if payload.get("ok") is not False or not payload.get("error"):
                    raise ParityError(f"{name}: {label} JSON failure report is malformed: {result.stdout}")


def python_can_decode_jxl(environment: dict[str, str]) -> bool:
    sample = ROOT / "samples" / "texture.ninja" / "foliage_10.jxl"
    if not sample.is_file():
        return False
    probe = run(
        [
            sys.executable,
            "-c",
            "import sys; from uatlasgen.imaging.io import open_image; open_image(sys.argv[1]).load()",
            str(sample),
        ],
        ROOT,
        environment,
    )
    return probe.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default="target/release/uatlasgen", help="path to the native binary")
    parser.add_argument("--skip-jxl", action="store_true", help="skip the JPEG XL scenario")
    options = parser.parse_args()

    binary = Path(options.binary)
    if not binary.is_absolute():
        binary = Path.cwd() / binary
    if not binary.is_file():
        parser.error(f"native binary not found: {binary}")

    environment = python_environment()
    assets = str(ROOT / "tests" / "assets")

    collage = ["collage", "--json"]
    create = ["create", "--json"]

    scenarios = [
        (
            "collage-default",
            collage + ["-d", assets, "-o", "atlas.png"],
            "atlas.png",
            "atlas.json",
        ),
        (
            "collage-pack",
            collage + ["-d", assets, "-o", "atlas.png", "-p", "2", "-e", "1", "-t", "--pot", "-a", "-f", "1"],
            "atlas.png",
            "atlas.json",
        ),
        (
            "collage-fixed-size",
            collage
            + ["-d", assets, "-o", "atlas.png", "-s", "512x512", "-p", "1", "--flip", "both", "--rotate", "90"],
            "atlas.png",
            "atlas.json",
        ),
        (
            "collage-jobs",
            collage + ["-d", assets, "-o", "atlas.png", "-j", "4", "-p", "1"],
            "atlas.png",
            "atlas.json",
        ),
        (
            "create-default",
            create + [str(ROOT / "tests" / "assets" / "components_basic.png"), "map.png"],
            "map.png",
            "map.json",
        ),
        (
            "create-edge-trim",
            create
            + [str(ROOT / "tests" / "assets" / "components_basic.png"), "map.png", "--mode", "edge-trim", "--edge-trim", "2"],
            "map.png",
            "map.json",
        ),
        (
            "create-background",
            create
            + [
                str(ROOT / "tests" / "assets" / "components_basic.png"),
                "map.png",
                "--background",
                "202020",
                "--connectivity",
                "4",
                "--threshold",
                "8",
            ],
            "map.png",
            "map.json",
        ),
    ]

    if not options.skip_jxl and python_can_decode_jxl(environment):
        sample = ROOT / "samples" / "texture.ninja" / "foliage_10.jxl"
        scenarios.append(
            (
                "create-jxl",
                create + [str(sample), "map.png", "--mode", "edge-trim"],
                "map.png",
                "map.json",
            )
        )
    else:
        print("skipping JPEG XL parity scenario (no Python decoder available)")

    # In-memory scenarios build from the same fixtures, so they should agree too.
    failures = [
        ("missing-input-text", ["create", "missing.png", "map.png"], False),
        ("missing-input-json", create + ["missing.png", "map.png"], True),
        (
            "bad-background-json",
            create
            + [str(ROOT / "tests" / "assets" / "components_basic.png"), "map.png", "--background", "zzzzzz"],
            True,
        ),
    ]

    try:
        for name, arguments, image, manifest in scenarios:
            check_scenario(name, arguments, image, manifest, environment, binary)
            print(f"ok  {name}")
        for name, arguments, as_json in failures:
            check_failure(name, arguments, environment, binary, as_json=as_json)
            print(f"ok  {name}")
    except ParityError as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1

    print(f"\n{len(scenarios) + len(failures)} parity checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
