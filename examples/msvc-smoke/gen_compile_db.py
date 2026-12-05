"""Write a compile_commands.json for the MSVC smoke project.

Run from a Visual Studio developer prompt: cl must be on PATH and INCLUDE
must name the MSVC and Windows SDK headers.
"""

import json
from pathlib import Path


root = Path(__file__).resolve().parent
(root / "build").mkdir(exist_ok=True)
arguments = [
    "cl",
    "/nologo",
    "/std:c++20",
    "/EHsc",
    "/MD",
    "/Iinclude",
    "/c",
    "core.cpp",
    "/Fobuild/core.obj",
]
entry = {"directory": str(root), "file": "core.cpp", "arguments": arguments}
(root / "build/compile_commands.json").write_text(json.dumps([entry], indent=2) + "\n")
