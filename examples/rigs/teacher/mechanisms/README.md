# Mechanisms built for motion

The drafting lamp has a three-joint chain with visible pins. The shoulder
and elbow change reach, and the shade hinge changes the direction of the
diffuser. The dial caliper has a moving jaw guided by a marked beam. Its
dial rides the carriage, with a separate needle pivot. Its controls are
manual and do not simulate a rack-and-pinion linkage.

Codex authored the rest geometry. The teacher receives the joint specification
and supplies the DSL hierarchy while preserving the rest model. The
preflight checks geometry preservation, motion, and named contacts.

With the teacher configured in the shell, generate the review sheet with:

```sh
uv run --locked python scripts/stage_teacher_rigs.py \
  --manifest examples/rigs/teacher/mechanisms/manifest.json \
  --output .local/rig-teacher-mechanisms
```
