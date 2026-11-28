"""Command-line interface for uAtlasGen."""

import argparse

from uatlasgen import __version__
from uatlasgen.commands import collage, create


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
    subparsers.add_parser("crop", help="Extract elements from a texture atlas")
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
