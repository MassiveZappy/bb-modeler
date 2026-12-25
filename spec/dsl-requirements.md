# DSL requirements and coordinate conventions

M0.03 defines the scene semantics shared by all M0.04 syntax candidates. The
canonical records below are a reference for comparing candidate outputs.
M0.05 will define the grammar, typed schema, and serialization.

## Scene and units

- A scene contains editable cuboids, rectangular planes, and groups. Groups
  supply hierarchy and transforms. A scene can have several root nodes.
- One scene unit equals one project grid unit at a 1:1 bridge scale. Geometry
  can use fractional units. Texture resolution and texel density are selected
  independently.
- The coordinate system is right-handed, with `+X` right, `+Y` up, and `+Z`
  front. A front view looks from `+Z` toward the origin with `+Y` up. The
  origin is shared by all roots, and the ground convention is `Y = 0`.
- Coordinates and dimensions are finite real numbers. Every size component
  must be strictly positive. Reject invalid numbers and geometry that yields
  non-finite world coordinates. The compiler and validator will define
  numeric and resource limits in the versioned schema.
- Transforms support translation and arbitrary 3D orientation. Cuboid size
  and plane size control non-uniform dimensions. Transform-level scale,
  shear, and reflection are outside the initial contract. This keeps
  composition rigid so a rotated cuboid stays an editable cuboid. A future
  mirror operation must produce supported editable primitives and define
  face and UV remapping.
- Geometry outside scope includes custom meshes, arbitrary vertices, curved
  surfaces, sculpting, Boolean solids, and degenerate cuboids. Disconnected
  parts and intentional overlaps are valid scene structures. The bridge must
  report an unrepresentable primitive or transform explicitly.

## Identity and canonical records

Every node has a scene-unique ID. Materials use a separate scene-wide
namespace. IDs are case-sensitive ASCII and match
`[a-z][a-z0-9_]{0,63}`. A node ID identifies the editable part across
moves, reparenting, and recoloring. Names for display may be added
independently of IDs. References may appear before definitions.

Every node has exactly one parent reference or `null` for a root. A parent
reference must resolve to a group. Reject duplicate IDs, missing references,
self-parenting, and cycles. Geometry cannot act as a parent. Node and material
ordering in the source carries no meaning.

| Record | Canonical fields |
| --- | --- |
| Material | `id`, `color` |
| All nodes | `id`, `kind`, `parent`, `translation`, `pivot`, `rotation_deg` |
| Cuboid | Common fields plus `center`, `size` as `[sx, sy, sz]`, and `material` |
| Plane | Common fields plus `center`, `size` as `[width, height]`, and `material` |
| Group | Common fields only |

Canonical examples use flat `materials` and `nodes` arrays sorted by ID,
explicit vectors, and explicit `null` values for omitted references. Source
syntax can use nesting or shorthand if it expands to the same records.
Omitted translation, pivot, rotation, and geometry center expand to
`[0, 0, 0]`. Omitted parent and material expand to `null`. Sizes and
material colors must be specified. Keep the supplied Euler components after
normalizing each angle to its equivalent in `[0, 360)`. Equivalent Euler
triples can describe the same orientation and need not have identical
records.

## Local placement, pivots, and hierarchy

Use column vectors and active rotations. A point `q` begins in the node's
unrotated local coordinates. For node-local pivot `p`, translation `t`
expressed along parent axes, and rotation `R`, its parent-space position is

```text
q_parent = t + p + R (q - p)
R = Rz(rz) Ry(ry) Rx(rx)
```

Rotation components are in degrees. Apply X first, then Y, then Z, about
the fixed axes of the unrotated frame. Positive rotation follows the
right-hand rule. Positive 90° about X sends +Y to +Z. About Y, it sends +Z
to +X. About Z, it sends +X to +Y.

The pivot maps to `t + p` in parent space. Translation is the placement
offset of the unrotated frame and is applied after rotation about the pivot.
A rotation about a nonzero pivot can move the local origin. At zero rotation,
changing a pivot has no effect on geometry placement. Pivots may lie outside
geometry or on a group with no geometry.

Apply a child's map first, then each ancestor's map up to the root. With
homogeneous column vectors, `M_world = M_parent_world M_local`. Ancestor
rotation affects child placement and orientation, including each child's
pivot and translation in that ancestor's local coordinates. Reparenting an
unchanged record can change its world pose. A world-pose-preserving edit
must recompute the local transform against the new parent.

## Primitives, materials, and extensions

A cuboid's `center` is the geometric midpoint in its unrotated local frame.
Its corners are all combinations of `center ± size / 2` on the three axes.
Center, pivot, and translation are independent. Face labels are local and
stay with the cuboid as it rotates.

A plane is a single rectangle in its local XY orientation, with its
constant Z equal to `center.z`. Width spans X and height spans Y. Its
front normal is +Z. From the front, the winding is top-left, bottom-left,
bottom-right, top-right, with extents of half the width and height from
the center. Only the front is a surface in the initial contract. A rear
surface or double-sided material requires explicit semantics in a later
version.

