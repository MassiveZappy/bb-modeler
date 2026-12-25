# Headless renderer

`bbgen_renderer.render(scene)` returns a Pillow RGBA image, a NumPy depth
buffer in window coordinates from 0 to 1, and the renderer label.
The default view is orthographic. Use `Camera(perspective=True)` for
perspective, or set the camera's target-to-camera direction and up vector.
The scene frames automatically. Uncovered pixels are transparent and have
depth 1. Opaque atlas samples use nearest-neighbor filtering and a neutral
ambient plus directional light.

The default NumPy backend runs on DEV and LNX. Use `backend="gpu"` on
Linux to render through a standalone EGL context. Install the optional GPU
dependencies and run the renderer tests while the GPU is available.

```sh
uv sync --locked --all-packages --all-extras
BBGEN_TEST_GPU=1 .venv/bin/pytest tests/test_renderer.py
```

The renderer accepts widths and heights from 1 to 1,024 pixels. The CPU
backend also limits total projected triangle sample work. Results are
repeatable for a fixed runtime, backend, scene, camera, and resolution.
CPU and GPU can differ on triangle edges, where rasterizers round vertex
positions differently.

## M1.06 comparison on Leo

The asymmetric blue cube and coral/yellow plane fixture was visually
checked and compared at 193 × 157. The EGL renderer identified itself
as NVIDIA GeForce RTX 3060. Orthographic outputs had zero pixels with a
channel difference greater than one. Perspective outputs had one such
pixel out of 30,301. Maximum normalized depth differences on matching
foreground pixels were 0.00001997 and 0.00003729, respectively.

The regression test allows a channel difference greater than one on up
to 1% of pixels and a depth difference below 0.00005 on matching
foreground pixels. DEV also runs the CPU-only orientation, occlusion,
nearest-sampling, and perspective checks.
[ModernGL context documentation](https://moderngl.readthedocs.io/en/stable/topics/context.html)

## Batch render and diagnostics

Pass one or more DSL files. The process writes a folder per unique input
stem, with front, back, right, left, top, and three-quarter PNGs and
`metadata.json`. Each image has a transparent background. Use
`--untextured` for neutral material, `--silhouette` for an additional
binary alpha mask, `--depth` for 16-bit normalized window depth, or
`--perspective` for perspective views. Depth value 65535 marks the far
plane and background. Per-view metadata identifies the camera and renderer.

```sh
uv run --locked python -m bbgen_renderer \
  --output .local/renders --size 192 --silhouette --depth \
  tests/fixtures/dsl-v0.1/hinge.scene tests/fixtures/dsl-v0.1/atlas-checker.scene
```

The CLI reports each source in JSON on stdout. It keeps processing after
an input fails and returns a nonzero exit code for partial failure. A
source is published only after every view succeeds. Use a new output
directory to rerender a batch with the same filenames. The CLI accepts
up to 100 input paths and square sizes from 1 to 1,024.
