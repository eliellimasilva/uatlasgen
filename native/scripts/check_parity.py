#!/usr/bin/env python3
"""Compare the native CLI against the Python CLI.

Each scenario runs one or more commands through both implementations and checks
that:

* the manifests are byte-identical,
* the generated images are pixel-identical,
* the final ``--json`` report matches after normalizing output paths,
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
ASSETS = ROOT / "tests" / "assets"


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


def run_steps(
    name: str,
    label: str,
    command: list[str],
    steps: list[tuple[list[str], int]],
    directory: Path,
    environment: dict[str, str],
) -> str:
    stdout = ""
    for arguments, expected in steps:
        result = run(command + arguments, directory, environment)
        if result.returncode != expected:
            raise ParityError(
                f"{name}: {label} exited with {result.returncode}, expected {expected}\n"
                f"{result.stderr}{result.stdout}"
            )
        stdout = result.stdout
    return stdout


def check_scenario(
    name: str,
    steps: list[tuple[list[str], int]],
    artifacts: list[str],
    environment: dict[str, str],
    binary: Path,
) -> None:
    with tempfile.TemporaryDirectory() as workspace:
        root = Path(workspace)
        outputs = {}
        for label, command in (("python", [sys.executable, "-m", PACKAGE]), ("rust", [str(binary)])):
            directory = root / label
            directory.mkdir()
            outputs[label] = (directory, run_steps(name, label, command, steps, directory, environment))

        python_dir, python_stdout = outputs["python"]
        rust_dir, rust_stdout = outputs["rust"]

        for artifact in artifacts:
            python_file = python_dir / artifact
            rust_file = rust_dir / artifact
            if artifact.endswith(".json"):
                if python_file.read_bytes() != rust_file.read_bytes():
                    raise ParityError(
                        f"{name}: {artifact} differs\n"
                        f"--- python\n{python_file.read_text()}\n--- rust\n{rust_file.read_text()}"
                    )
            else:
                compare_pixels(python_file, rust_file)

        if normalize_report(python_stdout, python_dir) != normalize_report(rust_stdout, rust_dir):
            raise ParityError(f"{name}: JSON reports differ\n--- python\n{python_stdout}\n--- rust\n{rust_stdout}")


def check_failure(
    name: str,
    arguments: list[str],
    environment: dict[str, str],
    binary: Path,
    *,
    expected: int,
) -> None:
    with tempfile.TemporaryDirectory() as workspace:
        root = Path(workspace)
        for label, command in (("python", [sys.executable, "-m", PACKAGE]), ("rust", [str(binary)])):
            directory = root / label
            directory.mkdir()
            result = run(command + arguments, directory, environment)
            if result.returncode != expected:
                raise ParityError(
                    f"{name}: {label} exited with {result.returncode}, expected {expected}\n"
                    f"{result.stderr}{result.stdout}"
                )
            if "--json" in arguments and json.loads(result.stdout).get("ok") is not False:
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
    collage = ["collage", "--json", "-d", str(ASSETS), "-o", "atlas.png"]
    create = ["create", "--json"]
    component_atlas = ["atlas-from-components"]
    validate = ["validate", "--json"]

    scenarios: list[tuple[str, list[tuple[list[str], int]], list[str]]] = [
        (
            "collage-default",
            [(collage, 0)],
            ["atlas.png", "atlas.json"],
        ),
        (
            "collage-pack",
            [(collage + ["-p", "2", "-e", "1", "-t", "--pot", "-a", "-f", "1"], 0)],
            ["atlas.png", "atlas.json"],
        ),
        (
            "collage-fixed-size",
            [(collage + ["-s", "512x512", "-p", "1", "--flip", "both", "--rotate", "90"], 0)],
            ["atlas.png", "atlas.json"],
        ),
        (
            "collage-jobs",
            [(collage + ["-j", "4", "-p", "1"], 0)],
            ["atlas.png", "atlas.json"],
        ),
        (
            "create-default",
            [(create + [str(ASSETS / "components_basic.png"), "map.png"], 0)],
            ["map.png", "map.json"],
        ),
        (
            "create-edge-trim",
            [(create + [str(ASSETS / "components_basic.png"), "map.png", "--mode", "edge-trim", "--edge-trim", "2"], 0)],
            ["map.png", "map.json"],
        ),
        (
            "create-background",
            [
                (
                    create
                    + [
                        str(ASSETS / "components_basic.png"),
                        "map.png",
                        "--background",
                        "202020",
                        "--connectivity",
                        "4",
                        "--threshold",
                        "8",
                    ],
                    0,
                )
            ],
            ["map.png", "map.json"],
        ),
        (
            "atlas-from-components-default",
            [
                (create + [str(ASSETS / "components_basic.png"), "map.png"], 0),
                (component_atlas + ["map.png", "-o", "atlas.png", "--json"], 0),
            ],
            ["atlas.png", "atlas.json"],
        ),
        (
            "atlas-from-components-packed",
            [
                (create + [str(ASSETS / "components_basic.png"), "map.png", "--mode", "edge-trim"], 0),
                (
                    component_atlas
                    + [
                        "map.png",
                        "-o",
                        "atlas.png",
                        "-p",
                        "2",
                        "-e",
                        "1",
                        "-t",
                        "--pot",
                        "-a",
                        "-f",
                        "1",
                        "--rotate",
                        "90",
                        "--flip",
                        "both",
                        "-s",
                        "512x512",
                        "--json",
                    ],
                    0,
                ),
            ],
            ["atlas.png", "atlas.json"],
        ),
        (
            "validate-manifests",
            [
                (collage, 0),
                (create + [str(ASSETS / "components_basic.png"), "map.png"], 0),
                (validate + ["atlas.json", "map.json"], 0),
            ],
            [],
        ),
        (
            "validate-kind-mismatch",
            [
                (collage, 0),
                (validate + ["atlas.json", "-k", "component"], 1),
            ],
            [],
        ),
    ]

    if not options.skip_jxl and python_can_decode_jxl(environment):
        scenarios.append(
            (
                "create-jxl",
                [(create + [str(ROOT / "samples" / "texture.ninja" / "foliage_10.jxl"), "map.png", "--mode", "edge-trim"], 0)],
                ["map.png", "map.json"],
            )
        )
    else:
        print("skipping JPEG XL parity scenario (no Python decoder available)")

    failures = [
        ("missing-input-text", ["create", "missing.png", "map.png"], 2),
        ("missing-input-json", create + ["missing.png", "map.png"], 1),
        (
            "bad-background-json",
            create + [str(ASSETS / "components_basic.png"), "map.png", "--background", "zzzzzz"],
            1,
        ),
        ("validate-missing-json", validate + ["missing.json"], 1),
        ("atlas-from-components-missing-map", component_atlas + ["missing.png", "-o", "atlas.png", "--json"], 1),
    ]

    try:
        for name, steps, artifacts in scenarios:
            check_scenario(name, steps, artifacts, environment, binary)
            print(f"ok  {name}")
        for name, arguments, expected in failures:
            check_failure(name, arguments, environment, binary, expected=expected)
            print(f"ok  {name}")
    except ParityError as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1

    print(f"\n{len(scenarios) + len(failures)} parity checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
