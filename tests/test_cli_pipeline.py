"""End-to-end test for the full command-line pipeline."""

from PIL import Image, ImageDraw

from uatlasgen.cli import main


def run(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["uatlasgen", *map(str, args)])
    main()


def test_full_cli_pipeline(tmp_path, monkeypatch, capsys):
    raw = tmp_path / "raw"
    raw.mkdir()
    source = tmp_path / "components.png"
    image = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((2, 2, 12, 12), fill=(255, 0, 0, 255))
    draw.rectangle((20, 18, 30, 30), fill=(0, 0, 255, 255))
    image.save(source)

    for name, color, size in (("a.png", (255, 0, 0, 255), (6, 5)), ("b.png", (0, 255, 0, 255), (4, 7))):
        Image.new("RGBA", size, color).save(raw / name)

    build = tmp_path / "build"
    run(monkeypatch, "create", source, build / "components_map.png")
    run(monkeypatch, "collage", "--directory", raw, "--output-atlas", build / "atlas.png", "--padding", "1")
    run(monkeypatch, "crop", build / "atlas.png", "--output-dir", build / "cropped")
    run(monkeypatch, "preview", build / "atlas.png", "-o", build / "preview.png")
    run(monkeypatch, "export", build / "atlas.json", "--format", "all", "--output-dir", build / "exports")
    run(monkeypatch, "validate", build / "atlas.json", build / "components_map.json")

    assert (build / "components_map.png").is_file()
    assert (build / "components_map.json").is_file()
    assert (build / "atlas.png").is_file()
    assert (build / "atlas.json").is_file()
    assert (build / "cropped" / "a.png").is_file()
    assert (build / "cropped" / "b.png").is_file()
    assert (build / "preview.png").is_file()
    assert len(list((build / "exports").iterdir())) == 4
    assert "Extracted 2 image(s)" in capsys.readouterr().out
