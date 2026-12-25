# Teacher-generated rig candidates

This trial generates original training candidates from briefs that are
separate from the frozen static and rigging evaluation prompts. The
earlier sixteen approved rigs came from Codex-authored or adapted DSL.
The sources in this trial come from the configured teacher. Codex wrote
the briefs, the joint checks, and the review tooling.

With the authorized teacher endpoint, model, and credential configured in
the shell, run:

```sh
uv run --locked python scripts/stage_teacher_rigs.py --output .local/rig-teacher-trial
```

The script preserves teacher responses and request settings. It checks
the DSL, required direct parents, individual joint motion, stationary
geometry, and named contacts where specified. Contact checks compare
bounding boxes at five samples from rest to the combined pose. That can detect separated
parts and does not establish that two pieces touch exactly. Compilable
candidates are exported and rendered for visual inspection. Only a
saved human approval qualifies a candidate for a release.

An archived trial can be replayed without model calls by adding
`--replay /path/to/archive`. Use repeated `--case` flags to select
scenes by name. The generated `review.html` lists the joint values and
links to the editable rest and posed Blockbench projects.

## Quality review

Judge rest-pose geometry first. Check the silhouette, proportions, required
parts and recognizability before opening the posed project. For a release,
record visual and motion decisions independently. Both must pass.

To test the teacher as a rigger on existing geometry, pass
`--manifest examples/rigs/teacher/geometry-first.json`. The preflight
compares primitive IDs, dimensions, materials and world-space corners
against the seed. It then checks that the requested groups and motions
work. This tests the rigging step separately from geometry generation.
