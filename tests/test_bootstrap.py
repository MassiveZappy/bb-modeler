from importlib.metadata import version
from pathlib import Path

import bbgen_compiler


def test_compiler_workspace_package_is_installed():
    assert version("bbgen-compiler")
    assert Path(bbgen_compiler.__file__).is_file()
