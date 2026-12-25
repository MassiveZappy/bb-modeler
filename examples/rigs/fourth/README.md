# Six-rig review batch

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

All six fixtures are pending Blockbench verification.
