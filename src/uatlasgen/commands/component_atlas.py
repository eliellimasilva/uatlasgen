"""Pack the components of a color map into a texture atlas.

This is the command-line form of :func:`uatlasgen.build_atlas_from_components`:
it closes the ``create`` → ``collage`` loop by cutting every component out of a
color map and packing the pieces, without an intermediate directory of images.
"""

import argparse
from pathlib import Path

from PIL import UnidentifiedImageError

from uatlasgen.api import build_atlas_from_components
from uatlasgen.commands import reporting
from uatlasgen.commands.collage import add_packing_arguments, validate_packing_arguments
from uatlasgen.core.atlas import DIRECTIONS, ROTATIONS, parse_size

__all__ = ["add_arguments", "run"]

COMMAND = "atlas-from-components"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register atlas-from-components command arguments."""
    parser.add_argument("color_map", type=Path, help="Color map produced by 'uatlasgen create'")
    parser.add_argument(
        "-m",
        "--manifest",
        type=Path,
        help="Component manifest (defaults to the color map path with a .json extension)",
    )
    add_packing_arguments(parser, include_jobs=False)
    reporting.add_argument(parser)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Cut each component out of the color map and pack it into an atlas."""
    validate_packing_arguments(args, parser)
    try:
        result = build_atlas_from_components(
            args.color_map,
            manifest=args.manifest,
            atlas_name=args.output_atlas.name,
            padding=args.padding,
            allow_rotation=args.allow_rotation,
            filling_position=DIRECTIONS[args.filling_position],
            size=parse_size(args.size) if args.size else None,
            extrude=args.extrude,
            trim=args.trim,
            trim_threshold=args.trim_threshold,
            rotate=ROTATIONS[args.rotate],
            flip=args.flip,
            pot=args.pot,
        )
        output, manifest_path = result.save(args.output_atlas)
    except (OSError, ValueError, RuntimeError, UnidentifiedImageError) as exc:
        reporting.fail(args, parser, COMMAND, "could not build atlas from components: %s" % exc)

    if reporting.wants_json(args):
        reporting.emit(
            {
                "command": COMMAND,
                "ok": True,
                "count": result.count,
                "width": result.width,
                "height": result.height,
                "atlas": str(output),
                "manifest": str(manifest_path),
            }
        )
        return
    print("Packed %d component(s) into %dx%d atlas." % (result.count, result.width, result.height))
    print("Atlas:    %s" % output)
    print("Manifest: %s" % manifest_path)
