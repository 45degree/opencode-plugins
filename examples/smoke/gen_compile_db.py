"""Generate compile_commands.json for the smoke project with absolute paths."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)

entries = [
    {
        "directory": str(ROOT),
        "arguments": [
            "clang++",
            "-std=c++17",
            f"-I{ROOT / 'include'}",
            "-c",
            str(ROOT / "src" / "hello.cpp"),
        ],
        "file": str(ROOT / "src" / "hello.cpp"),
    }
]

target = BUILD / "compile_commands.json"
target.write_text(json.dumps(entries, indent=2) + "\n")
print(target)
