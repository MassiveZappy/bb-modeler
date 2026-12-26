# Dataset storage

Use `bbgen_dataset.AssetStore` with a directory outside the checkout.
The SQLite ledger assigns each asset a stable ID, version, and optimistic
revision. A record includes category, family, provenance, the run version
tuple, generation history, and artifact names mapped to SHA-256 and byte
length. The first version starts as a draft.

When ready for review, provide the prompt, DSL, editable project,
`validation.json`, at least one PNG under `textures/`, and at least one
PNG under `renders/`. A review decision supplies a `review.json` artifact
in the same update. Accepted and rejected versions are finalized.
Use `fork(record)` to create a draft with a new version and explicit
lineage. Forked drafts reuse unchanged blobs and require their own review.

Metadata updates run in a SQLite transaction. Artifacts are built as
temporary files, published as immutable blobs, and referenced only after
the transaction succeeds. An interrupted update can leave unreferenced
blobs. Back up the database and blob tree together from a consistent
snapshot. Reads check the stored length and digest, and stale revisions
cannot publish over a newer update.

## Split isolation and duplicate checks

`DatasetIndex(store)` indexes accepted versions. Call
`reserve_family(family, split)` to preassign related or held-out families.
`register(asset_id, version, split)` records the assignment and returns
same-split duplicate flags. It rejects a conflicting family assignment
and exact or near matches from another split in the same transaction.

The index compares canonical DSL scene hashes and hashes of decoded preview
pixels. It also computes a 64-bit grayscale difference hash. The visual
heuristic flags a Hamming distance of at most five. It uses the standard
three-quarter preview when present and falls back to the front or first
available PNG. Review near-match flags before choosing a release set.
Use the same preview camera and framing for comparable inputs.

`export_manifest(split, category=...)` returns the latest indexed
version for each asset with provenance, artifact digests, and fingerprints
in stable ID order. Release curation and freezing happen after review.

## Frozen training releases

On LNX, run the release builder with the asset store, the frozen
benchmark validation manifest, and the shared system prompt.

```sh
uv run --locked python -m bbgen_dataset.release \
  --assets /path/to/state/assets --output /path/to/releases/v1 \
  --benchmark benchmarks/text_to_dsl/v0.1/manifest.json \
  --system-prompt benchmarks/text_to_dsl/v0.1/system.txt
```

The builder requires a saved human approval and excludes known benchmark
families and matching prompt text. It removes exact scene and preview
duplicates plus near-preview matches. Higher total human rubric scores
take priority, with asset ID as the tie breaker. The output includes
chat-format training rows, a provenance manifest, previews, a split and
deduplication audit, and SHA-256 checksums. The builder refuses to
overwrite an existing release. Run `sha256sum -c SHA256SUMS` inside the
release directory to verify it.

### Leo v1

The pilot approved 11 asset versions. Five were excluded as near-preview
duplicates. The train-only release retained six examples from four
families, with two furniture, two structures, one prop, and one
mechanical asset. No creatures survived human review. All 20 benchmark
cases remained excluded from training, and their manifest checksum was
recorded. The release provides a fixture for training integration. A
quality training run requires a larger reviewed and deduplicated release.

The private Leo release is
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/v1`.
All release checksums passed. The manifest SHA-256 is
`62bf41e309dc15bcdc37e831cc4bef0acfd1410476ef9b3604aa387a0b2b7c6f`.
Fifteen authored seeds, three per category, were staged for human review
to broaden the next release.

## Leo v2

The second frozen release is at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/v2`. After the
15-candidate review, the builder found 22 approved versions in the combined
pool and removed five near-preview duplicates. The 17 retained training rows
include five structures, four furniture, three mechanical or vehicle assets,
three props or tools, and two creatures. The 20 frozen benchmark cases
remain separate. All release checksums passed. The manifest SHA-256 is
`3d156c74ce33b185aca2fd59e87f594f82530ce9e9023dedb78c41661a931f87`.

The reviews cover geometry in the rest pose. Future dataset versions will
track the requested task separately from the asset category. A creature
can be a static geometry task or a creature rig task. The field radio
can be a static geometry task or an articulated-object task. A rigging
target requires a separate pose review. Keep static and rigged variants of
the same asset family in the same split. When deduplicating rigging tasks,
check the hierarchy and posed behavior alongside rest-pose appearance.

## Leo rigging v1

