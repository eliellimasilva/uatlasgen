"""Command-line interface for uAtlasGen."""

import argparse

from uatlasgen import __version__
from uatlasgen.commands import collage, component_atlas, create, crop, export, preview, validate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="uatlasgen", description="Universal Atlas Texture Generator")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_parser = subparsers.add_parser("create", help="Create component regions and a color map")
    create.add_arguments(create_parser)
    create_parser.set_defaults(handler=create.run)
    collage_parser = subparsers.add_parser("collage", help="Pack images into a texture atlas")
    collage.add_arguments(collage_parser)
    collage_parser.set_defaults(handler=collage.run)
    components_parser = subparsers.add_parser(
        "atlas-from-components", help="Pack the components of a color map into a texture atlas"
    )
    component_atlas.add_arguments(components_parser)
    components_parser.set_defaults(handler=component_atlas.run)
    crop_parser = subparsers.add_parser("crop", help="Extract elements from a texture atlas")
    crop.add_arguments(crop_parser)
    crop_parser.set_defaults(handler=crop.run)
    preview_parser = subparsers.add_parser("preview", help="Render an annotated atlas preview")
    preview.add_arguments(preview_parser)
    preview_parser.set_defaults(handler=preview.run)
    export_parser = subparsers.add_parser("export", help="Export atlas metadata for game engines")
    export.add_arguments(export_parser)
    export_parser.set_defaults(handler=export.run)
    validate_parser = subparsers.add_parser("validate", help="Validate manifest JSON against schemas")
    validate.add_arguments(validate_parser)
    validate_parser.set_defaults(handler=validate.run)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.error(f"The '{args.command}' command is not implemented yet.")
    handler(args, parser)


if __name__ == "__main__":
    main()
