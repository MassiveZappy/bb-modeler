# Scene DSL v0.1

A source document begins with `scene 0.1`. Each subsequent nonblank
line declares one material, group, cuboid, or plane. This adopts the
line-record syntax from M0.04 and adds a required version header.

```text
scene 0.1
material copper #C46A39
group case
cuboid lid parent=case center=0,1,0 size=8,2,4 material=copper pivot=0,0,-2 rotation_deg=315,0,0
```

Separate the directive or record kind, ID or version, and fields with
ASCII spaces or tabs. Leading and trailing horizontal whitespace and
blank lines are allowed. Use LF or CRLF. Vector components are separated
by commas with no spaces. Use decimal numbers with an optional leading
minus, fractional part, and exponent. The grammar accepts an optional
final newline. Source is UTF-8. Code fences, comments, display names,
prose, and embedded instructions are outside the grammar.

Parent and material fields reference IDs. Omit a reference to select
the corresponding default. Field order does not affect interpretation.
A field may occur only once per node. Groups allow `parent`,
`translation`, `pivot`, and `rotation_deg`. Shapes also allow
`center`, `size`, and `material`. Each shape requires size with the
dimension count given in M0.03. Materials declare an sRGB hex color
with exactly six digits. The compiler canonicalizes the color to
uppercase.

## Limits and semantic checks

| Limit | Value for v0.1 |
| --- | --- |
| UTF-8 source size | 1,048,576 bytes |
| Nodes | 4,096 |
| Materials | 512 |
| Parent edges from a node to its root | 64 |
| Absolute value of an input numeric component | 1,000,000 |
| Minimum supported size component | 0.000001 scene units |

Checks apply before expansion into world space. The numeric input limit
covers degrees and coordinate components. A shape smaller than the size
minimum is unsupported even when its dimensions are positive. World
coordinates must stay finite. Resource limits use the original input size
and records, including unused materials. IDs and axis, transform, and
orientation rules follow M0.03.

## Diagnostics contract

Return a stable string code, human-readable message, and source span.
Spans have 1-based lines and 1-based Unicode code-point columns, with an
inclusive start and exclusive end. A zero-width span may point to end
of input. Syntax errors identify the unexpected location. Duplicate
declarations point at the later occurrence. An unresolved reference
points to the referring field value. Report at least the first error
deterministically. Do not return a partial scene for invalid input.
Text labels and messages can change between releases while codes and
span shape remain stable.

| Code | Meaning |
| --- | --- |
| `invalid_encoding` | Input cannot be represented as UTF-8 |
| `source_limit` | Source is above the byte limit |
| `invalid_header` | Header is missing or malformed |
| `unsupported_version` | Header identifies a version the reader does not support |
| `invalid_syntax` | Source fails the selected grammar |
| `duplicate_id` | Node or material ID already exists in its namespace |
| `duplicate_field` | A field appears twice on one node |
| `missing_field` | A required field is absent |
| `number_range` | Numeric component is non-finite or above the magnitude limit |
| `size_range` | A size component is below the minimum |
| `record_limit` | Node or material count exceeds its limit |
| `invalid_parent` | Parent does not resolve to a group |
| `unknown_material` | Material reference does not resolve |
| `hierarchy_cycle` | Group hierarchy contains a cycle |
| `hierarchy_depth` | Parent chain exceeds the depth limit |

[Lark grammar](../packages/compiler/src/bbgen_compiler/scene-v0.1.lark) ·
[Scene semantics](dsl-requirements.md) · [M0.04 trial](../docs/reports/m0.04-syntax.md)

## Versioning and migration

The DSL header identifies the source version. The canonical JSON has its
own mandatory `version` field. Both start at `0.1`. A reader dispatches on
the relevant version before loading the corresponding grammar or schema.
Unknown versions are errors. A new reader must either explicitly support
an older version or offer a separate migration command. A migration reads
the old format under its original semantics and emits a new artifact with
a new version, preserving IDs and equivalent scene meaning where the new
version can express them. A migration reports features it cannot preserve.

### Canonical IR

The JSON Schema checks record shape and field types. The compiler also
checks scene-unique node IDs, separate unique material IDs, group-only
parents, acyclic hierarchy, and material references. The scene has a
`materials` array and a `nodes` array, with each sorted lexicographically
by ASCII ID. Canonical geometry uses the explicit centers, sizes, and
transforms defined in M0.03. A null parent is a root and a null material
selects the default solid color. Source locations belong to diagnostics
and an optional source map outside the canonical scene.

Decode numeric components as finite binary64 values. Normalize signed
zero to positive zero. Normalize rotation components to `[0, 360)`.
If floating-point reduction yields the upper endpoint, use zero.
Canonical JSON uses lexicographically sorted object keys, UTF-8, no
initial BOM, no whitespace between keys or elements, and one LF after
the document. Serialize binary64 components with Python 3.12's
`json.dumps` float spelling using `allow_nan=False`,
`sort_keys=True`, `ensure_ascii=False`, and `separators=(",", ":")`.
A conforming implementation preserves this spelling when byte-for-byte
comparison is required. This format canonicalizes record order, defaults,
and numeric spelling. Distinct but equivalent Euler triples can still yield
distinct canonical records.

[Canonical IR JSON Schema](ir-v0.1.schema.json)

## Reference fixtures

- [Hinge and plane source](../tests/fixtures/dsl-v0.1/hinge.scene) and
  [expected canonical IR](../tests/fixtures/dsl-v0.1/hinge.ir.json) exercise
  forward references, explicit pivots, transforms, material defaults, and
  distinct cube and plane sizes.
- [Wrong plane vector length](../tests/fixtures/dsl-v0.1/plane_size.scene)
  fails grammar checking with `invalid_syntax`.
- [Cyclic hierarchy](../tests/fixtures/dsl-v0.1/cycle.scene),
  [unknown material](../tests/fixtures/dsl-v0.1/unknown_material.scene), and
  [duplicate field](../tests/fixtures/dsl-v0.1/duplicate_field.scene) parse
  but fail semantic checks.