Leo froze the two Blockbench-approved rig examples at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v1`. The field
radio is an `articulated_object` and Seed Pine Pangolin is a `creature_rig`.
Each row includes a rest-pose DSL target and links to the same named asset's
rest and posed projects and previews. The release includes the owner's
approval record, joint expectations and the held-out rig benchmark manifest.

The drawbridge and marsh heron evaluation families are independent of these
two rigs, the geometry v2 release and the existing static benchmark. Keep
the radio's static v2 row and its rigging row in the same split when combining
releases. All release checksums passed and both rows tokenized with complete
DSL labels. The manifest SHA-256 is
`8a0dd00162716228094d7213a3c83246b1f4facb872e0cf5f4cf2927b37baccf`.

This release establishes the rig data format and split. Two reviewed rig rows
are insufficient for a meaningful full rig-training run. The next two examples were included in [rigging v2](#leo-rigging-v2).

## Leo rigging v2

Leo froze the four approved rigs at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v2`. The release
adds Survey Rover as an articulated object and Garden Mole as a creature rig.
The project owner verified the rover's mast and camera and the mole's foreleg
and paw in Blockbench. The mole's joints stayed visually attached during the
pose check. The radio and pangolin approvals were carried forward. The release
contains two articulated-object examples and two creature rigs.

Every release checksum passed. The loader verified all four DSL targets,
which ranged from 1,052 to 1,302 input tokens. The drawbridge and marsh heron
families remain held out. The manifest SHA-256 is
`17d5c405eed87b354f03eac53c1968a5d33ec68bee08b3f005aa3a325f0ddbe4`.

## Leo rigging v3

Leo froze six approved rigs at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v3`.
Tool Chest adds a rear-hinged lid with attached straps and latch. River Otter
adds a head joint with a nested lower jaw. The otter approval is scoped to the
head and jaw, including the attachment at the jaw pivot. Its body, feet and
tail serve as fixed geometry in this target. The release contains three
articulated objects and three creature rigs, with the drawbridge and marsh
heron families still held out.

All release checksums passed. The loader verified all six DSL targets at
934–1,302 input tokens. The manifest SHA-256 is
`488e4c84bea8957ce78eea847e5a0268b8a80b18b0aaaf12cd280d633c1c3ac1`.

The next [six-rig review batch](../examples/rigs/fourth/README.md) covers a
rotor, paired gate hinges, a crank, and three creatures with multiple moving
groups. These fixtures passed automated validation and pose round-tripping
and await manual approval before inclusion in a frozen release.

## Leo rigging v4

Leo froze twelve rig examples at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v4`. The
fourth review adds Salt Windmill, Orchard Gatehouse, Bench Vise, Coastal Orca,
Reef Seahorse and Reed Frog. The project owner confirmed all six motions in
Blockbench. The dataset now contains six articulated objects and six creature
rigs. The drawbridge and marsh heron families remain held out.

The seahorse's one-sided quad was replaced with a thin, centered cuboid,
and its hinge was moved to the centerline. The frog gained two fixed front
legs and feet while preserving its tested hind-leg joints. The approvals
identify the original reviewed source hashes and describe the subsequent
geometry corrections. The corrected files passed automated pose,
export/import and geometry checks.

All release checksums passed. All twelve DSL targets tokenized without
truncation at 934–1,510 input tokens. The manifest SHA-256 is
`c31668408940c71db1c7077992841ebb43c0a7343f4bef157e1898f956c02934`.

## Leo rigging v5

Leo froze sixteen approved examples at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v5`.
The fifth review adds Dock Lifter, Survey Scope, Tide Crab and Dusk Moth.
The project owner verified the lift, two-axis scope, nested pincer and paired
wing motions in Blockbench. The dataset now contains eight articulated objects
and eight creature rigs. Codex authored or adapted the source DSL for all
sixteen fixtures, and the deterministic exporter produced the projects.

All release checksums passed. All sixteen DSL targets tokenized at
934–1,510 input tokens. The drawbridge and marsh heron remain held out.
The manifest SHA-256 is
`27aa3516b6f8af4508d1d2c47d13bf808a29f28881c59b720b849ac92ad5ec68`.

## Leo rigging v6

Leo froze 18 examples at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v6`.
The Tea Kettle and Harbor Ferry are the first teacher-rigged examples in
this dataset. Codex authored their source geometry, and the teacher added
the joint hierarchy. The owner passed each model's appearance and tested
motion while flagging both as weak examples of real hinge design. They are
included as simple rigid-motion examples. The four rejected end-to-end
teacher models remain outside training.

All checksums passed and all 18 DSL targets tokenized at 934–1,510 input
tokens. The manifest SHA-256 is
`b381914762634ed003b89d811c1055f9576edf9e879a491f117ad4b82046347b`.

## Leo rigging v7

Leo froze 20 approved examples at
`~/.local/share/bbgen/m2-smoke-2026-12-25/releases/rigging-v7`. The
drafting lamp and dial caliper passed visual and motion review in
Blockbench. Codex authored their source models and the teacher
implemented the supplied rig specifications. The release has twelve
articulated objects and eight creature rigs.

All checksums passed. All twenty targets tokenized at 934–2,363 input
tokens. The manifest SHA-256 is
`1be2bd4e47d028147a46bdd6d80ea541f4836b6ec84f64dad3ea335dd25e4a91`.
The new [rigging capability gate](../benchmarks/rigging/v2/README.md)
ends routine fixture reviews and defines when the next blind review
is warranted.
