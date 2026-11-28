"""Implementation of the create command."""

import argparse
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from uatlasgen.core.components import detect_components
from uatlasgen.core.manifest import build_component_manifest, write_manifest
from uatlasgen.imaging.colormap import create_color_map, parse_background
from uatlasgen.imaging.io import open_image


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Register create command arguments."""
    parser.add_argument("input", type=Path, help="Source image (PNG recommended)")
    parser.add_argument("output", type=Path, help="Output color-map image")
    parser.add_argument("-m", "--manifest", type=Path,
                        help="Output JSON manifest (default: output filename with .json extension)")
    parser.add_argument("--threshold", type=int, default=0, metavar="0-255",
                        help="Alpha values <= this value are transparent (default: 0)")
    parser.add_argument("--connectivity", type=int, choices=(4, 8), default=8,
                        help="Pixel connectivity: 4 or 8 (default: 8)")
    parser.add_argument("--background", metavar="RRGGBB",
                        help="Optional RGB hex background color, for example 202020")


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Execute connected-component detection and write both outputs."""
    if not 0 <= args.threshold <= 255:
        parser.error("--threshold must be between 0 and 255")
    try:
        background = parse_background(args.background)
    except ValueError as exc:
        parser.error(str(exc))

    try:
        with open_image(args.input) as opened:
            source = opened.convert("RGBA")
    except (OSError, UnidentifiedImageError, RuntimeError) as exc:
        parser.error("cannot open input image '%s': %s" % (args.input, exc))

    width, height = source.size
    alpha = source.getchannel("A").tobytes()
    components = detect_components(alpha, width, height, args.threshold, args.connectivity)
    color_map, colors = create_color_map(source, components, background)
    manifest_path = args.manifest or args.output.with_suffix(".json")
    manifest = build_component_manifest(
        components, width, height, args.threshold, args.connectivity,
        args.background.upper() if args.background else None,
        args.input.name, args.output.name, colors,
    )

    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        color_map.save(args.output)
        write_manifest(manifest, manifest_path)
    except OSError as exc:
        parser.error("could not write output: %s" % exc)

    print("Detected %d component(s) in %dx%d image." % (len(components), width, height))
    print("Color map: %s" % args.output)
    print("Manifest:  %s" % manifest_path)
