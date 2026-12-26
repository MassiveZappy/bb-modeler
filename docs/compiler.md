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

## Blockbench export

`bbgen_blockbench_bridge.export_bbmodel(scene, name="hinge")` returns
Blockbench 5.0 project JSON as text. Save it with a `.bbmodel` extension
and open it as a Generic Model. The atlas is embedded as PNG. Pass
`checker_colors` to forward the compiler's optional checker mapping.
Keep the project name and node IDs stable across exports to retain
element UUIDs.

The bridge writes nested groups and cubes with their absolute rest-frame
origins, preserving each local rotation and pivot. A DSL plane becomes
one editable four-vertex, single-face quad in the Generic Model format.

DEV verification used Blockbench 5.2.4 with two generated projects

- [Hinge](../tests/fixtures/dsl-v0.1/hinge.scene) opened with the door
  under the hinge group, the sample and panel at the root, and the
  embedded copper and neutral atlas.
- [Checker fixture](../tests/fixtures/dsl-v0.1/atlas-checker.scene)
  used `checker_colors={"coral": "yellow"}`. The South view showed the
  blue cube and the nested label with coral at top left and bottom
  right. The plane was culled from the initial rear viewpoint.

## Blockbench import

`bbgen_blockbench_bridge.import_bbmodel(project_text)` returns validated
DSL v0.1 text for Generic Model 5.0 projects with rigid groups, cuboids,
and single-face local XY quads. Project node names must be unique DSL IDs.
All renderable faces use one embedded PNG atlas with pixel-aligned UVs.
The importer reconstructs the v0.1 palette from opaque uniform face
regions. Cuboids require the same color on all six faces.

The round-trip contract preserves node IDs, hierarchy, shape dimensions,
world geometry, world pivots, and solid colors. The importer rebases each
node at the saved pivot and assigns palette IDs by color. The output DSL
can therefore use different local centers, translations, and material
IDs while preserving the editable scene. Unsupported data, including
arbitrary meshes and nonuniform textures, raises
`BlockbenchImportError`.

## Scene validation

Use `bbgen_validator.validate_source(source)` for a machine-readable
report that combines parser and scene checks. For an already parsed scene,
`validate_scene(scene, atlas=atlas)` also checks UV assignments. Call
`report.to_dict()` for separate error and warning arrays. Errors include
invalid source dimensions, transforms, references and hierarchy, world
bounds outside the configured limit, and missing or out-of-bounds UVs.

Warnings flag high primitive counts and possible overlap or floating
cuboids using world axis-aligned bounds. These checks are conservative
for rotated shapes. The default ground is Y=0. Use `ValidationPolicy`
to allow specified floating IDs or overlap pairs. Disconnected parts
and overlaps remain valid scenes.

## Geometry-preserving rig edits

Start with a valid v0.1 rest scene. To add controls, use a file with new group
records and one reparent record per affected source node.

```text
group lid_hinge parent=assembly pivot=0,2,-1
parent lid_panel lid_hinge
parent lid_handle lid_hinge
```

Apply the edit list and build an editable project.

```sh
uv run --locked bbgen rig-edits source.scene joint-edits.txt -o rigged.scene
uv run --locked bbgen build rigged.scene --output .local/rigged-build
```

The edit command accepts new groups with pivots and parents. It validates the
resulting hierarchy and rejects edits that move any source primitive in the
rest pose. It keeps the inputs intact and creates a new output file. Separate
pose checks are needed to establish attachment and clearance through a motion.
