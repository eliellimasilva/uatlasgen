"""Extract individual images from a uAtlasGen texture atlas."""

import argparse
from pathlib import Path

from uatlasgen.api import extract_elements
from uatlasgen.commands import reporting
from uatlasgen.core.extraction import extract_atlas

__all__ = ["add_arguments", "extract_atlas", "run"]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register crop command arguments."""
    parser.add_argument("atlas", type=Path, help="Input atlas image")
    parser.add_argument(
        "-m", "--manifest", type=Path, help="Atlas manifest (defaults to atlas path with .json extension)"
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("cropped"),
        help="Directory for extracted PNG files (default: cropped)",
    )
    parser.add_argument(
        "--restore-size", action="store_true", help="Restore original source dimensions for trimmed elements"
    )
    reporting.add_argument(parser)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Extract atlas elements to an output directory."""
    manifest_path = args.manifest or args.atlas.with_suffix(".json")
    try:
        result = extract_elements(
            args.atlas,
            args.output_dir,
            manifest_path=manifest_path,
            restore_size=args.restore_size,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        reporting.fail(args, parser, "crop", "could not extract atlas: %s" % exc)
    if reporting.wants_json(args):
        reporting.emit(
            {
                "command": "crop",
                "ok": True,
                "count": result.count,
                "output_dir": str(args.output_dir),
            }
        )
        return
    print("Extracted %d image(s) to %s." % (result.count, args.output_dir))
