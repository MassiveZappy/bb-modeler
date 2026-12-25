import json
import subprocess
import sys
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "dsl-v0.1"
CLI = Path(sys.executable).with_name("bbgen")


def run_cli(*arguments):
    return subprocess.run(
        [CLI, *map(str, arguments)], capture_output=True, text=True, check=False
    )


def test_build_compile_inspect_and_import_from_installed_cli(tmp_path):
    fixture = FIXTURES / "hinge.scene"
    output = tmp_path / "build"
    build = run_cli("build", fixture, "--output", output, "--size", 48, "--depth")
    assert build.returncode == 0, build.stderr
    paths = json.loads(build.stdout)
    project = Path(paths["project"])
    assert json.loads(project.read_text())["meta"]["model_format"] == "free"
    assert (Path(paths["views"]) / "front.png").is_file()
    assert len(list(Path(paths["views"]).glob("*.png"))) == 12
    assert json.loads(Path(paths["validation"]).read_text())["valid"]

    compiled = run_cli("compile", fixture)
    assert compiled.returncode == 0 and compiled.stdout == Path(paths["ir"]).read_text()
    inspected = run_cli("inspect", fixture)
    assert inspected.returncode == 0
    assert json.loads(inspected.stdout)["nodes"][0]["world_pivot"] == [10.0, 0.0, 0.0]

    imported = tmp_path / "imported.scene"
    assert run_cli("import", project, "-o", imported).returncode == 0
    assert json.loads(run_cli("validate", imported).stdout)["valid"]
    assert run_cli("export", imported, "-o", project).returncode == 1
    assert json.loads(project.read_text())["meta"]["model_format"] == "free"


def test_invalid_scene_does_not_publish_a_build(tmp_path):
    invalid = FIXTURES / "plane_size.scene"
    output = tmp_path / "invalid"
    result = run_cli("build", invalid, "--output", output)
    assert result.returncode == 1
    assert json.loads(result.stderr)["diagnostic"]["code"] == "invalid_syntax"
    assert not output.exists()

    validation = run_cli("validate", invalid)
    assert validation.returncode == 1
    assert not json.loads(validation.stdout)["valid"]
