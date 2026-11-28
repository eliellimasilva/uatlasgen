# Test image fixtures

These compact PNG fixtures are generated specifically for uAtlasGen automated tests.

- **components_basic.png** — three separated opaque/translucent shapes for component counting and manifest checks.
- **diagonal_connectivity.png** — two diagonal pixels to distinguish 4- and 8-connectivity.
- **alpha_levels.png** — horizontal alpha bands from fully transparent to fully opaque for threshold and alpha-preservation checks.
- **foliage_fruit.png** — a lightweight foliage-and-fruit illustration for a more realistic image input smoke test.

The fixtures are intentionally small and deterministic so the test suite runs quickly on desktop and mobile Python environments.
