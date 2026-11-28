"""Command-line interface for uAtlasGen."""

import argparse

from uatlasgen import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uatlasgen",
        description="Universal Atlas Texture Generator",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    # Command implementations will be connected in subsequent steps.
    subparsers.add_parser(
        "create",
        help="Create component regions and a color map",
    )
    subparsers.add_parser(
        "collage",
        help="Pack images into a texture atlas",
    )
    subparsers.add_parser(
        "crop",
        help="Extract elements from a texture atlas",
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    parser.error(
        f"The '{args.command}' command is not implemented yet."
    )


if __name__ == "__main__":
    main()
