########################################################################
#
# Copyright 2026 IHP PDK Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
########################################################################
"""The *_limits.py modules load without KLayout and without their package.

A tool that sizes a device loads them by file path, so each may import the
standard library only.
"""

import ast
import sys
from pathlib import Path

import pytest

IHP = Path(__file__).resolve().parents[1] / "python" / "intm4tm2_pycell_lib" / "ihp"
MODULES = sorted([*IHP.glob("*_limits.py"), *IHP.glob("*_values.py")])


def test_every_limits_module_is_seen():
    assert {"cmim_limits.py", "inductor_limits.py", "inductor_values.py", "tfr_limits.py"} <= {m.name for m in MODULES}


@pytest.mark.parametrize("module", MODULES, ids=lambda module: module.name)
def test_the_module_imports_the_standard_library_only(module):
    imported = set()
    for node in ast.walk(ast.parse(module.read_text())):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{module.name} imports from its package"
            imported.add(node.module.split(".")[0])
    assert imported <= sys.stdlib_module_names, imported - sys.stdlib_module_names
