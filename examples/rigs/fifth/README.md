# Dock Lifter, Survey Scope, Tide Crab and Dusk Moth

Build the approved Blockbench projects from the repository root.

```sh
uv run --locked python scripts/build_rig_review.py \
  --source-dir examples/rigs/fifth --output .local/rig-review-fifth
```

Open the review sheet for the exact joint controls. For Dock Lifter, select
the `lift` group and use Blockbench's Move tool to move it two grid units
up along Y. The other checks use rotations. Verify motion and attachment
in the rest projects, using the posed projects as references.

The project owner verified all four rigs in Blockbench. Dock Lifter and
Survey Scope share families with their static seed versions. Codex authored
the rig DSL and the deterministic bridge exported the projects. See the
[rigging v5 release record](../../../docs/dataset.md#leo-rigging-v5).
