# Six reviewed rigs

Generate the review sheet, including editable rest and posed Blockbench projects.

```sh
uv run --locked python scripts/build_rig_review.py \
  --source-dir examples/rigs/fourth --output .local/rig-review-fourth
```

Open `.local/rig-review-fourth/review.html` for the rotation changes and
verification checks. The windmill, gatehouse, and vise are articulated-object
tasks. The orca, seahorse, and frog are creature rig tasks with multiple
movable groups. Keep every rig with its original static seed family. The frog
family was used for internal validation in the earlier mixed smoke. Any future
split must assign both frog variants together.

The project owner approved the tested motions for all six. Their feedback
led to two geometry changes before freezing the release. The seahorse now
has a centered solid dorsal fin, with its pivot on the centerline. The frog
has two fixed front legs and feet alongside its reviewed hind-leg rig. Both
corrections passed automated validation and pose round-tripping. See the
[rigging v4 release record](../../../docs/dataset.md#leo-rigging-v4).
