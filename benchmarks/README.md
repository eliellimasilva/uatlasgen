# Benchmarks

Install the optional acceleration and JPEG XL extras before collecting numbers:

```bash
python -m pip install -e ".[dev,jxl,fast]"
```

Run the scripts from the repository root:

```bash
python benchmarks/benchmark_components.py --width 1024 --height 1024
python benchmarks/benchmark_create.py --width 1024 --height 1024
python benchmarks/benchmark_create.py --width 512 --height 512 --no-fast
python benchmarks/benchmark_atlas.py --count 128 --size 64
```

## Baseline

Measured on 2026-11-29 with Python 3.14.4 on Linux x86-64, Pillow 13.0.0,
NumPy 2.5.5, SciPy 1.18.1, and jxlpy 0.9.5:

| Benchmark | Workload | Result |
| --- | --- | --- |
| `benchmark_components` | 1024x1024, density 0.35, 3 iterations | pure Python 772.5 ms/run; SciPy 503.5 ms/run; 1.5x |
| `benchmark_create` | 1024x1024, 324 components, 3 iterations | 2282.8 ms/run |
| `benchmark_create` | 512x512, 81 components, 2 iterations | SciPy 1145.1 ms/run; pure Python 1649.4 ms/run |
| `benchmark_atlas` | 128 images, 64x64, padding 2, 3 iterations | 60.1 ms/run; 1020x1020 atlas |

Notes:

- `benchmark_components` uses random alpha noise and produces tens of thousands of
  small components, which is the workload where SciPy labeling helps most.
- `create` timings include color-map generation, not just labeling. Color-map painting is
  NumPy-vectorized when NumPy is installed; painting the 1024x1024, 323-component workload above
  takes ~60 ms/run instead of ~219 ms/run on the pure-Python path (measured 2026-11-29 with
  Python 3.14.4 and NumPy 2.3.5).
- Peak memory values come from `tracemalloc`. They exclude native Pillow image
  buffers, so use an RSS-based profiler when total process memory matters.
- Treat these numbers as a reference point, not a performance guarantee; rerun on
  the target hardware and Python version before comparing changes.
