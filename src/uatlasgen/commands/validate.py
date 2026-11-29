"""Validate uAtlasGen manifests against bundled JSON Schemas."""

import argparse
import json
import sys
from pathlib import Path

from uatlasgen.api import load_manifest


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register validate command arguments."""
    parser.add_argument("manifests", nargs="+", type=Path, help="Manifest file(s) to validate")
    parser.add_argument(
        "-k", "--kind", choices=("atlas", "component"), help="Expected manifest kind; detected from format when omitted"
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit a machine-readable JSON report instead of text output"
    )


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Validate every supplied manifest and report all failures at once."""
    results = []
    failed = False
    for path in args.manifests:
        try:
            manifest = load_manifest(path, args.kind)
        except (OSError, ValueError) as exc:
            failed = True
            results.append({"path": str(path), "ok": False, "error": str(exc)})
            if not args.json:
                print("FAIL: %s: %s" % (path, exc), file=sys.stderr)
            continue
        results.append(
            {
                "path": str(path),
                "ok": True,
                "format": manifest.get("format"),
                "version": manifest.get("version"),
            }
        )
        if not args.json:
            print("OK: %s (%s version %s)" % (path, manifest.get("format"), manifest.get("version")))
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    if failed:
        raise SystemExit(1)
