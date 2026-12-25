# Development setup

Use the same CPU-only Python workspace on DEV (macOS) and LNX (Linux).
Both machines need Git, Make, and uv 0.14.0 on `PATH`. Install uv through
your usual package management workflow at that version. For example, with
pipx installed, run `pipx install uv==0.14.0`. The project pins Python to the
3.12 series in `.python-version` and locks Python packages in `uv.lock`.

On DEV, run the following from a fresh checkout. On LNX, check out the same
commit in your user-owned working directory and repeat the commands there.

```sh
uv --version
uv python install 3.12
make setup
make check
```

`make setup` installs the workspace in `.venv` using the checked-in lock.
`make lint` runs Ruff's lint and format checks. `make test` runs pytest.
The smoke test checks that Python can import the installed compiler package and
read its distribution metadata. No GPU or Blockbench installation is needed.

For deliberate dependency changes, edit `pyproject.toml`, run `uv lock`,
then review and commit the lockfile alongside the manifest changes. The normal
setup and check commands reject a stale lock.

[The example configuration](../configs/development.example.toml) documents
where future tools can store local data. Keep local config copies in
`configs/*.local.toml`, generated files under `.local/`, and credentials in
environment variables or an ignored local secret file.

For SSH access, Git-based updates, and the LNX resource probe, see the
[LNX deployment guide](lnx-deployment.md).
