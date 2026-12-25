# Tool Chest and River Otter rig review

Build the pending projects from the repository root.

```sh
uv run --locked python scripts/build_rig_proofs.py \
  --source-dir examples/rigs/third --output .local/rig-review-third
```

Open each rest project in Blockbench Edit mode. Select the group in the
Outliner and enter its local rotation. The posed project shows the intended
result.

| Project | Group | Axis | Rest | Verify |
| --- | --- | --- | ---: | ---: |
| Tool Chest | `lid_hinge` | X | 0° | −65° |
| River Otter | `neck` | Y | 0° | 20° |
| River Otter | `jaw` | X | 0° | 25° |

The chest lid, straps and latch should move together while the shell and
interior tray stay still. Check that the lid stays on the rear hinge.

The otter's head turn should carry the ears, eyes, muzzle, nose and lower jaw.
Opening the jaw should move only the lower jaw. Check that it stays attached
near its pivot and that the body and feet stay still.

The project owner verified both fixtures in Blockbench. The otter approval
covers head and jaw motion, including the jaw attachment. Both fixtures are
in [rigging v3](../../../docs/dataset.md#leo-rigging-v3).
