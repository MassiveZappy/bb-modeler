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
