# LNX deployment

Use `lemmon@leo` from DEV. On the tailnet, use Leo's MagicDNS name or
Tailscale IP if the LAN hostname is unreachable. The host runs OpenSSH.
Verify the host key on first connection and use your configured SSH key.

From DEV, push the tested commit to GitHub. On LNX, clone the repository once
into a user-owned directory. This checkout is reserved for deployment.

```sh
mkdir -p "$HOME/src"
git clone https://github.com/MassiveZappy/bb-modeler.git "$HOME/src/bb-modeler"
```

For each update, fetch and check out the commit you intend to deploy. This
example uses the current GitHub `main` commit. Use a known commit SHA instead
to deploy or return to a specific revision.

```sh
(
  set -eu
  cd "$HOME/src/bb-modeler"
  test -z "$(git status --porcelain)"
  git fetch origin main
  git switch --detach FETCH_HEAD
  make setup
  make check
  git rev-parse HEAD
)
```

Set up pinned uv and project Python first. Run the checks before starting or
restarting any service against the checkout. Stop affected services before
changing a checkout they use. [Development setup](setup.md)

## Resource probe

Run the probe on LNX with the host's Python 3.11 or newer. Point
`--disk-path` at an existing directory on the filesystem that will hold the
artifacts. Omit the flag to measure the current filesystem.

```sh
mkdir -p .local
python3 scripts/probe_resources.py --disk-path . > .local/leo-resources.json
```

The JSON reports the interpreter that ran the probe, filesystem capacity,
NVIDIA driver and framebuffer memory, and `nvcc` availability on `PATH`.
The driver's supported CUDA version describes driver compatibility. Toolkit
availability is measured separately. Free GPU memory and disk space are
point-in-time readings.

The EGL checks clear and read back one pixel from an offscreen OpenGL ES
pbuffer with display variables unset. Device enumeration reports each tested
renderer or its initialization error. A separate surfaceless check selects
Mesa and verifies that the renderer is software. Missing optional capabilities
are reported in JSON so the remaining checks can still run. The check covers
context creation and readback. Renderer throughput and model runtime validation
are later milestones.

On Leo, the RTX 3060 and Mesa llvmpipe both passed the pixel check. One
additional enumerated EGL device failed initialization. The RTX 3060 reported
12,288 MiB total and 11,899 MiB free, and the measured filesystem had about
524 GiB available. NVIDIA driver 595.84 reported CUDA compatibility through
13.2. The login environment exposed no `nvcc` on `PATH`. The host Python was
3.14.4. The project environment uses Python 3.12.
[Measured JSON report](reports/m0.02-leo.json)

## Service conventions

- When persistent workers are introduced, run them as unprivileged systemd
  services. Set an explicit working directory and executable path into the
  locked virtual environment. Send output to the journal and set retention
  limits. Inspect each unit with `systemctl status` and `journalctl -u`.
- Keep durable queue state, datasets, reports, and checkpoints in
  user-owned storage outside the checkout. Set service paths explicitly,
  monitor capacity, and back up durable state. Keep credentials in a
  restricted environment file outside Git.
- Keep future APIs bound to loopback for SSH forwarding or expose them through
  the private network with authentication. Record the deployed Git SHA and
  relevant model, configuration, and data revisions with each run.
- Schedule GPU-heavy jobs exclusively on the single GPU. Coordinate them
  manually until the durable lease from M2.03 is available. Checkpoint
  training before stopping it.
