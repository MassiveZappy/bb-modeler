# Survey Rover and Garden Mole rig review

Build the two approved projects from the repository root.

```sh
uv run --locked python scripts/build_rig_proofs.py \
  --source-dir examples/rigs/second --output .local/rig-review-next
```

Open each rest project in Blockbench Edit mode. Enter the rotations on the
named groups, then compare with the matching posed project.

| Project | Group | Axis | Rest | Verify |
| --- | --- | --- | ---: | ---: |
| Survey Rover | `sensor` | Y | 25° | 0° |
| Survey Rover | `camera_tilt` | X | 0° | −20° |
| Garden Mole | `shoulder_l` | X | 0° | −25° |
| Garden Mole | `wrist_l` | X | 0° | −20° |

The rover's mast yaw should carry the camera. Camera tilt should move the
housing and lens together while leaving the mast fixed. The hull and wheels
should stay still.

The mole's shoulder should lift the left foreleg and paw together. The wrist
should move just the paw. The right paw and body should stay still. Check
that the shoulder and wrist remain visually attached in the tested pose.

The project owner checked both poses in Blockbench and approved both rigs.
