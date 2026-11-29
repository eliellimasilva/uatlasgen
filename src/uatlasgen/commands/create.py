"""Implementation of the create command."""

import argparse
from pathlib import Path

from PIL import UnidentifiedImageError

from uatlasgen.api import COMPONENT_MODES, create_component_map
from uatlasgen.commands import reporting


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register create command arguments."""
    parser.add_argument("input", type=Path, help="Source image (PNG recommended)")
    parser.add_argument("output", type=Path, help="Output color-map image")
    parser.add_argument(
        "-m", "--manifest", type=Path, help="Output JSON manifest (default: output filename with .json extension)"
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=0,
        metavar="0-255",
        help="Alpha values <= this value are transparent (default: 0)",
    )
    parser.add_argument(
        "--connectivity", type=int, choices=(4, 8), default=8, help="Pixel connectivity: 4 or 8 (default: 8)"
    )
    parser.add_argument(
        "--mode",
        choices=COMPONENT_MODES,
        default="connected",
        help="Element identification mode: connected components or edge-trim (default: connected)",
    )
    parser.add_argument(
        "--edge-trim",
        type=int,
        default=1,
        metavar="PIXELS",
        help="Border pixels removed from each element in edge-trim mode (default: 1)",
    )
    parser.add_argument("--background", metavar="RRGGBB", help="Optional RGB hex background color, for example 202020")
    parser.add_argument(
        "--no-fast", action="store_true", help="Disable the optional NumPy/SciPy component-labeling acceleration"
    )
    reporting.add_argument(parser)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Execute connected-component detection and write both outputs."""
    try:
        result = create_component_map(
            args.input,
            threshold=args.threshold,
            connectivity=args.connectivity,
            background=args.background,
            use_fast=False if args.no_fast else None,
            mode=args.mode,
            edge_trim=args.edge_trim,
        )
    except ValueError as exc:
        reporting.fail(args, parser, "create", str(exc))
    except (OSError, UnidentifiedImageError, RuntimeError) as exc:
        reporting.fail(args, parser, "create", "cannot open input image '%s': %s" % (args.input, exc))

    manifest_path = args.manifest or args.output.with_suffix(".json")
    try:
        result.save(args.output, manifest_path)
    except OSError as exc:
        reporting.fail(args, parser, "create", "could not write output: %s" % exc)

    if reporting.wants_json(args):
        reporting.emit(
            {
                "command": "create",
                "ok": True,
                "components": len(result.components),
                "width": result.width,
                "height": result.height,
                "color_map": str(args.output),
                "manifest": str(manifest_path),
            }
        )
        return
    print("Detected %d component(s) in %dx%d image." % (len(result.components), result.width, result.height))
    print("Color map: %s" % args.output)
    print("Manifest:  %s" % manifest_path)
