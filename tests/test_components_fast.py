"""Tests for the optional SciPy connected-component acceleration."""

import pytest

from uatlasgen.core.components import detect_components


def test_fast_and_python_paths_agree():
    pytest.importorskip("scipy")
    width, height = 9, 7
    alpha = bytearray(width * height)
    for x, y in [(0, 0), (1, 0), (2, 1), (5, 2), (6, 2), (8, 6), (7, 5), (0, 6)]:
        alpha[y * width + x] = 255
    fast = detect_components(bytes(alpha), width, height, connectivity=8, use_fast=True)
    slow = detect_components(bytes(alpha), width, height, connectivity=8, use_fast=False)
    assert [(item.x, item.y, item.width, item.height, item.pixel_count) for item in fast] == [
        (item.x, item.y, item.width, item.height, item.pixel_count) for item in slow
    ]
    assert [set(item.pixels) for item in fast] == [set(item.pixels) for item in slow]


def test_fast_and_python_paths_agree_when_trimming_edges():
    pytest.importorskip("scipy")
    width, height = 11, 9
    alpha = bytearray(width * height)
    for y in range(1, 8):
        for x in range(1, 10):
            alpha[y * width + x] = 255
    alpha[4 * width + 5] = 0
    fast = detect_components(bytes(alpha), width, height, trim_edges=2, use_fast=True)
    slow = detect_components(bytes(alpha), width, height, trim_edges=2, use_fast=False)
    assert [(item.x, item.y, item.width, item.height, item.pixel_count) for item in fast] == [
        (item.x, item.y, item.width, item.height, item.pixel_count) for item in slow
    ]
    assert [set(item.pixels) for item in fast] == [set(item.pixels) for item in slow]


def test_fast_path_raises_when_requested_but_unavailable(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ImportError("scipy unavailable")

    monkeypatch.setattr("uatlasgen.core.components._detect_scipy", unavailable)
    with pytest.raises(ImportError):
        detect_components(bytes([255]), 1, 1, use_fast=True)


def test_fast_path_falls_back_when_optional(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ImportError("scipy unavailable")

    monkeypatch.setattr("uatlasgen.core.components._detect_scipy", unavailable)
    components = detect_components(bytes([255]), 1, 1, use_fast=None)
    assert len(components) == 1


def test_trim_falls_back_when_optional_and_raises_when_requested(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ImportError("scipy unavailable")

    monkeypatch.setattr("uatlasgen.core.components._trim_scipy", unavailable)
    components = detect_components(bytes([255]) * 25, 5, 5, trim_edges=1, use_fast=None)
    assert len(components) == 1
    assert components[0].pixel_count == 9
    with pytest.raises(ImportError):
        detect_components(bytes([255]) * 25, 5, 5, trim_edges=1, use_fast=True)
