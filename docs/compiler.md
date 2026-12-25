# Geometry and textures

Use `bbgen_compiler.parse_scene(source)` to read a v0.1 scene.
`bbgen_compiler.geometry.compile_transforms(scene)` returns nodes in
canonical ID order with world transforms. Each compiled shape exposes
its world corners and axis-aligned bounds. The original typed node
retains its local geometry, parent, and pivot.

`bbgen_compiler.materials.compile_atlas(scene)` uses declared sRGB
materials as the scene palette. It produces an RGB PNG and a UV
assignment for each local shape face. Each used material gets a
2×2 swatch with a one-texel edge gutter. A single-sided plane uses the
local +Z face. A cuboid uses all six local axes. The same swatch can
serve multiple faces.

UV rectangles are half-open pixel bounds with a top-left origin. They
contain only the interior texels. Their corner order is top-left,
bottom-left, bottom-right, top-right. Use the [local face
directions](../spec/dsl-requirements.md#primitives-materials-and-extensions)
and nearest-neighbor sampling when applying them.

DSL v0.1 declares solid colors. At the compiler API, optionally pass
`checker_colors={"base_id": "alternate_id"}` to build a one-texel
checker from two declared colors. The top-left interior texel uses
the base color. Atlas ordering and packing depend on the used material
IDs, with the default color first when present. Reordering declarations
does not change the output.
