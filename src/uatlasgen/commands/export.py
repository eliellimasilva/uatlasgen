"""Export atlas manifests to game-engine metadata formats."""

import argparse
from pathlib import Path

from uatlasgen.api import export_metadata
from uatlasgen.core.exporters import EXPORT_FORMATS


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register export command arguments."""
    parser.add_argument("manifest", type=Path, help="uAtlasGen atlas manifest")
    parser.add_argument(
        "-f",
        "--format",
        nargs="+",
        default=["texturepacker"],
        choices=EXPORT_FORMATS + ("all",),
        help="Export format(s); use 'all' for every format (default: texturepacker)",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("exports"),
        help="Directory for exported metadata (default: exports)",
    )


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Validate the manifest and write the requested metadata files."""
    formats = list(EXPORT_FORMATS) if "all" in args.format else args.format
    try:
        result = export_metadata(args.manifest, formats, args.output_dir)
    except (OSError, ValueError) as exc:
        parser.error("could not export atlas metadata: %s" % exc)
    print("Exported %d metadata file(s) to %s." % (result.count, args.output_dir))
    for path in result.files:
        print("  %s" % path)