A material is a named opaque flat sRGB color. Use three 8-bit channels with
canonical uppercase `#RRGGBB` representation. Several primitives can
share one material. A null material uses opaque `#B0B0B0`. Assignment is
per primitive and does not inherit from groups. The declared color is the base color before lighting or shading.

For texture extensions, the image origin is top-left, U increases right,
and V increases down. The table gives the local directions of increasing
U and V for a face viewed from outside. Face orientation follows the
primitive through all transforms.

| Local outward normal | U direction | V direction |
| --- | --- | --- |
| +X | −Z | −Y |
| −X | +Z | −Y |
| +Y | +X | +Z |
| −Y | +X | −Z |
| +Z (also plane front) | +X | −Y |
| −Z | −X | −Y |

Texture extensions may add pixel art images or drawing operations, explicit
per-face assignments, atlas rectangles, and alpha. Keep nearest-neighbor
sampling for pixel art. The texture schema must define rectangle boundaries,
texel indexing, and atlas padding. The bridge converts these conventions
to the target format and verifies orientation with asymmetric fixtures.

Rigging and animation may extend groups with bones and keyframes keyed by
stable node IDs. A static local transform is the rest pose. Animated values
should be evaluated in the same local coordinate frames before world
composition. A later version will define time units, interpolation,
transform channels, and any rest-pose-relative animation operations.
Arbitrary mesh skinning is outside scope.

## Worked example

This scene combines a hinge-like cuboid, a separately rotated plane, and a
cuboid with rotations around two axes. It illustrates semantic records for
M0.04, independent of the eventual text syntax.

```json
{
  "materials": [
    {"id": "copper", "color": "#C46A39"}
  ],
  "nodes": [
    {
      "id": "door", "kind": "cuboid", "parent": "hinge",
      "center": [2, 1, 0], "size": [4, 2, 1], "material": "copper",
      "translation": [1, 0, 0], "pivot": [0, 1, 0], "rotation_deg": [0, 90, 0]
    },
    {
      "id": "hinge", "kind": "group", "parent": null,
      "translation": [10, 0, 0], "pivot": [1, 0, 0], "rotation_deg": [0, 0, 90]
    },
    {
      "id": "panel", "kind": "plane", "parent": null,
      "center": [0, 0, 0], "size": [2, 4], "material": "copper",
      "translation": [-3, 2, 4], "pivot": [0, 0, 0], "rotation_deg": [90, 0, 0]
    },
    {
      "id": "sample", "kind": "cuboid", "parent": null,
      "center": [0, 0, 0], "size": [2, 4, 6], "material": null,
      "translation": [0, 0, 0], "pivot": [0, 0, 0], "rotation_deg": [90, 90, 0]
    }
  ]
}
```

### Off-center pivot under a rotated group

Before rotation, `door` spans X from 0 to 4, Y from 0 to 2, and Z from
−0.5 to +0.5. Its pivot sits at the middle of the low-X edge in the XY
profile. All three positions below apply the door transform before the
hinge transform.

| Door point | Door local | Hinge local | World |
| --- | --- | --- | --- |
| Pivot | `[0, 1, 0]` | `[1, 1, 0]` | `[10, 0, 0]` |
| Center | `[2, 1, 0]` | `[1, 1, -2]` | `[10, 0, -2]` |
| All-positive corner offset from center | `[4, 2, 0.5]` | `[1.5, 2, -4]` | `[9, 0.5, -4]` |

The hinge's own pivot is at world `[11, 0, 0]`. Its local origin maps to
`[11, -1, 0]`. This difference matters when exporting pivots or editing
child placement.

### Plane winding and texture orientation

`panel` spans local X from −1 to +1 and Y from −2 to +2. Its front winding
in world coordinates is `[-4, 2, 6]`, `[-4, 2, 2]`, `[-2, 2, 2]`,
`[-2, 2, 6]`. It faces world −Y. An image's top-left texel belongs near
`[-4, 2, 6]`. Increasing U goes toward world +X and increasing V goes
toward world −Z.

### Multiple rotation axes

For `sample`, the all-positive corner `[1, 2, 3]` first becomes
`[1, -3, 2]` after X rotation, then `[2, -3, -1]` after Y rotation.
Its local +Z face now faces world −Y. Swapping the order would move the
same corner to `[3, 1, 2]`. The null material resolves to `#B0B0B0`.

### Rejected variants

- Giving `door` the size `[4, 2, 0]` is invalid. A rectangular surface
  uses a plane with two positive dimensions.
- Assigning `hinge` as its own parent is a cycle. Pointing `hinge` at
  `door` as a parent also violates the group-only parent rule.
- Assigning `bronze` to `door` without defining it is an unresolved
  material reference. Omitting the assignment selects the default color.
