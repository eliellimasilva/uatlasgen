"""Annotated texture-atlas preview command."""

import argparse
from pathlib import Path

from uatlasgen.api import create_preview
from uatlasgen.commands import reporting
from uatlasgen.core.preview import render_preview

__all__ = ["add_arguments", "render_preview", "run"]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register preview command arguments."""
    parser.add_argument("atlas", type=Path, help="Input atlas image")
    parser.add_argument("-m", "--manifest", type=Path, help="Atlas manifest path")
    parser.add_argument("-o", "--output", type=Path, help="Output preview PNG path")
    parser.add_argument("--no-labels", action="store_true", help="Hide element labels")
    reporting.add_argument(parser)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Render an annotated preview image."""
    manifest = args.manifest or args.atlas.with_suffix(".json")
    output = args.output or args.atlas.with_name(args.atlas.stem + ".preview.png")
    try:
        result = create_preview(args.atlas, manifest_path=manifest, output_path=output, labels=not args.no_labels)
    except (OSError, ValueError, RuntimeError) as exc:
        reporting.fail(args, parser, "preview", "could not render atlas preview: %s" % exc)
    if reporting.wants_json(args):
        reporting.emit({"command": "preview", "ok": True, "preview": str(result.output_path)})
        return
    print("Preview: %s" % result.output_path)
