# Blockbench AI

A local AI project for generating editable, stylized 3D assets for Blockbench.
The planned workflow compiles a domain-specific language into Blockbench projects.

- [Engineering roadmap](Blockbench_AI_Roadmap_v0.1.md)
- [DEV and LNX setup](docs/setup.md)

Python workspace packages live in `packages/`. The compiler package establishes
the initial layout, with repository-level checks in `tests/`.

## Build a scene

After running `make setup`, produce an editable project, canonical IR,
validation report, and six preview views with one command.

```sh
uv run --locked bbgen build tests/fixtures/dsl-v0.1/hinge.scene \
  --output .local/hinge-build --size 192 --silhouette --depth
```

The project is saved as `model.bbmodel` inside the output directory.
Run `uv run --locked bbgen --help` for the `compile`, `export`, `import`,
`render`, `validate`, and `inspect` commands.

[DSL reference](spec/dsl-v0.1.md) · [Compiler and bridge](docs/compiler.md) ·
[Renderer](docs/renderer.md)
