# Rigid rig proofs

Run from the repository root.

```sh
uv run --locked python scripts/build_rig_proofs.py --output .local/rig-proof
```

The build produces editable Generic Model projects and CPU previews for each
rest and posed scene. The pose values are absolute local Euler angles in
degrees, as entered in Blockbench. The DSL normalizes angles modulo 360.
The projects use rigid groups and cuboids, without skin weights, constraints,
or keyframes. The original seeds remain available as static examples.

## Verify in Blockbench

Open the two `-rest.bbmodel` files in Edit mode. Select each named group in
the Outliner, then use its Rotation fields to enter the following values.
The `-pose.bbmodel` files show the expected result.

| Project | Group | Axis | Rest | Verify |
| --- | --- | --- | ---: | ---: |
| Field radio | `tuning_knob` | Z | 0° | 90° |
| Pine Pangolin | `neck_joint` | Y | 0° | 20° |
| Pine Pangolin | `tail` | Y | −30° | 0° |
| Pine Pangolin | `tail_mid_joint` | Y | 0° | 35° |
| Pine Pangolin | `tail_tip_joint` | Y | 0° | 25° |

The radio marker starts at the top and should rotate to the left when viewed
from the front. The knob stays centered. Check that the casing, lower dial,
display and antenna stay still.

On the pangolin, moving the tail root should carry all three tail segments.
Moving the middle joint should carry only the middle and tip. Moving the tip
joint should carry only the tip. The head, nose and eyes should turn together.
Check for gaps at the tested angles and confirm the body and feet stay still.
This creature proof covers the head and tail. Its paws retain the seed's rest
geometry.

## Dataset task kinds

- `static_asset` requests geometry in its rest pose. It can have a hierarchy
  for organization or baked transforms.
- `articulated_object` requests at least one moving part on an object. Review
  its pivot, expected motion and stationary geometry.
- `creature_rig` requests an articulated creature. Review the relevant joint
  chains, descendant motion and attachments in a known pose.

Asset category stays separate from task kind. Record the reviewed joint groups,
rest angles and pose checks with rig targets. Keep related static and rigged
examples under the same family and split. The project owner verified both fixtures in Blockbench. The fixtures and
independent held-out families are recorded in the [rigging release](../../docs/dataset.md#leo-rigging-v1).
