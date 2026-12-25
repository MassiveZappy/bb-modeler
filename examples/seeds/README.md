# Curated geometry seeds

The manifest indexes 30 original, authored scenes across props and tools,
furniture, vehicles and mechanical assemblies, small structures, and
creatures. Each entry has its authoring prompt, family, DSL source, and
a reviewed preview. These are development examples.

```sh
uv run --locked python scripts/render_seed_previews.py
```

The preview generator validates each scene and its atlas before rendering.
Solid palettes, primitive silhouettes, and editable part placement are
the focus of this version. Intentional intersections and disconnected
details can produce conservative quality warnings.

[Seed manifest](manifest.json) ·
[Separate benchmark validation set](../../benchmarks/text_to_dsl/v0.1/manifest.json)
