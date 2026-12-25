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
